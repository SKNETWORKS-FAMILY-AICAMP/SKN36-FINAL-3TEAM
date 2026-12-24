"""Google 회원의 탈퇴 본인 확인 코드 (docs/policies/security.md 7장)

여기의 함수는 모두 auth.lock_request() 안에서 부른다. 회원이 잠겨 있어 횟수를 피할 수 없다.
"""

import math
import secrets
from datetime import timedelta

from allauth.account.models import EmailAddress
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import Throttled

from config.api import ApiError

from .models import DeletionCode

# 추천값이며 팀 확인 전이다.
VALID_FOR = timedelta(minutes=5)
MAX_FAILURES = 5  # 코드 하나에
DAY = timedelta(days=1)
SEND_LIMITS = [(1, timedelta(seconds=60)), (5, timedelta(hours=1)), (10, DAY)]
FAILURE_LIMIT = (15, DAY)


def make_hash(user, session_key, code):
    """회원과 로그인 세션을 함께 넣는다. 다른 회원이나 다른 기기에서 보내면 틀린 코드가 된다."""
    value = f"{user.pk}:{session_key}:{code}"
    return salted_hmac("accounts.deletion_code", value, algorithm="sha256").hexdigest()


def check_limit(times, limit, now):
    """times는 최신순. 정한 시간 안에 정한 횟수만큼 있으면 429"""
    count, within = limit
    if len(times) >= count:
        wait = math.ceil((times[count - 1] + within - now).total_seconds())
        if wait > 0:
            raise Throttled(wait=wait)


def check_daily_failures(user, now):
    """코드를 새로 받거나 다시 로그인해도 이어서 센다."""
    # 틀린 시각은 따로 저장하지 않으므로, 틀릴 수 있었던 가장 늦은 시각으로 센다.
    codes = DeletionCode.objects.filter(user=user).order_by("-id")
    times = [code.expires_at for code in codes for _ in range(code.failures)]
    check_limit(times, FAILURE_LIMIT, now)


def get_verified_email(user):
    """주인을 확인하고 저장한 주소. 없거나 이제 확인할 수 없으면(google.stop_email) 409"""
    address = EmailAddress.objects.filter(user=user, primary=True, verified=True).first()
    if address is None:
        raise ApiError(409, "INVALID_STATE")
    return address.email


def issue(user, session_key):
    """새 코드를 만들고 (저장한 줄, 코드)를 돌려준다. 예전 코드는 이때부터 쓸 수 없다."""
    now = timezone.now()
    DeletionCode.objects.filter(user=user, expires_at__lte=now - DAY).delete()
    check_daily_failures(user, now)
    sent = list(
        DeletionCode.objects.filter(user=user).order_by("-id").values_list("created_at", flat=True)
    )
    for limit in SEND_LIMITS:
        check_limit(sent, limit, now)
    code = f"{secrets.randbelow(1_000_000):06d}"
    row = DeletionCode.objects.create(
        user=user,
        code_hash=make_hash(user, session_key, code),
        created_at=now,
        expires_at=now + VALID_FOR,
    )
    return row, code


def use(user, session_key, code):
    """맞으면 (사용한 줄, None), 아니면 (None, 보낼 오류). 틀린 횟수도 저장해야 하므로 오류는 저장한 뒤에 보낸다."""
    now = timezone.now()
    try:
        check_daily_failures(user, now)
    except Throttled as error:
        return None, error
    row = DeletionCode.objects.filter(user=user).order_by("-id").first()
    if row is None or row.used_at or row.expires_at <= now:
        return None, ApiError(401, "INVALID_CREDENTIALS")
    if row.failures >= MAX_FAILURES:
        return None, ApiError(429, "RATE_LIMITED")
    if not constant_time_compare(row.code_hash, make_hash(user, session_key, code)):
        row.failures += 1
        row.save(update_fields=["failures"])
        return None, ApiError(401, "INVALID_CREDENTIALS")
    row.used_at = now
    row.save(update_fields=["used_at"])
    return row, None


def cancel(row):
    """이메일을 보내지 못한 코드. 횟수에는 그대로 세고 쓸 수는 없게 한다."""
    DeletionCode.objects.filter(pk=row.pk).update(code_hash="")


def end_all(user):
    """보낸 코드와 그 코드로 한 본인 확인을 모두 무효로 한다. 횟수에는 그대로 센다."""
    DeletionCode.objects.filter(user=user).update(code_hash="")
