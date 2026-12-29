from datetime import date, datetime, timedelta, timezone
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from accounts import consents
from accounts.models import ConsentRecord
from accounts.test_consents import add_version
from practice import records
from practice.models import Attempt, EvaluationResult, Recording

User = get_user_model()
API = "/api/v1"
NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)  # 시드니 12월 23일 17시


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class PracticeTestCase(TestCase):
    def setUp(self):
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        self.user = self.add_member("UP-TEST-001")
        self.client.force_login(self.user)
        self.set_now(NOW)

    def set_now(self, now):
        """기록을 계산하는 시각만 바꾼다. 로그인 만료에는 영향을 주지 않는다."""
        clock = patch("practice.records.timezone")
        clock.start().now.return_value = now
        self.addCleanup(clock.stop)

    def add_member(self, username):
        user = User.objects.create_user(username, member_type="student")
        consents.save_consents(user, "en", {kind: "v1" for kind in consents.Kind.values})
        return user

    def add_attempt(self, created_at=NOW, score=None, user=None, **changes):
        """score를 주면 완료된 기록, 안 주면 실패한 기록"""
        user = user or self.user
        consent = ConsentRecord.objects.get(user=user, consent_version__kind="recording_ai")
        fields = {
            "consent_record": consent,
            "processing_consent_record": consent,
            "motion_id": "reformer-001",
            "level": "beginner",
            "save_original": False,
            "request_key": f"key-{Attempt.objects.count()}",
            "status": "failed" if score is None else "completed",
            "rubric_version": "v0.1-test",
            "created_at": created_at,
            **changes,
        }
        attempt = Attempt.objects.create(user=user, **fields)
        if score is not None:
            self.add_result(attempt, score)
        return attempt

    def add_result(self, attempt, score):
        return EvaluationResult.objects.create(
            attempt=attempt,
            run_no=attempt.run_no,
            overall_score=score,
            criteria=[],
            correction="Sample",
            rubric_version=attempt.rubric_version,
            evaluation_model="test-only",
            prompt_version="test-only",
        )

    def add_scores(self, *scores):
        """앞에 적은 것이 최신. 1분 간격"""
        for number, score in enumerate(scores):
            self.add_attempt(NOW - timedelta(minutes=number), score)

    def dashboard(self):
        response = self.client.get(f"{API}/me/dashboard")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def attempts(self, query=""):
        response = self.client.get(f"{API}/practice/attempts{query}")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()


class AccessTests(PracticeTestCase):
    PATHS = [f"{API}/me/dashboard", f"{API}/practice/attempts"]

    def assertRejected(self, status, code):
        for path in self.PATHS:
            with self.subTest(path):
                response = self.client.get(path)
                self.assertEqual((response.status_code, response.json()["code"]), (status, code))

    def test_login_is_required(self):
        self.client.logout()
        self.assertRejected(401, "AUTH_REQUIRED")

    def test_consent_is_required(self):
        user = User.objects.create_user("UP-TEST-002", member_type="student")
        self.client.force_login(user)
        self.assertRejected(403, "CONSENT_REQUIRED")

    def test_admin_is_rejected(self):
        self.client.force_login(User.objects.create_superuser("admin", "admin@example.com"))
        self.assertRejected(401, "AUTH_REQUIRED")

    def test_only_my_records_are_shown(self):
        other = self.add_member("UP-TEST-002")
        self.add_attempt(score=99, user=other, motion_id="other-001")
        mine = self.add_attempt(NOW - timedelta(days=1), 50)
        # 주소에 다른 회원을 적어도 무시한다.
        for query in ["", f"?user={other.pk}&userId={other.pk}"]:
            result = self.attempts(query)
            self.assertEqual([item["attemptId"] for item in result["items"]], [str(mine.pk)])
            self.assertEqual(result["total"], 1)
        result = self.dashboard()
        self.assertEqual((result["highestScore"], result["latestScore"]), (50, 50))
        self.assertEqual(result["resume"]["motionId"], "reformer-001")
        self.assertEqual(sum(day["count"] for day in result["activity"]), 1)

    def test_records_stay_readable_after_recording_consent_is_withdrawn(self):
        self.add_attempt(score=80)
        consents.withdraw_recording_consent(self.user)
        self.assertEqual(self.dashboard()["latestScore"], 80)
        self.assertEqual(self.attempts()["total"], 1)


