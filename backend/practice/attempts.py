"""연습의 제출, 분석 시작, 결과 저장, 다시 분석 (docs/policies/backend.md 6장, api.md 5장)

연습의 상태와 점수는 여기서만 바꾼다. AI 평가 기능은 start(), send(), save_result()만 부르고
연습 테이블에 직접 쓰지 않는다. 회원 화면에서 점수를 받는 API는 만들지 않는다.
지금은 로컬 테스트용 API(views.py)와 가짜 평가 명령(run_test_evaluation)만 이 함수들을 부른다.
정식 제출 API와 분석 작업은 담당자가 형식을 정한 뒤에 연결한다.

    submit() → queued → start() → processing → save_result() → completed / deferred / failed
                  └──────────── retry() ← failed

잠그는 순서는 늘 회원 줄 → 연습 줄이다. 외부 AI와 파일 작업은 잠그지 않은 때에 한다.
"""

import hashlib
import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts import consents, deletion
from accounts.models import ConsentRecord, ConsentVersion
from config.api import ApiError

from . import audio, recordings, rubric
from .models import Attempt, EvaluationResult, Recording

logger = logging.getLogger(__name__)

Status = Attempt.Status
Reason = Attempt.FailureReason

# save_result()의 결과
SAVED, ALREADY_SAVED, DISCARDED = "saved", "already_saved", "discarded"
# compare_audio()의 결과
SAME, DIFFERENT, UNKNOWN = "same", "different", "unknown"


class Stopped(Exception):
    """분석이 끝났거나 멈춰야 한다. 부르는 쪽은 저장하지 말고 작업을 그대로 마친다."""


class InvalidResult(ValueError):
    """AI 평가가 넘긴 값이 약속과 다르다. 아무것도 저장하지 않는다."""


# ----- 녹음 동의 -----


def get_recording_consent(user):
    """지금 문구에 한 유효한 녹음 동의. 없으면 403"""
    version = consents.get_current_versions().get(consents.Kind.RECORDING_AI)
    record = ConsentRecord.objects.filter(
        user=user, consent_version=version, withdrawn_at=None
    ).first()
    if version is None or record is None:
        raise ApiError(403, "RECORDING_CONSENT_REQUIRED")
    return record


def why_stop(attempt, user):
    """이 분석을 멈춰야 하는 까닭. 계속해도 되면 None"""
    consent = attempt.processing_consent_record
    agreed = consent.consent_version
    if consent.user_id != user.pk or agreed.kind != consents.Kind.RECORDING_AI:
        raise InvalidResult("The consent record does not belong to this attempt.")
    if deletion.has_started(user):
        return Reason.ACCOUNT_DELETION
    if consent.withdrawn_at:
        return Reason.CONSENT_WITHDRAWN
    # 동의한 뒤에 나온 문구 중 하나라도 중요한 변경이면 멈춘다. 단순 문구 변경은 끝까지 처리한다.
    now = timezone.now()
    newer = ConsentVersion.objects.filter(
        kind=agreed.kind,
        change_type=ConsentVersion.ChangeType.MATERIAL,
        effective_at__gt=agreed.effective_at,
        effective_at__lte=now,
    )
    if newer.exists():
        return Reason.CONSENT_OUTDATED
    # 정기 정리를 기다리지 않는다. 자동 재시도도 이 시간을 넘겨서 보내지 못한다.
    if attempt.status == Status.PROCESSING and attempt.processing_started_at < now - rubric.MAX_RUN:
        return Reason.AI_ERROR
    return None


# ----- 제출. API의 auth.lock_request() 안에서 부른다 -----


def submit(user, upload, *, motion_id, level, save_original, request_key, rubric_version):
    """연습을 만든다. 같은 요청 번호가 또 오면 새로 만들지 않고 처음 연습을 돌려준다.

        with recordings.hold(file, save_original=save) as upload, auth.lock_request(self):
            attempt = attempts.submit(request.user, upload, save_original=save, ...)

    save_original은 회원의 선택이고 두 곳에 같은 값을 넘긴다. 다르면 ValueError로 멈춘다.
    녹음까지 같은지는 파일을 읽어야 하므로 여기서 보지 않는다. 처음 연습을 돌려받았으면 부르는 쪽이
    잠금을 푼 뒤 compare_audio(), check_same()으로 확인한다. (예: views.py의 AttemptsView)
    동작이 평가할 수 있는 동작인지와 지금 평가 기준 버전은 부르는 쪽이 콘텐츠에서 확인해 넘긴다.
    """
    values = {"motion_id": motion_id, "level": level, "save_original": save_original}
    same = Attempt.objects.filter(user=user, request_key=request_key).first()
    if same:
        if any(getattr(same, name) != value for name, value in values.items()):
            raise ApiError(409, "INVALID_STATE")
        return same
    if save_original == upload.key.startswith(recordings.TEMP):
        raise ValueError("hold() and submit() need the same save_original.")
    consent = get_recording_consent(user)
    attempt = Attempt.objects.create(
        user=user,
        consent_record=consent,
        processing_consent_record=consent,
        request_key=request_key,
        rubric_version=rubric_version,
        **values,
    )
    Recording.objects.create(attempt=attempt, s3_key=upload.key, duration_ms=upload.duration_ms)
    return attempt


