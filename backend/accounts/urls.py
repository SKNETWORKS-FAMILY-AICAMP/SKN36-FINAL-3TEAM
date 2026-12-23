from django.urls import path

from . import views

# 앞에 /api/v1/이 붙는다.
urlpatterns = [
    path("auth/csrf", views.CsrfView.as_view()),
]
