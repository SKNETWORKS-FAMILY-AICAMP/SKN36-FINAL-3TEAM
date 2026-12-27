from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User

from .models import Faq


class FaqQuerySerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=User.Language.choices, required=False)


class FaqListView(APIView):
    def get(self, request):
        query = FaqQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        language = query.validated_data.get("language", request.user.language)
        items = []
        for faq in Faq.objects.all():
            question = getattr(faq, f"question_{language}")
            answer = getattr(faq, f"answer_{language}")
            if not question or not answer:
                question, answer = faq.question_en, faq.answer_en
            items.append({"id": str(faq.pk), "question": question, "answer": answer})
        return Response({"items": items})
