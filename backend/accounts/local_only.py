"""테스트 데이터를 만드는 명령이 함께 쓰는 값과 안전 확인"""

from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection

from .models import User

LOCAL_HOSTS = ["127.0.0.1", "localhost"]

# create_test_data가 만드는 가짜 회원과 동의 문구. 실제 회원, 승인된 문구와 구분할 때도 쓴다.
TEST_MEMBERS = {"UP-TEST-001": "Test One", "UP-TEST-002": "Test Two"}  # 아이디: 이름
TEST_LANGUAGES = {"UP-TEST-001": "en", "UP-TEST-002": "zh"}
TEST_CONSENT_VERSION = "test-v1"
TEST_TEXT_PREFIX = "[TEST ONLY]"


def require_test_db():
    """개발 환경에서, .env에 테스트 전용이라고 적은 내 컴퓨터의 DB가 아니면 멈춘다."""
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


def get_test_member(username):
    """create_test_data가 만든 회원과 모든 값이 같을 때만 돌려준다.

    아이디가 같아도 이름, 이메일, 회원 유형, 권한이 다르면 실제 회원일 수 있어 멈춘다.
    """
    member = User.objects.filter(
        username=username,
        first_name=TEST_MEMBERS[username],
        last_name="",
        email="",
        member_type=User.MemberType.STUDENT,
        is_active=True,
        is_staff=False,
        is_superuser=False,
    ).first()
    if member:
        return member
    if User.objects.filter(username=username).exists():
        raise CommandError(
            f"{username}은 create_test_data가 만든 회원과 정보가 다릅니다. "
            "실제 회원일 수 있어 아무것도 바꾸지 않았습니다."
        )
    raise CommandError("테스트 회원이 없습니다. create_test_data를 먼저 실행하세요.")


def is_test_text(version):
    """승인된 문구가 아니라 create_test_data가 만든 동의 문구인지"""
    return version.version == TEST_CONSENT_VERSION and version.content_en.startswith(
        TEST_TEXT_PREFIX
    )
