"""교재 전체 쪽 추출본을 동작별 청크로 나눈다. DB와 모델은 사용하지 않는다."""

import re
import unicodedata
from dataclasses import dataclass


CHUNK_SIZE = 400
OVERLAP = 80
FOCUS = "exercise focus & anatomy"
KEY_POSITIONS = "key positions"

# 소제목마다 회원 질문에서 찾을 검색어. 영어는 단어 단위, 한국어와 중국어는 글자 포함으로 찾는다.
TOPICS = {
    FOCUS: ("exercise focus", "anatomy", "purpose", "muscle", "muscles", "repetitions", "reps",
            "how many", "목적", "근육", "횟수", "몇 번", "肌肉", "次数", "目的"),
    "equipment setup": ("equipment setup", "setup", "set up", "spring", "springs", "footbar", "headrest",
                        "기구 설정", "세팅", "스프링", "풋바", "헤드레스트", "弹簧", "器械"),
    "mat setup": ("mat setup", "setup", "set up", "세팅", "매트 준비", "准备"),
    "starting position": ("starting position", "start position", "start", "시작 자세", "준비 자세",
                          "시작자세", "준비자세", "起始", "开始"),
    "movement & breathing": ("movement", "breathing", "breathe", "breath", "inhale", "exhale", "how do", "how to",
                             "움직임", "호흡", "동작 방법", "동작 순서", "하는 방법", "어떻게", "呼吸", "动作", "怎么"),
    "finishing cues": ("finishing cues", "finishing", "finish", "마무리", "끝낼", "结束"),
    "caution": ("caution", "cautions", "careful", "safety", "avoid", "주의", "조심", "안전", "注意", "安全"),
    "common mistake": ("common mistake", "common mistakes", "mistake", "mistakes", "error", "errors",
                       "실수", "잘못", "错误"),
    "correction": ("correction", "corrections", "correct", "fix", "교정", "고치", "纠正"),
    "variations": ("variations", "variation", "regression", "progression", "easier", "harder", "modification",
                   "변형", "쉽게", "쉬운", "어렵게", "어려운", "变式", "变化"),
    "spring & setup check": ("setup check", "spring check", "check", "점검", "확인할", "检查"),
    "teaching cue": ("teaching cue", "teaching cues", "cue", "cues", "cueing", "큐잉", "큐", "提示", "口令"),
    "another way to say it": ("another way", "cue", "cues", "cueing", "다른 표현", "큐잉", "其他说法"),
    "what to watch": ("what to watch", "watch", "observe", "관찰", "观察"),
}
INLINE_HEADING = re.compile(r"(Common mistake|Correction)\b\s*[:–—-]?\s*(.*)", re.IGNORECASE)
REVIEW_LINE = re.compile(r"review\s*[-–—|:]|.*(?:approval pending|승인 대기)", re.IGNORECASE)
PENDING_SENTENCE = re.compile(r"\s*[^.]*\bpending\b[^.]*(?:\.|$)", re.IGNORECASE)
TABLE_OF_CONTENTS = re.compile(r"\b(\d{2}) ([A-Z][A-Z &,’'-]*[A-Z]) (\d{1,3})(?= |$)", re.MULTILINE)


@dataclass(frozen=True)
class Course:
    name: str
    pages_file: str
    title: str
    edition: str
    title_line: int
    # 팀이 승인한 공통 동작 ID는 교재 순서의 번호다. first_motion만 순서와 관계없이 001번이다.
    motion_count: int
    first_motion: str = ""


COURSES = {
    "mat": Course("mat", "mat_full_pages.json", "United Pilates Mat Instructor Manual",
                  "Revised Instructor Edition", 1, 66),
    "reformer": Course("reformer", "reformer_pages.json", "United Pilates Reformer Instructor Manual",
                       "Review (Cueing Revision)", 0, 59, "footwork parallel heels"),
}


def normalize(value):
    """악센트와 문장 부호를 없앤 영어 단어열. 한글과 한자는 결과에 남지 않는다."""
    plain = unicodedata.normalize("NFKD", value).casefold()
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def search_names(name, called):
    """동작 이름과 별칭. 다른 동작을 가리키는 옛 이름과 주제어와 같은 별칭은 뺀다."""
    names = [normalize(name)]
    if called and "legacy" not in called.casefold():
        names.append(normalize(re.sub(r"\([^)]*\)", "", called)))
    names.extend([value.removeprefix("the ") for value in names if value.startswith("the ")])
    # "Side Splits 1 – Plié Out"을 번호 없이 물어도 찾는다.
    names.extend([re.sub(r" 1(?= |$)", "", value) for value in names])
    # 교재의 "Kneeing" 표기는 그대로 두고 바른 표기로도 찾는다.
    names.extend([value.replace("kneeing", "kneeling") for value in names])
    topic_words = {term for terms in TOPICS.values() for term in terms}
    return list(dict.fromkeys(value for value in names if len(value) >= 2 and value not in topic_words))


