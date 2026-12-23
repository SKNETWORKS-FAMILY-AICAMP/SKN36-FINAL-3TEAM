from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from accounts.local_only import (
    TEST_CONSENT_VERSION,
    TEST_LANGUAGES,
    TEST_MEMBERS,
    TEST_TEXT_PREFIX,
    require_test_db,
)
from accounts.models import ConsentVersion, User


class Command(BaseCommand):
    help = "로컬 개발용 테스트 회원과 동의 문구를 만듭니다. 이미 있는 것은 바꾸지 않습니다."

    @transaction.atomic
    def handle(self, *args, **options):
        require_test_db()
        for kind in ConsentVersion.Kind.values:
            self.create_text(kind)

        # 비밀번호를 코드에 적지 않으려고 실행할 때마다 새로 만든다.
        password = get_random_string(12)
        created = [self.create_member(password, *member) for member in TEST_MEMBERS.items()]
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
            version=TEST_CONSENT_VERSION,
            content_en=f"{TEST_TEXT_PREFIX} Sample {kind} text. Not approved.",
            content_ko=f"[테스트용] {kind} 예시 문구입니다. 승인된 문구가 아닙니다.",
            content_zh=f"[仅供测试] {kind} 示例文本，未经批准。",
            change_type=ConsentVersion.ChangeType.MATERIAL,
            effective_at=timezone.now(),
        )
        self.stdout.write(f"동의 문구 {kind}: 테스트 문구를 만듦")

    def create_member(self, password, username, name):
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
            language=TEST_LANGUAGES[username],
            member_type=User.MemberType.STUDENT,
        )
        self.stdout.write(f"회원 {username}: 만듦")
        return True
