from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.local_only import require_test_db
from practice import bucket_owner, recordings, storage

# 임시 녹음은 늦어도 하루 뒤에 지워진다 (docs/policies/security.md 5장). 그 두 배가 지나면 정리에 문제가 있다.
OVERDUE_AGE = timedelta(hours=48)


class Command(BaseCommand):
    help = "끝난 녹음을 옮기거나 지우고, 연결되지 않은 파일을 지웁니다. --delete가 없으면 개수만 보여 줍니다."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="실제로 옮기고 지웁니다.")
        parser.add_argument(
            "--scheduled",
            action="store_true",
            help="서버의 정기 작업용. --delete와 같지만 저장소가 없으면 조용히 끝내고, 보관 폴더는 세지 않습니다.",
        )
        parser.add_argument(
            "--connect-db",
            action="store_true",
            help="S3 버킷을 지금 DB의 것으로 다시 정합니다. DB를 복원한 뒤 올바른 DB인지 확인하고 씁니다.",
        )

        parser.add_argument(
            "--disconnect-db",
            action="store_true",
            help="DB를 복원하기 전에 S3 버킷의 연결을 끊습니다. --connect-db를 할 때까지 서버의 저장, 재생, 정리가 멈춥니다. "
            "S3의 7일 규칙은 계속 temp/를 지웁니다.",
        )
        parser.add_argument(
            "--compare",
            action="store_true",
            help="DB와 저장소를 비교해 한쪽에만 있는 것을 보여 줍니다. 아무것도 바꾸지 않습니다.",
        )
        parser.add_argument(
            "--count-overdue",
            action="store_true",
            help="48시간이 지나도 정리되지 않은 녹음의 수만 보여 줍니다. 서버의 상태 확인용이고 아무것도 바꾸지 않습니다.",
        )
        parser.add_argument(
            "--delete-unknown",
            metavar="NAME",
            help="S3의 보관 폴더에서 DB에 없는 파일 하나를 지웁니다. 되살릴 수 없습니다. 이름은 옵션 없이 실행하면 나옵니다.",
        )

    def handle(
        self, *args, delete, scheduled, connect_db, disconnect_db, compare, count_overdue, delete_unknown, **options
    ):
        if count_overdue:
            self.stdout.write(str(self.count_overdue()))
            return
        if scheduled and not settings.RECORDING_STORAGE:
            self.stdout.write("녹음 저장소가 없어 정리할 것이 없습니다.")
            return
        delete = delete or scheduled
        if not storage.is_ready():
            raise CommandError("녹음 저장소가 없습니다. RECORDING_STORAGE를 확인하세요.")
        if delete or connect_db or delete_unknown:
            # 내 컴퓨터의 테스트 DB와 공용 개발 DB에서만 된다.
            # TODO(PENDING): 운영에서 자동으로 지우는 것이 승인되면 이 확인을 바꿈
            require_test_db()

        files, on_s3, now = storage.get(), settings.RECORDING_STORAGE == "s3", timezone.now()
        old = now - recordings.ORPHAN_AGE
        if (connect_db or disconnect_db or delete_unknown) and not on_s3:
            raise CommandError("S3를 쓸 때만 필요합니다. 내 컴퓨터는 DB마다 폴더가 다릅니다.")
        if disconnect_db:
            bucket_owner.disconnect(files)
            self.stdout.write("버킷의 연결을 끊었습니다. 서버의 저장, 재생, 정리가 멈춥니다.")
            self.stdout.write("S3의 7일 규칙은 계속 temp/의 오래된 녹음을 지웁니다.")
            return
        if compare:
            self.compare(now)
            return
        if connect_db:
            unknown = recordings.find_orphans(now)
            bucket_owner.connect(files)
            self.stdout.write(f"버킷을 지금 DB에 연결했습니다. DB에 없는 파일 {len(unknown)}개")
            return

        if (delete or delete_unknown) and on_s3:
            try:
                bucket_owner.check(files, lambda: recordings.find_orphans(now))
            except bucket_owner.WrongDatabase as error:
                raise CommandError(
                    f"아무것도 지우지 않았습니다. {error} infra/aws/README.md의 '녹음'을 보세요."
                ) from None

        if delete_unknown:
            # 하루가 지났고 DB 어디에도 없는 파일만 지운다. 회원의 녹음 이름을 잘못 적으면 거절한다.
            if delete_unknown not in recordings.find_orphans(old, [recordings.ORIGINAL]):
                raise CommandError("지우지 않았습니다. DB에 있는 녹음이거나, 없는 파일이거나, 하루가 지나지 않았습니다.")
            files.delete(delete_unknown)
            self.stdout.write("지웠습니다.")
            return

        attempts = recordings.find_unsettled(now)
        orphans = recordings.find_orphans(old, [recordings.TEMP, recordings.SAVING])
        self.stdout.write(f"정리할 녹음 {len(attempts)}개, 연결되지 않은 임시 파일 {len(orphans)}개")
        if not scheduled:
            kept = recordings.find_orphans(old, [recordings.ORIGINAL])
            self.stdout.write(
                f"연결되지 않은 보관 파일 {len(kept)}개" + (" (S3에서는 지우지 않음)" if on_s3 else "")
            )
            # 보관한 녹음은 버전도 백업도 없어 되살릴 수 없다. S3에서는 사람이 확인하고 하나씩 지운다.
            if on_s3:
                for name in kept:
                    self.stdout.write(f"  {name}")
            else:
                orphans += kept
        if not delete:
            return

        jobs = [(recordings.settle, attempt_id) for attempt_id in attempts]
        jobs += [(files.delete, key) for key in orphans]
        failed = 0
        for job, target in jobs:
            try:
                job(target)
            except Exception as error:  # 하나가 실패해도 나머지는 계속한다.
                failed += 1
                self.stderr.write(f"정리하지 못함: {type(error).__name__}")
        if failed:
            raise CommandError(f"{failed}개를 정리하지 못했습니다. 다시 실행하면 이어서 합니다.")
        self.stdout.write("모두 정리했습니다.")

    def count_overdue(self):
        """파일 목록만 읽는다. 정리가 멈춘 까닭이 DB나 버킷의 연결이어도 셀 수 있게 다른 확인은 하지 않는다."""
        if not settings.RECORDING_STORAGE:
            return 0
        files, before = storage.get(), timezone.now() - OVERDUE_AGE
        return sum(len(files.find_old(folder, before)) for folder in [recordings.TEMP, recordings.SAVING])

    def compare(self, now):
        """이름은 임의의 값이고 회원 정보가 아니다."""
        for folder in [recordings.TEMP, recordings.SAVING, recordings.ORIGINAL]:
            unknown = recordings.find_orphans(now, [folder])
            self.stdout.write(f"DB에 없는 {folder}/ 파일 {len(unknown)}개")
            for name in unknown:
                self.stdout.write(f"  {name}")
        missing = recordings.find_missing()
        self.stdout.write(f"파일이 없는 녹음 기록 {len(missing)}개")
        for attempt_id in missing:
            self.stdout.write(f"  연습 {attempt_id}")
