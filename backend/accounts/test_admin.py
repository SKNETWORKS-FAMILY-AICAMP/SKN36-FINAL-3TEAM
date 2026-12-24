import base64
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial
from io import StringIO
from threading import Barrier
from unittest.mock import patch

import segno
from allauth.usersessions.models import UserSession
from cryptography.fernet import Fernet
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.urls import get_resolver
from django.utils import timezone
from django_otp.oath import TOTP

from accounts import admin_auth, admin_log, admin_otp, admin_setup, admin_views, auth, login_limits
from accounts.checks import check_otp_keys, check_otp_keys_exist
from accounts.models import AdminLog, AdminOtp, LoginAttempt, User
from accounts.test_login import (
    FAST_HASH,
    JSON,
    PASSWORD,
    WRONG,
    ApiTestCase,
    Browser,
    add_member,
    make_older,
)

EMAIL = "Admin@example.com"
ENCRYPTION_KEY = Fernet.generate_key().decode()
USE_KEY = override_settings(OTP_ENCRYPTION_KEYS=[ENCRYPTION_KEY])
COOKIE = "admin_sessionid"
MINUTE = 60


def get_code(key, steps=0):
    """지금부터 steps번째 번호. 0은 지금 인증 앱에 나온 번호"""
    totp = TOTP(key)
    totp.time = time.time() + steps * 30
    return f"{totp.token():06d}"


def get_wrong_code(key):
    valid = {get_code(key, steps) for steps in range(-3, 4)}
    return next(code for code in map("{:06d}".format, range(100)) if code not in valid)


def add_admin(email=EMAIL, **changes):
    """OTP까지 등록한 관리자와 그 비밀 키"""
    fields = {"is_staff": True, "member_type": "", "first_name": "Test Admin", **changes}
    user = add_member(f"admin-{User.objects.count()}", email=email, **fields)
    key = admin_otp.new_key()
    admin_otp.register(user, key, step=0)
    return user, key


class AdminBrowser(Browser):
    def sign_in(self, password=PASSWORD, email=EMAIL):
        return self.send("post", "/admin/auth/login", {"email": email, "password": password})

    def confirm(self, code):
        return self.send("post", "/admin/auth/otp", {"code": code})

    def session(self, **headers):
        return self.get("/admin/auth/session", **headers)

    def log_out(self):
        return self.send("post", "/admin/auth/logout")

    def enter(self, key, steps=0):
        """비밀번호와 OTP를 모두 통과한다. 같은 번호는 다시 쓸 수 없어 steps를 바꿔 가며 쓴다."""
        self.sign_in()
        return self.confirm(get_code(key, steps))

    @property
    def admin_key(self):
        cookie = self.client.cookies.get(COOKIE)
        return cookie.value if cookie else None


def copy_admin(browser):
    """같은 관리자 쿠키를 가진 다른 브라우저. 401을 받아도 원래 브라우저의 쿠키는 남는다."""
    copy = AdminBrowser()
    copy.client.cookies[COOKIE] = browser.admin_key
    return copy


@USE_KEY
class AdminTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()  # self.user는 UP 회원
        self.admin, self.key = add_admin()
        self.browser = AdminBrowser()

    def move_clock(self, seconds):
        """서버의 시계를 seconds만큼 앞으로 옮긴 상태"""
        now = time.time() + seconds
        return patch("accounts.admin_auth.time.time", lambda: now)


