import hashlib
import io
import json
from unittest.mock import patch
from urllib.error import URLError

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from contents import manual_search
from contents.manual_samples import BOOKS, mat_pages, reformer_pages
from contents.models import ExerciseLink, ManualDocument, SearchChunk


def fake_embed(texts, timeout):
    """단어가 겹칠수록 가까운 가짜 임베딩."""
    vectors = []
    for text in texts:
        vector = [0.0] * 1024
        for word in text.lower().split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1024] += 1
        vectors.append(vector)
    return vectors


def load(*manuals, embed=fake_embed, apply=True):
    pages = {"mat": mat_pages(), "reformer": reformer_pages()}
    output = io.StringIO()
    command = "contents.management.commands.load_manuals"
    with patch.dict("contents.manual_parser.MANUALS", BOOKS), patch(f"{command}.CAN_SAVE", True), \
            patch(f"{command}.read_pdf", side_effect=lambda path: pages[path.name]), \
            patch(f"{command}.Path.is_file", return_value=True), patch(f"{command}.file_sha256", return_value="0" * 64), \
            patch(f"{command}.embed_texts", side_effect=embed) as embedder:
        call_command("load_manuals", **{manual: manual for manual in manuals}, apply=apply, stdout=output)
    return output.getvalue(), embedder


class LoadManualsTests(TestCase):
    def test_check_only_does_not_save(self):
        output, embedder = load("mat", apply=False)
        self.assertIn("mat: motions=3 guides=1 chunks A=4, B=7, C=7", output)
        self.assertFalse(ManualDocument.objects.exists())
        embedder.assert_not_called()

    def test_second_load_reuses_embeddings_and_keeps_other_manual(self):
        load("mat", "reformer")
        self.assertEqual(SearchChunk.objects.count(), 36)
        output, embedder = load("mat")
        self.assertIn("embedded=0", output)
        embedder.assert_not_called()
        self.assertEqual(ManualDocument.objects.filter(manual="reformer").count(), 4)
        self.assertEqual(ExerciseLink.objects.count(), 4)

    def test_failed_embedding_keeps_saved_manual(self):
        load("mat")
        SearchChunk.objects.filter(document="mat-001").update(content="old")
        with self.assertRaisesMessage(CommandError, "Ollama"):
            load("mat", embed=URLError("offline"))
        self.assertEqual(ManualDocument.objects.count(), 4)


class ManualSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        load("mat", "reformer")

    def setUp(self):
        self.enterContext(patch("contents.manual_search.embed_texts", side_effect=fake_embed))

    def test_names(self):
        cases = {
            "paper fold": ["mat-001"], "Fold": ["mat-001"], "Papr Fold": ["mat-001"], "Kite Turn": ["mat-002"],
            "kite turn 2": ["mat-003"], "Kite Turn 7": ["mat-002", "mat-003"], "Kite": ["mat-002"],
            "Turn": ["mat-002", "mat-003"],
            "Press": [], "정체불명": [], "Unknown Thing": [],
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(manual_search.find_motions("mat", name), expected)
        self.assertEqual(manual_search.find_motions("reformer", "Press"), ["reformer-002", "reformer-001"])
        # 이름의 일부만 맞는 동작이 하나뿐이면 그 동작이라고 단정하지 않는다.
        self.assertEqual(manual_search.find_motions("reformer", "Glides"), [])
        for name in ("B Press", "Reformer Press B", "Glides Long"):
            with self.subTest(name=name):
                self.assertEqual(len(manual_search.find_motions("reformer", name)), 1)

    def test_search_stays_in_manual_without_duplicates(self):
        for strategy in "ABC":
            with self.subTest(strategy=strategy):
                found = manual_search.search("mat", "the elbow sinks", strategy, limit=10)
                self.assertEqual(found[0], "mat-003")
                self.assertEqual(len(found), len(set(found)))
                self.assertTrue(all(item.startswith("mat-") for item in found))

    def test_search_within_given_motions(self):
        self.assertEqual(manual_search.search("mat", "the elbow sinks", within=["mat-001"]), ["mat-001"])

    def test_search_uses_keywords_when_embedding_is_down(self):
        with patch("contents.manual_search.embed_texts", side_effect=URLError("offline")), \
                self.assertLogs("contents.manual_search", "WARNING"):
            self.assertEqual(manual_search.search("mat", "elbow sinks")[0], "mat-003")

    def test_search_ignores_query_operators(self):
        for query in ("' | & !", "a:* <-> b", "팔꿈치"):
            with self.subTest(query=query):
                manual_search.search("mat", query)

    def test_list_filters(self):
        def ids(**filters):
            return [item.id for item in manual_search.list_motions("mat", **filters)]
        self.assertEqual(ids(), ["mat-001", "mat-002", "mat-003"])
        self.assertEqual(ids(muscle="deltas"), ["mat-001", "mat-003"])
        self.assertEqual(ids(muscle="delta", role="assisting"), [])
        self.assertEqual(ids(caution="Wrist"), ["mat-003"])
        self.assertEqual(ids(category="first part"), ["mat-001", "mat-002", "mat-003"])

    def test_links_and_similar(self):
        self.assertEqual(manual_search.linked(["mat-003"]), ["mat-002"])
        self.assertEqual(manual_search.linked(["mat-003"], ["progression"]), [])
        self.assertEqual(manual_search.similar("mat-003"), ["mat-002", "mat-001"])

    @override_settings(CHUNK_STRATEGY="C")
    def test_strategy_setting_is_used(self):
        with patch.object(manual_search.SearchChunk.objects, "filter", wraps=SearchChunk.objects.filter) as query:
            manual_search.search("mat", "elbow")
        self.assertEqual(query.call_args_list[0].kwargs["strategy"], "C")


class CompareChunkingTests(TestCase):
    def compare(self, questions, *options):
        output = io.StringIO()
        with patch("contents.manual_search.embed_texts", side_effect=fake_embed), \
                patch("contents.management.commands.compare_chunking.Path.read_text", return_value=json.dumps(questions)):
            call_command("compare_chunking", "questions.json", *options, stdout=output)
        return output.getvalue()

    def test_counts_answers_by_strategy(self):
        load("mat")
        output = self.compare([{"id": "Q1", "manual": "mat", "answers": ["mat-003"], "en": "elbow sinks", "ko": ""}])
        self.assertRegex(output, r"B +mat-en +1 +1 +1 +1")
        self.assertIn("C missed top3: none", output)

    def test_rewrite_reports_blocked_questions(self):
        load("mat")
        plans = [{"query": "elbow sinks", "intent": "medical", "clarification": ""},
                 {"query": "elbow sinks", "intent": "problem", "clarification": ""}]
        question = {"id": "Q1", "manual": "mat", "answers": ["mat-003"], "en": "elbow sinks", "ko": "팔꿈치가 내려가요"}
        with patch("contents.management.commands.compare_chunking.rewrite_question", side_effect=plans):
            output = self.compare([question], "--rewrite")
        self.assertIn("Not answered in chat: Q1-ko(medical)\n", output)

    def test_unknown_answer_is_refused(self):
        with self.assertRaisesMessage(CommandError, "mat-003"):
            self.compare([{"id": "Q1", "manual": "mat", "answers": ["mat-003"], "en": "elbow"}])
