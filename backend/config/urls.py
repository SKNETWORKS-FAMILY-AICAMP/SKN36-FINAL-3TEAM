import json

from django.conf import settings
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from config.views import ApiNotFoundView
from inquiries.views import MemberInquiriesView
from contents.reformer_search import ReformerCorpusUnavailable, search_reformer


@ensure_csrf_cookie
def health(request):
    return JsonResponse({"status": "ok"})


@require_POST
def chat(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON."}, status=400)

    question = data.get("question") if isinstance(data, dict) else None
    if not isinstance(question, str) or not question.strip():
        return JsonResponse({"error": "Enter a question."}, status=400)
    if len(question) > 100:
        return JsonResponse({"error": "Use 100 characters or fewer."}, status=400)

    try:
        answer, sources = search_reformer(question)
    except ReformerCorpusUnavailable:
        return JsonResponse(
            {"error": "The local Reformer search data is unavailable."}, status=503
        )
    return JsonResponse({"answer": answer, "sources": sources})


urlpatterns = [
    path("api/health/", health),
    # 정식 API. 끝에 /를 붙이지 않는다. 기능별 주소는 각 폴더의 urls.py에 적는다.
    # 관리자 API는 쿠키와 로그인이 회원과 다르다. accounts/admin_auth.py를 쓴다.
    path("api/v1/admin/", include("accounts.admin_urls")),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("practice.urls")),
    path("api/v1/me/inquiries", MemberInquiriesView.as_view(), name="member-inquiries"),
    # 위에 없는 주소. 항상 /api/v1 주소의 마지막에 둔다.
    path("api/v1/", include("contents.urls")),
    re_path(r"^api/v1/", ApiNotFoundView.as_view()),
]

handler500 = "config.api.handler500"

# Django 기본 관리자 페이지(admin.site.urls)는 등록하지 않는다. OTP 없이 들어갈 수 있기 때문이다.

# 테스트용 챗봇 API는 개발 환경에서만 연다. 운영(DEBUG=False)에서는 404가 된다.
if settings.DEBUG:
    urlpatterns += [path("api/chat/", chat)]