@FAST_HASH
class AdminLoginTests(AdminTestCase):
    def test_password_then_otp(self):
        response = self.browser.sign_in()
        self.assertEqual((response.status_code, response.json()), (200, {"otpRequired": True}))
        self.assertError(self.browser.session(), 403, "OTP_REQUIRED")
        body = self.browser.confirm(get_code(self.key)).json()
        self.assertEqual(body["admin"], {"id": str(self.admin.pk), "displayName": "Test Admin"})
        self.assertTrue(body["expiresAt"].endswith("Z"))
        self.assertEqual(self.browser.session().json(), body)

    def test_email_ignores_case_like_the_db_rule(self):
        self.assertEqual(self.browser.sign_in(email="aDMIN@EXAMPLE.com").status_code, 200)

    def test_every_password_failure_looks_the_same(self):
        add_member("member-mail", email="member@example.com")
        add_member("super", email="super@example.com", is_superuser=True)  # is_staff가 아님
        add_admin("off@example.com", is_active=False)
        add_member("no-otp", email="no-otp@example.com", is_staff=True)
        bodies = [
            self.browser.sign_in(password, email).json()
            for password, email in [
                (WRONG, EMAIL),
                (PASSWORD, "nobody@example.com"),
                (PASSWORD, "member@example.com"),
                (PASSWORD, "super@example.com"),
                (PASSWORD, "off@example.com"),
                (PASSWORD, "no-otp@example.com"),
            ]
        ]
        self.assertEqual(bodies[0]["code"], "INVALID_CREDENTIALS")
        self.assertEqual([body for body in bodies if body != bodies[0]], [])
        self.assertIsNone(self.browser.admin_key)
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")

    def test_password_alone_is_not_a_login(self):
        self.browser.sign_in()
        data = Session.objects.get(pk=self.browser.admin_key).get_decoded()
        self.assertEqual(set(data), {admin_auth.PENDING, auth.KIND, "_session_expiry"})
        self.assertFalse(UserSession.objects.exists())
        self.admin.refresh_from_db()
        self.assertIsNone(self.admin.last_login)

    def test_pending_lasts_five_minutes(self):
        for seconds, status in [(298, 200), (301, 401)]:
            with self.subTest(seconds):
                self.browser.sign_in()
                with self.move_clock(seconds):
                    response = self.browser.confirm(get_code(self.key))
                self.assertEqual(response.status_code, status)

    def test_session_id_changes_after_otp(self):
        self.browser.sign_in()
        pending = self.browser.admin_key
        self.browser.confirm(get_code(self.key))
        self.assertNotEqual(self.browser.admin_key, pending)
        self.assertFalse(Session.objects.filter(pk=pending).exists())
        # 통과하기 전의 쿠키를 다시 써도 소용없다.
        self.browser.client.cookies[COOKIE] = pending
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        self.assertError(self.browser.confirm(get_code(self.key, 1)), 401, "AUTH_REQUIRED")

    def test_otp_without_password(self):
        self.assertError(self.browser.confirm(get_code(self.key)), 401, "AUTH_REQUIRED")

    def test_wrong_input(self):
        for data, details in [
            ({}, {"email": "required", "password": "required"}),
            ({"email": "", "password": "\0"}, {"email": "blank", "password": "null_characters_not_allowed"}),
        ]:
            response = self.browser.send("post", "/admin/auth/login", data)
            self.assertError(response, 400, "VALIDATION_ERROR", details)
        self.browser.sign_in()
        for code in ["12345", "1234567", "12345a", "123456\n", " 123456", "１２３４５６", "-12345"]:
            with self.subTest(code):
                self.assertError(
                    self.browser.confirm(code), 400, "VALIDATION_ERROR", {"code": "invalid"}
                )
        self.assertFalse(AdminOtp.objects.exclude(failures=0).exists())

    def test_csrf(self):
        self.browser.enter(self.key)
        for path in ["login", "otp", "logout"]:
            with self.subTest(path):
                address = f"/api/v1/admin/auth/{path}"
                response = self.browser.client.post(address, {}, content_type=JSON)
                self.assertError(response, 403, "CSRF_FAILED")

    def test_logout(self):
        for steps, enter in enumerate([lambda: self.browser.sign_in(), lambda: self.browser.enter(self.key)]):
            with self.subTest(steps):
                enter()
                key = self.browser.admin_key
                self.assertEqual(self.browser.log_out().status_code, 204)
                self.assertFalse(Session.objects.filter(pk=key).exists())
                self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
                self.assertError(self.browser.log_out(), 401, "AUTH_REQUIRED")
        self.assertFalse(UserSession.objects.exists())

    def test_nothing_secret_is_logged(self):
        with self.assertLogs(level="DEBUG") as logs:
            self.browser.sign_in(WRONG)
            self.browser.sign_in()
            wrong, code = get_wrong_code(self.key), get_code(self.key)
            self.browser.confirm(wrong)
            self.browser.confirm(code)
        text = "\n".join(line for line in logs.output if "django.db" not in line)
        for secret in [WRONG, PASSWORD, wrong, code, EMAIL, self.key.hex()]:
            self.assertNotIn(secret, text)


