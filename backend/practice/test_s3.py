"""S3 저장소. 가짜 S3(moto)로 확인하며 AWS와 인터넷에 연결하지 않는다.

내 컴퓨터의 저장소로 한 확인을 S3로 모두 다시 하고, S3에서만 생기는 일을 더 확인한다.
실제 AWS의 권한, 암호화, VPC endpoint는 여기서 확인할 수 없다. (infra/aws/README.md)
"""

from contextlib import ExitStack
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import boto3
from botocore.exceptions import ClientError, NoCredentialsError, ReadTimeoutError
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from moto import mock_aws
from moto.core import DEFAULT_ACCOUNT_ID
from moto.s3.models import s3_backends

from config.api import ApiError
from practice import bucket_owner, recordings, storage, test_attempt_api, test_attempts, test_recordings
from practice.models import Recording
from practice.s3 import RecordingBucket, StorageUnavailable, get_bucket
from practice.test_recordings import HOUR, make_wav, save_temp, upload

REGION = "ap-southeast-2"
CHECK = "practice.management.commands.check_recording_storage"


class OnS3:
    """공용 개발 서버(DEBUG=False)와 S3"""

    storage_class = RecordingBucket
    number = 0

    def start_clean(self):
        Recording.objects.all().delete()
        if not hasattr(self, "aws"):
            self.aws = mock_aws()
            self.aws.start()
            self.addCleanup(self.aws.stop)
        OnS3.number += 1
        self.bucket = f"recordings-{OnS3.number}"
        self.s3 = boto3.client("s3", region_name=REGION)
        self.s3.create_bucket(Bucket=self.bucket, CreateBucketConfiguration={"LocationConstraint": REGION})
        rule = {"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}
        self.s3.put_bucket_encryption(
            Bucket=self.bucket, ServerSideEncryptionConfiguration={"Rules": [rule]}
        )
        get_bucket.cache_clear()
        self.addCleanup(get_bucket.cache_clear)
        self.folder = self.bucket  # 재생 주소에 나오지 않아야 하는 이름
        with ExitStack() as stack:
            for change in [
                # 권한 이름 자리에 지금 계정을 넣어, 테스트 데이터를 만들 수 있는 DB로 만든다.
                patch("accounts.local_only.TEST_DATA_ROLE", connection.settings_dict["USER"]),
                override_settings(
                    DEBUG=False,
                    RECORDING_STORAGE="s3",
                    RECORDING_BUCKET=self.bucket,
                    TEST_DATA_HOST=connection.settings_dict["HOST"],
                    TEST_DATA_DB=connection.settings_dict["NAME"],
                ),
            ]:
                stack.enter_context(change)
            self.addCleanup(stack.pop_all().close)

    def files(self):
        found = self.s3.list_objects_v2(Bucket=self.bucket).get("Contents", [])
        return sorted(file["Key"] for file in found if file["Key"] != bucket_owner.NAME)

    def read_file(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def make_old(self, key, hours=24):
        backend = s3_backends[DEFAULT_ACCOUNT_ID]["aws"]
        file = backend.head_object(self.bucket, key)
        file.last_modified = (timezone.now() - timedelta(hours=hours, seconds=1)).replace(tzinfo=None)


class S3AudioTests(OnS3, test_recordings.AudioTests):
    pass


class S3SaveTests(OnS3, test_recordings.SaveTests):
    # 내 컴퓨터의 파일에만 있는 일
    test_windows_waits_until_another_worker_closes_the_file = None
    test_names_outside_the_folder = None
    test_file_being_written_is_not_seen = None

    def test_not_set_up(self):
        for case in [{"RECORDING_STORAGE": ""}, {"RECORDING_STORAGE": "local"}, {"DEBUG": True}]:
            with self.subTest(case), override_settings(**case):
                self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", save_temp, upload())
        self.assertEqual(self.files(), [])

    def test_same_name_is_never_overwritten(self):
        files = recordings.get_files()
        files.save("original/a.wav", upload(b"old"))
        with self.assertRaises(FileExistsError):
            files.save("original/a.wav", upload(b"new"))
        self.assertEqual(self.read_file("original/a.wav"), b"old")
        # 이름이 겹친 제출은 실패하고, 먼저 있던 다른 녹음을 지우지 않는다.
        with patch("practice.recordings.secrets.token_hex", return_value="same"):
            key, _ = save_temp(upload())
            self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", save_temp, upload(make_wav(2)))
        self.assertEqual(self.read_file(key), make_wav())


class S3SettleTests(OnS3, test_recordings.SettleTests):
    def test_broken_copy_is_never_kept(self):
        """보관 자리에 내용이 다른 파일이 있으면 덮어쓰지 않고, 임시 녹음을 남긴 채 실패로 알린다."""
        recording = self.add_recording()
        target = recording.s3_key.replace("saving", "original")
        self.s3.put_object(Bucket=self.bucket, Key=target, Body=b"other")
        for _ in range(2):
            with self.assertRaises(OSError):
                self.settle(recording)
            recording.refresh_from_db()
            self.assertEqual((recording.kind, len(self.files())), ("temp", 2))
        self.assertEqual((self.read_file(recording.s3_key), self.read_file(target)), (make_wav(), b"other"))


class S3PlayTests(OnS3, test_recordings.PlayTests):
    def test_storage_address_is_never_given(self):
        recording = self.add_recording()
        self.settle(recording)
        url = self.play(recording).json()["url"]
        self.assertTrue(url.startswith(f"/api/v1/practice/attempts/{recording.attempt_id}/recording?token="))


class S3CommandTests(OnS3, test_recordings.CommandTests):
    test_refuses_production_and_missing_storage = None
    test_deletes_only_on_the_allowed_local_test_database = None

    def test_counts_overdue_files_without_the_database(self):
        """DB가 멈췄거나 버킷의 연결을 끊은 동안에도 센다."""
        self.add_orphan(hours=49)
        bucket_owner.disconnect(storage.get())
        with self.assertNumQueries(0):
            self.assertEqual(self.run_command("--count-overdue"), ("1\n", ""))

    def test_cleans_only_what_should_go(self):
        kept = self.add_recording()
        self.settle(kept)
        waiting = self.add_recording("processing", expires_at=timezone.now() - HOUR)
        failed = self.add_recording("failed", expires_at=timezone.now() + HOUR)
        self.run_command("--delete")  # DB에 없는 파일이 없을 때 버킷이 연결된다.
        for recording in [kept, waiting, failed]:
            self.make_old(recording.s3_key, 1000)
        self.add_recording(save=False)
        self.add_recording("failed", expires_at=timezone.now() - HOUR)
        young, _ = self.add_orphan(hours=23), self.add_orphan()
        orphan = self.add_orphan("original", 1000)
        self.assertRegex(
            self.run_command()[0], "정리할 녹음 2개, 연결되지 않은 임시 파일 1개\n연결되지 않은 보관 파일 1개"
        )
        self.assertIn("모두 정리했습니다", self.run_command("--scheduled")[0])
        left = sorted([kept.s3_key, waiting.s3_key, failed.s3_key, young, orphan])
        self.assertEqual(self.files(), left)
        self.run_command("--delete")  # 보관 폴더의 파일은 손으로 실행해도 지우지 않는다.
        self.assertEqual(self.files(), left)

    def test_production_never_deletes(self):
        self.add_recording(save=False)
        before = self.files()
        for changes in [{"TEST_DATA_HOST": ""}, {"TEST_DATA_DB": ""}, {"TEST_DATA_HOST": "db.example.com"}]:
            with override_settings(**changes):
                for option in ["--delete", "--scheduled", "--connect-db"]:
                    self.assertIn("TEST_DATA_HOST", self.run_command(option)[0])
        with patch("accounts.local_only.TEST_DATA_ROLE", "no_such_role"):
            self.assertIn("권한", self.run_command("--scheduled")[0])
        self.assertEqual(self.files(), before)

    def test_deleting_one_unknown_file(self):
        """보관 폴더의 모르는 파일은 사람이 이름을 적어야 지운다. DB에 있거나 새 파일이면 거절한다."""
        kept = self.add_recording()
        self.settle(kept)
        self.run_command("--delete")
        self.make_old(kept.s3_key, 1000)
        young, old = self.add_orphan("original", 1), self.add_orphan("original")
        self.assertIn(f"연결되지 않은 보관 파일 1개 (S3에서는 지우지 않음)\n  {old}\n", self.run_command()[0])
        for name in [kept.s3_key, young, "original/none.wav", "temp/none.wav", bucket_owner.NAME]:
            self.assertIn("지우지 않았습니다", self.run_command("--delete-unknown", name)[0])
        with override_settings(TEST_DATA_HOST=""):
            self.assertIn("TEST_DATA_HOST", self.run_command("--delete-unknown", old)[0])
        self.assertEqual(self.files(), sorted([kept.s3_key, young, old]))
        self.assertIn("지웠습니다", self.run_command("--delete-unknown", old)[0])
        self.assertEqual(self.files(), sorted([kept.s3_key, young]))

    # ----- 다른 DB나 복원한 DB -----

    def assertRefused(self, reason, before):
        for option in ["--scheduled", "--delete"]:
            message, _ = self.run_command(option)
            self.assertIn("아무것도 지우지 않았습니다", message)
            self.assertIn(reason, message)
        self.assertEqual(self.files(), before)

    def prepare(self):
        """연결된 버킷에 지울 차례인 녹음과 오래된 임시 파일이 있다."""
        kept = self.add_recording()
        self.settle(kept)
        self.run_command("--delete")
        self.add_recording(save=False)
        self.add_orphan(hours=1000)
        return self.files()

    def test_restored_database_with_a_new_address(self):
        before = self.prepare()
        host = connection.settings_dict["HOST"] + ".restored"
        with patch.dict(connection.settings_dict, HOST=host), override_settings(TEST_DATA_HOST=host):
            self.assertRefused("다른 DB", before)
            # 사람이 맞는 DB인지 확인하고 연결하면 다시 정리한다.
            self.assertIn("DB에 없는 파일 1개", self.run_command("--connect-db")[0])
            self.assertEqual(self.files(), before)
            self.assertIn("모두 정리했습니다", self.run_command("--scheduled")[0])
        self.assertEqual(len(self.files()), 1)

    def test_restored_database_with_the_same_address(self):
        """복원한 뒤 주소를 예전 것으로 바꿔도, 마지막에 본 연습이 없으면 과거로 돌아간 것이다."""
        self.prepare()
        self.run_command("--delete")
        Recording.objects.order_by("-attempt__created_at").first().delete()
        self.add_orphan(hours=1000)
        self.assertRefused("과거로 돌아갔습니다", self.files())

    def test_empty_database(self):
        """처음 연결하는 DB에 없는 파일이 버킷에 있으면 저절로 연결하지 않는다."""
        for folder in ["temp", "original"]:
            with self.subTest(folder):
                self.start_clean()
                self.add_orphan(folder, hours=0)
                self.assertRefused("DB에 없는 파일", self.files())

    def test_broken_record_stops_too(self):
        before = self.prepare()
        for body in [b"{", b"[]", b"{}"]:
            self.s3.put_object(Bucket=self.bucket, Key=bucket_owner.NAME, Body=body)
            self.assertRefused("읽을 수 없습니다", before)


class WrongDatabaseTests(OnS3, test_recordings.RecordingTestCase):
    """버킷이 다른 DB의 것이면 저장, 재생, 옮기기, 지우기를 모두 멈춘다."""

    def setUp(self):
        super().setUp()
        self.kept = self.add_recording()
        self.settle(self.kept)
        self.address = f"{test_recordings.API}/practice/attempts/{self.kept.attempt_id}/recording-url"
        self.url = self.client.get(self.address).json()["url"]
        self.waiting = [self.add_recording(), self.add_recording(save=False)]
        self.before = self.files()

    def look_again(self):
        """확인한 지 1분이 지났거나 서버를 다시 켠 것처럼"""
        bucket_owner._good_until.clear()

    def restored(self):
        """백업에서 복원해 주소가 달라진 DB"""
        self.look_again()
        return patch.dict(connection.settings_dict, HOST=connection.settings_dict["HOST"] + ".restored")

    def assertStopped(self):
        jobs = [lambda: save_temp(upload()), *[lambda one=one: recordings.settle(one.attempt_id) for one in self.waiting]]
        for job in jobs:
            with self.assertLogs("practice.bucket_owner"):
                self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", job)
        for url in [self.address, self.url]:
            with self.assertLogs("practice.bucket_owner") as logs:
                response = self.client.get(url)
            self.assertEqual((response.status_code, response.json()["code"]), (503, "TEMPORARILY_UNAVAILABLE"))
            self.assertNotIn(self.kept.s3_key, str(logs.output))
        self.assertEqual(self.files(), self.before)

    def test_restored_with_a_new_address(self):
        with self.restored():
            self.assertStopped()
            # 사람이 맞는 DB인지 확인하고 연결하면 다시 된다.
            bucket_owner.connect(storage.get())
            self.assertEqual(self.client.get(self.address).status_code, 200)
            recordings.settle(self.waiting[0].attempt_id)
        # 예전 DB에 남은 서버는 이제 이 버킷을 쓸 수 없다.
        self.look_again()
        self.before = self.files()
        self.assertStopped()

    def test_restored_with_the_same_address(self):
        """복원한 뒤 예전 주소를 다시 붙인 경우. 마지막으로 확인한 연습이 DB에 없다."""
        last = self.add_recording("failed")
        bucket_owner.check(storage.get(), list)
        Recording.objects.filter(pk=last.pk).delete()
        self.look_again()
        self.before = self.files()
        self.assertStopped()

    def test_disconnected_before_a_restore(self):
        """주소가 같고 사라진 녹음이 없어도, 미리 끊어 두면 사람이 연결할 때까지 모두 멈춘다."""
        with self.assertNumQueries(0):  # DB가 고장 나도 끊을 수 있다.
            call_command("clear_recordings", "--disconnect-db", stdout=StringIO())
        self.look_again()
        self.assertStopped()
        for option in ["--scheduled", "--delete"]:
            with self.assertRaisesMessage(CommandError, "연결을 끊어 두었습니다"):
                call_command("clear_recordings", option, stdout=StringIO())
        self.assertEqual(self.files(), self.before)
        call_command("clear_recordings", "--connect-db", stdout=StringIO())
        self.assertEqual(self.client.get(self.address).status_code, 200)

    def test_comparing_files_and_records(self):
        """복원한 뒤 다시 연결하기 전에 본다. 연결을 끊은 채로 되고 아무것도 바꾸지 않는다."""
        lost, forgotten = self.waiting
        storage.get().delete(lost.s3_key)
        Recording.objects.filter(pk=forgotten.pk).delete()
        bucket_owner.disconnect(storage.get())
        before, out = self.files(), StringIO()
        call_command("clear_recordings", "--compare", stdout=out)
        self.assertEqual(
            out.getvalue(),
            f"DB에 없는 temp/ 파일 1개\n  {forgotten.s3_key}\nDB에 없는 saving/ 파일 0개\nDB에 없는 original/ 파일 0개\n"
            f"파일이 없는 녹음 기록 1개\n  연습 {lost.attempt_id}\n",
        )
        self.assertEqual((self.files(), Recording.objects.count()), (before, 2))

    def test_broken_record(self):
        self.s3.put_object(Bucket=self.bucket, Key=bucket_owner.NAME, Body=b"{")
        self.look_again()
        self.assertStopped()

    def test_right_database_is_not_asked_every_time(self):
        with patch.object(bucket_owner, "read", side_effect=AssertionError):
            self.assertEqual(self.client.get(self.address).status_code, 200)
        later = bucket_owner.time.monotonic() + bucket_owner.CHECK_SECONDS + 1
        host = connection.settings_dict["HOST"] + ".restored"
        with patch("practice.bucket_owner.time.monotonic", return_value=later):
            with patch.dict(connection.settings_dict, HOST=host):
                self.assertStopped()

    def test_storage_down_is_not_taken_as_right(self):
        self.look_again()
        with patch.object(RecordingBucket, "fetch", side_effect=StorageUnavailable):
            self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", lambda: save_temp(upload()))
        self.assertEqual((self.files(), bucket_owner._good_until), (self.before, {}))

    # ----- 연결이 겹친 경우 -----

    def owner(self):
        return bucket_owner.read(storage.get())[0]

    def test_two_databases_connect_first_together(self):
        """빈 버킷에 두 DB가 동시에 오면 하나만 연결되고 다른 하나는 멈춘다."""
        self.start_clean()
        files, mine = storage.get(), storage.get_db_folder()

        def find_unknown():
            with patch("practice.storage.get_db_folder", return_value="db-other"):
                bucket_owner.connect(files, IfNoneMatch="*")
            return []

        with self.assertRaises(bucket_owner.WrongDatabase):
            bucket_owner.check(files, find_unknown)
        self.assertEqual(self.owner(), "db-other")
        self.assertNotEqual(mine, "db-other")

    def test_same_database_connects_first_together(self):
        """같은 DB의 다른 요청이 먼저 연결하고 녹음까지 저장했으면 이어서 쓴다."""
        self.start_clean()
        files = storage.get()

        def find_unknown():
            bucket_owner.connect(files, IfNoneMatch="*")
            return ["temp/just-saved.wav"]

        bucket_owner.check(files, find_unknown)
        self.assertEqual(self.owner(), storage.get_db_folder())

    def test_cleaning_does_not_take_the_bucket_back(self):
        """예전 DB의 정리가 확인하는 사이에 사람이 새 DB에 연결하면, 정리가 되돌려 놓지 않는다."""
        files, real = storage.get(), bucket_owner.get_latest

        def latest():
            if self.owner() != "db-new":
                with patch("practice.storage.get_db_folder", return_value="db-new"):
                    with patch.object(bucket_owner, "get_latest", real):
                        bucket_owner.connect(files)
            return real()

        with patch.object(bucket_owner, "get_latest", latest), self.assertRaises(bucket_owner.WrongDatabase):
            bucket_owner.check(files, list)
        self.assertEqual(self.owner(), "db-new")

    def test_connection_mark_is_never_the_same_twice(self):
        """다른 DB에 연결했다가 되돌려도, 그 전에 읽은 작업은 표시를 덮어쓰지 못한다."""
        files = storage.get()
        bucket_owner.connect(files)
        version = bucket_owner.read(files)[2]
        bucket_owner.connect(files)
        with self.assertRaises(FileExistsError):
            bucket_owner.connect(files, IfMatch=version)


class ErrorTests(OnS3, test_recordings.RecordingTestCase):
    """없는 파일, 권한 없음, 장애를 구분한다."""

    def fail(self, error):
        class Broken:
            def __getattr__(self, name):
                def call(*args, **kwargs):
                    raise error(name) if callable(error) else error

                return call

        return patch.object(RecordingBucket, "client", Broken())

    def answer(self, status, code):
        return lambda name: ClientError(
            {"Error": {"Code": code, "Message": "SECRET"}, "ResponseMetadata": {"HTTPStatusCode": status}}, name
        )

    def test_missing_file(self):
        files = storage.get()
        self.assertFalse(files.exists("temp/none.wav"))
        self.assertIsNone(files.delete("temp/none.wav"))
        self.assertEqual(files.find_old("nothing", timezone.now()), [])
        with self.assertRaises(FileNotFoundError):
            files.open("temp/none.wav")

    def test_denied_or_down(self):
        files = storage.get()
        jobs = [
            lambda: files.exists("temp/a"),
            lambda: files.open("temp/a"),
            lambda: files.delete("temp/a"),
            lambda: files.save("temp/a", upload()),
            lambda: files.find_old("temp", timezone.now()),
        ]
        for error, kind in [
            (self.answer(403, "AccessDenied"), "StorageDenied"),
            (self.answer(403, "403"), "StorageDenied"),
            (self.answer(503, "SlowDown"), "StorageUnavailable"),
            (self.answer(500, "InternalError"), "StorageUnavailable"),
            (self.answer(404, "NoSuchBucket"), "StorageUnavailable"),
            (ReadTimeoutError(endpoint_url="SECRET"), "StorageUnavailable"),
            (NoCredentialsError(), "StorageUnavailable"),
        ]:
            for job in jobs:
                with (
                    self.subTest(kind), self.fail(error), self.assertLogs("practice.s3") as logs,
                    self.assertRaises(ApiError) as caught,
                ):  # fmt: skip
                    job()
                self.assertEqual((type(caught.exception).__name__, caught.exception.status_code), (kind, 503))
                self.assertIn(kind, logs.output[0])
                self.assertNotIn("SECRET", str(logs.output))

    def after_saving(self, error):
        """S3에 저장은 됐는데 답을 받지 못해 다시 보낸 것처럼"""
        real = RecordingBucket.put

        def put(files, name, data, **options):
            real(files, name, data, **options)
            if name != bucket_owner.NAME:
                raise error

        return patch.object(RecordingBucket, "put", put)

    def test_answer_lost_after_saving(self):
        recordings.get_files()
        with self.after_saving(FileExistsError()):  # 다시 보내니 이미 있다고 한다.
            with recordings.hold(upload(), save_original=True) as file:
                self.assertEqual(self.read_file(file.key), make_wav())
        self.assertEqual(self.files(), [])
        recording = self.add_recording()
        with self.after_saving(FileExistsError()):
            self.settle(recording)
        self.assertKept(recording)

    def test_saving_fails(self):
        """저장하지 못했으면 503이고, 저장됐는지 모르는 파일도 남기지 않는다."""
        recordings.get_files()
        with self.after_saving(StorageUnavailable()):
            self.assertApiError(503, "TEMPORARILY_UNAVAILABLE", lambda: save_temp(upload()))
        self.assertEqual(self.files(), [])
        # 보관으로 옮기다 실패하면 Save를 고른 녹음이 그대로 있고, 다시 하면 이어진다.
        recording = self.add_recording()
        for _ in range(3):
            with self.after_saving(StorageUnavailable()), self.assertRaises(ApiError):
                recording.refresh_from_db()
                files = storage.get()
                files.delete(recording.s3_key.replace("saving", "original"))
                self.settle(recording)
            recording.refresh_from_db()
            self.assertEqual((recording.kind, self.read_file(recording.s3_key)), ("temp", make_wav()))
        self.settle(recording)
        self.assertKept(recording)

    def test_play_when_s3_is_down(self):
        recording = self.add_recording()
        self.settle(recording)
        address = f"{test_recordings.API}/practice/attempts/{recording.attempt_id}/recording-url"
        url = self.client.get(address).json()["url"]
        for error in [self.answer(403, "AccessDenied"), self.answer(503, "SlowDown")]:
            with self.fail(error), self.assertLogs("practice.s3"):
                for target in [address, url]:
                    response = self.client.get(target)
                    self.assertEqual((response.status_code, response.json()["code"]), (503, "TEMPORARILY_UNAVAILABLE"))


class S3WholeFlowTests(OnS3, test_attempts.WholeFlowTests):
    pass


class S3SubmitTests(OnS3, test_attempts.SubmitTests):
    pass


class S3StartTests(OnS3, test_attempts.StartTests):
    pass


class S3ResultTests(OnS3, test_attempts.ResultTests):
    pass


class S3RetryTests(OnS3, test_attempts.RetryTests):
    pass


class S3FlowApiTests(OnS3, test_attempt_api.FlowTests):
    pass


class S3SubmitApiTests(OnS3, test_attempt_api.SubmitTests):
    pass


class RaceOnS3(OnS3):
    def setUp(self):
        super().setUp()
        self.start_clean()


class S3RaceTests(RaceOnS3, test_attempts.RaceTests):
    pass


class S3RaceApiTests(RaceOnS3, test_attempt_api.RaceApiTests):
    pass


class CheckCommandTests(OnS3, test_recordings.RecordingTestCase):
    def run_command(self):
        out = StringIO()
        try:
            call_command("check_recording_storage", stdout=out)
        except CommandError as error:
            return f"{out.getvalue()}{error}"
        return out.getvalue()

    def test_leaves_nothing_behind(self):
        with patch(f"{CHECK}.is_refused", return_value=True), patch(f"{CHECK}.is_denied", return_value=True):
            result = self.run_command()
        self.assertNotIn("FAILED", result)
        self.assertIn("All checks passed", result)
        self.assertEqual(self.files(), [])

    def test_reports_what_is_open(self):
        """가짜 S3는 아무것도 막지 않으므로, 막혀야 하는 확인이 모두 실패로 나온다."""
        with patch(f"{CHECK}.is_refused", return_value=False):
            result = self.run_command()
        self.assertEqual(result.count("FAILED"), 2, result)
        self.assertIn("Writing outside the recording folders is refused: FAILED", result)
        self.assertEqual(self.files(), [])

    def test_only_with_s3(self):
        with override_settings(RECORDING_STORAGE="local", DEBUG=True):
            self.assertIn("RECORDING_STORAGE", self.run_command())
