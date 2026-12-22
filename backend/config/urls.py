import json

from django.contrib import admin
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .reformer_retrieval import retrieve_sample_answer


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

    answer, sources = retrieve_sample_answer(question)
    return JsonResponse({"answer": answer, "sources": sources})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health),
    path("api/chat/", chat),
]