"""회원 질문에서 동작, 주제, 목록 요청을 알아낸다. DB와 AI 모델은 사용하지 않는다."""

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import get_close_matches

from .textbook_bulk import TOPICS, normalize


MAX_CHOICES = 12
LIST_DEFAULT, LIST_MAX = 10, 30

COURSE_WORDS = {"mat": ("매트", "垫上"), "reformer": ("리포머", "核心床")}

# 교재 장 이름에 들어 있는 단어와, 회원이 같은 뜻으로 쓰는 말.
CATEGORIES = {
    "leg": ("하체", "다리", "허벅지", "엉덩이", "고관절", "lower body", "leg", "legs", "hip", "hips", "glutes", "下肢", "腿", "臀"),
    "ab": ("복근", "복부", "코어", "ab", "abs", "abdominal", "abdominals", "core", "腹", "核心训练"),
    "arm": ("상체", "팔", "어깨", "upper body", "arm", "arms", "shoulder", "shoulders", "上肢", "手臂", "肩"),
    "rotation": ("옆구리", "회전", "비틀기", "rotation", "lateral flexion", "旋转", "侧屈"),
    "extension": ("신전", "등 운동", "extension", "伸展"),
    "mobility": ("척추", "spinal", "spine mobility", "articulation", "脊柱"),
    "coordination": ("협응", "전신", "full body", "coordination", "协调", "全身"),
    "preparatory": ("준비 동작", "기초", "preparatory", "beginner exercises", "准备动作", "基础"),
    "original": ("클래식", "오리지널", "classical", "original", "经典"),
}
LIST_WORDS = ("운동", "동작", "목록", "종류", "추천", "exercise", "exercises", "movements", "moves", "list",
              "动作", "运动", "练习")
# 몸 상태에 대한 판단은 교재로 답하지 않고 강사에게 확인하게 한다.
HEALTH_WORDS = ("아픈", "아파", "아프", "통증", "부상", "다쳤", "임신", "수술", "디스크", "질환",
                "pain", "painful", "hurt", "hurts", "injury", "injured", "pregnant", "pregnancy", "surgery",
                "疼", "痛", "受伤", "怀孕", "手术")

# 한글로 적은 동작 이름을 영어 단어로 바꾼다. 띄어쓰기가 없어도 앞에서부터 차례로 읽는다.
KOREAN_WORDS = {
    "헌드레드": "hundred", "헌드레즈": "hundred", "풋워크": "footwork", "풋웍": "footwork", "레그워크": "leg work",
    "숏": "short", "쇼트": "short", "롱": "long", "박스": "box", "스파인": "spine", "라운드": "round", "백": "back",
    "스트레이트": "straight", "트리": "tree", "트위스트": "twist", "사이드": "side", "벤드": "bend", "밴드": "bend",
    "스토마크": "stomach", "스토막": "stomach", "스터먹": "stomach", "마사지": "massage", "리칭": "reaching",
    "롤": "roll", "롤링": "rolling", "다운": "down", "업": "up", "오버": "over", "오블리크": "obliques",
    "바이셉스": "biceps", "컬": "curls", "캣": "cat", "스트레치": "stretch", "힙": "hip", "힙롤": "hip rolls",
    "롤스": "rolls", "시팅": "sitting", "닐링": "kneeling", "머메이드": "mermaid", "인어": "mermaid",
    "풀링": "pulling", "스트랩": "strap", "트라이셉스": "triceps", "브레스트": "breast", "스트로크": "stroke",
    "스완": "swan", "다이브": "dive", "패러럴": "parallel", "평행": "parallel", "힐": "heels", "힐스": "heels",
    "토": "toes", "토즈": "toes", "랩": "wrap", "필라테스": "pilates", "싱글": "single", "더블": "double",
    "원": "one", "투": "two", "레그": "leg", "워크": "work", "바이시클": "bicycle", "러닝": "running",
    "리프트": "lift", "로우어": "lower", "써클": "circles", "서클": "circles", "프로그": "frog",
    "숄더": "shoulder", "브릿지": "bridge", "브리지": "bridge", "니": "knee", "엘리펀트": "elephant",
    "코끼리": "elephant", "스플릿": "splits", "스플릿츠": "splits", "플리에": "plie", "프론트": "front",
    "암": "arm", "체스트": "chest", "익스팬션": "expansion", "펄스": "pulses", "코디네이션": "coordination",
    "티저": "teaser", "프렙": "prep", "크리스": "criss", "크로스": "cross", "쏘우": "saw", "소우": "saw",
    "톱질": "saw", "콕스크류": "corkscrew", "코르크스크류": "corkscrew", "넥": "neck", "풀": "pull",
    "시저스": "scissors", "시저": "scissors", "잭나이프": "jackknife", "킥": "kick", "스위밍": "swimming",
    "수영": "swimming", "부메랑": "boomerang", "씰": "seal", "물개": "seal", "크랩": "crab", "로킹": "rocking",
    "로커": "rocker", "오픈": "open", "컨트롤": "control", "밸런스": "balance", "푸시": "push", "푸쉬": "push",
    "하프": "half", "토탭": "toe taps", "플로우": "plow",
}
# 한 단어만 같을 때는 동작 이름으로 보지 않는 흔한 단어.
COMMON_WORDS = set(
    "a an and arm back bend bent body box breathing chest cross curls down double entry extension feet flat flexion foot "
    "front full half hand head heel hip in into knee kneeling leg lift long lower lying massage of on one open out over "
    "parallel pelvic pilates position prep press prone pull pulling pulse push raise reach reaching return rest roll "
    "rolling round seated series set short shoulder side single sit sitting small spinal spine stacked straight strap "
    "stretch stretche stretched supine supported teaching thigh to toe toes top turn twist two up v way with work workout "
    "1 2 3 5".split()
)
# 동작 이름만 말하고 무엇이 궁금한지는 적지 않은 질문.
BARE_WORDS = re.compile(
    r"알려\s*줘요?|알려\s*주세요|설명해?\s*줘요?|설명해?\s*주세요|설명|가르쳐\s*줘|궁금해요?|대해서?|뭐야|뭐예요|뭔가요|무엇|"
    r"인가요|이란|그럼|그러면|"
    r"\b(?:what|whats|is|s|are|the|a|an|about|tell|me|explain|describe|please|show|how|do|i|on|in|of|for|exercise|"
    r"movement|mat|reformer|and|then)\b|介绍|什么是|是什么|告诉我|请"
)


