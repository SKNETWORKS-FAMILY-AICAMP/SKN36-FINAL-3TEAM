import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import partial
from threading import Barrier, Event
from unittest.mock import patch

from allauth.usersessions.models import UserSession
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.models import Session
from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts import consents, deletion
from accounts.models import ConsentRecord, DeletionRequest, User
from accounts.test_consents import add_version
from accounts.test_login import (
    AGREE_ALL,
    FAST_HASH,
    JSON,
    PASSWORD,
    WRONG,
    ApiTestCase,
    Browser,
    add_member,
)
from config.api import ApiError

DAY = timedelta(days=1)
PENDING = {
    "user": None,
    "deletionPending": True,
    "requiredConsents": [],
    "recordingConsentValid": False,
}


def add_request(user, days_ago=0, status="received", **changes):
    """며칠 전에 접수한 탈퇴 요청"""
    requested_at = timezone.now() - days_ago * DAY
    fields = {"requested_at": requested_at, "scheduled_at": requested_at + 7 * DAY, **changes}
    return DeletionRequest.objects.create(user=user, status=status, **fields)


class DeletionTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        for kind in consents.Kind.values:
            add_version(kind)
        self.browser.login()

    def confirm(self, password=PASSWORD, browser=None):
        data = {"password": password}
        return (browser or self.browser).send("post", "/me/deletion/reauth", data)

    def request(self, browser=None):
        return (browser or self.browser).send("post", "/me/deletion")

    def cancel(self, browser=None):
        return (browser or self.browser).send("post", "/me/deletion/cancel")


@FAST_HASH
class ReauthTests(DeletionTestCase):
    def test_deletion_needs_reauth(self):
        """탈퇴 화면을 거치지 않고 바로 요청해도 거절한다."""
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")
        self.assertError(self.confirm(WRONG), 401, "INVALID_CREDENTIALS")
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")
        self.assertFalse(DeletionRequest.objects.exists())
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)

    def test_reauth_lasts_five_minutes(self):
        now = int(time.time())
        for seconds, status in [(300, 403), (299, 202)]:
            with self.subTest(seconds), patch("accounts.deletion.time") as clock:
                clock.time.return_value = now
                body = self.confirm().json()
                self.assertTrue(body["reauthenticated"])
                expires_at = datetime.fromisoformat(body["expiresAt"])
                self.assertEqual(expires_at.timestamp(), now + 300)
                clock.time.return_value = now + seconds
                self.assertEqual(self.request().status_code, status)

    def test_reauth_does_not_last_after_cancel(self):
        self.confirm()
        self.request()
        self.browser.login()
        self.cancel()
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")

    def test_reauth_belongs_to_one_member_and_one_device(self):
        self.confirm()
        phone = Browser()
        phone.login()
        self.assertError(self.request(phone), 403, "REAUTH_REQUIRED")
        # 세션에 다른 회원의 기록이 남아 있어도 쓰지 않는다.
        other = add_member("UP-TEST-002")
        session = self.browser.client.session
        session[deletion.REAUTH] = {"user": other.pk, "at": int(time.time())}
        session.save()
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")
        # 같은 브라우저에서 다른 회원으로 로그인하면 이어지지 않는다.
        self.confirm()
        self.browser.login(username="UP-TEST-002")
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")

    def test_wrong_input(self):
        for data, reason in [
            ({}, "required"),
            ({"code": "123456"}, "required"),
            ({"password": ""}, "blank"),
            ({"password": "a" * 129}, "max_length"),
        ]:
            with self.subTest(data):
                response = self.browser.send("post", "/me/deletion/reauth", data)
                self.assertError(response, 400, "VALIDATION_ERROR", {"password": reason})

    def test_failures_are_counted_together_with_login(self):
        for _ in range(3):
            self.assertError(self.confirm(WRONG), 401, "INVALID_CREDENTIALS")
        phone = Browser("203.0.113.2")
        for _ in range(2):
            self.assertError(phone.login(WRONG), 401, "INVALID_CREDENTIALS")
        self.assertBlocked(self.confirm(), 300)
        self.assertBlocked(phone.login(), 300)

    def test_google_member_is_not_confirmed_yet(self):
        """이메일 코드를 만들기 전이다. 비밀번호로 대신 확인하지 않는다."""
        self.assertError(
            self.browser.send("post", "/me/deletion/email-code"), 409, "INVALID_STATE"
        )
        User.objects.filter(pk=self.user.pk).update(member_type="general")
        for response in [
            self.browser.send("post", "/me/deletion/email-code"),
            self.browser.send("post", "/me/deletion/reauth", {"code": "123456"}),
            self.confirm(),
        ]:
            self.assertError(response, 503, "TEMPORARILY_UNAVAILABLE")
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")

    def test_csrf_token_is_required(self):
        self.confirm()
        for path in ["", "/reauth", "/email-code", "/cancel"]:
            with self.subTest(path):
                response = self.browser.client.post(
                    f"/api/v1/me/deletion{path}", content_type=JSON
                )
                self.assertError(response, 403, "CSRF_FAILED")
        self.assertFalse(DeletionRequest.objects.exists())


