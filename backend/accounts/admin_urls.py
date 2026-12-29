from django.urls import path

from contents.admin_catalog import AdminContentDetailView, AdminContentListView
from contents.admin_faq import AdminFaqDetailView, AdminFaqListView
from inquiries.admin_views import AdminInquiryDetailView, AdminInquiryListView, AdminInquiryReplyView

from . import admin_views
from .admin_overview import AdminOverviewView

# 앞에 /api/v1/admin/이 붙는다.
urlpatterns = [
    path("auth/login", admin_views.AdminLoginView.as_view()),
    path("auth/otp", admin_views.AdminOtpView.as_view()),
    path("auth/session", admin_views.AdminSessionView.as_view()),
    path("auth/logout", admin_views.AdminLogoutView.as_view()),
    path("overview", AdminOverviewView.as_view()),
    path("contents", AdminContentListView.as_view()),
    path("contents/<slug:motion_id>", AdminContentDetailView.as_view()),
    path("faqs", AdminFaqListView.as_view()),
    path("faqs/<int:faq_id>", AdminFaqDetailView.as_view()),
    path("inquiries", AdminInquiryListView.as_view()),
    path("inquiries/<int:inquiry_id>", AdminInquiryDetailView.as_view()),
    path("inquiries/<int:inquiry_id>/reply", AdminInquiryReplyView.as_view()),
    path("members/search", admin_views.MemberSearchView.as_view()),
    path("members/<int:user_id>", admin_views.MemberView.as_view()),
    path("deletions", admin_views.DeletionsView.as_view()),
    path("deletions/<int:request_id>", admin_views.DeletionView.as_view()),
    path(
        "deletions/<int:request_id>/start",
        admin_views.RefusedDeletionView.as_view(action="deletion_start"),
    ),
    path(
        "deletions/<int:request_id>/retry",
        admin_views.RefusedDeletionView.as_view(action="deletion_retry"),
    ),
]
