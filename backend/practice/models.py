"""연습 기록 테이블 (docs/policies/database.md 5장)

전사문 테이블(practice_transcript)은 녹음·AI 평가 형식이 정해지면 추가한다.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from accounts.models import ConsentRecord

from . import audio


class Attempt(models.Model):
    """연습 테이블 (practice_attempt)

    녹음을 제출할 때마다 한 줄. 다시 분석해도 줄은 늘지 않고 run_no만 1 커진다.
    그래서 줄 수가 곧 제출 횟수다.
    """

    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"  # 분석을 기다림
        PROCESSING = "processing", "Processing"  # 분석 중
        COMPLETED = "completed", "Completed"  # 평가 완료. 점수는 이 상태에만 있다.
        DEFERRED = "deferred", "Deferred"  # 판정 보류
        FAILED = "failed", "Failed"  # 분석 실패

    class FailureReason(models.TextChoices):
        AI_ERROR = "ai_error", "AI error"
        CONSENT_OUTDATED = "consent_outdated", "Consent outdated"
        CONSENT_WITHDRAWN = "consent_withdrawn", "Consent withdrawn"
        ACCOUNT_DELETION = "account_deletion", "Account deletion"

    # 화면에서 쓰는 attemptId. 순서를 짐작할 수 없는 번호로 만든다.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attempts"
    )

    # ----- 녹음 동의. 회원 본인의 동의만 연결한다 -----

    # 처음 제출할 때의 동의. 바꾸지 않는다.
    consent_record = models.ForeignKey(
        ConsentRecord, on_delete=models.PROTECT, related_name="+"
    )
    # 지금 분석에 적용되는 동의
    processing_consent_record = models.ForeignKey(
        ConsentRecord, on_delete=models.PROTECT, related_name="+"
    )

    # ----- 제출한 내용 -----

    motion_id = models.CharField(max_length=50)  # 동작 이름은 콘텐츠 API에서 조회한다.
    level = models.CharField(max_length=12, choices=Level.choices)
    save_original = models.BooleanField()
    request_key = models.CharField(max_length=64)  # 화면이 제출마다 만든 번호

    # ----- 분석 상태 -----

    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.QUEUED
    )
    # TODO(PENDING): 최대 횟수(파일럿 제안, rubric.py)가 확정되면 DB 제약을 추가. 지금은 0 이상만 확인
    retry_count = models.PositiveSmallIntegerField(default=0)
    run_no = models.PositiveIntegerField(default=1)
    rubric_version = models.CharField(max_length=50)
    failure_reason = models.CharField(
        max_length=20, choices=FailureReason.choices, blank=True, default=""
    )
    processing_started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["user", "-created_at", "-id"], name="practice_attempt_recent"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "request_key"], name="practice_attempt_request_unique"
            ),
            models.CheckConstraint(
                condition=Q(level__in=["beginner", "intermediate", "advanced"]),
                name="practice_attempt_level_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=["queued", "processing", "completed", "deferred", "failed"]
                ),
                name="practice_attempt_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(run_no__gte=1), name="practice_attempt_run_no_valid"
            ),
        ]


class Recording(models.Model):
    """녹음 테이블 (practice_recording). 파일의 위치만 저장한다."""

    class Kind(models.TextChoices):
        TEMP = "temp", "Temporary"  # 임시
        ORIGINAL = "original", "Original"  # 보관 폴더에 복사된 것을 확인함

    # 파일을 지우기 전에 연습 줄이 먼저 지워지지 않게 한다. (PROTECT)
    attempt = models.OneToOneField(
        Attempt, on_delete=models.PROTECT, related_name="recording"
    )
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TEMP)
    s3_key = models.CharField(max_length=255)
    cleanup_key = models.CharField(max_length=255, blank=True, default="")
    duration_ms = models.PositiveIntegerField()
    expires_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["temp", "original"]),
                name="practice_recording_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(duration_ms__gte=1, duration_ms__lte=audio.MAX_MS),
                name="practice_recording_duration_valid",
            ),
        ]


class EvaluationResult(models.Model):
    """평가 결과 테이블 (practice_evaluationresult). 완료된 연습에만 저장한다."""

    attempt = models.OneToOneField(
        Attempt, on_delete=models.CASCADE, related_name="result"
    )
    run_no = models.PositiveIntegerField()  # 결과를 만든 실행 번호
    overall_score = models.PositiveSmallIntegerField()
    # 항목은 버전마다 다르다. 저장할 때 attempts.py가 rubric.py의 항목과 같은지 확인한다.
    criteria = models.JSONField()
    correction = models.TextField()
    rubric_version = models.CharField(max_length=50)
    # 아래 두 값은 회원 화면에 보내지 않는다.
    evaluation_model = models.CharField(max_length=100)
    prompt_version = models.CharField(max_length=50)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(overall_score__gte=0, overall_score__lte=100),
                name="practice_result_score_valid",
            ),
        ]