def compare_audio(attempt, file):
    """처음 녹음과 같은 소리면 SAME, 다르면 DIFFERENT, 처음 녹음이 없어 비교할 수 없으면 UNKNOWN

    파일을 읽으므로 DB를 잠그지 않은 때에 부른다. 저장소에 문제가 있으면 503이다.
    TODO(PENDING): 정식으로 열기 전에, 녹음을 지운 뒤에도 비교할 확인값을 저장할지 보관 정책과 함께 정함
    """
    _, milliseconds = audio.check(file)
    # 비교하는 동안 정리 작업이 파일을 보관 폴더로 옮길 수 있어, 못 찾으면 위치를 다시 읽는다.
    for _ in range(3):
        recording = Recording.objects.filter(attempt=attempt).first()
        if recording and recording.duration_ms != milliseconds:
            return DIFFERENT
        if recording is None or recording.deleted_at:
            return UNKNOWN
        files = recordings.get_files()
        try:
            old = recordings.digest(files, recording.s3_key)
        except FileNotFoundError:
            continue
        except Exception as error:
            logger.error("Recording was not compared: %s", type(error))
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE") from None
        file.seek(0)
        return SAME if hashlib.file_digest(file, "sha256").digest() == old else DIFFERENT
    logger.error("A recording file to compare is missing.")
    return UNKNOWN


def check_same(attempt, audio_result, **values):
    """같은 요청 번호로 온 제출이 처음과 같은지. 다르거나 확인할 수 없으면 409"""
    if audio_result == DIFFERENT or any(
        getattr(attempt, name) != value for name, value in values.items()
    ):
        raise ApiError(409, "INVALID_STATE")
    if audio_result != SAME:
        # 길이가 같아도 같은 녹음이라고 보지 않는다. 화면이 기존 기록을 조회하도록 번호를 알려 준다.
        details = {"reason": "recording_unavailable", "attemptId": str(attempt.pk)}
        raise ApiError(409, "INVALID_STATE", details=details)


# ----- 분석. AI 평가 기능이 부른다 -----


def lock_attempt(attempt_id):
    """회원 줄과 연습 줄을 잠그고 최신 값을 돌려준다."""
    user = deletion.lock_user(Attempt.objects.select_related("user").get(pk=attempt_id).user)
    attempt = (
        Attempt.objects.select_for_update(of=["self"])
        .select_related("processing_consent_record__consent_version")
        .defer(*[f"processing_consent_record__consent_version__{text}" for text in consents.TEXTS])
        .get(pk=attempt_id)
    )
    return user, attempt


@transaction.atomic
def start(attempt_id, run_no):
    """분석을 시작해도 되면 processing으로 바꾸고 연습을 돌려준다. 아니면 None

    같은 작업이 두 번 실행돼도 한 번만 시작된다.
    """
    user, attempt = lock_attempt(attempt_id)
    if attempt.run_no != run_no or attempt.status != Status.QUEUED:
        return None
    reason = why_stop(attempt, user)
    if reason:
        finish(attempt, Status.FAILED, reason)
        return None
    attempt.status = Status.PROCESSING
    attempt.processing_started_at = timezone.now()
    attempt.save(update_fields=["status", "processing_started_at", "updated_at"])
    return attempt


@transaction.atomic
def can_send(attempt_id, run_no):
    """계속 분석해도 되는지. 철회 등으로 멈춰야 하면 분석을 끝내고 거짓을 돌려준다."""
    user, attempt = lock_attempt(attempt_id)
    if attempt.run_no != run_no or attempt.status != Status.PROCESSING:
        return False
    reason = why_stop(attempt, user)
    if reason:
        finish(attempt, Status.FAILED, reason)
    return reason is None


