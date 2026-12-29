import os
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register
from django.core.checks.security.base import check_secret_key
from django.core.exceptions import ValidationError
from django.core.validators import DomainNameValidator

from . import environment, google, google_access, mailer
from .admin_otp import KeyUnavailable, get_cipher

POSTGRES_VALUES = ["POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_HOST", "POSTGRES_PORT"]
CALLBACK_PATH = "/api/v1/auth/google/callback"
SITES = "sites"  # 주소만 따로 확인할 때 쓰는 이름


@register(Tags.security, deploy=True)
def check_trusted_proxy_count(app_configs, **kwargs):
    """manage.py check --deploy를 실행할 때만 확인한다."""
    if settings.ALLAUTH_TRUSTED_PROXY_COUNT > 0:
        return []
    return [
        Warning(
            "TRUSTED_PROXY_COUNT가 0입니다. 프록시 뒤에서 이대로 배포하면 모든 회원이 같은 IP로 보입니다.",
            hint="서버 앞의 프록시 수를 .env에 적으세요. 프록시가 없으면 무시해도 됩니다.",
            id="accounts.W001",
        )
    ]


@register(Tags.security)
def check_otp_keys(app_configs, **kwargs):
    """서버나 명령을 실행할 때마다 확인한다. 값은 보여 주지 않는다.

    회원 기능까지 멈추지 않게 경고만 한다. 관리자 로그인은 admin_otp.py가 막는다.
    """
    if not settings.OTP_ENCRYPTION_KEYS:
        return []  # 관리자 기능을 쓰지 않는 개발 환경일 수 있다. 배포 전에는 아래에서 확인한다.
    try:
        get_cipher()
    except KeyUnavailable:
        return [
            Warning(
                "OTP_ENCRYPTION_KEYS의 형식이 틀렸습니다. 관리자 로그인이 막힙니다.",
                hint="backend/README.md의 방법으로 만든 키를 .env에 적으세요.",
                id="accounts.W002",
            )
        ]
    return []


@register(Tags.security, deploy=True)
def check_otp_keys_exist(app_configs, **kwargs):
    """manage.py check --deploy를 실행할 때만 확인한다."""
    if settings.OTP_ENCRYPTION_KEYS:
        return []
    return [
        Error(
            "OTP_ENCRYPTION_KEYS가 없습니다. 관리자 로그인과 등록이 막힙니다.",
            hint="backend/README.md의 방법으로 만든 키를 .env에 적으세요.",
            id="accounts.E001",
        )
    ]


@register(Tags.security)
def check_google(app_configs, **kwargs):
    """일부만 적었거나 돌아올 주소가 틀리면 알린다. 값은 보여 주지 않는다."""
    # 돌아올 주소는 AWS가 먼저 만든다(04-web.yaml). 주소만 있으면 아직 Google을 연결하지 않은 것이다.
    if not settings.GOOGLE_CLIENT_ID and not settings.GOOGLE_CLIENT_SECRET:
        return []
    try:
        url = urlsplit(settings.GOOGLE_CALLBACK_URL)
    except ValueError:  # "https://[" 같은 값. 다른 명령까지 멈추지 않게 경고로 알린다.
        url = urlsplit("")
    is_safe = url.scheme == "https" or (settings.DEBUG and url.scheme == "http")
    if google.is_ready() and is_safe and url.path == CALLBACK_PATH:
        return []
    return [
        Warning(
            "Google 로그인 설정이 빠졌거나 GOOGLE_CALLBACK_URL이 틀렸습니다.",
            hint="셋을 모두 적고, 주소는 /api/v1/auth/google/callback으로 끝나게 적으세요. 운영은 https만 됩니다.",
            id="accounts.W003",
        )
    ]


@register(Tags.security, deploy=True)
def check_email(app_configs, **kwargs):
    """manage.py check --deploy를 실행할 때만 확인한다."""
    if mailer.is_ready():
        return []
    return [
        Warning(
            "이메일을 보낼 수 없습니다. Google 회원이 탈퇴 본인 확인을 할 수 없습니다.",
            hint="APP_ENV, EMAIL_SENDER=ses, EMAIL_FROM, EMAIL_ALLOWED_RECIPIENTS를 적으세요. *는 운영에서만 됩니다.",
            id="accounts.W004",
        )
    ]


@register(Tags.security, deploy=True)
def check_google_access(app_configs, **kwargs):
    """manage.py check --deploy를 실행할 때만 확인한다."""
    if not google.is_ready() or google_access.is_open():
        return []
    return [
        Warning(
            "Google 로그인이 막혀 있습니다. 허용할 계정의 목록이나 서버의 종류(APP_ENV)가 없거나 틀렸습니다.",
            hint="개발 서버는 GOOGLE_ALLOWED_ACCOUNTS에 이메일 주소를 쉼표로 이어 적으세요. *는 쓸 수 없습니다.",
            id="accounts.W006",
        )
    ]


@register(Tags.security, deploy=True)
def check_test_data(app_configs, **kwargs):
    """manage.py check --deploy를 실행할 때만 확인한다."""
    if not settings.TEST_DATA_HOST and not settings.TEST_DATA_DB:
        return []
    return [
        Warning(
            "TEST_DATA_HOST나 TEST_DATA_DB가 있습니다. 테스트 회원과 가짜 기록을 만들 수 있는 서버로 보입니다.",
            hint="공용 개발 서버에서만 적습니다. 운영에서는 두 값을 모두 지우세요.",
            id="accounts.W005",
        )
    ]


