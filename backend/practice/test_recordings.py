import io
import os
import secrets
import tempfile
import time
import wave
from datetime import timedelta
from io import StringIO
from itertools import product
from pathlib import Path
from unittest.mock import Mock, patch

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import OperationalError, connection
from django.test import override_settings
from django.utils import timezone

from accounts import consents
from accounts.models import DeletionRequest, User
from accounts.test_consents import add_version
from config.api import ApiError
from practice import audio, recordings, storage
from practice.models import Attempt, Recording
from practice.tests import API, PracticeTestCase

HOUR = timedelta(hours=1)


def make_wav(seconds=1.0, rate=16_000, channels=1, width=2):
    """소리가 없는 합성 녹음"""
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setparams((channels, width, rate, 0, "NONE", ""))
        sound.writeframes(bytes(round(seconds * rate) * channels * width))
    return file.getvalue()


def upload(content=None, name="voice.wav"):
    return SimpleUploadedFile(name, make_wav() if content is None else content, "audio/wav")


def save_temp(file):
    return recordings.save_temp(file, save_original=False)


@override_settings(RECORDING_STORAGE="local", DEBUG=True)
class RecordingTestCase(PracticeTestCase):
    """내 컴퓨터의 저장소로 확인한다. 같은 확인을 S3로 다시 하는 것은 test_s3.py에 있다."""

    storage_class = storage.LocalStorage

    def setUp(self):
        super().setUp()
        self.start_clean()
        # 여기서는 진짜 시각을 쓴다.
        self.set_now(timezone.now())

    def start_clean(self):
        """새 폴더와 빈 녹음 기록으로 시작한다. 앞의 확인이 실패해도 다음 확인에 영향을 주지 않는다."""
        Recording.objects.all().delete()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        change = override_settings(
            RECORDING_DIR=self.root, TEST_DATA_DB=connection.settings_dict["NAME"]
        )
        change.enable()
        self.addCleanup(change.disable)
        self.folder = Path(storage.get().location)

    def files(self):
        return sorted(path.relative_to(self.folder).as_posix() for path in self.folder.rglob("*") if path.is_file())

    def read_file(self, key):
        return (self.folder / key).read_bytes()

    def make_old(self, key, hours=24):
        at = time.time() - hours * 3600 - 1
        os.utime(self.folder / key, (at, at))

    def add_recording(self, status="completed", save=True, user=None, **changes):
        key, milliseconds = recordings.save_temp(upload(), save_original=save)
        attempt = self.add_attempt(
            timezone.now(), 80 if status == "completed" else None, user, status=status, save_original=save
        )
        return Recording.objects.create(
            attempt=attempt, **{"s3_key": key, "duration_ms": milliseconds, **changes}
        )

    def settle(self, recording):
        recordings.settle(recording.attempt_id)
        recording.refresh_from_db()

    def assertApiError(self, status, code, job, *args):
        with self.assertRaises(ApiError) as caught:
            job(*args)
        self.assertEqual((caught.exception.status_code, caught.exception.code), (status, code))

    def assertKept(self, recording):
        name = recording.s3_key.partition("/")[2]
        self.assertEqual(
            (recording.kind, recording.s3_key, recording.cleanup_key, recording.deleted_at, recording.expires_at),
            ("original", f"original/{name}", "", None, None),
        )
        self.assertEqual(self.files(), [f"original/{name}"])

    def assertDeleted(self, recording):
        self.assertIsNotNone(recording.deleted_at)
        self.assertEqual(self.files(), [])


