"""로그인 실패 횟수 제한 (docs/policies/security.md 1장)

비밀번호를 확인하기 전에 한 줄을 먼저 저장하고, 확인 중인 줄도 실패로 센다.
그래서 요청을 동시에 보내도 정한 횟수보다 많이 시도할 수 없다.
"""

import ipaddress
import logging
import math
import unicodedata
from dataclasses import dataclass
from datetime import timedelta

from allauth.account.adapter import get_adapter
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import Throttled

from config.api import ApiError

from .models import LoginAttempt

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Limit:
    count: int  # 이만큼 실패하면
    within: timedelta  # 이 시간 안에
    block: timedelta  # 마지막 실패부터 이 시간 동안 막는다.


# 추천값이며 팀 확인 전이다. 값만 바꾸면 된다. 마이그레이션은 필요 없다.
ID_LIMIT = Limit(5, timedelta(minutes=5), timedelta(minutes=5))
IP_LIMIT = Limit(30, timedelta(minutes=1), timedelta(minutes=1))

KEEP = timedelta(hours=1)  # 위 시간보다 길어야 한다.


# ----- ID와 IP를 원래 값 대신 HMAC으로 저장 -----


def make_key(kind, value):
    return salted_hmac(f"accounts.login.{kind}", value, algorithm="sha256").hexdigest()


def make_id_key(username, kind="id"):
    """대소문자나 전각 문자를 바꿔 횟수를 피하지 못하게 한다. 로그인 자체에는 쓰지 않는다."""
    return make_key(kind, unicodedata.normalize("NFKC", username).strip().casefold())


def get_ip(request):
    """allauth가 확인한 IP. 화면이 보낸 X-Forwarded-For는 설정한 프록시 수만큼만 믿는다.

    IP를 알 수 없으면 횟수를 셀 수 없으므로 비밀번호를 확인하지 않고 503으로 거절한다.
    프록시 설정이 틀렸거나 프록시를 거치지 않은 요청일 때 생긴다.
    """
    try:
        if settings.ALLAUTH_TRUSTED_PROXY_COUNT and not request.headers.get("X-Forwarded-For"):
            raise ValueError("no X-Forwarded-For")
        ip = ipaddress.ip_address(get_adapter().get_client_ip(request))
        if ip.version == 6 and ip.scope_id:  # 예: fe80::1%eth0. DB에 저장할 수 없다.
            raise ValueError("scoped address")
        return ip
    except (ValueError, PermissionDenied, ImproperlyConfigured) as error:
        # 들어온 값은 개인정보이거나 지어낸 값일 수 있어 로그에 남기지 않는다.
        logger.error("Login refused: client IP is unknown. Check TRUSTED_PROXY_COUNT.")
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Client IP is unknown.") from error


def make_ip_key(request, kind="ip"):
    ip = get_ip(request)
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        else:
            # IPv6는 한 사람이 주소를 아주 많이 쓸 수 있어 앞의 64비트로 묶는다.
            ip = ipaddress.ip_network((ip, 64), strict=False)
    return make_key(kind, str(ip))


# ----- 횟수 확인 -----


def lock(*keys):
    """같은 ID나 IP의 확인을 한 번에 하나씩 처리한다. 트랜잭션이 끝나면 풀린다."""
    numbers = {int.from_bytes(bytes.fromhex(key)[:8], signed=True) for key in keys}
    with connection.cursor() as cursor:
        for number in sorted(numbers):  # 순서가 같아야 서로 기다리다 멈추지 않는다.
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [number])


def get_wait(attempts, limit, now):
    """더 기다려야 하는 시간(초). 막히지 않았으면 0"""
    times = attempts.order_by("-id").values_list("created_at", flat=True)[: limit.count]
    if len(times) < limit.count or times[0] - times[limit.count - 1] > limit.within:
        return 0
    return max(0, math.ceil((times[0] + limit.block - now).total_seconds()))


@transaction.atomic
def begin_attempt(request, username, kind="id"):
    """막혔으면 429. 아니면 시도를 저장한다. 비밀번호를 확인하기 전에 부른다.

    kind가 다르면 횟수를 따로 센다. 회원은 id, 관리자는 admin(비밀번호)과 otp를 쓴다.
    IP 횟수는 모두 합쳐서 센다.
    """
    id_key, ip_key = make_id_key(username, kind), make_ip_key(request)
    lock(id_key, ip_key)
    now = timezone.now()
    wait = max(
        get_wait(LoginAttempt.objects.filter(id_key=id_key, counts_for_id=True), ID_LIMIT, now),
        get_wait(LoginAttempt.objects.filter(ip_key=ip_key), IP_LIMIT, now),
    )
    if wait:
        # 막힌 요청은 저장하지 않는다. 저장하면 막는 시간이 계속 늘어난다.
        raise Throttled(wait=wait)
    delete_old_attempts(now)
    return LoginAttempt.objects.create(id_key=id_key, ip_key=ip_key, created_at=now)


@transaction.atomic
def count_google_start(request):
    """같은 IP에서 Google 로그인을 너무 많이 시작했으면 429. 아니면 센다.

    시작할 때마다 세션이 DB에 생기므로 비밀번호 실패와 달리 모두 센다.
    횟수를 따로 세서, 많이 시작해도 같은 IP의 비밀번호 로그인은 막히지 않는다.
    """
    key = make_ip_key(request, "google")
    lock(key)
    now = timezone.now()
    if wait := get_wait(LoginAttempt.objects.filter(ip_key=key), IP_LIMIT, now):
        raise Throttled(wait=wait)
    delete_old_attempts(now)
    LoginAttempt.objects.create(id_key=key, ip_key=key, finished=True, counts_for_id=False, created_at=now)


@transaction.atomic
def finish_attempt(attempt, success):
    """비밀번호를 확인한 뒤 부른다. 부르지 못하고 끝나면 실패로 남는다."""
    lock(attempt.id_key)
    if not success:
        LoginAttempt.objects.filter(pk=attempt.pk).update(finished=True)
        return
    # 이 로그인보다 먼저 시작해 이미 끝난 실패만 ID 횟수에서 뺀다.
    # 확인 중이거나 나중에 시작한 시도는 그대로 세고, IP 횟수는 다시 시작하지 않는다.
    LoginAttempt.objects.filter(
        id_key=attempt.id_key, pk__lt=attempt.pk, finished=True
    ).update(counts_for_id=False)
    LoginAttempt.objects.filter(pk=attempt.pk).delete()


def delete_old_attempts(now):
    """오래된 줄을 100개까지 지운다. 다른 요청이 지우는 중인 줄은 건너뛴다."""
    old = LoginAttempt.objects.filter(created_at__lt=now - KEEP)
    ids = list(old.select_for_update(skip_locked=True).values_list("pk", flat=True)[:100])
    if ids:
        LoginAttempt.objects.filter(pk__in=ids).delete()
    return len(ids)


def delete_expired_attempts():
    """오래된 줄을 모두 지우고 개수를 돌려준다. 로그인을 막지 않게 100개씩 나눠 지운다."""
    now = timezone.now()
    total = 0
    while True:
        with transaction.atomic():
            count = delete_old_attempts(now)
        if not count:
            return total
        total += count
