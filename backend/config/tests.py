"""/api/v1 공통 설정 검사: 로그인 확인, CSRF, 오류 형식"""

import ast
import io
import json
import logging
import os
import subprocess
import sys
from secrets import token_hex, token_urlsafe
from string import ascii_letters, digits
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.core.management.utils import get_random_secret_key
from django.db import IntegrityError, transaction
from django.http import Http404
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import include, path, resolve
from neo4j.exceptions import AuthError
from rest_framework import exceptions, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.auth import LoggedIn
from accounts.checks import POSTGRES_VALUES
from config.api import ApiError
from config.logs import ALLOWED_TEXTS, ErrorFormatter
from config.urls import handler500  # noqa: F401  아래 시험용 주소에서도 같은 500 처리를 쓴다.
from contents.catalog import catalog_session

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
                "GET /api/v1/practice/attempts/1/recording?token=SECRET?SECRET HTTP/1.1",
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

    @override_settings(
        NEO4J_URI="bolt://private-test.invalid:7687",
        NEO4J_USER="private-test-user",
        NEO4J_PASSWORD="private-test-password",
    )
    def test_catalog_logs_only_the_neo4j_error_type(self):
        message = "Private Neo4j authentication error"
        with (
            patch("contents.catalog.AsyncGraphDatabase.driver", side_effect=AuthError(message)),
            self.assertLogs("contents.catalog", level="WARNING") as logs,
            self.assertRaises(ApiError) as caught,
        ):
            with catalog_session():
                self.fail("The driver should fail before yielding a session.")

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.code, "TEMPORARILY_UNAVAILABLE")
        self.assertEqual(len(logs.records), 1)
        text = ErrorFormatter().format(logs.records[0])
        self.assertTrue(text.endswith(" Content catalog unavailable (AuthError)"), text)
        for value in (message, settings.NEO4J_URI, settings.NEO4J_USER, settings.NEO4J_PASSWORD):
            self.assertNotIn(value, text)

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
        for folder in ["accounts", "contents", "practice"]:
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


