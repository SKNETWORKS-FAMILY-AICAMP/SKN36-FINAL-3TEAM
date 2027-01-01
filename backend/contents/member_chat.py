"""회원용 챗봇 API와 OpenAI 연동."""

import json
import logging
import re
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.sax.saxutils import escape as escape_xml

from django.conf import settings
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from config.api import ApiError
from config.reformer_retrieval import NO_EVIDENCE

from . import manual_search
from .chat_prompts import answer_prompt, rewrite_prompt
from .manual_parser import MANUALS
from .models import ManualDocument

logger = logging.getLogger(__name__)
usage_logger = logging.getLogger("contents.chat_usage")

OPENAI_URL = "https://api.openai.com/v1/responses"


MOTION_ID = r"^[a-z0-9]+(-[a-z0-9]+)*$"
EQUIPMENT = re.compile(
    r"spring|foot ?bar|head ?rest|resistance|heavier|lighter|tension|equipment|machine|setting", re.IGNORECASE)
EQUIPMENT_GUIDE = "reformer-guide-3"
MAX_CHOICES = 12
# 목록 조건(근육, 주의 부위, 장, 이름)으로 고를 수 없는 자세와 움직이는 방법. 이런 질문은 목록 대신 검색한다.
POSITION = re.compile(
    r"\b(?:seated|sitting|standing|lying|prone|supine|kneeling|quadruped|all[- ]fours|face[- ](?:up|down)|without|"
    r"(?:by|while) (?:\w+ )?\w+ing)\b",
    re.IGNORECASE)
# 답변에 섞이면 안 되는 글자. 영어 큐와 동작 이름은 어느 언어에나 나온다.
OTHER_LETTERS = {
    "English": re.compile(r"[\u0370-\u1fff\u3040-\u9fff\uac00-\ud7af]"),
    "Korean": re.compile(r"[\u0370-\u10ff\u1200-\u1fff\u3040-\u30ff\u3400-\u9fff]"),
    "Chinese": re.compile(r"[\u0370-\u1fff\u3040-\u30ff\uac00-\ud7af]"),
}
# 동작 이름과 이 말뿐인 질문은 어느 동작인지 더 알 수 없다. 그 밖의 말이 있으면 설명으로 보고 검색한다.
GENERAL_WORDS = manual_search.words_of(
    "a an the of in on for to from at by with and or is are be do does did i you we me my it its this that there "
    "how what which when where why many much should can could would tell about explain describe show give detail detailed "
    "details information full whole exercise movement motion perform performed performing practice sequence step order "
    "start starting position finish breath breathing breathe inhale exhale spring footbar headrest foot bar head rest "
    "setting setup equipment resistance heavier lighter repetition rep count time muscle work target use used cue cueing "
    "cuing teach teaching english korean caution precaution safety warning care careful tip point attention important "
    "benefit purpose effect pilates manual client instructor")
CONDITIONS = ("muscle", "caution_area", "category", "name")
LIST_WORDS = "all every any list available recommend other more"
# 답변이 길어질 때 끊는 선. 끊긴 답변은 보여 줄 수 없으므로 평소 길이는 chat_prompts.py의 LENGTH로 줄인다.
MAX_ANSWER_TOKENS = 400
# 통증, 부상, 질병처럼 의료 판단이 필요한 말. AI를 부르기 전에 막는다.
MEDICAL = re.compile(
    r"통증|두통|아프|아파(?!트)|아픈|아팠|쑤시|(?<!이리)(?<!이리 )저리(?!로)|저려|저림|시리(?!즈)|시려|시큰|(?<!연)결[려리]|(?<!부)담(?:이|에)? ?(?:왔|걸|들)|쥐가 나|욱신|찌릿|삐끗|삐었|부상|다쳤|다친|접질|찢어[졌진]|파열|질환|질병|디스크|협착|골절|골다공증|혈압|심장|천식|연골|당뇨|염증|관절염|측만|거북목|일자목|수술|임신|임산부|산후|출산|제왕절개|생리통|토할|메스꺼|"
    r"진단|치료|처방|재활(?!용)|(?<!기울)어지러|(?<!기울)어지럽|현기증|"
    r"疼|痛|受伤|损伤|扭伤|拉伤|发麻|高血压|哮喘|手术|怀孕|孕妇|产后|诊断|治疗|头晕|椎间盘|康复|"
    r"\b(?:pain(?:ful|s)?|hurts?|hurting|(?:head|back|stomach|tooth)?ach(?:e|es|ing)|injur\w*|sprain\w*|fractur\w*|"
    r"herniat\w*|sciatica|\w*arthritis|scoliosis|forward head posture|surger\w*|surgical|pregnan\w*|postpartum|postnatal|diagnos\w*|"
    r"medicat\w*|medicine(?! ball)|therap(?:y(?! (?:band|ball))|ist)|asthma|swollen|swelling|torn|osteoporosis|(?:slipped|herniated) dis[ck]|blood pressure|c-section|rehab\w*|dizz\w*|numb(?:ness)?|disease)\b", re.IGNORECASE)


