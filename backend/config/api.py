"""/api/v1 API가 함께 쓰는 로그인 확인과 오류 형식 (docs/policies/api.md 1장)"""

from django.core.exceptions import PermissionDenied, RequestDataTooBig, SuspiciousOperation
from django.http import Http404, JsonResponse
from django.views.defaults import server_error
from rest_framework import authentication, exceptions, parsers, serializers
from rest_framework.response import Response

API_PREFIX = "/api/v1/"


class ApiError(exceptions.APIException):
    """화면에 code로 알려 줄 오류

    예: raise ApiError(409, "INVALID_STATE")
    """

    def __init__(self, status, code, message="", details=None):
        super().__init__(message or code)
        self.status_code = status
        self.code = code
        self.details = details


# ----- 로그인과 CSRF 확인 -----


class SessionAuthentication(authentication.SessionAuthentication):
    """Django 세션으로 회원을 확인한다.

    DRF는 로그인한 요청만 CSRF를 검사한다.
    여기서는 로그인, 가입처럼 로그인하기 전의 요청도 검사한다.
    API에서 authentication_classes를 비우면 이 검사도 빠지므로 비우지 않는다.
    """

    def authenticate(self, request):
        self.enforce_csrf(request)
        user = request._request.user
        return (user, None) if user.is_authenticated else None

    def enforce_csrf(self, request):
        try:
            super().enforce_csrf(request)
        except exceptions.PermissionDenied as error:
            raise ApiError(403, "CSRF_FAILED", str(error.detail)) from error

    def authenticate_header(self, request):
        # 이 값이 있어야 로그인하지 않은 요청에 403이 아니라 401을 보낸다.
        return "Session"


# ----- 요청 본문 -----


class JSONParser(parsers.JSONParser):
    """괄호가 수만 겹인 JSON도 서버 오류(500)가 아니라 틀린 JSON(400)으로 거절한다."""

    def parse(self, stream, media_type=None, parser_context=None):
        try:
            return super().parse(stream, media_type, parser_context)
        except RecursionError as error:
            raise exceptions.ParseError() from error


# ----- 목록 -----


class PageSerializer(serializers.Serializer):
    """목록 API의 쪽 번호. 범위를 벗어나면 400"""

    page = serializers.IntegerField(default=1, min_value=1, max_value=1_000_000)
    pageSize = serializers.IntegerField(default=20, min_value=1, max_value=100)


def make_page(rows, describe_all, page, page_size):
    """목록 API의 공통 응답 (api.md 1장). 범위를 벗어난 쪽은 빈 목록과 전체 개수를 보낸다.

    rows: 볼 수 있는 것만 고르고 순서를 정한 QuerySet
    describe_all: 이 쪽의 목록을 받아 보낼 값의 목록으로 바꾸는 함수
    """
    start = (page - 1) * page_size
    return {
        "items": describe_all(list(rows[start : start + page_size])),
        "page": page,
        "pageSize": page_size,
        "total": rows.count(),
    }


# ----- 오류 형식 -----


def error_body(code, message, details=None):
    return {"code": code, "message": message, "details": details}


def first_codes(codes):
    """{"language": ["required"]}를 {"language": "required"}로 줄인다."""
    if isinstance(codes, dict):
        return {field: first_codes(value) for field, value in codes.items()}
    if isinstance(codes, list):
        return next((first_codes(value) for value in codes if value), None)
    return codes


def describe(error):
    """오류를 (code, message, details)로 바꾼다."""
    if isinstance(error, ApiError):
        return error.code, str(error.detail), error.details
    if isinstance(error, exceptions.ValidationError):
        # DRF의 오류 문구에는 회원이 입력한 값이 들어갈 수 있어 종류만 보낸다.
        return "VALIDATION_ERROR", "Invalid input.", first_codes(error.get_codes())
    if isinstance(error, exceptions.ParseError):
        return "VALIDATION_ERROR", "Invalid request body.", None
    if isinstance(error, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        return "AUTH_REQUIRED", "Login is required.", None
    if isinstance(error, exceptions.PermissionDenied):
        return "FORBIDDEN", "Permission denied.", None
    if isinstance(error, exceptions.NotFound):
        return "NOT_FOUND", "Not found.", None
    if isinstance(error, exceptions.Throttled):
        return "RATE_LIMITED", "Too many requests.", None
    # 405, 415처럼 화면이 따로 구분하지 않는 오류
    return error.default_code.upper(), str(error.default_detail), None


def exception_handler(error, context):
    """DRF에서 난 오류를 공통 형식으로 보낸다. 예상하지 못한 오류는 아래 handler500이 맡는다."""
    if isinstance(error, Http404):
        error = exceptions.NotFound()
    elif isinstance(error, PermissionDenied):
        error = exceptions.PermissionDenied()
    # Django가 거절한 본문. 그대로 두면 공통 형식이 아니라 HTML을 보낸다.
    elif isinstance(error, RequestDataTooBig):
        error = ApiError(413, "REQUEST_TOO_LARGE", "Request body is too large.")
    elif isinstance(error, SuspiciousOperation):  # 필드나 파일이 너무 많음
        error = exceptions.ParseError()
    if not isinstance(error, exceptions.APIException):
        return None

    headers = {}
    if getattr(error, "auth_header", None):
        headers["WWW-Authenticate"] = error.auth_header
    if getattr(error, "wait", None):
        headers["Retry-After"] = str(error.wait)

    return Response(
        error_body(*describe(error)), status=error.status_code, headers=headers
    )


def handler500(request):
    """DEBUG=False일 때만 쓰인다. 오류의 종류와 위치는 서버 로그에만 남는다. (logs.py)"""
    if request.path.startswith(API_PREFIX):
        return JsonResponse(error_body("SERVER_ERROR", "Server error."), status=500)
    return server_error(request)
