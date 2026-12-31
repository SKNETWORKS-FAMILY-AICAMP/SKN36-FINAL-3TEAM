import json
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from .chat_retrieval import retrieve_member_evidence
from .management.commands import ingest_textbook_bulk
from .textbook_bulk import CHUNK_SIZE, COURSES, build_motions, normalize


def page(number, *lines, printed=True):
    return {
        "pdf_page": number, "printed_page": number if printed else None,
        "text": "\n".join([*lines, str(number)] if printed else lines),
    }


def mat_pages(name="Sample – Plié 1", first=2, called="Also called The Sample"):
    return [
        page(first, "SAMPLE CHAPTER", name, called, "Exercise Focus & Anatomy", "Synthetic purpose.",
             "Mat Setup", "Synthetic setup. " * 30, "Starting Position", "Synthetic start."),
        page(first + 1, "Caution", "Synthetic warning.", "Common mistake Synthetic mistake.",
             "Correction Synthetic fix.", "Key Positions", "PHOTO CAPTION", "Teaching Cue", "Synthetic cue.",
             "Review - synthetic editor note"),
    ]


def reformer_pages():
    return [
        page(1, "CONTENTS", "01 FIRST PART 2", "Another Sample 2", "02 SECOND PART 4", "Footwork 4"),
        page(2, "Another Sample", "Exercise Focus & Anatomy", "Synthetic purpose."),
        page(3, "Caution", "Synthetic warning."),
        page(4, "Footwork – Parallel Heels", "Exercise Focus & Anatomy", "Synthetic purpose."),
        page(5, "Caution", "Synthetic warning."),
    ]


class BuildMotionsTests(SimpleTestCase):
    def test_builds_searchable_chunks(self):
        motion, = build_motions(COURSES["mat"], [page(1, "Cover"), *mat_pages()])
        self.assertEqual(
            (motion["motion_id"], motion["chapter"], motion["page_start"], motion["page_end"]),
            ("mat-001", "SAMPLE CHAPTER", 2, 3),
        )
        for name in ("sample plie 1", "sample plie", "the sample", "sample"):
            self.assertIn(name, motion["aliases"])
        self.assertTrue(all(row["text"].startswith("Sample – Plié 1\n") for row in motion["rows"]))
        # 소제목 줄이 앞 청크에 있어도 이어지는 청크에서 주제를 찾을 수 있다.
        setup = [row for row in motion["rows"] if "Synthetic setup." in row["text"]]
        self.assertGreater(len(setup), 1)
        self.assertTrue(all("setup" in row["topics"] for row in setup))
        self.assertTrue(all(len(row["text"]) <= CHUNK_SIZE + 20 for row in motion["rows"]))

        text = "\n".join(row["text"] for row in motion["rows"])
        self.assertNotIn("PHOTO CAPTION", text)
        self.assertNotIn("editor note", text)
        self.assertTrue({"mistake", "교정", "cue", "주의"} <= set(motion["rows"][-1]["topics"]))

    def test_numbers_motions_in_book_order(self):
        motions = build_motions(COURSES["mat"], [*mat_pages("The Sample"), *mat_pages("Sample Two", first=4)])
        self.assertEqual([motion["motion_id"] for motion in motions], ["mat-001", "mat-002"])

    def test_footwork_is_first_and_reads_chapters(self):
        motions = build_motions(COURSES["reformer"], reformer_pages())
        self.assertEqual(
            [(motion["motion_id"], motion["chapter"]) for motion in motions],
            [("reformer-002", "FIRST PART"), ("reformer-001", "SECOND PART")],
        )

    def test_official_name_wins_over_shortened_alias(self):
        prep, official = build_motions(COURSES["mat"], [
            *mat_pages("Sample Prep", called="Also called Sample 1"),
            *mat_pages("The Sample", first=4, called="Also called Sample 2"),
        ])
        self.assertEqual(prep["aliases"], ["sample prep", "sample 1"])
        self.assertIn("sample", official["aliases"])

    def test_finds_corrected_kneeling_spelling(self):
        motion, = build_motions(COURSES["mat"], mat_pages(called="Also called Kneeing Sample"))
        self.assertTrue({"kneeing sample", "kneeling sample"} <= set(motion["aliases"]))

    def test_rejects_unexpected_pages(self):
        unverified = mat_pages()
        unverified[1]["printed_page"] = None
        for pages in (mat_pages()[:1], unverified, mat_pages() * 2, [*mat_pages(), *mat_pages(first=4)], []):
            with self.subTest(pages=len(pages)), self.assertRaises(ValueError):
                build_motions(COURSES["mat"], pages)

    def test_normalize(self):
        self.assertEqual(normalize("Side Splits 1 — Plié Out 동작"), "side splits 1 plie out")


