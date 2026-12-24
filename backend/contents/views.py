"""콘텐츠 목록과 상세 조회."""

from django.conf import settings
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import PageSerializer


# 운영 동작 ID와 저장소 연결이 확인되기 전까지 로컬 통합 검증에만 사용한다.
FOOTWORK = {
    "motionId": "reformer-001",
    "name": "Footwork (Parallel Heels)",
    "apparatus": "reformer",
}


class ContentListView(APIView):
    """GET /contents: 연습에서 선택할 수 있는 콘텐츠 목록."""

    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = query.validated_data["page"]
        page_size = query.validated_data["pageSize"]
        motions = [FOOTWORK] if settings.DEBUG else []
        start = (page - 1) * page_size
        return Response(
            {
                "items": motions[start : start + page_size],
                "page": page,
                "pageSize": page_size,
                "total": len(motions),
            }
        )


class ContentDetailView(APIView):
    """GET /contents/{motion_id}: 동작 하나의 상세 정보."""

    def get(self, request, motion_id):
        if not settings.DEBUG or motion_id != FOOTWORK["motionId"]:
            raise NotFound()
        return Response({**FOOTWORK, "videoUrl": None})
