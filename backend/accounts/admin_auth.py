"""관리자 로그인, OTP, 세션과 접근 권한 (docs/policies/security.md 2장)

비밀번호 확인 → OTP 대기(5분) → OTP 확인 → 관리자 세션(최대 4시간, 15분 미사용)
OTP를 통과하기 전에는 login()을 부르지 않으므로 로그인한 상태가 아니다.
"""

import logging
import time
from contextlib import contextmanager
from datetime import UTC, datetime

import django_otp
from allauth.usersessions.models import UserSession
from django.contrib.auth import get_user, login
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Lower
from django.http import HttpRequest
from django_otp.middleware import OTPMiddleware
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError, SessionAuthentication, error_body
from config.sessions import ADMIN, KIND

from . import admin_log, admin_otp, login_limits
from .auth import LOGIN_AT, MEMBER_BACKEND, end_session
from .deletion import lock_user
from .models import AdminOtp, User

logger = logging.getLogger(__name__)

PENDING = "admin_pending"  # OTP 대기 정보를 저장하는 세션 칸
ACTIVE_AT = "active_at"  # 마지막 활동 시각을 저장하는 세션 칸
# 4시간은 확정, 나머지는 추천값이며 팀 확인 전이다.
PENDING_SECONDS = 5 * 60
IDLE_SECONDS = 15 * 60
MAX_SECONDS = 4 * 60 * 60


def expire_at(session, timestamp):
    """세션을 정한 시각까지만 쓴다. 다시 저장해도 늘어나지 않는다."""
    session.set_expiry(datetime.fromtimestamp(timestamp, UTC))


# ----- 1. 비밀번호 -----


def find_admin(email):
    """DB의 이메일 중복 금지와 같은 방법으로 찾는다. 없으면 None"""
    admins = User.objects.alias(lower=Lower("email")).filter(is_staff=True)
    return admins.filter(lower=Lower(Value(email))).first()


def check_password(request, email, password):
    """맞으면 OTP 대기 상태로 만든다. 무엇이 틀렸는지는 알려 주지 않는다."""
    attempt = login_limits.begin_attempt(request, email, kind="admin")
    user = find_admin(email)
    if user:
        success = user.check_password(password) and start_pending(request, user)
    else:
        make_password(password)  # 없는 이메일도 비슷한 시간이 걸리게 한다.
        success = False
    login_limits.finish_attempt(attempt, success)
    if not success:
        admin_log.write("login_failed", False, admin=user, request=request)
        raise ApiError(401, "INVALID_CREDENTIALS")


@transaction.atomic
def start_pending(request, user):
    """OTP 대기 상태를 세션에 저장한다. 비밀번호를 확인하는 사이에 계정이 바뀌었으면 False"""
    latest = lock_user(user)
    otp = AdminOtp.objects.filter(user=latest).first()
    if latest.password != user.password or not can_log_in(latest) or otp is None:
        return False
    end_session(request)  # 이 브라우저에 남은 관리자 세션을 끝낸다.
    now = int(time.time())
    request.session[KIND] = ADMIN
    request.session[PENDING] = {
        "user": latest.pk,
        "otp": otp.pk,
        "password": latest.get_session_auth_hash(),
        "at": now,
    }
    expire_at(request.session, now + PENDING_SECONDS)
    return True


def can_log_in(user):
    return user.is_active and user.is_staff


# ----- 2. OTP -----


def get_pending(session):
    """OTP 대기 정보. 없거나 5분이 지났으면 None"""
    pending = session.get(PENDING)
    if pending is None or time.time() - pending["at"] >= PENDING_SECONDS:
        return None
    return pending


