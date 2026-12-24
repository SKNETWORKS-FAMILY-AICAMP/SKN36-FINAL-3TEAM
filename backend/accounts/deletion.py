"""탈퇴 전 본인 확인, 탈퇴 요청과 취소 (docs/policies/security.md 7장)

여기서는 요청만 저장한다. 회원의 데이터는 지우지 않는다.
"""

import time
from datetime import datetime, timedelta
from datetime import timezone as tz

from allauth.usersessions.models import UserSession
from django.db import transaction
from django.utils import timezone

from config.api import ApiError

from .models import DeletionCode, DeletionRequest, User

Status = DeletionRequest.Status

REAUTH = "deletion_reauth"  # 본인 확인 기록을 저장하는 세션 칸
REAUTH_SECONDS = 5 * 60


def get_open_request(user):
    """취소하지 않은 탈퇴 요청. 없으면 None. 있으면 탈퇴 중이다."""
    return (
        DeletionRequest.objects.filter(user=user)
        .exclude(status=Status.CANCELLED)
        .first()
    )


def has_started(user):
    """관리자가 삭제를 시작했는지. 접수만 했거나 취소했으면 거짓"""
    request = get_open_request(user)
    return not user.is_active or (request is not None and request.status != Status.RECEIVED)


def lock_user(user):
    """같은 회원의 로그인, 동의, 설정, 탈퇴가 동시에 오면 하나씩 처리한다. 최신 회원 줄을 돌려준다."""
    return User.objects.select_for_update().get(pk=user.pk)


def lock_member(user):
    """회원을 잠그고 탈퇴 중이면 403. 로그인은 확인하지 않으므로 API에서는 auth.lock_request()를 쓴다."""
    lock_user(user)
    if get_open_request(user):
        raise ApiError(403, "ACCOUNT_DELETION_PENDING")


def describe(user):
    """GET /me/deletion의 응답. 탈퇴 요청이 없으면 None"""
    request = get_open_request(user)
    if request is None:
        return None
    return {
        "status": request.status,
        "requestedAt": request.requested_at,
        "scheduledAt": request.scheduled_at,
        # 7일이 지나도 삭제를 시작하기 전이면 취소할 수 있다.
        "canCancel": request.status == Status.RECEIVED,
        "language": user.language,
    }


# ----- 본인 확인 기록. 서버 세션에만 저장한다 -----


def save_reauth(session, user, code=None):
    """본인 확인에 성공한 회원과 시각을 저장하고, 언제까지 쓸 수 있는지 돌려준다.

    code는 Google 회원이 쓴 코드 줄이다. 이메일이 바뀌어 그 코드가 무효가 되면 이 기록도 못 쓴다.
    """
    now = int(time.time())
    session[REAUTH] = {"user": user.pk, "at": now, "code": code and code.pk}
    return datetime.fromtimestamp(now, tz.utc) + timedelta(seconds=REAUTH_SECONDS)


def check_reauth(session, user):
    """본인 확인 기록이 없거나 다른 회원의 것이거나 5분이 지났으면 403"""
    saved = session.get(REAUTH)
    if (
        saved is None
        or saved["user"] != user.pk
        or time.time() - saved["at"] >= REAUTH_SECONDS
    ):
        raise ApiError(403, "REAUTH_REQUIRED")
    if user.member_type == User.MemberType.GENERAL:
        codes = DeletionCode.objects.filter(user=user, pk=saved.get("code"))
        if not codes.exclude(code_hash="").exists():
            raise ApiError(403, "REAUTH_REQUIRED")


# ----- 요청과 취소 -----


@transaction.atomic
def request_deletion(user, session):
    """탈퇴를 접수하고 회원의 모든 세션을 지운다. session은 auth.lock_request()가 준 것을 쓴다.

    본인 확인 기록은 세션에 있으므로 접수되면 함께 사라진다. 그래서 한 번만 쓰인다.
    접수하지 못하면 모두 되돌아가 기록이 남고, 5분 안에 같은 기기에서 다시 요청할 수 있다.
    """
    lock_member(user)
    check_reauth(session, user)
    now = timezone.now()
    DeletionRequest.objects.create(
        user=user, requested_at=now, scheduled_at=now + DeletionRequest.WAIT
    )
    for listed in UserSession.objects.filter(user=user):
        listed.end()


@transaction.atomic
def cancel_deletion(user):
    """탈퇴를 취소한다. 요청이 없거나 이미 취소했으면 아무것도 바뀌지 않는다."""
    # 삭제를 시작하는 쪽도 이 줄을 잠그고 상태를 다시 확인해야 둘 중 하나만 처리된다.
    request = (
        DeletionRequest.objects.select_for_update()
        .filter(user=user)
        .exclude(status=Status.CANCELLED)
        .first()
    )
    if request is None:
        return
    if request.status != Status.RECEIVED:
        raise ApiError(409, "DELETION_ALREADY_STARTED")
    request.status = Status.CANCELLED
    # 서버 시계가 뒤로 맞춰져도 요청 시각보다 앞서지 않게 한다.
    request.cancelled_at = max(timezone.now(), request.requested_at)
    request.save(update_fields=["status", "cancelled_at"])
