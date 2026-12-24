"""/api/v1 공통 설정 검사: 로그인 확인, CSRF, 오류 형식"""

import ast
import io
import logging
import os
import subprocess
import sys
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import include, path, resolve
from rest_framework import exceptions, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.auth import LoggedIn
from config.api import ApiError
from config.logs import ALLOWED_TEXTS, ErrorFormatter
from config.urls import handler500  # noqa: F401  아래 시험용 주소에서도 같은 500 처리를 쓴다.

User = get_user_model()
JSON = "application/json"
PRIVATE = "secret@example.com"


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


class FormView(PublicView):
    """녹음 제출처럼 파일을 함께 받는 API"""

    parser_classes = [MultiPartParser]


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
    path("api/v1/test/form", FormView.as_view()),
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

    def test_very_deep_json(self):
        response = self.post("/api/v1/test/public", "[" * 100_000 + "]" * 100_000, self.get_token())
        self.assertError(response, 400, "VALIDATION_ERROR")

    def test_too_large_body(self):
        token, data = self.get_token(), {"language": "a" * 200}
        with self.settings(DATA_UPLOAD_MAX_MEMORY_SIZE=100):
            response = self.post("/api/v1/test/public", data, token)
            self.assertError(response, 413, "REQUEST_TOO_LARGE")
            response = self.client.post("/api/v1/test/form", data)
            self.assertError(response, 413, "REQUEST_TOO_LARGE")
        with self.settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=1):
            response = self.client.post("/api/v1/test/form", {"a": 1, "b": 2})
            self.assertError(response, 400, "VALIDATION_ERROR")

    def test_responses_are_never_stored(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.login()
        for url in ["test/private", "auth/csrf", "auth/google/signup", "test/errors/conflict", "test/errors/bug", "unknown"]:
            with self.subTest(url):
                response = self.client.get(f"/api/v1/{url}")
                self.assertEqual(response.headers["Cache-Control"], "private, no-store")
                self.assertNotIn("Expires", response.headers)
        response = self.post("/api/v1/test/private", {})  # 403
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")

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

    def test_database_error_log_hides_member_data(self):
        """PostgreSQL은 저장하지 못한 줄의 값을 오류 문구에 모두 적는다."""
        user = User(username="UP-SECRET", email="secret@example.com", first_name="Secret")
        user.set_password("secret-pass-1")
        try:
            with transaction.atomic():
                user.save()  # member_type이 없어 DB가 거절한다.
        except IntegrityError as error:
            cause = error
        self.assertIn("secret@example.com", str(cause))
        log = ErrorFormatter().formatException((type(cause), cause, cause.__traceback__))
        self.assertIn("django.db.utils.IntegrityError", log)
        self.assertIn("test_database_error_log_hides_member_data", log)
        for value in ["UP-SECRET", "example.com", "Secret", user.password]:
            self.assertNotIn(value, log)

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

    def write(self, name, message, *args, **extra):
        """운영 로그에 적히는 한 줄"""
        record = logging.getLogger(name).makeRecord(
            name, logging.ERROR, __file__, 10, message, args, None, extra=extra
        )
        logging.Formatter().format(record)
        record.exc_text = PRIVATE  # 다른 형식으로 먼저 만들어 둔 오류 문구
        record.stack_info = PRIVATE  # 로그를 남길 때 따로 넘긴 호출 위치 문구
        before = (record.msg, record.args)
        text = ErrorFormatter().format(record)
        self.assertEqual((record.msg, record.args), before)  # 다른 곳에서도 쓰는 원래 기록은 그대로다.
        self.assertIn(f"{__file__}:10", text)  # 숨겨도 코드에서 찾을 수 있다.
        return text

    def test_only_allowed_messages_are_logged(self):
        allowed = "Recording was not settled: %s"
        error = ValueError(PRIVATE)
        for name in ["accounts.views", "practice.attempts", "django.db.backends.base", "django.security", "psycopg", "x"]:
            for message, args in [
                (f"Not saved: {PRIVATE}", ()),
                ("Not saved: %s", (PRIVATE,)),
                ("Not saved: %s", (error,)),
                ("Not saved: %(email)s", ({"email": PRIVATE},)),
                (error, ()),
                (allowed, (PRIVATE,)),
                (allowed, ([PRIVATE],)),
                (allowed, ({"email": PRIVATE},)),
                (f"{allowed} {PRIVATE}", (error,)),
            ]:
                with self.subTest(name=name, message=message, args=args):
                    text = self.write(name, message, *args)
                    self.assertNotIn("secret", text)
                    self.assertIn("(hidden)", text)
            for value in [error, ValueError]:  # 오류는 종류만 남는다.
                self.assertTrue(self.write(name, allowed, value).endswith(" Recording was not settled: ValueError"))
        # 값의 수가 맞지 않으면 Python은 문구와 값을 모두 터미널에 적는다.
        record = logging.LogRecord("x", logging.ERROR, __file__, 10, allowed, (PRIVATE, PRIVATE), None)
        self.assertTrue(ErrorFormatter().format(record).endswith(" (hidden)"))

    def test_request_address_is_logged_as_a_pattern(self):
        """주소에는 회원이 적은 값이 들어갈 수 있어 urls.py에 적은 모양만 남긴다."""
        request = RequestFactory().post(f"/api/v1/test/errors/{PRIVATE}?email={PRIVATE}")
        extra = {"request": request, "status_code": 500}
        self.assertTrue(self.write("django.request", "Error: %s", request.path, **extra).endswith(" POST (hidden) 500"))
        request.resolver_match = resolve(request.path, "config.tests")
        self.assertTrue(
            self.write("django.request", "Error: %s", request.path, **extra).endswith(
                " POST /api/v1/test/errors/<name> 500"
            )
        )
        request.method = PRIVATE
        for values in [extra, {**extra, "status_code": PRIVATE}, {}]:
            self.assertNotIn("secret", self.write("django.request", f"Error: {PRIVATE}", **values))

    def test_our_messages_are_allowed(self):
        """허용하지 않은 문구는 운영에서 숨겨진다. 실패하면 config/logs.py의 ALLOWED_TEXTS를 맞춘다."""
        used = set()
        for folder in ["accounts", "practice"]:
            for path in (settings.BASE_DIR / folder).glob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.Call) and ast.unparse(node.func).startswith("logger."):
                        used.add(ast.literal_eval(node.args[0]))
        self.assertTrue(used)
        self.assertLessEqual(used, ALLOWED_TEXTS)

    def test_production_errors_leave_the_place_but_not_the_values(self):
        """설정은 서버를 켤 때 정해지므로 DEBUG를 끈 새 프로그램에서 확인한다."""
        code = """
import logging, django
django.setup()
secret = "SEC" + "RET"
def save():
    try:
        raise ValueError(secret)
    except ValueError:
        raise KeyError(secret)
try:
    save()
except KeyError:
    logging.getLogger("django.request").error("Internal Server Error: %s", "/" + secret, exc_info=True)
logging.getLogger("django.request").warning("Not Found: /api/v1/none")
logging.getLogger("accounts.views").error("Deletion code was not sent: %s", secret)
"""
        env = {**os.environ, "DJANGO_DEBUG": "False", "DJANGO_SETTINGS_MODULE": "config.settings"}
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        log = result.stderr
        self.assertIn("ERROR django.request <string>:13 (hidden)", log)
        for part in ["in save", "builtins.KeyError", "Caused by:", "builtins.ValueError"]:
            self.assertIn(part, log)
        self.assertEqual(log.count("Deletion code was not sent: (hidden)"), 1)
        self.assertNotIn("SECRET", log)
        self.assertNotIn("Not Found", log)
