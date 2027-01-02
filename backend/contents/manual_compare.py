"""새 교재를 저장하기 전에 승인된 동작 ID와 저장된 교재에 대조한다. DB에 쓰지 않고 AI 모델도 부르지 않는다."""

import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .manual_chunks import render
from .manual_ids import Known
from .manual_parser import APPROVAL_STATUS, MOVEMENT, ManualError, normalize
from .manual_reader import UNASSIGNED, read_manual
from .manual_store import chunk_texts, load_documents
from .models import ManualDocument, ManualRevision, SearchChunk

SIMILAR_NAME = 0.75
# 같은 동작의 예전 판본과 최신 판본은 95% 이상, 서로 다른 동작은 가장 비슷한 짝도 75% 이하로 같았다.
SAME_CONTENT = 0.85
CONTENT = ("sections", "practical_checks", "spring", "footbar", "headrest")
PENDING = re.compile(r"\bpending\b|\bReview - ", re.IGNORECASE)
RENAMED, REPLACED, UNKNOWN = "이름 변경 후보", "교체 후보", "이름 변경·교체 확인"


@dataclass
class Comparison:
    documents: list                                # 승인된 ID를 붙인 교재 내용
    new: list = field(default_factory=list)        # 승인된 ID가 없는 동작
    missing: list = field(default_factory=list)    # 승인된 ID가 있지만 새 교재에 없는 동작 (삭제 후보)
    pairs: list = field(default_factory=list)      # [(종류, Known, Document)] 같은 동작일 수도 있는 신규와 삭제 후보
    changes: dict = field(default_factory=dict)    # {ID: [바뀐 것]}
    links: list = field(default_factory=list)      # [(동작 ID, 종류, 예전 대상 ID들, 새 대상 ID들)]
    unchanged: int = 0
    conflicts: list = field(default_factory=list)  # 기준표나 교재를 고치거나 확인해야 하는 것
    next_number: int = 1                           # 아직 쓰지 않은 번호. 사람이 새 동작에 정해 준다.

    @property
    def ready(self):
        """사람이 정할 것이 남아 있지 않다."""
        return not (self.new or self.missing or self.conflicts)


def to_known(item, called, links):
    return Known(item.id, item.title, item.chapter, (item.page_start, item.page_end), item.kind, called,
                 {name: getattr(item, name) for name in CONTENT}, tuple(sorted(links)))


def read_saved(manual):
    """지금 쓰는 교재 내용. 사용 중인 판본이 없으면 load_manuals로 저장한 내용"""
    revision = ManualRevision.objects.filter(manual=manual, status="active").first()
    if revision:
        return [to_known(item, item.called, item.links) for item in load_documents(revision.documents)]
    saved = []
    for item in ManualDocument.objects.filter(manual=manual).prefetch_related("links"):
        second = item.full_text.splitlines()[1:2]
        called = second[0].removeprefix("Also called: ") if second and second[0].startswith("Also called: ") else ""
        saved.append(to_known(
            item, called, [(link.to_document_id, link.link_type, link.source_text) for link in item.links.all()]))
    return saved


def read_past(manual):
    """이전 판본에만 있는 동작의 마지막 내용. 쓰던 번호를 다른 동작에 다시 쓰는지 확인한다."""
    past = {}
    for rows in ManualRevision.objects.filter(manual=manual, status="retired").order_by(
            "activated_at").values_list("documents", flat=True):
        past |= {item.id: to_known(item, item.called, item.links)
                 for item in load_documents(rows) if item.kind == "exercise"}
    return list(past.values())


