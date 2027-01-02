from django.db import models
from django.db.models import Q
from pgvector.django import VectorField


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


class ManualDocument(models.Model):
    """교재의 동작 하나나 공통 안내 하나. 챗봇 답변에는 항상 full_text 전체를 쓴다."""

    class Manual(models.TextChoices):
        MAT = "mat"
        REFORMER = "reformer"

    class Kind(models.TextChoices):
        EXERCISE = "exercise"
        GUIDE = "guide"

    id = models.CharField(max_length=64, primary_key=True)  # 동작은 승인된 동작 ID
    manual = models.CharField(max_length=10, choices=Manual)
    kind = models.CharField(max_length=10, choices=Kind)
    title = models.CharField(max_length=200)
    chapter = models.CharField(max_length=200, blank=True)
    page_start = models.PositiveIntegerField()
    page_end = models.PositiveIntegerField()
    sections = models.JSONField()
    practical_checks = models.JSONField(default=list, blank=True)
    spring = models.CharField(max_length=50, blank=True)
    footbar = models.CharField(max_length=50, blank=True)
    headrest = models.CharField(max_length=50, blank=True)
    full_text = models.TextField()
    source_sha256 = models.CharField(max_length=64)

    class Meta:
        db_table = "contents_manual_document"
        ordering = ["manual", "page_start"]


class SearchChunk(models.Model):
    """검색에만 쓰는 글. 전략(A/B/C)마다 따로 저장해 같은 질문으로 비교한다."""

    document = models.ForeignKey(ManualDocument, on_delete=models.CASCADE, related_name="chunks")
    strategy = models.CharField(max_length=1, choices=[(name, name) for name in "ABC"])
    part = models.CharField(max_length=10, choices=[(name, name) for name in ("full", "card", "movement", "teaching")])
    content = models.TextField()
    embedding = VectorField(dimensions=1024)  # bge-m3

    class Meta:
        db_table = "contents_search_chunk"
        constraints = [
            models.UniqueConstraint(fields=["document", "strategy", "part"], name="search_chunk_unique_part"),
        ]


class DocumentAlias(models.Model):
    document = models.ForeignKey(ManualDocument, on_delete=models.CASCADE, related_name="aliases")
    name = models.CharField(max_length=200)
    key = models.CharField(max_length=200, db_index=True)  # 대소문자, 문장 부호, 맨 앞의 The를 뺀 이름

    class Meta:
        db_table = "contents_document_alias"
        constraints = [models.UniqueConstraint(fields=["document", "key"], name="document_alias_unique_key")]


class ExerciseMuscle(models.Model):
    document = models.ForeignKey(ManualDocument, on_delete=models.CASCADE, related_name="muscles")
    role = models.CharField(max_length=12, choices=[(name, name) for name in ("primary", "assisting", "stabilising")])
    raw_text = models.TextField()

    class Meta:
        db_table = "contents_exercise_muscle"
        constraints = [models.UniqueConstraint(fields=["document", "role"], name="exercise_muscle_unique_role")]


class ExerciseLink(models.Model):
    """교재 문장이 다른 동작을 가리키는 관계."""

    from_document = models.ForeignKey(ManualDocument, on_delete=models.CASCADE, related_name="links")
    to_document = models.ForeignKey(ManualDocument, on_delete=models.CASCADE, related_name="+")
    link_type = models.CharField(
        max_length=12, choices=[(name, name) for name in ("regression", "progression", "alternative", "related")])
    source_text = models.TextField()

    class Meta:
        db_table = "contents_exercise_link"
        constraints = [
            models.UniqueConstraint(
                fields=["from_document", "to_document", "link_type"], name="exercise_link_unique_type"),
            models.CheckConstraint(
                condition=~Q(from_document=models.F("to_document")), name="exercise_link_not_self"),
        ]
