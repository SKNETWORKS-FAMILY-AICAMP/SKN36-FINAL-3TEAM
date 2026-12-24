import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from inspect import getsource
from io import StringIO
from threading import Barrier, Event, Lock, Thread
from unittest.mock import patch

from allauth.usersessions.models import UserSession
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection, transaction
from django.db.models import F
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.settings import api_settings

import accounts.urls
import practice.urls
from accounts import auth, consents, login_limits
from accounts.checks import check_trusted_proxy_count
from accounts.models import ConsentRecord, LoginAttempt
from accounts.test_consents import add_version
from config.settings import read_count

User = get_user_model()
API = "/api/v1"
JSON = "application/json"
PASSWORD = "test-pass-1"
WRONG = "wrong-pass-1"
# 시험에서만 쓰는 빠른 해시
FAST_HASH = override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
AGREE_ALL = [
    {"kind": "terms", "version": "v1", "agreed": True},
    {"kind": "privacy", "version": "v1", "agreed": True},
]


class Browser:
    """실제 화면처럼 요청할 때마다 csrftoken 쿠키를 읽어 보내는 브라우저"""

    def __init__(self, ip="203.0.113.1"):
        self.client = Client(enforce_csrf_checks=True, REMOTE_ADDR=ip)

    def get(self, path, **headers):
        return self.client.get(API + path, headers=headers)

    def send(self, method, path, data=None, **headers):
        if "csrftoken" not in self.client.cookies:
            self.get("/auth/csrf")
        headers["X-CSRFToken"] = self.client.cookies["csrftoken"].value
        return getattr(self.client, method)(
            API + path, data, content_type=JSON, headers=headers
        )

    def login(self, password=PASSWORD, username="UP-TEST-001", **headers):
        data = {"username": username, "password": password}
        return self.send("post", "/auth/login", data, **headers)

    @property
    def session_key(self):
        return self.client.cookies["sessionid"].value


def add_member(username="UP-TEST-001", **changes):
    fields = {"password": PASSWORD, "member_type": "student", **changes}
    return User.objects.create_user(username, **fields)


def make_older(**delta):
    """저장된 로그인 시도를 그만큼 예전 것으로 바꾼다."""
    LoginAttempt.objects.update(created_at=F("created_at") - timedelta(**delta))


class ApiTestCase(TestCase):
    def setUp(self):
        self.user = add_member()
        self.browser = Browser()

    def assertError(self, response, status, code, details=None):
        self.assertEqual(response.status_code, status, response.content)
        body = response.json()
        self.assertEqual((body["code"], body["details"]), (code, details))

    def assertBlocked(self, response, at_most):
        self.assertError(response, 429, "RATE_LIMITED")
        self.assertTrue(at_most - 5 <= int(response.headers["Retry-After"]) <= at_most)


@FAST_HASH
class LoginTests(ApiTestCase):
    def test_login_returns_member_state(self):
        response = self.browser.login()
        self.assertEqual(response.status_code, 200)
        expected = {
            "user": {
                "id": str(self.user.pk),
                "displayName": "UP-TEST-001",
                "memberType": "student",
                "loginMethod": "up",
                "language": "en",
            },
            "deletionPending": False,
            "requiredConsents": ["terms", "privacy"],
            "recordingConsentValid": False,
        }
        self.assertEqual(response.json(), expected)
        self.assertEqual(self.browser.get("/auth/session").json(), expected)

    def test_every_failure_looks_the_same(self):
        add_member("inactive", is_active=False)
        # 비밀번호가 맞아도 UP 회원이 아니면 거절한다.
        add_member("admin", email="admin@example.com", is_staff=True)
        add_member("superuser", is_superuser=True)
        add_member("google", member_type="general")
        bodies = [
            self.browser.login(password, username).json()
            for username, password in [
                ("UP-TEST-001", WRONG),
                ("UP-TEST-001", PASSWORD + " "),
                ("nobody", PASSWORD),
                ("inactive", PASSWORD),
                ("admin", PASSWORD),
                ("superuser", PASSWORD),
                ("google", PASSWORD),
            ]
        ]
        self.assertEqual(bodies[0]["code"], "INVALID_CREDENTIALS")
        self.assertEqual([body for body in bodies if body != bodies[0]], [])
        self.assertNotIn("sessionid", self.browser.client.cookies)

    def test_wrong_input(self):
        for data, details in [
            ({}, {"username": "required", "password": "required"}),
            ({"username": "a", "password": ""}, {"password": "blank"}),
            ({"username": "a", "password": "a" * 129}, {"password": "max_length"}),
            ({"username": ["a"], "password": "a"}, {"username": "invalid"}),
        ]:
            with self.subTest(data):
                response = self.browser.send("post", "/auth/login", data)
                self.assertError(response, 400, "VALIDATION_ERROR", details)
        self.assertEqual(LoginAttempt.objects.count(), 0)

    def test_login_needs_csrf_token(self):
        data = {"username": "UP-TEST-001", "password": PASSWORD}
        response = self.browser.client.post(f"{API}/auth/login", data, content_type=JSON)
        self.assertError(response, 403, "CSRF_FAILED")

    def test_token_changes_at_login_and_new_one_works(self):
        """로그인할 때 바뀐 토큰으로 동의 저장과 설정 변경이 된다. 예전 토큰은 거절된다."""
        add_version("terms")
        add_version("privacy")
        self.browser.get("/auth/csrf")
        old = self.browser.client.cookies["csrftoken"].value
        self.browser.login()
        self.assertNotEqual(self.browser.client.cookies["csrftoken"].value, old)

        data = {"language": "ko", "consents": AGREE_ALL}
        response = self.browser.client.post(
            f"{API}/consents", data, content_type=JSON, headers={"X-CSRFToken": old}
        )
        self.assertError(response, 403, "CSRF_FAILED")
        self.assertEqual(self.browser.send("post", "/consents", data).status_code, 200)
        response = self.browser.send("patch", "/me/settings", {"language": "ko"})
        self.assertEqual(response.json()["user"]["language"], "ko")