@FAST_HASH
class AdminSessionTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.browser.enter(self.key)

    def test_idle_for_fifteen_minutes(self):
        with self.move_clock(14.9 * MINUTE):
            self.assertEqual(self.browser.session().status_code, 200)  # 활동으로 친다.
        with self.move_clock(29.8 * MINUTE):
            self.assertEqual(self.browser.session().status_code, 200)
        with self.move_clock(45 * MINUTE):
            self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        self.assertFalse(UserSession.objects.exists())

    def test_automatic_requests_do_not_extend(self):
        for minutes in range(1, 15):
            with self.move_clock(minutes * MINUTE):
                self.assertEqual(self.browser.session(**{"X-Background": "1"}).status_code, 200)
        with self.move_clock(15 * MINUTE + 1):
            self.assertError(self.browser.session(**{"X-Background": "1"}), 401, "AUTH_REQUIRED")

    def test_four_hours_even_when_active(self):
        end = self.browser.session().json()["expiresAt"]
        for minutes in range(10, 240, 10):
            with self.move_clock(minutes * MINUTE):
                self.assertEqual(self.browser.session().json()["expiresAt"], end)
        saved = Session.objects.get(pk=self.browser.admin_key)
        self.assertLess(saved.expire_date, timezone.now() + timedelta(hours=4, seconds=1))
        with self.move_clock(240 * MINUTE):
            self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")

    def test_time_runs_out_while_a_request_is_running(self):
        """시작할 때는 만료 전이었지만 응답하거나 저장하기 직전에 만료된 요청"""
        real = admin_views.AdminSessionView.get
        login_at = SessionStore(self.browser.admin_key)[auth.LOGIN_AT]
        cases = [
            # (마지막 활동, 시작, 끝: 로그인하고 지난 분, 자동 요청인지, 통과하는지)
            (0, 14.9, 15.1, True, False),
            (0, 14.9, 15.1, False, True),  # 사람이 보낸 요청은 그때부터 다시 15분이다.
            (0, 14, 14.9, True, True),
            (230, 239.9, 240.1, True, False),
            (230, 239.9, 240.1, False, False),
        ]
        for active, start, end, background, passes in cases:
            for saves in [False, True]:
                with self.subTest(end=end, background=background, saves=saves):
                    session = SessionStore(self.browser.admin_key)
                    session[admin_auth.ACTIVE_AT] = login_at + active * MINUTE
                    session.save()
                    minutes, count = [start], AdminLog.objects.count()

                    def slow(view, request, _end=end, _minutes=minutes, _saves=saves):
                        response = real(view, request)
                        _minutes[0] = _end
                        if _saves:
                            admin_auth.save_log(view, "member_search")
                        return response

                    with (
                        patch.object(admin_views.AdminSessionView, "get", slow),
                        patch("accounts.admin_auth.time.time", lambda m=minutes: login_at + m[0] * MINUTE),
                    ):
                        headers = {"X-Background": "1"} if background else {}
                        response = copy_admin(self.browser).session(**headers)
                    self.assertEqual(response.status_code, 200 if passes else 401)
                    self.assertEqual("admin" in response.json(), passes)
                    self.assertEqual(AdminLog.objects.count() - count, int(saves and passes))

    def test_ends_at_once_when_the_account_changes(self):
        changes = {
            "권한 해제": lambda: User.objects.filter(pk=self.admin.pk).update(
                is_staff=False, member_type="student"
            ),
            "비활성": lambda: User.objects.filter(pk=self.admin.pk).update(is_active=False),
            "비밀번호": lambda: User.objects.filter(pk=self.admin.pk).update(password="x"),
            "OTP 삭제": lambda: AdminOtp.objects.all().delete(),
        }
        for name, change in changes.items():
            with self.subTest(name), transaction.atomic():
                change()
                self.assertError(copy_admin(self.browser).session(), 401, "AUTH_REQUIRED")
                transaction.set_rollback(True)
        self.assertEqual(self.browser.session().status_code, 200)

    def test_session_without_the_admin_mark_is_refused(self):
        """OTP를 통과한 관리자의 세션이라도 관리자 로그인으로 만든 것이 아니면 받지 않는다."""
        session = self.browser.client.session.__class__(self.browser.admin_key)
        del session[auth.KIND]
        session.save()
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")

    def test_cookie(self):
        browser = AdminBrowser()
        with self.settings(SESSION_COOKIE_SECURE=True):
            browser.sign_in()
        cookie = browser.client.cookies[COOKIE]
        self.assertEqual(
            (cookie["path"], cookie["samesite"], cookie["max-age"], cookie["expires"]),
            ("/api/v1/admin", "Strict", "", ""),
        )
        self.assertTrue(cookie["httponly"] and cookie["secure"])

    def test_responses_are_never_cached(self):
        for path in ["/admin/auth/session", "/admin/nowhere"]:
            for browser in [self.browser, AdminBrowser()]:
                self.assertIn("no-store", browser.get(path).headers["Cache-Control"])


