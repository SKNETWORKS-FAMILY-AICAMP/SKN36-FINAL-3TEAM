from django.http import HttpResponse
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView


class ApiNotFoundView(APIView):
    """/api/v1 아래의 없는 주소. HTML 대신 공통 오류 형식으로 답한다."""

    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        raise NotFound()


HEALTH_PATH = "/healthz"


def health_check(get_response):
    """로드밸런서의 상태 확인에 ok라고 답하는 미들웨어. settings.py의 MIDDLEWARE 맨 앞에 둔다.

    로드밸런서는 서버의 내부 IP로 물어봐서, 허용한 주소와 HTTPS를 확인하기 전에 답해야 한다.
    이 주소 하나만 확인을 거치지 않는다. 요청의 내용, 세션, DB는 보지 않는다.
    DB까지 확인하면 DB가 잠깐 끊겼을 때 모든 서버가 한꺼번에 빠진다.
    """

    def middleware(request):
        if request.path == HEALTH_PATH and request.method in ("GET", "HEAD"):
            return HttpResponse("ok", content_type="text/plain", headers={"Cache-Control": "no-store"})
        return get_response(request)

    return middleware
