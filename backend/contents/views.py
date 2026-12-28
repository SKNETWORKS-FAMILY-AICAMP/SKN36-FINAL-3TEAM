"""콘텐츠 목록과 상세 조회."""

from django.conf import settings
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError, PageSerializer

from . import member_catalog


# 운영 동작 ID와 저장소 연결이 확인되기 전까지 로컬 통합 검증에만 사용한다.
FOOTWORK = {
    "motionId": "reformer-001",
    "name": "Footwork (Parallel Heels)",
    "apparatus": "reformer",
}


DEMO_SOURCES = {
    "reformer-001": {
        "title": "Synthetic Reformer Manual",
        "edition": "Demo v1",
        "pageStart": 3,
        "pageEnd": 4,
    },
}


class ContentQuerySerializer(PageSerializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=200)


class ContentListView(APIView):
    """GET /contents: 연습에서 선택할 수 있는 콘텐츠 목록."""

    def get(self, request):
        query = ContentQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = query.validated_data["page"]
        page_size = query.validated_data["pageSize"]
        if member_catalog.configured():
            return Response(member_catalog.list_published(
                page, page_size, query.validated_data.get("q", "")
            ))
        if not settings.DEBUG:
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE")
        motions = [FOOTWORK]
        keyword = query.validated_data.get("q", "").casefold()
        if keyword:
            motions = [
                motion for motion in motions
                if keyword in motion["name"].casefold() or keyword in motion["motionId"].casefold()
            ]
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
        if member_catalog.configured():
            motion = member_catalog.get_published(motion_id)
            if motion is None:
                raise NotFound()
            return Response({**motion, "videoUrl": None})
        if not settings.DEBUG:
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE")
        if motion_id != FOOTWORK["motionId"]:
            raise NotFound()
        detail = {**FOOTWORK, "videoUrl": None}
        source = DEMO_SOURCES.get(motion_id) if settings.CONTENT_DEMO_SOURCE else None
        if source is not None:
            detail["source"] = source
        return Response(detail)
