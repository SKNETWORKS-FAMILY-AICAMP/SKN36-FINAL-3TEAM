"""교재 판본 테이블의 규칙과 판본 전환"""

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from contents.manual_revisions import (
    RevisionError, activate, can_reuse_embeddings, mark_verified, start_preparing, stop_preparing,
)
from contents.models import ManualDocument, ManualRevision

Status = ManualRevision.Status
MODEL = "bge-m3@sha256:aaa"


def add_revision(content="a", status=Status.DRAFT, **values):
    if status in (Status.VERIFIED, Status.ACTIVE, Status.RETIRED):
        values = {"verified_at": timezone.now(), "embedding_model": MODEL} | values
    if status in (Status.ACTIVE, Status.RETIRED):
        values.setdefault("activated_at", timezone.now())
    return ManualRevision.objects.create(**{
        "manual": "mat", "edition": "Demo", "source_sha256": "0" * 64, "content_sha256": content * 64,
        "documents": [], "status": status, **values})


class ManualRevisionTests(TestCase):
    """코드가 실수해도 DB가 막는 것"""

    def assert_refused(self, *args, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            add_revision(*args, **values)

    def test_new_revision_is_draft_without_approval(self):
        revision = ManualRevision.objects.get(pk=add_revision().pk)
        self.assertEqual((revision.status, revision.activated_at), (Status.DRAFT, None))
        self.assertEqual((revision.member_approved_at, revision.external_ai_approved_at), (None, None))

    def test_same_manual_is_saved_once(self):
        add_revision()
        self.assert_refused()
        add_revision("b")  # 같은 PDF라도 추출 결과가 다르면 새 판본이다.
        add_revision(manual="reformer")

    def test_one_active_and_one_next_for_each_manual(self):
        add_revision("a", Status.ACTIVE)
        add_revision("b", Status.PREPARING)  # 사용 중인 판본과 함께 있을 수 있다.
        for status in (Status.ACTIVE, Status.PREPARING, Status.VERIFIED):
            with self.subTest(status=status):
                self.assert_refused("c", status)
        add_revision("c", Status.VERIFIED, manual="reformer")
        add_revision("d", Status.RETIRED)
        add_revision("e", Status.RETIRED)

    def test_status_needs_its_record(self):
        for status, empty in ((Status.VERIFIED, {"verified_at": None}), (Status.ACTIVE, {"embedding_model": ""}),
                              (Status.ACTIVE, {"activated_at": None}), (Status.RETIRED, {"activated_at": None})):
            with self.subTest(status=status, empty=empty):
                self.assert_refused(status=status, **empty)


class SwitchTests(TestCase):
    """사용 중인 판본을 두고 새 판본을 준비한 뒤 전환한다."""

    def setUp(self):
        self.old = add_revision("a", Status.ACTIVE)
        self.new = add_revision("b")
        self.save_document("old text")

    def save_document(self, text):
        ManualDocument.objects.update_or_create(pk="mat-001", defaults={
            "manual": "mat", "kind": "exercise", "title": "Paper Fold", "page_start": 1, "page_end": 2,
            "sections": [], "full_text": text, "source_sha256": "0" * 64})

    def assert_state(self, old, new, text):
        statuses = dict(ManualRevision.objects.values_list("pk", "status"))
        self.assertEqual((statuses[self.old.pk], statuses[self.new.pk]), (old, new))
        self.assertEqual(ManualDocument.objects.get().full_text, text)

    def prepare(self, revision):
        start_preparing(revision.pk)
        mark_verified(revision.pk, MODEL)

    def test_old_revision_is_used_until_switch(self):
        start_preparing(self.new.pk)
        self.assert_state(Status.ACTIVE, Status.PREPARING, "old text")
        mark_verified(self.new.pk, MODEL)
        self.assert_state(Status.ACTIVE, Status.VERIFIED, "old text")
        activate(self.new.pk, lambda revision: self.save_document("new text"))
        self.assert_state(Status.RETIRED, Status.ACTIVE, "new text")

    def test_unverified_revision_cannot_be_used(self):
        for prepare in (lambda: None, lambda: start_preparing(self.new.pk)):
            prepare()
            with self.assertRaises(RevisionError):
                activate(self.new.pk, lambda revision: self.fail("확인하지 않은 판본을 적용했다"))
        with self.assertRaises(RevisionError):
            mark_verified(self.new.pk, "")

    def test_failed_switch_keeps_old_revision_and_can_retry(self):
        def fail(revision):
            self.save_document("half")
            raise OSError

        self.prepare(self.new)
        with self.assertRaises(OSError):
            activate(self.new.pk, fail)
        self.assert_state(Status.ACTIVE, Status.VERIFIED, "old text")
        activate(self.new.pk, lambda revision: self.save_document("new text"))
        self.assert_state(Status.RETIRED, Status.ACTIVE, "new text")

    def test_stopped_preparation_can_restart_or_be_dropped(self):
        start_preparing(self.new.pk)
        self.prepare(self.new)
        start_preparing(self.new.pk)  # 확인한 뒤 다시 준비하면 확인 기록도 지운다.
        self.assertIsNone(ManualRevision.objects.get(pk=self.new.pk).verified_at)
        stop_preparing(self.new.pk)
        self.assert_state(Status.ACTIVE, Status.DRAFT, "old text")

    def test_only_one_revision_is_prepared(self):
        other = add_revision("c")
        start_preparing(self.new.pk)
        with self.assertRaisesMessage(RevisionError, "준비 중인 다른 판본"):
            start_preparing(other.pk)
        with self.assertRaises(RevisionError):
            start_preparing(self.old.pk)

    def test_previous_revision_can_be_restored(self):
        self.prepare(self.new)
        activate(self.new.pk, lambda revision: self.save_document("new text"))
        self.prepare(self.old)
        self.assert_state(Status.VERIFIED, Status.ACTIVE, "new text")
        activate(self.old.pk, lambda revision: self.save_document("old text"))
        self.assert_state(Status.ACTIVE, Status.RETIRED, "old text")

    def test_approved_revision_is_not_replaced_by_unapproved_one(self):
        self.prepare(self.new)
        for name, label in (("member_approved_at", "회원 공개"), ("external_ai_approved_at", "외부 AI")):
            ManualRevision.objects.filter(pk=self.old.pk).update(**{name: timezone.now()})
            with self.subTest(name=name), self.assertRaisesMessage(RevisionError, label):
                activate(self.new.pk, lambda revision: None)
            ManualRevision.objects.filter(pk=self.new.pk).update(**{name: timezone.now()})
        activate(self.new.pk, lambda revision: None)

    def test_embeddings_are_reused_only_for_same_model(self):
        self.assertTrue(can_reuse_embeddings("mat", MODEL))
        for manual, model in (("mat", "bge-m3@sha256:bbb"), ("mat", ""), ("reformer", MODEL)):
            with self.subTest(manual=manual, model=model):
                self.assertFalse(can_reuse_embeddings(manual, model))
