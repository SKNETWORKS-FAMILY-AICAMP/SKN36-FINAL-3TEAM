import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from .management.commands import ingest_textbook_pilot


class TextbookPilotTests(SimpleTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(BASE_DIR=root / "backend"))
        self.file = root / "data/mat/ab/pilot-b-chunks.json"
        self.file.parent.mkdir(parents=True)
        self.payload = {
            "course": "mat",
            "strategy": "fixed_400_overlap_80",
            "chunks": [{
                "motion_name": "Synthetic test motion", "printed_page": 4, "pdf_page": 7,
                "text": "This is the synthetic input.",
            }],
        }
        self.save_input()

    def save_input(self):
        self.file.write_text(json.dumps(self.payload), encoding="utf-8")

    def run_command(self, *options):
        output = StringIO()
        call_command(
            "ingest_textbook_pilot", "--course", "mat", "--motion-id", "synthetic-pilot",
            "--title", "Synthetic notes", "--edition", "Demo", "--alias", "Test motion",
            "--topic", "4=setup", *options, stdout=output,
        )
        return output.getvalue()

    def test_validation_only_uses_no_database_or_embedding(self):
        with patch.object(ingest_textbook_pilot, "embed") as embed, patch.object(
            ingest_textbook_pilot, "catalog_session"
        ) as catalog:
            self.assertEqual(self.run_command(), "Pilot input valid: mat, chunks=1, printed_pages=4\n")
        embed.assert_not_called()
        catalog.assert_not_called()

    def test_mixed_motion_and_missing_topic_are_rejected(self):
        for change in [
            {"motion_name": "Unreviewed second motion"},
            {"printed_page": 5},
        ]:
            with self.subTest(change=change):
                first = self.payload["chunks"][0]
                self.payload["chunks"] = [first, {**first, **change}]
                self.save_input()
                with self.assertRaisesMessage(CommandError, "Invalid local pilot input"):
                    self.run_command()

    def test_remote_neo4j_is_rejected_before_embedding(self):
        with self.settings(NEO4J_URI="bolt://remote.example:7687"), patch.object(
            ingest_textbook_pilot, "embed"
        ) as embed:
            with self.assertRaisesMessage(CommandError, "Use a local bolt:// address"):
                self.run_command("--apply")
        embed.assert_not_called()