def page_lines(page):
    lines = [line.strip() for line in page["text"].splitlines() if line.strip()]
    if lines and lines[-1] == str(page["printed_page"]):
        lines.pop()
    return lines


def split_sections(lines):
    """[(소제목, 본문)] 목록. 사진 설명과 편집 메모는 제외한다."""
    sections, heading, body = [], "", []

    def close():
        if body and heading != KEY_POSITIONS:
            sections.append((heading, "\n".join(body)))

    for line in lines:
        key = line.rstrip(":").casefold()
        inline = INLINE_HEADING.fullmatch(line)
        if key in TOPICS or key == KEY_POSITIONS:
            close()
            heading, body = key, [line]
            continue
        if inline and heading != KEY_POSITIONS:
            close()
            heading, body = inline[1].casefold(), [line]
            continue
        if REVIEW_LINE.match(line):
            continue
        if heading != KEY_POSITIONS:
            line = PENDING_SENTENCE.sub("", line).strip()
        if line:
            body.append(line)
    close()
    return sections


def split_chunks(name, sections):
    """한 쪽 안에서 400자씩, 80자를 겹쳐 나누고 걸친 소제목의 검색어를 붙인다."""
    text, spans = "", []
    for heading, body in sections:
        start = len(text) + bool(text)
        text += ("\n" if text else "") + body
        spans.append((start, len(text), heading))
    chunks = []
    for start in range(0, len(text), CHUNK_SIZE - OVERLAP):
        end = start + CHUNK_SIZE
        topics = [
            term for first, last, heading in spans if first < end and start < last
            for term in TOPICS.get(heading, ())
        ]
        chunks.append({
            "text": f"{name}\n{text[start:end].strip()}",
            "topics": list(dict.fromkeys(topics)),
        })
        if end >= len(text):
            break
    return chunks


def read_chapters(course, pages):
    """리포머는 목차에서 (시작 쪽, 장 이름)을 읽는다. 매트는 동작 쪽의 첫 줄이 장 이름이다."""
    if course.title_line:
        return []
    for page in pages[:5]:
        found = [(int(start), title) for _, title, start in TABLE_OF_CONTENTS.findall(page["text"])]
        if found:
            return sorted(found)
    raise ValueError("The table of contents was not found.")


def build_motions(course, pages):
    """두 쪽짜리 동작을 모두 찾아 ID, 이름, 별칭, 장, 쪽수, 청크를 만든다."""
    by_page = {page["pdf_page"]: page for page in pages}
    if len(by_page) != len(pages):
        raise ValueError("The extracted data contains a duplicate PDF page.")
    chapters = read_chapters(course, pages)
    motions = []
    last_number = 1 if course.first_motion else 0
    for pdf_page, page in sorted(by_page.items()):
        lines = page_lines(page)
        keys = [line.rstrip(":").casefold() for line in lines[:6]]
        if FOCUS not in keys or keys.index(FOCUS) <= course.title_line:
            continue
        name = lines[course.title_line]
        following = by_page.get(pdf_page + 1)
        second = page_lines(following) if following else []
        if not second or second[0].casefold() != "caution":
            raise ValueError(f"PDF page {pdf_page + 1} does not continue the motion on page {pdf_page}.")
        if any(type(item["printed_page"]) is not int for item in (page, following)):
            raise ValueError(f"PDF pages {pdf_page}-{pdf_page + 1} have no verified printed page.")

        if normalize(name) == course.first_motion:
            number = 1
        else:
            last_number += 1
            number = last_number
        motion_id = f"{course.name}-{number:03d}"
        called = next((line[len("Also called "):] for line in lines[:keys.index(FOCUS)]
                       if line.startswith("Also called ")), "")
        chapter = lines[0] if course.title_line else [
            title for start, title in chapters if start <= page["printed_page"]
        ][-1]
        rows = []
        for item, content in ((page, lines[course.title_line + 1:]), (following, second)):
            for index, chunk in enumerate(split_chunks(name, split_sections(content)), start=1):
                rows.append({
                    **chunk, "page": item["printed_page"], "pdf_page": item["pdf_page"],
                    "section_id": f"bulk-{motion_id}-p{item['pdf_page']:03d}-{index:02d}",
                })
        motions.append({
            "motion_id": motion_id, "name": name, "aliases": search_names(name, called), "chapter": chapter,
            "page_start": page["printed_page"], "page_end": following["printed_page"], "rows": rows,
        })
    if not motions:
        raise ValueError("No motion pages were found.")
    if len({normalize(motion["name"]) for motion in motions}) != len(motions):
        raise ValueError("Two motions share the same name.")
    # "Teaser 1"처럼 번호를 뺀 별칭이 다른 동작의 정식 이름과 같으면 정식 이름의 동작만 찾는다.
    official = {normalize(motion["name"]).removeprefix("the "): motion["motion_id"] for motion in motions}
    for motion in motions:
        motion["aliases"] = [name for name in motion["aliases"]
                             if official.get(name, motion["motion_id"]) == motion["motion_id"]]
    return motions
