"""회원 주소와 관리자 주소의 API 나누기 (config/sites.py)

DB를 쓰지 않는 SimpleTestCase로 시험한 것은, 막힌 요청이 세션과 DB까지 가지 않는다는 뜻이기도 하다.
"""

import re

from django.test import Client, SimpleTestCase, override_settings
from django.urls import URLPattern, get_resolver

from accounts.models import AdminLog, LoginAttempt
from accounts.test_admin import COOKIE, USE_KEY, AdminBrowser, add_admin, get_code, get_wrong_code
from accounts.test_login import FAST_HASH, JSON, PASSWORD, ApiTestCase, Browser
from config import tests

MEMBER = "app.example.com"
ADMIN = "admin.example.com"
CSRF = "/api/v1/auth/csrf"
MEMBER_SESSION = "/api/v1/auth/session"
ADMIN_SESSION = "/api/v1/admin/auth/session"
NOT_FOUND = {"code": "NOT_FOUND", "message": "Not found.", "details": None}


def separate(member=(MEMBER,), admin=(ADMIN,)):
    """운영에서 두 주소를 적었을 때의 설정"""
    return override_settings(
        MEMBER_HOSTS=list(member), ADMIN_HOSTS=list(admin), ALLOWED_HOSTS=[*member, *admin], SEPARATE_SITES=True
    )


def list_paths(patterns=None, prefix="/"):
    """등록된 모든 주소. <int:id> 같은 자리에는 1이나 임의의 UUID를 넣는다."""
    for item in patterns or get_resolver("config.urls").url_patterns:
        path = prefix + str(item.pattern)
        if isinstance(item, URLPattern):
            path = re.sub(r"<uuid:\w+>", "00000000-0000-4000-8000-000000000000", path)
            yield re.sub(r"<\w+:\w+>", "1", path).replace("/^api/v1/", "/api/v1/no-such-address")
        else:
            yield from list_paths(item.url_patterns, path)


class SiteTestCase(SimpleTestCase):
    def call(self, host, path, method="get", **headers):
        return getattr(Client(), method)(path, headers={"host": host, **headers})

    def assertBlocked(self, response):
        """없는 주소의 답과 같다. 쿠키를 만들거나 지우지 않는다."""
        self.assertEqual((response.status_code, response.json()), (404, NOT_FOUND))
        self.assertEqual((response["Content-Type"], response["Cache-Control"]), (JSON, "private, no-store"))
        self.assertFalse(response.cookies)