class AudioTests(RecordingTestCase):
    def test_length_is_read_from_the_file(self):
        for seconds, expected in [(1, 1000), (0.0001, 1), (60.0001, 60_001), (119.9999, 120_000), (120, 120_000)]:
            with self.subTest(seconds):
                self.assertEqual(audio.check(upload(make_wav(seconds))), ("wav", expected))
        self.assertEqual(audio.check(upload(make_wav(2), "x.mp3")), ("wav", 2000))
        self.assertApiError(422, "AUDIO_TOO_LONG", audio.check, upload(make_wav(120.0001)))

    def test_only_16khz_mono_16bit(self):
        for options in [
            {"rate": 8000}, {"rate": 15_999}, {"rate": 44_100}, {"rate": 48_000}, {"channels": 2},
            {"width": 1}, {"width": 3}, {"rate": 48_000, "channels": 2},
        ]:  # fmt: skip
            with self.subTest(options):
                self.assertApiError(422, "INVALID_AUDIO", save_temp, upload(make_wav(**options)))
        self.assertEqual(self.files(), [])

    def test_old_recordings_still_play(self):
        """형식을 정하기 전에 저장한 녹음은 다시 확인하지 않는다. 옮기고 재생할 수 있다."""
        for name, content in [("kept", make_wav(rate=8000)), ("moving", make_wav(rate=48_000, channels=2))]:
            kind = "original" if name == "kept" else "temp"
            key = f"{kind}/{name}.wav"
            recordings.get_files().save(key, ContentFile(content))
            recording = self.add_recording(kind=kind, s3_key=key)
            self.settle(recording)
            with self.subTest(name):
                url = recordings.get_play_url(self.user, recording.attempt_id)["url"]
                sound = self.client.get(url)
                self.assertEqual((sound.status_code, sound.content), (200, content))

    def test_what_is_not_audio(self):
        good = make_wav()
        for name, content in {
            "빈 파일": b"",
            "글자": b"hello",
            "중간에 끊김": good[:-10],
            "뒤에 더 붙임": good + bytes(100),
            "소리가 없음": make_wav(0),
            "머리말만": good[:12],
            "초당 0번": good[:24] + bytes(4) + good[28:],
            "압축 형식": good[:20] + b"\x55\x00" + good[22:],
            "길이를 길게 적음": good[:40] + b"\xff\xff\xff\x00" + good[44:],
            "webm": b"\x1a\x45\xdf\xa3" + bytes(100),
        }.items():
            with self.subTest(name):
                self.assertApiError(422, "INVALID_AUDIO", save_temp, upload(content))
        self.assertEqual(self.files(), [])

    def test_length_in_the_header_is_not_trusted(self):
        """90초 분량인데 머리말에는 1초라고 적은 파일"""
        content = bytearray(make_wav(90))
        content[40:44] = make_wav(1)[40:44]
        content[4:8] = make_wav(1)[4:8]
        self.assertApiError(422, "INVALID_AUDIO", audio.check, upload(bytes(content)))

    def test_too_large(self):
        self.assertEqual(audio.MAX_BYTES, 12_582_912)  # 12MiB. 12MB(12,000,000)가 아니다.
        # 크기 제한 바로 앞뒤. 12MB를 조금 넘는 파일은 크기가 아니라 길이 때문에 거절한다.
        header = len(make_wav(0))
        for size, status, code in [
            (12_000_002, 422, "AUDIO_TOO_LONG"),
            (12_582_912, 422, "AUDIO_TOO_LONG"),
            (12_582_914, 413, "FILE_TOO_LARGE"),
        ]:
            with self.subTest(size):
                content = make_wav((size - header) / 32_000)
                self.assertEqual(len(content), size)
                self.assertApiError(status, code, audio.check, upload(content))
        self.assertEqual(len(make_wav(120)), 3_840_044)
        with patch("practice.audio.MAX_BYTES", len(make_wav())):
            audio.check(upload())
            self.assertApiError(413, "FILE_TOO_LARGE", audio.check, upload(make_wav(1.1)))


