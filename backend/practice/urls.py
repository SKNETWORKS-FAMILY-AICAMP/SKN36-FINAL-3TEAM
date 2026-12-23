from django.urls import path

from . import views

# 앞에 /api/v1/이 붙는다.
urlpatterns = [
    path("me/dashboard", views.DashboardView.as_view()),
    # TODO(PENDING): 제출, 상세, 다시 분석, 녹음 재생은 api.md 5장이 확정되면 추가
    path("practice/attempts", views.AttemptsView.as_view()),
]
