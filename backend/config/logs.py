import copy
import logging
import re
import traceback

# 운영 로그에 그대로 적어도 되는 문구. 새 로그를 만들면 여기에도 적는다. 없으면 숨기고 위치만 남긴다.
# 정한 문구만 적는다. 바뀌는 값은 %s로 두고, 오류는 type(error)로 넘긴다.
ALLOWED_TEXTS = {
    "Admin log result was not saved (%s)",
    "A kept recording file is missing.",
    "A recording file to compare is missing.",
    "Admin OTP refused: %s",
    "Chat model refused the request. Check OPENAI_API_KEY, OPENAI_CHAT_MODEL and usage limits.",
    "Chat model unavailable (%s)",
    "Chat search embedding unavailable (%s)",
    "Chat manuals are not loaded. Run load_manuals.",
    "Chat answer check failed (%s). Asking again.",
    "Chat answer check failed twice (%s). Not shown.",
    "Content catalog unavailable (%s)",
    "Deletion code refused: EMAIL_ALLOWED_RECIPIENTS does not have the address.",
    "Deletion code was not sent: %s",
    "Google login failed: %s %s",
    "Google login failed: nonce mismatch",
    "Google login refused: APP_ENV or GOOGLE_ALLOWED_ACCOUNTS is missing or wrong.",
    "Google login refused: GOOGLE_* settings are missing.",
    "Google login refused: the account is not in GOOGLE_ALLOWED_ACCOUNTS.",
    "Login refused: client IP is unknown. Check TRUSTED_PROXY_COUNT.",
    "Recording storage failed: %s",
    "Recording storage was refused: the bucket belongs to another database.",
    "Recording was not compared: %s",
    "Recording was not settled: %s",
    "Unused recording was not deleted: %s",
    "OPENAI_API_KEY is missing.",
    # %s에 들어가는 값: admin_otp.py의 KeyUnavailable, allauth의 AuthError
    "OTP_ENCRYPTION_KEYS is missing or invalid.",
    "The stored OTP secret cannot be decrypted.",
    "The stored OTP secret belongs to another admin.",
    "unknown",
    "cancelled",
    "denied",
}
HIDDEN = "(hidden)"
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
QUERY = re.compile(r"\?.*?(?= HTTP/\d|$)", re.DOTALL)


class HideQuery(logging.Filter):
    """개발 서버의 요청 로그에서 주소의 ? 뒤를 지운다.

    Google이 돌려준 code와 state, 녹음을 들을 수 있는 임시 주소의 토큰이 터미널에 남지 않게 한다.
    """

    def filter(self, record):
        record.args = tuple(
            QUERY.sub("?...", value) if isinstance(value, str) else value for value in record.args
        )
        return True


class ErrorFormatter(logging.Formatter):
    """운영에서 쓰는 오류 로그. 아래에 적은 것만 남기고 나머지는 모두 숨긴다.

    - 시각, 단계, 로그 이름, 로그를 남긴 코드 위치
    - ALLOWED_TEXTS에 있는 문구
    - 오류의 종류와 코드 위치. 오류 문구에는 이메일이나 회원이 보낸 값이 들어갈 수 있어 남기지 않는다.
    - 요청은 방식, urls.py에 적은 주소 모양, 결과 코드. 실제 주소에는 회원이 적은 값이 들어갈 수 있다.
    """

    def __init__(self):
        super().__init__("[{asctime}] {levelname} {name} {pathname}:{lineno} {message}", style="{")

    def format(self, record):
        record = copy.copy(record)  # 다른 곳에서도 쓰는 원래 기록은 바꾸지 않는다.
        record.exc_text = None  # 다른 형식으로 만들어 둔 오류 문구가 있어도 쓰지 않는다.
        record.stack_info = None  # 부르는 쪽이 넘긴 문자열이 그대로 붙으므로 쓰지 않는다.
        is_request = record.name == "django.request"
        record.msg = describe_request(record) if is_request else describe_message(record)
        record.args = None
        return super().format(record)

    def formatException(self, exc_info):
        error, parts = exc_info[1], []
        while error:
            kind = type(error)
            frames = "".join(traceback.format_tb(error.__traceback__))
            parts.append(f"{frames}{kind.__module__}.{kind.__qualname__}")
            # 이 오류를 일으킨 앞의 오류. "raise ... from None"이면 Python처럼 보여 주지 않는다.
            error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
        return "\nCaused by:\n".join(parts)


def describe_message(record):
    if not isinstance(record.msg, str) or record.msg not in ALLOWED_TEXTS:
        return HIDDEN
    if not record.args:
        return record.msg
    args = record.args if isinstance(record.args, tuple) else (record.args,)
    try:
        return record.msg % tuple(describe_value(value) for value in args)
    except TypeError:  # 값의 수가 맞지 않는 로그
        return HIDDEN


def describe_value(value):
    kind = value if isinstance(value, type) else type(value)
    if issubclass(kind, BaseException):
        return kind.__name__
    return value if isinstance(value, str) and value in ALLOWED_TEXTS else HIDDEN


def describe_request(record):
    request = getattr(record, "request", None)
    method = getattr(request, "method", None)
    match = getattr(request, "resolver_match", None)
    status = getattr(record, "status_code", None)
    return " ".join(
        [
            method if method in HTTP_METHODS else HIDDEN,
            f"/{match.route}" if match else HIDDEN,
            str(status) if isinstance(status, int) else HIDDEN,
        ]
    )
