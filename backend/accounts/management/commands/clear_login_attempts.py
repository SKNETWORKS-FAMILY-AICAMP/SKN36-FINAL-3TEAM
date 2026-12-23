from django.core.management.base import BaseCommand

from accounts.login_limits import delete_expired_attempts


class Command(BaseCommand):
    help = "1시간이 지난 로그인 시도 기록을 모두 지웁니다. 운영에서는 1시간마다 실행합니다."

    def handle(self, *args, **options):
        self.stdout.write(f"지운 로그인 시도 기록: {delete_expired_attempts()}개")