class TurnInput(serializers.Serializer):
    question = serializers.CharField(max_length=300)
    answer = serializers.CharField(max_length=2000)


class ChatInput(serializers.Serializer):
    question = serializers.CharField(max_length=100, trim_whitespace=True)
    manual = serializers.ChoiceField(choices=["mat", "reformer"])
    # 회원이 고른 동작이나 바로 앞에서 답한 동작.
    motionId = serializers.RegexField(MOTION_ID, max_length=64, required=False)
    # 바로 앞에서 보여 준 동작 목록(순서대로). "두 번째 거"를 찾을 때 쓴다.
    listedMotionIds = serializers.ListField(
        child=serializers.RegexField(MOTION_ID, max_length=64), max_length=70, required=False)
    # 최근 문답. 서버는 저장하지 않는다.
    history = TurnInput(many=True, required=False, max_length=3)


# 화면은 code를 보고 회원 언어의 문구를 보여 준다. answer는 화면이 code를 모를 때 쓰는 영어 문구다.
GUIDES = {
    "CHOOSE_MOTION": "Which of these exercises do you mean?",
    "MEDICAL": "I can't give advice about pain, injuries or health conditions. Please ask a health professional.",
    "OFF_TOPIC": "I can help with Pilates exercises. Ask me about an exercise.",
}


class UnreadableAnswer(ApiError):
    """AI가 보낸 JSON이 끊기거나 깨졌다. 다시 물을 수 있다."""