@FAST_HASH
class LoginLimitTests(ApiTestCase):
    def fail(self, times, **options):
        for _ in range(times):
            response = self.browser.login(WRONG, **options)
            self.assertError(response, 401, "INVALID_CREDENTIALS")

    # ----- ID 기준 -----

    def test_fifth_failure_blocks_the_id_for_five_minutes(self):
        self.fail(5)
        # 맞는 비밀번호도, 다른 IP도, 대소문자를 바꿔도 막힌다.
        self.assertBlocked(self.browser.login(), 300)
        self.assertBlocked(Browser("203.0.113.2").login(), 300)
        self.assertBlocked(self.browser.login(username=" up-test-001"), 300)
        self.assertBlocked(self.browser.login(username="ＵＰ-test-001"), 300)
        self.assertEqual(LoginAttempt.objects.count(), 5)  # 막힌 요청은 세지 않는다.
        make_older(minutes=4, seconds=55)
        self.assertBlocked(self.browser.login(), 5)
        make_older(seconds=6)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_failures_spread_over_five_minutes_do_not_block(self):
        self.fail(1)
        make_older(minutes=5, seconds=1)
        self.fail(4)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_unknown_id_is_blocked_the_same_way(self):
        self.fail(5, username="nobody")
        self.assertBlocked(self.browser.login(username="nobody"), 300)

    def test_other_id_is_not_blocked(self):
        add_member("UP-TEST-002")
        self.fail(5)
        self.assertEqual(self.browser.login(username="UP-TEST-002").status_code, 200)

    def test_success_starts_the_id_count_again(self):
        self.fail(4)
        self.assertEqual(self.browser.login().status_code, 200)
        self.fail(5)
        self.assertBlocked(self.browser.login(), 300)

    # ----- IP 기준 -----

    def fail_from_ip(self, times):
        for number in range(times):
            self.fail(1, username=f"nobody-{number}")

    def test_thirtieth_failure_blocks_the_ip_for_one_minute(self):
        self.fail_from_ip(29)
        # 다른 회원이 로그인에 성공해도 IP 횟수는 다시 시작하지 않는다.
        self.assertEqual(self.browser.login().status_code, 200)
        self.fail(1, username="one-more")
        self.assertBlocked(self.browser.login(), 60)
        self.assertEqual(Browser("203.0.113.2").login().status_code, 200)
        make_older(seconds=61)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_forged_ip_header_is_ignored(self):
        self.fail_from_ip(30)
        response = self.browser.login(**{"X-Forwarded-For": "198.51.100.7"})
        self.assertBlocked(response, 60)

    def test_ip_behind_a_proxy(self):
        """프록시가 1개면 맨 오른쪽 값만 믿는다. 그 앞은 화면이 지어낼 수 있다."""

        def key(header):
            request = RequestFactory().get("/", headers={"X-Forwarded-For": header})
            return login_limits.make_ip_key(request)

        with override_settings(ALLAUTH_TRUSTED_PROXY_COUNT=1):
            self.assertEqual(key("1.1.1.1, 198.51.100.7"), key("2.2.2.2, 198.51.100.7"))
            self.assertNotEqual(key("198.51.100.7"), key("198.51.100.8"))

    def test_ipv6_addresses_are_grouped(self):
        def key(ip):
            return login_limits.make_ip_key(RequestFactory().get("/", REMOTE_ADDR=ip))

        self.assertEqual(key("2001:db8::1"), key("2001:db8::ffff:2"))
        self.assertNotEqual(key("2001:db8::1"), key("2001:db8:0:1::1"))
        self.assertEqual(key("::ffff:203.0.113.1"), key("203.0.113.1"))

    def assertIpUnknown(self, proxies, **meta):
        """비밀번호를 확인하지 않고, 값을 로그에 남기지 않고 거절한다."""
        client = Client(**meta)
        data = {"username": "UP-TEST-001", "password": PASSWORD}
        with (
            self.subTest(proxies=proxies, **meta),
            override_settings(ALLAUTH_TRUSTED_PROXY_COUNT=proxies),
            patch("accounts.views.authenticate") as check,
            self.assertLogs("accounts.login_limits", "ERROR") as logs,
        ):
            client.get(f"{API}/auth/csrf")
            token = client.cookies["csrftoken"].value
            response = client.post(
                f"{API}/auth/login", data, content_type=JSON, headers={"X-CSRFToken": token}
            )
        self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE")
        check.assert_not_called()
        self.assertEqual(LoginAttempt.objects.count(), 0)
        for value in filter(None, meta.values()):
            self.assertNotIn(value, str(logs.output))

    def test_invalid_ip_is_refused_safely(self):
        for ip in ["", "not-an-ip", "999.1.1.1", "fe80::1%eth0"]:
            self.assertIpUnknown(0, REMOTE_ADDR=ip)
        for header in ["not-an-ip", "203.0.113.1, "]:
            self.assertIpUnknown(1, HTTP_X_FORWARDED_FOR=header)

    def test_request_that_skipped_the_proxy_is_refused(self):
        self.assertIpUnknown(1, REMOTE_ADDR="203.0.113.1")
        self.assertIpUnknown(2, HTTP_X_FORWARDED_FOR="203.0.113.1")  # 프록시 하나를 건너뜀

    def test_proxy_count_must_be_zero_or_more(self):
        for value, expected in [("0", 0), ("2", 2)]:
            with patch.dict("os.environ", TRUSTED_PROXY_COUNT=value):
                self.assertEqual(read_count("TRUSTED_PROXY_COUNT"), expected)
        for value in ["-1", "1.5", "one", "", "²"]:
            with (
                self.subTest(value),
                patch.dict("os.environ", TRUSTED_PROXY_COUNT=value),
                self.assertRaises(ImproperlyConfigured),
            ):
                read_count("TRUSTED_PROXY_COUNT")

    def test_deploy_check_warns_about_proxy_count(self):
        for count, expected in [(0, ["accounts.W001"]), (1, [])]:
            with override_settings(ALLAUTH_TRUSTED_PROXY_COUNT=count):
                found = check_trusted_proxy_count(None)
            self.assertEqual([warning.id for warning in found], expected)

    # ----- 저장하는 값 -----

    def test_id_and_ip_are_not_stored_as_is(self):
        self.fail(1)
        row = LoginAttempt.objects.values().get()
        self.assertNotIn("test-001", str(row).lower())
        self.assertNotIn("203.0.113.1", str(row))
        # 비밀 키가 다르면 값도 다르다. 키 없이 ID를 넣어 보며 맞출 수 없다.
        with override_settings(SECRET_KEY="another-key"):
            self.assertNotEqual(login_limits.make_id_key("UP-TEST-001"), row["id_key"])

    def test_old_attempts_are_deleted(self):
        self.fail(3)
        make_older(hours=1, seconds=1)
        self.fail(1)
        self.assertEqual(LoginAttempt.objects.count(), 1)

    def test_command_deletes_all_old_attempts_without_a_login(self):
        now = timezone.now()
        old, recent = now - timedelta(hours=1, seconds=1), now - timedelta(minutes=59)
        LoginAttempt.objects.bulk_create(
            LoginAttempt(id_key="a", ip_key="b", created_at=at) for at in [old] * 250 + [recent]
        )
        output = StringIO()
        call_command("clear_login_attempts", stdout=output)
        self.assertIn("250개", output.getvalue())
        self.assertEqual(LoginAttempt.objects.get().created_at, recent)

    # ----- 성공과 실패가 겹치는 순서 -----

    def begin(self):
        request = RequestFactory().get("/", REMOTE_ADDR="203.0.113.1")
        return login_limits.begin_attempt(request, "UP-TEST-001")

    def test_success_keeps_failures_that_are_not_finished_or_came_later(self):
        finished, checking, success, later = [self.begin() for _ in range(4)]
        login_limits.finish_attempt(finished, False)
        login_limits.finish_attempt(later, False)
        login_limits.finish_attempt(success, True)
        login_limits.finish_attempt(checking, False)
        counted = LoginAttempt.objects.filter(counts_for_id=True).order_by("pk")
        self.assertEqual(list(counted), [checking, later])
        self.assertEqual(LoginAttempt.objects.count(), 3)  # IP 횟수에는 모두 남는다.

    def test_interrupted_check_counts_as_failure(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.browser.client.raise_request_exception = False
        with patch("accounts.views.authenticate", side_effect=RuntimeError):
            for _ in range(5):
                self.assertError(self.browser.login(), 500, "SERVER_ERROR")
        self.assertBlocked(self.browser.login(), 300)


@FAST_HASH
class LoginAtTheSameTimeTests(TransactionTestCase):
    """여러 요청이 정말로 동시에 오는 경우. 요청마다 다른 DB 연결을 쓴다."""

    def setUp(self):
        self.user = add_member()

    def run_all(self, jobs):
        """모두 준비된 뒤 한꺼번에 시작한다. 결과는 jobs와 같은 순서"""
        barrier = Barrier(len(jobs))
        results = [None] * len(jobs)

        def run(number, job):
            try:
                barrier.wait(10)
                results[number] = job()
            except Exception as error:
                results[number] = error
            finally:
                connection.close()

        threads = [Thread(target=run, args=item) for item in enumerate(jobs)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return results

    def slow_check(self):
        """비밀번호 확인이 오래 걸리는 상황. 몇 번 확인했는지도 센다."""
        self.checks = 0
        lock = Lock()

        def check(*args, **kwargs):
            with lock:
                self.checks += 1
            time.sleep(0.3)
            return authenticate(*args, **kwargs)

        return patch("accounts.views.authenticate", check)

    def make_job(self, *args, ip="203.0.113.1"):
        browser = Browser(ip)
        browser.get("/auth/csrf")
        return lambda: browser.login(*args).status_code

    def test_same_id_from_many_ips(self):
        jobs = [self.make_job(WRONG, ip=f"203.0.113.{n}") for n in range(1, 21)]
        with self.slow_check():
            results = self.run_all(jobs)
        self.assertEqual(self.checks, 5)
        self.assertEqual((results.count(401), results.count(429)), (5, 15))

    def test_same_ip_with_many_ids(self):
        jobs = [self.make_job(WRONG, f"nobody-{n}") for n in range(40)]
        with self.slow_check():
            results = self.run_all(jobs)
        self.assertEqual(self.checks, 30)
        self.assertEqual((results.count(401), results.count(429)), (30, 10))

    def test_success_does_not_erase_failures_still_being_checked(self):
        """정상 로그인이 끝나는 동안 확인 중이던 실패 4번은 그대로 남는다."""
        started, succeeded = Event(), Event()
        waiting = Barrier(5)

        def check(request, username, password):
            if password == WRONG:
                waiting.wait(10)
                succeeded.wait(10)
            return authenticate(request, username=username, password=password)

        def succeed(job=self.make_job()):
            waiting.wait(10)
            try:
                return job()
            finally:
                succeeded.set()

        jobs = [self.make_job(WRONG) for _ in range(4)]
        with patch("accounts.views.authenticate", check):
            results = self.run_all([*jobs, succeed])
        self.assertEqual(results, [401, 401, 401, 401, 200])
        self.assertEqual(LoginAttempt.objects.filter(counts_for_id=True).count(), 4)
        self.assertEqual(self.make_job(WRONG)(), 401)  # 5번째
        self.assertEqual(self.make_job()(), 429)

    def test_password_change_that_is_being_saved(self):
        """비밀번호 변경이 저장되는 중이면 기다렸다가 새 비밀번호를 기준으로 판단한다."""
        with ThreadPoolExecutor(1) as pool:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=self.user.pk)
                job = pool.submit(self.run_all, [self.make_job()])
                time.sleep(0.4)
                self.assertFalse(job.done())
                user.set_password("other-pass-1")
                user.save()
            self.assertEqual(job.result(10), [401])
        self.assertFalse(UserSession.objects.exists())
        self.assertEqual(self.make_job("other-pass-1")(), 200)

    def test_two_devices_are_both_listed(self):
        """동시에 로그인해도 두 기기가 모두 세션 목록에 남는다."""
        results = self.run_all([self.make_job(ip=f"203.0.113.{n}") for n in (1, 2, 3)])
        self.assertEqual(results, [200, 200, 200])
        self.assertEqual(UserSession.objects.count(), 3)
        self.assertEqual(
            set(UserSession.objects.values_list("session_key", flat=True)),
            set(Session.objects.values_list("session_key", flat=True)),
        )


@FAST_HASH
class SessionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.browser.login()

    def change_session(self, **changes):
        session = self.browser.client.session
        session.update(changes)
        session.save()

    def assertLoggedOut(self, browser=None):
        response = (browser or self.browser).get("/auth/session")
        self.assertError(response, 401, "AUTH_REQUIRED")

    # ----- 90일, 1년 -----

    def test_each_request_extends_to_ninety_days(self):
        soon = timezone.now() + timedelta(days=1)
        Session.objects.update(expire_date=soon)
        response = self.browser.get("/auth/session")
        self.assertEqual(response.cookies["sessionid"]["max-age"], 90 * 24 * 60 * 60)
        left = Session.objects.get().expire_date - timezone.now()
        self.assertAlmostEqual(left, timedelta(days=90), delta=timedelta(minutes=1))

    def test_unused_session_expires_on_the_server(self):
        """브라우저에 쿠키가 남아 있어도 서버가 거절한다."""
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertLoggedOut()

    def test_login_ends_after_one_year_even_if_used(self):
        year = 365 * 24 * 60 * 60
        self.change_session(login_at=int(time.time()) - year + 60)
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)
        # 계속 써도 로그인 시각은 바뀌지 않는다.
        self.assertLess(self.browser.client.session["login_at"], time.time() - year + 120)
        self.change_session(login_at=int(time.time()) - year)
        self.assertLoggedOut()
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(UserSession.objects.count(), 0)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_one_year_passes_while_waiting_to_save(self):
        self.browser.login()
        real, now = auth.lock_user, time.time()

        def lock(user):
            clock = patch("accounts.auth.time.time", lambda: now + 365 * 24 * 60 * 60)
            clock.start()
            self.addCleanup(clock.stop)
            return real(user)

        with patch("accounts.auth.lock_user", lock):
            response = self.browser.send("patch", "/me/settings", {"language": "ko"})
        self.assertError(response, 401, "AUTH_REQUIRED")
        self.user.refresh_from_db()
        self.assertEqual(self.user.language, "en")

    def test_session_without_login_time_is_rejected(self):
        session = self.browser.client.session
        del session["login_at"]
        session.save()
        self.assertLoggedOut()

    # ----- 세션 목록과 로그아웃 -----

    def test_login_is_listed_and_logout_removes_it(self):
        listed = UserSession.objects.get()
        self.assertEqual((listed.user, listed.session_key), (self.user, self.browser.session_key))
        other = Browser("203.0.113.2")
        other.login()
        stolen = self.browser.session_key

        response = self.browser.send("post", "/auth/logout")
        self.assertEqual((response.status_code, response.content), (204, b""))
        self.assertLoggedOut()
        self.assertEqual(UserSession.objects.get().session_key, other.session_key)
        self.assertEqual(other.get("/auth/session").status_code, 200)
        # 로그아웃 전의 쿠키를 다시 보내도 쓸 수 없다.
        self.browser.client.cookies["sessionid"] = stolen
        self.assertLoggedOut()

    def test_logout_needs_login_and_csrf_token(self):
        self.assertError(Browser().send("post", "/auth/logout"), 401, "AUTH_REQUIRED")
        response = self.browser.client.post(f"{API}/auth/logout", content_type=JSON)
        self.assertError(response, 403, "CSRF_FAILED")
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)

    def test_login_again_replaces_the_session(self):
        old = self.browser.session_key
        add_member("UP-TEST-002")
        self.browser.login(username="UP-TEST-002")
        self.assertNotEqual(self.browser.session_key, old)
        self.assertEqual(UserSession.objects.get().user.username, "UP-TEST-002")
        self.assertFalse(Session.objects.filter(session_key=old).exists())

    def test_failed_login_keeps_the_current_session(self):
        self.browser.login(WRONG)
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)

    def test_ending_a_listed_session_logs_that_device_out(self):
        """세션 목록으로 다른 기기를 끊을 수 있다. 모든 기기 로그아웃에 쓴다."""
        UserSession.objects.get().end()
        self.assertLoggedOut()

    def test_expired_session_leaves_the_list_at_next_login(self):
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))
        other = Browser("203.0.113.2")
        other.login()
        self.assertEqual(UserSession.objects.get().session_key, other.session_key)

    # ----- 계정이 바뀐 경우 -----

    def test_password_change_and_deactivation_end_the_session(self):
        self.user.set_password("new-pass-1")
        self.user.save()
        self.assertLoggedOut()
        self.browser.login("new-pass-1")
        User.objects.update(is_active=False)
        self.assertLoggedOut()

    def test_admin_session_cannot_use_member_api(self):
        """is_staff와 is_superuser 중 하나만 켜져 있어도 거절한다."""
        for changes in [
            {"is_staff": True, "email": "admin@example.com"},
            {"is_superuser": True},
        ]:
            with self.subTest(changes):
                browser = Browser()
                browser.client.force_login(add_member(f"admin-{len(changes)}", **changes))
                self.assertLoggedOut(browser)
                self.assertError(browser.get("/me/consents"), 401, "AUTH_REQUIRED")

    def test_member_who_becomes_admin_loses_the_member_session(self):
        User.objects.filter(pk=self.user.pk).update(is_superuser=True)
        self.assertLoggedOut()


