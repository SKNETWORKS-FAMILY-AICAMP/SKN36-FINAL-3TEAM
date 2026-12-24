"""/api/v1 공통 설정 검사: 로그인 확인, CSRF, 오류 형식"""

import io
import logging
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import include, path
from rest_framework import exceptions, serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.auth import LoggedIn
from config.api import ApiError
from config.urls import handler500  # noqa: F401  아래 시험용 주소에서도 같은 500 처리를 쓴다.

User = get_user_model()
JSON = "application/json"


# ----- 시험에만 쓰는 API -----


class LanguageSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=["en", "ko", "zh"])


class PrivateView(APIView):
    """로그인한 회원이 쓰는 API"""

    permission_classes = [LoggedIn]

    def get(self, request):
        return Response({"id": str(request.user.pk)})

    post = get


class PublicView(APIView):
    """로그인 전에 쓰는 API"""

    permission_classes = [AllowAny]

    def post(self, request):
        LanguageSerializer(data=request.data).is_valid(raise_exception=True)
        return Response({"saved": True})


ERRORS = {
    "conflict": ApiError(409, "INVALID_STATE", details={"reason": "not_due"}),
    "denied": PermissionDenied(),
    "missing": Http404(),
    "throttled": exceptions.Throttled(wait=30),
    "bug": RuntimeError("secret detail"),
}


class ErrorView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, name):
        raise ERRORS[name]


urlpatterns = [
    path("api/v1/test/private", PrivateView.as_view()),
    path("api/v1/test/public", PublicView.as_view()),
    path("api/v1/test/errors/<name>", ErrorView.as_view()),
    path("", include("config.urls")),
]


@override_settings(ROOT_URLCONF="config.tests")
class ApiTests(TestCase):
    def setUp(self):
        # Django 시험용 클라이언트는 CSRF 검사를 건너뛰므로 켜 준다.
        self.client = Client(enforce_csrf_checks=True, raise_request_exception=False)

    def assertError(self, response, status, code, details=None):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.headers["Content-Type"], JSON)
        body = response.json()
        self.assertEqual(set(body), {"code", "message", "details"})
        self.assertEqual((body["code"], body["details"]), (code, details))

    def login(self, **changes):
        fields = {"member_type": "student", **changes}
        user = User.objects.create_user("UP-TEST-001", **fields)
        self.client.force_login(user)
        return user

    def get_token(self):
        self.client.get("/api/v1/auth/csrf")
        return self.client.cookies["csrftoken"].value

    def post(self, url, data, token=None):
        headers = {"X-CSRFToken": token} if token else {}
        return self.client.post(url, data, content_type=JSON, headers=headers)

    # ----- 로그인 확인 -----

    def test_login_is_required(self):
        response = self.client.get("/api/v1/test/private")
        self.assertError(response, 401, "AUTH_REQUIRED")

    def test_session_member_is_recognized(self):
        user = self.login()
        response = self.client.get("/api/v1/test/private")
        self.assertEqual(response.json(), {"id": str(user.pk)})

    def test_deactivated_member_is_rejected(self):
        user = self.login()
        user.is_active = False
        user.save()
        response = self.client.get("/api/v1/test/private")
        self.assertError(response, 401, "AUTH_REQUIRED")

    # ----- CSRF -----

    def test_csrf_cookie_is_readable_by_the_page(self):
        response = self.client.get("/api/v1/auth/csrf")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(response.cookies["csrftoken"]["httponly"])

    def test_csrf_is_checked_before_login(self):
        data = {"language": "en"}
        response = self.post("/api/v1/test/public", data)
        self.assertError(response, 403, "CSRF_FAILED")
        response = self.post("/api/v1/test/public", data, "wrong")
        self.assertError(response, 403, "CSRF_FAILED")
        response = self.post("/api/v1/test/public", data, self.get_token())
        self.assertEqual(response.json(), {"saved": True})

    def test_csrf_is_checked_after_login(self):
        self.login()
        response = self.post("/api/v1/test/private", {})
        self.assertError(response, 403, "CSRF_FAILED")
        response = self.post("/api/v1/test/private", {}, self.get_token())
        self.assertEqual(response.status_code, 200)

    # ----- 오류 형식 -----

    def test_validation_error_names_the_field_without_the_input(self):
        token = self.get_token()
        response = self.post("/api/v1/test/public", {}, token)
        self.assertError(response, 400, "VALIDATION_ERROR", {"language": "required"})
        response = self.post("/api/v1/test/public", {"language": "my-input"}, token)
        self.assertError(
            response, 400, "VALIDATION_ERROR", {"language": "invalid_choice"}
        )
        self.assertNotContains(response, "my-input", status_code=400)

    def test_broken_json(self):
        response = self.post("/api/v1/test/public", "{", self.get_token())
        self.assertError(response, 400, "VALIDATION_ERROR")

    def test_errors_use_the_common_format(self):
        for name, status, code, details in [
            ("conflict", 409, "INVALID_STATE", {"reason": "not_due"}),
            ("denied", 403, "FORBIDDEN", None),
            ("missing", 404, "NOT_FOUND", None),
            ("throttled", 429, "RATE_LIMITED", None),
        ]:
            with self.subTest(name):
                response = self.client.get(f"/api/v1/test/errors/{name}")
                self.assertError(response, status, code, details)
        self.assertEqual(response.headers["Retry-After"], "30")

    def test_server_error_hides_the_cause(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        response = self.client.get("/api/v1/test/errors/bug")
        self.assertError(response, 500, "SERVER_ERROR")
        self.assertNotContains(response, "secret detail", status_code=500)

    def test_unknown_address_and_trailing_slash(self):
        for url in ["/api/v1/unknown", "/api/v1/auth/csrf/"]:
            with self.subTest(url):
                self.assertError(self.client.get(url), 404, "NOT_FOUND")

    def test_wrong_method(self):
        response = self.post("/api/v1/auth/csrf", {}, self.get_token())
        self.assertError(response, 405, "METHOD_NOT_ALLOWED")


class ServerLogTests(SimpleTestCase):
    def test_nothing_after_the_question_mark_is_logged(self):
        """runserver가 요청마다 남기는 줄. Google의 code와 state, 녹음 임시 주소의 토큰이 남으면 안 된다."""
        output = io.StringIO()
        [handler] = logging.getLogger("django.server").handlers
        with patch.object(handler, "stream", output):
            for line in [
                "GET /api/v1/auth/google/callback?code=SECRET&state=SECRET HTTP/1.1",
                "GET /api/v1/dev/recordings?token=SECRET?SECRET HTTP/1.1",
                "GET /my?SECRET SECRET",
                "GET /api/v1/auth/session HTTP/1.1",
            ]:
                for status in [200, 404, 500]:
                    logging.getLogger("django.server").log(
                        logging.INFO, '"%s" %s %s', line, str(status), "15",
                        extra={"status_code": status, "server_time": "now"},
                    )  # fmt: skip
        text = output.getvalue()
        self.assertNotIn("SECRET", text)
        self.assertEqual(text.count("/api/v1/auth/google/callback?... HTTP/1.1"), 3)
        self.assertEqual(text.count('"GET /api/v1/auth/session HTTP/1.1" 200 15'), 1)
        self.assertEqual(len(text.splitlines()), 12)
