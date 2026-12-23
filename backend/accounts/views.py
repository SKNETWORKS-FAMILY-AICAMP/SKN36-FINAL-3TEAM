from django.middleware.csrf import get_token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class CsrfView(APIView):
    """GET /auth/csrf: 화면이 저장 요청에 쓸 CSRF 쿠키를 보낸다."""

    permission_classes = [AllowAny]

    def get(self, request):
        get_token(request._request)
        return Response(status=204)
