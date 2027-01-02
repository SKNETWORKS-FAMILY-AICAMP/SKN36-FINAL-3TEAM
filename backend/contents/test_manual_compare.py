"""개정판 교재를 승인된 동작 ID와 저장된 교재에 대조한다. 가짜 교재만 쓴다."""

import hashlib
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from contents.manual_compare import compare, count_embeddings, find_pending, list_chapters, read_saved
from contents.manual_ids import read_approved
from contents.manual_parser import ManualError, is_motion_page, parse_manual
from contents.manual_samples import BOOKS, lines, mat_motion, mat_pages, reformer_pages
from contents.models import ManualDocument, SearchChunk
from contents.test_manual_search import load

HEADER = "동작 ID,동작명 (교재 표기),기구,교재 장,인쇄 쪽수"
IDS = f"""{HEADER},참조 번호,이전 이름,확인한 교재,상태
mat-001,Paper Fold,매트,FIRST PART,2–3,F01,,,
mat-002,The Kite Turn,매트,FIRST PART,4–5,O01,,,
mat-003,Kite Turn 2,매트,FIRST PART,6–7,O02,,,
mat-guide-1,How to read,매트,,1,,,,
reformer-001,Press – B,리포머,PUSH WORK,5–6,,,,
reformer-002,Press A,리포머,PUSH WORK,3–4,,,,
reformer-003,Long Glide,리포머,PUSH WORK,7–8,,,,
reformer-guide-1,How to set up,리포머,,2,,,,
"""
SHA = hashlib.sha256(b"synthetic").hexdigest()

def edit(pages, old, new):
    """한 줄만 바꾼 교재"""
    changed = [[type(line)(line.text.replace(old, new), line.starts_paragraph) for line in page] for page in pages]
    assert changed != pages, old
    return changed


def add_contents(pages, title=1):
    """맨 뒤에 목차를 붙인다. 실제 교재처럼 동작 이름과 시작하는 쪽을 적는다."""
    entries = [f"{page[title].text} {number}" for number, page in enumerate(pages, 1) if is_motion_page(page)]
    return [*pages, lines("\n".join(["CONTENTS", *entries]))]


def reformer_book():
    guide, *motions = reformer_pages()[1:]
    return [lines("01 PUSH WORK 3\nPress A 3\nPress – B 5\nLong Glide 7"), guide, *motions]


def swapped_pages():
    """세 번째 동작을 맨 앞으로 옮긴 개정판. 동작 수는 같다."""
    guide, *rest = mat_pages()
    return [guide, *rest[4:], *rest[:4]]


def other_motion(title):
    """이름도 내용도 다른 동작"""
    first, second = mat_motion(title, primary="Omega tissue", movement="IN Roll sideways along the bench.\nEX Wait there.")
    words = "crate lever bench wheel plank rope " * 20
    return [first, [type(line)(words if line.text == "Stay slow." else line.text) for line in second]]


class CompareTestCase(TestCase):
    def setUp(self):
        for module in ("manual_parser", "manual_reader", "manual_ids"):
            self.enterContext(patch.dict(f"contents.{module}.MANUALS", BOOKS))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ids = self.write_ids(IDS)

    def write_ids(self, text, encoding="utf-8-sig"):
        path = self.folder / "ids.csv"
        path.write_text(text, encoding=encoding)
        return path

    def compare_mat(self, pages, contents=True):
        pages = add_contents(pages) if contents else pages
        return compare("mat", pages, read_approved(self.ids)["mat"], read_saved("mat"), SHA)

    def assert_conflict(self, result, *texts):
        self.assertFalse(result.ready)
        for text in texts:
            self.assertTrue(any(text in conflict for conflict in result.conflicts), (text, result.conflicts))