@FAST_HASH
class SeparationTests(AdminTestCase):
    """회원 로그인과 관리자 로그인은 서로 쓸 수 없다."""

    def test_both_in_one_browser(self):
        self.assertEqual(self.browser.login().status_code, 200)
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        self.browser.enter(self.key)
        self.assertEqual(self.browser.get("/auth/session").json()["user"]["id"], str(self.user.pk))
        self.assertEqual(self.browser.session().json()["admin"]["id"], str(self.admin.pk))
        self.browser.log_out()
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)

    def test_moving_a_session_to_the_other_cookie(self):
        self.browser.login()
        self.browser.enter(self.key)
        cookies = self.browser.client.cookies
        member, admin = cookies["sessionid"].value, cookies[COOKIE].value
        # 권한이 바뀌어 계정 확인만으로는 막지 못하는 경우까지 확인한다.
        for change in [{}, {"is_staff": True, "email": "m@example.com"}]:
            User.objects.filter(pk=self.user.pk).update(**change or {"language": "en"})
            thief = AdminBrowser()
            thief.client.cookies[COOKIE] = member
            self.assertError(thief.session(), 401, "AUTH_REQUIRED")
        for change in [{"language": "en"}, {"is_staff": False, "member_type": "student"}]:
            User.objects.filter(pk=self.admin.pk).update(**change)
            thief = AdminBrowser()
            thief.client.cookies["sessionid"] = admin
            self.assertError(thief.get("/auth/session"), 401, "AUTH_REQUIRED")

    def test_a_misplaced_cookie_does_not_end_the_real_session(self):
        """잘못 들어온 쿠키만 지운다. 그 세션을 원래 쓰던 브라우저의 로그인은 그대로다."""
        self.browser.login()
        self.browser.enter(self.key)
        cookies = self.browser.client.cookies
        member, admin = cookies["sessionid"].value, cookies[COOKIE].value
        requests = {
            COOKIE: [
                lambda b: b.session(),
                lambda b: b.sign_in(WRONG),
                lambda b: b.sign_in(),
                lambda b: b.confirm("123456"),
                lambda b: b.log_out(),
                lambda b: b.get("/admin/nowhere"),
            ],
            "sessionid": [
                lambda b: b.get("/auth/session"),
                lambda b: b.get("/auth/csrf"),
                lambda b: b.login(WRONG),
                lambda b: b.login(),
                lambda b: b.send("post", "/auth/logout"),
                lambda b: b.get("/nowhere"),
            ],
        }
        for name, value in [(COOKIE, member), ("sessionid", admin)]:
            for number, send in enumerate(requests[name]):
                with self.subTest(name, number=number):
                    wrong = AdminBrowser()
                    wrong.get("/auth/csrf")
                    wrong.client.cookies[name] = value
                    send(wrong)
                    self.assertNotEqual(wrong.client.cookies[name].value, value)
                    self.assertEqual(self.browser.get("/auth/session").status_code, 200)
                    self.assertEqual(self.browser.session().status_code, 200)

    def test_admin_cannot_use_member_login(self):
        response = self.browser.login(username=self.admin.username)
        self.assertError(response, 401, "INVALID_CREDENTIALS")

    def test_every_admin_address_needs_the_admin_login(self):
        """새 관리자 API를 만들 때 AdminView를 쓰지 않으면 실패한다."""
        checked, wrong = 0, []

        def walk(patterns, prefix=""):
            nonlocal checked
            for item in patterns:
                path = prefix + str(item.pattern)
                if hasattr(item, "url_patterns"):
                    walk(item.url_patterns, path)
                elif path.startswith("api/v1/admin"):
                    checked += 1
                    view = getattr(item.callback, "cls", None)
                    if getattr(view, "authentication_classes", None) != [admin_auth.AdminAuthentication]:
                        wrong.append(path)

        walk(get_resolver().url_patterns)
        self.assertEqual(wrong, [])
        self.assertGreaterEqual(checked, 4)
        self.assertEqual(admin_auth.AdminView.permission_classes, [admin_auth.Admin])


@FAST_HASH
class OtpLimitTests(AdminTestCase):
    def fail(self, times, browser=None):
        browser = browser or self.browser
        for _ in range(times):
            self.assertError(browser.confirm(get_wrong_code(self.key)), 401, "INVALID_CREDENTIALS")

    def test_five_failures_across_logins_and_devices(self):
        self.browser.sign_in()
        self.fail(2)
        self.browser.sign_in()  # 비밀번호를 다시 맞혀도 OTP 횟수는 그대로다.
        self.fail(1)
        other = AdminBrowser(ip="203.0.113.9")
        other.sign_in()
        self.fail(2, other)
        for browser in [self.browser, other]:
            browser.sign_in()
            self.assertBlocked(browser.confirm(get_code(self.key)), 300)  # 맞는 번호도 막는다.
        make_older(minutes=5)
        self.assertEqual(other.confirm(get_code(self.key)).status_code, 200)

    def test_password_failures_are_counted_apart(self):
        for _ in range(5):
            self.browser.sign_in(WRONG)
        self.assertBlocked(self.browser.sign_in(), 300)
        # 이메일의 대소문자를 바꿔도 같은 횟수로 센다.
        self.assertBlocked(self.browser.sign_in(email=EMAIL.upper()), 300)
        # 회원 로그인의 ID 횟수와는 섞이지 않는다.
        self.assertEqual(self.browser.login(username="UP-TEST-001").status_code, 200)

    def test_ip_limit_covers_password_and_otp(self):
        self.browser.sign_in()
        limit = login_limits.Limit(3, timedelta(minutes=1), timedelta(minutes=1))
        with patch("accounts.login_limits.IP_LIMIT", limit):
            self.fail(3)
            self.assertBlocked(self.browser.sign_in(), 60)

    def test_twenty_failures_in_a_row_lock_the_otp(self):
        AdminOtp.objects.update(failures=18)
        self.browser.sign_in()
        self.fail(2)
        make_older(hours=2)
        # 시간이 지나도, 다시 로그인해도 풀리지 않는다.
        self.browser.sign_in()
        self.assertError(self.browser.confirm(get_code(self.key)), 403, "OTP_LOCKED")
        self.assertEqual(AdminLog.objects.filter(action="otp_locked").count(), 1)

    def test_success_starts_the_count_again(self):
        AdminOtp.objects.update(failures=19)
        self.browser.enter(self.key)
        self.assertEqual(AdminOtp.objects.get().failures, 0)
        self.assertFalse(LoginAttempt.objects.filter(counts_for_id=True).exists())

    def test_code_works_only_once(self):
        code = get_code(self.key)
        self.browser.sign_in()
        self.assertEqual(self.browser.confirm(code).status_code, 200)
        other = AdminBrowser()
        other.sign_in()
        self.assertError(other.confirm(code), 401, "INVALID_CREDENTIALS")
        # 이미 쓴 번호보다 앞의 번호도 쓸 수 없다.
        self.assertError(other.confirm(get_code(self.key, -1)), 401, "INVALID_CREDENTIALS")


