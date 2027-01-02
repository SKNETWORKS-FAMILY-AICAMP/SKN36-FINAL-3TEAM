"""교재 판본의 등록, 준비, 전환, 복구. 가짜 교재와 가짜 임베딩만 쓴다.

Neo4j 쿼리는 빈 시험용 Neo4j가 있을 때만 시험한다. NEO4J_TEST_URI, NEO4J_TEST_PASSWORD를 정하고 실행한다.
"""

import io
import json
import os
import threading
from unittest import skipUnless
from unittest.mock import patch
from urllib.error import URLError

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from config.api import ApiError
from contents import manual_catalog, manual_load, member_catalog
from contents.catalog import catalog_session
from contents.manual_chunks import render
from contents.manual_ids import read_approved
from contents.manual_revisions import RevisionError, stop_preparing
from contents.manual_store import load_documents
from contents.models import ExerciseLink, ManualDocument, ManualEmbedding, ManualRevision, SearchChunk
from contents.manual_reader import read_manual
from contents.manual_samples import BOOKS, mat_pages
from contents.test_manual_compare import IDS, CompareTestCase, add_contents, edit, other_motion, swapped_pages
from contents.test_manual_search import fake_embed, load

Status = ManualRevision.Status
MODEL_A, MODEL_B = "bge-m3:latest@aaa", "bge-m3:latest@bbb"


class FakeCatalog:
    """Neo4j 대신 판본별 챕터만 기억한다."""

    def __init__(self):
        self.saved, self.error = {}, None

    def write(self, key, manual, edition, documents, same_motions=()):
        if self.error:
            raise self.error
        self.saved[key] = manual_catalog.build_chapters(manual, documents)
        return []

    def differences(self, key, manual, documents):
        return [] if self.saved.get(key) == manual_catalog.build_chapters(manual, documents) else ["mat-01"]


class LoadTestCase(CompareTestCase):
    def setUp(self):
        super().setUp()
        self.catalog, self.model = FakeCatalog(), MODEL_A
        self.enterContext(patch("contents.manual_catalog.write_revision", side_effect=self.catalog.write))
        self.enterContext(patch("contents.manual_catalog.find_differences", side_effect=self.catalog.differences))
        self.enterContext(patch("contents.manual_load.read_embedding_model", side_effect=lambda: self.model))
        self.embed = self.enterContext(patch("contents.manual_load.embed_texts", side_effect=fake_embed))

    def register(self, pages, sha256="a"):
        approved = read_approved(self.ids)["mat"]
        return manual_load.register("mat", add_contents(pages), sha256 * 64, "Demo", approved)[0]

    def embedded(self):
        return sum(len(call.args[0]) for call in self.embed.call_args_list)

    def use(self, pages, sha256="a"):
        """등록, 승인, 준비, 전환까지"""
        revision = self.register(pages, sha256)
        manual_load.set_approval(revision.pk, "external_ai", True)
        manual_load.prepare(revision.pk)
        return revision, manual_load.activate(revision.pk)

    def status(self, revision):
        return ManualRevision.objects.get(pk=revision.pk).status

    def assert_search_matches(self, revision):
        documents = load_documents(ManualRevision.objects.get(pk=revision.pk).documents)
        self.assertEqual(dict(ManualDocument.objects.values_list("id", "full_text")),
                         {item.id: render(item) for item in documents})
        self.assertEqual(SearchChunk.objects.count(), 18)


class RegisterTests(LoadTestCase):
    def test_same_manual_is_registered_once(self):
        first = self.register(mat_pages())
        self.assertEqual(self.register(mat_pages()).pk, first.pk)
        self.assertEqual((first.status, ManualRevision.objects.count()), (Status.DRAFT, 1))
        self.assertFalse(ManualDocument.objects.exists())

    def test_open_question_is_not_registered(self):
        with self.assertRaisesMessage(RevisionError, "compare_manuals"):
            self.register([*mat_pages(), *other_motion("Box Roll")])
        self.assertFalse(ManualRevision.objects.exists())

    def test_reordered_manual_keeps_ids_and_links(self):
        rows = {row["title"]: row for row in self.register(swapped_pages()).documents}
        self.assertEqual(rows["Kite Turn 2"]["id"], "mat-003")
        self.assertEqual(rows["Kite Turn 2"]["links"][0][:2], ["mat-002", "regression"])


