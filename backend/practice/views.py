"""마이페이지와 연습 기록 API (docs/policies/api.md 4장)

권한을 적지 않았으므로 로그인하고 약관에 동의한 회원만 쓸 수 있다.
"""

from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import PageSerializer

from . import records


class DashboardView(APIView):
    """GET /me/dashboard: 점수, 잔디, 이어서 하기"""

    def get(self, request):
        return Response(records.get_dashboard(request.user))


class AttemptsView(APIView):
    """GET /practice/attempts: 내 연습 기록"""

    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page, page_size = query.validated_data["page"], query.validated_data["pageSize"]
        return Response(records.get_attempt_list(request.user, page, page_size))
