from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, Warning, register

from . import google, mailer
from .admin_otp import KeyUnavailable, get_cipher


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
    names = ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_CALLBACK_URL"]
    if not any(getattr(settings, name) for name in names):
        return []
    url = urlsplit(settings.GOOGLE_CALLBACK_URL)
    is_safe = url.scheme == "https" or (settings.DEBUG and url.scheme == "http")
    if google.is_ready() and is_safe and url.path == "/api/v1/auth/google/callback":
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
            hint="EMAIL_SENDER=smtp와 EMAIL_로 시작하는 나머지 값을 적으세요. console은 개발용입니다.",
            id="accounts.W004",
        )
    ]
