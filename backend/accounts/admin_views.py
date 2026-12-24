"""관리자 로그인 API (docs/policies/api.md 7장)"""

from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import admin_auth, auth
from .serializers import AdminLoginSerializer, OtpSerializer
from .views import read


def session_info(request, user):
    return {
        "admin": {"id": str(user.pk), "displayName": user.first_name or f"Admin {user.pk}"},
        "expiresAt": admin_auth.get_end_time(request),
    }


class AdminLoginView(admin_auth.AdminView):
    """POST /admin/auth/login: 이메일과 비밀번호 확인"""

    permission_classes = [AllowAny]

    def post(self, request):
        data = read(AdminLoginSerializer, request.data)
        admin_auth.check_password(request._request, **data)
        return Response({"otpRequired": True})


class AdminOtpView(admin_auth.AdminView):
    """POST /admin/auth/otp: OTP 확인"""

    permission_classes = [admin_auth.PasswordPassed]

    def post(self, request):
        code = read(OtpSerializer, request.data)["code"]
        user = admin_auth.check_otp(request._request, code)
        return Response(session_info(request, user))


class AdminSessionView(admin_auth.AdminView):
    """GET /admin/auth/session: 로그인 상태"""

    def get(self, request):
        return Response(session_info(request, request.user))


class AdminLogoutView(admin_auth.AdminView):
    """POST /admin/auth/logout: 지금 기기만 로그아웃"""

    permission_classes = [admin_auth.PasswordPassed]

    def post(self, request):
        auth.end_session(request._request)
        return Response(status=204)