class ScoreTests(PracticeTestCase):
    def assertScores(self, highest, latest, average, count):
        result = self.dashboard()
        names = ["highestScore", "latestScore", "recentFiveAverage", "recentFiveCount"]
        self.assertEqual([result[name] for name in names], [highest, latest, average, count])

    def test_new_member(self):
        result = self.dashboard()
        self.assertEqual(len(result.pop("activity")), 84)
        self.assertEqual(
            result,
            {
                "highestScore": None,
                "latestScore": None,
                "recentFiveAverage": None,
                "recentFiveCount": 0,
                "streakDays": 0,
                "timeZone": "Australia/Sydney",
                "resume": None,
            },
        )

    def test_one_to_four_scores(self):
        self.add_scores(70, 91)
        self.assertScores(91, 70, 81, 2)  # 80.5는 올린다.

    def test_half_is_always_rounded_up(self):
        self.add_scores(82, 83)
        self.assertScores(83, 82, 83, 2)

    def test_only_latest_five_are_averaged(self):
        self.add_scores(87, 80, 90, 71, 64, 95, 60)
        self.assertScores(95, 87, 78, 5)

    def test_zero_is_a_score(self):
        self.add_scores(0)
        self.assertScores(0, 0, 0, 1)

    def test_other_states_have_no_score(self):
        self.add_attempt(NOW - timedelta(hours=1), 70)
        for status in ["queued", "processing", "deferred", "failed"]:
            self.add_attempt(status=status)
        # 완료되지 않은 기록에 결과가 남아 있어도 쓰지 않는다.
        self.add_result(Attempt.objects.get(status="failed"), 100)
        self.assertScores(70, 70, 70, 1)
        items = self.attempts()["items"]
        self.assertEqual([item["overallScore"] for item in items], [None] * 4 + [70])

    def test_completed_without_result_has_no_score(self):
        self.add_attempt(status="completed")
        self.assertScores(None, None, None, 0)
        self.assertIsNone(self.attempts()["items"][0]["overallScore"])

    def test_resume_is_the_latest_submission_of_any_state(self):
        self.add_attempt(NOW - timedelta(hours=1), 70)
        self.add_attempt(motion_id="mat-001", level="advanced")
        self.assertEqual(self.dashboard()["resume"], {"motionId": "mat-001", "level": "advanced"})


class ActivityTests(PracticeTestCase):
    def counts(self):
        return {day["date"]: day["count"] for day in self.dashboard()["activity"] if day["count"]}

    def test_every_state_counts_and_retry_does_not(self):
        for status in Attempt.Status.values:
            attempt = self.add_attempt(status=status)
        self.assertEqual(self.counts(), {"2026-12-23": 5})
        attempt.retry_count, attempt.run_no, attempt.status = 3, 4, "queued"
        attempt.save()
        self.assertEqual(self.counts(), {"2026-12-23": 5})
        self.assertEqual(self.attempts()["total"], 5)

    def test_days_are_split_at_midnight_in_sydney(self):
        self.add_attempt(utc("2026-12-22T12:59:59"))  # 시드니 22일 23:59:59 (서머타임, +11)
        self.add_attempt(utc("2026-12-22T13:00:00"))  # 시드니 23일 00:00:00
        self.assertEqual(self.counts(), {"2026-12-22": 1, "2026-12-23": 1})

    def test_day_changes_before_utc(self):
        """UTC로는 아직 23일이어도 시드니가 24일이면 24일로 센다."""
        self.set_now(utc("2026-12-23T13:00:00"))
        self.add_attempt(utc("2026-12-23T13:00:00"))
        self.assertEqual(self.dashboard()["activity"][-1], {"date": "2026-12-24", "count": 1})

    def test_daylight_saving_changes(self):
        """2026년 시드니 서머타임: 4월 5일에 끝나고 10월 4일에 시작"""
        for now, times in [
            (
                "2026-04-06T02:00:00",
                {
                    "2026-04-04T12:59:59": "2026-04-04",  # +11
                    "2026-04-04T13:00:00": "2026-04-05",
                    "2026-04-05T13:59:59": "2026-04-05",  # +10. 하루가 25시간
                    "2026-04-05T14:00:00": "2026-04-06",
                },
            ),
            (
                "2026-10-05T02:00:00",
                {
                    "2026-10-03T13:59:59": "2026-10-03",  # +10
                    "2026-10-03T14:00:00": "2026-10-04",
                    "2026-10-04T12:59:59": "2026-10-04",  # +11. 하루가 23시간
                    "2026-10-04T13:00:00": "2026-10-05",
                },
            ),
        ]:
            with self.subTest(now):
                Attempt.objects.all().delete()
                self.set_now(utc(now))
                for time in times:
                    self.add_attempt(utc(time))
                expected = {day: list(times.values()).count(day) for day in times.values()}
                self.assertEqual(self.counts(), expected)
                self.assertEqual(self.dashboard()["streakDays"], 3)
                days = [date.fromisoformat(day["date"]) for day in self.dashboard()["activity"]]
                self.assertEqual({b - a for a, b in zip(days, days[1:])}, {timedelta(days=1)})

    def test_twelve_weeks_until_today(self):
        first = NOW - timedelta(days=83)
        self.add_attempt(first)
        self.add_attempt(first - timedelta(days=1))
        activity = self.dashboard()["activity"]
        self.assertEqual(len(activity), 84)
        self.assertEqual(activity[0], {"date": "2026-10-01", "count": 1})
        self.assertEqual(activity[-1], {"date": "2026-12-23", "count": 0})
        self.assertEqual(sum(day["count"] for day in activity), 1)

    def test_streak(self):
        for days_ago, expected in [
            ([], 0),
            ([0], 1),
            ([0, 0, 1, 2, 4], 3),
            ([1, 2], 2),  # 오늘은 아직 안 함
            ([2, 3], 0),
            (range(100), 100),  # 잔디 기간보다 길어도 센다.
        ]:
            with self.subTest(days_ago):
                Attempt.objects.all().delete()
                for days in days_ago:
                    self.add_attempt(NOW - timedelta(days=days))
                self.assertEqual(self.dashboard()["streakDays"], expected)


