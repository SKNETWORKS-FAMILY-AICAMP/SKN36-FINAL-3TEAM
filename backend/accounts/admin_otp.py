"""관리자 OTP 비밀 키의 암호화, 등록, 번호 확인 (docs/policies/security.md 2장)

번호 계산은 django-otp를 쓴다. django-otp의 기본 테이블은 비밀 키를 암호화하지 않으므로 쓰지 않는다.
"""

import json
import secrets
import time

from allauth.usersessions.models import UserSession
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django_otp.oath import TOTP

from .models import AdminOtp

KEY_BYTES = 20  # 인증 앱이 공통으로 받는 길이 (SHA-1, 160비트)
TOLERANCE = 1  # 휴대폰 시계가 조금 틀려도 되게 앞뒤 30초의 번호도 받는다.


class KeyUnavailable(Exception):
    """암호화 키가 없거나 틀렸거나, 저장된 값을 풀 수 없다. 이때는 인증하거나 저장하지 않는다."""


# ----- 암호화 -----


def get_cipher():
    try:
        return MultiFernet([Fernet(key) for key in settings.OTP_ENCRYPTION_KEYS])
    except ValueError as error:  # 키가 하나도 없거나 형식이 틀림
        raise KeyUnavailable("OTP_ENCRYPTION_KEYS is missing or invalid.") from error


def encrypt(user, key):
    """관리자 번호를 함께 넣어, 암호문을 다른 관리자의 줄로 옮겨도 쓸 수 없게 한다."""
    data = json.dumps({"user": user.pk, "key": key.hex()})
    return get_cipher().encrypt(data.encode()).decode()


def decrypt(otp):
    cipher = get_cipher()
    try:
        data = json.loads(cipher.decrypt(otp.secret))
    except InvalidToken as error:
        raise KeyUnavailable("The stored OTP secret cannot be decrypted.") from error
    if data["user"] != otp.user_id:
        raise KeyUnavailable("The stored OTP secret belongs to another admin.")
    return bytes.fromhex(data["key"])


# ----- 번호 확인 -----


def new_key():
    return secrets.token_bytes(KEY_BYTES)


def find_step(key, code, after=-1):
    """맞는 번호면 그 번호의 순서, 아니면 None. after까지의 번호는 이미 쓴 것으로 본다."""
    totp = TOTP(key)
    totp.time = time.time()
    if totp.verify(int(code), TOLERANCE, after + 1):
        return totp.t()
    return None


def check_code(otp, code):
    """번호를 확인하고 결과를 저장한다. otp는 select_for_update()로 잠근 줄이어야 한다.

    잠그지 않으면 같은 번호를 동시에 보냈을 때 두 번 통과할 수 있다.
    """
    step = find_step(decrypt(otp), code, otp.last_step)
    if step is None:
        otp.failures += 1
    else:
        otp.last_step = step
        otp.failures = 0
    otp.save(update_fields=["last_step", "failures"])
    return step is not None


# ----- 등록과 해제. 서버 명령에서만 부른다 -----


def register(user, key, step):
    """번호 확인까지 끝난 키를 저장한다. 확인할 때 쓴 번호로는 로그인할 수 없다."""
    return AdminOtp.objects.create(user=user, secret=encrypt(user, key), last_step=step)


def remove(user):
    """기존 키를 지우고 그 관리자의 모든 세션을 끝낸다."""
    AdminOtp.objects.filter(user=user).delete()
    for listed in UserSession.objects.filter(user=user):
        listed.end()
