"""관리자의 회원 조회와 탈퇴 요청 조회 (docs/policies/api.md 7장)

회원을 바꾸거나 지우는 기능은 없다. 전사문, 교정 문장, 녹음 위치는 내보내지 않는다.
"""

from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from practice.records import count_attempts, get_scores_by_member

from .models import DeletionRequest, User

Status = DeletionRequest.Status

# TODO(PENDING): 삭제·보관 기준이 승인되고 실제 처리 기능을 만들면 참으로 바꿈.
#   이 값만 바꿔도 삭제되지는 않는다. (admin_views.RefusedDeletionView)
DELETION_APPROVED = False


def make_page(rows, describe_all, page, page_size):
    start = (page - 1) * page_size
    return {
        "items": describe_all(list(rows[start : start + page_size])),
        "page": page,
        "pageSize": page_size,
        "total": rows.count(),
    }


def get_up_id(user, is_erased):
    """Google 회원과 탈퇴가 끝난 회원의 username은 서버가 만든 값이라 보내지 않는다."""
    is_student = user.member_type == User.MemberType.STUDENT
    return user.username if is_student and not is_erased else None


# ----- 회원 -----


def find_members():
    """회원만. 관리자와, 권한을 해제해 회원 유형이 없는 예전 관리자 계정은 넣지 않는다."""
    open_request = DeletionRequest.objects.filter(user=OuterRef("pk")).exclude(
        status=Status.CANCELLED
    )
    return User.objects.filter(
        is_staff=False, is_superuser=False, member_type__in=User.MemberType.values
    ).annotate(deletion_status=Subquery(open_request.values("status")[:1]))


def search_members(keyword, member_type, page, page_size):
    """이메일이나 UP ID의 일부로 찾는다. 최근에 가입한 회원부터"""
    members = find_members()
    if member_type:
        members = members.filter(member_type=member_type)
    if keyword:
        # 탈퇴가 끝난 회원과 Google 회원의 username으로는 찾을 수 없다.
        up_id = Q(username__icontains=keyword, member_type=User.MemberType.STUDENT) & ~Q(
            deletion_requests__status=Status.COMPLETED
        )
        members = members.filter(Q(email__icontains=keyword) | up_id)
    return make_page(members.order_by("-date_joined", "-id"), describe_members, page, page_size)


def describe_members(members):
    """회원 수와 상관없이 기록은 한 번에 조회한다."""
    counts = count_attempts(members)
    scores = get_scores_by_member(members)
    return [
        {
            "userId": str(member.pk),
            "upId": get_up_id(member, member.deletion_status == Status.COMPLETED),
            "email": member.email or None,
            "memberType": member.member_type,
            "joinedAt": member.date_joined,
            "attemptCount": counts.get(member.pk, 0),
            "highestScore": scores[member.pk]["highestScore"],
            "latestScore": scores[member.pk]["latestScore"],
            "recentFiveAverage": scores[member.pk]["recentFiveAverage"],
            "deletionStatus": member.deletion_status,
        }
        for member in members
    ]


# ----- 탈퇴 요청 -----


def find_deletions():
    return DeletionRequest.objects.select_related("user")


def list_deletions(status, page, page_size):
    """취소한 요청도 넣는다. 최근 요청부터"""
    deletions = find_deletions()
    if status:
        deletions = deletions.filter(status=status)
    return make_page(
        deletions.order_by("-requested_at", "-id"),
        lambda rows: [describe_deletion(row) for row in rows],
        page,
        page_size,
    )


def describe_deletion(deletion):
    is_due = deletion.status == Status.RECEIVED and deletion.scheduled_at <= timezone.now()
    return {
        "requestId": str(deletion.pk),
        "userId": str(deletion.user_id),
        "upId": get_up_id(deletion.user, deletion.status == Status.COMPLETED),
        "email": deletion.user.email or None,
        "status": deletion.status,
        "requestedAt": deletion.requested_at,
        "scheduledAt": deletion.scheduled_at,
        "startedAt": deletion.started_at,
        "completedAt": deletion.completed_at,
        "isDue": is_due,  # 7일이 지났는지. 처리할 요청을 찾을 때만 쓴다.
        "canStart": is_due and DELETION_APPROVED,  # 지금 정말 시작할 수 있는지
    }


def describe_deletion_detail(deletion):
    # TODO(PENDING): 삭제·보관 기준이 승인되면 항목별 처리 결과(accounts_deletionitem) 추가. 그전에는 빈 배열
    return {**describe_deletion(deletion), "items": []}