class PrepareTests(LoadTestCase):
    def test_members_see_old_revision_while_preparing(self):
        old, _ = self.use(mat_pages())
        before = list(ManualDocument.objects.order_by("id").values())
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        manual_load.prepare(new.pk)
        self.assertEqual((self.status(old), self.status(new)), (Status.ACTIVE, Status.VERIFIED))
        self.assertEqual(list(ManualDocument.objects.order_by("id").values()), before)

    def test_stopped_embedding_continues(self):
        revision, calls = self.register(mat_pages()), []

        def stop_second(texts, timeout):
            calls.append(texts)
            if len(calls) == 2:
                raise URLError("offline")
            return fake_embed(texts, timeout)

        self.embed.side_effect = stop_second
        with self.assertRaisesMessage(RevisionError, "이어서"):
            manual_load.prepare(revision.pk)
        self.assertEqual((self.status(revision), ManualEmbedding.objects.count()), (Status.PREPARING, 8))
        self.embed.reset_mock()
        self.embed.side_effect = fake_embed
        self.assertEqual(manual_load.prepare(revision.pk)[0], 5)
        self.assertEqual((self.status(revision), self.embedded()), (Status.VERIFIED, 5))

    def test_neo4j_failure_can_be_retried(self):
        revision = self.register(mat_pages())
        for error, message in ((ApiError(503, "TEMPORARILY_UNAVAILABLE"), "Neo4j를 쓸 수 없습니다"),
                               (manual_catalog.CatalogError("다른 이름"), "다른 이름")):
            self.catalog.error = error
            with self.subTest(message=message), self.assertRaisesMessage(RevisionError, message):
                manual_load.prepare(revision.pk)
            self.assertEqual(self.status(revision), Status.PREPARING)
        self.catalog.error = None
        self.assertEqual(manual_load.prepare(revision.pk)[0], 0)  # 임베딩은 이미 만들어 두었다.
        self.assertEqual(self.status(revision), Status.VERIFIED)

    def test_databases_that_differ_are_not_verified(self):
        revision = self.register(mat_pages())
        with patch("contents.manual_catalog.find_differences", return_value=["mat-01"]), \
                self.assertRaisesMessage(RevisionError, "mat-01"):
            manual_load.prepare(revision.pk)
        ManualRevision.objects.filter(pk=revision.pk).update(content_sha256="0" * 64)
        with self.assertRaisesMessage(RevisionError, "등록할 때와"):
            manual_load.prepare(revision.pk)
        self.assertEqual(self.status(revision), Status.PREPARING)

    def test_same_text_is_embedded_again_for_other_model(self):
        self.use(mat_pages())
        self.embed.reset_mock()
        self.model = MODEL_B
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        self.assertEqual(manual_load.prepare(new.pk)[0], 13)
        manual_load.set_approval(new.pk, "external_ai", True)
        self.assertEqual(manual_load.activate(new.pk)["changed"], 4)  # 글이 같아도 임베딩을 모두 바꾼다.

    def test_model_changed_while_embedding(self):
        """바뀐 뒤에 만든 임베딩을 예전 모델의 것으로 저장하지 않는다."""
        revision, calls = self.register(mat_pages()), []

        def embed(texts, timeout):
            calls.append(texts)
            if len(calls) == 2:
                self.model = MODEL_B  # 두 번째 묶음을 만드는 동안 모델을 새로 받았다.
            return [[1.0 if self.model == MODEL_A else 2.0] * 1024 for _ in texts]

        def saved():
            rows = ManualEmbedding.objects.values_list("model", "embedding")
            return sorted((model, float(vector[0])) for model, vector in rows)

        self.embed.side_effect = embed
        with self.assertRaisesMessage(RevisionError, "모델이 바뀌었거나"):
            manual_load.prepare(revision.pk)
        self.assertEqual((self.status(revision), saved()), (Status.PREPARING, [(MODEL_A, 1.0)] * 8))
        self.assertEqual(manual_load.prepare(revision.pk)[0], 13)
        self.assertEqual(saved(), [(MODEL_A, 1.0)] * 8 + [(MODEL_B, 2.0)] * 13)
        manual_load.set_approval(revision.pk, "external_ai", True)
        manual_load.activate(revision.pk)
        self.assertEqual({float(item[0]) for item in SearchChunk.objects.values_list("embedding", flat=True)}, {2.0})

    def test_unknown_version_after_embedding_is_not_saved(self):
        revision = self.register(mat_pages())
        with patch("contents.manual_load.read_embedding_model", side_effect=[MODEL_A, URLError("offline")]), \
                self.assertRaisesMessage(RevisionError, "확인할 수 없습니다"):
            manual_load.prepare(revision.pk)
        self.assertFalse(ManualEmbedding.objects.exists())

    def test_one_work_at_a_time(self):
        revision, errors = self.register(mat_pages()), []

        def other():
            try:
                with manual_load.manual_lock("mat"):
                    pass
            except RevisionError as error:
                errors.append(str(error))
            finally:
                connection.close()

        def run_other():
            thread = threading.Thread(target=other)
            thread.start()
            thread.join()

        def embed(texts, timeout):
            run_other()
            return fake_embed(texts, timeout)

        self.embed.side_effect = embed
        manual_load.prepare(revision.pk)
        self.assertEqual(len(errors), 2)  # 여덟 개씩 두 번 만드는 동안 모두 거절
        self.assertIn("진행 중", errors[0])
        run_other()  # 끝나면 잠금이 풀린다.
        self.assertEqual(len(errors), 2)


