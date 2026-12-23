import json

from django.conf import settings
from django.contrib import admin
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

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
]

# Django 기본 관리자 페이지와 테스트용 챗봇 API는 개발 환경에서만 연다.
# 운영(DEBUG=False)에서는 주소를 등록하지 않아 404가 된다.
if settings.DEBUG:
    urlpatterns += [
        path("admin/", admin.site.urls),
        path("api/chat/", chat),
    ]
