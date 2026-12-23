"""연습 기록 조회와 점수·잔디 계산 (docs/policies/database.md 6장)

모든 함수는 로그인한 회원을 받아 그 회원의 기록만 조회한다.
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Max
from django.db.models.functions import TruncDate
from django.utils import timezone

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
    """점수는 완료된 기록만 쓴다."""
    completed = recent_attempts(user).filter(
        status=Attempt.Status.COMPLETED, result__isnull=False
    )
    recent = list(completed.values_list("result__overall_score", flat=True)[:5])
    count = len(recent)
    return {
        "highestScore": completed.aggregate(best=Max("result__overall_score"))["best"],
        "latestScore": recent[0] if recent else None,
        # 0.5는 올린다. 파이썬의 round()는 82.5를 82로 만들어 쓰지 않는다.
        "recentFiveAverage": (2 * sum(recent) + count) // (2 * count) if recent else None,
        "recentFiveCount": count,
    }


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
    return {
        "items": [summarize(attempt, now) for attempt in rows],
        "page": page,
        "pageSize": page_size,
        "total": attempts.count(),
    }


def summarize(attempt, now):
    completed = attempt.status == Attempt.Status.COMPLETED
    result = getattr(attempt, "result", None)
    return {
        "attemptId": str(attempt.pk),
        "motionId": attempt.motion_id,
        "level": attempt.level,
        "status": attempt.status,
        "overallScore": result.overall_score if completed and result else None,
        "saveOriginal": attempt.save_original,
        "canPlay": can_play(attempt, now),
        "createdAt": attempt.created_at,
    }


def can_play(attempt, now):
    """완료된 연습의 보관된 원본만 재생할 수 있다."""
    recording = getattr(attempt, "recording", None)
    return (
        recording is not None
        and attempt.status == Attempt.Status.COMPLETED
        and attempt.save_original
        and recording.kind == Recording.Kind.ORIGINAL
        and recording.deleted_at is None
        and (recording.expires_at is None or recording.expires_at > now)
    )