class SwitchTests(LoadTestCase):
    def test_only_changed_documents_are_saved(self):
        self.use(mat_pages())
        self.embed.reset_mock()
        chunks = dict(SearchChunk.objects.values_list("id", "document_id"))
        new, counts = self.use(edit(mat_pages(), "Protect the wrists.", "Protect both wrists."), "b")
        self.assertEqual((counts, self.embedded()), ({"changed": 1, "removed": 0}, 3))
        kept = set(SearchChunk.objects.values_list("id", flat=True)) & set(chunks)
        self.assertEqual({chunks[item] for item in kept}, {"mat-001", "mat-002", "mat-guide-1"})
        self.assertEqual(set(ManualDocument.objects.values_list("source_sha256", flat=True)), {"b" * 64})
        self.assert_search_matches(new)

    def test_changed_target_keeps_links_to_it(self):
        self.use(mat_pages())
        links = sorted(ExerciseLink.objects.values_list("from_document", "to_document", "link_type"))
        self.use(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        self.assertEqual(sorted(ExerciseLink.objects.values_list("from_document", "to_document", "link_type")), links)

    def test_removed_motion_leaves_search_and_its_number_is_not_reused(self):
        self.use(mat_pages())
        self.write_ids(IDS.replace("6–7,O02,,,", "6–7,O02,,,사용 중지"))
        _, counts = self.use(mat_pages()[:5], "b")
        self.assertEqual(counts["removed"], 1)
        self.assertFalse(ManualDocument.objects.filter(pk="mat-003").exists())
        # 그 번호의 줄을 지우거나 다른 동작에 다시 쓰면 이전 판본의 기록으로 막는다.
        self.write_ids("\n".join(row for row in IDS.splitlines() if "mat-003" not in row))
        with self.assertRaises(RevisionError):
            self.register(edit(mat_pages()[:5], "Stay slow.", "Stay."), "c")
        self.write_ids(IDS.replace("Kite Turn 2", "Box Roll"))
        with self.assertRaises(RevisionError):
            self.register([*mat_pages()[:5], *other_motion("Box Roll")], "c")

    def test_failed_switch_keeps_old_revision(self):
        old, _ = self.use(mat_pages())
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        manual_load.set_approval(new.pk, "external_ai", True)
        manual_load.prepare(new.pk)
        with patch("contents.manual_store.ExerciseLink.objects.bulk_create", side_effect=OSError), self.assertRaises(OSError):
            manual_load.activate(new.pk)
        self.assertEqual((self.status(old), self.status(new)), (Status.ACTIVE, Status.VERIFIED))
        self.assert_search_matches(old)
        manual_load.activate(new.pk)
        self.assert_search_matches(new)

    def test_neo4j_changed_after_preparing_blocks_switch(self):
        old, _ = self.use(mat_pages())
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        manual_load.prepare(new.pk)
        self.catalog.saved.popitem()
        with self.assertRaisesMessage(RevisionError, "다시 준비하세요"):
            manual_load.activate(new.pk)
        self.assertEqual(self.status(old), Status.ACTIVE)

    def test_previous_revision_is_restored_without_ollama(self):
        old, _ = self.use(mat_pages())
        new, _ = self.use(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        self.embed.reset_mock()
        with patch("contents.manual_load.read_embedding_model", side_effect=URLError("offline")):
            self.assertEqual(manual_load.prepare(old.pk)[0], 0)
            self.assert_search_matches(new)
            manual_load.activate(old.pk)
            with self.assertRaisesMessage(RevisionError, "Ollama"):
                manual_load.prepare(self.register(edit(mat_pages(), "Stay slow.", "Stay."), "c").pk)
        self.embed.assert_not_called()
        self.assertEqual((self.status(old), self.status(new)), (Status.ACTIVE, Status.RETIRED))
        self.assert_search_matches(old)


class ApprovalTests(LoadTestCase):
    """챗봇은 검색한 글을 외부 AI로 보낸다. 승인 전 교재는 검색용 테이블에 없어야 한다."""

    def test_unapproved_revision_never_reaches_chat(self):
        revision = self.register(mat_pages())
        manual_load.prepare(revision.pk)
        manual_load.activate(revision.pk)
        self.assertEqual(self.status(revision), Status.ACTIVE)
        self.assertFalse(ManualDocument.objects.exists() or SearchChunk.objects.exists())
        manual_load.set_approval(revision.pk, "member", True)  # 회원 공개 승인만으로는 챗봇에 넣지 않는다.
        self.assertFalse(ManualDocument.objects.exists())
        manual_load.set_approval(revision.pk, "external_ai", True)
        self.assert_search_matches(revision)
        manual_load.set_approval(revision.pk, "external_ai", False)
        self.assertFalse(ManualDocument.objects.exists())

    def test_existing_chat_manual_is_not_removed_by_accident(self):
        load("mat", "reformer")
        revision = self.register(mat_pages())
        manual_load.prepare(revision.pk)
        with self.assertRaisesMessage(RevisionError, "--remove-from-chat"):
            manual_load.activate(revision.pk)
        self.assertEqual(ManualDocument.objects.filter(manual="mat").count(), 4)
        self.assertEqual(manual_load.activate(revision.pk, remove_from_chat=True)["removed"], 4)
        self.assertEqual(ManualDocument.objects.filter(manual="reformer").count(), 4)

    def test_approved_manual_can_be_removed_from_chat(self):
        """승인받은 판본을 쓰고 있어도, 챗봇에서 빼겠다고 밝히면 승인 전 판본으로 전환한다."""
        old, _ = self.use(mat_pages())
        manual_load.set_approval(old.pk, "member", True)
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        manual_load.prepare(new.pk)
        with self.assertRaisesMessage(RevisionError, "--remove-from-chat"):
            manual_load.activate(new.pk)
        with self.assertRaisesMessage(RevisionError, "회원 공개"):  # 회원 공개 승인은 그대로 보호한다.
            manual_load.activate(new.pk, remove_from_chat=True)
        self.assertEqual(self.status(old), Status.ACTIVE)
        self.assert_search_matches(old)
        manual_load.set_approval(new.pk, "member", True)
        self.assertEqual(manual_load.activate(new.pk, remove_from_chat=True), {"changed": 0, "removed": 4})
        self.assertFalse(ManualDocument.objects.exists())

    def test_approved_revision_is_not_removed_from_chat(self):
        revision = self.register(mat_pages())
        manual_load.set_approval(revision.pk, "external_ai", True)
        manual_load.prepare(revision.pk)
        with self.assertRaisesMessage(RevisionError, "승인을 취소"):
            manual_load.activate(revision.pk, remove_from_chat=True)
        self.assertEqual(self.status(revision), Status.VERIFIED)

    def test_first_revision_replaces_loaded_manual(self):
        load("mat")
        revision, counts = self.use(mat_pages())
        # load_manuals가 만든 임베딩은 어떤 버전인지 몰라 모두 바꾼다.
        self.assertEqual((counts["changed"], self.embedded()), (4, 13))
        self.assert_search_matches(revision)

    def test_model_changed_after_preparing_blocks_chat(self):
        """챗봇의 질문과 교재의 임베딩이 서로 다른 모델에서 나오지 않게 한다."""
        old, _ = self.use(mat_pages())
        new = self.register(edit(mat_pages(), "Stay slow.", "Stay very slow."), "b")
        manual_load.set_approval(new.pk, "external_ai", True)
        manual_load.prepare(new.pk)
        self.model = MODEL_B
        with self.assertRaisesMessage(RevisionError, "reembed"):
            manual_load.activate(new.pk)
        self.assertEqual(self.status(old), Status.ACTIVE)
        manual_load.set_approval(old.pk, "external_ai", False)
        with self.assertRaisesMessage(RevisionError, "reembed"):
            manual_load.set_approval(old.pk, "external_ai", True)
        old.refresh_from_db()
        self.assertIsNone(old.external_ai_approved_at)
        self.assertFalse(ManualDocument.objects.exists())
        manual_load.prepare(new.pk)
        manual_load.activate(new.pk)
        self.assert_search_matches(new)

    def test_active_revision_moves_to_new_model(self):
        revision, _ = self.use(mat_pages())
        self.assertEqual(manual_load.reembed(revision.pk), 0)
        chunks = set(SearchChunk.objects.values_list("id", flat=True))
        self.model = MODEL_B
        with patch("contents.manual_store.ExerciseLink.objects.bulk_create", side_effect=OSError), \
                self.assertRaises(OSError):
            manual_load.reembed(revision.pk)
        revision.refresh_from_db()
        self.assertEqual(revision.embedding_model, MODEL_A)
        self.assertEqual(set(SearchChunk.objects.values_list("id", flat=True)), chunks)
        self.assertEqual(manual_load.reembed(revision.pk), 0)  # 만들어 둔 임베딩으로 이어서 한다.
        revision.refresh_from_db()
        self.assertEqual((revision.embedding_model, revision.status), (MODEL_B, Status.ACTIVE))
        self.assertEqual(manual_load.find_warnings(), [])
        self.assert_search_matches(revision)
        with patch("contents.manual_load.read_embedding_model", side_effect=URLError("offline")), \
                self.assertRaisesMessage(RevisionError, "Ollama"):
            manual_load.reembed(revision.pk)
        draft = self.register(edit(mat_pages(), "Stay slow.", "Stay."), "b")
        with self.assertRaisesMessage(RevisionError, "prepare"):
            manual_load.reembed(draft.pk)

    def test_load_manuals_cannot_save(self):
        """판본 확인과 승인을 거치지 않고 챗봇에 교재를 넣는 길이 없어야 한다."""
        for count in (0, 4):  # 판본이 없을 때와 승인한 판본을 쓰고 있을 때
            with self.subTest(count=count), self.assertRaisesMessage(CommandError, "manual_revision"):
                call_command("load_manuals", mat="book.pdf", apply=True)
            self.assertEqual(ManualDocument.objects.count(), count)
            if not count:
                self.use(mat_pages())

    def test_warnings(self):
        load("reformer")
        self.use(mat_pages())
        self.assertEqual([item.split(":")[0] for item in manual_load.find_warnings()], ["reformer"])
        self.model = MODEL_B
        self.assertIn("임베딩 모델", manual_load.find_warnings()[0])
        with patch("contents.manual_load.read_embedding_model", side_effect=URLError("offline")):
            self.assertIn("Ollama", manual_load.find_warnings()[-1])


class CommandTests(LoadTestCase):
    def run_command(self, *args):
        output = io.StringIO()
        call_command("manual_revision", *map(str, args), stdout=output, no_color=True)
        return output.getvalue()

    def test_whole_process(self):
        pdf = self.folder / "book.pdf"
        pdf.write_bytes(b"synthetic")
        register = ("register", "mat", pdf, "--ids", self.ids, "--edition", "Demo Edition")
        with patch("contents.management.commands.manual_revision.read_pdf", return_value=add_contents(mat_pages())):
            self.assertIn("등록했습니다", self.run_command(*register))
            self.assertIn("이미 등록한", self.run_command(*register))
        pk = ManualRevision.objects.get().pk
        self.assertIn("승인 전", self.run_command("list"))
        with self.assertRaisesMessage(CommandError, "draft 상태"):
            self.run_command("activate", pk)
        self.assertIn("새 임베딩 13개", self.run_command("prepare", pk))
        self.assertIn("draft", self.run_command("stop", pk))
        self.run_command("prepare", pk)
        self.run_command("approve", "external-ai", pk)
        self.assertIn("바꾼 문서 4개", self.run_command("activate", pk))
        output = self.run_command("list")
        self.assertIn("active Demo Edition", output)
        self.assertIn("외부 AI 승인", output)
        with self.assertRaisesMessage(CommandError, "없는 판본"):
            self.run_command("prepare", 999999)

    def test_stop_while_preparing(self):
        revision = self.register(mat_pages())

        def embed(texts, timeout):
            if ManualRevision.objects.get(pk=revision.pk).status == Status.PREPARING:
                stop_preparing(revision.pk)
            return fake_embed(texts, timeout)

        self.embed.side_effect = embed
        with self.assertRaises(RevisionError):
            manual_load.prepare(revision.pk)
        self.assertEqual(self.status(revision), Status.DRAFT)


class EmbeddingModelTests(SimpleTestCase):
    def read(self, models):
        with patch("contents.manual_load.build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps({"models": models}).encode())
            return manual_load.read_embedding_model()

    def test_version_follows_model_file(self):
        self.assertEqual(self.read([{"name": "other", "digest": "x"}, {"name": "bge-m3:latest", "digest": "abc"}]),
                         "bge-m3:latest@abc")
        with self.assertRaises(ValueError):
            self.read([{"name": "other", "digest": "x"}])


@skipUnless(os.environ.get("NEO4J_TEST_URI"), "시험용 Neo4j가 없습니다.")
class CatalogTests(CompareTestCase):
    """실제 Neo4j 쿼리. 비어 있는 DB에서만 실행하고 끝나면 비운다."""

    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(
            NEO4J_URI=os.environ["NEO4J_TEST_URI"], NEO4J_USER="neo4j",
            NEO4J_PASSWORD=os.environ["NEO4J_TEST_PASSWORD"], NEO4J_DATABASE="neo4j"))
        self.enterContext(patch.dict("contents.manual_catalog.MANUALS", BOOKS))
        if self.query("MATCH (node) RETURN count(node) AS total")[0]["total"]:
            self.fail("비어 있지 않은 Neo4j에서는 시험하지 않습니다.")
        self.addCleanup(self.query, "MATCH (node) DETACH DELETE node")
        self.old = self.read(mat_pages())
        self.new = self.read(swapped_pages())

    def query(self, text, **parameters):
        with catalog_session() as session:
            return [dict(row) for row in session.run(text, **parameters)]

    def read(self, pages):
        return read_manual("mat", add_contents(pages), read_approved(self.ids)["mat"])[0]

    def motions(self):
        return {row["id"]: row["fields"] for row in self.query(
            "MATCH (motion:Motion) RETURN motion.motion_id AS id, properties(motion) AS fields")}

    def test_new_motions_are_private_and_rewriting_changes_nothing(self):
        for _ in range(2):
            self.assertEqual(manual_catalog.write_revision("old", "mat", "Demo", self.old), [])
            self.assertEqual(manual_catalog.find_differences("old", "mat", self.old), [])
        self.assertEqual(self.query("MATCH (node) RETURN count(node) AS total")[0]["total"], 5)
        motions = self.motions()
        self.assertEqual(motions["mat-002"]["name"], "The Kite Turn")
        self.assertTrue(all(not item["published"] and not item["sourcePublished"] for item in motions.values()))

    def test_admin_values_survive_new_revision_and_restore(self):
        manual_catalog.write_revision("old", "mat", "Demo", self.old)
        self.query("MATCH (motion:Motion {motion_id: 'mat-003'}) SET motion.name = 'My name', motion.published = true, "
                   "motion.videoUrl = 'https://example.test/v.mp4', motion.videoPublished = true, motion.cueing = 'Slow', "
                   "motion.sourcePageStart = 99")
        before = self.motions()
        self.assertEqual(manual_catalog.write_revision("new", "mat", "Demo 2", self.new), ["mat-003"])
        self.assertEqual(manual_catalog.write_revision("old", "mat", "Demo", self.old), ["mat-003"])
        self.assertEqual(self.motions(), before)
        for key, documents, other in (("old", self.old, self.new), ("new", self.new, self.old)):
            self.assertEqual(manual_catalog.find_differences(key, "mat", documents), [])
            self.assertEqual(manual_catalog.find_differences(key, "mat", other), ["mat-01"])

    def test_motion_with_other_name_needs_confirmation(self):
        self.query("CREATE (:Motion:ManagedContent {motion_id: 'mat-001', name: 'Box Roll', apparatus: 'mat'})")
        with self.assertRaisesMessage(manual_catalog.CatalogError, "mat-001"):
            manual_catalog.write_revision("old", "mat", "Demo", self.old)
        self.assertEqual(len(self.motions()), 1)
        self.assertEqual(manual_catalog.write_revision("old", "mat", "Demo", self.old, ["mat-001"]), ["mat-001"])
        self.query("MATCH (motion:Motion {motion_id: 'mat-002'}) SET motion.apparatus = 'reformer'")
        with self.assertRaisesMessage(manual_catalog.CatalogError, "다른 기구"):
            manual_catalog.write_revision("old", "mat", "Demo", self.old)

    def test_admin_change_during_write_is_kept(self):
        """관리자가 저장하는 중에 판본을 쓰면, 기다렸다가 관리자가 저장한 값을 그대로 둔다."""
        manual_catalog.write_revision("old", "mat", "Demo", self.old)
        errors = []

        def write():
            try:
                manual_catalog.write_revision("new", "mat", "Demo 2", self.new)
            except Exception as error:
                errors.append(error)

        with catalog_session() as session, session.begin_transaction(timeout=5) as tx:
            tx.run("MATCH (motion:Motion {motion_id: 'mat-002'}) SET motion.cueing = 'New cue', motion.published = true")
            thread = threading.Thread(target=write)
            thread.start()
            thread.join(1)
            self.assertTrue(thread.is_alive())
            tx.commit()
        thread.join()
        self.assertEqual(errors, [])
        motion = self.motions()["mat-002"]
        self.assertEqual((motion["cueing"], motion["published"]), ("New cue", True))

    def test_public_ids_follow_active_approved_revision(self):
        def revision(sha256, status, approved):
            item = ManualRevision.objects.create(
                manual="mat", edition="Demo", source_sha256=sha256 * 64, content_sha256=sha256 * 64, documents=[],
                status=status, embedding_model=MODEL_A, verified_at=timezone.now(), activated_at=timezone.now(),
                member_approved_at=timezone.now() if approved else None)
            return item, manual_catalog.revision_key(item)

        old, old_key = revision("a", Status.ACTIVE, False)
        _, new_key = revision("b", Status.RETIRED, True)
        manual_catalog.write_revision(old_key, "mat", "Demo", self.old)
        manual_catalog.write_revision(new_key, "mat", "Demo 2", [item for item in self.old if item.id != "mat-001"])
        self.query("MATCH (motion:Motion) WHERE motion.motion_id <> 'mat-003' SET motion.published = true")
        self.query("CREATE (:Motion:ManagedContent {motion_id: 'mat-900', published: true})")  # 교재에 없는 동작
        self.assertEqual(member_catalog.list_public_ids(), set())  # 회원 공개 승인 전
        ManualRevision.objects.filter(pk=old.pk).update(member_approved_at=timezone.now())
        self.assertEqual(member_catalog.list_public_ids(), {"mat-001", "mat-002"})
        ManualRevision.objects.filter(pk=old.pk).update(status=Status.RETIRED)
        ManualRevision.objects.exclude(pk=old.pk).update(status=Status.ACTIVE)
        self.assertEqual(member_catalog.list_public_ids(), {"mat-002"})

    def test_failed_write_keeps_earlier_result(self):
        manual_catalog.write_revision("old", "mat", "Demo", self.old)
        with patch("contents.manual_catalog.WRITE_REVISION", "RETURN 1 / 0"), self.assertRaises(ApiError):
            manual_catalog.write_revision("old", "mat", "Demo", self.old)
        self.assertEqual(manual_catalog.find_differences("old", "mat", self.old), [])
