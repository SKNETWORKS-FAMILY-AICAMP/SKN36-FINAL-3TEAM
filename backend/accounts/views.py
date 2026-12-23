"""로그인, 동의, 설정, 탈퇴 API (docs/policies/api.md 3장, 6장)"""

from django.contrib.auth import authenticate
from django.http import HttpResponseRedirect, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_POST
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError

from . import auth, consents, deletion, login_limits
from .models import User
from .serializers import (
    ConsentSerializer,
    CurrentConsentSerializer,
    LoginSerializer,
    PasswordSerializer,
    SettingsSerializer,
)


def read(serializer_class, data):
    """요청 값을 확인해서 돌려준다. 틀리면 400"""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def session_info(user):
    """회원 상태. 로그인, 세션 확인, 언어 변경, 탈퇴 취소가 같은 모양을 보낸다."""
    if deletion.get_open_request(user):
        # 탈퇴 중에는 탈퇴 중이라는 것만 알리고 회원 정보는 보내지 않는다.
        return {
            "user": None,
            "deletionPending": True,
            "requiredConsents": [],
            "recordingConsentValid": False,
        }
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
        member = None
        if user and user.member_type == User.MemberType.STUDENT and not auth.is_admin(user):
            # 확인하는 사이에 회원 정보가 바뀌었으면 None
            member = auth.start_session(request._request, user)
        login_limits.finish_attempt(attempt, member is not None)
        if member is None:
            raise ApiError(401, "INVALID_CREDENTIALS")
        return Response(session_info(member))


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
        with auth.lock_request(self):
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
        with auth.lock_request(self):
            consents.withdraw_recording_consent(request.user)
        return Response({"items": consents.get_consent_status(request.user)})


# ----- 설정 -----


class SettingsView(APIView):
    """PATCH /me/settings: 언어 변경"""

    permission_classes = [auth.BeforeConsent]

    def patch(self, request):
        language = read(SettingsSerializer, request.data)["language"]
        with auth.lock_request(self):
            request.user.language = language
            request.user.save(update_fields=["language"])
        return Response(session_info(request.user))


# ----- 탈퇴 -----


class DeletionEmailCodeView(APIView):
    """POST /me/deletion/email-code: Google 회원에게 이메일 코드 보내기"""

    permission_classes = [auth.BeforeConsent]

    def post(self, request):
        if request.user.member_type == User.MemberType.STUDENT:
            raise ApiError(409, "INVALID_STATE")
        # TODO(LATER): Google 로그인과 이메일 발송을 연결하면 코드를 보냄
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE")


class DeletionReauthView(APIView):
    """POST /me/deletion/reauth: 탈퇴 전 본인 확인"""

    permission_classes = [auth.BeforeConsent]

    def post(self, request):
        user = request.user
        if user.member_type != User.MemberType.STUDENT:
            # TODO(LATER): Google 로그인과 이메일 발송을 연결하면 6자리 코드를 확인
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE")
        password = read(PasswordSerializer, request.data)["password"]
        # 로그인과 횟수를 합쳐 센다. 따로 세면 여기서 비밀번호를 더 시도할 수 있다.
        attempt = login_limits.begin_attempt(request._request, user.username)
        success = user.check_password(password)
        login_limits.finish_attempt(attempt, success)
        if not success:
            raise ApiError(401, "INVALID_CREDENTIALS")
        with auth.lock_request(self):  # 확인하는 사이에 비밀번호나 권한이 바뀌었으면 거절
            expires_at = deletion.save_reauth(request.session, user)
        return Response({"reauthenticated": True, "expiresAt": expires_at})


class DeletionView(APIView):
    """/me/deletion: 탈퇴 상태(GET)와 탈퇴 요청(POST)"""

    def get_permissions(self):
        return [auth.LoggedIn() if self.request.method == "GET" else auth.BeforeConsent()]

    def get(self, request):
        # DRF의 Response는 None을 빈 응답으로 보내므로, 요청이 없을 때도 null을 보내게 한다.
        return JsonResponse(deletion.describe(request.user), safe=False)

    def post(self, request):
        with auth.lock_request(self) as session:
            user = request.user
            deletion.request_deletion(user, session)
        auth.end_session(request._request)  # 이 브라우저의 쿠키도 지운다.
        return Response(deletion.describe(user), status=202)


class DeletionCancelView(APIView):
    """POST /me/deletion/cancel: 탈퇴 취소"""

    permission_classes = [auth.LoggedIn]

    def post(self, request):
        with auth.lock_request(self):
            deletion.cancel_deletion(request.user)
        return Response(session_info(request.user))
