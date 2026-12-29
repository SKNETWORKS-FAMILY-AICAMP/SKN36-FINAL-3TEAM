import json
from datetime import datetime, timedelta, timezone as utc_timezone
from inspect import getsource
from unittest.mock import patch

from django.contrib.sessions.models import Session
from django.core import serializers
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import get_resolver
from django.utils import timezone

from accounts import admin_auth, admin_log, admin_otp, admin_views
from accounts.models import (
    AdminLog,
    AdminOtp,
    ConsentRecord,
    DeletionRequest,
    User,
)
from accounts.test_admin import (
    COOKIE,
    AdminBrowser,
    AdminTestCase,
    add_admin,
    copy_admin,
    get_code,
)
from accounts.test_consents import add_version
from accounts.test_login import FAST_HASH, JSON, add_member
from inquiries.models import Inquiry
from practice.models import Attempt, EvaluationResult, Recording

SEARCH = "/admin/members/search"
NOW = timezone.now().replace(microsecond=0)

# 새 관리자 API를 만들면 여기에도 적어야 테스트가 통과한다. {번호}는 테스트에서 바꾼다.
LOGIN_ADDRESSES = {"auth/login", "auth/otp", "auth/session", "auth/logout"}
ADDRESSES = [
    ("get", "overview", "overview_view"),
    ("post", "members/search", "member_search"),
    ("get", "members/{user}", "member_view"),
    ("get", "deletions", "deletion_list"),
    ("get", "deletions/{request}", "deletion_view"),
    ("post", "deletions/{request}/start", "deletion_start"),
    ("post", "deletions/{request}/retry", "deletion_retry"),
]


CONTENT_ADDRESSES = [("get", "contents"), ("post", "contents"), ("patch", "contents/{motion}")]
FAQ_ADDRESSES = [("get", "faqs"), ("post", "faqs"), ("patch", "faqs/{faq}")]
INQUIRY_ADDRESSES = [
    ("get", "inquiries"),
    ("get", "inquiries/{inquiry}"),
    ("post", "inquiries/{inquiry}/reply"),
]


def snapshot():
    """활동 기록과 세션을 뺀 모든 회원·연습·탈퇴 데이터"""
    models = [User, ConsentRecord, DeletionRequest, Attempt, Recording, EvaluationResult, AdminOtp]
    return [serializers.serialize("json", model.objects.order_by("pk")) for model in models]


