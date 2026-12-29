"""Google 로그인과 가입 (docs/policies/api.md 3장, security.md 1장)

Google과 주고받는 일과 state, PKCE, 토큰 확인은 django-allauth가 한다.
allauth가 스스로 로그인시키거나 회원을 만들기 전에 pre_social_login()에서 멈추고,
회원 확인, 가입 대기, 세션 시작은 여기서 한다.
"""

import logging
import secrets
import time
from datetime import timedelta

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter, get_adapter
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from allauth.socialaccount.providers.oauth2.client import OAuth2Error
from allauth.socialaccount.providers.oauth2.views import OAuth2CallbackView
from django.conf import settings
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework.exceptions import Throttled

from config.api import ApiError

from . import auth, consents, deletion_code, google_access, login_limits
from .models import User

logger = logging.getLogger(__name__)

PROVIDER = "google"
PENDING = "google_signup"  # 가입 대기 정보를 저장하는 세션 칸
# TODO(PENDING): 임시 값. 로그인을 마치지 않은 세션과 가입 대기를 유지할 시간이 확정되면 수정
PENDING_SECONDS = 30 * 60

FAILED_PATH = "/login?error=google"
UNVERIFIED_PATH = "/login?error=google_unverified"  # 이메일을 인증하지 않음
EXTERNAL_PATH = "/login?error=google_external"  # 주인을 Google이 보증하지 않는 이메일
SIGNUP_PATH = "/signup/terms"
DEFAULT_PATH = "/my"
# 로그인한 뒤 이동해도 되는 회원 웹 경로. 정확히 같을 때만 쓴다.
NEXT_PATHS = {DEFAULT_PATH, "/my/history", "/content", "/practice", "/search", "/settings", "/help"}


# ----- 1. Google 화면으로 이동 -----


def is_ready():
    """클라이언트 정보와 돌아올 주소를 모두 적었는지. 하나라도 없으면 로그인을 시작하지 않는다."""
    return all([settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET, settings.GOOGLE_CALLBACK_URL])


def start(request, next_path):
    if auth.get_member(request):
        return HttpResponseRedirect(DEFAULT_PATH)  # 다른 계정으로 바뀌지 않게 한다.
    if not is_ready():
        logger.error("Google login refused: GOOGLE_* settings are missing.")
        return HttpResponseRedirect(FAILED_PATH)
    if not google_access.is_open():
        logger.error("Google login refused: APP_ENV or GOOGLE_ALLOWED_ACCOUNTS is missing or wrong.")
        return HttpResponseRedirect(FAILED_PATH)
    try:
        login_limits.count_google_start(request)
    except (Throttled, ApiError):  # 너무 많이 시작했거나 IP를 알 수 없음. 세션을 만들지 않는다.
        return HttpResponseRedirect(FAILED_PATH)
    # 로그인을 마치지 않으면 이 세션도 가입 대기와 같은 시간 뒤에 끝난다. 로그인하면 새 세션(90일)으로 바뀐다.
    # 가입 대기 중이면 이미 끝날 시각이 있다. 다시 눌러도 이름과 이메일이 더 오래 남지 않게 늘리지 않는다.
    if get_pending(request.session) is None:
        request.session.set_expiry(timezone.now() + timedelta(seconds=PENDING_SECONDS))
    provider = get_adapter().get_provider(request, PROVIDER)
    provider.oauth2_adapter_class = GoogleAdapter
    # nonce는 Google이 ID 토큰에 그대로 넣어 준다. 다른 로그인의 토큰을 끼워 넣지 못하게 한다.
    nonce = secrets.token_urlsafe(32)
    return provider.redirect(
        request,
        "login",
        next_url=next_path if next_path in NEXT_PATHS else DEFAULT_PATH,
        data={"nonce": nonce},
        auth_params={"nonce": nonce, "prompt": "select_account"},
    )


# ----- 2. Google에서 돌아옴 -----


class GoogleAdapter(GoogleOAuth2Adapter):
    def get_callback_url(self, request, app):
        """요청의 Host 헤더로 만들지 않고, Google에 등록한 주소를 그대로 쓴다."""
        return settings.GOOGLE_CALLBACK_URL

    def complete_login(self, request, app, token, **kwargs):
        """발급자, 받는 곳(aud), 만료는 allauth가 확인한다."""
        # ID 토큰이 없으면 allauth는 nonce를 확인할 수 없는 다른 방법으로 조회하므로 거절한다.
        if not kwargs["response"].get("id_token"):
            raise OAuth2Error("No id_token.")
        try:
            login = super().complete_login(request, app, token, **kwargs)
        except (KeyError, ValueError) as error:
            raise OAuth2Error("Unexpected id_token.") from error
        # 사진 등 필요 없는 정보까지 DB에 저장되지 않게 비운다.
        login.claims, login.account.extra_data = login.account.extra_data, {}
        return login


