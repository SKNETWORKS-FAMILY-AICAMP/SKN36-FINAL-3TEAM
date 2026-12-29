from django.urls import path

from . import views

# 앞에 /api/v1/이 붙는다.
urlpatterns = [
    path("me/dashboard", views.DashboardView.as_view()),
    path("practice/attempts/<uuid:attempt_id>/recording-url", views.RecordingUrlView.as_view()),
    path("practice/attempts/<uuid:attempt_id>/recording", views.RecordingView.as_view()),
    path("practice/attempts", views.AttemptsView.as_view()),
    path("practice/attempts/<uuid:attempt_id>", views.AttemptView.as_view()),
    path("practice/attempts/<uuid:attempt_id>/retry", views.RetryView.as_view()),
]