class ApprovedIdTests(CompareTestCase):
    def test_reads_excel_csv(self):
        approved = read_approved(self.ids)
        self.assertEqual([item.id for item in approved["reformer"]],
                         ["reformer-001", "reformer-002", "reformer-003", "reformer-guide-1"])
        self.assertEqual((approved["mat"][1].title, approved["mat"][1].pages), ("The Kite Turn", (4, 5)))

    def test_old_list_uses_first_reference_codes(self):
        rows = [",".join(row.split(",")[:5]) for row in IDS.splitlines() if "guide" not in row]
        approved = read_approved(self.write_ids("\n".join([*rows, "mat-004,Box Roll,매트,FIRST PART,8–9"])))
        self.assertEqual([item.code for item in approved["mat"]], ["F01", "O01", "O02", ""])

    def test_wrong_list_is_refused(self):
        row = "mat-004,Box Roll,매트,FIRST PART,8–9,,,,\n"
        for text, message in (
            ("", "비어"), (f"{HEADER}\n", "비어"), ("동작 ID\nmat-001\n", "칸이 없습니다"),
            (IDS + row.replace("mat-004", "mat-003"), "같은 동작 ID"), (IDS + row.replace("Box Roll", "KITE TURN 2"), "같은 동작 이름"),
            (IDS + row.replace("9,", "9,F01", 1), "같은 참조 번호"), (IDS + row.replace(",\n", ",삭제\n"), "상태"),
            (IDS + row.replace("mat-004", "Mat 4"), "형식"), (IDS + row.replace("mat-004", "chair-004"), "형식"),
            (IDS + row.replace("mat-004", f"mat-{'1' * 47}"), "형식"),
            (IDS + row.replace("8–9", "9–8"), "쪽수"), (IDS + row.replace("Box Roll", ""), "이름이 없습니다"),
        ):
            with self.subTest(message=message, text=text[-40:]), self.assertRaisesMessage(ManualError, message):
                read_approved(self.write_ids(text))
        with self.assertRaisesMessage(ManualError, "CSV UTF-8"):
            read_approved(self.write_ids(IDS.replace("–", "-"), encoding="cp949"))


class CompareTests(CompareTestCase):
    def test_first_load_matches_approved_list(self):
        result = self.compare_mat(mat_pages())
        self.assertEqual((result.conflicts, result.changes, result.unchanged), ([], {}, 4))
        self.assertTrue(result.ready)

    def test_first_load_shows_difference_from_approved_list(self):
        self.write_ids(IDS.replace("FIRST PART,4–5", "SECOND PART,4–5").replace("FIRST PART,6–7", "FIRST PART,8–9"))
        self.assertEqual(self.compare_mat(mat_pages()).changes, {"mat-002": ["챕터"], "mat-003": ["쪽수"]})

    def test_same_manual_has_nothing_to_save(self):
        load("mat", "reformer")
        for manual, pages in (("mat", add_contents(mat_pages())), ("reformer", reformer_book())):
            with self.subTest(manual=manual):
                result = compare(manual, pages, read_approved(self.ids)[manual], read_saved(manual), SHA)
                self.assertEqual((result.conflicts, result.changes, result.unchanged), ([], {}, 4))
                self.assertEqual(count_embeddings(manual, result.documents), (0, 13))

    def test_only_changed_motion_is_reported(self):
        load("mat")
        result = self.compare_mat([*mat_pages()[:2], *edit(mat_pages()[2:3], "Stay slow.", "Stay very slow."), *mat_pages()[3:]])
        self.assertEqual((result.changes, result.unchanged), ({"mat-001": ["내용"]}, 3))
        # 바뀐 문장이 든 전체, 안전 카드, 티칭만 다시 임베딩한다.
        self.assertEqual(count_embeddings("mat", result.documents)[0], 3)

    def test_changed_alias_is_reported(self):
        load("mat")
        result = self.compare_mat(edit(mat_pages(), "Also called Fold", "Also called Crease"))
        self.assertEqual(result.changes, {"mat-001": ["다른 이름"]})

    def test_saved_id_that_differs_from_list_is_conflict(self):
        load("mat")
        self.write_ids(IDS.replace("mat-001,Paper Fold", "mat-002,Paper Fold").replace(
            "mat-002,The Kite Turn", "mat-001,The Kite Turn"))
        self.assert_conflict(self.compare_mat(mat_pages()), "mat-001: 같은 이름의 동작이 기준표에서는 mat-002입니다.")
        self.write_ids("\n".join(row for row in IDS.splitlines() if "mat-003" not in row))
        self.assert_conflict(self.compare_mat(mat_pages()), "mat-003: DB에는 있지만 기준표에 없습니다.")

    def test_same_name_twice_is_conflict(self):
        self.assert_conflict(self.compare_mat(edit(mat_pages(), "Kite Turn 2", "PAPER FOLD")), "paper fold")

    def test_chapters_follow_pages(self):
        self.assertEqual(list_chapters(parse_manual("reformer", reformer_pages())), [("PUSH WORK", 3, 3)])

    def test_pending_marks(self):
        pages = reformer_pages()
        self.assertEqual(find_pending(pages, parse_manual("reformer", pages)), ([2], []))
        pages = mat_pages()
        # "depending"은 검토 중이라는 뜻이 아니다.
        pages[1], pages[3] = (edit([page], "Rest.", text)[0] for page, text in (
            (pages[1], "Rest, depending on the class."), (pages[3], "Rest. Count pending.")))
        self.assertEqual(find_pending(pages, parse_manual("mat", pages)), ([], ["mat-002"]))