@FAST_HASH
class ChangedDuringLoginTests(ApiTestCase):
    """비밀번호를 확인한 뒤 세션을 만들기 전에 회원 정보가 바뀐 경우"""

    def test_login_is_refused(self):
        users = User.objects.filter(pk=self.user.pk)
        original = users.values().get()
        changes = {
            "비밀번호": {"password": make_password("other-pass-1")},
            "이용 중지": {"is_active": False},
            "관리자": {"is_staff": True, "email": "admin@example.com"},
            "최고 관리자": {"is_superuser": True},
            "회원 유형": {"member_type": "general"},
        }
        for name, fields in changes.items():

            def check(request, fields=fields, **data):
                user = authenticate(request, **data)
                users.update(**fields)
                return user

            with self.subTest(name), patch("accounts.views.authenticate", check):
                LoginAttempt.objects.all().delete()
                browser = Browser()
                self.assertError(browser.login(), 401, "INVALID_CREDENTIALS")
                self.assertNotIn("sessionid", browser.client.cookies)
                self.assertFalse(Session.objects.exists())
                self.assertFalse(UserSession.objects.exists())
                self.assertIsNone(users.get().last_login)
                # 실패로 센다.
                self.assertTrue(LoginAttempt.objects.get(finished=True).counts_for_id)
            users.update(**original)
        self.assertEqual(self.browser.login().status_code, 200)

    def test_refused_login_keeps_the_current_session(self):
        self.browser.login()
        add_member("UP-TEST-002")

        def check(request, **data):
            user = authenticate(request, **data)
            User.objects.filter(pk=user.pk).update(is_active=False)
            return user

        with patch("accounts.views.authenticate", check):
            response = self.browser.login(username="UP-TEST-002")
        self.assertError(response, 401, "INVALID_CREDENTIALS")
        self.assertEqual(self.browser.get("/auth/session").json()["user"]["id"], str(self.user.pk))

    def test_response_uses_the_latest_language(self):
        def check(request, **data):
            user = authenticate(request, **data)
            User.objects.filter(pk=user.pk).update(language="ko")
            return user

        with patch("accounts.views.authenticate", check):
            self.assertEqual(self.browser.login().json()["user"]["language"], "ko")


