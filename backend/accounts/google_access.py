"""공용 개발 서버에서 Google 로그인을 쓸 수 있는 계정 (docs/policies/security.md 1장)

GOOGLE_ALLOWED_ACCOUNTS에 적은 주소만 가입하고 로그인한다. 로컬과 운영은 제한하지 않는다.
목록이 없거나 하나라도 틀렸거나, 개발인지 운영인지 분명하지 않으면 아무도 쓸 수 없다.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .environment import get_environment, is_local


def is_limited():
    return not is_local() and get_environment() != "production"


def get_allowed():
    if get_environment() != "dev":
        return set()
    try:
        for address in settings.GOOGLE_ALLOWED_ACCOUNTS:
            validate_email(address)
            if "*" in address:  # *@example.com은 형식만 보면 맞는 주소다. 여러 주소를 허용한다는 뜻으로 적었을 것이다.
                raise ValidationError("wildcard")
    except ValidationError:
        return set()
    return {address.lower() for address in settings.GOOGLE_ALLOWED_ACCOUNTS}


def is_open():
    """Google 로그인을 시작할 수 있는지"""
    return not is_limited() or bool(get_allowed())


def allows(email):
    """email은 주인을 Google이 보증한 주소여야 한다 (google.py의 is_owned)"""
    return not is_limited() or (email or "").lower() in get_allowed()