@FAST_HASH
class EncryptionTests(AdminTestCase):
    def assertRefused(self):
        browser = AdminBrowser()
        browser.sign_in()
        with self.assertLogs("accounts.admin_auth", "ERROR"):
            response = browser.confirm(get_code(self.key))
        self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE")
        self.assertError(browser.session(), 403, "OTP_REQUIRED")
        self.assertEqual(AdminOtp.objects.get(user=self.admin).failures, 0)
        self.assertFalse(LoginAttempt.objects.exists())

    def test_secret_is_not_readable_in_the_db(self):
        otp = AdminOtp.objects.get()
        with connection.cursor() as cursor:
            cursor.execute("SELECT t::text FROM accounts_adminotp t")
            row = cursor.fetchone()[0]
        self.assertNotIn(self.key.hex(), row)
        self.assertEqual(admin_otp.decrypt(otp), self.key)

    def test_plain_text_cannot_be_saved(self):
        with self.assertRaisesMessage(IntegrityError, "admin_otp_secret_encrypted"):
            AdminOtp.objects.update(secret=self.key.hex())

    def test_missing_or_wrong_key_refuses(self):
        for keys in [[], ["not-a-key"], [Fernet.generate_key().decode()]]:
            with self.subTest(len(keys)), override_settings(OTP_ENCRYPTION_KEYS=keys):
                self.assertRefused()
                if not keys or keys == ["not-a-key"]:
                    with self.assertRaises(admin_otp.KeyUnavailable):
                        admin_otp.encrypt(self.admin, self.key)

    def test_damaged_or_moved_secret_refuses(self):
        other, _ = add_admin("other@example.com")
        moved = AdminOtp.objects.get(user=other).secret
        for secret in [moved, "gAAAAAdamaged"]:
            with self.subTest(secret[:14]):
                AdminOtp.objects.filter(user=self.admin).update(secret=secret)
                self.assertRefused()

    def test_new_encryption_key_reads_old_secrets(self):
        new = Fernet.generate_key().decode()
        with override_settings(OTP_ENCRYPTION_KEYS=[new, ENCRYPTION_KEY]):
            self.assertEqual(self.browser.enter(self.key).status_code, 200)

    def test_checks_do_not_show_the_value(self):
        self.assertEqual(check_otp_keys(None) + check_otp_keys_exist(None), [])
        with override_settings(OTP_ENCRYPTION_KEYS=["not-a-key"]):
            [warning] = check_otp_keys(None)
            self.assertNotIn("not-a-key", str(warning))
        with override_settings(OTP_ENCRYPTION_KEYS=[]):
            self.assertEqual(check_otp_keys(None), [])
            self.assertEqual([error.id for error in check_otp_keys_exist(None)], ["accounts.E001"])


@FAST_HASH
class AdminLogTests(AdminTestCase):
    def get_logs(self):
        return list(AdminLog.objects.order_by("id").values_list("action", "result", "admin", "ip"))

    def test_login_is_logged(self):
        self.browser.sign_in(email="nobody@example.com")
        self.browser.sign_in(WRONG)
        self.browser.sign_in()
        self.browser.confirm(get_wrong_code(self.key))
        self.browser.confirm(get_code(self.key))
        ip = "203.0.113.1"
        self.assertEqual(
            self.get_logs(),
            [
                ("login_failed", "failed", None, ip),
                ("login_failed", "failed", self.admin.pk, ip),
                ("otp_failed", "failed", self.admin.pk, ip),
                ("login", "success", self.admin.pk, ip),
            ],
        )

    def test_logs_cannot_be_changed_or_deleted(self):
        """보관 기간이 승인되기 전이므로 오래된 기록도 지울 수 없다."""
        for days in [0, 1000]:
            created_at = timezone.now() - timedelta(days=days)
            log = AdminLog.objects.create(action="login", result="success", created_at=created_at)
            for run in [log.save, log.delete]:
                with self.assertRaises(ValueError):
                    run()
            rows = AdminLog.objects.filter(pk=log.pk)
            for run in [lambda: rows.update(result="failed"), rows.delete]:
                with (
                    self.assertRaisesMessage(IntegrityError, "admin_log_immutable"),
                    transaction.atomic(),
                ):
                    run()
        self.assertEqual(AdminLog.objects.count(), 2)