class ReferenceTests(CompareTestCase):
    """본문의 F18, page 34가 가리키는 동작과 Regression·Progression·Alternative 연결"""

    def links(self, documents):
        return {item.title: sorted(link[:2] for link in item.links) for item in documents if item.links}

    def test_reordered_manual_keeps_ids_and_links(self):
        load("mat")
        before = self.links(parse_manual("mat", mat_pages()))
        self.assertEqual(before, {
            "The Kite Turn": [("mat-001", "regression"), ("mat-001", "related")],
            "Kite Turn 2": [("mat-002", "regression")]})
        # 챗봇 적재에 쓰는 파서는 순서로 번호를 매겨 "Paper Fold (F01)"을 맨 앞의 다른 동작에 연결한다.
        first, *_ = parsed = parse_manual("mat", swapped_pages())
        self.assertEqual((first.id, first.title), ("mat-001", "Kite Turn 2"))
        self.assertEqual(self.links(parsed)["The Kite Turn"][0], (first.id, "regression"))

        result = self.compare_mat(swapped_pages())
        self.assertEqual(result.conflicts, [])
        self.assertEqual({item.title: item.id for item in result.documents}, {
            "Paper Fold": "mat-001", "The Kite Turn": "mat-002", "Kite Turn 2": "mat-003", "How to read": "mat-guide-1"})
        self.assertEqual(self.links(result.documents), before)
        self.assertEqual(result.links, [])
        # 본문에 덧붙인 동작 이름도 그대로여서 내용이 바뀌지 않는다.
        self.assertEqual(result.changes, {item: ["쪽수"] for item in ("mat-001", "mat-002", "mat-003")})
        self.assertEqual(count_embeddings("mat", result.documents)[0], 0)

    def test_every_variation_keeps_its_target(self):
        pages = edit(mat_pages(), "Progression Do more.", "Progression Try F01.\nAlternative Try O02.")
        pages = [[part for line in page for part in (lines(line.text) if "\n" in line.text else [line])] for page in pages]
        kinds = {item.id: {kind: target for target, kind, _ in item.links}
                 for item in self.compare_mat([pages[0], *pages[5:], *pages[1:5]]).documents}
        self.assertEqual(kinds["mat-002"], {
            "related": "mat-001", "regression": "mat-001", "progression": "mat-001", "alternative": "mat-003"})

    def test_reference_without_target_is_conflict(self):
        for old, new in (("Use O01,", "Use F09,"), ("Use O01,", "See page 1,")):
            with self.subTest(new=new):
                self.assert_conflict(self.compare_mat(edit(mat_pages(), old, new)), "mat-003: 본문의 ", "해당하는 동작이 없습니다")

    def test_renumbered_reference_is_found_by_name_beside_it(self):
        for text in ("Use Paper Fold (O02).", "Use Paper Fold on page 6.", "Use O02 Paper Fold."):
            with self.subTest(text=text):
                self.assert_conflict(
                    self.compare_mat(edit(mat_pages(), "Use Paper Fold (F01).", text)), "mat-003인데 옆에 적힌 이름은 mat-001")
        # 교재가 번호를 다시 매긴 것이 맞으면 기준표의 참조 번호를 고친다.
        self.write_ids(IDS.replace(",F01,", ",X,").replace(",O02,", ",F01,").replace(",X,", ",O02,"))
        pages = edit(edit(mat_pages(), "See F01", "See O02"), "Paper Fold (F01)", "Paper Fold (O02)")
        self.assertEqual(self.compare_mat(pages).conflicts, [])

    def test_page_reference_not_updated_after_move_is_conflict(self):
        load("reformer")
        contents, guide, a1, a2, b1, b2, c1, c2 = reformer_book()
        contents = lines("01 PUSH WORK 3\nLong Glide 3\nPress A 5\nPress – B 7")
        known = read_approved(self.ids)["reformer"], read_saved("reformer")
        stale = [contents, guide, c1, c2, a1, a2, b1, b2]
        self.assert_conflict(compare("reformer", stale, *known), "reformer-001: regression 문장은 그대로인데")
        result = compare("reformer", edit(stale, "page 3", "page 5"), *known)
        self.assertEqual((result.conflicts, result.links), ([], []))

    def test_changed_link_is_listed(self):
        load("mat")
        result = self.compare_mat(edit(mat_pages(), "Use O01,", "Use F01,"))
        self.assertEqual(result.links, [("mat-003", "regression", ["mat-002"], ["mat-001"])])


