"""제출부터 결과 조회까지. 제출·다시 분석 주소는 확정 전이라 아래의 시험용 주소로 순서만 확인한다."""

import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from unittest.mock import Mock, patch

from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import include, path
from django.utils import timezone
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import auth, consents, deletion
from accounts.models import ConsentRecord, DeletionRequest, User
from accounts.test_consents import add_version
from config.api import ApiError
from practice import attempts, recordings, rubric, storage
from practice.models import Attempt, EvaluationResult, Recording
from practice.test_recordings import RecordingTestCase, upload
from practice.tests import API, PracticeTestCase

HOUR = timedelta(hours=1)
WITHDRAW = f"{API}/me/consents/recording_ai/withdraw"
RESULT = {
    "overall_score": 82,
    "criteria": [{"key": "sample-1", "score": 90, "reason": "Sample"}, {"key": "sample-2", "score": 0, "reason": "Sample"}],
    "correction": "Press through your heels.",
    "rubric_version": "v0.1-test",
    "evaluation_model": "test-only",
    "prompt_version": "test-only",
}
# 새 버전. 종합 점수는 서버가 계산하므로 넣지 않는다. 80, 100, 85, 70, 100점은 87.25점이다.
SCORES = {"completeness": 80, "accuracy": 100, "structure": 85, "teaching": 70, "naturalness": 100}
NEW_RESULT = {
    "criteria": [{"key": key, "score": score, "reason": "Sample"} for key, score in SCORES.items()],
    "correction": "Exhale as you press the carriage out, keeping a slight bend in your knees.",
    "rubric_version": "v0.5-test",
    "evaluation_model": "test-only",
    "prompt_version": "test-only",
}
VALUES = {
    "motion_id": "reformer-001",  # Footwork (Parallel Heels)
    "level": "beginner",
    "save_original": True,
    "request_key": "key-1",
    "rubric_version": "v0.1-test",
}

RETRY = {"rubric_version": "v0.5-test", "max_retries": 2}  # 횟수는 시험용. 실제 값은 정하지 않았다.


