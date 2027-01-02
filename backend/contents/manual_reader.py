"""개정판 PDF를 승인된 동작 ID로 읽는다. DB와 AI 모델은 쓰지 않는다.

manual_parser.parse_manual은 동작 ID, 본문 참조 번호, 공통 안내의 쪽을 교재 순서와 고정된 쪽 번호로 정한다.
개정판에서는 셋 다 어긋날 수 있어, 여기서는 이름으로 찾고 찾지 못한 것은 추측하지 않고 문제로 돌려준다.
"""

import re
import unicodedata
from dataclasses import replace

from .manual_parser import (
    MANUALS, MOVEMENT, OLD_SPRING_EXAMPLES, ManualError, is_motion_page, normalize, parse_guide, parse_motion,
    read_chapters, resolve_references,
)

# 승인된 ID가 정해지기 전의 임시 이름. 동작 ID 형식에 맞지 않아 실수로 저장할 수 없다.
UNASSIGNED = "new:"
# resolve_references와 같은 표기. 사진 번호 "MAT-A03"은 동작 번호가 아니다.
REFERENCE = re.compile(r"(?<![\w-])(?:(?P<code>[FOA]\d{2}B?)|pages? (?P<page>\d{1,3}))\b")
ENTRY = re.compile(r"[a-z][^\d]* (\d{1,3})(?=\s|$)")  # 목차의 "동작 이름 쪽수". 챕터 이름은 대문자라 걸리지 않는다.


def read_manual(manual, pages, known):
    """(승인된 ID를 붙인 동작과 공통 안내, 사람이 확인할 문제 목록)"""
    if any(OLD_SPRING_EXAMPLES.search(line.text) for lines in pages for line in lines):
        raise ManualError("스프링 예시가 A/B 두 가지인 예전 교재입니다. 새 교재 파일을 넣어 주세요.")
    motions = read_motions(manual, pages, known)
    codes = {item.code: item.id for item in known if item.code and not item.retired}
    problems = find_reference_problems(motions, codes)
    # 파서는 참조 번호를 교재 순서에 맞춰 읽으므로, 지금 순서에 맞게 다시 늘어놓아 넘긴다.
    by_id = {document_id: code for code, document_id in codes.items()}
    resolve_references(
        replace(MANUALS[manual], codes=tuple(by_id.get(item.id, item.id) for item in motions)), motions)
    guides, guide_problems = read_guides(manual, pages, [item for item in known if item.kind == "guide"])
    documents = motions + guides
    return documents, [*problems, *guide_problems, *find_page_problems(pages, documents),
                       *find_contents_problems(pages, motions)]


def read_motions(manual, pages, known):
    ids = {normalize(item.title): item.id for item in known if item.kind == "exercise" and not item.retired}
    chapters = read_chapters(pages) if manual == "reformer" else []
    motions = []
    for number, lines in enumerate(pages, start=1):
        if not is_motion_page(lines):
            continue
        if number == len(pages) or not pages[number] or pages[number][0].text != "Caution":
            raise ManualError(f"{number}쪽 동작의 오른쪽 쪽을 찾지 못했습니다.")
        chapter = next((name for start, name in reversed(chapters) if start <= number), "")
        motion = parse_motion(manual, number, f"{UNASSIGNED}{number}", chapter, lines, pages[number])
        motion.id = ids.get(normalize(motion.title), motion.id)
        motions.append(motion)
    return motions


# 본문이 가리키는 동작

def find_reference_problems(motions, codes):
    """가리키는 동작이 없거나, 옆에 적힌 동작 이름과 다른 참조. 파서가 본문을 고치기 전에 불러야 한다."""
    by_id = {item.id: item for item in motions}
    by_page = {page: item for item in motions for page in (item.page_start, item.page_end)}
    titles = sorted(((normalize(item.title), item) for item in motions), key=lambda pair: -len(pair[0]))
    problems = []
    for item in motions:
        for text in motion_texts(item):
            for match in REFERENCE.finditer(text):
                target = by_id.get(codes.get(match["code"])) if match["code"] else by_page.get(int(match["page"]))
                named = find_named(text, match, titles)
                if target is None:
                    problems.append(f"{item.id}: 본문의 {match[0]}에 해당하는 동작이 없습니다.")
                elif named and named is not target:
                    problems.append(f"{item.id}: 본문의 {match[0]}은 {target.id}인데 옆에 적힌 이름은 {named.id}입니다.")
    return list(dict.fromkeys(problems))


def motion_texts(item):
    for name, value in item.sections:
        yield from (step["text"] for step in value) if name == MOVEMENT else (value,)
    yield from item.practical_checks


def find_named(text, match, titles):
    """참조 바로 옆에 적힌 동작. "Paper Fold (F01)", "Paper Fold on page 2", "F01 Paper Fold" """
    before = f" {normalize(re.sub(r'\b(?:on|see)\W*$', '', text[:match.start()].rstrip(' (')))}"
    after = f"{normalize(text[match.end():])} " if text[match.end():match.end() + 1] == " " else ""
    return next((item for title, item in titles if before.endswith(f" {title}") or after.startswith(f"{title} ")), None)