def compare(manual, pages, approved, saved, sha256="", past=()):
    """새 교재를 승인된 ID(approved)와 저장된 교재(saved)에 대조한다.

    저장된 교재가 있으면 내용까지 비교하고, 없으면 기준표의 챕터와 쪽수만 비교한다.
    past는 지금은 쓰지 않는 이전 판본의 동작이다. 번호를 다른 동작에 다시 쓰는 것만 확인한다.
    """
    if not approved:
        raise ManualError("비교할 기준이 없습니다. 동작 ID 기준표를 넣어 주세요.")
    # 기준표에 공통 안내를 적지 않았으면 저장된 공통 안내의 제목으로 찾는다.
    guides = [] if any(item.kind == "guide" for item in approved) else [item for item in saved if item.kind == "guide"]
    known = [*approved, *guides]
    documents, problems = read_manual(manual, pages, known)
    found, before = {item.id for item in documents}, {item.id: item for item in saved}
    ever = {item.id: item for item in past} | before
    exercises = [item for item in known if item.kind == "exercise"]
    result = Comparison(documents, conflicts=problems)
    result.new = [item for item in documents if item.id.startswith(UNASSIGNED)]
    result.missing = [item for item in exercises if item.id not in found and not item.retired]
    result.pairs = pair_moved(result.new, result.missing, before)
    result.next_number = 1 + max((item.number for item in exercises), default=0)
    result.conflicts += find_list_conflicts(documents, known, ever.values())
    result.conflicts += find_replaced(documents, known, ever, sha256)

    basis = before or {item.id: item for item in known}
    for item in documents:
        if item.id.startswith(UNASSIGNED):
            continue
        if item.id not in basis:
            # 기준표에 공통 안내가 없으면 처음 저장할 때는 알리지 않는다.
            if item.kind == "exercise" or saved:
                result.changes[item.id] = ["처음 저장"]
            continue
        if changed := describe_changes(item, basis[item.id]):
            result.changes[item.id] = changed
        else:
            result.unchanged += 1
        if saved:
            moved, stale = compare_links(item, basis[item.id])
            result.links += moved
            result.conflicts += stale
    return result


def find_list_conflicts(documents, known, saved):
    """기준표, 저장된 교재, 새 교재에서 ID와 이름의 짝이 서로 맞지 않는 것"""
    conflicts = []
    names = [normalize(item.title) for item in documents if item.kind == "exercise"]
    for name in sorted({name for name in names if names.count(name) > 1}):
        conflicts.append(f"새 교재에 이름이 같은 동작이 있습니다: {name}")
    retired = {normalize(item.title): item.id for item in known if item.retired}
    owners = {normalize(item.title): item.id for item in known if not item.retired}
    for item in documents:
        if item.id.startswith(UNASSIGNED) and normalize(item.title) in retired:
            conflicts.append(f"{retired[normalize(item.title)]}: 사용을 중지한 동작이 새 교재에 다시 있습니다.")
    ids = {item.id for item in known}
    for item in saved:
        if item.id not in ids:
            conflicts.append(f"{item.id}: DB에는 있지만 기준표에 없습니다. 쓰던 번호의 줄은 지우지 않습니다.")
        elif (owner := owners.get(normalize(item.title), item.id)) != item.id:
            conflicts.append(f"{item.id}: 같은 이름의 동작이 기준표에서는 {owner}입니다.")
    return conflicts


def find_replaced(documents, known, before, sha256):
    """저장된 ID가 다른 동작에 다시 쓰인 것으로 보이는 곳. 회원의 학습 기록이 다른 동작에 붙는 것을 막는다."""
    rows = {item.id: item for item in known}
    conflicts = []
    for item in documents:
        old = before.get(item.id)
        if item.kind != "exercise" or old is None:
            continue
        row = rows[item.id]
        if normalize(old.title) != normalize(item.title) and normalize(row.previous) != normalize(old.title):
            conflicts.append(
                f"{item.id}: 저장된 이름은 {old.title!r}, 기준표는 {row.title!r}입니다. 같은 동작의 이름만 바뀌었으면 "
                "'이전 이름' 칸에 저장된 이름을 적고, 다른 동작이면 기준표를 되돌리고 새 번호를 쓰세요.")
        score = similarity(old.content, item)
        closest = max((other for other in before.values() if other.kind == "exercise"),
                      key=lambda other: (similarity(other.content, item), other.id == item.id))
        if (score < SAME_CONTENT or closest.id != item.id) and row.confirmed != (sha256[:12] or None):
            other = f" {closest.id}의 내용과 더 비슷합니다." if closest.id != item.id else ""
            conflicts.append(
                f"{item.id}: 저장된 내용과 {score:.0%}만 같습니다.{other} 같은 동작이 맞으면 '확인한 교재' 칸에 "
                f"{sha256[:12]}를 적고, 다른 동작이면 새 번호를 쓰세요.")
    return conflicts


def count_words(content):
    texts = [text for name, value in content["sections"]
             for text in ([step["text"] for step in value] if name == MOVEMENT else [value])]
    return Counter(word for text in texts for word in re.findall(r"[a-z]{3,}", text.casefold()))


