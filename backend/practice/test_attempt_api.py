"""제출 → 가짜 평가 → 결과 조회 (api.md 5장). 정식으로 열기 전이라 막히는지도 함께 확인한다."""

import tempfile
import uuid
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from accounts import auth, consents
from accounts.models import ConsentRecord, User
from accounts.test_consents import add_version
from practice import attempts, recordings, rubric, storage, test_attempts
from practice.management.commands.run_test_evaluation import RESULT
from practice.models import Attempt, EvaluationResult, Recording
from practice.test_recordings import HOUR, RecordingTestCase, make_wav, upload
from practice.tests import API

LIST = f"{API}/practice/attempts"
MISSING = object()


def call_evaluation(attempt_id, result, run_no=None, out=None):
    """run_no를 적지 않으면 지금 실행을 평가한다."""
    if run_no is None:
        run_no = Attempt.objects.filter(pk=attempt_id).values_list("run_no", flat=True).first() or 1
    call_command("run_test_evaluation", str(attempt_id), run_no=run_no, result=result, stdout=out or StringIO())


def other_audio():
    """길이와 크기는 make_wav()와 같고 마지막 소리만 다르다."""
    return upload(make_wav()[:-1] + b"\x01")


class ApiTestCase(RecordingTestCase):
    def setUp(self):
        super().setUp()
        # create_test_data가 만든 회원과 동의 문구로 맞춘다.
        User.objects.filter(pk=self.user.pk).update(first_name="Test One")
        for kind in consents.Kind.values:
            self.agree_to_new(kind, "test-v1", days=-300, content_en="[TEST ONLY] Sample")

    def agree_to_new(self, kind, version, **changes):
        add_version(kind, version, **changes)
        consents.save_consents(self.user, "en", {kind: version})

    def submit(self, client=None, **changes):
        data = {
            "audio": upload(),
            "motionId": "reformer-001",
            "level": "beginner",
            "saveOriginal": "true",
            "requestKey": "key-1",
            **changes,
        }
        data = {name: value for name, value in data.items() if value is not MISSING}
        return (client or self.client).post(LIST, data)

    def add_queued(self, **changes):
        response = self.submit(**changes)
        self.assertEqual(response.status_code, 202, response.content)
        return response.json()["attemptId"]

    def evaluate(self, attempt_id, result="completed", run_no=None):
        out = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_evaluation(attempt_id, result, run_no, out)
        return out.getvalue()

    def read(self, attempt_id):
        response = self.client.get(f"{LIST}/{attempt_id}")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def retry(self, attempt_id, body, client=None):
        return (client or self.client).post(
            f"{LIST}/{attempt_id}/retry", body, content_type="application/json"
        )

    def snapshot(self):
        models = [User, Attempt, Recording, EvaluationResult]
        return [list(model.objects.order_by("pk").values()) for model in models], self.files()

    def assertCode(self, response, status, code, details=None):
        body = response.json()
        self.assertEqual((response.status_code, body["code"], body["details"]), (status, code, details))


