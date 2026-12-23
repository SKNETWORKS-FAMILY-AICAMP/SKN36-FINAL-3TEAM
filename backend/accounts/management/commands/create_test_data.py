from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from accounts.models import ConsentVersion, User

# 실제 회원이 아닌 가짜 계정. (아이디, 이름, 화면 언어)
MEMBERS = [
    ("UP-TEST-001", "Test One", "en"),
    ("UP-TEST-002", "Test Two", "zh"),
]
LOCAL_HOSTS = ["127.0.0.1", "localhost"]


class Command(BaseCommand):
    help = "로컬 개발용 테스트 회원과 동의 문구를 만듭니다. 이미 있는 것은 바꾸지 않습니다."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("개발 환경(DJANGO_DEBUG=True)에서만 실행할 수 있습니다.")
        if connection.settings_dict["HOST"] not in LOCAL_HOSTS:
            raise CommandError("내 컴퓨터의 DB(127.0.0.1)에서만 실행할 수 있습니다.")
        # 테스트 전용 DB라고 .env에 직접 적은 DB에서만 실행한다.
        if connection.settings_dict["NAME"] != settings.TEST_DATA_DB:
            raise CommandError(
                "backend/.env의 TEST_DATA_DB에 적은 DB에서만 실행할 수 있습니다. "
                "실제 회원이 없는 테스트 전용 DB일 때만 POSTGRES_DB와 같은 이름을 적으세요."
            )

        for kind in ConsentVersion.Kind.values:
            self.create_text(kind)

        # 비밀번호를 코드에 적지 않으려고 실행할 때마다 새로 만든다.
        password = get_random_string(12)
        created = [self.create_member(password, *member) for member in MEMBERS]
        if any(created):
            self.stdout.write(f"새로 만든 회원의 비밀번호: {password}")

    def create_text(self, kind):
        # 버전이 하나라도 있으면 추가하지 않는다.
        # 추가하면 승인된 문구 대신 테스트 문구가 적용될 수 있다.
        if ConsentVersion.objects.filter(kind=kind).exists():
            self.stdout.write(f"동의 문구 {kind}: 이미 있어서 그대로 둠")
            return
        ConsentVersion.objects.create(
            kind=kind,
            version="test-v1",
            content_en=f"[TEST ONLY] Sample {kind} text. Not approved.",
            content_ko=f"[테스트용] {kind} 예시 문구입니다. 승인된 문구가 아닙니다.",
            content_zh=f"[仅供测试] {kind} 示例文本，未经批准。",
            change_type=ConsentVersion.ChangeType.MATERIAL,
            effective_at=timezone.now(),
        )
        self.stdout.write(f"동의 문구 {kind}: 테스트 문구를 만듦")

    def create_member(self, password, username, name, language):
        """새로 만들었으면 True. 같은 아이디가 있으면 누구의 계정이든 건드리지 않는다."""
        if User.objects.filter(username=username).exists():
            self.stdout.write(
                f"회원 {username}: 이미 있어서 그대로 둠. "
                "실제 회원일 수 있으니 비밀번호를 바꾸지 마세요."
            )
            return False
        User.objects.create_user(
            username,
            password=password,
            first_name=name,
            language=language,
            member_type=User.MemberType.STUDENT,
        )
        self.stdout.write(f"회원 {username}: 만듦")
        return True