class AttemptListTests(PracticeTestCase):
    def test_every_field_is_sent(self):
        attempt = self.add_attempt(score=87)
        self.assertEqual(
            self.attempts(),
            {
                "items": [
                    {
                        "attemptId": str(attempt.pk),
                        "motionId": "reformer-001",
                        "level": "beginner",
                        "status": "completed",
                        "overallScore": 87,
                        "saveOriginal": False,
                        "canPlay": False,
                        "createdAt": "2026-12-23T06:00:00Z",
                    }
                ],
                "page": 1,
                "pageSize": 20,
                "total": 1,
            },
        )

    def test_empty_list(self):
        self.assertEqual(self.attempts(), {"items": [], "page": 1, "pageSize": 20, "total": 0})
        self.assertEqual(
            self.attempts("?page=9&pageSize=5"), {"items": [], "page": 9, "pageSize": 5, "total": 0}
        )

    def test_pages_do_not_overlap_even_at_the_same_time(self):
        for _ in range(5):
            self.add_attempt()
        pages = [self.attempts(f"?page={page}&pageSize=2") for page in (1, 2, 3, 4)]
        self.assertEqual([len(page["items"]) for page in pages], [2, 2, 1, 0])
        ids = {item["attemptId"] for page in pages for item in page["items"]}
        self.assertEqual(len(ids), 5)
        self.assertEqual({page["total"] for page in pages}, {5})

    def test_newest_first(self):
        old = self.add_attempt(NOW - timedelta(days=2))
        new = self.add_attempt(NOW)
        ids = [item["attemptId"] for item in self.attempts()["items"]]
        self.assertEqual(ids, [str(new.pk), str(old.pk)])

    def test_wrong_page(self):
        for query in ["page=0", "page=-1", "page=a", "page=99999999999999999999",
                      "pageSize=0", "pageSize=101"]:  # fmt: skip
            with self.subTest(query):
                response = self.client.get(f"{API}/practice/attempts?{query}")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
                self.assertEqual(list(response.json()["details"]), [query.split("=")[0]])

    def test_number_of_queries_does_not_grow(self):
        self.add_scores(80)
        before = len(self.capture_queries())
        for _ in range(10):
            attempt = self.add_attempt(score=80)
            Recording.objects.create(attempt=attempt, s3_key="temp/a", duration_ms=1000)
        self.assertEqual(len(self.capture_queries()), before)

    def capture_queries(self):
        with CaptureQueriesContext(connection) as queries:
            self.attempts()
        return queries.captured_queries

    def test_can_play_only_a_kept_original(self):
        attempt = self.add_attempt(score=80, save_original=True)
        self.assertFalse(self.attempts()["items"][0]["canPlay"])  # 녹음 줄이 없음
        recording = Recording.objects.create(
            attempt=attempt, kind="original", s3_key="original/a", duration_ms=1000
        )
        self.assertTrue(self.attempts()["items"][0]["canPlay"])
        for target, changes in [
            (recording, {"kind": "temp"}),
            (recording, {"deleted_at": NOW}),
            (recording, {"expires_at": NOW}),
            (attempt, {"save_original": False}),
            (attempt, {"status": "failed"}),
        ]:
            with self.subTest(changes):
                rows = type(target).objects.filter(pk=target.pk)
                before = rows.values(*changes).get()
                rows.update(**changes)
                self.assertFalse(self.attempts()["items"][0]["canPlay"])
                rows.update(**before)
        Recording.objects.update(expires_at=NOW + timedelta(seconds=1))
        self.assertTrue(self.attempts()["items"][0]["canPlay"])


