"""로그인, 동의, 설정 API (docs/policies/api.md 3장)"""

from django.contrib.auth import authenticate
from django.http import HttpResponseRedirect
from django.middleware.csrf import get_token
from django.views.decorators.http import require_POST
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError

from . import auth, consents, login_limits
from .models import User
from .serializers import (
    ConsentSerializer,
    CurrentConsentSerializer,
    LoginSerializer,
    SettingsSerializer,
)


def read(serializer_class, data):
    """요청 값을 확인해서 돌려준다. 틀리면 400"""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def session_info(user):
    """회원 상태. 로그인, 세션 확인, 언어 변경이 같은 모양을 보낸다."""
    valid = consents.get_valid_kinds(user)
    is_student = user.member_type == User.MemberType.STUDENT
    return {
        "user": {
            "id": str(user.pk),
            "displayName": user.first_name or user.username,
            "memberType": user.member_type,
            "loginMethod": "up" if is_student else "google",
            "language": user.language,
        },
        # TODO(LATER): 탈퇴 API를 만들 때 실제 상태로 바꿈
        "deletionPending": False,
        "requiredConsents": consents.get_missing_kinds(user),
        "recordingConsentValid": consents.Kind.RECORDING_AI in valid,
    }


# ----- 로그인 -----


class CsrfView(APIView):
    """GET /auth/csrf: 화면이 저장 요청에 쓸 CSRF 쿠키를 보낸다."""

    permission_classes = [AllowAny]

    def get(self, request):
        get_token(request._request)
        return Response(status=204)


class LoginView(APIView):
    """POST /auth/login: UP 회원 로그인"""

    permission_classes = [AllowAny]

    def post(self, request):
        data = read(LoginSerializer, request.data)
        attempt = login_limits.begin_attempt(request._request, data["username"])
        # 없는 아이디, 틀린 비밀번호, 쓸 수 없는 계정이면 None
        user = authenticate(request._request, **data)
        # UP 회원만 허용한다. 비밀번호가 맞아도 Google 회원과 관리자는 같은 오류로 거절해
        # 어떤 계정인지 알 수 없게 한다.
        success = (
            user is not None
            and user.member_type == User.MemberType.STUDENT
            and not auth.is_admin(user)
        )
        login_limits.finish_attempt(attempt, success)
        if not success:
            raise ApiError(401, "INVALID_CREDENTIALS")
        auth.start_session(request._request, user)
        return Response(session_info(user))


class LogoutView(APIView):
    """POST /auth/logout: 지금 기기만 로그아웃"""

    permission_classes = [auth.LoggedIn]

    def post(self, request):
        auth.end_session(request._request)
        return Response(status=204)


class SessionView(APIView):
    """GET /auth/session: 회원 상태"""

    permission_classes = [auth.LoggedIn]

    def get(self, request):
        return Response(session_info(request.user))


# ----- Google. 아직 만들지 않았으므로 로그인시키거나 가입시키지 않는다 -----


@require_POST
def start_google_login(request):
    """POST /auth/google/start: 화면 이동 요청이라 JSON 대신 로그인 화면으로 돌려보낸다."""
    # TODO(LATER): Google 로그인을 연결하면 Google 화면으로 이동
    return HttpResponseRedirect("/login?error=google")


class GoogleSignupView(APIView):
    """/auth/google/signup: 가입 대기 중인 사람이 없을 때의 응답만 보낸다."""

    permission_classes = [AllowAny]

    # TODO(LATER): Google 로그인을 연결하면 세션에 저장한 가입 대기 상태로 바꿈
    def get(self, request):
        return Response({"pending": False, "displayName": None, "email": None})

    def post(self, request):
        raise ApiError(409, "INVALID_STATE")


# ----- 동의 -----


class CurrentConsentsView(APIView):
    """GET /consents/current: 지금 적용 중인 동의 문구"""

    permission_classes = [AllowAny]

    def get(self, request):
        query = read(CurrentConsentSerializer, request.query_params)
        versions = consents.get_current_versions()
        kind = query.get("kind")
        needed = [kind] if kind else consents.REQUIRED_KINDS
        # 문구가 없으면 동의를 받을 수 없다. 빈 목록을 보내면 동의할 것이 없다고 오해할 수 있다.
        if not all(item in versions for item in needed):
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Consent text is missing.")
        language = query["language"]
        items = [
            {
                "kind": item,
                "version": versions[item].version,
                "language": language,
                "content": getattr(versions[item], f"content_{language}"),
            }
            for item in ([kind] if kind else consents.Kind.values)
            if item in versions
        ]
        return Response({"items": items})


class ConsentsView(APIView):
    """POST /consents: 여러 동의를 한 번에 저장"""

    permission_classes = [auth.BeforeConsent]

    def post(self, request):
        data = read(ConsentSerializer, request.data)
        consents.save_consents(request.user, data["language"], data["consents"])
        return Response({"items": consents.get_consent_status(request.user)})


class MyConsentsView(APIView):
    """GET /me/consents: 내 동의 상태"""

    permission_classes = [auth.Member]

    def get(self, request):
        return Response({"items": consents.get_consent_status(request.user)})


class WithdrawRecordingView(APIView):
    """POST /me/consents/recording_ai/withdraw: 녹음 동의 철회"""

    permission_classes = [auth.Member]

    def post(self, request):
        consents.withdraw_recording_consent(request.user)
        return Response({"items": consents.get_consent_status(request.user)})


# ----- 설정 -----


class SettingsView(APIView):
    """PATCH /me/settings: 언어 변경"""

    permission_classes = [auth.BeforeConsent]

    def patch(self, request):
        user = request.user
        user.language = read(SettingsSerializer, request.data)["language"]
        user.save(update_fields=["language"])
        return Response(session_info(user))