@FAST_HASH
class AccessTests(ApiTestCase):
    """api.md 2장의 표대로 상태마다 쓸 수 있는 API가 나뉘는지"""

    def setUp(self):
        super().setUp()
        for kind in consents.Kind.values:
            add_version(kind)

    def test_before_login(self):
        self.assertEqual(self.browser.get("/consents/current?language=en").status_code, 200)
        for method, path in [
            ("post", "/auth/logout"),
            ("post", "/consents"),
            ("patch", "/me/settings"),
            ("post", "/me/consents/recording_ai/withdraw"),
        ]:
            with self.subTest(path):
                self.assertError(self.browser.send(method, path, {}), 401, "AUTH_REQUIRED")
        for path in ["/auth/session", "/me/consents"]:
            with self.subTest(path):
                self.assertError(self.browser.get(path), 401, "AUTH_REQUIRED")

    def test_before_consent(self):
        self.browser.login()
        details = {"kinds": ["terms", "privacy"]}
        for response in [
            self.browser.get("/me/consents"),
            self.browser.send("post", "/me/consents/recording_ai/withdraw"),
        ]:
            self.assertError(response, 403, "CONSENT_REQUIRED", details)
        # 동의 전에도 쓸 수 있는 API
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)
        self.assertEqual(self.browser.get("/consents/current?language=en").status_code, 200)
        data = {"language": "zh"}
        self.assertEqual(self.browser.send("patch", "/me/settings", data).status_code, 200)
        self.assertEqual(self.browser.send("post", "/auth/logout").status_code, 204)
        self.browser.login()
        data = {"language": "en", "consents": AGREE_ALL}
        self.assertEqual(self.browser.send("post", "/consents", data).status_code, 200)
        self.assertEqual(self.browser.get("/me/consents").status_code, 200)

    def test_new_terms_close_member_api_again(self):
        self.browser.login()
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        self.assertEqual(self.browser.get("/me/consents").status_code, 200)
        add_version("terms", "v2", days=0)
        details = {"kinds": ["terms"]}
        self.assertError(self.browser.get("/me/consents"), 403, "CONSENT_REQUIRED", details)
        self.assertEqual(self.browser.get("/auth/session").json()["requiredConsents"], ["terms"])

    def test_every_api_that_saves_checks_the_member_again(self):
        """저장하는 회원 API를 새로 만들 때 auth.lock_request()를 빠뜨리면 실패한다."""
        no_need = {
            "LoginView",  # start_session()이 회원을 잠그고 다시 확인한다.
            "LogoutView",  # 지금 세션만 지운다.
            "GoogleSignupView",  # 아직 회원이 아니다. sign_up()이 Google 번호로 잠근다.
        }
        missing = set()
        for pattern in [*accounts.urls.urlpatterns, *practice.urls.urlpatterns]:
            view = getattr(pattern.callback, "cls", None)
            for name in ["post", "put", "patch", "delete"]:
                method = getattr(view, name, None)
                if method and "auth.lock_request(self)" not in getsource(method):
                    missing.add(view.__name__)
        self.assertEqual(missing, no_need)

    def test_api_without_a_permission_is_for_members_only(self):
        self.assertEqual(api_settings.DEFAULT_PERMISSION_CLASSES, [auth.Member])
        self.assertEqual(api_settings.DEFAULT_AUTHENTICATION_CLASSES, [auth.MemberAuthentication])