callback = OAuth2CallbackView.adapter_view(GoogleAdapter)


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    """settings.py의 SOCIALACCOUNT_ADAPTER"""

    def pre_social_login(self, request, sociallogin):
        raise ImmediateHttpResponse(finish(request, sociallogin))

    def on_authentication_error(self, request, provider, error=None, exception=None, **kwargs):
        # 오류 내용에는 토큰이 들어 있을 수 있어 종류만 남긴다.
        logger.warning("Google login failed: %s %s", error, type(exception))
        raise ImmediateHttpResponse(HttpResponseRedirect(FAILED_PATH))


def finish(request, sociallogin):
    """Google이 확인해 준 사람을 로그인시키거나 가입 대기로 둔다. 이동할 곳을 돌려준다."""
    claims, state = sociallogin.claims, sociallogin.state
    if not constant_time_compare(str(claims.get("nonce")), state["data"]["nonce"]):
        logger.warning("Google login failed: nonce mismatch")
        return HttpResponseRedirect(FAILED_PATH)
    if auth.get_member(request):
        return HttpResponseRedirect(DEFAULT_PATH)

    address = next(iter(sociallogin.email_addresses), None)
    # 개발 서버에서는 허용한 계정만. 아무것도 저장하기 전에, 이미 가입한 회원도 확인한다.
    if not google_access.allows(address.email if address and is_owned(address, claims) else None):
        logger.warning("Google login refused: the account is not in GOOGLE_ALLOWED_ACCOUNTS.")
        return HttpResponseRedirect(FAILED_PATH)
    if sociallogin.is_existing:
        # 회원은 이메일이 아니라 Google 고유 번호(sub)로 찾은 것이다.
        user = sociallogin.user
        if user.member_type != User.MemberType.GENERAL:
            return HttpResponseRedirect(FAILED_PATH)
        with transaction.atomic():
            # 관리자, 막힌 계정, 삭제가 시작된 회원은 start_session()이 거절한다.
            member = auth.start_session(request, user)
            if member and address and is_owned(address, claims):
                update_email(member, address.email)
            elif member:
                stop_email(member)
        return HttpResponseRedirect(state["next"] if member else FAILED_PATH)

    if address is None:
        return HttpResponseRedirect(FAILED_PATH)
    if not address.verified:
        return HttpResponseRedirect(UNVERIFIED_PATH)
    if not is_owned(address, claims):
        # TODO(PENDING): 이메일로 코드를 보내 확인하는 기능이 승인되면 여기서 이어감. 그전에는 거절
        return HttpResponseRedirect(EXTERNAL_PATH)
    save_pending(request, sociallogin.account.uid, address.email, claims)
    return HttpResponseRedirect(SIGNUP_PATH)


def is_owned(address, claims):
    """지금 이 주소의 주인이라고 Google이 보증하는지. Gmail과 Google Workspace(hd)만 참이다.

    다른 회사의 이메일로 만든 Google 계정은 만들 때 한 번만 확인한다. 그 뒤에 주인이
    바뀌었을 수 있어서 email_verified가 참이어도 믿지 않는다.
    """
    is_google = address.email.lower().endswith("@gmail.com") or bool(claims.get("hd"))
    return address.verified and is_google


def update_email(user, email):
    """Google에서 바꾼 이메일을 저장한다. start_session()이 회원을 잠근 트랜잭션 안에서 부른다.

    예전 이메일은 남기지 않는다. 회원 번호, 연습 기록, 동의는 그대로다.
    """
    saved = EmailAddress.objects.filter(user=user)
    if user.email == email and [(row.email, row.verified) for row in saved] == [(email, True)]:
        return
    saved.delete()
    EmailAddress.objects.create(user=user, email=email, verified=True, primary=True)
    user.email = email
    user.save(update_fields=["email"])
    deletion_code.end_all(user)


