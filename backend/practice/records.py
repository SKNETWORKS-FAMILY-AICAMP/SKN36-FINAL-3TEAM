"""연습 기록 조회와 점수·잔디 계산 (docs/policies/database.md 6장)

회원에게 보내는 함수는 로그인한 회원을 받아 그 회원의 기록만 조회한다.
여러 회원을 받는 함수는 관리자의 회원 조회에도 쓴다. (accounts/admin_members.py)
"""

from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Max, Window
from django.db.models.functions import RowNumber, TruncDate
from django.utils import timezone

from accounts.consents import is_recording_withdrawn

from .models import Attempt, Recording

TIME_ZONE = "Australia/Sydney"
SYDNEY = ZoneInfo(TIME_ZONE)

# TODO(PENDING): 임시 기준. 오늘을 포함한 최근 84일. 시작일과 주 경계가 확정되면 수정
ACTIVITY_DAYS = 12 * 7


def recent_attempts(user):
    """모든 상태의 기록, 최신순"""
    return Attempt.objects.filter(user=user).order_by("-created_at", "-id")


# ----- 마이페이지 -----


def get_dashboard(user):
    latest = recent_attempts(user).first()
    return {
        **get_scores(user),
        **get_activity(user),
        "timeZone": TIME_ZONE,
        "resume": latest and {"motionId": latest.motion_id, "level": latest.level},
    }


def get_scores(user):
    return get_scores_by_member([user])[user.pk]


def get_scores_by_member(users):
    """{회원 번호: 점수}. 점수는 완료된 기록만 쓴다. 회원이 몇 명이든 조회는 2번이다."""
    completed = Attempt.objects.filter(
        user__in=users, status=Attempt.Status.COMPLETED, result__isnull=False
    )
    best = dict(
        completed.values_list("user").annotate(Max("result__overall_score"))
    )
    newest_first = Window(
        RowNumber(), partition_by="user", order_by=["-created_at", "-id"]
    )
    recent = defaultdict(list)
    rows = completed.annotate(place=newest_first).filter(place__lte=5).order_by("user", "place")
    for user_id, score in rows.values_list("user", "result__overall_score"):
        recent[user_id].append(score)
    return {user.pk: describe_scores(best.get(user.pk), recent[user.pk]) for user in users}


def describe_scores(best, recent):
    """recent는 가장 최근 기록부터 5개까지의 점수"""
    count = len(recent)
    return {
        "highestScore": best,
        "latestScore": recent[0] if recent else None,
        # 0.5는 올린다. 파이썬의 round()는 82.5를 82로 만들어 쓰지 않는다.
        "recentFiveAverage": (2 * sum(recent) + count) // (2 * count) if recent else None,
        "recentFiveCount": count,
    }


def count_attempts(users):
    """{회원 번호: 제출 횟수}. 상태와 상관없이 세고, 제출한 적이 없으면 빠진다."""
    return dict(
        Attempt.objects.filter(user__in=users).values_list("user").annotate(Count("id"))
    )


def get_activity(user):
    """시드니 날짜별 제출 횟수와 연속 일수. 상태와 상관없이 세고, 다시 분석은 세지 않는다."""
    counts = dict(
        Attempt.objects.filter(user=user)
        .values_list(TruncDate("created_at", tzinfo=SYDNEY))
        .annotate(Count("id"))
    )
    today = timezone.now().astimezone(SYDNEY).date()
    days = [today - timedelta(days=ago) for ago in reversed(range(ACTIVITY_DAYS))]

    # 오늘 제출이 없으면 어제까지 이어진 날을 센다.
    day = today if today in counts else today - timedelta(days=1)
    streak = 0
    while day in counts:
        streak += 1
        day -= timedelta(days=1)

    return {
        "streakDays": streak,
        "activity": [{"date": day, "count": counts.get(day, 0)} for day in days],
    }


# ----- 연습 기록 목록 -----


def get_attempt_list(user, page, page_size):
    attempts = recent_attempts(user)
    start = (page - 1) * page_size
    now = timezone.now()
    rows = attempts.select_related("result", "recording")[start : start + page_size]
    withdrawn = is_recording_withdrawn(user)
    return {
        "items": [summarize(attempt, now, withdrawn) for attempt in rows],
        "page": page,
        "pageSize": page_size,
        "total": attempts.count(),
    }


def summarize(attempt, now, withdrawn):
    completed = attempt.status == Attempt.Status.COMPLETED
    result = getattr(attempt, "result", None)
    return {
        "attemptId": str(attempt.pk),
        "motionId": attempt.motion_id,
        "level": attempt.level,
        "status": attempt.status,
        "overallScore": result.overall_score if completed and result else None,
        "saveOriginal": attempt.save_original,
        "canPlay": can_play(attempt, now, withdrawn),
        "createdAt": attempt.created_at,
    }


# ----- 연습 하나 (api.md 5장) -----


def get_attempt(user, attempt_id):
    """내 연습. 없거나 남의 것이면 None"""
    rows = Attempt.objects.select_related("user", "result", "recording", "processing_consent_record")
    return rows.filter(user=user, pk=attempt_id).first()


def describe(attempt, now, blocked):
    """상태에 해당하지 않는 값은 null로 보내지 않고 뺀다. blocked는 다시 분석할 수 없는 까닭

    TODO(PENDING): 전사문(transcript)은 테이블이 확정되면 completed, deferred에 추가
    TODO(PENDING): 판정 보류를 다시 평가하는 방법이 확정되면 canRetry에 반영
    """
    recording = getattr(attempt, "recording", None)
    body = {
        "attemptId": str(attempt.pk),
        "motionId": attempt.motion_id,
        "level": attempt.level,
        "createdAt": attempt.created_at,
        "status": attempt.status,
        "rubricVersion": attempt.rubric_version,
        "runNo": attempt.run_no,
        "saveOriginal": attempt.save_original,
        "canPlay": can_play(attempt, now, is_recording_withdrawn(attempt.user)),
        "canRetry": attempt.status == Attempt.Status.FAILED and blocked is None,
        "retryBlockedReason": blocked,
        "recordingExpiresAt": (
            recording.expires_at if recording and recording.deleted_at is None else None
        ),
    }
    if attempt.status == Attempt.Status.COMPLETED:
        result = attempt.result
        body["overallScore"] = result.overall_score
        body["criteria"] = result.criteria
        body["correction"] = result.correction
    if attempt.status == Attempt.Status.FAILED:
        body["failureReason"] = attempt.failure_reason
    return body


def can_play(attempt, now, withdrawn):
    """완료된 연습의 보관된 원본만 재생할 수 있다. 녹음 동의를 철회한 동안에는 들을 수 없다.

    TODO(PENDING): 철회 중 재생 차단은 임시 정책. 기관이 저장된 녹음의 처리를 정하면 맞춤 (security.md 9장)
    """
    recording = getattr(attempt, "recording", None)
    return (
        not withdrawn
        and recording is not None
        and attempt.status == Attempt.Status.COMPLETED
        and attempt.save_original
        and recording.kind == Recording.Kind.ORIGINAL
        and recording.deleted_at is None
        and (recording.expires_at is None or recording.expires_at > now)
    )
