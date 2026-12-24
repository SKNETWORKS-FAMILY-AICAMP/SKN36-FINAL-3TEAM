"""관리자 API (docs/policies/api.md 7장)"""

from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from config.api import ApiError

from . import admin_auth, admin_members, auth
from .serializers import (
    AdminLoginSerializer,
    CodeSerializer,
    DeletionListSerializer,
    MemberSearchSerializer,
)
from .views import read


# ----- 로그인 -----


def session_info(request, user):
    return {
        "admin": {"id": str(user.pk), "displayName": user.first_name or f"Admin {user.pk}"},
        "expiresAt": admin_auth.get_end_time(request),
    }


class AdminLoginView(admin_auth.AdminView):
    """POST /admin/auth/login: 이메일과 비밀번호 확인"""

    permission_classes = [AllowAny]

    def post(self, request):
        data = read(AdminLoginSerializer, request.data)
        admin_auth.check_password(request._request, **data)
        return Response({"otpRequired": True})


class AdminOtpView(admin_auth.AdminView):
    """POST /admin/auth/otp: OTP 확인"""

    permission_classes = [admin_auth.PasswordPassed]

    def post(self, request):
        code = read(CodeSerializer, request.data)["code"]
        user = admin_auth.check_otp(request._request, code)
        return Response(session_info(request, user))


class AdminSessionView(admin_auth.AdminView):
    """GET /admin/auth/session: 로그인 상태"""

    def get(self, request):
        return Response(session_info(request, request.user))


class AdminLogoutView(admin_auth.AdminView):
    """POST /admin/auth/logout: 지금 기기만 로그아웃"""

    permission_classes = [admin_auth.PasswordPassed]

    def post(self, request):
        auth.end_session(request._request)
        return Response(status=204)


# ----- 회원과 탈퇴 요청. 조회도 모두 활동 기록에 남긴다 -----


def find_or_404(view, action, rows, pk):
    """없으면 실패로 기록하고 404. 입력한 번호는 기록하지 않는다."""
    row = rows.filter(pk=pk).first()
    if row is None:
        admin_auth.save_log(view, action, success=False)
        raise ApiError(404, "NOT_FOUND")
    return row


class MemberSearchView(admin_auth.AdminView):
    """POST /admin/members/search: 회원 목록과 검색

    이메일과 UP ID가 주소와 접속 로그에 남지 않게 검색어를 본문으로 받는다.
    """

    def post(self, request):
        data = read(MemberSearchSerializer, request.data)
        body = admin_members.search_members(
            data["keyword"], data["memberType"], data["page"], data["pageSize"]
        )
        admin_auth.save_log(self, "member_search")  # 검색어는 남기지 않는다.
        return Response(body)


class MemberView(admin_auth.AdminView):
    """GET /admin/members/{userId}: 회원 상세"""

    def get(self, request, user_id):
        member = find_or_404(self, "member_view", admin_members.find_members(), user_id)
        [body] = admin_members.describe_members([member])
        admin_auth.save_log(self, "member_view", target=member)
        return Response(body)


class DeletionsView(admin_auth.AdminView):
    """GET /admin/deletions: 탈퇴 요청 목록"""

    def get(self, request):
        data = read(DeletionListSerializer, request.query_params)
        body = admin_members.list_deletions(data["status"], data["page"], data["pageSize"])
        admin_auth.save_log(self, "deletion_list")
        return Response(body)


class DeletionView(admin_auth.AdminView):
    """GET /admin/deletions/{requestId}: 탈퇴 요청 상세"""

    def get(self, request, request_id):
        deletion = find_or_404(self, "deletion_view", admin_members.find_deletions(), request_id)
        body = admin_members.describe_deletion_detail(deletion)
        admin_auth.save_log(self, "deletion_view", target=deletion)
        return Response(body)


class RefusedDeletionView(admin_auth.AdminView):
    """POST /admin/deletions/{requestId}/start, /retry: 항상 거절하고 시도한 것만 기록한다."""

    # TODO(PENDING): 삭제·보관 기준이 승인되고 파일 저장소가 연결되면 실제 처리로 교체.
    #   회원 줄 → 탈퇴 요청 줄 순서로 잠그고, 상태와 7일을 다시 확인한 뒤 시작한다.
    action = None

    def post(self, request, request_id):
        deletion = find_or_404(self, self.action, admin_members.find_deletions(), request_id)
        admin_auth.save_log(self, self.action, success=False, target=deletion)
        raise ApiError(409, "INVALID_STATE", details={"reason": "not_approved"})
