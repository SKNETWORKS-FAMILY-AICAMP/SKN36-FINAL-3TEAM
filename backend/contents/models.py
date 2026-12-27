from django.db import models
from django.db.models import Q


class Faq(models.Model):
    question_en = models.CharField(max_length=300)
    answer_en = models.TextField()
    question_ko = models.CharField(max_length=300, blank=True)
    answer_ko = models.TextField(blank=True)
    question_zh = models.CharField(max_length=300, blank=True)
    answer_zh = models.TextField(blank=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "contents_faq"
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(question_en="") & ~Q(answer_en=""), name="faq_english_required"
            ),
            models.CheckConstraint(
                condition=Q(question_ko="", answer_ko="") | (~Q(question_ko="") & ~Q(answer_ko="")),
                name="faq_korean_pair",
            ),
            models.CheckConstraint(
                condition=Q(question_zh="", answer_zh="") | (~Q(question_zh="") & ~Q(answer_zh="")),
                name="faq_chinese_pair",
            ),
        ]
