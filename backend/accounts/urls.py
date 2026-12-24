from django.urls import path

from . import views

# 앞에 /api/v1/이 붙는다.
urlpatterns = [
    path("auth/csrf", views.CsrfView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/session", views.SessionView.as_view()),
    path("auth/google/start", views.start_google_login),
    path("auth/google/callback", views.finish_google_login, name="google_callback"),
    path("auth/google/signup", views.GoogleSignupView.as_view()),
    path("consents/current", views.CurrentConsentsView.as_view()),
    path("consents", views.ConsentsView.as_view()),
    path("me/consents", views.MyConsentsView.as_view()),
    path("me/consents/recording_ai/withdraw", views.WithdrawRecordingView.as_view()),
    path("me/settings", views.SettingsView.as_view()),
    path("me/deletion", views.DeletionView.as_view()),
    path("me/deletion/email-code", views.DeletionEmailCodeView.as_view()),
    path("me/deletion/reauth", views.DeletionReauthView.as_view()),
    path("me/deletion/cancel", views.DeletionCancelView.as_view()),
]
