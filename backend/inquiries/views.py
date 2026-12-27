from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.auth import lock_request
from config.api import PageSerializer

from .models import Inquiry


class InquiryInput(serializers.Serializer):
    body = serializers.CharField(max_length=2000, trim_whitespace=True)


def describe(inquiry):
    return {
        "id": str(inquiry.pk),
        "body": inquiry.body,
        "createdAt": inquiry.created_at.isoformat(),
        "answer": inquiry.answer or None,
    }


class MemberInquiriesView(APIView):
    def get(self, request):
        query = PageSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        page = query.validated_data["page"]
        size = query.validated_data["pageSize"]
        start = (page - 1) * size
        inquiries = Inquiry.objects.filter(user=request.user)
        return Response({
            "items": [describe(item) for item in inquiries[start:start + size]],
            "page": page,
            "pageSize": size,
            "total": inquiries.count(),
        })

    def post(self, request):
        form = InquiryInput(data=request.data)
        form.is_valid(raise_exception=True)
        with lock_request(self):
            inquiry = Inquiry.objects.create(user=request.user, **form.validated_data)
        return Response(describe(inquiry), status=201)
