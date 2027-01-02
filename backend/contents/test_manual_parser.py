from unittest.mock import patch

from django.test import SimpleTestCase

from contents.manual_chunks import build_chunks, render
from contents.manual_parser import MOVEMENT, Line, ManualError, parse_manual
from contents.manual_samples import BOOKS, mat_pages, reformer_pages


@patch.dict("contents.manual_parser.MANUALS", BOOKS)
class ManualParserTests(SimpleTestCase):
    def setUp(self):
        with patch.dict("contents.manual_parser.MANUALS", BOOKS):
            self.fold, self.kite, self.kite2, self.guide = parse_manual("mat", mat_pages())

    def test_two_pages_become_one_motion_with_approved_id(self):
        self.assertEqual([self.fold.id, self.kite.id, self.kite2.id], ["mat-001", "mat-002", "mat-003"])
        self.assertEqual((self.kite.title, self.kite.called), ("The Kite Turn", "Kite 1 (legacy)"))
        self.assertEqual((self.kite.page_start, self.kite.page_end, self.kite.chapter), (4, 5, "FIRST PART"))
        self.assertEqual((self.guide.id, self.guide.kind, self.guide.title), ("mat-guide-1", "guide", "How to read"))

    def test_steps_without_breath_and_wrapped_lines_are_kept(self):
        self.assertEqual(self.kite.values(MOVEMENT)[0], [
            {"breath": "", "text": "Stand tall."}, {"breath": "IN", "text": "Turn slowly."},
            {"breath": "EX", "text": "Return."},
        ])

    def test_practical_check_and_photo_text_do_not_mix_into_other_sections(self):
        self.assertEqual(self.kite.practical_checks, ["Practical check: agree the range first."])
        self.assertEqual(self.kite.values("Finishing Cues"), ["Rest."])
        self.assertEqual(self.kite.values("Repetitions"), ["Two rounds."])
        self.assertEqual(self.kite.values("Key Positions"), ["Photo caption"])

    def test_references_get_names_and_links(self):
        self.assertEqual(self.kite.values("Regression"), ["Use Paper Fold (F01)."])
        self.assertEqual(self.kite.values("Version"), ["Sample version. See F01 (Paper Fold) first."])
        self.assertEqual({link[:2] for link in self.kite.links}, {("mat-001", "regression"), ("mat-001", "related")})
        self.assertEqual(self.kite2.values("Regression"), ["Use O01 (The Kite Turn), as in photo MAT-O02."])
        self.assertEqual([link[:2] for link in self.kite2.links], [("mat-002", "regression")])

    def test_reformer_settings_order_and_page_reference(self):
        a, b, glide, guide = parse_manual("reformer", reformer_pages())
        self.assertEqual([a.id, b.id, glide.id], ["reformer-002", "reformer-001", "reformer-003"])
        self.assertEqual((b.spring, b.footbar, b.headrest, b.chapter), ("R2+Y3", "3", "—", "PUSH WORK"))
        self.assertEqual(b.values("Regression"), ["Go back to page 3 (Press A)."])
        self.assertNotIn("APPROVAL", guide.sections[0][1])

    def test_repeated_section_is_not_overwritten(self):
        pages = mat_pages()
        index = [line.text for line in pages[2]].index("Regression Do less.")
        pages[2].insert(index, Line("Regression Rest first."))
        self.assertEqual(parse_manual("mat", pages)[0].values("Regression"), ["Rest first.", "Do less."])

    def test_unexpected_manual_is_refused(self):
        old = reformer_pages()
        old[2].append(Line("A: B2 / B: B1+R1"))
        missing = mat_pages()
        missing[2] = [line for line in missing[2] if not line.text.startswith("Correction")]
        for manual, pages in (("reformer", old), ("mat", missing), ("mat", mat_pages()[:5]), ("mat", mat_pages()[:2])):
            with self.subTest(manual=manual, pages=len(pages)), self.assertRaises(ManualError):
                parse_manual(manual, pages)

    def test_chunks_for_each_strategy(self):
        parts = {strategy: dict(build_chunks(self.kite, strategy)) for strategy in "ABC"}
        self.assertEqual(list(parts["A"]), ["full"])
        self.assertEqual(list(parts["B"]), ["full", "card"])
        self.assertEqual(list(parts["C"]), ["movement", "teaching"])
        for chunks in parts.values():
            for text in chunks.values():
                self.assertTrue(text.startswith("[Mat | First Part | The Kite Turn]\nAlso called: Kite 1 (legacy)"))
        card = parts["B"]["card"]
        self.assertIn("Practical check: agree the range first.", card)
        self.assertNotIn("Starting Position", card)
        self.assertNotIn("Caution", parts["C"]["movement"])
        self.assertNotIn("Primary", parts["C"]["teaching"])
        full = parts["A"]["full"].splitlines()
        self.assertEqual(set(full), {line for text in parts["C"].values() for line in text.splitlines()})
        for strategy in "ABC":
            self.assertEqual(build_chunks(self.guide, strategy), [("full", render(self.guide))])