@FAST_HASH
@USE_KEY
class RaceTests(TransactionTestCase):
    """여러 요청이 정말로 동시에 오는 경우. 요청마다 다른 DB 연결을 쓴다."""

    def setUp(self):
        self.admin, self.key = add_admin()

    def run_all(self, jobs):
        barrier = Barrier(len(jobs))

        def run(job):
            try:
                barrier.wait()
                return job()
            finally:
                connection.close()

        with ThreadPoolExecutor(len(jobs)) as pool:
            return list(pool.map(run, jobs))

    def make_browsers(self, count):
        browsers = [AdminBrowser() for _ in range(count)]
        for browser in browsers:
            browser.sign_in()
        return browsers

    def test_same_code_from_several_devices(self):
        code = get_code(self.key)
        browsers = self.make_browsers(4)
        statuses = self.run_all([lambda b=b: b.confirm(code).status_code for b in browsers])
        self.assertEqual(sorted(statuses), [200, 401, 401, 401])
        self.assertEqual(UserSession.objects.count(), 1)

    def test_same_pending_login_with_two_valid_codes(self):
        """대기 상태 하나로 세션을 두 개 만들 수 없다."""
        [browser] = self.make_browsers(1)
        copies = [copy_admin(browser) for _ in range(2)]
        for copy in copies:
            copy.get("/auth/csrf")
        codes = [get_code(self.key), get_code(self.key, 1)]
        jobs = [lambda c=c, n=n: c.confirm(n).status_code for c, n in zip(copies, codes)]
        self.assertEqual(sorted(self.run_all(jobs)), [200, 401])
        self.assertEqual(UserSession.objects.count(), 1)

    def test_failures_at_the_same_time_are_all_counted(self):
        wrong = get_wrong_code(self.key)
        browsers = self.make_browsers(8)
        statuses = self.run_all([lambda b=b: b.confirm(wrong).status_code for b in browsers])
        self.assertEqual(sorted(statuses), [401] * 5 + [429] * 3)
        self.assertEqual(AdminOtp.objects.get().failures, 5)

    def change_while_waiting(self, change, job):
        """요청이 관리자 줄을 기다리는 동안 다른 곳에서 계정을 바꾼다."""

        def run():
            try:
                return job()
            finally:
                connection.close()

        with ThreadPoolExecutor(1) as pool:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=self.admin.pk)
                future = pool.submit(run)
                time.sleep(0.4)
                self.assertFalse(future.done())
                change(user)
            return future.result(10)

    def test_account_changes_while_logging_in(self):
        def new_password(user):
            user.set_password("other-pass-1")
            user.save()

        def revoke(user):
            user.is_staff, user.member_type = False, "student"
            user.save()

        def turn_off(user):
            user.is_active = False
            user.save()

        def reset(user):
            admin_otp.remove(user)
            admin_otp.register(user, self.key, step=0)

        for change in [new_password, revoke, turn_off, reset]:
            for stage in ["password", "otp"]:
                if (change, stage) == (reset, "password"):
                    continue  # 비밀번호 단계에서는 새 OTP로 이어져도 된다.
                with self.subTest(change.__name__, stage=stage):
                    email = f"{change.__name__}-{stage}@example.com"
                    self.admin, self.key = add_admin(email)
                    browser = AdminBrowser()
                    browser.get("/auth/csrf")
                    sign_in = partial(browser.sign_in, email=email)
                    if stage == "otp":
                        sign_in()
                    job = sign_in if stage == "password" else partial(browser.confirm, get_code(self.key))
                    self.assertEqual(self.change_while_waiting(change, job).status_code, 401)
                    self.assertFalse(UserSession.objects.exists())
                    self.assertEqual(browser.session().status_code, 401)

    def test_logout_while_waiting_for_otp(self):
        [browser] = self.make_browsers(1)
        code, copy = get_code(self.key), copy_admin(browser)
        response = self.change_while_waiting(
            lambda user: Session.objects.filter(pk=copy.admin_key).delete(),
            lambda: browser.confirm(code),
        )
        self.assertEqual(response.status_code, 401)
        self.assertFalse(UserSession.objects.exists())

    def test_account_changes_while_a_request_is_running(self):
        """자동 새로고침은 세션을 저장하지 않으므로, 응답하기 직전에 다시 확인해야 한다."""

        def change(**fields):
            User.objects.filter(pk=self.admin.pk).update(**fields)

        changes = {
            "권한 해제": lambda: change(is_staff=False, member_type="student"),
            "비활성": lambda: change(is_active=False),
            "비밀번호 변경": lambda: change(password="x"),
            "OTP 초기화": lambda: admin_otp.remove(self.admin),
            "OTP만 삭제": lambda: AdminOtp.objects.filter(user=self.admin).delete(),
            "다른 탭에서 로그아웃": lambda: Session.objects.all().delete(),
        }
        real = admin_views.AdminSessionView.get
        for number, (name, run) in enumerate(changes.items()):
            for background in ["1", "0"]:
                with self.subTest(name, background=background):
                    email = f"race-{number}-{background}@example.com"
                    self.admin, key = add_admin(email)
                    browser = AdminBrowser(ip=f"203.0.113.{number + 10}")
                    browser.sign_in(email=email)
                    browser.confirm(get_code(key))

                    def slow(view, request):
                        response = real(view, request)
                        run()  # 응답을 다 만든 뒤, 보내기 전에 바뀜
                        return response

                    with patch.object(admin_views.AdminSessionView, "get", slow):
                        response = browser.session(**{"X-Background": background})
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(response.json()["code"], "AUTH_REQUIRED")
                    self.assertIn("no-store", response.headers["Cache-Control"])
                    self.assertEqual(browser.session().status_code, 401)