class FlowTests(ApiTestCase):
    def test_completed(self):
        attempt_id = self.add_queued()
        waiting = self.read(attempt_id)
        self.assertEqual(
            {key: waiting[key] for key in waiting if key != "createdAt"},
            {
                "attemptId": attempt_id,
                "motionId": "reformer-001",
                "level": "beginner",
                "status": "queued",
                "rubricVersion": "v0.5-test",
                "runNo": 1,
                "saveOriginal": True,
                "canPlay": False,
                "canRetry": False,
                "retryBlockedReason": "in_progress",
                "recordingExpiresAt": None,
            },
        )
        self.assertIn("completed, saved", self.evaluate(attempt_id))
        done = self.read(attempt_id)
        self.assertEqual(set(done) - set(waiting), {"overallScore", "criteria", "correction"})
        self.assertEqual((done["status"], done["overallScore"], done["canPlay"]), ("completed", 87, True))
        self.assertEqual((done["canRetry"], done["retryBlockedReason"]), (False, None))
        # 가짜라는 표시가 저장된다.
        self.assertEqual(
            [(item["key"], item["score"]) for item in done["criteria"]],
            [("completeness", 80), ("accuracy", 100), ("structure", 85), ("teaching", 70), ("naturalness", 100)],
        )
        self.assertIn("[TEST ONLY]", done["correction"])
        self.assertEqual(EvaluationResult.objects.get().evaluation_model, "test-only")
        # 기록 목록과 재생도 같은 결과를 보여 준다.
        self.assertEqual(self.client.get(LIST).json()["items"][0]["overallScore"], 87)
        self.assertEqual(self.client.get(f"{LIST}/{attempt_id}/recording-url").status_code, 200)

    def test_feedback_only_deletes_the_recording(self):
        attempt_id = self.add_queued(saveOriginal="false")
        self.evaluate(attempt_id)
        self.assertEqual((self.read(attempt_id)["canPlay"], self.files()), (False, []))

    def test_deferred(self):
        attempt_id = self.add_queued()
        self.evaluate(attempt_id, "deferred")
        body = self.read(attempt_id)
        self.assertEqual((body["status"], body["canRetry"], body["retryBlockedReason"]), ("deferred", False, None))
        self.assertIsNotNone(body["recordingExpiresAt"])
        self.assertFalse({"overallScore", "criteria", "correction", "failureReason", "transcript"} & set(body))
        self.assertCode(self.retry(attempt_id, {"runNo": 1}), 409, "RETRY_NOT_AVAILABLE")

    def test_failed_then_retry_until_completed(self):
        attempt_id = self.add_queued()
        self.evaluate(attempt_id, "failed")
        body = self.read(attempt_id)
        self.assertEqual((body["failureReason"], body["canRetry"], body["retryBlockedReason"]), ("ai_error", True, None))
        self.assertNotIn("overallScore", body)
        expires_at = body["recordingExpiresAt"]
        # 3번까지 다시 분석할 수 있다. 처음 정한 만료 시각은 그대로다.
        for run_no in range(1, 4):
            for _ in range(2):  # 두 번 눌러도 한 번만 다시 분석한다.
                response = self.retry(attempt_id, {"runNo": run_no})
                self.assertEqual((response.status_code, response.json()), (202, {"attemptId": attempt_id, "status": "queued"}))
            self.assertEqual(self.read(attempt_id)["runNo"], run_no + 1)
            self.evaluate(attempt_id, "failed")
            self.assertEqual(self.read(attempt_id)["recordingExpiresAt"], expires_at)
        body = self.read(attempt_id)
        self.assertEqual((body["canRetry"], body["retryBlockedReason"]), (False, "limit_reached"))
        self.assertCode(self.retry(attempt_id, {"runNo": 4}), 409, "RETRY_NOT_AVAILABLE")
        self.assertEqual((self.read(attempt_id)["runNo"], self.client.get(LIST).json()["total"]), (4, 1))

    def test_last_retry_can_succeed(self):
        attempt_id = self.add_queued()
        for run_no in range(1, 4):
            self.evaluate(attempt_id, "failed")
            self.retry(attempt_id, {"runNo": run_no})
        self.evaluate(attempt_id)
        self.assertEqual((self.read(attempt_id)["overallScore"], self.read(attempt_id)["canPlay"]), (87, True))

    def test_old_version_is_still_readable(self):
        """예전 버전의 기록은 저장된 항목과 점수를 그대로 보여 준다."""
        items = [{"key": "sample-1", "score": 90, "reason": "Sample"}]
        for score, criteria in [(80, []), (33, items)]:
            attempt = Attempt.objects.get(pk=self.add_queued(requestKey=f"key-{score}"))
            attempt.status, attempt.rubric_version = "completed", "v0.1-test"
            attempt.save()
            self.add_result(attempt, score)
            EvaluationResult.objects.filter(attempt=attempt).update(criteria=criteria)
            body = self.read(attempt.pk)
            self.assertEqual((body["rubricVersion"], body["overallScore"], body["criteria"]), ("v0.1-test", score, criteria))

    def test_late_result_of_a_stopped_run(self):
        """시간 초과로 끝낸 뒤에 다시 분석하면, 늦게 온 첫 결과는 버리고 새 결과만 저장한다."""
        attempt_id = self.add_queued()
        attempts.start(attempt_id, 1)
        Attempt.objects.update(processing_started_at=timezone.now() - rubric.MAX_RUN - HOUR)
        self.assertEqual(attempts.fail_late(), 1)
        self.assertEqual(attempts.save_result(attempt_id, 1, "completed", RESULT), "discarded")
        self.assertEqual(self.retry(attempt_id, {"runNo": 1}).status_code, 202)
        self.assertEqual(attempts.save_result(attempt_id, 1, "completed", RESULT), "discarded")
        self.assertNotIn("overallScore", self.read(attempt_id))
        self.evaluate(attempt_id)
        self.assertEqual((self.read(attempt_id)["overallScore"], EvaluationResult.objects.get().run_no), (87, 2))

    def test_retry_needs_the_right_number(self):
        attempt_id = self.add_queued()
        self.evaluate(attempt_id, "failed")
        for body in [{}, [], 1, None, {"runNo": None}, {"runNo": "1"}, {"runNo": True}, {"runNo": 1.0}, {"runNo": 0}, {"runNo": 2}]:
            with self.subTest(body):
                self.assertCode(self.retry(attempt_id, body), 400, "VALIDATION_ERROR", {"runNo": "invalid"})
        self.assertEqual(self.read(attempt_id)["runNo"], 1)

    def test_why_retry_is_blocked(self):
        attempt_id = self.add_queued()
        self.evaluate(attempt_id, "failed")
        # 문구가 바뀜 → 새 문구에 동의해야 한다.
        add_version("recording_ai", "test-v2")
        body = self.read(attempt_id)
        self.assertEqual((body["canRetry"], body["retryBlockedReason"]), (False, "consent_outdated"))
        self.assertCode(self.retry(attempt_id, {"runNo": 1}), 403, "RECORDING_CONSENT_REQUIRED")
        consents.save_consents(self.user, "en", {"recording_ai": "test-v2"})
        self.assertTrue(self.read(attempt_id)["canRetry"])
        # 녹음이 만료됨
        Recording.objects.update(expires_at=timezone.now() - HOUR)
        self.assertEqual(self.read(attempt_id)["retryBlockedReason"], "recording_expired")
        self.assertCode(self.retry(attempt_id, {"runNo": 1}), 409, "RETRY_NOT_AVAILABLE")

    def test_withdrawn_consent(self):
        waiting, failed = self.add_queued(), self.add_queued(requestKey="key-2")
        self.evaluate(failed, "failed")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"{API}/me/consents/recording_ai/withdraw")
        for attempt_id in [waiting, failed]:
            body = self.read(attempt_id)
            self.assertEqual(
                (body["status"], body["canRetry"], body["retryBlockedReason"]), ("failed", False, "consent_withdrawn")
            )
        with self.assertRaisesMessage(CommandError, "consent_withdrawn"):
            self.evaluate(waiting)