@dataclass(frozen=True)
class Motion:
    motion_id: str
    name: str
    apparatus: str
    chapter: str
    textbook: str
    aliases: tuple = ()

    @property
    def names(self):
        """비교할 이름. "the"와 복수형 s는 구분하지 않는다."""
        values = {plain(name) for name in (self.name, *self.aliases)}
        return values - {""}


@dataclass
class Plan:
    """kind: answer, choose_motion, did_you_mean, ask_motion, choose_topic, list, none"""
    kind: str
    motions: list = field(default_factory=list)
    topics: set = field(default_factory=set)
    total: int = 0
    # 주제가 적히지 않아 동작의 교재 내용 전체를 모델에 보여 줘야 하는 질문.
    whole: bool = False


def plain(value):
    words = [word for word in normalize(value).split() if word != "the"]
    return " ".join(word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
                    for word in words)


def has_term(terms, words, text):
    """영어는 단어 단위, 한국어와 중국어는 글자 포함으로 찾는다."""
    return any((f" {term} " in words) if term.isascii() else (term in text) for term in terms)


def read_korean_names(text):
    """(영어로 바꾼 이름, 비슷한 단어로 짐작했는지)"""
    found, guessed = [], False
    keys = sorted(KOREAN_WORDS, key=len, reverse=True)
    for token in re.findall(r"[가-힣]+", text):
        rest, words = token, []
        while key := next((key for key in keys if rest.startswith(key)), None):
            words.append(KOREAN_WORDS[key])
            rest = rest[len(key):]
        # "백", "니", "원"처럼 한 글자가 다른 말의 앞부분일 때는 이름으로 보지 않는다.
        if words and len(token) - len(rest) == 1 and len(rest) > 1:
            words = []
        if not words and len(token) >= 4:
            close = [key for key in keys if len(key) >= 4 and get_close_matches(token[:len(key)], [key], 1, 0.75)]
            if close:
                words, guessed = [KOREAN_WORDS[close[0]]], True
        found.append(plain(" ".join(words)) or "|")
    return " ".join(found), guessed


def find_exact(motions, words):
    """질문에 이름 전체가 있는 동작. "swan dive"가 있으면 "swan"은 뺀다."""
    found = {}
    for motion in motions:
        for name in motion.names:
            if f" {name} " in words:
                found.setdefault(name, []).append(motion)
    return {name: matched for name, matched in found.items()
            if not any(name != other and f" {name} " in f" {other} " for other in found)}


def find_partial(motions, words):
    """질문과 이름이 가장 길게 이어서 겹치는 동작. "footwork"로 Footwork 동작을 모두 찾는다."""
    tokens = words.split()
    best, found = 0, []
    for motion in motions:
        length = 0
        for name in motion.names:
            for start in range(len(tokens)):
                for end in range(start + 1 + length, len(tokens) + 1):
                    run = tokens[start:end]
                    if f" {' '.join(run)} " not in f" {name} ":
                        break
                    if len(run) > 1 or run[0] not in COMMON_WORDS:
                        length = len(run)
        if length and length >= best:
            found = [*found, motion] if length == best else [motion]
            best = length
    return found