class Terminal:
    """명령을 실행한 터미널. 질문에 차례로 답하고, 화면에 나온 글을 모은다."""

    def __init__(self, *answers, passwords=(), private=True):
        self.answers, self.passwords, self.private = list(answers), list(passwords), private
        self.screen, self.key, self.cleared = [], None, 0
        self.width, self.encoding = 80, "utf-8"

    def ask(self, question=""):
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer(self) if callable(answer) else answer

    def show(self, text="", *args, **kwargs):
        self.screen.append(str(text))
        # 공백 없는 32자가 아니면 찾지 못해 등록 테스트가 모두 실패한다.
        found = re.fullmatch(r"([A-Z2-7]{32})\n", str(text))
        if found:
            self.key = base64.b32decode(found[1])

    def clear(self):
        self.cleared += 1

    def get_qr(self):
        """화면에 그린 QR의 점(1은 검정). 여백은 뺀다. 그리지 않았으면 None"""
        drawn = [text for text in self.screen if "▀" in text]
        if not drawn:
            return None
        rows = []
        for line in drawn[0].split("\n"):
            cells = re.findall(r"\033\[38;5;(16|231);48;5;(16|231)m▀", line)
            rows += [[int(cell[half] == "16") for cell in cells] for half in (0, 1)]
        size = len(rows[0])
        return [row[4 : size - 4] for row in rows[4 : size - 4]]

    def run(self, command):
        out = StringIO()
        with (
            patch("builtins.input", self.ask),
            patch("builtins.print", self.show),
            patch("accounts.management.commands.create_admin.getpass", lambda _: self.passwords.pop(0)),
            patch.object(admin_setup, "is_private_terminal", lambda: self.private),
            patch.object(admin_setup, "clear_screen", self.clear),
            patch.object(admin_setup.shutil, "get_terminal_size", lambda: os.terminal_size((self.width, 30))),
            patch.object(admin_setup, "get_encoding", lambda: self.encoding),
        ):
            call_command(command, stdout=out)
        return out.getvalue()


def app_code(terminal):
    return get_code(terminal.key)


def wrong_app_code(terminal):
    return get_wrong_code(terminal.key)


STRONG = "Correct-Horse-9"