class SubmitTests(ApiTestCase):
    def test_same_request_twice(self):
        first = self.add_queued()
        self.assertEqual(self.add_queued(), first)
        self.assertCode(self.submit(level="advanced"), 409, "INVALID_STATE")
        self.assertEqual((Attempt.objects.count(), len(self.files())), (1, 1))
        self.evaluate(first)
        response = self.submit()
        self.assertEqual((response.status_code, response.json()["status"]), (202, "completed"))
        self.assertEqual(len(self.files()), 1)

    def test_same_key_with_another_recording(self):
        """길이까지 같아도 소리가 다르면 거절하고, 처음 연습과 파일은 그대로 둔다."""
        attempt_id = self.add_queued()
        for step in ["queued", "failed", "retried", "completed"]:
            if step == "failed":
                self.evaluate(attempt_id, "failed")
            elif step == "retried":
                self.retry(attempt_id, {"runNo": 1})
            elif step == "completed":
                self.evaluate(attempt_id)  # 이때 보관 폴더로 옮겨진다.
            before = self.snapshot()
            with self.subTest(step):
                for audio in [other_audio(), upload(make_wav(2))]:
                    self.assertCode(self.submit(audio=audio), 409, "INVALID_STATE")
                self.assertCode(self.submit(audio=upload(b"broken")), 422, "INVALID_AUDIO")
                self.assertEqual(self.add_queued(), attempt_id)
                self.assertEqual(self.snapshot(), before)
        # 번호가 다르면 새 연습이고, 다른 회원의 같은 번호와도 섞이지 않는다.
        self.assertNotEqual(self.add_queued(audio=other_audio(), requestKey="key-2"), attempt_id)

    def assertCannotCompare(self, response, attempt_id):
        details = {"reason": "recording_unavailable", "attemptId": attempt_id}
        self.assertCode(response, 409, "INVALID_STATE", details)

    def test_same_key_after_the_recording_is_deleted(self):
        """비교할 녹음이 없으면 길이가 같아도 같은 제출로 보지 않고, 기존 기록의 번호를 알려 준다."""
        attempt_id = self.add_queued(saveOriginal="false")
        self.evaluate(attempt_id)
        self.assertEqual(self.files(), [])
        before = self.snapshot()
        for audio in [upload(), other_audio()]:
            self.assertCannotCompare(self.submit(saveOriginal="false", audio=audio), attempt_id)
        # 길이나 다른 값이 다르면 확실히 다른 제출이다.
        self.assertCode(self.submit(saveOriginal="false", audio=upload(make_wav(2))), 409, "INVALID_STATE")
        self.assertCode(self.submit(saveOriginal="true"), 409, "INVALID_STATE")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.read(attempt_id)["overallScore"], 87)

    def test_same_key_after_expiry(self):
        for result in ["deferred", "failed"]:
            attempt_id = self.add_queued(requestKey=result)
            self.evaluate(attempt_id, result)
            self.assertEqual(self.add_queued(requestKey=result), attempt_id)
            Recording.objects.filter(attempt=attempt_id).update(expires_at=timezone.now() - HOUR)
            recordings.settle(attempt_id)
            with self.subTest(result):
                self.assertCannotCompare(self.submit(requestKey=result), attempt_id)

    def test_same_key_when_the_file_is_missing(self):
        """DB에는 있는데 파일이 사라진 경우. 저장소 장애(503)와 구분한다."""
        attempt_id = self.add_queued()
        storage.get().delete(Recording.objects.get().s3_key)
        before = self.snapshot()
        self.assertCannotCompare(self.submit(), attempt_id)
        Recording.objects.all().delete()  # 녹음 줄이 없는 연습
        self.assertCannotCompare(self.submit(), attempt_id)
        self.assertEqual(self.snapshot()[0][1], before[0][1])

    def test_storage_trouble_is_not_a_different_recording(self):
        """저장소에 문제가 있으면 503. 풀리면 같은 번호로 다시 보내 처음 연습을 받는다."""
        attempt_id = self.add_queued()
        before = self.snapshot()
        for error in [PermissionError, TimeoutError, ConnectionError, RuntimeError]:
            with self.subTest(error), patch("practice.recordings.digest", side_effect=error("secret-path")):
                with self.assertLogs("practice.attempts", "ERROR") as logs:
                    self.assertCode(self.submit(), 503, "TEMPORARILY_UNAVAILABLE")
                self.assertNotIn("secret-path", "".join(logs.output))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.add_queued(), attempt_id)

    def test_same_key_after_withdrawal_saves_nothing(self):
        attempt_id = self.add_queued()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"{API}/me/consents/recording_ai/withdraw")
        with patch("practice.recordings.save_temp") as save:
            self.assertEqual(self.add_queued(), attempt_id)
            self.assertCode(self.submit(audio=other_audio()), 409, "INVALID_STATE")
        save.assert_not_called()

    def test_comparing_while_the_file_moves(self):
        """비교하는 사이에 보관 폴더로 옮겨져도 새 위치에서 다시 비교한다."""
        attempt_id = self.add_queued()
        real, moved = recordings.digest, []

        def digest(files, key):
            if not moved:
                moved.append(key)
                self.evaluate(attempt_id)
            return real(files, key)

        with patch("practice.recordings.digest", digest):
            self.assertCode(self.submit(audio=other_audio()), 409, "INVALID_STATE")
        self.assertEqual(Recording.objects.get().kind, "original")

    def test_wrong_fields(self):
        before = self.snapshot()
        for name, value, code in [
            ("audio", MISSING, "required"),
            ("audio", "text", "invalid"),
            ("motionId", MISSING, "required"),
            ("motionId", "mat-001", "invalid_choice"),
            ("level", "expert", "invalid_choice"),
            ("saveOriginal", MISSING, "required"),
            ("saveOriginal", "yes", "invalid_choice"),
            ("requestKey", MISSING, "required"),
            ("requestKey", "", "blank"),
            ("requestKey", "a" * 65, "max_length"),
        ]:
            with self.subTest(name, value=value):
                self.assertCode(self.submit(**{name: value}), 400, "VALIDATION_ERROR", {name: code})
        self.assertEqual(self.snapshot(), before)

    def test_wrong_audio(self):
        before = self.snapshot()
        for content, status, code in [
            (b"", 422, "INVALID_AUDIO"),
            (b"\x1a\x45\xdf\xa3" + bytes(100), 422, "INVALID_AUDIO"),
            (make_wav(120.0001), 422, "AUDIO_TOO_LONG"),
            (make_wav(rate=48_000), 422, "INVALID_AUDIO"),
            (make_wav(channels=2), 422, "INVALID_AUDIO"),
            (make_wav(width=1), 422, "INVALID_AUDIO"),
        ]:
            with self.subTest(code, size=len(content)):
                self.assertCode(self.submit(audio=upload(content)), status, code)
        with patch("practice.audio.MAX_BYTES", 100):
            self.assertCode(self.submit(), 413, "FILE_TOO_LARGE")
        self.assertEqual(self.snapshot(), before)

    def test_longest_audio(self):
        """정확히 120초는 받는다. 1샘플(1/16000초)만 넘어도 거절하는 것은 test_wrong_audio에 있다."""
        content = make_wav(120)
        attempt_id = self.add_queued(audio=upload(content))
        recording = Recording.objects.get(attempt_id=attempt_id)
        self.assertEqual((recording.duration_ms, self.read_file(recording.s3_key)), (120_000, content))
        # 같은 제출을 다시 보내면 저장한 녹음과 비교해 처음 연습을 돌려준다.
        self.assertEqual(self.add_queued(audio=upload(content)), attempt_id)
        self.assertEqual(self.files(), [recording.s3_key])

    def test_every_length_is_saved_retried_and_played(self):
        """예전 최대 길이(60초), 업로드가 임시 파일로 바뀌는 82초 앞뒤, 지금의 최대 길이 근처"""
        for seconds in [60, 81, 83, 119, 120]:
            with self.subTest(seconds):
                content = make_wav(seconds)
                attempt_id = self.add_queued(audio=upload(content), requestKey=f"key-{seconds}")
                self.evaluate(attempt_id, "failed")
                self.assertEqual(self.retry(attempt_id, {"runNo": 1}).status_code, 202)
                self.evaluate(attempt_id)
                self.assertEqual(Recording.objects.get(attempt_id=attempt_id).duration_ms, seconds * 1000)
                url = self.client.get(f"{LIST}/{attempt_id}/recording-url").json()["url"]
                whole, end = self.client.get(url), self.client.get(url, headers={"Range": "bytes=-2"})
                self.assertEqual((whole.status_code, whole.content), (200, content))
                self.assertEqual((end.status_code, end.content), (206, content[-2:]))

    def test_without_recording_consent_nothing_is_saved(self):
        self.client.post(f"{API}/me/consents/recording_ai/withdraw")
        before = self.snapshot()
        with patch("practice.recordings.save_temp") as save:
            self.assertCode(self.submit(), 403, "RECORDING_CONSENT_REQUIRED")
        save.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_login_terms_and_csrf(self):
        attempt_id = self.add_queued()
        self.evaluate(attempt_id, "failed")
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        before = self.snapshot()
        self.assertCode(self.submit(strict), 403, "CSRF_FAILED")
        self.assertCode(self.retry(attempt_id, {"runNo": 1}, strict), 403, "CSRF_FAILED")
        guest = Client()
        for response in [self.submit(guest), self.retry(attempt_id, {"runNo": 1}, guest), guest.get(f"{LIST}/{attempt_id}")]:
            self.assertCode(response, 401, "AUTH_REQUIRED")
        add_version("terms", "test-v2")
        for response in [self.submit(), self.retry(attempt_id, {"runNo": 1}), self.client.get(f"{LIST}/{attempt_id}")]:
            self.assertCode(response, 403, "CONSENT_REQUIRED", {"kinds": ["terms"]})
        self.assertEqual(self.snapshot(), before)

    def test_csrf_token_in_the_header_is_enough(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        strict.get("/api/v1/auth/csrf")
        data = {"audio": upload(), "motionId": "reformer-001", "level": "beginner", "saveOriginal": "true", "requestKey": "a"}
        response = strict.post(LIST, data, headers={"X-CSRFToken": strict.cookies["csrftoken"].value})
        self.assertEqual(response.status_code, 202)

    def test_submit_takes_a_form_and_the_rest_take_json(self):
        response = self.client.post(LIST, {"level": "beginner"}, content_type="application/json")
        self.assertCode(response, 415, "UNSUPPORTED_MEDIA_TYPE")
        attempt_id = self.add_queued()
        self.assertCode(self.client.post(f"{LIST}/{attempt_id}/retry", {"runNo": "1"}), 415, "UNSUPPORTED_MEDIA_TYPE")
        # 다른 API는 그대로 JSON만 받는다.
        self.assertCode(self.client.patch(f"{API}/me/settings", b"x", content_type="multipart/form-data; boundary=a"), 415, "UNSUPPORTED_MEDIA_TYPE")
        response = self.client.patch(f"{API}/me/settings", {"language": "ko"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)


class ClosedTests(ApiTestCase):
    """로컬 테스트 DB의 테스트 회원이 아니면 API도 명령도 쓸 수 없다."""

    def requests(self, client, attempt_id):
        yield "제출", self.submit(client, requestKey="new")
        yield "조회", client.get(f"{LIST}/{attempt_id}")
        yield "조회(HEAD)", client.head(f"{LIST}/{attempt_id}")
        yield "다시 분석", self.retry(attempt_id, {"runNo": 1}, client)

    def assertClosed(self, client, attempt_id):
        before = self.snapshot()
        for name, response in self.requests(client, attempt_id):
            with self.subTest(name):
                self.assertEqual(response.status_code, 404)
                if name != "조회(HEAD)":
                    self.assertCode(response, 404, "NOT_FOUND")
        self.assertEqual(self.snapshot(), before)

    def test_only_on_the_local_test_db(self):
        attempt_id = self.add_queued()
        name = connection.settings_dict["NAME"]
        for label, change in {
            "운영": override_settings(DEBUG=False),
            "테스트 DB를 적지 않음": override_settings(TEST_DATA_DB=""),
            "다른 DB를 적음": override_settings(TEST_DATA_DB=name + "x"),
            "다른 컴퓨터의 DB": patch.dict(connection.settings_dict, HOST="db.example.com"),
        }.items():
            with self.subTest(label), change:
                self.assertClosed(self.client, attempt_id)
                self.assertClosed(Client(), attempt_id)
                with self.assertRaises(CommandError):
                    self.evaluate(attempt_id)
                # 원래 있던 목록은 그대로 열려 있다.
                self.assertEqual(self.client.get(LIST).status_code, 200)
        self.assertEqual(Attempt.objects.get().status, "queued")

    def test_only_test_members(self):
        real = self.add_member_like("UP-1001", "Test One")
        fake_name = self.add_member_like("UP-TEST-002", "Real Person")
        for user in [real, fake_name]:
            attempt = self.add_attempt(user=user, status="queued")
            client = Client()
            client.force_login(user)
            with self.subTest(user.username):
                self.assertClosed(client, attempt.pk)
                before = self.snapshot()
                with self.assertRaises(CommandError):
                    self.evaluate(attempt.pk)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(client.get(LIST).json()["total"], 1)

    def add_member_like(self, username, first_name):
        user = User.objects.create_user(username, member_type="student", first_name=first_name)
        consents.save_consents(user, "en", {kind: "test-v1" for kind in consents.Kind.values})
        return user

    def test_real_attempts_look_like_missing_ones(self):
        """실제 회원의 연습 번호를 넣어도 없는 번호와 답이 같다."""
        attempt = self.add_attempt(user=self.add_member_like("UP-1001", ""), status="queued")
        messages = set()
        for attempt_id in [attempt.pk, uuid.uuid4()]:
            with self.assertRaises(CommandError) as caught:
                self.evaluate(attempt_id)
            messages.add(str(caught.exception))
        self.assertEqual(len(messages), 1)

    def test_another_test_member(self):
        attempt_id = self.add_queued()
        other = Client()
        other.force_login(self.add_member_like("UP-TEST-002", "Test Two"))
        self.assertCode(other.get(f"{LIST}/{attempt_id}"), 404, "NOT_FOUND")
        self.assertCode(self.retry(attempt_id, {"runNo": 1}, other), 404, "NOT_FOUND")

    def test_member_changed_while_waiting(self):
        """제출을 처리하는 동안 테스트 회원이 아니게 되면 저장하지 않는다."""
        real = self.add_queued()
        self.evaluate(real, "failed")

        def change(*args):
            User.objects.filter(pk=self.user.pk).update(first_name="Real Person")
            return self.user

        for send in [lambda: self.submit(requestKey="new"), lambda: self.retry(real, {"runNo": 1})]:
            User.objects.filter(pk=self.user.pk).update(first_name="Test One")
            with patch("accounts.auth.lock_user", change):
                self.assertCode(send(), 404, "NOT_FOUND")
        self.assertEqual((Attempt.objects.count(), Attempt.objects.get().run_no), (1, 1))
        self.assertEqual(len(self.files()), 1)

    def use_real_consent(self):
        """테스트용이 아닌 문구에 새로 동의했다."""
        self.agree_to_new("recording_ai", "v2")

    def use_other_storage(self):
        change = override_settings(RECORDING_STORAGE="s3")
        change.enable()
        self.addCleanup(change.disable)

    def assertNothingSaved(self, change, retrying):
        """요청을 받을 때는 맞았던 조건이 저장하기 직전에 달라지면 연습도 파일도 남지 않는다."""
        failed = self.add_queued()
        self.evaluate(failed, "failed")
        before = list(Attempt.objects.values()), list(Recording.objects.values()), self.files()
        lock_user, files, changed = auth.lock_user, storage.get(), []

        def lock(user):
            changed.append(change())
            return lock_user(user)

        # 저장소가 열려 있어도(예: 나중에 S3를 연결해도) local이 아니면 막혀야 한다.
        with patch("accounts.auth.lock_user", lock), patch("practice.storage.get", return_value=files):
            response = self.retry(failed, {"runNo": 1}) if retrying else self.submit(requestKey="new")
        self.assertCode(response, 404, "NOT_FOUND")
        self.assertEqual(len(changed), 1)
        self.assertEqual((list(Attempt.objects.values()), list(Recording.objects.values()), self.files()), before)

    def test_consent_changed_while_submitting(self):
        self.assertNothingSaved(self.use_real_consent, retrying=False)

    def test_consent_changed_while_retrying(self):
        self.assertNothingSaved(self.use_real_consent, retrying=True)

    def test_storage_changed_while_submitting(self):
        self.assertNothingSaved(self.use_other_storage, retrying=False)

    def test_storage_changed_while_retrying(self):
        self.assertNothingSaved(self.use_other_storage, retrying=True)

    def assertAnswerAgainIsClosed(self, change, status, code, during):
        """같은 번호로 다시 온 제출. during이면 비교하는 동안, 아니면 요청이 오기 전에 조건이 달라진다."""
        self.add_queued()
        real, before = recordings.digest, self.snapshot_rows()

        def digest(*args):
            change()
            return real(*args)

        for audio in [upload(), other_audio()]:  # 같은지 다른지도 알려 주지 않는다.
            with patch("practice.recordings.digest", digest if during else real):
                if not during:
                    change()
                self.assertCode(self.submit(audio=audio), status, code)
        self.assertEqual(self.snapshot_rows(), before)

    def snapshot_rows(self):
        return list(Attempt.objects.values()), list(Recording.objects.values())

    def change_member(self):
        User.objects.filter(pk=self.user.pk).update(first_name="Real Person")

    def change_attempt_consent(self):
        """연습에 적용된 동의가 테스트용 문구가 아니다."""
        if not ConsentRecord.objects.filter(user=self.user, consent_version__version="v2").exists():
            self.use_real_consent()
        Attempt.objects.update(
            processing_consent_record=ConsentRecord.objects.get(user=self.user, consent_version__version="v2")
        )

    def use_production(self):
        change = override_settings(DEBUG=False)
        change.enable()
        self.addCleanup(change.disable)

    def test_same_key_from_a_changed_member(self):
        for during in [False, True]:
            with self.subTest(during=during):
                User.objects.filter(pk=self.user.pk).update(first_name="Test One")
                self.assertAnswerAgainIsClosed(self.change_member, 404, "NOT_FOUND", during)

    def test_same_key_outside_the_local_storage(self):
        self.assertAnswerAgainIsClosed(self.use_other_storage, 503, "TEMPORARILY_UNAVAILABLE", False)

    def test_same_key_when_the_storage_changes(self):
        self.assertAnswerAgainIsClosed(self.use_other_storage, 503, "TEMPORARILY_UNAVAILABLE", True)

    def test_same_key_in_production(self):
        self.assertAnswerAgainIsClosed(self.use_production, 404, "NOT_FOUND", False)

    def test_same_key_when_the_environment_changes(self):
        def change():
            settings.TEST_DATA_DB = ""

        with override_settings():
            self.assertAnswerAgainIsClosed(change, 404, "NOT_FOUND", True)

    def test_same_key_after_logging_out(self):
        self.assertAnswerAgainIsClosed(lambda: self.client.session.flush(), 401, "AUTH_REQUIRED", False)

    def test_same_key_when_logged_out_while_comparing(self):
        self.assertAnswerAgainIsClosed(lambda: self.client.session.flush(), 401, "AUTH_REQUIRED", True)

    def test_same_key_with_a_real_consent(self):
        attempt_id = self.add_queued()
        for during in [False, True]:
            with self.subTest(during=during):
                test_consent = ConsentRecord.objects.get(
                    user=self.user, consent_version__kind="recording_ai", consent_version__version="test-v1"
                )
                Attempt.objects.filter(pk=attempt_id).update(processing_consent_record=test_consent)
                real = recordings.digest

                def digest(*args):
                    self.change_attempt_consent()
                    return real(*args)

                if not during:
                    self.change_attempt_consent()
                with patch("practice.recordings.digest", digest if during else real):
                    self.assertCode(self.submit(), 404, "NOT_FOUND")

    def test_submit_checks_before_keeping_the_file(self):
        """테스트용 동의나 저장소가 아니면 녹음을 임시로도 저장하지 않는다."""
        for change, status in [(self.use_real_consent, 404), (self.use_other_storage, 503)]:
            change()
            with patch("practice.recordings.save_temp") as save:
                self.assertEqual(self.submit().status_code, status)
            save.assert_not_called()

    def test_command_checks_again_before_saving_the_result(self):
        """평가를 시작한 뒤에 조건이 달라지면 결과를 저장하지 않는다."""
        def change_member():
            User.objects.filter(pk=self.user.pk).update(first_name="Real Person")

        for number, change in enumerate([change_member, self.use_other_storage]):
            User.objects.filter(pk=self.user.pk).update(first_name="Test One")
            attempt_id = self.add_queued(requestKey=f"key-{number}")
            real = attempts.start

            def start(*args):
                started = real(*args)
                change()
                return started

            with self.subTest(number), patch("practice.attempts.start", start):
                with self.assertRaises(CommandError):
                    self.evaluate(attempt_id)
                self.assertEqual(Attempt.objects.get(pk=attempt_id).status, "processing")
        self.assertFalse(EvaluationResult.objects.exists())

    def test_command_needs_the_current_run(self):
        """예전 실행의 명령은 다시 분석한 새 실행을 바꾸지 않는다."""
        attempt_id = self.add_queued()
        with self.assertRaisesMessage(CommandError, "--run-no"):
            call_command("run_test_evaluation", attempt_id)
        self.evaluate(attempt_id, "failed", run_no=1)
        self.retry(attempt_id, {"runNo": 1})
        before = self.snapshot()
        for run_no in [1, 0, -1, 3]:
            for result in ["completed", "deferred", "failed"]:
                with self.subTest(run_no, result=result), self.assertRaisesMessage(CommandError, "지금 번호: 2"):
                    self.evaluate(attempt_id, result, run_no=run_no)
        self.assertEqual(self.snapshot(), before)
        self.evaluate(attempt_id, run_no=2)
        self.assertEqual(EvaluationResult.objects.get().run_no, 2)

    def test_command_loses_to_a_new_run(self):
        """평가하는 사이에 시간이 지나 다시 분석됐으면 예전 결과를 버린다."""
        attempt_id = self.add_queued()
        real = attempts.start

        def start(*args):
            started = real(*args)
            Attempt.objects.update(processing_started_at=timezone.now() - rubric.MAX_RUN - HOUR)
            attempts.fail_late()
            self.assertEqual(self.retry(attempt_id, {"runNo": 1}).status_code, 202)
            return started

        with patch("practice.attempts.start", start), self.assertRaisesMessage(CommandError, "저장하지 않았습니다"):
            self.evaluate(attempt_id)
        attempt = Attempt.objects.get()
        self.assertEqual((attempt.status, attempt.run_no, attempt.failure_reason), ("queued", 2, ""))
        self.assertFalse(EvaluationResult.objects.exists())

    def test_command_changes_one_attempt(self):
        first, second = self.add_queued(), self.add_queued(requestKey="key-2")
        self.evaluate(first)
        self.assertEqual(Attempt.objects.get(pk=second).status, "queued")
        third = self.add_queued(requestKey="key-3")
        self.agree_to_new("recording_ai", "v2")  # 승인된 문구라고 가정한다.
        Attempt.objects.filter(pk=third).update(
            processing_consent_record=ConsentRecord.objects.get(user=self.user, consent_version__version="v2")
        )
        before = self.snapshot()
        with self.assertRaisesMessage(CommandError, "completed"):
            self.evaluate(first)
        with self.assertRaises(CommandError):
            call_command("run_test_evaluation")
        with self.assertRaisesMessage(CommandError, "테스트용 동의 문구"):
            self.evaluate(third)
        self.assertEqual(self.snapshot(), before)


@override_settings(RECORDING_STORAGE="local", DEBUG=True)
class RaceApiTests(TransactionTestCase):
    """여러 요청이 정말 동시에 온 경우. 실제 주소와 명령으로 확인한다."""

    together = test_attempts.RaceTests.together
    new_client = test_attempts.RaceTests.new_client
    submit, retry = ApiTestCase.submit, ApiTestCase.retry

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        change = override_settings(RECORDING_DIR=folder.name, TEST_DATA_DB=connection.settings_dict["NAME"])
        change.enable()
        self.addCleanup(change.disable)
        for kind in consents.Kind.values:
            add_version(kind, "test-v1", content_en="[TEST ONLY] Sample")
        self.user = User.objects.create_user("UP-TEST-001", member_type="student", first_name="Test One")
        self.agree()
        self.client.force_login(self.user)

    def agree(self):
        consents.save_consents(self.user, "en", {kind: "test-v1" for kind in consents.Kind.values})

    def evaluate(self, attempt_id, result="completed", run_no=None):
        try:
            call_evaluation(attempt_id, result, run_no)
            return True
        except CommandError:
            return False

    def test_submitting_together(self):
        jobs = [lambda client=self.new_client(): self.submit(client).json()["attemptId"] for _ in range(4)]
        self.assertEqual(len(set(self.together(*jobs))), 1)
        self.assertEqual((Attempt.objects.count(), len(storage.get().find_old("saving", timezone.now()))), (1, 1))

    def test_different_recordings_together(self):
        """같은 번호로 다른 녹음이 동시에 오면 하나만 저장하고 나머지는 409로 거절한다."""
        for number in range(5):
            audios = [upload(), other_audio(), upload(), other_audio()]
            jobs = [
                lambda client=self.new_client(), audio=audio: self.submit(client, audio=audio, requestKey=f"key-{number}").status_code
                for audio in audios
            ]
            codes = self.together(*jobs)
            self.assertIn(codes, [[202, 409, 202, 409], [409, 202, 409, 202]])
        self.assertEqual((Attempt.objects.count(), len(storage.get().find_old("saving", timezone.now()))), (5, 5))

    def test_old_command_and_retry_together(self):
        """예전 실행의 명령과 다시 분석이 겹쳐도 새 실행은 기다리는 상태로 남는다."""
        for number in range(5):
            attempt_id = self.submit(requestKey=f"key-{number}").json()["attemptId"]
            self.evaluate(attempt_id, "failed")
            client = self.new_client()
            done = self.together(
                lambda pk=attempt_id, client=client: self.retry(pk, {"runNo": 1}, client).status_code,
                lambda pk=attempt_id: self.evaluate(pk, "completed", run_no=1),
            )
            self.assertEqual(done, [202, False])
            attempt = Attempt.objects.get(pk=attempt_id)
            self.assertEqual((attempt.run_no, attempt.status), (2, "queued"))
        self.assertFalse(EvaluationResult.objects.exists())

    def test_evaluating_together(self):
        attempt_id = self.submit().json()["attemptId"]
        done = self.together(*[lambda: self.evaluate(attempt_id) for _ in range(4)])
        self.assertEqual(sorted(done), [False, False, False, True])
        self.assertEqual(EvaluationResult.objects.get().overall_score, 87)

    def test_retrying_together(self):
        attempt_id = self.submit().json()["attemptId"]
        self.evaluate(attempt_id, "failed")
        jobs = [lambda client=self.new_client(): self.retry(attempt_id, {"runNo": 1}, client).status_code for _ in range(4)]
        self.assertEqual(self.together(*jobs), [202] * 4)
        attempt = Attempt.objects.get()
        self.assertEqual((attempt.run_no, attempt.retry_count, attempt.status), (2, 1, "queued"))

    def test_withdrawing_while_evaluating(self):
        """먼저 끝난 결과는 남고, 철회가 먼저면 점수가 저장되지 않는다. 어중간한 상태는 없다."""
        for number in range(5):
            attempt_id = self.submit(requestKey=f"key-{number}").json()["attemptId"]
            client = self.new_client()
            withdrawn, _ = self.together(
                lambda client=client: client.post(f"{API}/me/consents/recording_ai/withdraw").status_code,
                lambda pk=attempt_id: self.evaluate(pk),
            )
            self.assertEqual(withdrawn, 200)
            attempt = Attempt.objects.get(pk=attempt_id)
            saved = EvaluationResult.objects.filter(attempt=attempt).exists()
            self.assertIn(
                (attempt.status, attempt.failure_reason, saved),
                [("completed", "", True), ("failed", "consent_withdrawn", False)],
            )
            self.agree()
