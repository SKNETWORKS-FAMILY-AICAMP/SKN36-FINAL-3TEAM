"""회원 세션과 접근 권한 (docs/policies/api.md 2장, security.md 1장)"""

import time
from contextlib import contextmanager

from allauth.usersessions.models import UserSession
from django.contrib.auth import get_user, login, logout
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.dispatch import receiver
from django.http import HttpRequest
from rest_framework.permissions import BasePermission

from config.api import ApiError, SessionAuthentication
from config.sessions import ADMIN, KIND

from .consents import get_missing_kinds
from .deletion import get_open_request, lock_user
from .google_access import allows
from .models import User

LOGIN_AT = "login_at"
MAX_LOGIN_SECONDS = 365 * 24 * 60 * 60  # 계속 써도 1년마다 다시 로그인한다.
MEMBER_BACKEND = "django.contrib.auth.backends.ModelBackend"


# ----- 세션 시작과 끝 -----


@receiver(user_logged_in)
def save_login_time(sender, request, user, **kwargs):
    """어떤 방법으로 로그인하든 로그인 시각을 세션에 남긴다. 1년 제한에 쓴다."""
    request.session[LOGIN_AT] = int(time.time())


@transaction.atomic
def start_session(request, user):
    """회원을 로그인시키고 세션 목록에 등록한다.

    login()만으로는 세션 목록에 남지 않아 "모든 기기 로그아웃"에서 빠진다.
    등록하는 도중에 탈퇴가 접수돼도 빠지지 않도록 회원을 잠그고 한 번에 저장한다.

    user는 로그인을 확인할 때 읽은 회원이다. 그 뒤에 비밀번호, 회원 유형, 권한, 사용 가능
    여부가 바뀌었으면 로그인시키지 않고 None을 돌려준다. 아니면 최신 회원을 돌려준다.
    """
    latest = lock_user(user)
    if (
        not latest.is_active
        or is_admin(latest)
        or latest.member_type != user.member_type
        or latest.password != user.password
    ):
        return None
    user = latest
    end_session(request)
    login(request, user, backend=MEMBER_BACKEND)
    # 목록에 넣기 전에 저장한다. 저장 전이면 다른 기기의 로그인이 아래 정리에서 지울 수 있다.
    request.session.save()
    UserSession.objects.purge_and_list(user)  # 만료된 세션을 목록에서 뺀다.
    UserSession.objects.create_from_request(request)
    return user


def end_session(request):
    """지금 기기의 세션과 세션 목록의 줄을 지운다."""
    if request.session.session_key:
        UserSession.objects.filter(session_key=request.session.session_key).delete()
    logout(request)


# ----- 요청마다 확인 -----


def is_admin(user):
    """회원 로그인과 회원 API에서 거절할 계정. 둘 중 하나만 켜져 있어도 관리자로 본다."""
    return user.is_staff or user.is_superuser


def is_expired(session):
    """로그인한 지 1년이 지났는지. 로그인 시각을 모르면 알 수 없으므로 지난 것으로 본다."""
    login_at = session.get(LOGIN_AT)
    return login_at is None or time.time() - login_at >= MAX_LOGIN_SECONDS


def get_member(request):
    """로그인한 회원. 관리자 계정이거나 로그인한 지 1년이 지났으면 None.

    개발 서버에서 허용 목록에서 빠진 Google 회원도 받지 않는다. 이미 로그인한 기기도 다음 요청에서 끝난다.
    """
    user = request.user
    if not user.is_authenticated or is_admin(user) or request.session.get(KIND) == ADMIN:
        return None
    is_removed = user.member_type == User.MemberType.GENERAL and not allows(user.email)
    if is_expired(request.session) or is_removed:
        end_session(request)
        return None
    return user


class MemberAuthentication(SessionAuthentication):
    """회원 API의 로그인 확인. 관리자 계정과 로그인한 지 1년이 지난 세션은 받지 않는다.

    90일 만료는 Django가 확인한다. (settings.py의 SESSION_COOKIE_AGE)
    """

    def authenticate(self, request):
        found = super().authenticate(request)  # CSRF도 여기서 검사한다.
        return found if found and get_member(request._request) else None


@contextmanager
def lock_request(view):
    """회원 정보를 바꾸는 API는 이 안에서 저장한다. 회원을 잠그고 로그인과 권한을 다시 확인한다.

    요청을 시작할 때 한 확인만 믿으면, 기다리는 동안 로그아웃된 기기의 요청이 저장될 수 있다.
    탈퇴를 취소해 다시 쓸 수 있는 회원이라도 예전 세션의 요청은 401로 거절한다.

        with auth.lock_request(self) as session:
            ...저장. request.user는 방금 읽은 회원 줄이다.
    """
    request = view.request
    with transaction.atomic():
        lock_user(request.user)
        # 세션을 DB에서 다시 읽는다. 끝난 세션, 비밀번호가 바뀐 세션, 막힌 계정이면 회원이 없다.
        fresh = HttpRequest()
        fresh.session = type(request.session)(request.session.session_key)
        user = get_user(fresh)
        if user != request.user or is_admin(user) or is_expired(fresh.session):
            raise ApiError(401, "AUTH_REQUIRED")
        request.user = user
        view.check_permissions(request)  # 탈퇴 중이거나 새 약관에 동의하지 않았으면 403
        yield fresh.session


# ----- 권한. 이름은 api.md 2장의 표와 같다 -----


class LoggedIn(BasePermission):
    """로그인: 약관에 동의하지 않았거나 탈퇴 중이어도 쓸 수 있다."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class BeforeConsent(LoggedIn):
    """동의 전 가능: 약관에 동의하지 않아도 쓸 수 있다. 탈퇴 중이면 쓸 수 없다."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if get_open_request(request.user):
            raise ApiError(403, "ACCOUNT_DELETION_PENDING")
        return True


class Member(BeforeConsent):
    """회원: 약관과 개인정보에 모두 동의해야 쓸 수 있다. 권한을 적지 않은 API의 기본값"""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        missing = get_missing_kinds(request.user)
        if missing:
            raise ApiError(403, "CONSENT_REQUIRED", details={"kinds": missing})
        return True
