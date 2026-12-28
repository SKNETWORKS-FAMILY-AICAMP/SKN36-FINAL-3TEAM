# Django 실행 설정. CPU 2개, 메모리 2GB인 서버 기준이다.
from urllib.parse import quote

from gunicorn.glogging import Logger


class AccessLogger(Logger):
    """주소에 줄바꿈 같은 글자를 넣어 가짜 로그 줄을 만들지 못하게 바꿔 적는다."""

    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms["U"] = quote(environ.get("PATH_INFO", ""))
        return atoms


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
access_log_format = "%(t)s %(m)s %(U)s %(s)s %(M)sms"
logger_class = AccessLogger
