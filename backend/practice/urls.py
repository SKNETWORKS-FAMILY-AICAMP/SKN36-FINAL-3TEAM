from django.urls import path

from . import views

# 앞에 /api/v1/이 붙는다.
urlpatterns = [
    path("me/dashboard", views.DashboardView.as_view()),
    path("practice/attempts/<uuid:attempt_id>/recording-url", views.RecordingUrlView.as_view()),
    path("dev/recordings", views.LocalRecordingView.as_view()),
    # TODO(PENDING): 제출, 상세, 다시 분석은 api.md 5장이 확정되면 추가
    path("practice/attempts", views.AttemptsView.as_view()),
]