def is_strong_key():
    """Django 기본 검사(50자 이상, 다른 글자 5개 이상)에 더해, 같은 묶음의 반복이나 순서대로 이어진 글자를 찾는다.

    이어진 세 글자의 간격을 모아 종류를 센다. 무작위로 만든 50자는 30가지를 넘고, "abcde" 반복은 3가지뿐이다.
    """
    key = settings.SECRET_KEY
    steps = [ord(after) - ord(before) for before, after in zip(key, key[1:], strict=False)]
    return not check_secret_key(None) and len(set(zip(steps, steps[1:], strict=False))) >= 30


def is_domain(host):
    """실제 도메인인지. https://, 포트, 경로, 끝의 점이 붙은 값과 localhost, IP는 아니다."""
    try:
        DomainNameValidator(accept_idna=False)(host)
    except ValidationError:
        return False
    return not host.endswith(".")


def is_real_callback():
    """ALLOWED_HOSTS(회원 사이트)에 적은 실제 도메인으로 만든 주소와 한 글자도 다르지 않아야 한다.

    그래서 계정 정보(user@), 포트, ?, #, 공백, 끝의 / 같은 것이 붙으면 모두 틀린 값이다.
    localhost와 IP는 ALLOWED_HOSTS에 있어도 받지 않는다.
    """
    return any(
        settings.GOOGLE_CALLBACK_URL == f"https://{host}{CALLBACK_PATH}" and is_domain(host)
        for host in settings.MEMBER_HOSTS
    )


@register(SITES, deploy=True)
def check_site_hosts(app_configs, **kwargs):
    """회원과 관리자의 주소를 나눌 수 있는지. manage.py check --deploy를 실행할 때만 확인한다.

    주소만 보려면 manage.py check --deploy --tag sites. AWS의 up-check가 쓴다.
    Google이나 이메일을 아직 연결하지 않아도 주소가 맞으면 통과한다.
    """
    sites = {"ALLOWED_HOSTS": settings.MEMBER_HOSTS, "ADMIN_HOSTS": settings.ADMIN_HOSTS}
    problems = []
    for name, hosts in sites.items():
        if not hosts:
            problems.append(f"{name}가 없습니다.")
        elif not all(map(is_domain, hosts)):
            problems.append(f"{name}에 도메인이 아닌 값이 있습니다. https://, 포트, 경로 없이 적어야 합니다.")
    if set(settings.ADMIN_HOSTS) & set(settings.MEMBER_HOSTS):
        problems.append("ADMIN_HOSTS와 ALLOWED_HOSTS에 같은 주소가 있습니다. 그 주소에서는 관리자 API가 막힙니다.")
    return [
        Error(
            problem,
            hint="ALLOWED_HOSTS에는 회원 사이트, ADMIN_HOSTS에는 관리자 사이트의 주소만 적으세요.",
            id="accounts.E004",
        )
        for problem in problems
    ]


@register(Tags.security, deploy=True)
def check_required_values(app_configs, **kwargs):
    """운영에 꼭 필요한 값이 빠졌거나 틀렸으면 배포를 멈춘다. 이름만 보여 주고 값은 보여 주지 않는다.

    manage.py check --deploy를 실행할 때만 확인한다. 서버를 켤 때는 확인하지 않는다.
    """
    values = {
        "DJANGO_DEBUG=False": not settings.DEBUG,
        "DJANGO_SECRET_KEY(무작위로 만든 50자 이상)": is_strong_key(),
        "ALLOWED_HOSTS": settings.MEMBER_HOSTS,
        # 프록시가 정말 없으면 0이라고 적는다. 적지 않은 것과 구분한다.
        **{name: os.environ.get(name) for name in ["TRUSTED_PROXY_COUNT", *POSTGRES_VALUES]},
        "POSTGRES_SSLROOTCERT(있는 파일)": Path(settings.POSTGRES_SSLROOTCERT).is_file(),
        "GOOGLE_CLIENT_ID": settings.GOOGLE_CLIENT_ID,
        "GOOGLE_CLIENT_SECRET": settings.GOOGLE_CLIENT_SECRET,
        "GOOGLE_CALLBACK_URL(ALLOWED_HOSTS의 https 주소)": is_real_callback(),
        # 형식이 틀리면 위의 검사가 경고한다. 경고만으로는 배포가 멈추지 않는다.
        "OTP_ENCRYPTION_KEYS": settings.OTP_ENCRYPTION_KEYS and not check_otp_keys(None),
        "APP_ENV(dev나 production. production이면 TEST_DATA_*가 없어야 함)": environment.get_environment(),
        "EMAIL_SENDER=ses": settings.EMAIL_SENDER == "ses",
        "EMAIL_FROM": settings.DEFAULT_FROM_EMAIL,
        "EMAIL_ALLOWED_RECIPIENTS": settings.EMAIL_ALLOWED_RECIPIENTS,
        "RECORDING_STORAGE=s3": settings.RECORDING_STORAGE == "s3",
    }
    errors = []
    if missing := [name for name, value in values.items() if not value]:
        errors.append(
            Error(
                f"운영에 필요한 환경변수가 없거나 틀렸습니다: {', '.join(missing)}",
                hint="backend/README.md의 '운영 설정'을 보고 서버의 환경변수에 적으세요.",
                id="accounts.E002",
            )
        )
    if settings.ALLAUTH_TRUSTED_PROXY_COUNT > 0 and not settings.SECURE_PROXY_SSL_HEADER:
        errors.append(
            Error(
                "프록시가 있는데 TRUST_PROTO_HEADER가 True가 아닙니다. HTTPS로 끝없이 옮겨져 접속할 수 없습니다.",
                hint="앞단 서버가 X-Forwarded-Proto를 항상 새로 덮어쓰는지 확인한 뒤 True로 적으세요.",
                id="accounts.E003",
            )
        )
    return errors