@FAST_HASH
class RequestAndCancelTests(DeletionTestCase):
    def test_request_logs_out_every_device(self):
        other = add_member("UP-TEST-002")
        phone, stranger = Browser(), Browser()
        phone.login()
        stranger.login(username="UP-TEST-002")
        before = timezone.now()
        self.confirm()
        response = self.request()
        self.assertEqual(response.status_code, 202)
        saved = DeletionRequest.objects.get()
        self.assertTrue(before <= saved.requested_at <= timezone.now())
        self.assertEqual(saved.scheduled_at - saved.requested_at, 7 * DAY)
        body = response.json()
        self.assertEqual(datetime.fromisoformat(body.pop("requestedAt")), saved.requested_at)
        self.assertEqual(datetime.fromisoformat(body.pop("scheduledAt")), saved.scheduled_at)
        self.assertEqual(body, {"status": "received", "canCancel": True, "language": "en"})

        for browser in [self.browser, phone]:
            self.assertError(browser.get("/auth/session"), 401, "AUTH_REQUIRED")
        self.assertFalse(UserSession.objects.filter(user=self.user).exists())
        self.assertEqual(Session.objects.count(), 1)  # 다른 회원은 그대로
        self.assertEqual(stranger.get("/auth/session").json()["user"]["id"], str(other.pk))
        self.assertIsNone(stranger.get("/me/deletion").json())

    def test_nothing_is_saved_if_logout_fails(self):
        self.confirm()
        self.browser.client.raise_request_exception = False
        with patch("accounts.deletion.UserSession.end", side_effect=RuntimeError):
            self.assertEqual(self.request().status_code, 500)
        self.assertFalse(DeletionRequest.objects.exists())
        self.assertEqual(self.browser.get("/auth/session").status_code, 200)
        # 접수되지 않았으므로 5분 안에는 본인 확인을 다시 하지 않아도 된다.
        with patch("accounts.deletion.time.time", return_value=time.time() + 300):
            self.assertError(self.request(), 403, "REAUTH_REQUIRED")
        self.assertEqual(self.request().status_code, 202)

    def test_no_member_data_is_deleted_or_changed(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        members, records = User.objects.exclude(pk=None), ConsentRecord.objects.all()
        before = list(members.values()), list(records.values())
        self.confirm()
        self.request()
        self.assertEqual((list(members.values()), list(records.values())), before)

    def test_only_status_cancel_and_logout_while_pending(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        add_request(self.user)
        self.assertEqual(self.browser.get("/auth/session").json(), PENDING)
        agree = {"language": "en", "consents": AGREE_ALL}
        for method, path, data in [
            ("get", "/me/consents", None),
            ("get", "/me/dashboard", None),
            ("get", "/practice/attempts", None),
            ("post", "/consents", agree),
            ("post", "/me/consents/recording_ai/withdraw", None),
            ("patch", "/me/settings", {"language": "ko"}),
            ("post", "/me/deletion/email-code", None),
            ("post", "/me/deletion/reauth", {"password": PASSWORD}),
            ("post", "/me/deletion", None),
        ]:
            with self.subTest(path):
                response = (
                    self.browser.get(path)
                    if method == "get"
                    else self.browser.send(method, path, data)
                )
                self.assertError(response, 403, "ACCOUNT_DELETION_PENDING")
        self.assertEqual(self.browser.get("/me/deletion").json()["status"], "received")
        self.assertEqual(self.browser.send("post", "/auth/logout").status_code, 204)
        # 다시 로그인해도 탈퇴 중이라는 것만 알 수 있다.
        self.assertEqual(self.browser.login().json(), PENDING)

    def test_pending_is_checked_before_consent(self):
        add_request(self.user)
        self.assertError(self.browser.get("/me/consents"), 403, "ACCOUNT_DELETION_PENDING")

    def test_member_without_consent_can_request_and_cancel(self):
        self.confirm()
        self.assertEqual(self.request().status_code, 202)
        self.browser.login()
        body = self.cancel().json()
        self.assertEqual(body["requiredConsents"], ["terms", "privacy"])
        self.assertEqual(body["user"]["id"], str(self.user.pk))
        self.assertFalse(body["deletionPending"])

    def test_cancel_works_even_after_seven_days(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        saved = add_request(self.user, days_ago=30)
        self.assertTrue(self.browser.get("/me/deletion").json()["canCancel"])
        self.assertEqual(self.cancel().json()["requiredConsents"], [])
        saved.refresh_from_db()
        self.assertEqual(saved.status, "cancelled")
        self.assertIsNotNone(saved.cancelled_at)
        self.assertIsNone(self.browser.get("/me/deletion").json())
        self.assertEqual(self.browser.get("/me/dashboard").status_code, 200)

    def test_new_terms_are_asked_again_after_cancel(self):
        consents.save_consents(self.user, "en", {"terms": "v1", "privacy": "v1"})
        add_request(self.user)
        add_version("terms", "v2", days=0)
        self.assertEqual(self.cancel().json()["requiredConsents"], ["terms"])

    def test_cancel_twice_changes_nothing(self):
        saved = add_request(self.user)
        self.cancel()
        saved.refresh_from_db()
        self.assertEqual(self.cancel().status_code, 200)
        self.assertEqual(DeletionRequest.objects.get().cancelled_at, saved.cancelled_at)

    def test_request_again_after_cancel_starts_a_new_week(self):
        first = add_request(self.user, days_ago=6)
        self.cancel()
        self.assertError(self.request(), 403, "REAUTH_REQUIRED")
        self.confirm()
        self.assertEqual(self.request().status_code, 202)
        second = DeletionRequest.objects.exclude(pk=first.pk).get()
        self.assertGreater(second.scheduled_at, timezone.now() + 6 * DAY)

    def test_started_deletion_cannot_be_cancelled(self):
        now = timezone.now()
        saved = add_request(self.user, days_ago=8, status="processing", started_at=now)
        for status in ["processing", "partial_failed", "completed"]:
            with self.subTest(status):
                saved.status = status
                saved.completed_at = now if status == "completed" else None
                saved.save()
                self.assertFalse(self.browser.get("/me/deletion").json()["canCancel"])
                self.assertError(self.cancel(), 409, "DELETION_ALREADY_STARTED")

    def test_login_is_required(self):
        browser = Browser()
        self.assertError(browser.get("/me/deletion"), 401, "AUTH_REQUIRED")
        for response in [self.confirm(browser=browser), self.request(browser), self.cancel(browser)]:
            self.assertError(response, 401, "AUTH_REQUIRED")


class DeletionRuleTests(ApiTestCase):
    """함수를 거치지 않아도 DB가 막는지"""

    def assertRefused(self, name, **fields):
        with self.assertRaisesMessage(IntegrityError, name), transaction.atomic():
            add_request(self.user, **fields)

    def test_one_open_request_per_member(self):
        add_request(self.user, days_ago=1, status="cancelled", cancelled_at=timezone.now())
        add_request(self.user)
        self.assertRefused("deletion_request_open_unique")

    def test_wrong_status_or_time(self):
        now = timezone.now()
        for name, fields in {
            "status_valid": {"status": "deleted", "started_at": now, "days_ago": 8},
            "waits_seven_days": {"scheduled_at": now + 6 * DAY},
            "not_started_early": {"status": "processing", "started_at": now, "days_ago": 6},
            "started_at_valid": {"status": "processing", "days_ago": 8},
            "cancelled_at_valid": {"status": "cancelled"},
            "cancelled_after_request": {"status": "cancelled", "cancelled_at": now - DAY},
            "completed_after_start": {
                "status": "completed",
                "started_at": now,
                "completed_at": now - timedelta(seconds=1),
                "days_ago": 8,
            },
            "completed_at_valid": {"status": "completed", "started_at": now, "days_ago": 8},
        }.items():
            with self.subTest(name):
                self.assertRefused(f"deletion_request_{name}", **fields)


@FAST_HASH
class DeletionAtTheSameTimeTests(TransactionTestCase):
    """여러 요청이 정말로 겹치는 경우. 요청마다 다른 DB 연결을 쓴다."""

    def setUp(self):
        self.user = add_member()
        for kind in consents.Kind.values:
            add_version(kind)
        versions = {kind: "v1" for kind in consents.Kind.values}
        consents.save_consents(self.user, "en", versions)
        self.browser = Browser()
        self.browser.login()

    def confirm(self):
        data = {"password": PASSWORD}
        self.assertEqual(self.browser.send("post", "/me/deletion/reauth", data).status_code, 200)

    def copy_browser(self):
        """같은 쿠키를 쓰는 브라우저. 한 기기에서 요청을 여러 번 보내는 것과 같다."""
        copy = Browser()
        for name, cookie in self.browser.client.cookies.items():
            copy.client.cookies[name] = cookie.value
        return copy

    def start(self, pool, job):
        def run():
            try:
                return job()
            finally:
                connection.close()

        return pool.submit(run)

    def assertNoSessionLeft(self):
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(UserSession.objects.count(), 0)

    def test_reauth_is_used_once_by_many_requests(self):
        self.confirm()
        barrier = Barrier(8)

        def job(browser):
            barrier.wait(10)
            return browser.send("post", "/me/deletion").status_code

        browsers = [self.copy_browser() for _ in range(8)]
        with ThreadPoolExecutor(8) as pool:
            jobs = [self.start(pool, partial(job, browser)) for browser in browsers]
            results = sorted(item.result(20) for item in jobs)
        self.assertEqual(results, [202] + [401] * 7)
        self.assertEqual(DeletionRequest.objects.count(), 1)
        self.assertNoSessionLeft()

    def test_login_in_progress_is_ended_too(self):
        """다른 기기의 로그인이 세션 목록에 등록되기 직전에 탈퇴를 요청한 경우"""
        self.confirm()
        saved, go = Event(), Event()
        register = UserSession.objects.create_from_request

        def slow_register(request):
            saved.set()
            go.wait(10)
            return register(request)

        phone = Browser()
        phone.get("/auth/csrf")
        path = "accounts.auth.UserSession.objects.create_from_request"
        with patch(path, slow_register), ThreadPoolExecutor(2) as pool:
            login = self.start(pool, phone.login)
            self.assertTrue(saved.wait(10))
            request = self.start(pool, partial(self.browser.send, "post", "/me/deletion"))
            time.sleep(0.3)
            go.set()
            self.assertEqual(request.result(10).status_code, 202)
            login.result(10)
        self.assertNoSessionLeft()
        self.assertError401(phone.get("/me/dashboard"))

    def assertError401(self, response):
        self.assertEqual((response.status_code, response.json()["code"]), (401, "AUTH_REQUIRED"))

    def send_late(self, phone, method, path, data, change):
        """권한 확인을 통과한 요청이 저장하기 직전에 change가 먼저 끝난 경우"""
        with ThreadPoolExecutor(1) as pool:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=self.user.pk)
                job = self.start(pool, partial(phone.send, method, path, data))
                time.sleep(0.4)
                self.assertFalse(job.done())
                change()
            return job.result(10)

    def end_sessions(self):
        for session in UserSession.objects.filter(user=self.user):
            session.end()

    def read_all(self):
        return [
            list(table.objects.order_by("pk").values())
            for table in (User, ConsentRecord, DeletionRequest)
        ]

    def test_late_request_of_an_ended_session_changes_nothing(self):
        add_version("terms", "v2", days=0)
        consents.save_consents(self.user, "en", {"terms": "v2"})
        add_version("privacy", "v2", days=0)
        agree = [{"kind": "privacy", "version": "v2", "agreed": True}]
        requests = [
            ("patch", "/me/settings", {"language": "ko"}),
            ("post", "/consents", {"language": "en", "consents": agree}),
            ("post", "/me/deletion/reauth", {"password": PASSWORD}),
            ("post", "/me/deletion", None),
            ("post", "/me/deletion/cancel", None),
        ]
        # 탈퇴가 접수만 된 경우와, 취소까지 끝나 탈퇴 중이 아닌 경우
        for cancelled in [False, True]:
            for method, path, data in requests:
                with self.subTest(path, cancelled=cancelled):
                    self.browser.login()
                    self.confirm()

                    def change(cancelled=cancelled):
                        add_request(self.user)
                        self.end_sessions()
                        if cancelled:
                            deletion.cancel_deletion(self.user)
                        self.before = self.read_all()

                    response = self.send_late(self.browser, method, path, data, change)
                    self.assertError401(response)
                    self.assertEqual(self.read_all(), self.before)
                    deletion.cancel_deletion(self.user)

    def test_late_withdrawal_of_an_ended_session_changes_nothing(self):
        for cancelled in [False, True]:
            with self.subTest(cancelled=cancelled):
                self.browser.login()

                def change(cancelled=cancelled):
                    add_request(self.user)
                    self.end_sessions()
                    if cancelled:
                        deletion.cancel_deletion(self.user)

                path = "/me/consents/recording_ai/withdraw"
                self.assertError401(self.send_late(self.browser, "post", path, None, change))
                self.assertFalse(ConsentRecord.objects.exclude(withdrawn_at=None).exists())
                deletion.cancel_deletion(self.user)

    def test_member_rights_are_checked_again_before_saving(self):
        """세션은 남아 있지만 기다리는 동안 회원의 권한이 바뀐 경우"""
        users = User.objects.filter(pk=self.user.pk)
        original = users.values().get()
        other_password = make_password("other-pass-1")
        for fields in [{"is_active": False}, {"is_superuser": True}, {"password": other_password}]:
            with self.subTest(fields):
                self.browser.login()
                response = self.send_late(
                    self.browser, "patch", "/me/settings", {"language": "ko"},
                    lambda fields=fields: users.update(**fields),
                )
                self.assertError401(response)
                self.assertEqual(users.get().language, "en")
                users.update(**{name: original[name] for name in fields})
        # 본인 확인도 예전 비밀번호로는 끝나지 않는다.
        self.browser.login()
        response = self.send_late(
            self.browser, "post", "/me/deletion/reauth", {"password": PASSWORD},
            lambda: users.update(password=other_password),
        )
        self.assertError401(response)
        users.update(password=original["password"])
        # 새 약관이 적용되면 동의가 필요한 기능은 쓸 수 없다.
        self.browser.login()
        response = self.send_late(
            self.browser, "post", "/me/consents/recording_ai/withdraw", None,
            lambda: add_version("terms", "v2", days=0),
        )
        self.assertEqual(response.json()["code"], "CONSENT_REQUIRED")
        self.assertFalse(ConsentRecord.objects.exclude(withdrawn_at=None).exists())

    def test_logins_and_deletion_together(self):
        """로그인이 탈퇴보다 먼저 끝났으면 로그아웃되고, 나중이면 탈퇴 중으로 남는다."""
        self.confirm()
        phones = [Browser(f"203.0.113.{number}") for number in range(2, 6)]
        for phone in phones:
            phone.get("/auth/csrf")
        barrier = Barrier(5)

        def job(send):
            barrier.wait(10)
            return send().status_code

        with ThreadPoolExecutor(5) as pool:
            sends = [phone.login for phone in phones]
            sends.append(partial(self.browser.send, "post", "/me/deletion"))
            results = [item.result(20) for item in [self.start(pool, partial(job, s)) for s in sends]]
        self.assertEqual(results[-1], 202)
        self.assertLessEqual(set(results[:-1]), {200, 401})
        for phone in phones:
            code = phone.get("/me/dashboard").json()["code"]
            self.assertIn(code, ["AUTH_REQUIRED", "ACCOUNT_DELETION_PENDING"])
        # 목록에 없는 세션이 남으면 다음 모든 기기 로그아웃에서 빠진다.
        self.assertEqual(
            set(Session.objects.values_list("session_key", flat=True)),
            set(UserSession.objects.values_list("session_key", flat=True)),
        )

    def test_cancel_waits_for_a_deletion_that_is_starting(self):
        saved = add_request(self.user, days_ago=8)
        with ThreadPoolExecutor(1) as pool:
            with transaction.atomic():
                row = DeletionRequest.objects.select_for_update().get(pk=saved.pk)
                job = self.start(pool, partial(self.browser.send, "post", "/me/deletion/cancel"))
                time.sleep(0.3)
                self.assertFalse(job.done())
                row.status, row.started_at = "processing", timezone.now()
                row.save()
            response = job.result(10)
        self.assertEqual(response.json()["code"], "DELETION_ALREADY_STARTED")
        saved.refresh_from_db()
        self.assertEqual(saved.status, "processing")