class ServerSettingsTests(SimpleTestCase):
    """개발과 운영에서 달라지는 설정. 설정은 서버를 켤 때 정해지므로 새 프로그램에서 읽는다."""

    HTTPS = {"SECURE_SSL_REDIRECT": True, "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https")}

    def read(self, debug, **values):
        """서버를 켰을 때의 설정. 켜지지 않으면 오류 문구"""
        code = """
import json
from django.conf import settings
names = ["ALLOWED_HOSTS", "SECURE_SSL_REDIRECT", "SECURE_PROXY_SSL_HEADER", "SECURE_HSTS_SECONDS", "SESSION_COOKIE_SECURE"]
sites = [settings.MEMBER_HOSTS, settings.ADMIN_HOSTS, settings.ALLOWED_HOSTS, settings.SEPARATE_SITES]
print(json.dumps([getattr(settings, name) for name in names] + [settings.DATABASES["default"]["OPTIONS"], sites]))
"""
        # 내 컴퓨터의 .env에 적은 값이 섞이지 않게 모두 정해 준다.
        empty = dict.fromkeys(["ALLOWED_HOSTS", "ADMIN_HOSTS", "TRUST_PROTO_HEADER", "POSTGRES_SSLROOTCERT"], "")
        env = {
            **os.environ, **empty, "HSTS_SECONDS": "3600", "DJANGO_DEBUG": str(debug),
            "DJANGO_SETTINGS_MODULE": "config.settings", **values,
        }  # fmt: skip
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True
        )
        return result.stderr if result.returncode else json.loads(result.stdout)

    def test_development_stays_as_it_was(self):
        self.assertEqual(self.read(True)[:-1], [[], False, None, 0, False, {}])

    def test_production(self):
        """아무것도 적지 않아도 안전한 쪽이다. 주소를 적기 전에는 모든 요청을 거절한다."""
        self.assertEqual(
            self.read(False)[:-1], [[], True, None, 3600, True, {"sslmode": "verify-full", "sslrootcert": ""}]
        )
        self.assertEqual(
            self.read(
                False, ALLOWED_HOSTS="app.example.com, www.example.com", TRUST_PROTO_HEADER="True",
                HSTS_SECONDS="0", POSTGRES_SSLROOTCERT="/etc/db ca.pem",
            )[:-1],
            [
                ["app.example.com", "www.example.com"], True, ["HTTP_X_FORWARDED_PROTO", "https"], 0, True,
                {"sslmode": "verify-full", "sslrootcert": "/etc/db ca.pem"},
            ],
        )  # fmt: skip

    def test_wrong_values_stop_the_server(self):
        for values in [
            {"ALLOWED_HOSTS": "*"},
            {"ALLOWED_HOSTS": "app.example.com,.example.com"},
            {"HSTS_SECONDS": "1h"},
        ]:
            with self.subTest(values):
                error = self.read(False, **values)
                self.assertIn("ImproperlyConfigured", error)
                self.assertIn(next(iter(values)), error)

    def test_http_goes_to_https(self):
        with self.settings(ALLOWED_HOSTS=["app.example.com"], SECURE_HSTS_SECONDS=3600, **self.HTTPS):
            client = Client(headers={"host": "app.example.com"})
            response = client.get("/api/health/")
            self.assertEqual((response.status_code, response["Location"]), (301, "https://app.example.com/api/health/"))
            response = client.get("/api/health/", headers={"x-forwarded-proto": "https"})
            self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))
            self.assertEqual(response["Strict-Transport-Security"], "max-age=3600")
            for host in ["evil.example.com", "10.0.0.5"]:
                response = client.get("/api/health/", headers={"host": host, "x-forwarded-proto": "https"})
                self.assertEqual(response.status_code, 400)

    def test_load_balancer_health_check(self):
        """로드밸런서는 내부 IP와 http로 물어본다. DB를 쓰면 SimpleTestCase가 실패한다."""
        with self.settings(ALLOWED_HOSTS=["app.example.com"], **self.HTTPS):
            client = Client(headers={"host": "10.0.0.5:8000"})
            for method in [client.get, client.head]:
                response = method("/healthz")
                self.assertEqual((response.status_code, response["Cache-Control"]), (200, "no-store"))
                self.assertFalse(response.cookies)
            self.assertEqual(client.get("/healthz").content, b"ok")
            # 이 주소의 조회만 확인을 거치지 않는다.
            for path in ["/healthz/", "/healthz/x", "//healthz", "/api/health/", "/api/v1/auth/session", "/"]:
                with self.subTest(path):
                    self.assertEqual(client.get(path).status_code, 400)
            self.assertEqual(client.post("/healthz").status_code, 400)

    def test_header_is_ignored_unless_it_is_trusted(self):
        with self.settings(ALLOWED_HOSTS=["app.example.com"], SECURE_SSL_REDIRECT=True):
            client = Client(headers={"host": "app.example.com", "x-forwarded-proto": "https"})
            self.assertEqual(client.get("/api/health/").status_code, 301)


