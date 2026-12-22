from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class User(AbstractUser):
    """회원 테이블 (accounts_user)

    아이디, 비밀번호, 이메일, 이름, 관리자 여부, 활성 여부는
    Django의 AbstractUser에 이미 있다. 여기서는 두 칸만 추가한다.
    """

    # ----- 선택할 수 있는 값: 저장되는 값, 표시 이름 -----

    class MemberType(models.TextChoices):
        STUDENT = "student", "UP student"  # UP 수강생
        GENERAL = "general", "General member"  # 일반 회원 (Google)

    class Language(models.TextChoices):
        EN = "en", "English"
        KO = "ko", "Korean"
        ZH = "zh", "Chinese"

    # ----- 추가한 칸 -----

    # 회원 유형. 관리자와 비활성 계정만 비울 수 있다.
    member_type = models.CharField(
        max_length=10, choices=MemberType.choices, blank=True, default=""
    )
    # 화면 언어. 기본은 영어
    language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.EN
    )

    # ----- DB 제약: 아래 조건에 맞지 않으면 저장을 거절한다 -----

    class Meta(AbstractUser.Meta):
        constraints = [
            # 1. 회원 유형은 student, general, 빈칸만
            models.CheckConstraint(
                condition=Q(member_type__in=["student", "general", ""]),
                name="user_member_type_valid",
            ),
            # 2. 회원 유형 필수. 관리자이거나 비활성 계정이면 예외
            models.CheckConstraint(
                condition=(
                    Q(member_type__in=["student", "general"])
                    | Q(is_staff=True)
                    | Q(is_active=False)
                ),
                name="user_member_type_required",
            ),
            # 3. 언어는 en, ko, zh만
            models.CheckConstraint(
                condition=Q(language__in=["en", "ko", "zh"]),
                name="user_language_valid",
            ),
            # 4. 관리자는 이메일 필수
            models.CheckConstraint(
                condition=Q(is_staff=False) | ~Q(email=""),
                name="user_staff_email_required",
            ),
            # 5. 관리자끼리 이메일 중복 금지 (대소문자 구분 없음)
            models.UniqueConstraint(
                Lower("email"),
                condition=Q(is_staff=True),
                name="user_staff_email_unique",
            ),
        ]
