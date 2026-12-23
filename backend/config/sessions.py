from django.contrib.sessions.exceptions import SessionInterrupted
from django.contrib.sessions.middleware import SessionMiddleware as DjangoSessionMiddleware
from django.http import JsonResponse

from .api import API_PREFIX, error_body


class SessionMiddleware(DjangoSessionMiddleware):
    """요청을 처리하는 동안 다른 기기에서 로그아웃시켰으면 401을 보낸다.

    Django는 이때 400 화면을 보내서, 화면이 로그인이 끊긴 것을 알 수 없다.
    """

    def process_response(self, request, response):
        try:
            return super().process_response(request, response)
        except SessionInterrupted:
            if not request.path.startswith(API_PREFIX):
                raise
            return JsonResponse(error_body("AUTH_REQUIRED", "Login is required."), status=401)