class SubmitView(APIView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        data = request.data
        values = {**VALUES, "request_key": data["requestKey"], "save_original": data["saveOriginal"] == "true"}
        with recordings.hold(data["audio"], save_original=values["save_original"]) as file, auth.lock_request(self):
            attempt = attempts.submit(request.user, file, **values)
        return Response({"attemptId": str(attempt.pk), "status": attempt.status}, status=202)


class RetryView(APIView):
    def post(self, request, attempt_id):
        run_no = serializers.IntegerField().run_validation(request.data["runNo"])
        with auth.lock_request(self):
            attempt = attempts.retry(request.user, attempt_id, run_no, **RETRY)
        return Response({"status": attempt.status, "runNo": attempt.run_no}, status=202)


urlpatterns = [
    path("api/v1/test/submit", SubmitView.as_view()),
    path("api/v1/test/<uuid:attempt_id>/retry", RetryView.as_view()),
    path("", include("config.urls")),
]


@override_settings(ROOT_URLCONF="practice.test_attempts")
class AttemptTestCase(RecordingTestCase):
    def run_now(self, job, *args, **kwargs):
        """저장이 끝난 뒤에 하는 녹음 정리까지 한다."""
        with self.captureOnCommitCallbacks(execute=True):
            return job(*args, **kwargs)

    def submit(self, key="key-1", save=True, audio=None, client=None):
        data = {"audio": audio or upload(), "requestKey": key, "saveOriginal": "true" if save else "false"}
        return (client or self.client).post(f"{API}/test/submit", data)

    def add_queued(self, **options):
        response = self.submit(**options)
        self.assertEqual(response.status_code, 202, response.content)
        return Attempt.objects.get(pk=response.json()["attemptId"])

    def add_processing(self, **options):
        attempt = self.add_queued(**options)
        self.assertIsNotNone(attempts.start(attempt.pk, 1))
        return attempt

    def save(self, attempt, status="completed", run_no=1, **changes):
        result = {**RESULT, **changes} if status == "completed" else None
        return self.run_now(attempts.save_result, attempt.pk, run_no, status, result)

    def add_failed(self, **options):
        attempt = self.add_processing(**options)
        self.assertEqual(self.save(attempt, "failed"), "saved")
        return attempt

    def retry(self, attempt, run_no=1):
        return self.client.post(f"{API}/test/{attempt.pk}/retry", {"runNo": run_no}, content_type="application/json")

    def assertCode(self, response, status, code):
        self.assertEqual((response.status_code, response.json()["code"]), (status, code))

    def assertState(self, attempt, status, reason=""):
        attempt.refresh_from_db()
        self.assertEqual((attempt.status, attempt.failure_reason), (status, reason))
        self.assertEqual(EvaluationResult.objects.filter(attempt=attempt).exists(), status == "completed")

    def start_deletion(self):
        now = timezone.now()
        DeletionRequest.objects.create(
            user=self.user, status="processing", requested_at=now - 8 * 24 * HOUR, scheduled_at=now - HOUR, started_at=now
        )


class WholeFlowTests(AttemptTestCase):
    def test_submit_evaluate_and_listen(self):
        attempt = self.add_queued()
        [item] = self.attempts()["items"]
        self.assertEqual((item["status"], item["overallScore"], item["canPlay"]), ("queued", None, False))
        attempts.start(attempt.pk, 1)
        self.assertTrue(attempts.can_send(attempt.pk, 1))
        self.assertEqual(self.attempts()["items"][0]["status"], "processing")
        self.assertEqual(self.save(attempt), "saved")
        [item] = self.attempts()["items"]
        self.assertEqual((item["status"], item["overallScore"], item["canPlay"]), ("completed", 82, True))
        page = self.dashboard()
        self.assertEqual((page["latestScore"], page["highestScore"], page["activity"][-1]["count"]), (82, 82, 1))
        url = self.client.get(f"{API}/practice/attempts/{attempt.pk}/recording-url").json()["url"]
        sound = self.client.get(url)
        self.assertEqual((sound.status_code, sound.content[:4]), (200, b"RIFF"))

    def test_feedback_only_leaves_no_file(self):
        attempt = self.add_processing(save=False)
        self.save(attempt)
        self.assertDeleted(attempt.recording)
        self.assertFalse(self.attempts()["items"][0]["canPlay"])

    def test_failed_then_completed(self):
        attempt = self.add_failed()
        self.assertState(attempt, "failed", "ai_error")
        first = Recording.objects.get().expires_at
        self.assertEqual(self.retry(attempt).json(), {"status": "queued", "runNo": 2})
        attempts.start(attempt.pk, 2)
        self.assertEqual(self.save(attempt, "failed", run_no=2), "saved")
        self.assertEqual(Recording.objects.get().expires_at, first)  # 또 실패해도 늘지 않는다.
        self.retry(attempt, 2)
        attempts.start(attempt.pk, 3)
        # 다시 분석은 새 버전으로 한다. 예전 버전의 결과는 받지 않는다.
        with self.assertRaises(attempts.InvalidResult):
            self.save(attempt, run_no=3)
        self.assertEqual(self.run_now(attempts.save_result, attempt.pk, 3, "completed", NEW_RESULT), "saved")
        self.assertState(attempt, "completed")
        self.assertKept(Recording.objects.get())
        self.assertEqual((self.attempts()["total"], self.dashboard()["activity"][-1]["count"]), (1, 1))

    def test_deferred_keeps_the_file_without_a_score(self):
        attempt = self.add_processing()
        self.assertEqual(self.save(attempt, "deferred"), "saved")
        self.assertState(attempt, "deferred")
        self.assertEqual(len(self.files()), 1)
        self.assertIsNotNone(Recording.objects.get().expires_at)
        self.assertCode(self.retry(attempt), 409, "RETRY_NOT_AVAILABLE")

    def test_storage_failure_does_not_undo_the_result(self):
        attempt = self.add_processing()
        with (
            patch.object(self.storage_class, "save", side_effect=OSError("SECRET")),
            self.assertLogs("practice.attempts") as logs,
        ):
            self.assertEqual(self.save(attempt), "saved")
        self.assertNotIn("SECRET", str(logs.output))
        self.assertState(attempt, "completed")
        self.assertFalse(self.attempts()["items"][0]["canPlay"])
        recordings.settle(attempt.pk)
        self.assertTrue(self.attempts()["items"][0]["canPlay"])


class SubmitTests(AttemptTestCase):
    def test_same_request_twice(self):
        first = self.submit().json()
        self.assertEqual(self.submit().json(), first)
        self.assertEqual((Attempt.objects.count(), len(self.files())), (1, 1))
        self.assertCode(self.submit(save=False), 409, "INVALID_STATE")
        self.assertEqual(len(self.files()), 1)
        attempts.start(first["attemptId"], 1)
        self.assertEqual(self.submit().json(), {**first, "status": "processing"})
        self.assertNotEqual(self.submit("key-2").json()["attemptId"], first["attemptId"])

    def test_same_key_of_another_member(self):
        mine = self.add_queued()
        self.client.force_login(self.add_member("UP-TEST-002"))
        self.assertNotEqual(self.add_queued().pk, mine.pk)

    def test_consent_is_connected(self):
        attempt = self.add_queued()
        consent = ConsentRecord.objects.get(user=self.user, consent_version__kind="recording_ai")
        self.assertEqual((attempt.consent_record, attempt.processing_consent_record), (consent, consent))

    def assertNothingSaved(self):
        self.assertEqual((Attempt.objects.count(), Recording.objects.count(), self.files()), (0, 0, []))

    def test_without_a_valid_consent(self):
        self.client.post(WITHDRAW)
        self.assertCode(self.submit(), 403, "RECORDING_CONSENT_REQUIRED")
        self.assertNothingSaved()
        consents.save_consents(self.user, "en", {"recording_ai": "v1"})
        add_version("recording_ai", "v2", days=0, change_type="wording")
        self.assertCode(self.submit(), 403, "RECORDING_CONSENT_REQUIRED")
        self.assertNothingSaved()

    def test_changes_while_the_file_is_saved(self):
        """파일을 저장하는 동안 철회, 탈퇴, 로그아웃이 끝난 경우"""
        real = recordings.save_temp
        now = timezone.now()
        for code, change in {
            "RECORDING_CONSENT_REQUIRED": lambda: consents.withdraw_recording_consent(self.user),
            "ACCOUNT_DELETION_PENDING": lambda: DeletionRequest.objects.create(
                user=self.user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT
            ),
            "AUTH_REQUIRED": lambda: self.client.session.flush(),
        }.items():
            with self.subTest(code):

                def save(file, _change=change, **options):
                    result = real(file, **options)
                    _change()
                    return result

                with patch("practice.recordings.save_temp", save):
                    self.assertEqual(self.submit().json()["code"], code)
                self.assertNothingSaved()
                DeletionRequest.objects.all().delete()

    def test_database_error_leaves_no_file(self):
        self.client.raise_request_exception = False
        with patch("practice.attempts.Recording.objects.create", side_effect=OSError):
            self.assertEqual(self.submit().status_code, 500)
        self.assertNothingSaved()

    def test_the_choice_decides_the_folder(self):
        """Save를 고른 녹음은 처음부터 S3가 저절로 지우지 않는 폴더에 있다."""
        for save, folder in [(True, "saving/"), (False, "temp/")]:
            attempt = Attempt.objects.get(pk=self.submit(key=folder, save=save).json()["attemptId"])
            self.assertTrue(attempt.recording.s3_key.startswith(folder))
        with recordings.hold(upload(), save_original=False) as file, self.assertRaises(ValueError):
            attempts.submit(self.user, file, **VALUES)

    def test_wrong_audio(self):
        self.assertCode(self.submit(audio=upload(b"hello")), 422, "INVALID_AUDIO")
        self.assertNothingSaved()


class StartTests(AttemptTestCase):
    def test_starts_once(self):
        attempt = self.add_queued()
        self.assertIsNone(attempts.start(attempt.pk, 2))
        self.assertIsNone(attempts.start(attempt.pk, 0))
        self.assertFalse(attempts.can_send(attempt.pk, 1))  # 시작하지 않았다.
        self.assertIsNotNone(attempts.start(attempt.pk, 1).processing_started_at)
        self.assertIsNone(attempts.start(attempt.pk, 1))
        self.assertTrue(attempts.can_send(attempt.pk, 1))
        self.assertFalse(attempts.can_send(attempt.pk, 2))

    def check_every_step(self, change, reason):
        """시작 전, 외부 AI를 부르기 전, 결과를 저장하기 전에 change()가 일어난 경우"""
        waiting, sending, saving = (
            self.add_queued(key="a"), self.add_processing(key="b"), self.add_processing(key="c")
        )
        change()
        self.assertIsNone(self.run_now(attempts.start, waiting.pk, 1))
        self.assertFalse(self.run_now(attempts.can_send, sending.pk, 1))
        self.assertEqual(self.save(saving), "discarded")
        for attempt in [waiting, sending, saving]:
            self.assertState(attempt, "failed", reason)
        # Save를 골랐어도 보관 폴더로 옮기지 않고, 24시간 안에 지운다.
        self.assertEqual(len(self.files()), 3)
        for recording in Recording.objects.all():
            self.assertEqual(recording.kind, "temp")
            self.assertIsNotNone(recording.expires_at)

    def test_withdrawn(self):
        self.check_every_step(lambda: consents.withdraw_recording_consent(self.user), "consent_withdrawn")

    def test_agreeing_again_does_not_bring_it_back(self):
        def change():
            consents.withdraw_recording_consent(self.user)
            consents.save_consents(self.user, "en", {"recording_ai": "v1"})

        self.check_every_step(change, "consent_withdrawn")

    def test_material_change(self):
        """중요한 변경 뒤에 단순 문구 변경이 또 있어도 멈춘다."""

        def change():
            add_version("recording_ai", "v2", days=-2 / 24, change_type="material")
            add_version("recording_ai", "v3", days=-1 / 24, change_type="wording")

        self.check_every_step(change, "consent_outdated")

    def test_deletion_started(self):
        self.check_every_step(self.start_deletion, "account_deletion")

    def test_blocked_account(self):
        self.check_every_step(lambda: User.objects.update(is_active=False), "account_deletion")

    def test_what_does_not_stop_it(self):
        attempt = self.add_processing()
        now = timezone.now()
        add_version("recording_ai", "v2", days=0, change_type="wording")
        add_version("recording_ai", "v3", days=1, change_type="material")  # 아직 적용 전
        add_version("terms", "v2", days=0, change_type="material")
        DeletionRequest.objects.create(user=self.user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT)
        self.assertTrue(attempts.can_send(attempt.pk, 1))
        self.assertEqual(self.save(attempt), "saved")

    def test_withdrawing_stops_everything_at_once(self):
        waiting, running = self.add_queued(key="a"), self.add_processing(key="b")
        failed, done = self.add_failed(key="c"), self.add_processing(key="d")
        self.save(done)
        self.client.force_login(self.add_member("UP-TEST-002"))
        other = self.add_queued()
        self.client.force_login(self.user)
        self.assertEqual(self.run_now(self.client.post, WITHDRAW).status_code, 200)
        self.assertState(waiting, "failed", "consent_withdrawn")
        self.assertState(running, "failed", "consent_withdrawn")
        self.assertState(failed, "failed", "ai_error")
        self.assertState(done, "completed")
        self.assertState(other, "queued")
        self.assertEqual(self.save(running), "discarded")


class SendTests(AttemptTestCase):
    def test_answer_comes_back(self):
        attempt = self.add_processing()
        self.assertEqual(attempts.send(attempt.pk, 1, lambda: "answer"), "answer")
        self.assertState(attempt, "processing")

    def test_sending_again_stays_within_the_run_limit(self):
        """다시 보낼 때 시간을 새로 세지 않는다. 180초를 넘으면 보내지 않고, 늦은 답과 결과도 버린다."""
        second = timedelta(seconds=1)

        def make_old(attempt, age):
            Attempt.objects.filter(pk=attempt.pk).update(processing_started_at=timezone.now() - age)

        attempt = self.add_processing()
        with self.assertRaises(ConnectionError):  # 첫 번째는 일시적인 장애로 실패
            attempts.send(attempt.pk, 1, Mock(side_effect=ConnectionError))
        self.assertState(attempt, "processing")
        make_old(attempt, rubric.MAX_RUN - 5 * second)
        self.assertEqual(attempts.send(attempt.pk, 1, lambda: "answer"), "answer")
        make_old(attempt, rubric.MAX_RUN + second)
        with self.assertRaises(attempts.Stopped):
            attempts.send(attempt.pk, 1, lambda: self.fail("보내면 안 된다"))
        self.assertState(attempt, "failed", "ai_error")

        late = self.add_processing(key="late")
        with self.assertRaises(attempts.Stopped):
            attempts.send(late.pk, 1, lambda: make_old(late, rubric.MAX_RUN + second))
        self.assertState(late, "failed", "ai_error")

        unsaved = self.add_processing(key="unsaved")
        make_old(unsaved, rubric.MAX_RUN + second)
        self.assertEqual(attempts.save_result(unsaved.pk, 1, "completed", RESULT), "discarded")
        self.assertState(unsaved, "failed", "ai_error")
        self.assertFalse(EvaluationResult.objects.exists())

    def test_nothing_is_sent_after_a_change(self):
        for change, reason in [
            (lambda: consents.withdraw_recording_consent(self.user), "consent_withdrawn"),
            (lambda: User.objects.update(is_active=False), "account_deletion"),
        ]:
            attempt = self.add_processing(key=reason)
            change()
            with self.assertRaises(attempts.Stopped):
                attempts.send(attempt.pk, 1, lambda: self.fail("보내면 안 된다"))
            self.assertState(attempt, "failed", reason)
            consents.save_consents(self.user, "en", {"recording_ai": "v1"})

    def test_answer_is_dropped_when_something_changes_meanwhile(self):
        """외부 AI가 답하는 동안 철회하거나 계정이 막히면 답을 다음 단계로 넘기지 않는다."""
        changes = {
            "consent_withdrawn": lambda: self.run_now(self.client.post, WITHDRAW),
            "account_deletion": lambda: User.objects.filter(pk=self.user.pk).update(is_active=False),
        }
        for reason, change in changes.items():
            attempt = self.add_processing(key=reason)
            with self.subTest(reason), self.assertRaises(attempts.Stopped):
                attempts.send(attempt.pk, 1, change)
            self.assertState(attempt, "failed", reason)
            self.assertEqual(self.save(attempt), "discarded")
            consents.save_consents(self.user, "en", {"recording_ai": "v1"})

    def test_answer_of_a_run_that_was_stopped_and_retried(self):
        attempt = self.add_processing()

        def call():
            attempts.fail_late(timezone.now())
            self.assertEqual(self.retry(attempt).status_code, 202)
            attempts.start(attempt.pk, 2)

        with self.assertRaises(attempts.Stopped):
            attempts.send(attempt.pk, 1, call)
        self.assertState(attempt, "processing")  # 새로 시작한 분석은 그대로다.

    def test_error_of_the_call_is_passed_on(self):
        attempt = self.add_processing()
        with self.assertRaises(TimeoutError):
            attempts.send(attempt.pk, 1, Mock(side_effect=TimeoutError))
        self.assertState(attempt, "processing")


class LateTests(AttemptTestCase):
    def test_only_late_runs_fail(self):
        now = timezone.now()
        late, fresh = self.add_processing(key="a"), self.add_processing(key="b")
        waiting, done = self.add_queued(key="c"), self.add_processing(key="d")
        self.save(done)
        Attempt.objects.exclude(pk__in=[fresh.pk, waiting.pk]).update(processing_started_at=now - HOUR)
        Attempt.objects.filter(pk=waiting.pk).update(created_at=now - HOUR)
        self.assertEqual(self.run_now(attempts.fail_late, now - HOUR / 2), 1)
        self.assertState(late, "failed", "ai_error")
        self.assertState(fresh, "processing")
        self.assertState(waiting, "queued")
        self.assertState(done, "completed")
        self.assertIsNotNone(Recording.objects.get(attempt=late).expires_at)
        self.assertEqual(self.save(late), "discarded")
        self.assertEqual(self.retry(late).status_code, 202)
        self.assertEqual(self.save(late), "discarded")
        self.assertEqual(attempts.fail_late(now - HOUR / 2), 0)

    def test_limits(self):
        """기다리는 시간은 120초, 분석하는 시간은 180초. 다시 분석하면 그때부터 다시 잰다."""
        now = timezone.now()
        running = [self.add_processing(key=f"run-{seconds}") for seconds in (179, 181)]
        waiting = [self.add_queued(key=f"wait-{seconds}") for seconds in (119, 121)]
        retried = self.add_failed(key="retried")
        self.retry(retried)
        for attempt, seconds in zip(running + waiting, (179, 181, 119, 121), strict=True):
            at = now - timedelta(seconds=seconds)
            field = "processing_started_at" if attempt in running else "updated_at"
            Attempt.objects.filter(pk=attempt.pk).update(created_at=at, **{field: at})
        Attempt.objects.filter(pk=retried.pk).update(created_at=now - HOUR)
        with patch("practice.attempts.timezone.now", return_value=now):
            self.assertEqual(self.run_now(attempts.fail_late), 2)
        self.assertState(running[0], "processing")
        self.assertState(waiting[0], "queued")
        self.assertState(retried, "queued")
        for attempt in [running[1], waiting[1]]:
            self.assertState(attempt, "failed", "ai_error")
            self.assertIsNotNone(Recording.objects.get(attempt=attempt).expires_at)
            self.assertIsNone(attempts.start(attempt.pk, 1))
            self.assertEqual(self.save(attempt), "discarded")

    def test_expired_file_of_a_late_run_is_deleted_at_once(self):
        """재분석이 오래 걸려 처음 정한 24시간이 지난 경우"""
        attempt = self.add_failed()
        self.retry(attempt)
        attempts.start(attempt.pk, 2)
        Recording.objects.update(expires_at=timezone.now())
        self.run_now(attempts.fail_late, timezone.now())
        self.assertDeleted(Recording.objects.get())


class ResultTests(AttemptTestCase):
    def test_saved_values(self):
        attempt = self.add_processing()
        self.save(attempt)
        saved = EvaluationResult.objects.get(attempt=attempt)
        self.assertEqual({name: getattr(saved, name) for name in RESULT}, RESULT)
        self.assertEqual(saved.run_no, 1)

    def test_same_result_twice(self):
        attempt = self.add_processing()
        self.assertEqual([self.save(attempt), self.save(attempt, overall_score=10)], ["saved", "already_saved"])
        self.assertEqual(attempt.result.overall_score, 82)
        self.assertEqual(self.save(attempt, "failed"), "discarded")
        self.assertState(attempt, "completed")
        failed = self.add_failed(key="key-2")
        self.assertEqual([self.save(failed, "failed"), self.save(failed)], ["already_saved", "discarded"])
        self.assertState(failed, "failed", "ai_error")

    def test_late_result_of_an_older_run(self):
        attempt = self.add_failed()
        self.retry(attempt)
        for run_no in [1, 3]:
            self.assertEqual(self.save(attempt, run_no=run_no), "discarded")
        self.assertEqual(self.save(attempt, run_no=2), "discarded")  # 아직 시작하지 않았다.
        attempts.start(attempt.pk, 2)
        self.assertEqual(self.save(attempt, run_no=1), "discarded")
        self.assertState(attempt, "processing")

    def test_wrong_results(self):
        attempt = self.add_processing()
        item = RESULT["criteria"][0]
        for changes in [
            {"overall_score": 101}, {"overall_score": -1}, {"overall_score": 82.5}, {"overall_score": True},
            {"overall_score": None}, {"overall_score": "82"}, {"rubric_version": "v0.2-test"},
            {"criteria": []}, {"criteria": None}, {"criteria": "x"}, {"criteria": [item, item]}, {"criteria": ["x"]},
            {"criteria": [{**item, "score": 101}]}, {"criteria": [{**item, "score": None}]},
            {"criteria": [{**item, "reason": " "}]}, {"criteria": [{**item, "reason": "\0"}]},
            {"criteria": [{**item, "key": 1}]}, {"criteria": [{**item, "extra": 1}]},
            {"criteria": [{"key": "a", "score": 1}]}, {"correction": ""}, {"correction": None}, {"correction": "a\0"},
            {"evaluation_model": ""}, {"evaluation_model": "a" * 101}, {"prompt_version": "a" * 51}, {"transcript": "x"},
        ]:  # fmt: skip
            with self.subTest(changes), self.assertRaises(attempts.InvalidResult):
                self.save(attempt, **changes)
            self.assertState(attempt, "processing")
        for status, result in [
            ("completed", None), ("failed", RESULT), ("deferred", RESULT), ("queued", None), ("processing", None),
            ("x", None), ("completed", {**RESULT, "run_no": 1}), ("completed", {"overall_score": 1}),
        ]:  # fmt: skip
            with self.subTest(status=status), self.assertRaises(attempts.InvalidResult):
                attempts.save_result(attempt.pk, 1, status, result)
        self.assertState(attempt, "processing")
        self.assertEqual(self.save(attempt), "saved")

    def test_old_version_keeps_its_own_rules(self):
        """예전 버전은 항목의 이름과 개수를 확인하지 않고, 받은 종합 점수를 그대로 저장한다."""
        item = RESULT["criteria"][0]
        for count in [1, 4, 7]:
            attempt = self.add_processing(key=f"key-{count}")
            items = [{**item, "key": f"sample-{number}"} for number in range(count)]
            self.assertEqual(self.save(attempt, criteria=items), "saved")

    def save_new(self, attempt, **changes):
        return self.run_now(attempts.save_result, attempt.pk, 1, "completed", {**NEW_RESULT, **changes})

    def add_new(self, key="new"):
        attempt = self.add_processing(key=key)
        Attempt.objects.filter(pk=attempt.pk).update(rubric_version="v0.5-test")
        return attempt

    def test_server_calculates_the_overall_score(self):
        for number, (scores, expected) in enumerate(
            [
                ([80, 100, 85, 70, 100], 87),  # 87.25
                ([0, 0, 0, 0, 0], 0),
                ([100, 100, 100, 100, 100], 100),
                ([0, 0, 0, 0, 5], 1),  # 0.5는 올린다.
                ([0, 0, 0, 0, 4], 0),
                ([0, 0, 3, 0, 0], 0),  # 0.45. 먼저 반올림하고 또 반올림하면 1이 된다.
                ([81, 80, 80, 80, 80], 80),  # 80.3
                ([85, 85, 85, 85, 80], 85),  # 84.5
            ]
        ):
            attempt = self.add_new(f"new-{number}")
            items = [{"key": key, "score": score, "reason": "Sample"} for key, score in zip(SCORES, scores, strict=True)]
            with self.subTest(scores):
                self.assertEqual(self.save_new(attempt, criteria=items[::-1]), "saved")
                self.assertEqual(attempt.result.overall_score, expected)
                self.assertEqual(attempt.result.criteria, items)  # 받은 순서와 상관없이 정해진 순서로 저장

    def test_wrong_criteria(self):
        attempt = self.add_new()
        items = NEW_RESULT["criteria"]
        for name, changes in {
            "빠짐": {"criteria": items[1:]},
            "겹침": {"criteria": [*items, items[0]]},
            "빠지고 겹침": {"criteria": [*items[1:], items[1]]},
            "모르는 항목": {"criteria": [*items, {**items[0], "key": "repetition"}]},
            "이름이 다름": {"criteria": [{**items[0], "key": "Completeness"}, *items[1:]]},
            "소수": {"criteria": [{**items[0], "score": 80.0}, *items[1:]]},
            "범위 밖": {"criteria": [{**items[0], "score": 101}, *items[1:]]},
            "이유 없음": {"criteria": [{**items[0], "reason": ""}, *items[1:]]},
            "종합 점수를 보냄": {"overall_score": 87},
            "예전 버전": {"rubric_version": "v0.1-test"},
        }.items():
            with self.subTest(name), self.assertRaises(attempts.InvalidResult):
                self.save_new(attempt, **changes)
        self.assertState(attempt, "processing")
        Attempt.objects.filter(pk=attempt.pk).update(rubric_version="v9")
        with self.assertRaises(attempts.InvalidResult):
            self.save_new(attempt, rubric_version="v9")

    def test_versions(self):
        self.assertEqual(rubric.CURRENT, "v0.5-test")
        self.assertEqual(
            rubric.WEIGHTS,
            {"v0.5-test": {"completeness": 30, "accuracy": 30, "structure": 15, "teaching": 15, "naturalness": 10}},
        )
        for weights in rubric.WEIGHTS.values():
            self.assertEqual(sum(weights.values()), 100)

    def test_old_records_do_not_change(self):
        """예전 버전의 결과가 있어도 새 버전의 저장, 조회, 정리가 바꾸지 않는다."""
        old = self.add_processing(key="old")
        self.save(old)
        before = Attempt.objects.filter(pk=old.pk).values().get(), EvaluationResult.objects.values().get()
        self.assertEqual(self.save_new(self.add_new()), "saved")
        attempts.fail_late()
        after = Attempt.objects.filter(pk=old.pk).values().get(), EvaluationResult.objects.values().get(attempt=old)
        self.assertEqual(after, before)
        scores = sorted(item["overallScore"] for item in self.attempts()["items"])
        self.assertEqual((scores, self.dashboard()["highestScore"]), ([82, 87], 87))

    def test_consent_of_someone_else_or_another_kind(self):
        """직접 고친 DB처럼, 있을 수 없는 동의가 연결된 경우"""
        other = self.add_member("UP-TEST-002")
        for wrong in [
            ConsentRecord.objects.get(user=other, consent_version__kind="recording_ai"),
            ConsentRecord.objects.get(user=self.user, consent_version__kind="terms"),
        ]:
            attempt = self.add_processing(key=f"key-{wrong.pk}")
            Attempt.objects.filter(pk=attempt.pk).update(processing_consent_record=wrong)
            with self.assertRaises(attempts.InvalidResult):
                self.save(attempt)
            self.assertState(attempt, "processing")

    def test_all_or_nothing(self):
        attempt = self.add_processing()
        with patch("practice.attempts.finish", side_effect=OSError), self.assertRaises(OSError):
            self.save(attempt)
        self.assertState(attempt, "processing")

    def test_unknown_attempt(self):
        with self.assertRaises(Attempt.DoesNotExist):
            attempts.save_result(uuid.uuid4(), 1, "failed")


class RetryTests(AttemptTestCase):
    def assertRefused(self, attempt, status, code):
        attempt.refresh_from_db()
        before = (attempt.run_no, attempt.retry_count, attempt.status)
        self.assertCode(self.retry(attempt, attempt.run_no), status, code)
        attempt.refresh_from_db()
        self.assertEqual((attempt.run_no, attempt.retry_count, attempt.status), before)

    def test_pressing_twice_runs_once(self):
        attempt = self.add_failed()
        for _ in range(2):
            self.assertEqual(self.retry(attempt).json(), {"status": "queued", "runNo": 2})
        attempt.refresh_from_db()
        self.assertEqual((attempt.retry_count, attempt.rubric_version), (1, "v0.5-test"))
        self.assertEqual((attempt.failure_reason, attempt.processing_started_at), ("", None))

    def test_wrong_run_no(self):
        attempt = self.add_failed()
        for run_no in [0, -1, 2, 99]:
            self.assertCode(self.retry(attempt, run_no), 400, "VALIDATION_ERROR")
        for run_no in [True, None, "1", 1.0]:
            with self.assertRaises(ApiError), transaction.atomic():
                attempts.retry(self.user, attempt.pk, run_no, **RETRY)

    def test_someone_elses(self):
        attempt = self.add_failed()
        self.client.force_login(self.add_member("UP-TEST-002"))
        self.assertCode(self.retry(attempt), 404, "NOT_FOUND")

    def test_states(self):
        attempt = self.add_queued()
        self.assertRefused(attempt, 409, "RETRY_NOT_AVAILABLE")
        attempts.start(attempt.pk, 1)
        self.assertRefused(attempt, 409, "RETRY_NOT_AVAILABLE")
        self.save(attempt)
        self.assertRefused(attempt, 409, "RETRY_NOT_AVAILABLE")

    def test_file_is_gone(self):
        attempt = self.add_failed()
        for changes in [{"expires_at": timezone.now()}, {"deleted_at": timezone.now()}]:
            Recording.objects.update(**{"expires_at": timezone.now() + HOUR, "deleted_at": None, **changes})
            self.assertRefused(attempt, 409, "RETRY_NOT_AVAILABLE")

    def test_limit(self):
        attempt = self.add_failed()
        for run_no in range(1, RETRY["max_retries"] + 1):
            self.assertEqual(self.retry(attempt, run_no).status_code, 202)
            attempts.start(attempt.pk, run_no + 1)
            self.save(attempt, "failed", run_no=run_no + 1)
        self.assertRefused(attempt, 409, "RETRY_NOT_AVAILABLE")

    def test_after_withdrawing(self):
        stopped, failed = self.add_processing(key="a"), self.add_failed(key="b")
        self.run_now(self.client.post, WITHDRAW)
        self.assertRefused(failed, 403, "RECORDING_CONSENT_REQUIRED")
        consents.save_consents(self.user, "en", {"recording_ai": "v1"})
        self.assertRefused(stopped, 409, "RETRY_NOT_AVAILABLE")
        self.assertEqual(self.retry(failed).status_code, 202)

    def test_outdated_consent_can_be_renewed(self):
        attempt = self.add_processing()
        first = attempt.consent_record
        add_version("recording_ai", "v2", days=0)
        self.save(attempt)
        self.assertState(attempt, "failed", "consent_outdated")
        self.assertRefused(attempt, 403, "RECORDING_CONSENT_REQUIRED")
        consents.save_consents(self.user, "en", {"recording_ai": "v2"})
        self.assertEqual(self.retry(attempt).status_code, 202)
        attempt.refresh_from_db()
        self.assertEqual(attempt.consent_record, first)
        self.assertEqual(attempt.processing_consent_record.consent_version.version, "v2")
        self.assertIsNotNone(attempts.start(attempt.pk, 2))


@override_settings(ROOT_URLCONF="practice.test_attempts", RECORDING_STORAGE="local", DEBUG=True)
class RaceTests(TransactionTestCase):
    """여러 요청이 정말 동시에 온 경우"""

    storage_class = storage.LocalStorage
    add_member = PracticeTestCase.add_member
    submit, add_queued = AttemptTestCase.submit, AttemptTestCase.add_queued

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        change = override_settings(RECORDING_DIR=folder.name)
        change.enable()
        self.addCleanup(change.disable)
        for kind in consents.Kind.values:
            add_version(kind, days=-400)
        self.user = self.add_member("UP-TEST-001")
        self.client.force_login(self.user)

    def together(self, *jobs):
        barrier = Barrier(len(jobs))

        def run(job):
            try:
                barrier.wait()
                return job()
            finally:
                connection.close()

        with ThreadPoolExecutor(len(jobs)) as pool:
            return [future.result() for future in [pool.submit(run, job) for job in jobs]]

    def new_client(self):
        client = self.client_class()
        client.cookies["sessionid"] = self.client.cookies["sessionid"].value
        return client

    def test_submitting_together_makes_one(self):
        jobs = [lambda client=self.new_client(): self.submit(client=client).json() for _ in range(4)]
        results = self.together(*jobs)
        self.assertEqual(len({result["attemptId"] for result in results}), 1)
        self.assertEqual(Attempt.objects.count(), 1)
        self.assertEqual(len(storage.get().find_old("saving", timezone.now())), 1)

    def test_starting_and_saving_together(self):
        attempt = self.add_queued()
        started = self.together(*[lambda: attempts.start(attempt.pk, 1) for _ in range(4)])
        self.assertEqual(sum(one is not None for one in started), 1)
        saved = self.together(*[lambda: attempts.save_result(attempt.pk, 1, "completed", RESULT) for _ in range(4)])
        self.assertEqual(sorted(saved), ["already_saved"] * 3 + ["saved"])
        recording = Recording.objects.get()
        self.assertEqual((recording.kind, recording.cleanup_key), ("original", ""))
        self.assertEqual(storage.get().find_old("saving", timezone.now()), [])

    def test_result_and_time_limit_together(self):
        """결과 저장과 시간 초과 처리가 겹치면 먼저 잠근 쪽만 남는다."""
        for number in range(5):
            attempt = self.add_queued(key=f"key-{number}")
            attempts.start(attempt.pk, 1)
            now = timezone.now()
            result, *_ = self.together(
                lambda pk=attempt.pk: attempts.save_result(pk, 1, "completed", RESULT),
                lambda at=now: attempts.fail_late(at),
                lambda at=now: attempts.fail_late(at),
            )
            attempt.refresh_from_db()
            saved = result == "saved"
            self.assertEqual(attempt.status, "completed" if saved else "failed")
            self.assertEqual(EvaluationResult.objects.filter(attempt=attempt).exists(), saved)

    def test_time_limit_waits_for_a_result_being_saved(self):
        attempt = self.add_queued()
        attempts.start(attempt.pk, 1)
        locked, real = Event(), attempts.check_result

        def slow(*args):
            locked.set()
            time.sleep(0.3)
            return real(*args)

        def limit():
            locked.wait(5)
            return attempts.fail_late(timezone.now())

        with patch("practice.attempts.check_result", slow):
            results = self.together(lambda: attempts.save_result(attempt.pk, 1, "completed", RESULT), limit)
        self.assertEqual(results, ["saved", 0])

    def test_withdrawing_wins_over_a_result_that_waits(self):
        attempt = self.add_queued()
        attempts.start(attempt.pk, 1)
        locked, waiting = Event(), Event()

        def withdraw():
            with transaction.atomic():
                deletion.lock_user(self.user)
                locked.set()
                waiting.wait(5)
                time.sleep(0.3)  # 결과 저장이 회원 줄을 기다리게 한다. 잠그지 않으면 이 사이에 저장된다.
                consents.withdraw_recording_consent(self.user)
                attempts.stop_all(self.user, "consent_withdrawn")

        def save():
            locked.wait(5)
            waiting.set()
            return attempts.save_result(attempt.pk, 1, "completed", RESULT)

        self.assertEqual(self.together(withdraw, save), [None, "discarded"])
        attempt.refresh_from_db()
        self.assertEqual((attempt.status, attempt.failure_reason), ("failed", "consent_withdrawn"))
        self.assertFalse(EvaluationResult.objects.exists())
        self.assertEqual(Recording.objects.get().kind, "temp")

    def add_failed(self, seconds):
        """seconds초 뒤에 만료되는 실패한 연습"""
        attempt = self.add_queued()
        attempts.start(attempt.pk, 1)
        attempts.save_result(attempt.pk, 1, "failed")
        Recording.objects.update(expires_at=timezone.now() + timedelta(seconds=seconds))
        return attempt

    def test_retry_just_before_the_file_expires(self):
        """만료 직전에 누른 "다시 분석"이 저장되기 전에 정리가 시작돼도 그 파일을 지우지 않는다."""
        attempt = self.add_failed(seconds=0.5)
        saved, expired = Event(), Event()

        def retry():
            with transaction.atomic():
                deletion.lock_user(self.user)
                attempts.retry(self.user, attempt.pk, 1, **RETRY)
                saved.set()
                expired.wait(5)
                time.sleep(0.3)  # 정리가 회원 줄을 기다리게 한다.

        def clean():
            saved.wait(5)
            time.sleep(0.6)  # 이제 만료됐지만 "다시 분석"은 아직 저장되지 않았다.
            expired.set()
            recordings.settle(attempt.pk)

        self.together(retry, clean)
        attempt.refresh_from_db()
        recording = Recording.objects.get()
        self.assertEqual((attempt.status, recording.deleted_at), ("queued", None))
        self.assertTrue(storage.get().exists(recording.s3_key))

    def test_retry_after_cleaning_has_started(self):
        """정리가 먼저 확인했으면 "다시 분석"을 거절한다. 파일 없이 분석이 시작되지 않는다."""
        attempt = self.add_failed(seconds=-1)
        deleting, real = Event(), self.storage_class.delete

        def delete(files, name):
            deleting.set()
            time.sleep(0.3)
            return real(files, name)

        def retry():
            deleting.wait(5)
            try:
                with transaction.atomic():
                    deletion.lock_user(self.user)
                    attempts.retry(self.user, attempt.pk, 1, **RETRY)
            except ApiError as error:
                return error.code

        with patch.object(self.storage_class, "delete", delete):
            _, code = self.together(lambda: recordings.settle(attempt.pk), retry)
        self.assertEqual(code, "RETRY_NOT_AVAILABLE")
        self.assertIsNotNone(Recording.objects.get().deleted_at)

    def test_cleaning_together(self):
        """정기 정리와 분석 뒤 정리가 겹쳐도 한 번 한 것과 같다."""
        for save, kind in [(True, "original"), (False, "temp")]:
            attempt = self.add_queued(key=f"key-{save}", save=save)
            attempts.start(attempt.pk, 1)
            with patch("practice.attempts.settle"):
                attempts.save_result(attempt.pk, 1, "completed", RESULT)
            self.together(*[lambda pk=attempt.pk: recordings.settle(pk) for _ in range(4)])
            recording = Recording.objects.get(attempt=attempt)
            self.assertEqual((recording.kind, recording.cleanup_key), (kind, ""))
            self.assertEqual(recording.deleted_at is None, save)
            self.assertEqual(storage.get().exists(recording.s3_key), save)
            self.assertEqual(recordings.find_unsettled(timezone.now()), [])
