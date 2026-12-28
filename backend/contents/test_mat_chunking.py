import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase

from .chunk_mat_pages import build_corpus
from .extract_reformer_pages import extract_pages


def synthetic_pdf():
    """A two-page PDF with an unmapped cover and printed footer 11 on PDF page 2."""
    cover = b"BT /F1 12 Tf 50 700 Td (Synthetic cover) Tj ET"
    page = b"BT /F1 12 Tf 50 700 Td (Demo Mat Movement) Tj ET BT /F1 12 Tf 285 18 Td (11) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 /MediaBox [0 0 612 792] >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        *(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream" for stream in (cover, page)),
    ]
    result = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{index} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(result)


class MatChunkingTests(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pdf = folder / "synthetic-mat.pdf"
        self.pdf.write_bytes(synthetic_pdf())
        self.mapping = folder / "mat-map.json"
        self.movement = {"motion_id": "mat-demo-001", "motion_name": "Demo Mat Movement", "printed_page": 11}

    def build(self, mapping):
        self.mapping.write_text(json.dumps(mapping), encoding="utf-8")
        return build_corpus(self.pdf, self.mapping, "Synthetic Mat Manual", "Demo v1")

    def test_both_page_numbers_and_motion_are_preserved(self):
        corpus = self.build({"2": self.movement})
        self.assertEqual(corpus["source_sha256"], hashlib.sha256(self.pdf.read_bytes()).hexdigest())
        self.assertEqual(corpus["chunks"], [{
            **self.movement, "chunk_id": "mat-p002-01", "pdf_page": 2, "text": "Demo Mat Movement",
        }])
        # The existing extractor still expects printed numbers to match PDF numbers by default.
        self.assertIsNone(extract_pages(self.pdf)[1]["printed_page"])

    def test_wrong_footer_and_nonexistent_pdf_page_are_rejected(self):
        for pdf_page in ("2", "3"):
            with self.subTest(pdf_page=pdf_page), self.assertRaisesRegex(ValueError, f"PDF page {pdf_page}"):
                self.build({pdf_page: {**self.movement, "printed_page": 12}})

    def test_one_motion_id_cannot_map_to_two_names(self):
        with self.assertRaisesRegex(ValueError, "One motion ID maps to different names"):
            self.build({"1": self.movement, "2": {**self.movement, "motion_name": "Other movement"}})

    def test_duplicate_pdf_page_keys_are_rejected(self):
        encoded = json.dumps(self.movement)
        self.mapping.write_text(f'{{"2": {encoded}, "2": {encoded}}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate page-map key: 2"):
            build_corpus(self.pdf, self.mapping, "Synthetic Mat Manual", "Demo v1")