class IdentityTests(CompareTestCase):
    """이름 변경과 다른 동작으로의 교체"""

    def setUp(self):
        super().setUp()
        load("mat")

    def test_new_name_gets_no_id(self):
        result = self.compare_mat(edit(mat_pages(), "Kite Turn 2", "Star Gaze"))
        self.assertEqual([(kind, old.id, item.id) for kind, old, item in result.pairs], [("이름 변경 후보", "mat-003", "new:6")])
        self.assertFalse(result.ready)
        self.assertEqual(result.next_number, 4)
        result = self.compare_mat([*mat_pages()[:5], *other_motion("Kite Turn 3")])
        self.assertEqual([(kind, old.id) for kind, old, _ in result.pairs], [("교체 후보", "mat-003")])

    def test_rename_needs_old_name(self):
        pages = edit(mat_pages(), "Kite Turn 2", "Star Gaze")
        self.write_ids(IDS.replace("Kite Turn 2", "Star Gaze"))
        self.assert_conflict(self.compare_mat(pages), "mat-003: 저장된 이름은 'Kite Turn 2'")
        self.write_ids(IDS.replace("mat-003,Kite Turn 2,매트,FIRST PART,6–7,O02,,", "mat-003,Star Gaze,매트,FIRST PART,6–7,O02,Kite Turn 2,"))
        result = self.compare_mat(pages)
        self.assertEqual(result.conflicts, [])
        self.assertIn("이름", result.changes["mat-003"])

    def test_reused_id_is_refused_even_with_old_name(self):
        pages = [*mat_pages()[:5], *other_motion("Box Roll")]
        row = "mat-003,Box Roll,매트,FIRST PART,6–7,O02,Kite Turn 2,"
        self.write_ids(IDS.replace("mat-003,Kite Turn 2,매트,FIRST PART,6–7,O02,,", row))
        self.assert_conflict(self.compare_mat(pages), "mat-003: 저장된 내용과")
        # 사람이 이 교재 파일을 보고 같은 동작이라고 적으면 지나간다. 다른 파일에는 쓸 수 없다.
        for sha256, ready in ((SHA[:12], True), ("0" * 12, False)):
            with self.subTest(ready=ready):
                self.write_ids(IDS.replace("mat-003,Kite Turn 2,매트,FIRST PART,6–7,O02,,", row + sha256))
                self.assertEqual(self.compare_mat(pages).ready, ready)

    def test_same_name_with_other_content_is_refused(self):
        self.assert_conflict(self.compare_mat([*mat_pages()[:5], *other_motion("Kite Turn 2")]), "mat-003: 저장된 내용과")

    def test_swapped_names_are_refused(self):
        pages = [*other_motion("Paper Fold"), *mat_motion("The Kite Turn"), *mat_motion("Kite Turn 2")]
        pages = [mat_pages()[0], *pages]
        ManualDocument.objects.filter(pk="mat-002").update(
            sections=next(item for item in parse_manual("mat", pages) if item.title == "Paper Fold").sections)
        self.assert_conflict(self.compare_mat(pages), "mat-001: 저장된 내용과", "mat-002의 내용과 더 비슷합니다")

    def test_removed_motion_needs_retired_mark_and_keeps_number(self):
        pages = mat_pages()[:5]
        result = self.compare_mat(pages)
        self.assertEqual(([item.id for item in result.missing], result.ready), (["mat-003"], False))
        self.write_ids(IDS.replace("6–7,O02,,,", "6–7,O02,,,사용 중지"))
        result = self.compare_mat(pages)
        self.assertEqual((result.conflicts, result.missing, result.next_number), ([], [], 4))
        self.assert_conflict(self.compare_mat(mat_pages()), "mat-003: 사용을 중지한 동작이 새 교재에 다시 있습니다.")

    def test_added_motion_waits_for_approval(self):
        pages = [*mat_pages(), *other_motion("Box Roll")]
        result = self.compare_mat(pages)
        self.assertEqual(([item.id for item in result.new], result.pairs, result.conflicts), (["new:8"], [], []))
        self.write_ids(IDS + "mat-004,Box Roll,매트,FIRST PART,8–9,,,,\n")
        result = self.compare_mat(pages)
        self.assertTrue(result.ready)
        self.assertEqual(result.changes, {"mat-004": ["처음 저장"]})