class SaveTests(RecordingTestCase):
    def test_name_says_nothing_about_the_member(self):
        key, milliseconds = recordings.save_temp(upload(name="../../UP-TEST-001.wav"), save_original=False)
        self.assertRegex(key, r"\Atemp/[0-9a-f]{32}\.wav\Z")
        self.assertEqual((self.files(), milliseconds), ([key], 1000))
        self.assertEqual(self.read_file(key), make_wav())
        self.assertNotEqual(recordings.save_temp(upload(), save_original=False)[0], key)

    def test_not_set_up(self):
        for case in [{"RECORDING_STORAGE": ""}, {"DEBUG": False}]:
            with self.subTest(case), override_settings(**case):
                self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", save_temp, upload())
        self.assertEqual(self.files(), [])

    def test_database_down_after_saving(self):
        """DB에 저장됐는지 알 수 없으면 파일을 지우지 않는다. 연결되지 않은 파일은 하루 뒤에 정리된다."""
        with (
            patch.object(Recording.objects, "filter", side_effect=OperationalError),
            self.assertRaises(OperationalError),
            recordings.hold(upload(), save_original=True),
        ):
            pass
        [key] = self.files()
        self.assertEqual(recordings.find_orphans(timezone.now() + HOUR), [key])

    def test_half_saved_file_is_deleted(self):
        real = self.storage_class.save

        def fail(files, name, content):
            real(files, name, ContentFile(content.read()[:10]))
            raise OSError("disk full")

        with patch.object(self.storage_class, "save", fail), self.assertRaisesMessage(OSError, "disk full"):
            recordings.save_temp(upload(), save_original=False)
        self.assertEqual(self.files(), [])

    def test_failing_to_delete_does_not_hide_the_first_error(self):
        with (
            patch.object(self.storage_class, "save", side_effect=OSError("disk full")),
            patch.object(self.storage_class, "delete", side_effect=OSError("SECRET temp/abc")),
            self.assertLogs("practice.recordings") as logs,
            self.assertRaisesMessage(OSError, "disk full"),
        ):
            recordings.save_temp(upload(), save_original=False)
        self.assertNotIn("SECRET", str(logs.output))

    def test_file_being_written_is_not_seen(self):
        """쓰는 도중에 실패하면 예전 파일이 그대로 남고, 쓰다 만 파일은 남지 않는다."""
        files = storage.get()
        files.save("original/a.wav", upload(b"old"))

        class Broken(ContentFile):
            def chunks(self, chunk_size=None):
                yield b"new"
                with files.open("original/a.wav") as file:
                    seen.append(file.read())
                raise OSError

        seen = []
        with self.assertRaises(OSError):
            files.save("original/a.wav", Broken(b""))
        self.assertEqual((seen, self.files()), ([b"old"], ["original/a.wav"]))
        self.assertEqual(self.read_file("original/a.wav"), b"old")

    def test_windows_waits_until_another_worker_closes_the_file(self):
        job = Mock(side_effect=[PermissionError, PermissionError, "done"])
        with patch("practice.storage.os") as system, patch("practice.storage.time.sleep"):
            system.name = "nt"
            self.assertEqual(storage.wait_for_file(job, "a"), "done")
            job = Mock(side_effect=PermissionError)
            with self.assertRaises(PermissionError):  # 끝없이 기다리지 않는다.
                storage.wait_for_file(job)
            system.name = "posix"
            job = Mock(side_effect=PermissionError)
            with self.assertRaises(PermissionError):
                storage.wait_for_file(job)
            job.assert_called_once()

    def test_names_outside_the_folder(self):
        for name in ["../secret.wav", "/etc/passwd", "temp/../../secret.wav"]:
            with self.subTest(name), self.assertRaises(Exception):
                storage.get().save(name, upload())


