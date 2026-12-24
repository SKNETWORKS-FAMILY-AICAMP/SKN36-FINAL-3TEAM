from django.urls import path

from . import admin_views

# 앞에 /api/v1/admin/이 붙는다.
urlpatterns = [
    path("auth/login", admin_views.AdminLoginView.as_view()),
    path("auth/otp", admin_views.AdminOtpView.as_view()),
    path("auth/session", admin_views.AdminSessionView.as_view()),
    path("auth/logout", admin_views.AdminLogoutView.as_view()),
]
