from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response

from accounts import admin_auth, admin_log

from .models import Faq


class AdminFaqSerializer(serializers.ModelSerializer):
    id = serializers.CharField(read_only=True)

    class Meta:
        model = Faq
        fields = (
            "id", "question_en", "answer_en", "question_ko", "answer_ko",
            "question_zh", "answer_zh", "sort_order",
        )

    def validate(self, data):
        errors = {}
        for language in ("ko", "zh"):
            question = f"question_{language}"
            answer = f"answer_{language}"
            has_question = bool(data.get(question, getattr(self.instance, question, "")))
            has_answer = bool(data.get(answer, getattr(self.instance, answer, "")))
            if has_question != has_answer:
                errors[answer if has_question else question] = serializers.ErrorDetail(
                    "Enter both the question and the answer.", code="translation_pair_required"
                )
        if errors:
            raise serializers.ValidationError(errors)
        return data


class AdminFaqListView(admin_auth.AdminView):
    def get(self, request):
        items = AdminFaqSerializer(Faq.objects.all(), many=True).data
        admin_auth.save_log(self, "faq_list")
        return Response({"items": items})

    def post(self, request):
        serializer = AdminFaqSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with admin_auth.lock_request(self):
            faq = serializer.save()
            admin_log.write("faq_create", admin=request.user, target=faq, request=request)
        return Response(serializer.data, status=201)


class AdminFaqDetailView(admin_auth.AdminView):
    def patch(self, request, faq_id):
        with admin_auth.lock_request(self):
            faq = get_object_or_404(Faq.objects.select_for_update(), pk=faq_id)
            serializer = AdminFaqSerializer(faq, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            admin_log.write("faq_update", admin=request.user, target=faq, request=request)
        return Response(serializer.data)
