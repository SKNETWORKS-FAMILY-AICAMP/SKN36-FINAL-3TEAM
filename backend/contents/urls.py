"""콘텐츠 API 주소. 공통 /api/v1/ 아래에 등록한다."""

from django.urls import path

from .views import ContentDetailView, ContentListView


urlpatterns = [
    path("contents", ContentListView.as_view(), name="content-list"),
    path("contents/<str:motion_id>", ContentDetailView.as_view(), name="content-detail"),
]