class NoModelRedirect(HTTPRedirectHandler):
    """API 키가 다른 주소로 따라가지 않게 한다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_output(output):
    """(글, 거절 여부). 추론 같은 다른 항목은 건너뛴다."""
    parts = [
        part for item in output["output"] if item["type"] == "message" for part in item["content"]
    ]
    text = "".join(part["text"] for part in parts if part["type"] == "output_text")
    return text, any(part["type"] == "refusal" for part in parts)


def ask_model(instructions, message, max_tokens):
    """AI 모델이 보낸 JSON 객체. 거절하면 None. 회원을 알아볼 수 있는 값은 보내지 않는다."""
    if not settings.OPENAI_API_KEY:
        logger.warning("OPENAI_API_KEY is missing.")
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Chat model is not configured.")
    payload = {
        "model": settings.OPENAI_CHAT_MODEL,
        "store": False,
        "reasoning": {"effort": "none"},
        # 같은 질문에 답이 덜 달라지게 한다.
        "temperature": 0,
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": max_tokens,
        "input": [{"role": "system", "content": instructions}, {"role": "user", "content": message}],
    }
    request = Request(
        OPENAI_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        },
    )
    started = time.monotonic()
    try:
        with build_opener(NoModelRedirect()).open(request, timeout=20) as response:
            output = json.load(response)
        content, refused = read_output(output)
        usage = output["usage"]
        usage_logger.info(
            "Chat usage: model=%s input_tokens=%s output_tokens=%s seconds=%.1f",
            settings.OPENAI_CHAT_MODEL, usage["input_tokens"], usage["output_tokens"], time.monotonic() - started,
        )
        if refused:
            return None
        try:
            result = json.loads(content)
        except ValueError:
            logger.warning("Chat model unavailable (%s)", "unreadable answer")
            raise UnreadableAnswer(503, "TEMPORARILY_UNAVAILABLE", "Chat model is unavailable.") from None
        if not isinstance(result, dict):
            raise ValueError("Invalid model answer")
    except HTTPError as error:
        # 응답 본문에는 키 일부가 들어갈 수 있어 읽거나 남기지 않는다.
        if error.code in (401, 403, 404, 429):
            logger.warning("Chat model refused the request. Check OPENAI_API_KEY, OPENAI_CHAT_MODEL and usage limits.")
        else:
            logger.warning("Chat model unavailable (%s)", type(error))
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Chat model is unavailable.") from None
    except (HTTPException, OSError, ValueError, KeyError, TypeError) as error:
        logger.warning("Chat model unavailable (%s)", type(error))
        raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Chat model is unavailable.") from None
    return result


def text_of(value):
    return value.strip() if isinstance(value, str) else ""


def language_of(question):
    if re.search(r"[\u3131-\u318e\uac00-\ud7af]", question):
        return "Korean"
    return "Chinese" if re.search(r"[\u3400-\u9fff]", question) else "English"


def rewrite_question(data, current, listed):
    """대화를 보고 질문을 검색할 수 있는 영어 질문으로 바꾼다. 형식이 다른 값은 버린다."""
    categories = ManualDocument.objects.filter(manual=data["manual"], kind="exercise").order_by(
        "chapter").values_list("chapter", flat=True).distinct()
    result = ask_model(rewrite_prompt(data["manual"], categories), json.dumps({
        "current_exercise": current.title if current else None,
        "last_list": [document.title for document in listed],
        "history": data.get("history", []),
        "message": data["question"], "reply_language": language_of(data["question"]),
    }, ensure_ascii=False), 400) or {}
    names = result.get("exercises")
    filters = result.get("filters")
    # 처음 묻는 영어 질문은 바꿀 것이 없다. 바꾸면 오히려 뜻이 달라진다.
    as_written = language_of(data["question"]) == "English" and not (data.get("history") or current or listed)
    return {
        "query": data["question"] if as_written else text_of(result.get("query")) or data["question"],
        "exercises": [name for name in names if text_of(name)][:3] if isinstance(names, list) else [],
        "intent": text_of(result.get("intent")),
        "compare": result.get("compare") is True,
        "filters": filters if isinstance(filters, dict) else {},
        "clarification": text_of(result.get("clarification_question")) if result.get("needs_clarification") else "",
    }


def is_general(query, names):
    """동작 이름 말고 자세나 움직임을 설명하는 말이 없는 질문."""
    return len(manual_search.words_of(query) - manual_search.words_of(" ".join(names)) - GENERAL_WORDS) < 2


def read_documents(ids):
    found = ManualDocument.objects.in_bulk(ids)
    return [found[document_id] for document_id in ids if document_id in found]


def motion_items(documents):
    return [{"motionId": item.id, "name": item.title, "apparatus": item.manual}
            for item in documents if item.kind == "exercise"]


def guide(code, **values):
    return {"code": code, "answer": GUIDES[code], "sources": [], **values}


def list_answer(manual, filters):
    """목록은 AI를 거치지 않고 그대로 보여 준다. 빠지거나 지어낸 동작이 없게 한다."""
    role = text_of(filters.get("muscle_role")).lower()
    motions = manual_search.list_motions(
        manual, text_of(filters.get("muscle")), role if role in ("primary", "assisting", "stabilising") else "",
        text_of(filters.get("caution_area")), text_of(filters.get("category")),
        text_of(filters.get("name")))
    if not motions:
        return None
    limit = filters.get("limit")
    shown = motions[:limit] if type(limit) is int and limit > 0 else motions
    chapters = {item.chapter for item in shown}
    source = MANUALS[manual].title
    return {
        "code": "MOTION_LIST",
        "answer": f"Here are {len(shown)} of {len(motions)} exercises in the manual.",
        "sources": [f"{source} · {chapters.pop()}" if len(chapters) == 1 else source],
        "motionLinks": motion_items(shown),
        "total": len(motions),
    }


def escape(text):
    return escape_xml(text, {'"': "&quot;"})


def words_only(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def one_cue(answer, language):
    """영어 답변에 큐가 두 번 적히면 괄호 안의 교재 원문만 남긴다."""
    if language != "English":
        return answer
    return re.sub(r"“[^“”]*”\s*\((“[^“”]+”)\)", r"\1", answer)


EQUIPMENT_WORDS = {"풋바": "footbar", "캐리지": "carriage", "헤드레스트": "headrest"}


def no_korean_equipment(answer, language):
    """지시문에 적힌 한국어 기구 이름이 다른 언어의 답변에 섞이면 영어로 바꾼다."""
    if language != "Korean":
        for korean, english in EQUIPMENT_WORDS.items():
            answer = answer.replace(korean, english)
    return answer


NO_SETTING = {"Korean": "지정 없음", "English": "not specified", "Chinese": "未指定"}


def say_missing_headrest(answer, language):
    """교재의 줄표(—)는 지정된 설정이 없다는 뜻이다. 회원에게는 말로 보여 준다."""
    answer = re.sub(r"(Headrest|헤드레스트) —(?: ?\([^()]*\))?", rf"\1 {NO_SETTING[language]}", answer).replace("없음(—)", "없음")
    return answer.replace("지정 없음예요", "지정 없음이에요")


def problem_of(answer, language, context):
    """답변을 그대로 보여 줄 수 없는 까닭. 괜찮으면 빈 글."""
    if OTHER_LETTERS[language].search(answer):
        return "language"
    if answer and not re.search(r"[.!?。！？…)\]）”\"’]\s*$", answer):
        return "cut off"
    source = words_only(context)
    for quote in re.findall(r"[“\"«]([^“”\"«»]+)[”\"»]", answer):
        # 영어 큐는 교재의 문장 그대로여야 한다. 짧은 말은 동작 이름이나 질문을 옮긴 것일 수 있다.
        sentences = [words_only(item) for item in re.split(r"(?<=[.!?])\s+", quote)]
        if quote.isascii() and any(len(item.split()) > 3 and item not in source for item in sentences):
            return "cue"
    return ""


def make_context(main, candidates, extra):
    def document(item, role):
        pages = f"{item.page_start}-{item.page_end}" if item.page_end != item.page_start else item.page_start
        return (f'<document id="{item.id}" manual="{item.manual}" title="{escape(item.title)}" pages="{pages}" '
                f'role="{role}">\n{escape(item.full_text)}\n</document>')

    documents = [*(document(item, "main") for item in main),
                 *(document(item, "candidate") for item in candidates), *(document(item, "linked") for item in extra)]
    return "<context>\n" + "\n".join(documents) + "\n</context>"


def source_of(document):
    pages = f"{document.page_start}–{document.page_end}" if document.page_end != document.page_start \
        else document.page_start
    return f"{MANUALS[document.manual].title} · p. {pages}"


def answer_question(data):
    if MEDICAL.search(data["question"]):
        return guide("MEDICAL")
    manual = data["manual"]
    current = ManualDocument.objects.filter(manual=manual, kind="exercise", pk=data.get("motionId", "")).first()
    listed = [item for item in read_documents(data.get("listedMotionIds", [])) if item.manual == manual]
    plan = rewrite_question(data, current, listed)
    intent = plan["intent"]
    if intent == "medical":
        return guide("MEDICAL")
    if intent == "off_topic" and not plan["clarification"]:
        return guide("OFF_TOPIC")
    if plan["clarification"]:
        return {"code": "CLARIFY", "answer": plan["clarification"], "sources": []}
    within = None
    if intent == "list":
        if POSITION.search(plan["query"]) and not text_of(plan["filters"].get("name")):
            if muscle := text_of(plan["filters"].get("muscle")):
                within = [item.id for item in manual_search.list_motions(manual, muscle)] or None
        elif not (any(text_of(plan["filters"].get(name)) for name in CONDITIONS)
                  or is_general(plan["query"], [LIST_WORDS])):
            pass  # 목록 조건에 담지 못한 조건이 있다. 전체 목록은 답이 아니므로 검색한다.
        elif answer := list_answer(manual, plan["filters"]):
            return answer

    main_ids, series = [], False
    compare = plan["compare"]
    for name in plan["exercises"]:
        found = manual_search.find_motions(manual, name)
        if compare and len(found) > 1:
            main_ids += manual_search.search(manual, plan["query"], within=found)
            series = True
            continue
        if len(found) > 1:
            found = manual_search.narrow(read_documents(found), " ".join([plan["query"], *plan["exercises"]]))
        if current and current.id in found:
            found = [current.id]  # 여러 동작 가운데 회원이 이미 고른 동작
        if len(found) > 1 and not is_general(plan["query"], plan["exercises"]):
            found = manual_search.search(manual, plan["query"], within=found)
            series = True
        elif len(found) > 1:
            return guide("CHOOSE_MOTION", choices=motion_items(read_documents(found[:MAX_CHOICES])))
        main_ids += found
    main_ids = list(dict.fromkeys(main_ids))
    candidate_ids, extra_ids = [], []
    if not main_ids:
        main_ids = manual_search.search(manual, plan["query"], within=within)
    elif intent == "similar":
        extra_ids = manual_search.similar(main_ids[0])
    elif intent in ("variation", "problem"):
        extra_ids = manual_search.linked(main_ids, None if intent == "variation" else ["regression"])
    if main_ids and plan["exercises"] and not series and intent != "similar" and not (current and current.id in main_ids):
        names = [*plan["exercises"], *(item.title for item in read_documents(main_ids))]
        if (compare and len(main_ids) == 1) or not is_general(plan["query"], names):
            # AI가 이름을 잘못 짐작할 수 있다. 설명으로 찾은 동작도 함께 넘긴다.
            candidate_ids = [item for item in manual_search.search(manual, plan["query"]) if item not in main_ids]
    if manual == "reformer" and EQUIPMENT.search(plan["query"]):
        extra_ids.append(EQUIPMENT_GUIDE)
    main = read_documents(main_ids)
    candidates = read_documents(candidate_ids)
    extra = read_documents([item for item in dict.fromkeys(extra_ids) if item not in (*main_ids, *candidate_ids)])

    language = language_of(data["question"])
    context = make_context(main, candidates, extra)
    message = json.dumps({
        "history": data.get("history", []), "question": data["question"], "standalone_question": plan["query"],
        "intent": intent, "reply_language": language, "context": context,
    }, ensure_ascii=False)
    def ask(limit=MAX_ANSWER_TOKENS):
        reply = ask_model(answer_prompt(manual), message, limit) or {}
        return reply, one_cue(no_korean_equipment(text_of(reply.get("answer")), language), language)

    try:
        result, answer = ask()
    except UnreadableAnswer:
        # 길어서 끊긴 답변은 읽을 수 없다. 자리를 늘려 한 번만 다시 묻는다.
        result, answer = ask(MAX_ANSWER_TOKENS * 2)
    else:
        if problem := problem_of(answer, language, context):
            # 지시해도 드물게 다른 언어나 지어낸 큐가 섞이고 글이 끊긴다. 한 번만 다시 묻는다.
            logger.warning("Chat answer check failed (%s). Asking again.", problem)
            try:
                again, text = ask()
            except ApiError:
                text = ""  # 다시 묻지 못하면 처음 답변을 쓴다.
            if text:
                result, answer = again, text
    if not answer:
        return {"answer": NO_EVIDENCE, "sources": [], "code": "NO_EVIDENCE"}
    given = {item.id: item for item in (*main, *candidates, *extra)}
    used = result.get("used")
    used = [given[item] for item in dict.fromkeys(filter(text_of, used)) if item in given] \
        if isinstance(used, list) else []
    if not used:
        # AI가 근거를 적지 않아도 답변에 이름이 나온 동작은 링크를 보여 준다.
        used = [item for item in given.values() if item.kind == "exercise" and item.title in answer]
    response = {"answer": say_missing_headrest(answer, language), "sources": [source_of(item) for item in used]}
    if links := motion_items(used):
        response["motionLinks"] = links
    return response


class MemberChatView(APIView):
    def post(self, request):
        form = ChatInput(data=request.data)
        form.is_valid(raise_exception=True)
        if not settings.MEMBER_CHAT_RETRIEVAL:
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Chat retrieval is not configured.")
        if not ManualDocument.objects.filter(manual=form.validated_data["manual"]).exists():
            logger.warning("Chat manuals are not loaded. Run load_manuals.")
            raise ApiError(503, "TEMPORARILY_UNAVAILABLE", "Chat manuals are not loaded.")
        return Response(answer_question(form.validated_data))
