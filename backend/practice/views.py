"""마이페이지와 연습 기록 API (docs/policies/api.md 4장)

권한을 적지 않았으므로 로그인하고 약관에 동의한 회원만 쓸 수 있다.
"""

from django.http import FileResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError, PageSerializer

from . import audio, recordings, records, storage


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


@method_decorator(never_cache, name="dispatch")
class RecordingUrlView(APIView):
    """GET /practice/attempts/{attemptId}/recording-url: 보관한 내 녹음을 들을 임시 주소"""

    def get(self, request, attempt_id):
        return Response(recordings.get_play_url(request.user, attempt_id))


@method_decorator(never_cache, name="dispatch")
class LocalRecordingView(APIView):
    """GET /dev/recordings: 위에서 준 개발용 주소. 운영과 S3에서는 항상 404"""

    permission_classes = [AllowAny]

    def get(self, request):
        name = storage.read_token(request.query_params.get("token", ""))
        if name is None or not storage.is_ready():
            raise ApiError(404, "NOT_FOUND")
        try:
            file = storage.get().open(name)
        except FileNotFoundError:
            raise ApiError(404, "NOT_FOUND") from None
        return FileResponse(file, content_type=audio.CONTENT_TYPES[name.rpartition(".")[2]])