def stop_email(user):
    """Google이 지금 이메일의 주인을 보증하지 않는 회원. 로그인은 되고 탈퇴 코드는 보내지 않는다.

    저장된 예전 주소도 이제 이 회원의 것인지 알 수 없으므로 인증을 푼다. 새 주소는 저장하지 않는다.
    다음에 보증된 주소로 로그인하면 update_email()이 다시 인증된 주소로 바꾼다.
    """
    EmailAddress.objects.filter(user=user).update(verified=False)
    deletion_code.end_all(user)


# ----- 3. 가입 대기. 서버 세션에만 저장하고, 회원은 아직 만들지 않는다 -----


def save_pending(request, uid, email, claims):
    # 세션을 새로 시작한다. 로그인 전의 세션 번호를 아는 사람이 이어서 가입할 수 없다.
    auth.end_session(request)
    name = str(claims.get("name") or "").replace("\0", "").strip()
    request.session[PENDING] = {
        "uid": uid,
        "email": email,
        "name": (name or email.partition("@")[0])[:150],
        "at": int(time.time()),
        "owned": True,  # 이메일의 주인을 확인했음. 이 값이 없는 예전 가입 대기는 쓸 수 없다.
    }
    # 이름과 이메일이 90일 동안 남지 않게 세션도 함께 끝낸다. 계속 요청해도 늘어나지 않는다.
    request.session.set_expiry(timezone.now() + timedelta(seconds=PENDING_SECONDS))


def get_pending(session):
    """가입 대기 정보. 없거나 쓸 수 없으면 None. 시간이 지났거나 이메일을 확인하지 않은 정보는 바로 지운다.

    개발 서버에서 가입하는 사이에 허용 목록에서 빠졌을 때도 지운다.
    """
    pending = session.get(PENDING)
    if pending and not (
        pending.get("owned") is True
        and time.time() - pending["at"] < PENDING_SECONDS
        and google_access.allows(pending["email"])
    ):
        cancel(session)
        return None
    return pending


def describe_pending(session):
    pending = get_pending(session)
    return {
        "pending": pending is not None,
        "displayName": pending and pending["name"],
        "email": pending and pending["email"],
    }


def cancel(session):
    """이름과 이메일이 든 세션을 DB에서 지운다. 가입 대기 중이 아니면 로그인한 세션일 수 있어 그대로 둔다."""
    if PENDING in session:
        session.flush()


def sign_up(request, language, agreed_versions):
    """회원, Google 연결, 동의, 세션을 한 번에 저장하고 회원을 돌려준다. 하나라도 실패하면 모두 되돌린다."""
    pending = get_pending(request.session)
    if pending is None:
        raise ApiError(409, "INVALID_STATE")
    with transaction.atomic():
        # 버튼을 두 번 누르거나 두 기기에서 가입해도 한 명만 만든다.
        login_limits.lock(login_limits.make_key(PROVIDER, pending["uid"]))
        saved = type(request.session)(request.session.session_key)  # 기다린 뒤에 DB에서 다시 읽는다.
        is_member = SocialAccount.objects.filter(provider=PROVIDER, uid=pending["uid"]).exists()
        can_join = get_pending(saved) == pending and not is_member
        if can_join:
            user = create_member(pending, language)
            consents.save_consents(user, language, agreed_versions)
            member = auth.start_session(request, user)  # 가입 대기가 든 세션은 여기서 지워진다.
            if member is None:
                raise ApiError(409, "INVALID_STATE")
    if not can_join:
        # 트랜잭션 안에서 지우고 오류를 내면 지운 것도 되돌아가므로 밖에서 지운다.
        # 같은 브라우저의 다른 요청이 가입을 끝냈으면 이미 지워졌다. 그때 만든 로그인은 건드리지 않는다.
        if PENDING in saved:
            cancel(request.session)
        raise ApiError(409, "INVALID_STATE")
    return member


def create_member(pending, language):
    """이메일이 같은 UP 회원이나 관리자가 있어도 합치지 않고 새 회원으로 만든다."""
    user = User(
        username=f"google-{secrets.token_hex(16)}",
        email=pending["email"],
        first_name=pending["name"],
        member_type=User.MemberType.GENERAL,
        language=language,
    )
    user.set_unusable_password()
    user.save()
    SocialAccount.objects.create(user=user, provider=PROVIDER, uid=pending["uid"], extra_data={})
    # 주인을 확인한 이메일만 가입 대기에 들어간다. (finish)
    EmailAddress.objects.create(user=user, email=pending["email"], verified=True, primary=True)
    return user