class SettleTests(RecordingTestCase):
    def test_saved_recording_is_moved_once(self):
        recording = self.add_recording(expires_at=timezone.now() - HOUR)  # 다시 분석해서 완료됨
        self.settle(recording)
        self.assertKept(recording)
        with patch.object(self.storage_class, "save", side_effect=AssertionError):
            self.settle(recording)
        self.assertKept(recording)

    def test_feedback_only_is_deleted(self):
        recording = self.add_recording(save=False)
        self.settle(recording)
        self.assertDeleted(recording)
        deleted_at = recording.deleted_at
        self.settle(recording)
        self.assertEqual(recording.deleted_at, deleted_at)

    def test_already_missing_file_counts_as_deleted(self):
        recording = self.add_recording(save=False)
        storage.get().delete(recording.s3_key)
        self.settle(recording)
        self.assertDeleted(recording)

    def test_missing_file_is_never_marked_as_kept(self):
        """보관할 녹음이 사라졌으면 재생할 수 있다고 표시하지 않고, 정리할 때마다 실패로 알린다."""
        recording = self.add_recording()
        storage.get().delete(recording.s3_key)
        for _ in range(2):
            with self.assertRaises(FileNotFoundError):
                self.settle(recording)
            recording.refresh_from_db()
            self.assertEqual((recording.kind, recording.deleted_at, self.files()), ("temp", None, []))
            self.assertIn(recording.attempt_id, recordings.find_unsettled(timezone.now()))

    def test_waiting_recordings_are_not_touched(self):
        for status in ["queued", "processing"]:
            recording = self.add_recording(status, expires_at=timezone.now() - HOUR)
            self.settle(recording)
            self.assertIsNone(recording.deleted_at)
        self.assertEqual(len(self.files()), 2)

    def test_failed_recordings_stay_for_24_hours_whatever_was_chosen(self):
        for status in ["failed", "deferred"]:
            for save in [True, False]:
                with self.subTest(status=status, save=save):
                    self.start_clean()
                    recording = self.add_recording(status, save)
                    now = timezone.now()
                    recordings.keep_for_retry(recording.attempt, now)
                    recordings.keep_for_retry(recording.attempt, now + HOUR)  # 또 실패
                    self.settle(recording)
                    self.assertEqual((recording.expires_at, recording.deleted_at), (now + 24 * HOUR, None))
                    with patch("practice.recordings.timezone.now", return_value=now + 24 * HOUR):
                        self.settle(recording)
                    self.assertDeleted(recording)
                    self.assertEqual(recording.kind, "temp")

    def test_stops_anywhere_and_continues(self):
        """어느 파일 작업에서 실패해도, 재생할 수 없는 채로 남았다가 다시 하면 끝난다."""
        real = {name: getattr(self.storage_class, name) for name in ["save", "open", "delete", "exists"]}
        for save in [True, False]:
            for name in real:
                for nth in range(1, 7):
                    with self.subTest(save=save, name=name, nth=nth):
                        self.start_clean()
                        recording = self.add_recording(save=save)
                        calls = []

                        def flaky(files, *args, _name=name, _nth=nth, _calls=calls, **kwargs):
                            _calls.append(1)
                            if len(_calls) == _nth:
                                raise OSError
                            return real[_name](files, *args, **kwargs)

                        with patch.object(self.storage_class, name, flaky):
                            try:
                                self.settle(recording)
                            except OSError:
                                recording.refresh_from_db()
                                key = recording.s3_key
                                if recording.deleted_at is None:
                                    self.assertIn(key, self.files())  # DB가 가리키는 파일은 늘 있다.
                                self.assertIn(recording.attempt_id, recordings.find_unsettled(timezone.now()))
                        self.settle(recording)
                        (self.assertKept if save else self.assertDeleted)(recording)
                        self.assertEqual(recordings.find_unsettled(timezone.now()), [])

    def test_unsettled_matches_next_step(self):
        """DB에서 고른 것과 녹음마다 확인한 것이 모든 경우에 같다."""
        now, expected = timezone.now(), set()
        for number, (status, save, kind, expires_at, deleted_at, cleanup_key) in enumerate(
            product(
                Attempt.Status.values,
                [True, False],
                Recording.Kind.values,
                [None, now - HOUR, now, now + HOUR],
                [None, now],
                ["", "temp/old.wav"],
            )
        ):
            score = 80 if status == "completed" else None
            recording = Recording.objects.create(
                attempt=self.add_attempt(now, score, status=status, save_original=save),
                s3_key=f"{kind}/{number}.wav",
                duration_ms=1000,
                kind=kind,
                expires_at=expires_at,
                deleted_at=deleted_at,
                cleanup_key=cleanup_key,
            )
            if cleanup_key or recordings.next_step(recording, now):
                expected.add(recording.attempt_id)
        found = recordings.find_unsettled(now)
        self.assertEqual((len(found), set(found)), (len(expected), expected))
        self.assertTrue(0 < len(found) < Recording.objects.count())

    def test_analysis_starts_after_the_recording_was_chosen(self):
        """지울 녹음으로 고른 뒤에 다시 분석이 시작되면 지우지 않는다."""
        recording = self.add_recording("failed", expires_at=timezone.now() - HOUR)
        for status in ["queued", "processing"]:
            Attempt.objects.update(status="failed")
            [attempt_id] = recordings.find_unsettled(timezone.now())
            Attempt.objects.update(status=status)
            recordings.settle(attempt_id)
            recording.refresh_from_db()
            self.assertEqual((recording.deleted_at, self.files()), (None, [recording.s3_key]))
            self.assertEqual(recordings.find_unsettled(timezone.now()), [])

    def test_broken_copy_is_never_kept(self):
        recording = self.add_recording()
        real = self.storage_class.save

        def cut(files, name, content):
            return real(files, name, ContentFile(content.read()[:-1]))

        with patch.object(self.storage_class, "save", cut), self.assertRaises(OSError):
            self.settle(recording)
        recording.refresh_from_db()
        self.assertEqual((recording.kind, len(self.files())), ("temp", 2))
        self.settle(recording)  # 잘린 복사본을 다시 쓴다.
        self.assertKept(recording)
        self.assertEqual(self.read_file(recording.s3_key), make_wav())

    def copy_while(self, change):
        """복사하는 동안 change()가 일어난 경우"""
        recording = self.add_recording()
        real = self.storage_class.save

        def save(files, name, content):
            result = real(files, name, content)
            change(recording)
            return result

        with patch.object(self.storage_class, "save", save):
            self.settle(recording)
        return recording

    def start_deletion(self, recording=None):
        now = timezone.now()
        DeletionRequest.objects.create(
            user=self.user,
            status="processing",
            requested_at=now - 8 * 24 * HOUR,
            scheduled_at=now - 24 * HOUR,
            started_at=now,
        )
        User.objects.filter(pk=self.user.pk).update(is_active=False)

    def test_deletion_started_while_copying(self):
        recording = self.copy_while(self.start_deletion)
        self.assertEqual((recording.kind, self.files()), ("temp", [recording.s3_key]))

    def test_deletion_finished_while_copying(self):
        """다른 작업이 옮긴 원본까지 탈퇴 삭제로 지워졌으면, 늦게 만든 복사본도 남기지 않는다."""
        real, done = self.storage_class.save, []

        def save(files, name, content):
            if not done:
                done.append(1)
                recordings.settle(recording.attempt_id)
                recording.refresh_from_db()
                self.start_deletion()
                files.delete(recording.s3_key)
                Recording.objects.update(deleted_at=timezone.now())
            return real(files, name, content)

        recording = self.add_recording()
        with patch.object(self.storage_class, "save", save):
            self.settle(recording)
        self.assertEqual(self.files(), [])

    def test_deletion_started_before_copying(self):
        recording = self.add_recording()
        self.start_deletion()
        with patch.object(self.storage_class, "save", side_effect=AssertionError):
            self.settle(recording)
        self.assertEqual((recording.kind, self.files()), ("temp", [recording.s3_key]))

    def test_requested_deletion_does_not_stop_it(self):
        """접수만 한 회원의 이미 제출한 연습은 끝까지 처리한다."""
        now = timezone.now()
        DeletionRequest.objects.create(user=self.user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT)
        recording = self.add_recording()
        self.settle(recording)
        self.assertKept(recording)

    def test_moved_by_another_worker_while_copying(self):
        def other(recording):
            if not getattr(self, "done", False):
                self.done = True
                recordings.settle(recording.attempt_id)

        self.assertKept(self.copy_while(other))

    def test_moved_by_another_worker_after_copying(self):
        """복사본을 확인하고 DB를 바꾸기 직전에 다른 작업이 끝낸 경우. 보관한 파일을 지우지 않는다."""
        recording = self.add_recording()
        real, calls = recordings.digest, []

        def digest(files, key):
            result = real(files, key)
            calls.append(key)
            if len(calls) == 2:
                recordings.settle(recording.attempt_id)
            return result

        with patch("practice.recordings.digest", digest):
            self.settle(recording)
        self.assertKept(recording)