class StructureTests(CompareTestCase):
    """공통 안내의 위치와 동작 수가 바뀐 교재"""

    def test_moved_guide_is_found_by_title(self):
        load("mat")
        guide, *rest = mat_pages()
        result = self.compare_mat([*rest, guide])
        self.assertEqual(result.conflicts, [])
        self.assertEqual(result.changes["mat-guide-1"], ["쪽수"])
        text = next(item for item in result.documents if item.id == "mat-guide-1").sections[0][1]
        self.assertIn("Stop when it hurts.", text)
        self.assertNotIn("Paper Fold", text)

    def test_saved_guide_title_is_used_when_list_has_none(self):
        load("mat")
        self.write_ids("\n".join(row for row in IDS.splitlines() if "guide" not in row))
        guide, *rest = mat_pages()
        self.assertEqual(self.compare_mat([*rest, guide]).conflicts, [])

    def test_guide_on_fixed_page_is_not_trusted(self):
        self.write_ids("\n".join(row for row in IDS.splitlines() if "guide" not in row))
        guide, *rest = mat_pages()
        self.assert_conflict(self.compare_mat([*rest, guide]), "1쪽을 두 번 읽었습니다", "7쪽이 어느 동작이나")

    def test_lost_or_repeated_guide_is_conflict(self):
        pages = mat_pages()
        self.assert_conflict(self.compare_mat(edit(pages, "How to read", "Before you start")), "mat-guide-1: 공통 안내를", "1쪽이 어느")
        self.assert_conflict(self.compare_mat([*pages, pages[0]]), "(2곳)")

    def test_two_page_guide(self):
        self.write_ids(IDS.replace("How to read,매트,,1", "How to read,매트,,1–2"))
        guide, *rest = mat_pages()
        second = lines("MAT GUIDE\nHow to read\nAsk before you start.")
        result = self.compare_mat([*rest, guide, second])
        self.assertEqual(result.conflicts, [])
        self.assertIn("Ask before", result.documents[-1].sections[0][1])
        self.assert_conflict(self.compare_mat([second, *rest, guide]), "공통 안내를 제목으로", "(2곳)")

    def test_unknown_page_is_conflict(self):
        extra = lines("NEW PART\nUsing a strap\nHold both ends.")
        self.assert_conflict(self.compare_mat([*mat_pages(), extra]), "8쪽이 어느 동작이나")

    def test_motion_with_broken_heading_is_not_skipped(self):
        # 제목이 깨진 새 동작은 동작으로 읽히지 않아, 동작 수만 세면 모르고 지나간다.
        broken = edit(other_motion("Box Roll"), "Exercise Focus & Anatomy", "Exercise Focus")
        self.assert_conflict(self.compare_mat([*mat_pages(), *broken]), "8쪽이 어느", "9쪽이 어느")

    def test_contents_page_must_agree(self):
        pages = add_contents(mat_pages())
        for old, new, message in (
            ("Kite Turn 2 6", "Kite Turn 2 9", "않은 동작: mat-003(6쪽)"), ("Kite Turn 2 6", "Star Gaze 6", "결과에 없는 쪽: 6"),
            ("Kite Turn 2 6", "Kite Turn 2 6 Box Roll 99", "결과에 없는 쪽: 99"),
        ):
            with self.subTest(new=new):
                self.assert_conflict(self.compare_mat(edit(pages, old, new), contents=False), message)
        self.assert_conflict(self.compare_mat(mat_pages(), contents=False), "목차를 찾지 못해")


