from django.conf import settings
from django.core.checks import Tags, Warning, register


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