def check_otp(request, code):
    """번호가 맞으면 관리자 세션을 시작하고 관리자를 돌려준다.

    번호 확인, 사용한 번호 저장, 대기 상태 소모, 세션 시작을 한 트랜잭션에서 한다.
    실패도 저장해야 하므로 오류는 트랜잭션이 끝난 뒤에 보낸다.
    """
    pending = get_pending(request.session)
    if pending is None:
        raise ApiError(401, "AUTH_REQUIRED")
    try:
        with transaction.atomic():
            user, error = use_otp(request, pending["user"], code)
    except admin_otp.KeyUnavailable as cause:
        # 암호화 키 문제. 틀린 것으로 세지 않고 아무도 통과시키지 않는다.
        logger.error("Admin OTP refused: %s", str(cause))  # admin_otp.py에 적은 문구
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from cause
    if error:
        raise error
    return user


def use_otp(request, user_id, code):
    """(관리자, None)이나 (None, 오류)를 돌려준다. check_otp()의 트랜잭션 안에서만 부른다."""
    user = lock_user(User(pk=user_id))
    # 기다리는 동안 다른 요청이 대기 상태를 썼거나 로그아웃했을 수 있어 DB에서 다시 읽는다.
    pending = get_pending(type(request.session)(request.session.session_key))
    otp = AdminOtp.objects.select_for_update().filter(user=user).first()
    if pending is None:
        return None, ApiError(401, "AUTH_REQUIRED")
    if (
        otp is None
        or pending["otp"] != otp.pk
        or pending["password"] != user.get_session_auth_hash()
        or not can_log_in(user)
    ):
        end_session(request)
        return None, ApiError(401, "AUTH_REQUIRED")
    if otp.is_locked:
        return None, ApiError(403, "OTP_LOCKED")

    # 관리자마다 세므로 다시 로그인하거나 다른 탭, 다른 기기에서 해도 이어진다.
    attempt = login_limits.begin_attempt(request, str(user.pk), kind="otp")
    success = admin_otp.check_code(otp, code)
    login_limits.finish_attempt(attempt, success)
    if not success:
        admin_log.write("otp_failed", False, admin=user, request=request)
        if otp.is_locked:
            admin_log.write("otp_locked", admin=user, target=user, request=request)
        return None, ApiError(401, "INVALID_CREDENTIALS")

    start_session(request, user, otp)
    admin_log.write("login", admin=user, request=request)
    return user, None


def start_session(request, user, otp):
    """OTP까지 통과한 관리자의 세션을 시작한다. 세션 번호가 새로 바뀌고 대기 세션은 지워진다."""
    del request.session[PENDING]
    login(request, user, backend=MEMBER_BACKEND)  # 로그인 시각도 저장된다. (auth.py)
    django_otp.login(request, otp)  # is_verified()가 참이 된다.
    request.session[ACTIVE_AT] = request.session[LOGIN_AT]
    expire_at(request.session, request.session[LOGIN_AT] + MAX_SECONDS)
    request.session.save()
    UserSession.objects.purge_and_list(user)
    UserSession.objects.create_from_request(request)


def get_end_time(request):
    """활동해도 늘어나지 않는 로그인 종료 시각"""
    return datetime.fromtimestamp(request.session[LOGIN_AT] + MAX_SECONDS, UTC)


# ----- 3. 요청마다 확인 -----


def is_allowed(request):
    """OTP까지 통과한 관리자의 세션이고, 지금도 관리자인지. OTP를 초기화하면 거짓이 된다."""
    return (
        request.session.get(KIND) == ADMIN
        and can_log_in(request.user)
        and request.user.is_verified()
    )


def is_expired(login_at, active_at):
    """로그인한 지 4시간이 지났거나 15분 동안 쓰지 않았는지"""
    now = time.time()
    return now - login_at >= MAX_SECONDS or now - active_at >= IDLE_SECONDS