@FAST_HASH
class CommandTests(AdminTestCase):
    def create(self, *codes, email="new@example.com", passwords=(STRONG, STRONG)):
        return Terminal("yes", email, "New Admin", *codes, passwords=passwords)

    def test_create(self):
        terminal = self.create(wrong_app_code, app_code)
        out = terminal.run("create_admin")
        admin = User.objects.get(email="new@example.com")
        self.assertEqual((admin.is_staff, admin.is_superuser, admin.member_type), (True, False, ""))
        self.assertEqual(terminal.cleared, 1)
        self.assertNotEqual(terminal.key, self.key)
        # 등록할 때 쓴 번호로는 로그인할 수 없다.
        self.browser.sign_in(STRONG, "new@example.com")
        self.assertError(self.browser.confirm(get_code(terminal.key)), 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.browser.confirm(get_code(terminal.key, 1)).status_code, 200)
        # 명령의 출력과 활동 기록에 키, 비밀번호, 이메일이 없다.
        logs = str(list(AdminLog.objects.values()))
        for secret in [terminal.key.hex(), STRONG, "new@example.com"]:
            self.assertNotIn(secret, out + logs)
        self.assertEqual(
            list(AdminLog.objects.filter(target_id=admin.pk).order_by("id").values_list("action", flat=True)),
            ["permission_change", "otp_register"],
        )

    def test_qr_holds_the_same_key(self):
        terminal = self.create(app_code)
        with patch.object(segno.QRCode, "save") as save, self.assertNoLogs():
            out = terminal.run("create_admin")
        secret = base64.b32encode(terminal.key).decode()
        uri = (
            f"otpauth://totp/United%20Pilates%20AI:New%20Admin?secret={secret}&issuer=United%20Pilates%20AI"
        )
        expected = [list(row) for row in segno.make(uri, error="l", micro=False).matrix]
        self.assertEqual(terminal.get_qr(), expected)
        # QR은 화면에 한 번만 나오고, 파일이나 명령의 출력으로는 나가지 않는다.
        self.assertEqual(sum("▀" in text for text in terminal.screen), 1)
        self.assertNotIn("otpauth", "".join(terminal.screen))
        self.assertNotIn("▀", out)
        save.assert_not_called()

    def test_key_can_be_typed_when_qr_does_not_fit(self):
        for number, (width, encoding) in enumerate([(49, "utf-8"), (80, "ascii")]):
            with self.subTest(width=width, encoding=encoding):
                email = f"new-{number}@example.com"
                terminal = self.create(app_code, email=email)
                terminal.width, terminal.encoding = width, encoding
                terminal.run("create_admin")
                self.assertIsNone(terminal.get_qr())
                self.assertIn("방법 2로", "".join(terminal.screen))
                self.assertTrue(AdminOtp.objects.filter(user__email=email).exists())
                self.assertEqual(terminal.cleared, 1)

    def test_nothing_is_saved_unless_the_code_is_right(self):
        before = User.objects.count()
        for codes in [[wrong_app_code] * 5, [KeyboardInterrupt()], [EOFError()]]:
            terminal = self.create(*codes)
            with self.assertRaises(CommandError):
                terminal.run("create_admin")
            self.assertEqual(terminal.cleared, 1)
        for terminal in [
            Terminal("no"),
            Terminal("yes", "not-an-email"),
            Terminal("yes", EMAIL.lower()),  # 이미 있는 관리자
            self.create(passwords=["short"]),
            self.create(passwords=[STRONG, "different"]),
        ]:
            with self.assertRaises(CommandError):
                terminal.run("create_admin")
            self.assertIsNone(terminal.key)
        self.assertEqual((User.objects.count(), AdminLog.objects.count()), (before, 0))

    def test_key_is_shown_only_in_a_terminal_with_a_valid_encryption_key(self):
        for command in ["create_admin", "reset_admin_otp"]:
            with self.assertRaisesMessage(CommandError, "터미널에서 직접"):
                Terminal(private=False).run(command)
            for keys in [[], ["not-a-key"]]:
                with (
                    override_settings(OTP_ENCRYPTION_KEYS=keys),
                    self.assertRaisesMessage(CommandError, "OTP_ENCRYPTION_KEYS"),
                ):
                    Terminal().run(command)

    def test_reset_ends_the_old_key_and_every_session(self):
        self.browser.enter(self.key)
        waiting = AdminBrowser()
        waiting.sign_in()
        AdminOtp.objects.update(failures=20)
        terminal = Terminal(EMAIL, "yes", "yes", app_code)
        self.assertIn("잠긴 OTP", terminal.run("reset_admin_otp"))
        self.assertNotEqual(terminal.key, self.key)
        self.assertIsNotNone(terminal.get_qr())
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        # 초기화하기 전에 비밀번호를 통과한 대기 상태는 새 번호로도 이어 갈 수 없다.
        self.assertError(waiting.confirm(get_code(terminal.key, 1)), 401, "AUTH_REQUIRED")
        self.browser.sign_in()
        self.assertError(self.browser.confirm(get_wrong_code(terminal.key)), 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.browser.confirm(get_code(terminal.key, 1)).status_code, 200)

    def test_stopping_a_reset_leaves_no_way_in(self):
        self.browser.enter(self.key)
        with self.assertRaises(CommandError):
            Terminal(EMAIL, "yes", "yes", KeyboardInterrupt()).run("reset_admin_otp")
        self.assertFalse(AdminOtp.objects.exists())
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        self.assertError(self.browser.sign_in(), 401, "INVALID_CREDENTIALS")

    def test_reset_needs_identity_check_and_an_admin(self):
        for answers in [[EMAIL, "no"], [EMAIL, "yes", "no"], ["nobody@example.com"]]:
            with self.assertRaises(CommandError):
                Terminal(*answers).run("reset_admin_otp")
        self.assertEqual(admin_otp.decrypt(AdminOtp.objects.get()), self.key)

    def test_reset_when_revoked_or_registered_meanwhile(self):
        def revoke(terminal):
            User.objects.filter(pk=self.admin.pk).update(is_active=False)
            return app_code(terminal)

        def register_elsewhere(terminal):
            admin_otp.register(self.admin, self.key, 0)
            return app_code(terminal)

        for answer in [register_elsewhere, revoke]:
            with self.assertRaisesMessage(CommandError, "계정이 바뀌어"):
                Terminal(EMAIL, "yes", "yes", answer).run("reset_admin_otp")

    def test_revoke(self):
        self.browser.enter(self.key)
        Terminal(EMAIL, "yes").run("revoke_admin")
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_staff or self.admin.is_superuser or self.admin.is_active)
        self.assertFalse(AdminOtp.objects.exists() or UserSession.objects.exists())
        self.assertError(self.browser.session(), 401, "AUTH_REQUIRED")
        self.assertError(self.browser.sign_in(), 401, "INVALID_CREDENTIALS")


class TerminalCheckTests(SimpleTestCase):
    def test_redirected_output_is_not_private(self):
        with patch.object(admin_setup.sys, "stdin") as stdin, patch.object(admin_setup.sys, "stdout") as stdout:
            for answers, expected in [((True, True), True), ((True, False), False), ((False, True), False)]:
                stdin.isatty.return_value, stdout.isatty.return_value = answers
                self.assertEqual(admin_setup.is_private_terminal(), expected)

    def test_name_in_uri(self):
        for name, label in [
            ("관리자", "%EA%B4%80%EB%A6%AC%EC%9E%90"),
            ("A:B&secret=X", "A%20B%26secret%3DX"),  # 주소의 다른 값으로 읽히지 않게
            ("가" * 150, "%EA%B0%80" * 20),
        ]:
            uri = admin_setup.make_uri(name, "KEY")
            self.assertEqual(
                uri, f"otpauth://totp/United%20Pilates%20AI:{label}?secret=KEY&issuer=United%20Pilates%20AI"
            )
            self.assertLess(admin_setup.draw_qr(uri)[1], 80)