def send(attempt_id, run_no, call):
    """외부 AI를 부를 때마다 쓴다. 보내기 직전과 답을 받은 직후에 확인하고, 멈춰야 하면 Stopped

        text = attempts.send(attempt.pk, attempt.run_no, lambda: 외부_STT(파일))

    call은 한 번만 보내는 함수여야 한다. 라이브러리의 자동 재시도는 끄고, 다시 보낼 때도 send()를
    쓴다. 그래야 처음 보낸 뒤에 철회한 회원의 녹음이 확인 없이 또 나가지 않는다.
    다시 보내는 것은 일시적인 장애일 때 1번뿐이고, start()부터 rubric.MAX_RUN 안에서만 된다.
    TODO(PENDING): 자동 재시도는 아직 없다. 실제 STT와 AI 평가를 연결할 때 만든다.
    확인한 뒤 이미 보내기 시작한 것은 되돌릴 수 없다. 그 답은 다음 단계로 넘기지 않고 버린다.
    """
    if not can_send(attempt_id, run_no):
        raise Stopped
    answer = call()  # 오래 걸리므로 DB를 잠그지 않는다.
    if not can_send(attempt_id, run_no):
        raise Stopped
    return answer


@transaction.atomic
def save_result(attempt_id, run_no, status, result=None):
    """분석을 끝낸다. SAVED, ALREADY_SAVED, DISCARDED 중 하나를 돌려준다.

    status: completed, deferred, failed. 외부 AI 오류는 failed로 넘긴다.
    result: completed일 때만. check_result()가 정한 값을 모두 넣은 dict

    TODO(PENDING): 전사문은 저장하지 않는다. 전사문 테이블이 확정되면 completed, deferred에서 함께 받음
    """
    if status not in (Status.COMPLETED, Status.DEFERRED, Status.FAILED):
        raise InvalidResult("Unknown status.")
    if (result is not None) != (status == Status.COMPLETED):
        raise InvalidResult("Only a completed attempt has a result.")

    user, attempt = lock_attempt(attempt_id)
    if attempt.run_no != run_no:
        return DISCARDED
    if attempt.status != Status.PROCESSING:
        same = attempt.status == status and attempt.failure_reason in ("", Reason.AI_ERROR)
        return ALREADY_SAVED if same else DISCARDED
    reason = why_stop(attempt, user)
    if reason:
        finish(attempt, Status.FAILED, reason)
        return DISCARDED
    if status == Status.COMPLETED:
        values = check_result(result, attempt)
        EvaluationResult.objects.create(attempt=attempt, run_no=run_no, **values)
    finish(attempt, status, Reason.AI_ERROR if status == Status.FAILED else "")
    return SAVED


RESULT_FIELDS = {
    "criteria",
    "correction",
    "rubric_version",
    "evaluation_model",
    "prompt_version",
}


def is_score(value):
    return type(value) is int and 0 <= value <= 100  # True도 int라서 type으로 확인한다.


def is_text(value, length=None):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        return False
    return length is None or len(value) <= length


def check_result(result, attempt):
    """확인을 통과한 저장할 값. 종합 점수는 여기서 계산하므로 받지 않는다. (예전 버전은 예외)"""
    weights = rubric.WEIGHTS.get(attempt.rubric_version)
    if weights is None and attempt.rubric_version not in rubric.OLD_VERSIONS:
        raise InvalidResult("Unknown rubric version.")
    if set(result) != RESULT_FIELDS | (set() if weights else {"overall_score"}):
        raise InvalidResult("Fields are missing or unknown.")
    if result["rubric_version"] != attempt.rubric_version:
        raise InvalidResult("The rubric version is different from the attempt.")
    if not weights and not is_score(result["overall_score"]):
        raise InvalidResult("overall_score must be an integer from 0 to 100.")
    items = result["criteria"]
    if not isinstance(items, list) or not items:
        raise InvalidResult("criteria must be a list.")
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != {"key", "score", "reason"}
            or not is_text(item["key"])
            or not is_score(item["score"])
            or not is_text(item["reason"])
        ):
            raise InvalidResult("Each criterion needs key, score and reason.")
    if len({item["key"] for item in items}) != len(items):
        raise InvalidResult("criteria has the same key twice.")
    if not is_text(result["correction"]):
        raise InvalidResult("correction is empty.")
    if not is_text(result["evaluation_model"], 100) or not is_text(result["prompt_version"], 50):
        raise InvalidResult("evaluation_model or prompt_version is wrong.")
    if not weights:
        return result
    by_key = {item["key"]: item for item in items}
    if set(by_key) != set(weights):
        raise InvalidResult("Criteria are missing or unknown.")
    scores = {key: item["score"] for key, item in by_key.items()}
    return {
        **result,
        "criteria": [by_key[key] for key in weights],
        "overall_score": rubric.get_overall(attempt.rubric_version, scores),
    }


def finish(attempt, status, reason=""):
    """잠근 연습의 분석을 끝낸다. 녹음은 저장이 끝난 뒤에 정리한다."""
    attempt.status, attempt.failure_reason = status, reason
    attempt.save(update_fields=["status", "failure_reason", "updated_at"])
    if status != Status.COMPLETED:
        recordings.keep_for_retry(attempt, timezone.now())
    transaction.on_commit(lambda: settle(attempt.pk))


