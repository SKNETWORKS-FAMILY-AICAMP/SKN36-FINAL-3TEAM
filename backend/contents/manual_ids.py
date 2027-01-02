"""승인된 동작 ID 기준표(CSV). 사람이 정한 것은 모두 이 파일에 적는다.

꼭 있어야 하는 칸은 COLUMNS, 필요할 때만 채우는 칸은 OPTIONAL이다.
한 번 쓴 번호는 줄을 지우지 않고 '상태'에 '사용 중지'를 적어 다른 동작에 다시 쓰지 않게 한다.
"""

import csv
import re
from dataclasses import dataclass

from .manual_parser import MANUALS, ManualError, normalize

MAX_ID_LENGTH = 50  # 연습 기록(practice_attempt.motion_id)에 저장할 수 있는 길이
MOTION_ID = re.compile(r"(?P<manual>[a-z]+)-(?P<number>\d{3,})")
GUIDE_ID = re.compile(r"(?P<manual>[a-z]+)-guide-\d+")
COLUMNS = {"동작 ID": "id", "동작명 (교재 표기)": "title", "교재 장": "chapter", "인쇄 쪽수": "pages"}
OPTIONAL = {
    "참조 번호": "code",       # 본문이 이 동작을 가리킬 때 쓰는 번호 (F18). 칸이 없으면 처음 승인한 교재의 번호를 쓴다.
    "이전 이름": "previous",   # 같은 동작의 이름만 바뀌었다는 확인. 저장된 이름을 그대로 적는다.
    "확인한 교재": "confirmed",  # 내용이 크게 바뀌어도 같은 동작이라는 확인. 그 교재 PDF의 sha256 앞 12자리
    "상태": "status",
}
RETIRED = "사용 중지"


@dataclass(frozen=True)
class Known:
    """이미 정해진 동작이나 공통 안내. 기준표에는 교재 내용이 없어 content가 None이다."""

    id: str
    title: str
    chapter: str
    pages: tuple
    kind: str = "exercise"
    called: str = ""
    content: dict | None = None
    links: tuple = ()
    code: str = ""
    previous: str = ""
    confirmed: str = ""
    retired: bool = False

    @property
    def number(self):
        return int(MOTION_ID.fullmatch(self.id)["number"])


def parse_pages(value):
    numbers = [int(number) for number in re.findall(r"\d+", value)]
    if not 1 <= len(numbers) <= 2 or numbers[0] > numbers[-1]:
        raise ManualError(f"기준표의 쪽수를 읽을 수 없습니다: {value!r}")
    return numbers[0], numbers[-1]


def read_rows(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))
    except UnicodeDecodeError:
        raise ManualError("기준표를 읽지 못했습니다. 엑셀에서 'CSV UTF-8'로 저장해 주세요.") from None


def read_approved(path):
    """{교재: [Known]}. 공통 안내 줄(mat-guide-1)은 없어도 된다."""
    rows = read_rows(path)
    missing = [name for name in COLUMNS if not rows or name not in rows[0]]
    if missing:
        raise ManualError(f"기준표가 비어 있거나 칸이 없습니다: {', '.join(missing)}")
    approved = {manual: [] for manual in MANUALS}
    for row in rows:
        values = {key: (row.get(name) or "").strip() for name, key in (COLUMNS | OPTIONAL).items()}
        document_id, status = values["id"], values.pop("status")
        motion = MOTION_ID.fullmatch(document_id)
        match = motion or GUIDE_ID.fullmatch(document_id)
        if not match or match["manual"] not in approved or len(document_id) > MAX_ID_LENGTH:
            raise ManualError(f"기준표의 동작 ID 형식이 다릅니다: {document_id!r}")
        if not normalize(values["title"]):
            raise ManualError(f"기준표에 동작 이름이 없습니다: {document_id}")
        if status not in ("", RETIRED):
            raise ManualError(f"기준표의 상태는 비우거나 '{RETIRED}'로 적어 주세요: {document_id}")
        values["pages"] = parse_pages(values["pages"])
        if "참조 번호" not in rows[0] and motion:
            values["code"] = first_code(match["manual"], int(motion["number"]))
        approved[match["manual"]].append(
            Known(**values, kind="exercise" if motion else "guide", retired=status == RETIRED))
    for known in approved.values():
        in_use = [item for item in known if not item.retired]
        for name, keys in (("동작 ID", [item.id for item in known]),
                           ("동작 이름", [normalize(item.title) for item in in_use]),
                           ("참조 번호", [item.code for item in in_use if item.code])):
            if repeated := sorted({key for key in keys if keys.count(key) > 1}):
                raise ManualError(f"기준표에 같은 {name}가 두 번 있습니다: {', '.join(repeated)}")
    return approved


def first_code(manual, number):
    """처음 승인한 교재에서 이 동작을 가리키던 참조 번호. 그 뒤에 더한 동작에는 없다."""
    codes = MANUALS[manual].codes
    return codes[number - 1] if number <= len(codes) else ""
