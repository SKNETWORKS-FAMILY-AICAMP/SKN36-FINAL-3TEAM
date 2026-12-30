from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone
from django_otp.models import Device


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


class LoginAttempt(models.Model):
    """로그인 시도 테이블 (accounts_loginattempt)

    실패 횟수를 세는 데만 쓴다. 1시간이 지난 줄은 로그인 요청이 올 때 조금씩,
    clear_login_attempts 명령을 실행할 때 모두 지운다.
    저장은 accounts/login_limits.py의 함수로만 한다.
    """

    # ID와 IP는 원래 값으로 되돌릴 수 없게 HMAC으로 저장한다.
    id_key = models.CharField(max_length=64)
    ip_key = models.CharField(max_length=64)
    # 비밀번호 확인이 끝났는지. 끝나기 전에도 실패로 센다.
    finished = models.BooleanField(default=False)
    # 로그인에 성공하면 그 전의 실패는 ID 횟수에서 뺀다. IP 횟수에는 남는다.
    counts_for_id = models.BooleanField(default=True)
    created_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=["id_key", "-id"], name="login_attempt_id_key"),
            models.Index(fields=["ip_key", "-id"], name="login_attempt_ip_key"),
            models.Index(fields=["created_at"], name="login_attempt_created_at"),
        ]


class DeletionRequest(models.Model):
    """탈퇴 요청 테이블 (accounts_deletionrequest)

    취소해도 줄은 남고, 다시 요청하면 새 줄을 추가한다.
    저장은 accounts/deletion.py의 함수로만 한다.
    """

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"  # 접수. 이때만 취소할 수 있다.
        PROCESSING = "processing", "Processing"  # 삭제 처리 중
        PARTIAL_FAILED = "partial_failed", "Partly failed"  # 일부 실패
        COMPLETED = "completed", "Completed"  # 내부 삭제 완료
        CANCELLED = "cancelled", "Cancelled"  # 취소

    WAIT = timedelta(days=7)  # 요청하고 이 시간이 지나야 삭제를 시작할 수 있다.

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="deletion_requests",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.RECEIVED
    )
    requested_at = models.DateTimeField()
    scheduled_at = models.DateTimeField()  # 삭제를 시작할 수 있는 가장 빠른 시각
    cancelled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    # 처리한 관리자
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            # 취소하지 않은 요청은 회원마다 하나만
            models.UniqueConstraint(
                fields=["user"],
                condition=~Q(status="cancelled"),
                name="deletion_request_open_unique",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "received",
                        "processing",
                        "partial_failed",
                        "completed",
                        "cancelled",
                    ]
                ),
                name="deletion_request_status_valid",
            ),
            # 7일이 지나기 전에는 삭제를 시작할 수 없다.
            models.CheckConstraint(
                condition=Q(scheduled_at__gte=F("requested_at") + timedelta(days=7)),
                name="deletion_request_waits_seven_days",
            ),
            models.CheckConstraint(
                condition=Q(started_at__isnull=True)
                | Q(started_at__gte=F("scheduled_at")),
                name="deletion_request_not_started_early",
            ),
            # 상태와 시각이 서로 맞아야 한다.
            models.CheckConstraint(
                condition=Q(status="cancelled", cancelled_at__isnull=False)
                | (~Q(status="cancelled") & Q(cancelled_at__isnull=True)),
                name="deletion_request_cancelled_at_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["received", "cancelled"], started_at__isnull=True)
                | (
                    ~Q(status__in=["received", "cancelled"])
                    & Q(started_at__isnull=False)
                ),
                name="deletion_request_started_at_valid",
            ),
            models.CheckConstraint(
                condition=Q(status="completed", completed_at__isnull=False)
                | (~Q(status="completed") & Q(completed_at__isnull=True)),
                name="deletion_request_completed_at_valid",
            ),
            # 다음 단계의 시각이 앞 단계보다 빠를 수 없다.
            models.CheckConstraint(
                condition=Q(cancelled_at__isnull=True)
                | Q(cancelled_at__gte=F("requested_at")),
                name="deletion_request_cancelled_after_request",
            ),
            models.CheckConstraint(
                condition=Q(completed_at__isnull=True)
                | Q(completed_at__gte=F("started_at")),
                name="deletion_request_completed_after_start",
            ),
        ]


