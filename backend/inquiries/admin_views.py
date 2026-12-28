from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from accounts import admin_auth, admin_log
from accounts.admin_views import find_or_404
from config.api import ApiError, PageSerializer

from .models import Inquiry
from .views import describe


class ReplyInput(serializers.Serializer):
    answer = serializers.CharField(max_length=2000, trim_whitespace=True)


def describe_for_admin(inquiry):
    return {
        **describe(inquiry),
        "userId": str(inquiry.user_id),
        "answeredAt": inquiry.answered_at.isoformat() if inquiry.answered_at else None,
    }


class AdminInquiryListView(admin_auth.AdminView):
    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = query.validated_data["page"]
        size = query.validated_data["pageSize"]
        start = (page - 1) * size
        inquiries = Inquiry.objects.all()
        body = {
            "items": [describe_for_admin(item) for item in inquiries[start:start + size]],
            "page": page,
            "pageSize": size,
            "total": inquiries.count(),
        }
        admin_auth.save_log(self, "inquiry_list")
        return Response(body)


class AdminInquiryDetailView(admin_auth.AdminView):
    def get(self, request, inquiry_id):
        inquiry = find_or_404(self, "inquiry_view", Inquiry.objects.all(), inquiry_id)
        admin_auth.save_log(self, "inquiry_view", target=inquiry)
        return Response(describe_for_admin(inquiry))


class AdminInquiryReplyView(admin_auth.AdminView):
    def post(self, request, inquiry_id):
        form = ReplyInput(data=request.data)
        form.is_valid(raise_exception=True)
        with admin_auth.lock_request(self):
            inquiry = get_object_or_404(Inquiry.objects.select_for_update(), pk=inquiry_id)
            if inquiry.answer or inquiry.answered_at is not None:
                raise ApiError(409, "INVALID_STATE", details={"reason": "already_answered"})
            inquiry.answer = form.validated_data["answer"]
            inquiry.answered_at = timezone.now()
            inquiry.answered_by = request.user
            inquiry.save(update_fields=["answer", "answered_at", "answered_by"])
            admin_log.write("inquiry_reply", admin=request.user, target=inquiry, request=request)
        return Response(describe_for_admin(inquiry))