def settle(attempt_id):
    """정리하지 못해도 저장한 결과는 그대로다. clear_recordings 명령이 다시 한다."""
    try:
        recordings.settle(attempt_id)
    except Exception as error:
        logger.error("Recording was not settled: %s", type(error))


def stop_all(user, reason):
    """기다리거나 진행 중인 분석을 모두 끝낸다. 회원을 잠근 안에서 부른다. 늦게 온 결과는 버려진다."""
    waiting = Attempt.objects.select_for_update().filter(
        user=user, status__in=[Status.QUEUED, Status.PROCESSING]
    )
    for attempt in waiting.order_by("pk"):
        finish(attempt, Status.FAILED, reason)


def fail_late(started_before=None, queued_before=None):
    """너무 오래 분석하거나 기다리는 연습을 실패로 바꾸고 개수를 돌려준다.

    이 시각보다 먼저 시작했거나 기다리기 시작한 것을 찾는다. 정하지 않으면 rubric.py의 제한을 쓴다.
    작업이 죽어도 "분석 중"에 멈추지 않게 한다. 늦게 온 결과는 save_result()가 버린다.
    TODO(PENDING): 아직 아무도 부르지 않는다. 정기 실행 방법이 정해지면 연결
    """
    now = timezone.now()
    # queued인 동안에는 줄을 바꾸지 않으므로 updated_at이 기다리기 시작한 시각이다.
    late = Q(
        status=Status.PROCESSING, processing_started_at__lt=started_before or now - rubric.MAX_RUN
    ) | Q(status=Status.QUEUED, updated_at__lt=queued_before or now - rubric.MAX_WAIT)
    count = 0
    for attempt_id in Attempt.objects.filter(late).values_list("pk", flat=True):
        with transaction.atomic():
            _, attempt = lock_attempt(attempt_id)
            # 잠그기를 기다리는 동안 끝났거나 다시 시작했을 수 있다.
            if Attempt.objects.filter(late, pk=attempt_id).exists():
                finish(attempt, Status.FAILED, Reason.AI_ERROR)
                count += 1
    return count


# ----- 다시 분석. API의 auth.lock_request() 안에서 부른다 -----


def why_not_retry(attempt, now, max_retries):
    """실패한 연습을 다시 분석할 수 없는 까닭. api.md의 retryBlockedReason과 순서가 같다.

    TODO(PENDING): max_retries는 파일럿 제안(rubric.MAX_RETRIES). 확정되면 DB 제약도 추가
    """
    recording = getattr(attempt, "recording", None)
    if attempt.status in (Status.QUEUED, Status.PROCESSING):
        return "in_progress"
    if attempt.failure_reason in (Reason.ACCOUNT_DELETION, Reason.CONSENT_WITHDRAWN):
        return attempt.failure_reason
    if (
        recording is None
        or recording.deleted_at
        or recording.expires_at is None
        or recording.expires_at <= now
    ):
        return "recording_expired"
    if attempt.retry_count >= max_retries:
        return "limit_reached"
    return None


def retry(user, attempt_id, run_no, *, rubric_version, max_retries):
    """실패한 연습을 다시 queued로 바꾼다. 녹음은 그대로 쓰고 제출 횟수는 늘지 않는다.

    run_no는 화면이 마지막으로 본 실행 번호다. 두 번 누른 요청은 지금 연습을 그대로 돌려준다.
    """
    attempt = (
        Attempt.objects.select_for_update(of=["self"])
        .select_related("recording")
        .filter(user=user, pk=attempt_id)
        .first()
    )
    if attempt is None:
        raise ApiError(404, "NOT_FOUND")
    if type(run_no) is not int or not 1 <= run_no <= attempt.run_no:
        raise ApiError(400, "VALIDATION_ERROR", details={"runNo": "invalid"})
    if run_no < attempt.run_no:
        return attempt
    # TODO(PENDING): 판정 보류는 전사문 확인 방법이 확정되면 추가. 지금은 실패한 연습만 받는다.
    if attempt.status in (Status.COMPLETED, Status.DEFERRED) or why_not_retry(
        attempt, timezone.now(), max_retries
    ):
        raise ApiError(409, "RETRY_NOT_AVAILABLE")
    attempt.processing_consent_record = get_recording_consent(user)
    attempt.status, attempt.failure_reason = Status.QUEUED, ""
    attempt.rubric_version = rubric_version
    attempt.processing_started_at = None
    attempt.run_no += 1
    attempt.retry_count += 1
    attempt.save()
    return attempt