@FAST_HASH
class ConsentApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        for kind in consents.Kind.values:
            add_version(kind)
        self.browser.login()

    def agree(self, *items, language="en"):
        data = {"language": language, "consents": list(items)}
        return self.browser.send("post", "/consents", data)

    def test_current_text_in_each_language(self):
        for language, content in [("en", "Sample"), ("ko", "예시"), ("zh", "示例")]:
            items = self.browser.get(f"/consents/current?language={language}").json()["items"]
            self.assertEqual([item["kind"] for item in items], ["terms", "privacy", "recording_ai"])
            self.assertEqual(
                items[0],
                {"kind": "terms", "version": "v1", "language": language, "content": content},
            )
        items = self.browser.get("/consents/current?language=en&kind=recording_ai").json()["items"]
        self.assertEqual([item["kind"] for item in items], ["recording_ai"])

    def test_current_text_wrong_query(self):
        for query, details in [
            ("", {"language": "required"}),
            ("?language=ja", {"language": "invalid_choice"}),
            ("?language=en&kind=ads", {"kind": "invalid_choice"}),
        ]:
            response = self.browser.get(f"/consents/current{query}")
            self.assertError(response, 400, "VALIDATION_ERROR", details)

    def test_missing_text_is_not_an_empty_list(self):
        consents.ConsentVersion.objects.filter(kind="privacy").delete()
        for query in ["language=en", "language=en&kind=privacy"]:
            response = self.browser.get(f"/consents/current?{query}")
            self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE")

    def test_agree_and_withdraw(self):
        recording = {"kind": "recording_ai", "version": "v1", "agreed": True}
        response = self.agree(*AGREE_ALL, recording, language="ko")
        self.assertEqual(response.json(), self.browser.get("/me/consents").json())
        status = response.json()["items"][2]
        self.assertRegex(status.pop("agreedAt"), r"^\d{4}-\d\d-\d\dT[\d:.]+Z$")
        self.assertEqual(
            status,
            {
                "kind": "recording_ai",
                "valid": True,
                "agreedVersion": "v1",
                "currentVersion": "v1",
                "withdrawnAt": None,
            },
        )
        self.assertEqual(set(ConsentRecord.objects.values_list("language", flat=True)), {"ko"})
        self.assertTrue(self.browser.get("/auth/session").json()["recordingConsentValid"])

        for _ in range(2):  # 이미 철회했어도 200
            response = self.browser.send("post", "/me/consents/recording_ai/withdraw")
            status = response.json()["items"][2]
            self.assertEqual((status["valid"], status["agreedVersion"]), (False, "v1"))
            self.assertIsNotNone(status["withdrawnAt"])
        self.assertFalse(self.browser.get("/auth/session").json()["recordingConsentValid"])

    def test_one_wrong_item_saves_nothing(self):
        def wrong(field, code):
            return {"consents": {"1": {field: code}}}

        terms, privacy = AGREE_ALL
        for items, details in [
            ([], {"consents": {"non_field_errors": "empty"}}),
            ([terms, terms], {"consents": "duplicate"}),
            # 배열 안의 오류는 몇 번째(0부터)인지도 알려 준다.
            ([terms, {**privacy, "kind": "ads"}], wrong("kind", "invalid_choice")),
            ([terms, {**privacy, "agreed": False}], wrong("agreed", "not_agreed")),
            ([terms, {**privacy, "agreed": "true"}], wrong("agreed", "not_agreed")),
            ([terms, {**privacy, "agreed": 1}], wrong("agreed", "not_agreed")),
            ([terms, {**privacy, "agreed": None}], wrong("agreed", "null")),
            ([terms, {"kind": "privacy", "version": "v1"}], wrong("agreed", "required")),
        ]:
            with self.subTest(items):
                self.assertError(self.agree(*items), 400, "VALIDATION_ERROR", details)
        for version in ["v0", " v1"]:
            response = self.agree(terms, {**privacy, "version": version})
            self.assertError(response, 409, "CONSENT_VERSION_CHANGED")
        self.assertEqual(ConsentRecord.objects.count(), 0)

    def test_status_before_any_text_or_consent(self):
        consents.ConsentVersion.objects.filter(kind="recording_ai").delete()
        status = self.agree(*AGREE_ALL).json()["items"][2]
        self.assertEqual(
            status,
            {
                "kind": "recording_ai",
                "valid": False,
                "agreedVersion": None,
                "currentVersion": None,
                "agreedAt": None,
                "withdrawnAt": None,
            },
        )