@separate()
class SeparateSitesTests(SiteTestCase):
    def test_every_api_opens_on_one_site_only(self):
        """새 API를 추가해도 자동으로 확인된다. 두 사이트가 함께 쓰는 것은 CSRF 하나다."""
        paths = [path for path in list_paths() if path.startswith("/api/")]
        admin_paths = [path for path in paths if path.startswith("/api/v1/admin/")]
        self.assertGreater(len(admin_paths), 10)
        self.assertGreater(len(paths), len(admin_paths) + 20)
        for path in paths:
            blocked = {MEMBER} if path in admin_paths else {ADMIN} if path != CSRF else set()
            for host in blocked:
                for method in ["get", "post", "put", "patch", "delete", "options"]:
                    with self.subTest(path, host=host, method=method):
                        self.assertBlocked(self.call(host, path, method))

    def test_allowed_side_still_answers(self):
        for host, path, status in [
            (MEMBER, CSRF, 204), (ADMIN, CSRF, 204),
            (MEMBER, MEMBER_SESSION, 401), (ADMIN, ADMIN_SESSION, 401),
            (MEMBER, "/api/health/", 200), (MEMBER, "/healthz", 200), (ADMIN, "/healthz", 200),
        ]:  # fmt: skip
            with self.subTest(path, host=host):
                self.assertEqual(self.call(host, path).status_code, status)

    def test_other_spellings_of_the_path(self):
        for path in ["/api/v1/admin", "/api/v1/%61dmin/auth/session", "/api/v1/admin/no-such-address"]:
            with self.subTest(path):
                self.assertBlocked(self.call(MEMBER, path))
        # 예외는 정확히 한 주소뿐이다.
        for path in [CSRF + "/", CSRF + "/x", "/api/v1/auth/csrfx", "/api/v1/administrator", "/api/"]:
            with self.subTest(path):
                self.assertBlocked(self.call(ADMIN, path))

    def test_changed_host(self):
        # 같은 주소를 다르게 적은 것. 규칙도 같아야 한다.
        for host in [MEMBER.upper(), f"{MEMBER}:443", f"{MEMBER}."]:
            with self.subTest(host):
                self.assertBlocked(self.call(host, ADMIN_SESSION))
                self.assertEqual(self.call(host, MEMBER_SESSION).status_code, 401)
        for host in [ADMIN.upper(), f"{ADMIN}:443", f"{ADMIN}."]:
            with self.subTest(host):
                self.assertBlocked(self.call(host, MEMBER_SESSION))
                self.assertEqual(self.call(host, ADMIN_SESSION).status_code, 401)
        # 허용하지 않은 주소
        for host in [
            "evil.example.net", f"{ADMIN}.evil.example.net", f"x.{ADMIN}", f"{ADMIN}@{MEMBER}",
            f"{MEMBER},{ADMIN}", f"{ADMIN}/", "localhost", "127.0.0.1", "10.0.0.5", "",
        ]:  # fmt: skip
            for path in [ADMIN_SESSION, MEMBER_SESSION, CSRF]:
                with self.subTest(host, path=path):
                    response = self.call(host, path)
                    self.assertEqual((response.status_code, response["Cache-Control"]), (400, "private, no-store"))

    def test_other_headers_cannot_change_the_host(self):
        for name in ["x-forwarded-host", "x-host", "x-original-host", "forwarded", "origin", "referer"]:
            value = {"forwarded": f"host={ADMIN}", "origin": f"https://{ADMIN}", "referer": f"https://{ADMIN}/"}
            with self.subTest(name):
                headers = {name: value.get(name, ADMIN)}
                self.assertBlocked(self.call(MEMBER, ADMIN_SESSION, **headers))

    def test_wrong_settings_close_the_admin_api(self):
        """배포 검사를 건너뛰었더라도 관리자 API가 회원 주소에서 열리지 않는다."""
        with separate(admin=[]):
            self.assertBlocked(self.call(MEMBER, ADMIN_SESSION))
            self.assertEqual(self.call(MEMBER, MEMBER_SESSION).status_code, 401)
            self.assertEqual(self.call(ADMIN, ADMIN_SESSION).status_code, 400)
        with separate(member=[MEMBER, ADMIN]):
            for host in [MEMBER, ADMIN]:
                self.assertBlocked(self.call(host, ADMIN_SESSION))


class LocalTests(SiteTestCase):
    def test_nothing_is_separated_without_admin_hosts(self):
        """로컬 개발. 한 주소에서 회원과 관리자 API를 모두 쓴다."""
        with override_settings(MEMBER_HOSTS=[], ADMIN_HOSTS=[], ALLOWED_HOSTS=["localhost"], SEPARATE_SITES=False):
            for path in [ADMIN_SESSION, MEMBER_SESSION]:
                self.assertEqual(self.call("localhost:5173", path).status_code, 401)

    def test_settings(self):
        """설정은 서버를 켤 때 정해지므로 새 프로그램에서 읽는다."""

        def read(debug, **values):
            return tests.ServerSettingsTests.read(self, debug, **values)

        for debug, values, expected in [
            (True, {}, [[], [], [], False]),
            (True, {"ADMIN_HOSTS": "admin.localhost"}, [[], ["admin.localhost"], ["admin.localhost"], True]),
            (False, {}, [[], [], [], True]),
            (False, {"ALLOWED_HOSTS": "App.example.com", "ADMIN_HOSTS": " Admin.example.com ,"},
             [[MEMBER], [ADMIN], [MEMBER, ADMIN], True]),
        ]:  # fmt: skip
            with self.subTest(debug=debug, **values):
                self.assertEqual(read(debug, **values)[-1], expected)
        for value in ["*", ".example.com", f"{ADMIN},*.example.com"]:
            with self.subTest(value):
                self.assertIn("ADMIN_HOSTS must list exact addresses", read(False, ADMIN_HOSTS=value))