class DatabaseRuleTests(PracticeTestCase):
    def assertRejected(self, constraint, save):
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            save()
        self.assertIn(constraint, str(caught.exception))

    def test_wrong_values(self):
        for constraint, changes in [
            ("practice_attempt_level_valid", {"level": "expert"}),
            ("practice_attempt_status_valid", {"status": "done"}),
            ("practice_attempt_run_no_valid", {"run_no": 0}),
            ("retry_count", {"retry_count": -1}),
        ]:
            with self.subTest(constraint):
                self.assertRejected(constraint, lambda: self.add_attempt(**changes))
        attempt = self.add_attempt()
        self.assertRejected("practice_result_score_valid", lambda: self.add_result(attempt, 101))
        for constraint, changes in [
            ("practice_recording_kind_valid", {"kind": "other"}),
            ("practice_recording_duration_valid", {"duration_ms": 120_001}),
            ("practice_recording_duration_valid", {"duration_ms": 0}),
        ]:
            fields = {"attempt": attempt, "s3_key": "temp/a", "duration_ms": 1000, **changes}
            self.assertRejected(constraint, lambda: Recording.objects.create(**fields))

    def test_recording_lengths(self):
        """예전 최대 길이(60초)로 저장한 녹음과 지금의 최대 길이(120초)"""
        for duration in [60_000, 120_000]:
            Recording.objects.create(attempt=self.add_attempt(), s3_key=f"temp/{duration}", duration_ms=duration)

    def test_retry_limit_is_not_fixed_yet(self):
        self.assertEqual(self.add_attempt(retry_count=4).retry_count, 4)

    def test_same_request_is_saved_once_for_each_member(self):
        self.add_attempt(request_key="same")
        self.assertRejected(
            "practice_attempt_request_unique", lambda: self.add_attempt(request_key="same")
        )
        self.add_attempt(request_key="same", user=self.add_member("UP-TEST-002"))

    def test_one_result_for_one_attempt(self):
        attempt = self.add_attempt(score=80)
        self.assertRejected("attempt_id", lambda: self.add_result(attempt, 90))

    def test_recording_must_be_deleted_before_the_attempt(self):
        attempt = self.add_attempt(score=80)
        recording = Recording.objects.create(attempt=attempt, s3_key="temp/a", duration_ms=1000)
        with self.assertRaises(ProtectedError):
            attempt.delete()
        with self.assertRaises(ProtectedError):
            self.user.delete()
        recording.delete()
        attempt.delete()
        self.assertEqual(EvaluationResult.objects.count(), 0)