class DeletionCode(models.Model):
    """탈퇴 본인 확인 코드 테이블 (accounts_deletioncode). Google 회원에게 보낼 때마다 한 줄

    코드와 이메일 주소는 저장하지 않는다. 저장은 accounts/deletion_code.py의 함수로만 한다.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    # 회원, 세션, 코드를 합친 HMAC. 보내지 못했으면 빈칸
    code_hash = models.CharField(max_length=64, blank=True)
    failures = models.PositiveSmallIntegerField(default=0)  # 틀린 횟수
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class AdminOtp(Device):
    """관리자 OTP 테이블 (accounts_adminotp)

    관리자마다 한 줄. 인증 앱의 번호를 확인한 뒤에만 저장하므로 줄이 있으면 등록이 끝난 것이다.
    초기화하면 줄을 지우고 새로 만든다. 저장은 accounts/admin_otp.py의 함수로만 한다.
    """

    MAX_FAILURES = 20  # 연속으로 이만큼 틀리면 잠근다. 새 키를 등록해야 풀린다.

    # 암호화한 비밀 키. 원래 값은 저장하지 않는다.
    secret = models.TextField()
    # 마지막으로 쓴 번호의 순서. 이 번호까지는 다시 쓸 수 없다.
    last_step = models.BigIntegerField()
    failures = models.PositiveSmallIntegerField(default=0)  # 연속 실패 횟수

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user"], name="admin_otp_user_unique"),
            # 암호화를 빠뜨린 값을 막는 형식 검사다. 암호문(Fernet)은 항상 gAAAAA로 시작한다.
            # 앞 글자만 보므로 진짜 암호문인지는 알 수 없다. 그 확인은 admin_otp.decrypt()가 한다.
            models.CheckConstraint(
                condition=Q(secret__startswith="gAAAAA"), name="admin_otp_secret_encrypted"
            ),
        ]

    @property
    def is_locked(self):
        return self.failures >= self.MAX_FAILURES


class AdminLog(models.Model):
    """관리자 활동 기록 테이블 (accounts_adminlog)

    이름, 이메일, 검색어, 비밀번호, OTP는 적지 않는다. 저장한 줄은 고치거나 지울 수 없다.
    SQL로 해도 DB가 막는다. (0007, 0008 마이그레이션의 트리거)
    보관 기간이 승인되면, 기간이 지난 줄만 지울 수 있게 새 마이그레이션으로 바꾼다.
    저장은 accounts/admin_log.py의 함수로만 한다.
    """

    class Result(models.TextChoices):
        STARTED = "started", "Started"  # 바꾸기 전에 남긴다. 결과가 없으면 미확정으로 본다.
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"  # 바뀌지 않은 것이 확실하다.
        UNKNOWN = "unknown", "Unknown"  # 바뀌었는지 알 수 없다.

    # 서버 명령으로 했거나 누구인지 알 수 없으면 비운다.
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=30)
    target_type = models.CharField(max_length=30, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    result = models.CharField(max_length=10, choices=Result.choices)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    # 여러 줄로 남기는 한 번의 작업을 묶는다. 한 줄로 끝나는 기록은 비운다.
    operation_id = models.UUIDField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["created_at"], name="admin_log_created_at"),
            models.Index(fields=["operation_id"], name="admin_log_operation_id"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(result__in=["started", "success", "failed", "unknown"]),
                name="admin_log_result_valid",
            ),
            # 한 작업의 시작 줄과 결과 줄은 각각 하나다. operation_id가 빈 기록은 대상이 아니다.
            models.UniqueConstraint(
                fields=["operation_id"],
                condition=Q(operation_id__isnull=False, result="started"),
                name="admin_log_one_start",
            ),
            models.UniqueConstraint(
                fields=["operation_id"],
                condition=Q(operation_id__isnull=False, result__in=["success", "failed", "unknown"]),
                name="admin_log_one_result",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Admin logs cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Admin logs cannot be deleted.")
