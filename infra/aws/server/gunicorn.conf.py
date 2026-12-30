# Django 실행 설정. CPU 2개, 메모리 2GB인 서버 기준이다.
import re
from urllib.parse import quote

from gunicorn.glogging import Logger


def is_not_set_up(path):
    """콘텐츠(Neo4j)나 챗봇을 이 서버에 연결하지 않았는지. 연결한 뒤의 503은 장애이므로 설정을 보고 정한다."""
    try:
        from contents.member_catalog import configured
        from django.conf import settings

        if path == "/api/v1/chat":
            return not settings.MEMBER_CHAT_RETRIEVAL
        return bool(re.match(r"/api/v1/(admin/)?contents(/|$)", path)) and not configured()
    except Exception:  # 로그 때문에 요청이 실패하면 안 된다. 알 수 없으면 장애로 센다.
        return False


class AccessLogger(Logger):
    """로그에 회원이나 접속한 사람이 보낸 값이 남지 않게 한다."""

    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        # 주소에 줄바꿈 같은 글자를 넣어 가짜 로그 줄을 만들지 못하게 바꿔 적는다.
        atoms["U"] = quote(environ.get("PATH_INFO", ""))
        # 503에는 까닭이 없다. 이 서버에 연결하지 않아 정상인 것만 표시해, monitor.py가 실제 장애와 구분하게 한다.
        atoms["note"] = " (not set up)" if atoms["s"] == "503" and is_not_set_up(atoms["U"]) else ""
        return atoms

    def warning(self, msg, *args, **kwargs):
        # Gunicorn은 형식이 잘못된 요청의 IP와 내용을 적는다. 그런 요청이 왔다는 것만 남긴다.
        if str(msg).startswith("Invalid request from"):
            msg = "Invalid request"
        super().warning(msg, *args, **kwargs)

    def exception(self, msg, *args, **kwargs):
        # 주소의 ? 뒤까지 적는 문구다. 오류가 난 코드 위치는 그대로 남는다.
        if str(msg).startswith("Error handling request"):
            msg, args = "Error handling request", ()
        super().exception(msg, *args, **kwargs)


bind = "0.0.0.0:8000"
# 녹음을 천천히 올리는 요청이 서버 전체를 막지 않도록 스레드를 쓴다. 한꺼번에 8개를 처리한다.
workers = 2
worker_class = "gthread"
threads = 4
timeout = 60
graceful_timeout = 30
# CloudFront가 연결을 다시 쓰는 시간(5초)보다 길어야 한다. 짧으면 가끔 502가 난다.
keepalive = 10
worker_tmp_dir = "/dev/shm"

# 접근 로그. IP, 주소의 ? 뒤, 쿠키, 브라우저 정보는 남기지 않는다.
accesslog = "-"
access_log_format = "%(t)s %(m)s %(U)s %(s)s %(M)sms%(note)s"
logger_class = AccessLogger