class CommandTests(RecordingTestCase):
    def run_command(self, *args):
        out, err = StringIO(), StringIO()
        try:
            call_command("clear_recordings", *args, stdout=out, stderr=err)
        except CommandError as error:
            return f"{error}", err.getvalue()
        return out.getvalue(), err.getvalue()

    def add_orphan(self, folder="temp", hours=24):
        key = f"{folder}/{secrets.token_hex(16)}.wav"
        storage.get().save(key, upload())
        self.make_old(key, hours)
        return key

    def test_only_counts_without_delete(self):
        self.add_recording(save=False)
        self.add_orphan()
        before = self.files()
        self.assertIn("정리할 녹음 1개, 연결되지 않은 임시 파일 1개", self.run_command()[0])
        self.assertEqual(self.files(), before)
        self.assertIsNone(Recording.objects.get().deleted_at)

    def test_cleans_only_what_should_go(self):
        kept = self.add_recording()
        self.settle(kept)
        waiting = self.add_recording("processing", expires_at=timezone.now() - HOUR)
        failed = self.add_recording("failed", expires_at=timezone.now() + HOUR)
        for recording in [kept, waiting, failed]:
            self.make_old(recording.s3_key, 1000)
        self.add_recording(save=False)
        self.add_recording("failed", expires_at=timezone.now() - HOUR)
        young = self.add_orphan(hours=23)
        self.add_orphan()
        self.add_orphan("saving")
        self.add_orphan("original")
        self.assertRegex(self.run_command()[0], "정리할 녹음 2개, 연결되지 않은 임시 파일 2개\n연결되지 않은 보관 파일 1개")
        self.run_command("--delete")
        left = sorted([kept.s3_key, waiting.s3_key, failed.s3_key, young])
        self.assertEqual(self.files(), left)
        self.assertIn("0개, 연결되지 않은 임시 파일 0개", self.run_command("--delete")[0])
        self.assertEqual(self.files(), left)

    def test_copy_being_moved_is_not_an_orphan(self):
        recording = self.add_recording()
        with patch.object(recordings.transaction, "atomic", side_effect=OSError), self.assertRaises(OSError):
            recordings.settle(recording.attempt_id)
        for key in self.files():
            self.make_old(key)
        self.assertEqual(len(self.files()), 2)
        self.assertEqual(recordings.find_orphans(timezone.now()), [])

    def test_one_failure_does_not_stop_the_rest(self):
        first, second = self.add_recording(save=False), self.add_recording(save=False)
        real = self.storage_class.delete

        def fail(files, name):
            if name == first.s3_key:
                raise OSError(f"SECRET {name}")
            real(files, name)

        with patch.object(self.storage_class, "delete", fail):
            message, errors = self.run_command("--delete")
        self.assertIn("1개를 정리하지 못했습니다", message)
        self.assertNotIn("SECRET", message + errors)
        second.refresh_from_db()
        self.assertIsNotNone(second.deleted_at)
        self.assertIn("모두 정리했습니다", self.run_command("--delete")[0])
        self.assertEqual(self.files(), [])

    def test_counts_overdue_files_without_changing_anything(self):
        """서버의 상태 확인용. DB나 버킷에 문제가 있어 정리가 멈췄을 때도 세야 한다."""
        stuck = self.add_recording("processing")
        self.make_old(stuck.s3_key, 49)
        for folder, hours in [("temp", 49), ("saving", 49), ("temp", 47), ("original", 1000)]:
            self.add_orphan(folder, hours)
        before = self.files()
        with (
            override_settings(TEST_DATA_DB=""),
            patch.object(self.storage_class, "delete", side_effect=AssertionError),
            patch.object(self.storage_class, "save", side_effect=AssertionError),
        ):
            self.assertEqual(self.run_command("--count-overdue"), ("3\n", ""))
        self.assertEqual(self.files(), before)
        with override_settings(RECORDING_STORAGE=""):
            self.assertEqual(self.run_command("--count-overdue")[0], "0\n")

    def test_refuses_production_and_missing_storage(self):
        self.add_recording(save=False)
        with override_settings(DEBUG=False):
            self.assertIn("녹음 저장소가 없습니다", self.run_command("--delete")[0])
            self.assertIn("녹음 저장소가 없습니다", self.run_command()[0])
        with override_settings(RECORDING_STORAGE=""):
            self.assertIn("녹음 저장소가 없습니다", self.run_command("--delete")[0])
            self.assertIn("정리할 것이 없습니다", self.run_command("--scheduled")[0])
        for option in ["--connect-db", "--disconnect-db"]:
            self.assertIn("S3를 쓸 때만", self.run_command(option)[0])
        self.assertEqual(len(self.files()), 1)

    def test_deletes_only_on_the_allowed_local_test_database(self):
        recording = self.add_recording(save=False)
        self.add_orphan()
        before = self.files()
        with override_settings(TEST_DATA_DB=""):
            self.assertIn("TEST_DATA_DB", self.run_command("--delete")[0])
            self.assertIn("정리할 녹음 1개", self.run_command()[0])  # 개수는 볼 수 있다.
        with override_settings(TEST_DATA_DB="another_db"):
            self.assertIn("TEST_DATA_DB", self.run_command("--delete")[0])
        with patch.dict(connection.settings_dict, HOST="db.example.com"):
            self.assertIn("내 컴퓨터의 DB", self.run_command("--delete")[0])
        recording.refresh_from_db()
        self.assertEqual((self.files(), recording.deleted_at), (before, None))


