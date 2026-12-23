from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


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


class ConsentVersion(models.Model):
    """동의 문구 테이블 (accounts_consentversion)

    한 번 저장한 줄은 고칠 수 없다. 문구를 바꿀 때는 새 버전을 추가한다.
    update()나 SQL로 고치는 것도 DB가 막는다. (0003 마이그레이션의 트리거)
    """

    class Kind(models.TextChoices):
        TERMS = "terms", "Terms of use"  # 이용약관
        PRIVACY = "privacy", "Privacy"  # 개인정보
        RECORDING_AI = "recording_ai", "Recording and AI"  # 녹음·외부 AI

    class ChangeType(models.TextChoices):
        WORDING = "wording", "Wording"  # 단순 문구 변경
        MATERIAL = "material", "Material"  # 업체, 목적 등 중요한 변경. 첫 버전도 해당

    kind = models.CharField(max_length=20, choices=Kind.choices)
    version = models.CharField(max_length=20)  # 예: v1
    content_en = models.TextField()
    content_ko = models.TextField()
    content_zh = models.TextField()
    change_type = models.CharField(max_length=10, choices=ChangeType.choices)
    effective_at = models.DateTimeField()  # 적용 시작 시각

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "version"], name="consent_version_unique"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["terms", "privacy", "recording_ai"]),
                name="consent_version_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(change_type__in=["wording", "material"]),
                name="consent_version_change_type_valid",
            ),
            # 빈칸이나 공백만 있는 문구, 공백이 들어간 버전 이름 금지
            models.CheckConstraint(
                condition=Q(
                    content_en__regex=r"\S",
                    content_ko__regex=r"\S",
                    content_zh__regex=r"\S",
                ),
                name="consent_version_content_not_blank",
            ),
            models.CheckConstraint(
                condition=Q(version__regex=r"^\S+$"),
                name="consent_version_name_valid",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Consent text cannot be changed. Add a new version.")
        super().save(*args, **kwargs)


class ConsentRecord(models.Model):
    """동의 기록 테이블 (accounts_consentrecord)

    동의할 때마다 줄을 추가하고, 철회하면 그 줄의 withdrawn_at만 채운다.
    저장은 accounts/consents.py의 함수로만 한다.
    """

    # 동의 기록이 있으면 회원과 문구를 지울 수 없다. (PROTECT)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="consent_records",
    )
    consent_version = models.ForeignKey(
        ConsentVersion, on_delete=models.PROTECT, related_name="records"
    )
    language = models.CharField(max_length=2, choices=User.Language.choices)
    agreed_at = models.DateTimeField(default=timezone.now)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # 철회하지 않은 같은 동의는 하나만
            models.UniqueConstraint(
                fields=["user", "consent_version"],
                condition=Q(withdrawn_at__isnull=True),
                name="consent_record_active_unique",
            ),
            models.CheckConstraint(
                condition=Q(language__in=["en", "ko", "zh"]),
                name="consent_record_language_valid",
            ),
        ]