def is_still_allowed(request):
    """세션, 관리자, OTP를 DB에서 다시 읽고, 처리하는 사이에 만료되지 않았는지도 확인한다."""
    fresh = HttpRequest()
    fresh.session = type(request.session)(request.session.session_key)
    fresh.user = get_user(fresh)  # 끝난 세션, 바뀐 비밀번호, 막힌 계정이면 로그인하지 않은 사용자
    OTPMiddleware(lambda _: None)(fresh)  # is_verified()를 붙인다.
    if fresh.user != request.user or not is_allowed(fresh):
        return False
    # 사람이 보낸 지금 요청의 활동 시각은 응답할 때 저장되므로 아직 DB에 없다.
    active_at = max(fresh.session[ACTIVE_AT], request.session[ACTIVE_AT])
    return not is_expired(fresh.session[LOGIN_AT], active_at)


@contextmanager
def lock_request(view):
    """관리자 API는 이 안에서 저장한다. 관리자를 잠그고 세션, 권한, OTP를 DB에서 다시 확인한다.

    요청을 시작할 때 한 확인만 믿으면, 기다리는 동안 권한이 해제된 관리자의 요청이 저장될 수 있다.
    회원 API의 auth.lock_request()와 같은 역할이다.
    """
    request = view.request._request
    with transaction.atomic():
        lock_user(request.user)
        if not is_still_allowed(request):
            raise ApiError(401, "AUTH_REQUIRED")
        yield


def save_log(view, action, success=True, target=None):
    """관리자가 한 일을 기록한다. 기록하지 못하면 오류가 나서 조회한 내용도 보내지 않는다."""
    with lock_request(view):
        admin_log.write(
            action, success, admin=view.request.user, target=target, request=view.request
        )


class AdminAuthentication(SessionAuthentication):
    """관리자 API의 로그인 확인. 관리자 쿠키만 읽는다. (config/sessions.py)"""

    def authenticate(self, request):
        found = super().authenticate(request)  # CSRF도 여기서 검사한다.
        if found is None:
            return None
        session = request.session
        if not is_allowed(request._request) or is_expired(session[LOGIN_AT], session[ACTIVE_AT]):
            end_session(request._request)
            return None
        # 화면이 스스로 보낸 요청은 활동으로 치지 않는다.
        if request.headers.get("X-Background") != "1":
            session[ACTIVE_AT] = int(time.time())
        request._request.used_admin_login = True  # 응답하기 직전에 다시 확인한다. (AdminView)
        return found


class Admin(BasePermission):
    """관리자: OTP까지 통과해야 쓸 수 있다."""

    def has_permission(self, request, view):
        if request.user and request.user.is_authenticated:
            return True
        if get_pending(request.session):
            raise ApiError(403, "OTP_REQUIRED")
        return False


class PasswordPassed(BasePermission):
    """비밀번호를 통과한 관리자: OTP를 통과하기 전이어도 쓸 수 있다."""

    def has_permission(self, request, view):
        return bool(
            get_pending(request.session) or (request.user and request.user.is_authenticated)
        )


class AdminView(APIView):
    """관리자 API는 모두 이 클래스로 만든다. 권한을 적지 않으면 OTP까지 통과한 관리자만 쓸 수 있다."""

    authentication_classes = [AdminAuthentication]
    permission_classes = [Admin]

    def finalize_response(self, request, response, *args, **kwargs):
        """처리하는 사이에 권한이 해제됐거나 로그인이 끝났으면, 만든 응답을 버리고 401을 보낸다.

        자동 새로고침은 세션을 저장하지 않아 끝난 세션을 알 수 없으므로 여기서 확인한다.
        저장하는 API는 이미 저장한 뒤라서 이것만으로는 부족하다. lock_request() 안에서 저장한다.
        """
        original = getattr(request, "_request", request)
        # 로그아웃이나 다시 로그인처럼 이 API가 스스로 끝낸 세션은 확인하지 않는다.
        is_same_login = ACTIVE_AT in original.session
        if getattr(original, "used_admin_login", False) and is_same_login:
            if not is_still_allowed(original):
                response = Response(error_body("AUTH_REQUIRED", "Login is required."), status=401)
        return super().finalize_response(request, response, *args, **kwargs)
