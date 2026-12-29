"""로그인, 동의, 설정, 탈퇴 API (docs/policies/api.md 3장, 6장)"""

import logging

from django.contrib.auth import authenticate
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError
from practice import attempts

from . import auth, consents, deletion, deletion_code, google, login_limits, mailer
from .models import User
from .serializers import (
    CodeSerializer,
    ConsentSerializer,
    CurrentConsentSerializer,
    LoginSerializer,
    PasswordSerializer,
    SettingsSerializer,
    SignupSerializer,
)

logger = logging.getLogger(__name__)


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


# ----- Google. 화면 이동 요청은 JSON 대신 이동할 곳을 보낸다 -----


@require_POST
def start_google_login(request):
    """POST /auth/google/start: Google 화면으로 이동"""
    return google.start(request, request.POST.get("next"))


@require_GET
def finish_google_login(request):
    """GET /auth/google/callback: Google이 회원의 브라우저를 돌려보내는 주소"""
    return google.callback(request)


class GoogleSignupView(APIView):
    """/auth/google/signup: 가입 대기 확인(GET), 가입 완료(POST), 그만두기(DELETE)"""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(google.describe_pending(request.session))

    def post(self, request):
        if google.get_pending(request.session) is None:
            raise ApiError(409, "INVALID_STATE")
        data = read(SignupSerializer, request.data)
        member = google.sign_up(request._request, data["language"], data["consents"])
        return Response(session_info(member), status=201)

    # TODO(PENDING): 화면이 이미 쓰는 임시 주소. 가입을 그만두는 주소가 확정되면 맞춰서 수정
    def delete(self, request):
        google.cancel(request.session)
        return Response(status=204)


# ----- 동의 -----


class CurrentConsentsView(APIView):
    """GET /consents/current: 지금 적용 중인 동의 문구"""

    permission_classes = [AllowAny]

    def get(self, request):
        query = read(CurrentConsentSerializer, request.query_params)
        versions = consents.get_current_versions(with_text=True)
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
            attempts.stop_all(request.user, attempts.Reason.CONSENT_WITHDRAWN)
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
        if request.user.member_type != User.MemberType.GENERAL:
            raise ApiError(409, "INVALID_STATE")
        if not mailer.is_ready():
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Email is not set up.")
        with auth.lock_request(self) as session:
            user = request.user
            email = deletion_code.get_verified_email(user)
            if not mailer.can_send_to(email):  # 코드를 만들기 전이라 발송 횟수에 들어가지 않는다.
                logger.warning("Deletion code refused: EMAIL_ALLOWED_RECIPIENTS does not have the address.")
                raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Email is not allowed on this server.")
            row, code = deletion_code.issue(user, session.session_key)
        # 보내는 동안 회원 줄을 잠그지 않도록 저장한 뒤에 보낸다.
        try:
            mailer.send_deletion_code(email, code, user.language)
        except Exception as error:
            deletion_code.cancel(row)
            logger.error("Deletion code was not sent: %s", type(error))
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Email was not sent.") from None
        name, _, domain = email.rpartition("@")
        return Response(
            {"maskedEmail": f"{name[:1]}***@{domain}", "expiresAt": row.expires_at}, status=202
        )


class DeletionReauthView(APIView):
    """POST /me/deletion/reauth: 탈퇴 전 본인 확인"""

    permission_classes = [auth.BeforeConsent]

    def post(self, request):
        user = request.user
        if user.member_type != User.MemberType.STUDENT:
            return self.check_code(request)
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

    def check_code(self, request):
        code = read(CodeSerializer, request.data)["code"]
        with auth.lock_request(self) as session:
            row, error = deletion_code.use(request.user, session.session_key, code)
            if error is None:
                expires_at = deletion.save_reauth(request.session, request.user, row)
        if error:
            raise error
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