def find_similar(motions, words):
    """철자가 조금 다른 이름을 고쳐서 다시 찾는다."""
    known = {word for motion in motions for name in motion.names for word in name.split()
             if len(word) >= 4 and word not in COMMON_WORDS}
    known |= {name for motion in motions for name in motion.names if len(name) >= 6}
    skipped = {word for terms in TOPICS.values() for term in terms if term.isascii() for word in term.split()}
    tokens = words.split()
    for size in (3, 2, 1):
        for start in range(len(tokens) - size + 1):
            run = tokens[start:start + size]
            if "|" in run or len(" ".join(run)) < 5 or (size == 1 and run[0] in skipped):
                continue
            if close := get_close_matches(" ".join(run), sorted(known), 1, 0.84):
                fixed = f" {close[0]} "
                exact = find_exact(motions, fixed)
                return [motion for matched in exact.values() for motion in matched] or find_partial(motions, fixed)
    return []


def list_size(question):
    numbers = [int(value) for value in re.findall(r"\d{1,3}", question)]
    return min(max(numbers[0], 1), LIST_MAX) if numbers else LIST_DEFAULT


def understand(question, motions, selected_id="", previous_question=""):
    text = unicodedata.normalize("NFKC", question).casefold()
    english = f" {normalize(question)} "
    if not motions or has_term(HEALTH_WORDS, english, text):
        return Plan("none")

    topics = {heading for heading, terms in TOPICS.items() if has_term(terms, english, text)}
    if not topics and previous_question:
        before = unicodedata.normalize("NFKC", previous_question).casefold()
        topics = {heading for heading, terms in TOPICS.items()
                  if has_term(terms, f" {normalize(previous_question)} ", before)}
    courses = [name for name, terms in COURSE_WORDS.items() if f" {name} " in english or any(t in text for t in terms)]
    selected = [motion for motion in motions if motion.motion_id == selected_id]
    pool = [motion for motion in motions if not courses or motion.apparatus in courses]
    korean, guessed = read_korean_names(text)
    words = f" {plain(question)} | {korean} "

    def about(found):
        if topics:
            return Plan("answer", found, topics)
        rest = english + text
        for name in {name for motion in found for name in (normalize(motion.name), *motion.aliases)}:
            rest = rest.replace(name, " ")
        rest = BARE_WORDS.sub(" ", rest)
        # 이름을 한글로 적었거나 다른 내용이 남지 않았으면 무엇이 궁금한지 묻는다.
        if len(found) == 1 and (korean.strip(" |") or len(re.findall(r"[a-z]{3,}|[가-힣]{2,}|[一-鿿]{2,}", rest)) < 2):
            return Plan("choose_topic", found)
        return Plan("answer", found, set(), whole=True) if len(found) == 1 else Plan("choose_motion", found)

    exact = {} if guessed else find_exact(pool, words)
    if exact:
        matched = list(dict.fromkeys(motion for found in exact.values() for motion in found))
        if selected and selected[0] in matched:
            return about(selected)
        if any(len(found) > 1 for found in exact.values()) or len(matched) > 3:
            return Plan("choose_motion", matched[:MAX_CHOICES], topics)
        return about(matched)

    category = next((key for key, terms in CATEGORIES.items() if has_term(terms, english, text)), None)
    if (category or courses) and has_term(LIST_WORDS, english, text):
        chapter = [motion for motion in pool
                   if category is None or category in normalize(motion.chapter).split()]
        if selected and selected[0] in chapter and topics:
            return about(selected)
        if chapter and (not topics or re.search(r"\d", text)):
            return Plan("list", chapter[:list_size(question)], total=len(chapter))
        if category and not chapter:
            return Plan("none")
        if category:
            return Plan("choose_motion", chapter[:LIST_MAX], topics)

    partial = find_partial(pool, words)
    if partial:
        if selected and selected[0] in partial:
            return about(selected)
        if len(partial) == 1 and not guessed:
            return about(partial)
        return Plan("did_you_mean" if guessed else "choose_motion", partial[:MAX_CHOICES], topics)

    similar = find_similar(pool, words)
    if similar:
        if selected and selected[0] in similar:
            return about(selected)
        return Plan("did_you_mean", similar[:MAX_CHOICES], topics)
    if selected and topics:
        return about(selected)
    return Plan("ask_motion", topics=topics) if topics else Plan("none")
