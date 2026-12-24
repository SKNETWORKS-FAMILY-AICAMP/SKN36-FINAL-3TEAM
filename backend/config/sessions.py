from django.conf import settings
from django.contrib.sessions.backends.base import UpdateError
from django.contrib.sessions.backends.db import SessionStore as DjangoSessionStore
from django.contrib.sessions.exceptions import SessionInterrupted
from django.contrib.sessions.middleware import SessionMiddleware as DjangoSessionMiddleware
from django.db.models.functions import Now
from django.http import JsonResponse
from django.utils.cache import patch_vary_headers

from .api import API_PREFIX, error_body

ADMIN_PATH = "/api/v1/admin"
ADMIN_COOKIE = "admin_sessionid"
KIND = "kind"  # 세션 종류를 적는 칸. 관리자 세션에만 ADMIN을 적는다.
ADMIN = "admin"


def is_admin_path(path):
    return path == ADMIN_PATH or path.startswith(ADMIN_PATH + "/")


class SessionStore(DjangoSessionStore):
    """바뀐 것이 없는 세션은 만료 시각만 저장한다. (settings.py의 SESSION_ENGINE)

    Django는 조회만 한 요청도 처음에 읽은 세션을 통째로 다시 저장한다. 그러면 그사이에
    다른 요청이 저장한 탈퇴 본인 확인이나 Google 로그인 상태가 사라진다.
    """

    def save(self, must_create=False):
        if must_create or self.session_key is None:
            return super().save(must_create)
        values = {"expire_date": self.get_expiry_date()}
        if self.modified:
            values["session_data"] = self.encode(self._get_session())
        # 처리하는 동안 로그아웃했거나 만료된 세션은 늦게 끝난 요청이 되살리지 않는다.
        # 확인과 저장 사이에 만료되지 않도록 한 SQL에서 DB의 시각으로 확인하면서 저장한다.
        alive = self.model.objects.filter(session_key=self.session_key, expire_date__gt=Now())
        if not alive.update(**values):
            raise UpdateError


class SessionMiddleware(DjangoSessionMiddleware):
    """관리자 API와 나머지가 서로 다른 세션 쿠키를 쓰게 한다.

    관리자 쿠키는 관리자 API 주소에만 보내지고, 관리자 API는 회원 쿠키를 읽지 않는다.
    쿠키에 다른 종류의 세션이 들어 있으면 그 세션은 쓰지도 끝내지도 않고, 쿠키만 지운다.

    요청을 처리하는 동안 다른 기기에서 로그아웃시켰으면 401을 보낸다.
    Django는 이때 400 화면을 보내서, 화면이 로그인이 끊긴 것을 알 수 없다.

    API 응답에는 모두 no-store를 붙여 브라우저나 중간 서버에 저장되지 않게 한다.
    """

    def process_request(self, request):
        is_admin = is_admin_path(request.path_info)
        if is_admin:
            request.session = self.SessionStore(request.COOKIES.get(ADMIN_COOKIE))
        else:
            super().process_request(request)
        if request.session.session_key and (request.session.get(KIND) == ADMIN) != is_admin:
            # 빈 세션으로 바꾸면 응답할 때 쿠키가 지워지고, DB의 원래 세션은 그대로 남는다.
            request.session = self.SessionStore()

    def process_response(self, request, response):
        is_api = request.path.startswith(API_PREFIX)
        try:
            if is_admin_path(request.path_info):
                response = self.save_admin_session(request, response)
            else:
                response = super().process_response(request, response)
        except SessionInterrupted:
            if not is_api:
                raise
            response = JsonResponse(error_body("AUTH_REQUIRED", "Login is required."), status=401)
        if is_api:
            # max-age를 함께 보내면 0이어도 CloudFront가 400, 403 같은 오류를 저장할 수 있어 넣지 않는다.
            response.headers["Cache-Control"] = "private, no-store"
        return response

    def save_admin_session(self, request, response):
        patch_vary_headers(response, ("Cookie",))
        session = request.session
        if session.is_empty():
            if ADMIN_COOKIE in request.COOKIES:
                response.delete_cookie(ADMIN_COOKIE, path=ADMIN_PATH, samesite="Strict")
        # 바뀌었을 때만 저장한다. 자동 새로고침이 예전 활동 시각을 다시 저장하지 않게 한다.
        elif session.modified and response.status_code < 500:
            try:
                session.save()
            except UpdateError as error:
                raise SessionInterrupted("The admin session was ended.") from error
            # 만료 시각을 적지 않아 브라우저를 닫으면 지워진다. 실제 만료는 서버가 확인한다.
            response.set_cookie(
                ADMIN_COOKIE,
                session.session_key,
                path=ADMIN_PATH,
                secure=settings.SESSION_COOKIE_SECURE,
                httponly=True,
                samesite="Strict",
            )
        return response
