"""관리자 활동 기록 (docs/policies/security.md 8장)"""

from .login_limits import get_ip
from .models import AdminLog


def write(action, success=True, *, admin=None, target=None, request=None):
    """기록을 한 줄 남긴다. 이름, 이메일, 검색어, 입력한 값은 넘기지 않는다.

    target은 기록할 대상(모델). 종류와 번호만 적는다. 서버 명령이면 admin과 request를 비운다.
    상태를 바꾸는 일과 같은 트랜잭션에서 불러야 둘 중 하나만 남지 않는다.
    """
    AdminLog.objects.create(
        admin=admin,
        action=action,
        target_type=target._meta.model_name if target else "",
        target_id=str(target.pk) if target else "",
        result=AdminLog.Result.SUCCESS if success else AdminLog.Result.FAILED,
        ip=str(get_ip(request)) if request else None,
    )