@override_settings(NEO4J_URI="bolt://127.0.0.1:7687")
class IngestTextbookBulkTests(SimpleTestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory())) / "data"
        self.enterContext(self.settings(BASE_DIR=self.data.parent / "backend"))
        self.save("mat/mat_full_pages.json", {"pages": mat_pages()})
        self.save("reformer/reformer_pages.json", {"pages": reformer_pages()})
        self.enterContext(patch.dict(COURSES, {
            "mat": replace(COURSES["mat"], motion_count=1),
            "reformer": replace(COURSES["reformer"], motion_count=2),
        }))
        self.session = MagicMock()
        catalog = self.enterContext(patch.object(ingest_textbook_bulk, "catalog_session"))
        catalog.return_value.__enter__.return_value = self.session
        self.embed = self.enterContext(patch.object(ingest_textbook_bulk, "embed"))

    def save(self, name, payload):
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def run_command(self, *options):
        output = StringIO()
        call_command("ingest_textbook_bulk", *options, stdout=output)
        return output.getvalue()

    def test_default_only_checks(self):
        self.session.run.return_value = [
            {"motion_id": "sample-pilot", "name": "Sample - Plie 1", "apparatus": "mat"},
        ]
        output = self.run_command()
        self.assertIn("READY mat: motions=1, pages=2", output)
        self.assertIn("left as is): sample-pilot", output)
        self.assertIn("nothing was written", output)
        self.session.begin_transaction.assert_not_called()
        self.embed.assert_not_called()

    def test_id_of_another_motion_stops_before_writing(self):
        self.session.run.return_value = [{"motion_id": "mat-001", "name": "Different", "apparatus": "mat"}]
        with self.assertRaisesMessage(CommandError, "mat-001"):
            self.run_command("--apply")
        self.session.begin_transaction.assert_not_called()

    def test_stops_when_a_motion_is_missing(self):
        self.save("reformer/reformer_pages.json", {"pages": reformer_pages()[:3]})
        with self.assertRaisesMessage(CommandError, "found 1 motions, but the approved IDs cover 2"):
            self.run_command("--apply")
        self.session.begin_transaction.assert_not_called()

    def test_embeds_only_changed_chunks(self):
        rows = [{"section_id": "same", "text": "same"}, {"section_id": "changed", "text": "new"}]
        self.session.run.return_value = [
            {"section_id": "same", "text": "same"}, {"section_id": "changed", "text": "old"},
        ]
        self.embed.return_value = [[1.0]]
        self.assertEqual(ingest_textbook_bulk.add_embeddings(self.session, "bulk-mat", rows, lambda _: None), 1)
        self.embed.assert_called_once_with(["new"])
        self.assertEqual([row["embedding"] for row in rows], [None, [1.0]])

    def test_embedding_failure_writes_nothing(self):
        self.embed.side_effect = OSError
        with self.assertRaisesMessage(CommandError, "Ollama"):
            self.run_command("--apply")
        self.session.begin_transaction.assert_not_called()

    def test_rejects_bad_input(self):
        with self.assertRaisesMessage(CommandError, "--apply"):
            self.run_command("--publish")
        for uri in ("neo4j+s://example.com", "bolt://example.com:7687", "bolt://[bad", ""):
            with self.subTest(uri=uri), override_settings(NEO4J_URI=uri), self.assertRaises(CommandError):
                self.run_command()
        (self.data / "mat/mat_full_pages.json").unlink()
        with self.assertRaisesMessage(CommandError, "mat_full_pages.json"):
            self.run_command()

    def test_compares_with_team_scope(self):
        self.session.run.return_value = []
        scope = {"courses": {
            "mat": {"motions": [{"pages": [[2, 2], [3, 3]]}]},
            "reformer": {"motions": [{"pages": [[2, 2], [3, 3]]}, {"pages": [[4, 4], [5, 5]]}]},
        }}
        self.save("textbook_scope_156.json", scope)
        self.assertIn("Team scope file: matched", self.run_command())
        scope["courses"]["mat"]["motions"][0]["pages"] = [[8, 8], [9, 9]]
        self.save("textbook_scope_156.json", scope)
        with self.assertRaisesMessage(CommandError, "PDF pages [2, 8]"):
            self.run_command()


class RetrievalInputTests(SimpleTestCase):
    @patch("contents.chat_retrieval.catalog_session")
    def test_normalizes_accents_and_reads_course(self, catalog):
        session = catalog.return_value.__enter__.return_value
        session.run.return_value = []
        for question, words, courses in (
            ("Plié — setup?", " plie setup ", []),
            ("리포머 Sample 호흡", " sample ", ["reformer"]),
            ("Sample breathing on the mat", " sample breathing on the mat ", ["mat"]),
        ):
            with self.subTest(question=question):
                retrieve_member_evidence(question)
                values = session.run.call_args.kwargs
                self.assertEqual((values["words"], values["courses"]), (words, courses))