@FAST_HASH
class SettingsAndGoogleTests(ApiTestCase):
    def test_language_belongs_to_one_member(self):
        other = add_member("UP-TEST-002")
        self.browser.login()
        response = self.browser.send("patch", "/me/settings", {"language": "zh"})
        self.assertEqual(response.json(), self.browser.get("/auth/session").json())
        self.browser.send("post", "/auth/logout")
        self.assertEqual(self.browser.login().json()["user"]["language"], "zh")
        other.refresh_from_db()
        self.assertEqual(other.language, "en")

    def test_only_language_can_be_changed(self):
        self.browser.login()
        data = {"language": "ko", "is_staff": True, "username": "changed", "id": "999"}
        self.assertEqual(self.browser.send("patch", "/me/settings", data).status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.username, self.user.is_staff), ("UP-TEST-001", False))
        response = self.browser.send("patch", "/me/settings", {"language": "ja"})
        self.assertError(response, 400, "VALIDATION_ERROR", {"language": "invalid_choice"})

    def test_google_is_closed_without_settings(self):
        response = self.browser.get("/auth/google/signup")
        self.assertEqual(response.json(), {"pending": False, "displayName": None, "email": None})
        data = {"language": "en", "consents": AGREE_ALL}
        response = self.browser.send("post", "/auth/google/signup", data)
        self.assertError(response, 409, "INVALID_STATE")

        token = self.browser.client.cookies["csrftoken"].value
        form = {"csrfmiddlewaretoken": token, "next": "https://example.com"}
        with self.settings(GOOGLE_CLIENT_ID=""), self.assertLogs("accounts.google", "ERROR"):
            response = self.browser.client.post(f"{API}/auth/google/start", form)
        self.assertRedirects(response, "/login?error=google", fetch_redirect_response=False)
        self.assertEqual(self.browser.client.post(f"{API}/auth/google/start").status_code, 403)
        self.assertEqual(self.browser.get("/auth/session").status_code, 401)
        self.assertEqual(User.objects.count(), 1)