@override_settings(DEBUG=True)
class CreateTestPracticeTests(TestCase):
    def run_command(self, name="create_test_practice", allowed_db=None):
        output = StringIO()
        if allowed_db is None:
            allowed_db = connection.settings_dict["NAME"]
        with override_settings(TEST_DATA_DB=allowed_db):
            call_command(name, stdout=output)
        return output.getvalue()

    def snapshot(self):
        models = [User, ConsentRecord, Attempt, EvaluationResult, Recording]
        return [list(model.objects.order_by("pk").values()) for model in models]

    def prepare(self, *kinds):
        """테스트 회원을 만들고, 화면에서 한 것처럼 동의를 저장한다."""
        self.run_command("create_test_data")
        user = User.objects.get(username="UP-TEST-001")
        kinds = kinds or consents.Kind.values
        consents.save_consents(user, "en", {kind: "test-v1" for kind in kinds})
        return user

    def assertRefused(self, message, **options):
        """이유를 알려 주고 아무것도 바꾸지 않는다."""
        before = self.snapshot()
        with self.assertRaisesMessage(CommandError, message):
            self.run_command(**options)
        self.assertEqual(self.snapshot(), before)

    def add_own_attempt(self, user):
        consent = ConsentRecord.objects.get(user=user, consent_version__kind="recording_ai")
        return Attempt.objects.create(
            user=user,
            consent_record=consent,
            processing_consent_record=consent,
            motion_id="mat-001",
            level="advanced",
            save_original=True,
            request_key="my-own",
            rubric_version="v1",
        )

    # ----- 만들기와 다시 실행 -----

    def test_running_again_changes_nothing(self):
        self.prepare()
        self.run_command()
        self.assertEqual(Attempt.objects.count(), 9)
        self.assertEqual(set(Attempt.objects.values_list("user__username")), {("UP-TEST-001",)})
        before = self.snapshot()
        self.assertIn("이미 있어서 그대로 둠", self.run_command())
        self.assertEqual(self.snapshot(), before)

    def test_existing_records_and_consents_are_kept(self):
        mine = self.add_own_attempt(self.prepare())
        records = Attempt.objects.filter(pk=mine.pk)
        before, consent_rows = records.values().get(), self.snapshot()[1]
        self.run_command()
        self.assertEqual(records.values().get(), before)
        self.assertEqual(self.snapshot()[1], consent_rows)
        self.assertEqual(Attempt.objects.count(), 10)

    def test_expected_screen(self):
        self.client.force_login(self.prepare())
        self.run_command()
        result = self.client.get(f"{API}/me/dashboard").json()
        self.assertEqual(sum(day["count"] for day in result.pop("activity")), 8)
        self.assertEqual(
            result,
            {
                "highestScore": 95,
                "latestScore": 87,
                "recentFiveAverage": 78,
                "recentFiveCount": 5,
                "streakDays": 3,
                "timeZone": "Australia/Sydney",
                "resume": {"motionId": "reformer-001", "level": "beginner"},
            },
        )

    def test_dates_are_right_even_just_after_midnight_in_sydney(self):
        user = self.prepare()
        path = "practice.management.commands.create_test_practice.timezone"
        for now in [
            utc("2026-12-22T13:00:00"),  # 시드니 23일 0시 정각
            utc("2026-12-22T13:00:00.000001"),
            utc("2026-12-22T13:00:03"),
            utc("2026-12-23T12:59:59.999999"),  # 시드니 23일이 끝나기 직전
            utc("2026-04-05T14:00:00"),  # 서머타임이 끝난 다음 날 0시
            utc("2026-10-04T13:00:00"),  # 서머타임이 시작된 다음 날 0시
        ]:
            with self.subTest(now):
                Attempt.objects.all().delete()
                with patch(path) as clock:
                    clock.now.return_value = now
                    self.run_command()
                today = now.astimezone(records.SYDNEY).date()
                rows = records.recent_attempts(user)
                days = [(today - row.created_at.astimezone(records.SYDNEY).date()).days for row in rows]
                self.assertEqual(days, [0, 0, 1, 1, 2, 4, 10, 20, 120])
                self.assertEqual([row.request_key[-1] for row in rows], list("123456789"))

    # ----- 테스트 회원이 아니거나 동의가 없으면 멈춤 -----

    def test_member_with_the_same_id_but_other_information(self):
        self.prepare()
        users = User.objects.filter(username="UP-TEST-001")
        before = users.values().get()
        for changes in [
            {"first_name": "Real Name"},
            {"last_name": "Real"},
            {"email": "real@example.com"},
            {"member_type": "general"},
            {"is_active": False},
            {"is_superuser": True},
        ]:
            with self.subTest(changes):
                users.update(**changes)
                self.assertRefused("실제 회원일 수 있어")
                users.update(**{name: before[name] for name in changes})
        self.run_command()  # 원래 값으로 돌아오면 만들 수 있다.
        self.assertEqual(Attempt.objects.count(), 9)

    def test_consent_is_never_created(self):
        user = self.prepare("terms", "privacy")
        self.assertRefused("recording_ai")
        consents.save_consents(user, "en", {"recording_ai": "test-v1"})
        consents.withdraw_recording_consent(user)
        self.assertRefused("recording_ai")

    def test_outdated_or_real_consent_text_is_refused(self):
        user = self.prepare()
        add_version("recording_ai", "v2", days=0)
        self.assertRefused("recording_ai")
        consents.save_consents(user, "en", {"recording_ai": "v2"})
        self.assertRefused("테스트용 동의 문구가 아닙니다")

    def test_records_of_the_empty_member_are_reported_not_deleted(self):
        self.prepare()
        other = User.objects.get(username="UP-TEST-002")
        consents.save_consents(other, "zh", {"recording_ai": "test-v1"})
        mine = self.add_own_attempt(other)
        for _ in range(2):  # 다시 실행해도 알려 준다.
            self.assertIn("UP-TEST-002: 연습 기록이 1개 있어", self.run_command())
        self.assertEqual(Attempt.objects.get(user=other), mine)

    def test_needs_the_test_member(self):
        self.assertRefused("create_test_data를 먼저")

    def test_refuses_other_databases_and_production(self):
        self.prepare()
        self.assertRefused("TEST_DATA_DB", allowed_db="")
        with override_settings(DEBUG=False):
            self.assertRefused("DJANGO_DEBUG")
