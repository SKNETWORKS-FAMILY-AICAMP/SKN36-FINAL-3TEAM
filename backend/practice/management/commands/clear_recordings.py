from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.local_only import require_test_db
from practice import recordings, storage


class Command(BaseCommand):
    help = "끝난 녹음을 옮기거나 지우고, 연결되지 않은 파일을 지웁니다. --delete가 없으면 개수만 보여 줍니다."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="실제로 옮기고 지웁니다.")

    def handle(self, *args, **options):
        # TODO(PENDING): 운영에서 자동으로 지우는 것이 승인되면 이 확인을 바꿈
        if options["delete"] and not settings.DEBUG:
            raise CommandError("운영에서 녹음을 지우는 것은 아직 승인되지 않았습니다.")
        if not storage.is_ready():
            raise CommandError("녹음 저장소가 없습니다. RECORDING_STORAGE를 확인하세요.")
        if options["delete"]:
            require_test_db()

        now = timezone.now()
        attempts, orphans = recordings.find_unsettled(now), recordings.find_orphans(now)
        self.stdout.write(f"폴더: {storage.get().location}")
        self.stdout.write(f"정리할 녹음 {len(attempts)}개, 연결되지 않은 파일 {len(orphans)}개")
        if not options["delete"]:
            return

        jobs = [(recordings.settle, attempt_id) for attempt_id in attempts]
        jobs += [(storage.get().delete, key) for key in orphans]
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