@override_settings(
    DEBUG=False, MEMBER_HOSTS=["app.example.com"], ADMIN_HOSTS=["admin.example.com"],
    POSTGRES_SSLROOTCERT=__file__, SECRET_KEY=token_hex(40),
    OTP_ENCRYPTION_KEYS=[Fernet.generate_key().decode()], ALLAUTH_TRUSTED_PROXY_COUNT=2,
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret",
    GOOGLE_CALLBACK_URL="https://app.example.com/api/v1/auth/google/callback",
    APP_ENV="production", TEST_DATA_HOST="", TEST_DATA_DB="", EMAIL_SENDER="ses", EMAIL_ALLOWED_RECIPIENTS=["*"],
    DEFAULT_FROM_EMAIL="no-reply@example.com", RECORDING_STORAGE="s3",
)  # fmt: skip
class DeployCheckTests(SimpleTestCase):
    """배포 전에 실행하는 manage.py check --deploy. 오류가 있으면 0이 아닌 값으로 끝나 배포가 멈춘다."""

    def check(self, **values):
        env = dict.fromkeys(["TRUSTED_PROXY_COUNT", *POSTGRES_VALUES], "1") | values
        with patch.dict(os.environ, env):
            call_command("check", deploy=True, stdout=io.StringIO(), stderr=io.StringIO())

    def test_everything_is_set(self):
        self.check()

    def test_each_missing_value_stops_the_deploy(self):
        for name, setting in [
            ("DJANGO_DEBUG", {"DEBUG": True}),
            ("DJANGO_SECRET_KEY", {"SECRET_KEY": "short"}),
            ("ALLOWED_HOSTS", {"MEMBER_HOSTS": []}),
            ("POSTGRES_SSLROOTCERT", {"POSTGRES_SSLROOTCERT": ""}),
            ("POSTGRES_SSLROOTCERT", {"POSTGRES_SSLROOTCERT": __file__ + ".none"}),  # 파일이 없음
            ("OTP_ENCRYPTION_KEYS", {"OTP_ENCRYPTION_KEYS": []}),
            ("OTP_ENCRYPTION_KEYS", {"OTP_ENCRYPTION_KEYS": ["wrong"]}),
            ("GOOGLE_CLIENT_ID", {"GOOGLE_CLIENT_ID": ""}),
            ("GOOGLE_CLIENT_SECRET", {"GOOGLE_CLIENT_SECRET": ""}),
            ("GOOGLE_CALLBACK_URL", {"GOOGLE_CALLBACK_URL": ""}),
            ("APP_ENV", {"APP_ENV": ""}),
            ("APP_ENV", {"APP_ENV": "prod"}),
            ("APP_ENV", {"TEST_DATA_HOST": "db.example.com"}),  # 운영이라면서 개발 설정이 있음
            ("APP_ENV", {"TEST_DATA_DB": "pilates_dev"}),
            ("EMAIL_SENDER", {"EMAIL_SENDER": "console"}),  # 개발용
            ("EMAIL_ALLOWED_RECIPIENTS", {"EMAIL_ALLOWED_RECIPIENTS": []}),
            ("EMAIL_FROM", {"DEFAULT_FROM_EMAIL": ""}),
            ("RECORDING_STORAGE", {"RECORDING_STORAGE": "local"}),
            ("TRUST_PROTO_HEADER", {"SECURE_PROXY_SSL_HEADER": None}),
        ]:
            with self.subTest(setting), self.settings(**setting), self.assertRaises(SystemCheckError) as error:
                self.check()
            self.assertIn(name, str(error.exception))
        for name in ["TRUSTED_PROXY_COUNT", *POSTGRES_VALUES]:
            with self.subTest(name), self.assertRaises(SystemCheckError) as error:
                self.check(**{name: ""})
            self.assertIn(name, str(error.exception))
        # 프록시가 없으면 헤더가 필요 없다.
        with self.settings(SECURE_PROXY_SSL_HEADER=None, ALLAUTH_TRUSTED_PROXY_COUNT=0):
            self.check()

    def test_weak_secret_key_stops_the_deploy(self):
        for key in [
            "a" * 60, "ab" * 30, "abcde" * 12, "password123!" * 5, token_hex(12) * 4,
            ascii_letters + digits, digits * 6, "django-insecure-" + token_hex(40), token_hex(24),
        ]:  # fmt: skip
            with self.subTest(key), self.settings(SECRET_KEY=key), self.assertRaises(SystemCheckError) as error:
                self.check()
            self.assertIn("DJANGO_SECRET_KEY", str(error.exception))
            self.assertNotIn(key, str(error.exception))
        # README의 방법으로 만든 값과 자주 쓰는 다른 방법으로 만든 값
        for key in [get_random_secret_key(), token_hex(25), token_urlsafe(50)]:
            with self.subTest(key), self.settings(SECRET_KEY=key):
                self.check()

    def test_wrong_callback_stops_the_deploy(self):
        path = "/api/v1/auth/google/callback"
        hosts = ["app.example.com", "www.example.com", "localhost", "10.0.0.5", "internal"]
        with self.settings(MEMBER_HOSTS=hosts):
            for url in [
                f"http://app.example.com{path}", f"https://{path}", f"https:{path}", path, f"//app.example.com{path}",
                # 허용하지 않은 도메인
                f"https://evil.example.net{path}", f"https://app.example.com.evil.net{path}",
                f"https://sub.app.example.com{path}", f"https://example.com{path}",
                # 허용했더라도 실제 도메인이 아님
                f"https://localhost{path}", f"https://10.0.0.5{path}", f"https://internal{path}",
                # 잘못된 요소
                f"https://user:pw@app.example.com{path}", f"https://app.example.com@evil.net{path}",
                f"https://app.example.com:8443{path}", f"https://app.example.com:wrong{path}",
                f"https://app.example.com{path}?next=/", f"https://app.example.com{path}#x",
                f"https://app.example.com{path}/", f"https://app.example.com/..{path}",
                f" https://app.example.com{path}", f"https://app.example.com{path}\n",
                f"https://app.example.com\\{path}", f"https://[{path}",
            ]:  # fmt: skip
                with self.subTest(url), self.settings(GOOGLE_CALLBACK_URL=url):
                    with self.assertRaises(SystemCheckError) as error:
                        self.check()
                    self.assertIn("GOOGLE_CALLBACK_URL", str(error.exception))
        with self.settings(MEMBER_HOSTS=hosts[:2]):
            for host in hosts[:2]:
                with self.subTest(host), self.settings(GOOGLE_CALLBACK_URL=f"https://{host}{path}"):
                    self.check()

    def test_values_are_not_shown(self):
        with self.settings(MEMBER_HOSTS=[], GOOGLE_CLIENT_ID="SECRET", GOOGLE_CLIENT_SECRET="SECRET"):
            with self.assertRaises(SystemCheckError) as error:
                self.check()
        self.assertNotIn("SECRET", str(error.exception).replace("GOOGLE_CLIENT_SECRET", ""))

    def assertSitesStop(self, text, **values):
        """전체 검사와 주소만 보는 검사가 모두 실패해야 한다."""
        for check in [self.check, self.check_sites]:
            with self.settings(**values), self.assertRaises(SystemCheckError) as error:
                check()
            self.assertIn("accounts.E004", str(error.exception))
            self.assertIn(text, str(error.exception))

    def check_sites(self):
        call_command("check", deploy=True, tags=["sites"], stdout=io.StringIO(), stderr=io.StringIO())

    def test_both_sites_are_required(self):
        self.assertSitesStop("ALLOWED_HOSTS가 없습니다", MEMBER_HOSTS=[])
        self.assertSitesStop("ADMIN_HOSTS가 없습니다", ADMIN_HOSTS=[])

    def test_wrong_address_on_either_site(self):
        for host in [
            "https://x.example.com", "x.example.com/", "x.example.com:443", "x.example.com.",
            "user@x.example.com", "x example.com", "x.example.com?a=1", "localhost", "127.0.0.1", "10.0.0.5",
            "[::1]", "internal", "-x.example.com", "x..example.com", "x_y.example.com", "관리자.example.com",
        ]:  # fmt: skip
            for name, setting in [("ALLOWED_HOSTS", "MEMBER_HOSTS"), ("ADMIN_HOSTS", "ADMIN_HOSTS")]:
                with self.subTest(host, name=name):  # 올바른 주소 뒤에 있어도 찾는다.
                    self.assertSitesStop(f"{name}에 도메인이 아닌 값", **{setting: ["ok.example.com", host]})

    def test_same_address_on_both_sites(self):
        self.assertSitesStop("같은 주소", ADMIN_HOSTS=["app.example.com"])
        self.assertSitesStop("같은 주소", MEMBER_HOSTS=["app.example.com", "admin.example.com"])

    def test_sites_do_not_need_google_or_email(self):
        with self.settings(
            GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="", GOOGLE_CALLBACK_URL="", EMAIL_SENDER="", DEFAULT_FROM_EMAIL="",
            OTP_ENCRYPTION_KEYS=[],
        ):  # fmt: skip
            self.check_sites()
            with self.assertRaises(SystemCheckError):
                self.check()

    def test_google_comes_back_to_the_member_site(self):
        with self.settings(GOOGLE_CALLBACK_URL="https://admin.example.com/api/v1/auth/google/callback"):
            with self.assertRaises(SystemCheckError) as error:
                self.check()
        self.assertIn("GOOGLE_CALLBACK_URL", str(error.exception))

    def test_local_check_does_not_need_it(self):
        with self.settings(ADMIN_HOSTS=[]):
            call_command("check", stdout=io.StringIO(), stderr=io.StringIO())
