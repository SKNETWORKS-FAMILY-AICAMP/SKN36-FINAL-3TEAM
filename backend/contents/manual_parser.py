"""강사용 교재 PDF를 동작별 레코드로 나눈다. DB와 AI 모델은 사용하지 않는다."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field


# 한 문단 안의 줄 간격은 12~15pt이고, 문단이 바뀌면 그보다 넓다.
PARAGRAPH_GAP = 16
FOCUS_HEADING = "Exercise Focus & Anatomy"
FOCUS = ("Purpose", "Primary", "Assisting", "Stabilising", "Repetitions")
VARIATIONS = ("Regression", "Progression", "Alternative")
MOVEMENT = "Movement & Breathing"
KEY_POSITIONS = "Key Positions"
HEADINGS = {name.casefold(): name for name in (
    "Mat Setup", "Equipment Setup", "Starting Position", MOVEMENT, "Finishing Cues", "Caution",
    "Variations", KEY_POSITIONS, "Spring & setup check", "Teaching cue", "Another way to say it", "What to watch",
)}
# 소제목과 내용이 같은 줄에 있는 항목. 바로 앞 항목이 맞을 때만 소제목으로 본다.
INLINE = {
    "Common mistake": ("Caution",), "Correction": ("Common mistake",),
    **{name: ("Variations", *VARIATIONS) for name in VARIATIONS},
}
OPTIONAL = {"mat": {"Alternative"}, "reformer": {"Progression", "Alternative"}}
REQUIRED = {
    "mat": (*FOCUS, "Mat Setup", "Starting Position", MOVEMENT, "Finishing Cues", "Caution", "Common mistake",
            "Correction", "Regression", "Progression", KEY_POSITIONS, "Teaching cue", "Another way to say it"),
    "reformer": (*FOCUS, "Equipment Setup", "Starting Position", MOVEMENT, "Finishing Cues", "Caution",
                 "Common mistake", "Correction", "Regression", KEY_POSITIONS, "Spring & setup check",
                 "Teaching cue", "Another way to say it", "What to watch"),
}
PRACTICAL = re.compile(r"Practical check:|Confirm the range and return\b|Classical comparison:|Review - ")
PHOTO_NUMBER = re.compile(r"\s*(?:REFERENCE|PHOTO STUDY) · (?:MAT-[A-Z0-9-]+|[A-Z]\d+(?:\.\d+)?)")
SPRING_LINE = re.compile(r"Spring (?P<spring>.+?) Footbar (?P<footbar>.+?) Headrest (?P<headrest>.+)")
APPROVAL_STATUS = re.compile(
    r"^REVIEW \| TEAM APPROVAL PENDING$|\s*This review copy is pending[^.]*\.", re.MULTILINE)
CHAPTER_ENTRY = re.compile(r"\b\d{2} ([A-Z][A-Z &,’'-]*[A-Z]) (\d{1,3})(?= |$)")
OLD_SPRING_EXAMPLES = re.compile(r"\bA:\s*[BRY]\d")


@dataclass(frozen=True)
class Manual:
    title: str
    motion_count: int
    # 교재 순서대로 적은 본문 참조 번호. 매트 본문은 "F18"처럼 다른 동작을 가리킨다.
    codes: tuple = ()
    first_motion: str = ""  # 순서와 관계없이 001번인 동작
    guides: tuple = ()      # 동작이 아닌 공통 안내 (첫 쪽, 끝 쪽)


def _codes(letter, numbers):
    return [f"{letter}{number:02d}" for number in numbers]


MANUALS = {
    "mat": Manual(
        "United Pilates Mat Instructor Manual", 66,
        codes=(*_codes("F", range(1, 12)), "F19", *_codes("F", range(12, 16)), "F15B", *_codes("F", range(16, 19)),
               *_codes("O", range(1, 35)), *_codes("A", range(1, 13))),
        guides=((2, 2), (6, 6), (49, 49), (119, 119), (144, 145), (146, 147), (148, 149)),
    ),
    "reformer": Manual(
        "United Pilates Reformer Instructor Manual", 59, first_motion="footwork parallel heels",
        guides=((2, 2), (4, 4), (136, 136)),
    ),
}


class ManualError(ValueError):
    """교재 내용이 정해진 구조와 달라서 적재하면 안 될 때."""


@dataclass(frozen=True)
class Line:
    text: str
    starts_paragraph: bool = True


@dataclass
class Document:
    id: str
    manual: str
    kind: str
    title: str
    page_start: int
    page_end: int
    chapter: str = ""
    called: str = ""
    sections: list = field(default_factory=list)  # [[항목 이름, 글 또는 동작 단계 목록]]
    practical_checks: list = field(default_factory=list)
    spring: str = ""
    footbar: str = ""
    headrest: str = ""
    links: list = field(default_factory=list)     # [(동작 ID, 종류, 근거 문장)]

    def values(self, name):
        return [value for key, value in self.sections if key == name]


def read_pdf(path):
    """쪽마다 Line 목록. 쪽 번호 줄은 뺀다."""
    import pdfplumber  # 운영 서버에는 설치하지 않는 개발용 도구

    pages = []
    with pdfplumber.open(path) as document:
        for number, page in enumerate(document.pages, start=1):
            lines, last_top = [], None
            for line in page.extract_text_lines(return_chars=False):
                text = line["text"].replace("(cid:127)", "•").strip()
                if not text or (text == str(number) and line["top"] > page.height * 0.9):
                    continue
                lines.append(Line(text, last_top is None or line["top"] - last_top > PARAGRAPH_GAP))
                last_top = line["top"]
            pages.append(lines)
    return pages


def file_sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def normalize(value):
    """대소문자, 악센트, 문장 부호와 맨 앞의 The를 무시한 영어 이름."""
    plain = unicodedata.normalize("NFKD", re.sub(r"\([^)]*\)", " ", value)).casefold()
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return " ".join(re.findall(r"[a-z0-9]+", plain)).removeprefix("the ")


def add_text(value, line):
    return f"{value} {line.text}".strip()


def split_sections(lines):
    """([[항목, 글]], 실기 확인 문구, 스프링 설정). 같은 항목이 두 번 나오면 둘 다 남긴다."""
    sections, checks, equipment = [], [], {}
    current, in_check = "", False
    captions = []

    def start(name, text=""):
        nonlocal current
        current = name
        sections.append([name, [] if name == MOVEMENT else text])

    for line in lines:
        text = line.text
        if PRACTICAL.match(text):
            checks.append(text)
            in_check = True
            continue
        heading = FOCUS_HEADING if text == FOCUS_HEADING else HEADINGS.get(text.casefold())
        if in_check and not line.starts_paragraph and not heading:
            checks[-1] = add_text(checks[-1], line)
            continue
        in_check = False
        if heading:
            current = heading
            if heading not in (FOCUS_HEADING, "Variations"):
                start(heading)
            continue
        label = next((name for name in (*FOCUS, *INLINE) if text.startswith(f"{name} ")), "")
        if label in FOCUS and current in (FOCUS_HEADING, *FOCUS):
            start(label, text[len(label) + 1:])
        elif label in INLINE and current in INLINE[label]:
            start(label, text[len(label) + 1:])
        elif current == "Repetitions" and line.starts_paragraph:
            captions.append(text)  # 근육 표 아래에 있는 사진 설명
        elif current == KEY_POSITIONS:
            text = PHOTO_NUMBER.sub("", text).strip()
            if text:
                sections[-1][1] = f"{sections[-1][1]} / {text}".removeprefix(" / ")
        elif current == "Equipment Setup" and (match := SPRING_LINE.fullmatch(text)):
            equipment = match.groupdict()
        elif current == MOVEMENT:
            steps = sections[-1][1]
            breath = re.match(r"(IN|EX) ", text)
            if breath:
                steps.append({"breath": breath[1], "text": text[3:]})
            elif line.starts_paragraph or not steps:
                steps.append({"breath": "", "text": text})
            else:
                steps[-1]["text"] = add_text(steps[-1]["text"], line)
        elif current in ("", FOCUS_HEADING, "Variations"):
            raise ManualError(f"어느 항목인지 알 수 없는 줄이 있습니다. ({len(sections)}번째 항목 뒤)")
        else:
            sections[-1][1] = add_text(sections[-1][1], line)
    for section in sections:
        if section[0] == KEY_POSITIONS:
            shown = [caption for caption in captions if caption not in section[1]]
            section[1] = " / ".join([part for part in (section[1], *shown) if part])
    return sections, checks, equipment


def read_chapters(pages):
    """리포머 목차의 (시작 쪽, 장 이름)."""
    for lines in pages[:5]:
        found = [(int(start), name) for line in lines for name, start in CHAPTER_ENTRY.findall(line.text)]
        if found:
            return sorted(found)
    raise ManualError("리포머 교재의 목차를 찾지 못했습니다.")


def is_motion_page(lines):
    texts = [line.text for line in lines[:6]]
    return FOCUS_HEADING in texts and any(line.text.startswith("Purpose ") for line in lines[:8])


def parse_motion(manual, number, motion_id, chapter, first, second):
    """마주 보는 두 쪽을 동작 하나로 합친다. 오른쪽에는 동작 이름이 없다."""
    head = [line.text for line in first[:[line.text for line in first].index(FOCUS_HEADING)]]
    if manual == "mat":
        chapter, *head = head
    title, *notes = head
    called = next((line.removeprefix("Also called ") for line in notes if line.startswith("Also called ")), "")
    version = " ".join(line for line in notes if not line.startswith("Also called "))
    sections, checks, equipment = split_sections([*first[len(head) + (manual == "mat"):], *second])
    # 사진에 설명이 없는 동작은 Key Positions가 비어 있다.
    names = [name for name, value in sections if value or name == KEY_POSITIONS]
    sections = [section for section in sections if section[1]]
    missing = [name for name in REQUIRED[manual] if name not in names and name not in OPTIONAL[manual]]
    if missing or (manual == "reformer" and not equipment):
        raise ManualError(f"{number}쪽 동작에 빠진 항목이 있습니다: {', '.join(missing) or 'Spring'}")
    if version:
        sections.insert(0, ["Version", version])
    return Document(motion_id, manual, "exercise", title, number, number + 1, chapter, called,
                    sections, checks, **equipment)


def parse_manual(manual, pages):
    """교재 한 권의 동작과 공통 안내. 구조가 다르면 ManualError로 멈춘다."""
    book = MANUALS[manual]
    if any(OLD_SPRING_EXAMPLES.search(line.text) for lines in pages for line in lines):
        raise ManualError("스프링 예시가 A/B 두 가지인 예전 교재입니다. 새 교재 파일을 넣어 주세요.")
    chapters = read_chapters(pages) if manual == "reformer" else []
    documents, last_number = [], 1 if book.first_motion else 0
    for number, lines in enumerate(pages, start=1):
        if not is_motion_page(lines):
            continue
        if number == len(pages) or not pages[number] or pages[number][0].text != "Caution":
            raise ManualError(f"{number}쪽 동작의 오른쪽 쪽을 찾지 못했습니다.")
        if book.first_motion and normalize(lines[0].text) == book.first_motion:
            sequence = 1
        else:
            sequence = last_number = last_number + 1
        chapter = next((name for start, name in reversed(chapters) if start <= number), "")
        documents.append(
            parse_motion(manual, number, f"{manual}-{sequence:03d}", chapter, lines, pages[number]))
    if len(documents) != book.motion_count:
        raise ManualError(f"동작이 {book.motion_count}개여야 하는데 {len(documents)}개입니다.")
    resolve_references(book, documents)
    guides = [parse_guide(manual, index, first, last, pages) for index, (first, last) in enumerate(book.guides, 1)]
    return documents + guides


def parse_guide(manual, index, first, last, pages):
    lines = [line.text for page in pages[first - 1:last] for line in page]
    if not lines:
        raise ManualError(f"{first}쪽의 공통 안내가 비어 있습니다.")
    # 맨 위의 머리글(대문자) 다음 줄이 제목이다.
    title = next((line for line in lines if line.upper() != line), lines[0])
    text = APPROVAL_STATUS.sub("", PHOTO_NUMBER.sub("", "\n".join(lines))).strip()
    return Document(f"{manual}-guide-{index}", manual, "guide", title, first, last, sections=[["Guide", text]])


def resolve_references(book, documents):
    """본문의 "F18"과 "page 34"에 동작 이름을 붙이고, 가리키는 동작을 연결로 남긴다."""
    by_code = dict(zip(book.codes, documents))
    by_page = {page: item for item in documents for page in (item.page_start, item.page_end)}

    def rewrite(document, name, text):
        def replace(match):
            target = by_code.get(match["code"]) if match["code"] else by_page.get(int(match["page"]))
            if target is None:
                return match[0]
            if target is not document:
                kind = name.lower() if name in VARIATIONS else "related"
                document.links.append((target.id, kind, text))
            named = re.search(re.escape(target.title) + r"\W*$", text[:match.start()], re.IGNORECASE)
            return match[0] if named else f"{match[0]} ({target.title})"
        # 사진 번호 "MAT-A03"은 동작 번호가 아니다.
        return re.sub(r"(?<![\w-])(?:(?P<code>[FOA]\d{2}B?)|pages? (?P<page>\d{1,3}))\b", replace, text)

    for document in documents:
        for section in document.sections:
            name, value = section
            if name == MOVEMENT:
                for step in value:
                    step["text"] = rewrite(document, name, step["text"])
            else:
                section[1] = rewrite(document, name, value)
        document.practical_checks = [rewrite(document, "", text) for text in document.practical_checks]
        unique = {(target, kind): (target, kind, text) for target, kind, text in document.links}
        document.links = list(unique.values())