def use_host(browser, host):
    browser.client = Client(enforce_csrf_checks=True, REMOTE_ADDR="203.0.113.1", headers={"host": host})
    return browser


@separate()
@USE_KEY
@FAST_HASH
class LoginOnSeparateSitesTests(ApiTestCase):
    """주소를 나눈 뒤에도 기존 로그인, OTP, 세션, CSRF 확인이 그대로인지"""

    def setUp(self):
        super().setUp()
        self.admin, self.key = add_admin()
        self.member_site = use_host(Browser(), MEMBER)
        self.admin_site = use_host(AdminBrowser(), ADMIN)

    def test_member_login(self):
        self.assertError(self.member_site.get("/auth/session"), 401, "AUTH_REQUIRED")
        self.assertError(self.member_site.login("wrong"), 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.member_site.login().status_code, 200)
        session = self.member_site.get("/auth/session")
        self.assertEqual(session.json()["user"]["id"], str(self.user.pk))
        self.assertEqual(self.member_site.send("post", "/auth/logout").status_code, 204)
        self.assertError(self.member_site.get("/auth/session"), 401, "AUTH_REQUIRED")

    def test_admin_login_needs_the_otp(self):
        self.assertEqual(self.admin_site.sign_in().json(), {"otpRequired": True})
        self.assertError(self.admin_site.session(), 403, "OTP_REQUIRED")
        self.assertError(self.admin_site.confirm(get_wrong_code(self.key)), 401, "INVALID_CREDENTIALS")
        code = get_code(self.key)
        self.assertEqual(self.admin_site.confirm(code).status_code, 200)
        self.assertEqual(self.admin_site.session().json()["admin"]["id"], str(self.admin.pk))
        self.assertEqual(self.admin_site.log_out().status_code, 204)
        self.admin_site.sign_in()
        self.assertError(self.admin_site.confirm(code), 401, "INVALID_CREDENTIALS")  # 이미 쓴 번호

    def test_right_password_on_the_wrong_site(self):
        """맞는 비밀번호를 보내도 로그인되지 않고, 실패 횟수와 활동 기록에도 남지 않는다."""
        for browser in [use_host(AdminBrowser(), MEMBER), use_host(Browser(), ADMIN)]:
            path, data = "/auth/login", {"username": "UP-TEST-001", "password": PASSWORD}
            if isinstance(browser, AdminBrowser):
                path, data = "/admin/auth/login", {"email": self.admin.email, "password": PASSWORD}
            self.assertError(browser.send("post", path, data), 404, "NOT_FOUND")
            self.assertNotIn("sessionid", browser.client.cookies)
            self.assertNotIn(COOKIE, browser.client.cookies)
        self.assertEqual((LoginAttempt.objects.count(), AdminLog.objects.count()), (0, 0))

    def test_login_cookies_do_not_work_on_the_other_site(self):
        self.member_site.login()
        self.admin_site.enter(self.key)
        for browser, host, path in [
            (self.member_site, ADMIN, "/auth/session"), (self.member_site, ADMIN, "/admin/auth/session"),
            (self.admin_site, MEMBER, "/admin/auth/session"), (self.admin_site, MEMBER, "/auth/session"),
        ]:  # fmt: skip
            with self.subTest(path, host=host):
                self.assertIn(browser.get(path, host=host).status_code, [401, 404])
        # 원래 로그인은 끊기지 않는다.
        self.assertEqual(self.member_site.get("/auth/session").status_code, 200)

    def test_csrf_is_still_checked(self):
        for host, path in [(MEMBER, "/api/v1/auth/login"), (ADMIN, "/api/v1/admin/auth/login")]:
            client = Client(enforce_csrf_checks=True, headers={"host": host})
            with self.subTest(path):
                self.assertError(client.post(path, "{}", content_type=JSON), 403, "CSRF_FAILED")
                client.get(CSRF)
                headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
                response = client.post(path, "{}", content_type=JSON, headers=headers)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
                # 다른 사이트의 화면에서 보낸 요청. 관리자와 회원 화면 사이도 마찬가지다.
                other = ADMIN if host == MEMBER else MEMBER
                headers["origin"] = f"http://{other}"
                response = client.post(path, "{}", content_type=JSON, headers=headers)
                self.assertError(response, 403, "CSRF_FAILED")
