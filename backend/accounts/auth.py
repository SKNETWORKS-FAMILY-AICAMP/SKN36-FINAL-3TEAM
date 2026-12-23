"""회원 세션과 접근 권한 (docs/policies/api.md 2장, security.md 1장)"""

import time

from allauth.usersessions.models import UserSession
from django.contrib.auth import login, logout
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from rest_framework.permissions import BasePermission

from config.api import ApiError, SessionAuthentication

from .consents import get_missing_kinds

LOGIN_AT = "login_at"
MAX_LOGIN_SECONDS = 365 * 24 * 60 * 60  # 계속 써도 1년마다 다시 로그인한다.
MEMBER_BACKEND = "django.contrib.auth.backends.ModelBackend"


# ----- 세션 시작과 끝 -----


@receiver(user_logged_in)
def save_login_time(sender, request, user, **kwargs):
    """어떤 방법으로 로그인하든 로그인 시각을 세션에 남긴다. 1년 제한에 쓴다."""
    request.session[LOGIN_AT] = int(time.time())


def start_session(request, user):
    """회원을 로그인시키고 세션 목록에 등록한다.

    login()만으로는 세션 목록에 남지 않아 "모든 기기 로그아웃"에서 빠진다.
    """
    end_session(request)
    login(request, user, backend=MEMBER_BACKEND)
    # 목록에 넣기 전에 저장한다. 저장 전이면 다른 기기의 로그인이 아래 정리에서 지울 수 있다.
    request.session.save()
    UserSession.objects.purge_and_list(user)  # 만료된 세션을 목록에서 뺀다.
    UserSession.objects.create_from_request(request)


def end_session(request):
    """지금 기기의 세션과 세션 목록의 줄을 지운다."""
    if request.session.session_key:
        UserSession.objects.filter(session_key=request.session.session_key).delete()
    logout(request)


# ----- 요청마다 확인 -----


def is_admin(user):
    """회원 로그인과 회원 API에서 거절할 계정. 둘 중 하나만 켜져 있어도 관리자로 본다."""
    return user.is_staff or user.is_superuser


class MemberAuthentication(SessionAuthentication):
    """회원 API의 로그인 확인. 관리자 계정과 로그인한 지 1년이 지난 세션은 받지 않는다.

    90일 만료는 Django가 확인한다. (settings.py의 SESSION_COOKIE_AGE)
    """

    def authenticate(self, request):
        found = super().authenticate(request)  # CSRF도 여기서 검사한다.
        if found is None or is_admin(found[0]):
            return None
        login_at = request.session.get(LOGIN_AT)
        # 로그인 시각을 모르면 1년이 지났는지 알 수 없으므로 다시 로그인하게 한다.
        if login_at is None or time.time() - login_at >= MAX_LOGIN_SECONDS:
            end_session(request._request)
            return None
        return found


# ----- 권한. 이름은 api.md 2장의 표와 같다 -----


class LoggedIn(BasePermission):
    """로그인: 약관에 동의하지 않았거나 탈퇴 중이어도 쓸 수 있다."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class BeforeConsent(LoggedIn):
    """동의 전 가능: 약관에 동의하지 않아도 쓸 수 있다."""

    # TODO(LATER): 탈퇴 API를 만들 때 탈퇴 중인 회원을 403 ACCOUNT_DELETION_PENDING으로 거절


class Member(BeforeConsent):
    """회원: 약관과 개인정보에 모두 동의해야 쓸 수 있다. 권한을 적지 않은 API의 기본값"""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        missing = get_missing_kinds(request.user)
        if missing:
            raise ApiError(403, "CONSENT_REQUIRED", details={"kinds": missing})
        return True
