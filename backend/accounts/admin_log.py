"""관리자 활동 기록 (docs/policies/security.md 8장)"""

from .login_limits import get_ip
from .models import AdminLog


def write(
    action, success=True, *, admin=None, target=None, request=None, target_ref=None,
    result=None, operation_id=None,
):
    """기록을 한 줄 남긴다. 이름, 이메일, 검색어, 입력한 값은 넘기지 않는다.

    target은 Django 모델이고, target_ref는 외부 저장소의 (종류, ID)다.
    result를 주면 success 대신 그 값을 적는다. operation_id는 한 작업의 여러 줄을 묶는다.
    상태를 바꾸는 일과 같은 트랜잭션에서 불러야 둘 중 하나만 남지 않는다.
    """
    target_type, target_id = target_ref or ("", "")
    if target is not None:
        target_type, target_id = target._meta.model_name, str(target.pk)
    AdminLog.objects.create(
        admin=admin,
        action=action,
        target_type=target_type,
        target_id=target_id,
        result=result or (AdminLog.Result.SUCCESS if success else AdminLog.Result.FAILED),
        operation_id=operation_id,
        ip=str(get_ip(request)) if request else None,
    )