class CommandTests(CompareTestCase):
    def run_command(self, pages, **options):
        output = io.StringIO()
        pdf = self.folder / "book.pdf"
        pdf.write_bytes(b"synthetic")
        with patch("contents.management.commands.compare_manuals.read_pdf", return_value=pages):
            try:
                call_command("compare_manuals", mat=str(pdf), stdout=output, no_color=True,
                             **{"ids": str(self.ids)} | options)
            except CommandError as error:
                return output.getvalue(), str(error)
        return output.getvalue(), ""

    def test_reads_only(self):
        load("mat")
        before = list(ManualDocument.objects.order_by("id").values()), list(SearchChunk.objects.values_list("id", flat=True))
        with CaptureQueriesContext(connection) as queries, \
                patch("contents.embeddings.embed_texts") as embed, patch("contents.member_chat.ask_model") as ask:
            output, error = self.run_command(add_contents(swapped_pages()))
        self.assertEqual(error, "")
        self.assertTrue(all(query["sql"].startswith("SELECT") for query in queries))
        embed.assert_not_called()
        ask.assert_not_called()
        self.assertEqual(before, (list(ManualDocument.objects.order_by("id").values()),
                                  list(SearchChunk.objects.values_list("id", flat=True))))
        self.assertIn("[변경] mat-003: 쪽수", output)
        self.assertIn("새로 임베딩할 글 0/13개. 임베딩 모델이나 버전이 바뀌었으면 13개 모두", output)
        self.assertIn("CHECK ONLY", output)
        # 비교는 통과해도 순서로 ID를 매기는 적재 명령에는 아직 쓸 수 없다.
        self.assertIn("[저장 금지]", output)
        self.assertNotIn("[저장 금지]", self.run_command(add_contents(mat_pages()))[0])

    def test_manual_text_is_not_printed(self):
        load("mat")
        pages = edit(mat_pages(), "Stay slow.", "Secret sentence, see page 6.")
        self.assertNotIn("Secret", self.run_command(add_contents(pages))[0])

    def test_open_question_fails(self):
        guide, *rest = mat_pages()
        output, error = self.run_command(add_contents([guide, *other_motion("Box Roll"), *rest[:4]]))
        self.assertIn("mat", error)
        self.assertIn("[신규 후보] Box Roll (2쪽)", output)
        self.assertIn("[삭제 후보] mat-003: Kite Turn 2", output)
        self.assertIn("mat-004부터", output)
        output, _ = self.run_command(add_contents(edit(mat_pages(), "Kite Turn 2", "Star Gaze")))
        self.assertIn("[이름 변경·교체 확인] mat-003: Kite Turn 2 → Star Gaze (6쪽)", output)

    def test_manual_with_other_structure_fails(self):
        output, error = self.run_command(mat_pages()[:2])
        self.assertIn("멈춤", output)
        self.assertIn("mat", error)

    def test_without_database(self):
        with self.assertNumQueries(0):
            output, error = self.run_command(add_contents(mat_pages()), no_db=True)
        self.assertEqual(error, "")
        self.assertIn("내용과 동작 교체는 비교하지 않았습니다", output)

    def test_missing_files(self):
        self.assertIn("none.csv", self.run_command(mat_pages(), ids="none.csv")[1])
        with self.assertRaisesMessage(CommandError, "--mat"):
            call_command("compare_manuals", ids=str(self.ids))
        with self.assertRaisesMessage(CommandError, "--ids"):
            call_command("compare_manuals", mat="book.pdf")