class SeparateDatabaseTests(CommandTests):
    """DB마다 폴더가 다르다. 위의 정리 테스트도 다른 DB의 녹음이 있는 상태에서 다시 돌린다."""

    def setUp(self):
        super().setUp()
        self.other = self.root / "db-other"
        for name in ["temp/a.wav", "original/b.wav"]:
            self.add_file(self.other / name)
            self.add_file(self.root / name)  # 나누기 전에 저장한 파일
        self.addCleanup(self.check_others)

    def add_file(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(make_wav())
        at = time.time() - 1000 * 3600
        os.utime(path, (at, at))

    def check_others(self):
        for folder in [self.other, self.root]:
            for name in ["temp/a.wav", "original/b.wav"]:
                self.assertEqual((folder / name).read_bytes(), make_wav())

    def test_folder_depends_on_the_database(self):
        mine = storage.get_db_folder()
        self.assertRegex(mine, r"\Adb-[0-9a-f]{16}\Z")
        self.assertEqual(storage.get_db_folder(), mine)
        # 같은 PostgreSQL에 늘 있는 다른 DB
        other = connection.copy()
        other.settings_dict["NAME"] = "postgres"
        self.addCleanup(other.close)
        self.assertNotEqual(storage.get_db_folder(other), mine)
        for changes in [{"HOST": "db.example.com"}, {"PORT": "1"}]:
            with self.subTest(changes), patch.dict(connection.settings_dict, changes):
                self.assertNotEqual(storage.get_db_folder(), mine)

    def test_two_databases_do_not_touch_each_other(self):
        kept = self.add_recording()
        self.settle(kept)
        self.make_old(kept.s3_key)
        with patch("practice.storage.get_db_folder", return_value="db-second"):
            key, _ = recordings.save_temp(upload(), save_original=False)
            at = time.time() - 1000 * 3600
            os.utime(self.root / "db-second" / key, (at, at))
            # 다른 DB에서는 이 녹음이 보이지 않는다.
            self.assertFalse(storage.get().exists(kept.s3_key))
        self.assertIn("0개, 연결되지 않은 임시 파일 0개", self.run_command("--delete")[0])
        self.assertTrue((self.root / "db-second" / key).exists())
        with patch("practice.storage.get_db_folder", return_value="db-second"):
            Recording.objects.all().delete()  # 녹음 줄이 없는 다른 DB인 것처럼
            self.assertIn("연결되지 않은 임시 파일 1개", self.run_command("--delete")[0])
        self.assertFalse((self.root / "db-second" / key).exists())
        self.assertEqual(self.files(), [kept.s3_key])


class PlayTests(RecordingTestCase):
    def play(self, recording):
        return self.client.get(f"{API}/practice/attempts/{recording.attempt_id}/recording-url")

    def assertNotFound(self, response):
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"code": "NOT_FOUND", "message": "NOT_FOUND", "details": None})
        self.assertIn("no-store", response["Cache-Control"])

    def add_kept(self, user=None):
        recording = self.add_recording(user=user)
        self.settle(recording)
        return recording

    def test_listen(self):
        recording = self.add_kept()
        before = timezone.now()
        response = self.play(recording)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        body = response.json()
        self.assertEqual(set(body), {"url", "expiresAt"})
        seconds = (timezone.datetime.fromisoformat(body["expiresAt"]) - before).total_seconds()
        self.assertTrue(299 < seconds < 305)
        for secret in [recording.s3_key, str(self.folder), recording.s3_key.partition("/")[2]]:
            self.assertNotIn(secret, body["url"])
        sound = self.client.get(body["url"])
        self.assertEqual((sound.status_code, sound["Content-Type"]), (200, "audio/x-wav"))
        self.assertIn("no-store", sound["Cache-Control"])
        self.assertEqual(sound.content, make_wav())

    def test_every_reason_looks_the_same(self):
        kept = self.add_kept()
        other = self.add_kept(self.add_member("UP-TEST-002"))
        lost = self.add_kept()
        storage.get().delete(lost.s3_key)
        expired = self.add_kept()
        Recording.objects.filter(pk=expired.pk).update(expires_at=timezone.now())
        deleted = self.add_recording(save=False)
        self.settle(deleted)
        cases = [other, lost, expired, deleted, self.add_recording(), self.add_recording("failed")]
        for recording in cases:
            self.assertNotFound(self.play(recording))
        self.assertNotFound(self.play(Recording(attempt_id="9e2d7d61-6ce5-471c-8f78-ccd2e94273af")))
        Attempt.objects.filter(pk=kept.attempt_id).update(status="failed")
        self.assertNotFound(self.play(kept))
        response = self.client.get(f"{API}/practice/attempts/not-a-uuid/recording-url")
        self.assertEqual((response.status_code, response.json()["code"]), (404, "NOT_FOUND"))

    def test_who_can_ask(self):
        recording = self.add_kept()
        with override_settings(RECORDING_STORAGE=""):
            self.assertEqual(self.play(recording).status_code, 503)
        now = timezone.now()
        DeletionRequest.objects.create(user=self.user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT)
        self.assertEqual(self.play(recording).json()["code"], "ACCOUNT_DELETION_PENDING")
        self.client.logout()
        self.assertEqual(self.play(recording).json()["code"], "AUTH_REQUIRED")

    def test_address_expires_and_cannot_be_changed(self):
        url = self.play(self.add_kept()).json()["url"]
        now = time.time()
        with patch("django.core.signing.time.time", lambda: now + 295):
            sound = self.client.get(url)
            self.assertEqual((sound.status_code, sound.content), (200, make_wav()))
        with patch("django.core.signing.time.time", lambda: now + 302):
            self.assertNotFound(self.client.get(url))
        for wrong in [url[:-1], url + "x", url.replace("token=", "token=x"), url.partition("?")[0]]:
            self.assertNotFound(self.client.get(wrong))

    def test_address_is_only_for_that_practice(self):
        """내 녹음이라도 다른 연습의 토큰으로는 열리지 않는다."""
        first, second = self.add_kept(), self.add_kept()
        url = self.play(first).json()["url"]
        self.assertNotFound(self.client.get(url.replace(str(first.attempt_id), str(second.attempt_id))))

    def test_withdrawn_consent_stops_playing_until_agreed_again(self):
        kept, lost = self.add_kept(), self.add_kept()
        urls = [self.play(recording).json()["url"] for recording in [kept, lost]]
        consents.withdraw_recording_consent(self.user)
        for recording, url in zip([kept, lost], urls):
            self.assertNotFound(self.play(recording))
            self.assertNotFound(self.client.get(url))  # 철회하기 전에 받은 주소
        self.assertEqual([item["canPlay"] for item in self.attempts()["items"]], [False, False])
        self.assertEqual(len(self.files()), 2)  # 지우지는 않는다. 삭제는 기관이 정한다.

        storage.get().delete(lost.s3_key)
        consents.save_consents(self.user, "en", {"recording_ai": "v1"})
        self.assertEqual([item["canPlay"] for item in self.attempts()["items"]], [True, True])
        self.assertEqual(self.client.get(self.play(kept).json()["url"]).content, make_wav())
        self.assertNotFound(self.play(lost))

    def test_new_consent_text_is_not_a_withdrawal(self):
        recording = self.add_kept()
        add_version("recording_ai", "v2")
        self.assertEqual(self.play(recording).status_code, 200)

    def test_address_given_before(self):
        """로그아웃, 탈퇴 요청, 다른 회원의 로그인 뒤에는 그전에 받은 주소를 쓸 수 없다."""
        url = self.play(self.add_kept()).json()["url"]
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(url).json()["code"], "AUTH_REQUIRED")
        self.client.force_login(self.add_member("UP-TEST-002"))
        self.assertNotFound(self.client.get(url))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 200)
        now = timezone.now()
        DeletionRequest.objects.create(user=self.user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT)
        self.assertEqual(self.client.get(url).json()["code"], "ACCOUNT_DELETION_PENDING")

    def assertStopped(self, code, change):
        """파일을 읽는 동안 change()가 일어나면 녹음을 보내지 않는다."""
        url, real = self.play(self.add_kept()).json()["url"], self.storage_class.read_part

        def read(files, *args, **kwargs):
            change()
            return real(files, *args, **kwargs)

        with patch.object(self.storage_class, "read_part", read):
            self.assertEqual(self.client.get(url).json()["code"], code)

    def test_withdrawn_while_reading_the_file(self):
        self.assertStopped("NOT_FOUND", lambda: consents.withdraw_recording_consent(self.user))

    def test_logged_out_while_reading_the_file(self):
        self.assertStopped("AUTH_REQUIRED", self.client.logout)

    def test_deletion_requested_while_reading_the_file(self):
        now = timezone.now()
        values = {"user": self.user, "requested_at": now, "scheduled_at": now + DeletionRequest.WAIT}
        self.assertStopped("ACCOUNT_DELETION_PENDING", lambda: DeletionRequest.objects.create(**values))

    def test_part_of_the_file(self):
        """Safari는 부분 요청에 206으로 답하지 않으면 재생하지 않는다."""
        url, content = self.play(self.add_kept()).json()["url"], make_wav()
        size = len(content)
        for wanted, start, end in [
            ("bytes=0-1", 0, 1), ("bytes=0-", 0, size - 1), ("bytes=100-199", 100, 199),
            ("bytes=-5", size - 5, size - 1), ("bytes=100-999999999", 100, size - 1),
            ("bytes=-999999999", 0, size - 1),
        ]:  # fmt: skip
            with self.subTest(wanted):
                part = self.client.get(url, headers={"Range": wanted})
                self.assertEqual((part.status_code, part.content), (206, content[start : end + 1]))
                self.assertEqual(part["Content-Range"], f"bytes {start}-{end}/{size}")
                self.assertIn("no-store", part["Cache-Control"])
        for wanted in ["bytes=5-1", "bytes=-", "bytes=0-1,3-4", "items=0-1", "bytes=a-b"]:
            whole = self.client.get(url, headers={"Range": wanted})
            self.assertEqual((whole.status_code, whole.content), (200, content), wanted)
        for wanted in [f"bytes={size}-", "bytes=-0"]:
            response = self.client.get(url, headers={"Range": wanted})
            self.assertEqual((response.status_code, response["Content-Range"]), (416, f"bytes */{size}"), wanted)

    def test_only_the_wanted_part_is_read(self):
        url, real, read = self.play(self.add_kept()).json()["url"], self.storage_class.read_part, []

        def spy(files, *args):
            read.append(len(real(files, *args)))
            return real(files, *args)

        with patch.object(self.storage_class, "read_part", spy):
            for wanted in ["bytes=0-1", "bytes=-10", "bytes=99999999-", ""]:
                self.client.get(url, headers={"Range": wanted})
        self.assertEqual(read, [2, 10, len(make_wav())])