# 공통 안내와 쪽 구성

def guide_title(lines):
    """공통 안내의 제목. parse_guide와 같은 줄이다."""
    texts = [line.text for line in lines]
    return next((text for text in texts if text.upper() != text), texts[0] if texts else "")


def read_guides(manual, pages, known):
    """공통 안내를 제목으로 찾는다. 기준이 아직 없으면 정해진 쪽에서 읽는다."""
    if not known:
        return [parse_guide(manual, index, first, last, pages)
                for index, (first, last) in enumerate(MANUALS[manual].guides, 1) if last <= len(pages)], []
    guides, problems = [], []
    for item in known:
        if item.retired:
            continue
        found = [number for number, lines in enumerate(pages, start=1)
                 if normalize(guide_title(lines)) == normalize(item.title) and is_text_page(pages, number)]
        last = found[0] + item.pages[1] - item.pages[0] if found else 0
        # 두 쪽짜리 안내는 오른쪽에도 같은 제목이 있다.
        if not found or found[-1] > last or last > len(pages):
            problems.append(f"{item.id}: 공통 안내를 제목으로 찾지 못했습니다. ({len(found)}곳)")
            continue
        guide = parse_guide(manual, 0, found[0], last, pages)
        guide.id = item.id
        guides.append(guide)
    return guides, problems


def is_index(lines):
    """목차나 챕터 표지. 대부분의 줄이 쪽수로 끝난다."""
    numbered = sum(bool(re.search(r"[A-Za-z)] \d{1,3}$", line.text)) for line in lines)
    return lines[0].text in ("CONTENTS", "CHAPTER") or numbered * 2 > len(lines)


def is_text_page(pages, number):
    """동작이나 공통 안내처럼 반드시 읽어야 하는 쪽. 빈 쪽, 표지, 목차, 챕터 표지, 참고 문헌은 아니다."""
    lines = pages[number - 1]
    cover = number in (1, len(pages)) and all(line.text.isupper() for line in lines)
    return bool(lines) and not cover and lines[0].text != "REFERENCES" and not is_index(lines)


def find_page_problems(pages, documents):
    """읽지 않은 쪽, 두 번 읽은 쪽, 안내가 아닌 쪽을 안내로 읽은 곳. 안내 위치가 밀리거나 동작을 놓치면 여기서 드러난다."""
    owners = {}
    for item in documents:
        for number in range(item.page_start, item.page_end + 1):
            owners.setdefault(number, []).append(item.id)
    problems = []
    for number in range(1, len(pages) + 1):
        found, expected = owners.get(number, []), is_text_page(pages, number)
        if len(found) > 1:
            problems.append(f"{number}쪽을 두 번 읽었습니다: {', '.join(found)}")
        elif expected and not found:
            problems.append(f"{number}쪽이 어느 동작이나 공통 안내에도 들어 있지 않습니다.")
        elif found and not expected:
            problems.append(f"{number}쪽은 본문이 아닌데 {found[0]}로 읽었습니다.")
    return problems


def strip_accents(value):
    return "".join(letter for letter in unicodedata.normalize("NFKD", value) if not unicodedata.combining(letter))


def find_contents_problems(pages, motions):
    """목차에 적힌 동작 이름과 쪽수가 읽은 결과와 다른 곳. 교재 스스로 적은 목록이라 동작 수도 함께 확인된다."""
    index = [strip_accents(line.text) for lines in pages if lines and is_index(lines) for line in lines]
    if not index:
        return ["목차를 찾지 못해 동작 수와 쪽수를 확인할 수 없습니다."]
    wrong, listed = set(), set()
    entries = {item.id: re.compile(
        r"\b" + r"\W+".join(re.findall(r"\w+", strip_accents(item.title))) + rf"\W+{item.page_start}(?=\s|$)",
        re.IGNORECASE) for item in motions}
    for text in index:
        for document_id, entry in entries.items():
            text, count = entry.subn(" ", text)
            if count:
                listed.add(document_id)
        for page in ENTRY.findall(text):
            # 공통 안내와 참고 문헌도 목차에 있다. 동작이 시작하는 쪽이면 이름이 다른 것이다.
            if int(page) > len(pages) or not pages[int(page) - 1] or is_motion_page(pages[int(page) - 1]) \
                    or pages[int(page) - 1][0].text == "Caution":
                wrong.add(int(page))
    missing = [f"{item.id}({item.page_start}쪽)" for item in motions if item.id not in listed]
    return [*([f"목차에 이 이름과 쪽수로 적혀 있지 않은 동작: {', '.join(missing)}"] if missing else []),
            *([f"목차에는 있지만 읽은 결과에 없는 쪽: {', '.join(map(str, sorted(wrong)))}"] if wrong else [])]