class MembersTestCase(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.browser.enter(self.key)
        self.version = add_version("recording_ai", days=-30)

    def search(self, **data):
        response = self.browser.send("post", SEARCH, data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def ids(self, **data):
        return [item["userId"] for item in self.search(**data)["items"]]

    def add_google(self, username="google-1a2b", email="sample@example.com", **changes):
        return add_member(username, email=email, member_type="general", password=None, **changes)

    def add_attempt(self, user, days=0, score=None, status=None):
        consent, _ = ConsentRecord.objects.get_or_create(
            user=user, consent_version=self.version, defaults={"language": "en"}
        )
        attempt = Attempt.objects.create(
            user=user,
            consent_record=consent,
            processing_consent_record=consent,
            motion_id="reformer-001",
            level="beginner",
            save_original=True,
            request_key=f"key-{Attempt.objects.count()}",
            status=status or ("failed" if score is None else "completed"),
            rubric_version="test-v1",
            created_at=NOW - timedelta(days=days),
        )
        if score is not None:
            EvaluationResult.objects.create(
                attempt=attempt, run_no=1, overall_score=score, criteria=[],
                correction="SECRET-CORRECTION", rubric_version="test-v1",
                evaluation_model="test-only", prompt_version="test-only",
            )  # fmt: skip
        return attempt

    def add_request(self, user=None, days=0, status="received", **changes):
        """days일 전에 접수한 탈퇴 요청"""
        at = NOW - timedelta(days=days)
        times = {"cancelled": {"cancelled_at": at}}.get(status, {})
        if status in ["processing", "partial_failed", "completed"]:
            times["started_at"] = at + timedelta(days=7)
        if status == "completed":
            times["completed_at"] = times["started_at"]
        return DeletionRequest.objects.create(
            user=user or self.user, status=status, requested_at=at,
            scheduled_at=at + timedelta(days=7), **{**times, **changes},
        )  # fmt: skip

    def send(self, browser, method, path, **headers):
        """조회든 저장이든 같은 방법으로 보낸다."""
        if method == "get":
            return browser.get(f"/admin/{path}", **headers)
        return browser.send(method, f"/admin/{path}", {}, **headers)

    def fill(self, path, request, inquiry_id=1):
        return path.format(user=request.user_id, request=request.pk, faq=1, inquiry=inquiry_id, motion="mat-001")


@FAST_HASH
class AccessTests(MembersTestCase):
    def test_every_address_is_listed_here(self):
        """새 관리자 API가 아래의 직접 호출 검사에서 빠지지 않게 한다."""
        found = set()

        def walk(patterns, prefix=""):
            for item in patterns:
                path = prefix + str(item.pattern)
                if hasattr(item, "url_patterns"):
                    walk(item.url_patterns, path)
                elif path.startswith("api/v1/admin/"):
                    found.add(path.removeprefix("api/v1/admin/"))
                    if path.removeprefix("api/v1/admin/") not in LOGIN_ADDRESSES:
                        self.check_view(path, item.callback.cls)

        walk(get_resolver().url_patterns)
        listed = {
            path.replace("{user}", "<int:user_id>").replace("{request}", "<int:request_id>")
                .replace("{faq}", "<int:faq_id>").replace("{inquiry}", "<int:inquiry_id>")
                .replace("{motion}", "<slug:motion_id>")
            for _, path in self.access_addresses()
        }
        self.assertEqual(found, LOGIN_ADDRESSES | listed)

    def access_addresses(self):
        return [(method, path) for method, path, _ in ADDRESSES] + FAQ_ADDRESSES + INQUIRY_ADDRESSES + CONTENT_ADDRESSES

    def check_view(self, path, view):
        self.assertEqual(view.permission_classes, [admin_auth.Admin], path)
        for name in ["get", "post", "put", "patch", "delete"]:
            method = getattr(view, name, None)
            if method:
                self.assertRegex(getsource(method), r"admin_auth\.(save_log|lock_request)\(self", path)

    def test_direct_calls_without_otp_are_refused(self):
        request = self.add_request(days=8)
        inquiry = Inquiry.objects.create(user=self.user, body="Test inquiry")
        guest, waiting, member = AdminBrowser(), AdminBrowser(), AdminBrowser()
        waiting.sign_in()
        member.login()  # 탈퇴 중이어도 로그인은 된다.
        # 회원 쿠키를 관리자 쿠키 자리에 넣는다.
        swapped = AdminBrowser()
        swapped.client.cookies[COOKIE] = member.client.cookies["sessionid"].value
        before, logs = snapshot(), AdminLog.objects.count()
        for method, path in self.access_addresses():
            path = self.fill(path, request, inquiry.pk)
            for browser, status, code in [
                (guest, 401, "AUTH_REQUIRED"),
                (waiting, 403, "OTP_REQUIRED"),
                (member, 401, "AUTH_REQUIRED"),
                (swapped, 401, "AUTH_REQUIRED"),
            ]:
                for headers in [{}, {"X-Background": "1"}]:
                    with self.subTest(path, code=code, headers=headers):
                        response = self.send(browser, method, path, **headers)
                        self.assertError(response, status, code)
                        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual((snapshot(), AdminLog.objects.count()), (before, logs))

    def test_csrf(self):
        request = self.add_request(days=8)
        inquiry = Inquiry.objects.create(user=self.user, body="Test inquiry")
        for method, path in self.access_addresses():
            if method != "get":
                address = f"/api/v1/admin/{self.fill(path, request, inquiry.pk)}"
                response = getattr(self.browser.client, method)(address, "{}", content_type=JSON)
                self.assertError(response, 403, "CSRF_FAILED")

    def test_other_methods_and_old_address_do_not_exist(self):
        for method, path, status in [
            ("get", "members", 404),  # 검색어가 주소에 남는 예전 방법
            ("get", "members/search", 405),
            ("post", "members/1", 405),
            ("get", "deletions/1/start", 405),
            ("get", "members/abc", 404),
            ("get", "members/-1", 404),
            ("get", f"members/{10**30}", 404),
        ]:
            with self.subTest(path):
                self.assertEqual(self.send(self.browser, method, path).status_code, status)

    def test_account_changes_while_a_request_is_running(self):
        """기록을 저장하기 직전에 바뀌면 기록하지 않고, 응답 직전에 바뀌어도 내용을 보내지 않는다."""
        request = self.add_request(days=8)
        changes = {
            "권한 해제": lambda: User.objects.filter(pk=self.admin.pk).update(
                is_staff=False, member_type="student"
            ),
            "비활성": lambda: User.objects.filter(pk=self.admin.pk).update(is_active=False),
            "비밀번호": lambda: User.objects.filter(pk=self.admin.pk).update(password="x"),
            "OTP 초기화": lambda: admin_otp.remove(self.admin),
            "로그아웃": lambda: Session.objects.all().delete(),
        }
        real_lock, real_write = admin_auth.lock_request, admin_log.write
        number = 0
        for turn, (name, change) in enumerate(changes.items()):
            for method, path, action in ADDRESSES:
                for moment in ["before", "after"]:
                    number += 1
                    # 화면이 스스로 보낸 요청(1)과 직접 누른 요청(0)을 번갈아 확인한다.
                    headers = {"X-Background": str((number // 2 + turn) % 2)}
                    email = f"race-{number}@example.com"
                    self.admin, key = add_admin(email)
                    browser = AdminBrowser(ip=f"203.0.{number // 200}.{number % 200 + 1}")
                    browser.sign_in(email=email)
                    browser.confirm(get_code(key))

                    def lock(view):
                        change()
                        return real_lock(view)

                    def write(*args, **kwargs):
                        real_write(*args, **kwargs)
                        change()

                    before = snapshot_without(self.admin)
                    target, new = (
                        (patch("accounts.admin_auth.lock_request", lock), 0)
                        if moment == "before"
                        else (patch("accounts.admin_log.write", write), 1)
                    )
                    with self.subTest(name, path=path, moment=moment, headers=headers):
                        with target:
                            response = self.send(browser, method, self.fill(path, request), **headers)
                        self.assertError(response, 401, "AUTH_REQUIRED")
                        logs = AdminLog.objects.filter(admin=self.admin, action=action)
                        self.assertEqual(logs.count(), new)
                        self.assertEqual(snapshot_without(self.admin), before)

    def test_nothing_is_shown_when_the_log_cannot_be_saved(self):
        request = self.add_request(days=8)
        self.browser.client.raise_request_exception = False
        for method, path, _ in ADDRESSES:
            with self.subTest(path), patch("accounts.admin_log.AdminLog.objects.create", side_effect=OSError):
                with self.assertLogs("django.request", "ERROR"):
                    response = self.send(self.browser, method, self.fill(path, request))
                self.assertEqual(response.status_code, 500)
                self.assertNotContains(response, self.user.username, status_code=500)


def snapshot_without(admin):
    rows = [json.loads(text) for text in snapshot()]
    rows[0] = [row for row in rows[0] if row["pk"] != admin.pk]
    return rows[:-1]  # OTP는 뺀다.


@FAST_HASH
class MemberListTests(MembersTestCase):
    def test_empty_member(self):
        body = self.search()
        self.assertEqual({key: body[key] for key in ["page", "pageSize", "total"]}, {"page": 1, "pageSize": 20, "total": 1})
        [item] = body["items"]
        self.assertTrue(item.pop("joinedAt").endswith("Z"))
        self.assertEqual(
            item,
            {
                "userId": str(self.user.pk),
                "upId": "UP-TEST-001",
                "email": None,
                "memberType": "student",
                "attemptCount": 0,
                "highestScore": None,
                "latestScore": None,
                "recentFiveAverage": None,
                "deletionStatus": None,
            },
        )

    def test_google_member_has_no_up_id(self):
        google = self.add_google()
        [item] = self.search(memberType="general")["items"]
        self.assertEqual(
            (item["userId"], item["upId"], item["email"]), (str(google.pk), None, "sample@example.com")
        )
        # 서버가 만든 username은 찾을 수도 없다.
        self.assertEqual(self.ids(keyword="google-1a2b"), [])

    def test_admins_are_not_members(self):
        add_admin("other@example.com")
        add_admin("both@example.com", member_type="student")
        add_member("super", email="super@example.com", is_superuser=True)
        revoked, _ = add_admin("revoked@example.com")
        User.objects.filter(pk=revoked.pk).update(is_staff=False, is_active=False)
        self.assertEqual(self.ids(), [str(self.user.pk)])
        self.assertEqual(self.ids(keyword="example.com"), [])
        for user in User.objects.exclude(pk=self.user.pk):
            self.assertError(self.browser.get(f"/admin/members/{user.pk}"), 404, "NOT_FOUND")

    def test_search(self):
        two = str(add_member("UP-TEST-002", email="two_100%@example.com").pk)
        google = str(self.add_google().pk)
        one = str(self.user.pk)
        for keyword, expected in [
            ("", {one, two, google}),
            ("  ", {one, two, google}),
            ("up-test", {one, two}),
            ("TEST-002", {two}),
            (" SAMPLE@ ", {google}),
            ("example.com", {two, google}),
            ("%", {two}),  # 특수 문자도 글자 그대로 찾는다.
            ("_", {two}),
            ("' OR 1=1 --", set()),
            ("없는 회원", set()),
        ]:
            with self.subTest(keyword):
                self.assertEqual(set(self.ids(keyword=keyword)), expected)
        self.assertEqual(self.ids(keyword="example.com", memberType="general"), [google])
        self.assertEqual(self.ids(memberType=None, keyword="test-001"), [one])
        self.assertEqual(self.search(keyword="nobody"), {"items": [], "page": 1, "pageSize": 20, "total": 0})

    def test_newest_first_and_pages(self):
        joined = [NOW, NOW - timedelta(days=1), NOW - timedelta(days=1), NOW - timedelta(days=3)]
        users = [add_member(f"UP-P{number}", date_joined=at) for number, at in enumerate(joined)]
        expected = [str(users[number].pk) for number in [0, 2, 1, 3]]  # 같은 시각이면 번호가 큰 것부터
        self.assertEqual(self.ids(keyword="UP-P"), expected)
        self.assertEqual(self.ids(keyword="UP-P", page=2, pageSize=3), expected[3:])
        self.assertEqual(self.search(keyword="UP-P", page=9, pageSize=3)["total"], 4)
        self.assertEqual(self.ids(keyword="UP-P", page=9), [])

    def test_wrong_input(self):
        for data, details in [
            ({"page": 0}, {"page": "min_value"}),
            ({"pageSize": 101}, {"pageSize": "max_value"}),
            ({"page": "x", "memberType": "admin"}, {"page": "invalid", "memberType": "invalid_choice"}),
            ({"keyword": "x" * 255}, {"keyword": "max_length"}),
            ({"keyword": ["a"]}, {"keyword": "invalid"}),
            ({"keyword": "a\0b"}, {"keyword": "null_characters_not_allowed"}),
        ]:
            with self.subTest(str(data)[:30]):
                response = self.browser.send("post", SEARCH, data)
                self.assertError(response, 400, "VALIDATION_ERROR", details)
        self.assertEqual(self.browser.send("post", SEARCH, [1]).status_code, 400)

    def test_scores_use_the_member_page_rules(self):
        other = add_member("UP-TEST-002")
        self.add_attempt(other, score=10)
        self.add_attempt(self.user)  # 가장 최근은 실패한 기록
        for days, score in enumerate([80, 85, 80, 85, 82, 100], start=1):
            self.add_attempt(self.user, days, score)
        [item] = self.search(keyword="UP-TEST-001")["items"]
        self.assertEqual(
            [item[key] for key in ["attemptCount", "highestScore", "latestScore", "recentFiveAverage"]],
            [7, 100, 80, 82],
        )
        self.assertEqual(self.browser.get(f"/admin/members/{self.user.pk}").json(), item)
        [item] = self.search(keyword="UP-TEST-002")["items"]
        self.assertEqual((item["attemptCount"], item["highestScore"]), (1, 10))

    def test_query_count_does_not_grow(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.search(pageSize=100)
            return len(queries)

        self.add_attempt(self.user, score=70)
        before = count()
        for number in range(12):
            member = add_member(f"UP-N{number}")
            self.add_attempt(member, score=70)
            self.add_request(member)
        self.assertEqual(count(), before)

    def test_deletion_status(self):
        for number, status in enumerate([None, "cancelled", "received", "partial_failed", "completed"]):
            member = add_member(f"UP-D{number}")
            if status:
                self.add_request(member, days=9, status="cancelled")
                if status != "cancelled":
                    self.add_request(member, days=8, status=status)
            [item] = self.search(keyword=f"UP-D{number}")["items"] or [None]
            if status == "completed":
                # 탈퇴가 끝난 회원의 username은 서버가 바꾼 값이라 검색도 표시도 하지 않는다.
                self.assertIsNone(item)
                item = self.browser.get(f"/admin/members/{member.pk}").json()
                self.assertIsNone(item["upId"])
            self.assertEqual(item["deletionStatus"], None if status == "cancelled" else status)

    def test_private_data_is_never_sent(self):
        attempt = self.add_attempt(self.user, score=70)
        Recording.objects.create(attempt=attempt, s3_key="temp/SECRET-FILE", duration_ms=1000)
        request = self.add_request(days=8)
        for method, path, _ in ADDRESSES:
            text = self.send(self.browser, method, self.fill(path, request)).content.decode()
            for secret in ["SECRET", "password", "reformer-001", self.user.password, str(attempt.pk), "test-only"]:
                self.assertNotIn(secret, text)

    def test_keyword_is_kept_nowhere(self):
        keyword = "find-me@example.com"
        with self.assertLogs(level="DEBUG") as logs:
            self.search(keyword=keyword)
            self.browser.send("post", SEARCH, {"keyword": keyword, "page": 0})
            self.browser.client.raise_request_exception = False
            with patch("accounts.admin_members.make_page", side_effect=OSError):
                self.browser.send("post", SEARCH, {"keyword": keyword})
        text = "\n".join(line for line in logs.output if "django.db" not in line)
        self.assertNotIn("find-me", text + json.dumps(list(AdminLog.objects.values()), default=str))
        for session in Session.objects.all():
            self.assertNotIn("find-me", str(session.get_decoded()))


@FAST_HASH
class DeletionTests(MembersTestCase):
    def deletions(self, query=""):
        return self.browser.get(f"/admin/deletions{query}").json()

    def test_list_and_detail(self):
        google = self.add_google()
        old = self.add_request(days=9, status="cancelled")
        due = self.add_request(days=8)
        new = self.add_request(google, days=2)
        body = self.deletions()
        self.assertEqual([item["requestId"] for item in body["items"]], [str(r.pk) for r in [new, due, old]])
        self.assertEqual([item["isDue"] for item in body["items"]], [False, True, False])
        self.assertEqual([item["canStart"] for item in body["items"]], [False, False, False])
        self.assertEqual(body["total"], 3)
        self.assertNotIn("items", body["items"][0])
        detail = self.browser.get(f"/admin/deletions/{due.pk}").json()
        self.assertEqual(detail.pop("items"), [])
        self.assertEqual(detail, body["items"][1])
        self.assertEqual(
            {key: detail[key] for key in ["userId", "upId", "email", "status", "startedAt", "completedAt"]},
            {"userId": str(self.user.pk), "upId": "UP-TEST-001", "email": None,
             "status": "received", "startedAt": None, "completedAt": None},
        )  # fmt: skip
        self.assertEqual((body["items"][0]["upId"], body["items"][0]["email"]), (None, "sample@example.com"))

    def test_seven_days(self):
        for seconds, is_due in [(1, False), (-1, True)]:
            request = self.add_request()
            at = timezone.now() - timedelta(days=7) + timedelta(seconds=seconds)
            DeletionRequest.objects.filter(pk=request.pk).update(
                requested_at=at, scheduled_at=at + timedelta(days=7)
            )
            [item] = self.deletions()["items"]
            # 7일이 지나도 승인 전에는 시작할 수 없다.
            self.assertEqual((item["isDue"], item["canStart"]), (is_due, False))
            with patch("accounts.admin_members.DELETION_APPROVED", True):
                self.assertEqual(self.deletions()["items"][0]["canStart"], is_due)
                # 승인 값만 바뀌어도 서버는 삭제를 시작하지 않는다.
                response = self.browser.send("post", f"/admin/deletions/{request.pk}/start")
                self.assertError(response, 409, "INVALID_STATE", {"reason": "not_approved"})
            DeletionRequest.objects.all().delete()

    def test_pages(self):
        requests = [
            self.add_request(add_member(f"UP-D{number}"), days=number + 1) for number in range(3)
        ]
        expected = [str(request.pk) for request in requests]  # 최근 요청부터
        for page, ids in [(1, expected[:2]), (2, expected[2:]), (3, [])]:
            with self.subTest(page):
                body = self.deletions(f"?page={page}&pageSize=2")
                self.assertEqual([item["requestId"] for item in body["items"]], ids)
                self.assertEqual({key: body[key] for key in ["page", "pageSize", "total"]},
                                 {"page": page, "pageSize": 2, "total": 3})  # fmt: skip

    def test_filter_and_input(self):
        self.add_request(days=9, status="cancelled")
        self.add_request(days=8)
        self.assertEqual(self.deletions("?status=cancelled")["total"], 1)
        self.assertEqual(self.deletions("?status=completed"), {"items": [], "page": 1, "pageSize": 20, "total": 0})
        self.assertEqual(len(self.deletions("?page=2&pageSize=1")["items"]), 1)
        for query, details in [
            ("?status=x", {"status": "invalid_choice"}),
            ("?page=0&pageSize=101", {"page": "min_value", "pageSize": "max_value"}),
        ]:
            self.assertError(self.browser.get(f"/admin/deletions{query}"), 400, "VALIDATION_ERROR", details)

    def test_query_count_does_not_grow(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.deletions("?pageSize=100")
            return len(queries)

        self.add_request()
        before = count()
        for number in range(5):
            self.add_request(add_member(f"UP-N{number}"))
        self.assertEqual(count(), before)

    def test_start_and_retry_are_always_refused_and_change_nothing(self):
        """삭제·보관 기준이 승인되기 전에는 어떤 상태의 요청도 처리하지 않는다."""
        attempt = self.add_attempt(self.user, score=70)
        Recording.objects.create(
            attempt=attempt, s3_key="original/x", duration_ms=1000, kind="original"
        )
        member = AdminBrowser()
        member.login()
        for status, days in [
            ("received", 0), ("received", 8), ("processing", 8),
            ("partial_failed", 8), ("completed", 8), ("cancelled", 8),
        ]:  # fmt: skip
            request = self.add_request(days=days, status=status)
            before, sessions = snapshot(), Session.objects.count()
            for action in ["start", "retry"]:
                for headers in [{}, {"X-Background": "1"}]:
                    with self.subTest(status, days=days, action=action, headers=headers):
                        path = f"/admin/deletions/{request.pk}/{action}"
                        # 화면이 보내지 않는 값을 넣어도 같다.
                        body = {"approved": True, "force": True, "status": "processing"}
                        response = self.browser.send("post", path, body, **headers)
                        self.assertError(response, 409, "INVALID_STATE", {"reason": "not_approved"})
            self.assertEqual((snapshot(), Session.objects.count()), (before, sessions))
            log = AdminLog.objects.filter(target_type="deletionrequest", target_id=request.pk)
            self.assertEqual(
                sorted(log.values_list("action", "result")),
                [("deletion_retry", "failed")] * 2 + [("deletion_start", "failed")] * 2,
            )
            request.delete()
        self.assertEqual(member.get("/auth/session").status_code, 200)


@FAST_HASH
class LogTests(MembersTestCase):
    def test_every_look_is_recorded_by_number(self):
        request = self.add_request(days=8)
        for headers in [{}, {"X-Background": "1"}]:
            for method, path, action in ADDRESSES:
                before = AdminLog.objects.count()
                self.send(self.browser, method, self.fill(path, request), **headers)
                self.assertEqual(AdminLog.objects.count(), before + 1)
                log = AdminLog.objects.latest("id")
                target = {
                    "member_view": ("user", str(request.user_id)),
                    "member_search": ("", ""),
                    "overview_view": ("", ""),
                    "deletion_list": ("", ""),
                }.get(action, ("deletionrequest", str(request.pk)))
                refused = action in ["deletion_start", "deletion_retry"]
                self.assertEqual(
                    (log.admin, log.action, (log.target_type, log.target_id), log.result, log.ip),
                    (self.admin, action, target, "failed" if refused else "success", "203.0.113.1"),
                )

    def test_missing_target(self):
        for method, path, action in ADDRESSES:
            if "{" in path:
                response = self.send(self.browser, method, path.format(user=999999, request=999999))
                self.assertError(response, 404, "NOT_FOUND")
                log = AdminLog.objects.latest("id")
                self.assertEqual((log.action, log.result, log.target_id), (action, "failed", ""))

    def test_logged_out_copy_leaves_no_record(self):
        copy = copy_admin(self.browser)
        self.browser.log_out()
        before = AdminLog.objects.count()
        self.assertError(copy.send("post", SEARCH, {}), 401, "AUTH_REQUIRED")
        self.assertEqual(AdminLog.objects.count(), before)


@FAST_HASH
class OverviewTests(MembersTestCase):
    def test_overview_uses_sydney_day_boundaries_and_real_counts(self):
        checked_at = datetime(2026, 12, 28, 14, tzinfo=utc_timezone.utc)
        midnight = checked_at - timedelta(hours=1)
        before_midnight = midnight - timedelta(microseconds=1)
        User.objects.filter(pk=self.user.pk).update(date_joined=before_midnight)
        new_member = self.add_google(date_joined=midnight)
        User.objects.filter(pk=self.admin.pk).update(date_joined=midnight)
        self.add_google(username="google-disabled", is_active=False, date_joined=before_midnight)
        previous_attempt = self.add_attempt(self.user)
        today_attempt = self.add_attempt(new_member)
        Attempt.objects.filter(pk=previous_attempt.pk).update(created_at=before_midnight)
        Attempt.objects.filter(pk=today_attempt.pk).update(created_at=midnight, run_no=2, retry_count=1)
        Inquiry.objects.create(user=self.user, body="Unanswered test inquiry")
        Inquiry.objects.create(
            user=new_member, body="Answered test inquiry", answer="Reply", answered_at=checked_at
        )

        with patch("accounts.admin_overview.now", return_value=checked_at):
            response = self.browser.get("/admin/overview")

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            "date": "2026-12-29",
            "timeZone": "Australia/Sydney",
            "enabledMembers": 2,
            "membersJoinedToday": 1,
            "practiceSubmissionsToday": 1,
            "unansweredInquiries": 1,
        })
