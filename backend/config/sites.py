"""회원 사이트와 관리자 사이트의 주소마다 쓸 수 있는 API를 나눈다. (backend/README.md의 "회원·관리자 주소 나누기")

CloudFront(infra/aws/04-web.yaml)도 같은 규칙으로 막는다. 한쪽의 설정이 틀려도 다른 쪽이 막는다.
주소만 확인한다. 로그인, OTP, CSRF는 이 뒤에서 그대로 확인한다.
"""

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import JsonResponse
from django.http.request import split_domain_port

from .api import error_body
from .sessions import is_admin_path

COMMON_PATHS = {"/api/v1/auth/csrf"}  # 두 사이트가 함께 쓰는 API. CloudFront의 AdminApiOnly와 같아야 한다.


def is_allowed(host, path):
    # 두 목록에 모두 있는 주소는 잘못된 설정이다. 관리자 API가 열리지 않게 회원 주소로 본다.
    if host in settings.ADMIN_HOSTS and host not in settings.MEMBER_HOSTS:
        return is_admin_path(path) or path in COMMON_PATHS or not path.startswith("/api/")
    return not is_admin_path(path)


def separate_sites(get_response):
    """다른 사이트의 API면 없는 주소와 똑같이 404로 답하는 미들웨어. 세션과 DB를 읽기 전에 막는다."""

    def middleware(request):
        if settings.SEPARATE_SITES:
            try:
                host, _ = split_domain_port(request.get_host())
            except DisallowedHost:  # 허용하지 않은 주소. 지금처럼 CommonMiddleware가 400으로 거절한다.
                return get_response(request)
            if not is_allowed(host, request.path_info):
                headers = {"Cache-Control": "private, no-store"}
                return JsonResponse(error_body("NOT_FOUND", "Not found."), status=404, headers=headers)
        return get_response(request)

    return middleware