def similarity(content, item):
    """저장된 내용과 새 내용에서 같은 낱말의 비율 (0~1)"""
    old, new = count_words(content), count_words({"sections": item.sections})
    return 2 * (old & new).total() / max(1, old.total() + new.total())


def describe_changes(item, before):
    """저장된 내용과 비교해 바뀐 것의 이름"""
    changed = []
    if item.title != before.title:
        changed.append("이름")
    if item.kind == "exercise" and normalize(item.chapter) != normalize(before.chapter):
        changed.append("챕터")
    if (item.page_start, item.page_end) != before.pages:
        changed.append("쪽수")
    if before.content is not None:
        if item.called != before.called:
            changed.append("다른 이름")
        if any(getattr(item, name) != before.content[name] for name in CONTENT):
            changed.append("내용")
        if tuple(sorted(item.links)) != before.links:
            changed.append("다른 동작과의 연결")
    return changed


def compare_links(item, before):
    """(가리키는 동작이 바뀐 연결, 문장은 그대로인데 가리키는 동작만 바뀐 문제).

    동작을 옮기고 본문의 "page 34"를 고치지 않은 교재는 엉뚱한 동작을 가리킨다.
    """
    def group(links, key):
        found = {}
        for target, kind, text in links:
            found.setdefault(key(kind, text), set()).add(target)
        return found

    old, new = group(before.links, lambda kind, text: kind), group(item.links, lambda kind, text: kind)
    moved = [(item.id, kind, sorted(old.get(kind, ())), sorted(new.get(kind, ())))
             for kind in sorted(old.keys() | new.keys()) if old.get(kind) != new.get(kind)]
    old, new = group(before.links, lambda *key: key), group(item.links, lambda *key: key)
    stale = [f"{item.id}: {kind} 문장은 그대로인데 가리키는 동작이 {', '.join(sorted(old[kind, text]))}에서 "
             f"{', '.join(sorted(new[kind, text]))}(으)로 바뀌었습니다. 본문의 쪽수를 확인하세요."
             for kind, text in sorted(old.keys() & new.keys()) if old[kind, text] != new[kind, text]]
    return moved, stale


def pair_moved(new, missing, before):
    """이름이나 내용이 비슷하거나 같은 자리에 있는 신규와 삭제 후보의 짝. 짐작일 뿐이라 ID는 붙이지 않는다."""
    scores = []
    for old in missing:
        content = before[old.id].content if old.id in before else None
        for item in new:
            same = similarity(content, item) if content else None
            place = (normalize(old.chapter), old.pages) == (normalize(item.chapter), (item.page_start, item.page_end))
            name = SequenceMatcher(None, normalize(old.title), normalize(item.title)).ratio()
            kind = UNKNOWN if same is None else RENAMED if same >= SAME_CONTENT else REPLACED
            if place or name >= SIMILAR_NAME or kind == RENAMED:
                scores.append((same or 0, place, name, kind, old, item))
    pairs, used = [], set()
    for *_, kind, old, item in sorted(scores, key=lambda score: score[:3], reverse=True):
        if not used & {old.id, item.id}:
            used |= {old.id, item.id}
            pairs.append((kind, old, item))
    return sorted(pairs, key=lambda pair: pair[1].id)


def count_embeddings(manual, documents):
    """(저장되지 않은 글의 수, 전체 글의 수). 임베딩 모델이 바뀌면 저장된 글도 모두 다시 임베딩해야 한다."""
    texts = set(chunk_texts(documents))
    saved = set(SearchChunk.objects.filter(document__manual=manual).values_list("content", flat=True))
    return len(texts - saved), len(texts)


def list_chapters(documents):
    """교재 순서의 [(챕터, 동작 수, 첫 쪽)]. 동작 ID의 순서가 아니라 쪽수를 따른다."""
    chapters = {}
    for item in sorted(documents, key=lambda item: item.page_start):
        if item.kind == "exercise":
            chapters.setdefault(item.chapter, []).append(item.page_start)
    return [(name, len(pages), pages[0]) for name, pages in chapters.items()]


def find_pending(pages, documents):
    """(승인 대기 표시가 있는 쪽, 검토 중인 문구가 있는 동작 ID). 문구 자체는 돌려주지 않는다."""
    marked = [number for number, lines in enumerate(pages, start=1)
              if APPROVAL_STATUS.search("\n".join(line.text for line in lines))]
    return marked, [item.id for item in documents if item.kind == "exercise" and PENDING.search(render(item))]
