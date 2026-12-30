#!/usr/bin/python3
"""서버의 상태를 5분마다 CloudWatch로 보낸다. united-pilates-monitor.timer가 root로 실행한다.

알림은 07-monitoring.yaml의 알람이 보낸다. 여기서는 숫자와 로그만 보낸다.
1. check_*, count_*: 상태를 확인한다. 아무것도 바꾸지 않는다.
2. send_metrics: 확인한 값을 지표로 보낸다. 확인할 수 없는 값은 보내지 않는다.
3. send_logs: 개인정보를 지운 서버 로그를 보낸다.

deploy.sh가 /opt/united-pilates/monitor.py로 복사해 둔 것을 실행한다. 이전 버전으로 되돌리거나 Django가
고장 나도 계속 동작해야 하므로, 이 저장소의 다른 파일을 불러오지 않고 서버의 Python 3.9만 쓴다.
한 부분이 실패해도 나머지는 계속하고, 서버와 배포는 이 프로그램의 결과를 보지 않는다.
확인이나 전송이 실패하면 "정상"으로 보내지 않고 실패로 센다 (attempt).
"""

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

REGION = "ap-southeast-2"
# 07-monitoring.yaml과 같은 이름. 서버의 권한도 이 이름에만 있다.
NAMESPACE = "united-pilates/dev"
LOG_GROUP = "/united-pilates/dev/server"
LOG_STREAM = "server"
PARAMETER_PATH = "/united-pilates/dev/app/"

SERVER = "http://127.0.0.1:8000"
DEPLOYS = Path("/opt/united-pilates/deploys.log")
LOG_TEXTS = Path("/opt/united-pilates/current/backend/config/logs.py")
STATE = Path("/var/lib/united-pilates-monitor/state.json")
WEB_UNIT = "united-pilates.service"
CLEANUP_UNIT = "united-pilates-cleanup.service"
UNITS = (WEB_UNIT, CLEANUP_UNIT, "united-pilates-recover.service", "united-pilates-monitor.service")

HOUR = 3600
FIRST_LOGS = 24 * HOUR  # 처음 켤 때는 하루 전 로그부터 보낸다.
OLDEST_LOG = 13 * 24 * HOUR  # CloudWatch는 14일이 지난 로그를 받지 않는다.
# 한 번에 보내는 양. AWS의 한도(1MB, 1만 줄, 24시간)보다 작게 잡았다. 남은 로그는 다음 번에 이어서 보낸다.
BATCH_BYTES, BATCH_LINES, BATCH_SECONDS = 900_000, 5_000, 23 * HOUR


# ---------- 도구 ----------
class CommandFailed(RuntimeError):
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


def run(command, timeout):
    """명령의 출력. 실패하면 CommandFailed. 출력에는 주소나 계정 번호가 있을 수 있어 종류만 남긴다."""
    name = " ".join(os.path.basename(word) for word in command[:3])
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CommandFailed(f"{name}: {type(error).__name__}") from None
    if result.returncode:
        # 예: An error occurred (AccessDenied) when calling the PutMetricData operation: ...
        reason = re.search(rb"An error occurred \((\w+)\)", result.stderr)
        text = reason[1].decode() if reason else f"exit code {result.returncode}"
        raise CommandFailed(f"{name}: {text}", result.returncode)
    return result.stdout.decode("utf-8", "replace")


def aws(service, action, *words):
    return run(["/usr/bin/aws", service, action, "--region", REGION, "--output", "json", *words], timeout=30)


class NoRedirect(HTTPRedirectHandler):
    """다른 주소로 옮기라는 답도 실패로 본다."""

    def redirect_request(self, *args):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect)


def fetch(url, host=None):
    """(상태 코드, 본문). 답이 없으면 (None, b"")"""
    # CloudFront가 붙이는 헤더. 없으면 HTTPS로 옮기라는 답이 온다.
    headers = {"Host": host, "X-Forwarded-Proto": "https", "X-Forwarded-For": "127.0.0.1"} if host else {}
    try:
        try:
            response = OPENER.open(Request(url, headers=headers), timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read(100_000)
    except (OSError, ValueError):
        return None, b""


def load_state():
    """파일이 깨졌으면 새로 시작하고, 그 사실을 실패로 남긴다. 처음 실행할 때는 파일이 없는 것이 정상이다."""
    try:
        state = json.loads(STATE.read_text("utf-8"))
        if isinstance(state, dict):
            return state
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        pass
    print("State failed: the saved file is broken", file=sys.stderr)
    return {"failed": ["State"]}


def save_state(state):
    """쓰는 중에 꺼져도 이전 파일이 남는다."""
    new = STATE.with_suffix(".new")
    with new.open("w", encoding="utf-8") as file:
        json.dump(state, file)
        file.flush()
        os.fsync(file.fileno())
    new.replace(STATE)


# ---------- 상태 확인 ----------
def check_server():
    """Django가 켜져 있는지. DB는 보지 않는다."""
    return int(fetch(SERVER + "/healthz", host="localhost")[0] == 200)


def read_sites(state):
    """회원과 관리자의 주소. CloudFront를 만들기 전이면 None"""
    names = [PARAMETER_PATH + name for name in ("ALLOWED_HOSTS", "ADMIN_HOSTS", "SITES_READY")]
    found = json.loads(aws("ssm", "get-parameters", "--names", *names))["Parameters"]
    values = {item["Name"][len(PARAMETER_PATH) :]: item["Value"].split(",")[0].strip() for item in found}
    if values.get("SITES_READY"):
        state["sites_seen"] = True
        return values.get("ALLOWED_HOSTS", ""), values.get("ADMIN_HOSTS", "")
    if state.get("sites_seen"):  # 있던 값이 사라졌다. 만들기 전으로 보면 DB와 사이트의 확인이 조용히 멈춘다.
        raise RuntimeError("SITES_READY is gone")
    return None


def check_database(state, member):
    """DB에서 약관을 읽는 API로 확인한다. 비밀번호를 읽지 않아도 된다."""
    if not member:
        raise RuntimeError("ALLOWED_HOSTS is missing")
    status, body = fetch(SERVER + "/api/v1/consents/current?language=en", host=member)
    if status == 200:
        state["consents"] = "ready"
        return 1
    if status == 503 and b"Consent text is missing." in body and state.get("consents") != "ready":
        # 약관을 등록하기 전이다. 이 답도 DB를 읽은 뒤에 나온다. 한 번 등록한 약관이 사라진 것은 장애다.
        state["consents"] = "missing"
        return 1
    return 0


def check_sites(member, admin):
    """회원이 접속하는 주소 그대로 화면과 API를 본다. CloudFront와 서버 사이가 끊긴 것도 드러난다."""
    pages = [(member, "/", 200), (admin, "/", 200), (member, "/api/v1/auth/csrf", 204)]
    return int(all(host and fetch(f"https://{host}{path}")[0] == status for host, path, status in pages))


def check_deploy():
    """실행 중인 버전이 기록과 같고, 마지막 배포가 성공했는지. 자동으로 복구된 실패도 다음에 성공할 때까지 알린다."""
    lines = DEPLOYS.read_text("utf-8").splitlines() if DEPLOYS.exists() else []
    last = lines[-1].split() if lines else []
    if len(last) < 2 or last[1] not in ("deployed", "rolled-back"):
        return 0
    try:
        run(["/usr/bin/up-deploy", "--status"], timeout=20)
    except CommandFailed as error:
        if error.code == 1:
            return 0
        raise  # 시간이 지났거나 명령이 없다. 배포가 실패한 것은 아니다.
    return 1


def check_cleanup(state, now):
    """정기 정리가 마지막으로 성공한 뒤 몇 분이 지났는지. 실패와 미실행을 함께 잡는다."""
    names = ("ActiveState", "Result", "InactiveEnterTimestampMonotonic")
    output = run(["/usr/bin/systemctl", "show", CLEANUP_UNIT, *(f"--property={name}" for name in names)], timeout=10)
    values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    ended = int(values.get("InactiveEnterTimestampMonotonic") or 0) / 1_000_000  # 이번에 켜진 뒤 실행한 적이 없으면 0
    if values.get("ActiveState") == "inactive" and values.get("Result") == "success" and ended:
        state["cleaned"] = now - (time.clock_gettime(time.CLOCK_MONOTONIC) - ended)
    # 성공한 기록이 없으면 지금부터 센다. 서버의 시계가 뒤로 갔으면 미래의 기록을 지금으로 고친다.
    state["cleaned"] = min(state.get("cleaned", now), now)
    return round((now - state["cleaned"]) / 60)


def count_overdue():
    """48시간이 지나도 정리되지 않은 녹음의 수. 파일 목록만 읽는 명령이다."""
    output = run(["/usr/bin/up-manage", "clear_recordings", "--count-overdue"], timeout=90)
    return int(output.split()[-1])


def measure_memory():
    text = Path("/proc/meminfo").read_text("ascii")
    total, free = (int(re.search(rf"^{name}: +(\d+)", text, re.MULTILINE)[1]) for name in ("MemTotal", "MemAvailable"))
    return round(100 * (total - free) / total, 1)


def measure_disk():
    usage = shutil.disk_usage("/")
    return round(100 * usage.used / (usage.used + usage.free), 1)


# ---------- 서버 로그 읽기 ----------
def read_text(value):
    """글자가 아닌 값이 섞이면 숫자 목록으로 온다. 읽을 수 없는 줄 하나 때문에 멈추지 않는다."""
    if isinstance(value, list):
        try:
            return bytes(value).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return ""
    return value if isinstance(value, str) else ""


def read_journal(cursor, since, units=UNITS):
    """(cursor, 시각(초), 서비스, 내용)을 오래된 것부터 하나씩. cursor가 있으면 그 다음부터 읽는다."""
    command = ["/usr/bin/journalctl", "--quiet", "--no-pager", "--output=json", "--all"]  # --all이 없으면 긴 줄이 빈 값으로 온다.
    command += ["--output-fields=MESSAGE,UNIT,_SYSTEMD_UNIT"]
    command += [f"--unit={unit}" for unit in units]
    command += [f"--after-cursor={cursor}"] if cursor else [f"--since=@{int(since)}"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for line in process.stdout:
            entry = json.loads(line)
            # systemd가 서비스에 대해 적은 줄은 UNIT에 이름이 있다.
            unit = entry.get("UNIT") or entry.get("_SYSTEMD_UNIT") or "-"
            yield entry["__CURSOR"], int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000, unit, read_text(entry.get("MESSAGE"))
        if process.wait(timeout=10):
            raise RuntimeError("journalctl failed")
    finally:
        process.kill()
        process.stdout.close()
        process.wait()


# gunicorn.conf.py의 access_log_format. 콘텐츠나 챗봇을 이 서버에 연결하지 않아서 난 503에는 끝에 표시가 붙는다.
ACCESS = re.compile(r"\[(\d\d/[A-Z][a-z]{2}/\d{4}:[\d:]{8} \+0000)\] (\S+) (\S+) (\d{3}) (\d+ms)( \(not set up\))?")
CONSENTS = "/api/v1/consents/current"
CRASH = re.compile(r"\[CRITICAL\]|Worker \(pid:\d+\) was sent SIG(KILL|SEGV|ABRT|BUS)")


def is_server_error(text, consents_missing=False):
    """알려야 하는 5xx 응답이거나, 요청을 처리하던 프로그램이 죽었는지. 까닭을 확인한 503만 뺀다."""
    access = ACCESS.fullmatch(text)
    if not access:
        return bool(CRASH.search(text))
    path, status, not_set_up = access[3], int(access[4]), access[6]
    expected = status == 503 and (not_set_up or (consents_missing and path == CONSENTS))
    return status >= 500 and not expected


def count_server_errors(state, now, consents_missing):
    """마지막으로 보낸 뒤에 생긴 오류의 수와 그 위치. 위치는 지표를 보낸 뒤에 저장한다."""
    count, last = 0, None
    for position, _, _, text in read_journal(state.get("errors_cursor"), now - 300, [WEB_UNIT]):
        count, last = count + is_server_error(text, consents_missing), position
    return count, last


# ---------- 보내도 되는 로그 ----------
# 아래에 적은 모양과 정확히 같은 줄만 보낸다. 나머지는 내용을 모두 숨긴다. 원래 로그는 서버에만 있다.
# 바뀌는 자리에는 숫자, 오류 종류, 코드 위치, 커밋처럼 회원이 정할 수 없는 값만 허용한다.
HIDDEN = "<hidden>"
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
# 주소에서 남기는 낱말. 여기에 없으면 숨긴다. 새 API의 주소가 숨겨지면 더한다.
PATH_WORDS = set(
    "api v1 admin auth csrf login logout session otp google start callback signup consents current me recording_ai "
    "withdraw settings deletion email-code reauth cancel dashboard practice attempts retry recording recording-url "
    "inquiries reply chat faqs contents overview members search deletions healthz".split()
)
TYPE = r"(?:[a-z_]\w*\.)*[A-Z]\w{0,60}(?:Error|Exception|Exit|Interrupt|Timeout|Violation|Unavailable|Refused|NotAllowed|DoesNotExist)"
TYPE = rf"(?:{TYPE}|django\.core\.exceptions\.[A-Z]\w{{0,60}})"
TIME = r"\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:,\d{3}| \+0000)\]"
FILE = r"(?:/opt/united-pilates/[\w./+-]{1,250}\.py|<frozen [\w.]{1,60}>)"
UNIT = r"united-pilates(?:-cleanup|-recover|-monitor)?\.service"
LINES = [
    # Django와 Python의 오류 위치
    r"Traceback \(most recent call last\):|Caused by:",
    r"The above exception was the direct cause of the following exception:",
    r"During handling of the above exception, another exception occurred:",
    rf'  File "{FILE}", line \d+, in [\w<>.]{{1,100}}',
    TYPE,
    # Gunicorn
    rf"{TIME} \[\d+\] \[[A-Z]+\] (?:Starting gunicorn [\d.]+|Listening at: http://0\.0\.0\.0:8000 \(\d+\)"
    r"|Using worker: \w{1,20}|Booting worker with pid: \d+|Handling signal: [a-z]{1,10}|Worker exiting \(pid: \d+\)"
    r"|Shutting down: Master|WORKER TIMEOUT \(pid:\d+\)|Worker \(pid:\d+\) exited with code \d+\.?"
    r"|Worker \(pid:\d+\) was sent SIG[A-Z]{2,6}!(?: Perhaps out of memory\?)?|Exception in worker process"
    r"|Invalid request|Error handling request|Socket error processing request\.)",
    # systemd
    rf"(?:Starting|Started|Stopping|Stopped|Finished|Failed to start) {UNIT}(?: - United Pilates AI [\w ]{{1,40}})?(?:\.\.\.|\.)",
    rf"{UNIT}: (?:Deactivated successfully\.|Main process exited, code=\w{{1,10}}, status=\d+/[\w-]{{1,20}}"
    r"|Failed with result '[a-z-]{1,30}'\.|Scheduled restart job, restart counter is at \d+\."
    r"|(?:start|stop-sigterm|State 'stop-sigterm') (?:operation )?timed out\. (?:Terminating|Killing)\."
    r"|Consumed [\w. ]{1,30} CPU time(?:[\w., ]{1,80})?\.|A process of this unit has been killed by the OOM killer\.)",
    # 정리, 배포 복구, 설정 읽기
    r"정리할 녹음 \d+개, 연결되지 않은 임시 파일 \d+개|모두 정리했습니다\.|녹음 저장소가 없어 정리할 것이 없습니다\.",
    rf"정리하지 못함: {TYPE}|CommandError: \d+개를 정리하지 못했습니다\. 다시 실행하면 이어서 합니다\.",
    r"지운 로그인 시도 기록: \d+개",
    r"An interrupted deployment of [0-9a-f]{40} was found\.|Going back to [0-9a-f]{40}\.",
    r"[\d-]{10}T[\d:]{8}Z Automatic recovery failed\. The server may be down\.|The server is stopped\. Do not start it by hand\.",
    r"Could not read Parameter Store\.|DJANGO_DEBUG must be False on this server\.",
    # monitor.py
    r"[A-Z][A-Za-z]{1,20}=[\d.]+(?: [A-Z][A-Za-z]{1,20}=[\d.]+)*",
    rf"[A-Z][A-Za-z]{{1,20}} failed: (?:{TYPE}|(?:aws|up-deploy|up-manage|systemctl)(?: [\w-]{{1,30}}){{0,2}}: (?:exit code -?\d+|[A-Z]\w{{1,60}})"
    r"|journalctl failed|SITES_READY is gone|ALLOWED_HOSTS is missing|the saved file is broken|the last run did not finish"
    r"|CloudWatch refused \d+ (?:old|new) lines)",
]
ALLOWED = [re.compile(line) for line in LINES]
# config/logs.py의 ErrorFormatter가 만드는 한 줄: 시각, 단계, 로그 이름, 코드 위치, 문구
DJANGO = re.compile(rf"({TIME}) ([A-Z]{{4,8}}) ([a-z_][\w.]{{0,60}}) ({FILE}):(\d+) (.*)")
REQUEST = re.compile(r"([A-Z]{3,7}) (/\S*) (\d{3})")


def read_log_texts():
    """Django의 로그 문구. 지금 버전의 허용 목록(config/logs.py)을 그대로 쓴다. 읽지 못하면 문구를 모두 숨긴다."""
    try:
        tree = ast.parse(LOG_TEXTS.read_text("utf-8"))
        found = [
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "ALLOWED_TEXTS"
        ]
        texts = [re.escape(text) for text in found[0]]
    except (OSError, ValueError, SyntaxError, IndexError):
        return re.compile(r"\(hidden\)")
    value = "|".join([r"\(hidden\)", r"[A-Z]\w{0,60}", *(text for text in texts if "%s" not in text)])
    return re.compile("|".join([r"\(hidden\)", *(text.replace("%s", f"(?:{value})") for text in texts)]))


def hide_path(path):
    words = [word if word in PATH_WORDS or not word else "<id>" for word in path.split("/")]
    return "/".join(words[:10])


def clean(text, texts):
    """CloudWatch로 보내도 되는 내용. texts는 read_log_texts()의 결과"""
    text = text.rstrip()
    access = ACCESS.fullmatch(text)
    if access:
        at, method, path, status, duration, note = access.groups()
        return f"[{at}] {method if method in METHODS else HIDDEN} {hide_path(path)} {status} {duration}{note or ''}"
    django = DJANGO.fullmatch(text)
    if django:
        at, level, name, file, line, message = django.groups()
        request = REQUEST.fullmatch(message) if name == "django.request" else None
        if request and request[1] in METHODS:
            message = f"{request[1]} {hide_path(request[2])} {request[3]}"
        elif not texts.fullmatch(message):
            message = HIDDEN
        text = f"{at} {level} {name} {file}:{line} {message}"
    elif not any(line.fullmatch(text) for line in ALLOWED):
        return HIDDEN
    return re.sub(r"/opt/united-pilates/releases/([0-9a-f]{8})[0-9a-f]{32}/", r"\1/", text)


# ---------- 보내기 ----------
def send_metrics(values, now):
    # 시작한 시각으로 적는다. 확인이 오래 걸려도 5분에 하나씩 고르게 쌓인다.
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    data = [{"MetricName": name, "Value": value, "Timestamp": at} for name, value in values.items()]
    aws("cloudwatch", "put-metric-data", "--namespace", NAMESPACE, "--metric-data", json.dumps(data))


def make_batch(entries, now, texts):
    """(보낼 로그, 다 보내면 저장할 위치, 너무 오래되어 보낼 수 없는 줄의 수)

    로그 하나는 (시각, 읽은 순서, 내용, 바로 앞의 위치)이고, AWS가 요구하는 시각 순서다.
    """
    events, cursor, size, first, old = [], None, 0, None, 0
    for position, at, unit, text in entries:
        if at <= now - OLDEST_LOG:
            old, cursor = old + 1, position
            continue
        # 줄마다 고유한 번호를 붙인다. 답을 받지 못해 다시 보낸 줄은 내용이 똑같아 한 줄로 합쳐 볼 수 있다.
        number = hashlib.sha256(position.encode()).hexdigest()[:12]
        message = f"{unit.replace('.service', '')} {number} {clean(text, texts)}"
        length = len(message.encode("utf-8")) + 26  # AWS가 한 줄에 더하는 크기
        at = min(at, now)  # 시계가 앞서 있을 때 남긴 로그. AWS는 미래의 로그를 받지 않는다.
        first = first or at
        if len(events) == BATCH_LINES or size + length > BATCH_BYTES or abs(at - first) > BATCH_SECONDS:
            break
        if text.strip():
            events.append((int(at * 1000), len(events), message, cursor))
            size += length
        cursor = position
    return sorted(events), cursor, old


def put_logs(events):
    """보낸 뒤 AWS의 답을 본다. (너무 오래되어 거절된 줄의 수, 다시 보내야 하는 로그)

    명령이 성공해도 일부 줄은 거절됐을 수 있다. 그 까닭은 rejectedLogEventsInfo에만 있다.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as file:
        json.dump([{"timestamp": event[0], "message": event[2]} for event in events], file)
        file.flush()
        target = ["--log-group-name", LOG_GROUP, "--log-stream-name", LOG_STREAM]
        answer = json.loads(aws("logs", "put-log-events", *target, "--log-events", f"file://{file.name}"))
    rejected = answer.get("rejectedLogEventsInfo") or {}
    # EndIndex는 거절된 마지막 줄의 다음, StartIndex는 거절된 첫 줄이다.
    old = max(rejected.get("tooOldLogEventEndIndex", 0), rejected.get("expiredLogEventEndIndex", 0))
    return old, events[rejected.get("tooNewLogEventStartIndex", len(events)) :]


def send_logs(state, now):
    """받았다고 확인한 곳까지만 위치를 저장한다. 실패하거나 중간에 꺼지면 그다음 줄부터 다시 보낸다."""
    entries = read_journal(state.get("logs_cursor"), now - FIRST_LOGS)
    events, cursor, old = make_batch(entries, now, read_log_texts())
    left = []
    if events:
        refused, left = put_logs(events)
        old += refused
    if left:  # 거절된 줄 가운데 가장 먼저 읽은 줄의 바로 앞. 그 뒤에 받은 줄은 다시 가지만 번호가 같다.
        cursor = min(left, key=lambda event: event[1])[3]
    if cursor:
        state["logs_cursor"] = cursor
    if left:
        raise RuntimeError(f"CloudWatch refused {len(left)} new lines")
    if old:  # 다시 보내도 받지 않는다. 다음 로그가 막히지 않게 넘어가고, 빠졌다는 것을 알린다.
        raise RuntimeError(f"CloudWatch refused {old} old lines")


# ---------- 실행 ----------
def attempt(state, name, job, *args):
    """한 부분이 실패해도 나머지는 계속하고, 실패한 이름을 state에 남긴다. 오류의 내용은 적지 않고 종류만 적는다."""
    try:
        return job(*args)
    except RuntimeError as error:
        print(f"{name} failed: {error}", file=sys.stderr)
    except Exception as error:
        print(f"{name} failed: {type(error).__name__}", file=sys.stderr)
    state.setdefault("failed", []).append(name)
    return None


def collect(state, now):
    """(보낼 값, 5xx를 센 위치). 확인할 수 없는 값은 None이다."""
    values = {"ServerOk": attempt(state, "ServerOk", check_server)}
    # 서버가 꺼져 있으면 DB와 접속 주소도 실패한다. 메일이 한꺼번에 오지 않게 서버 장애 하나만 알린다.
    sites = attempt(state, "Sites", read_sites, state) if values["ServerOk"] else None
    # 지난번이나 이번에 약관이 없다고 답했으면, 그 사이의 약관 503은 등록하기 전의 것이다.
    consents_missing = state.get("consents") == "missing"
    if sites:
        values["DatabaseOk"] = attempt(state, "DatabaseOk", check_database, state, sites[0])
        values["SiteOk"] = attempt(state, "SiteOk", check_sites, *sites)
    consents_missing = consents_missing or state.get("consents") == "missing"
    values["DeployOk"] = attempt(state, "DeployOk", check_deploy)
    values["CleanupAgeMinutes"] = attempt(state, "CleanupAgeMinutes", check_cleanup, state, now)
    counted = attempt(state, "ServerErrors", count_server_errors, state, now, consents_missing)
    values["ServerErrors"], cursor = counted or (None, None)
    values["MemoryPercent"] = attempt(state, "MemoryPercent", measure_memory)
    values["DiskPercent"] = attempt(state, "DiskPercent", measure_disk)
    values["OverdueRecordings"] = state.get("overdue")
    # 마지막에 센다. 지표를 보낸 뒤에 하는 일(로그, 녹음, 상태 저장)의 실패는 지난번 것이다.
    values["MonitorFailures"] = len(set(state.pop("failed", [])))
    return {name: value for name, value in values.items() if value is not None}, cursor


def send_collected(state, now):
    values, cursor = collect(state, now)
    print(" ".join(f"{name}={value}" for name, value in values.items()))
    send_metrics(values, now)
    if cursor:
        state["errors_cursor"] = cursor


def update_overdue(state, now):
    """Django를 새로 켜야 해서 한 시간에 한 번만 센다. 값은 다음 번부터 보낸다. 실패하면 5분 뒤에 다시 센다."""
    if now - state.get("overdue_at", 0) >= HOUR - 60:
        state["overdue"] = None  # 세지 못하면 예전 값을 계속 보내지 않는다.
        state["overdue"] = count_overdue()
        state["overdue_at"] = now


def start_run(state):
    """지난 실행이 끝났는지, 상태를 저장할 수 있는지 먼저 본다. 저장하지 못하면 다음 번에는 실패를 알 수 없다."""
    unfinished = state.get("running")
    state["running"] = True
    save_state(state)
    if unfinished:
        raise RuntimeError("the last run did not finish")


def main():
    state, now = load_state(), time.time()
    attempt(state, "Run", start_run, state)
    # 가장 중요한 지표를 먼저 보낸다. 뒤에서 멈춰도 서버 장애로 잘못 알리지 않는다.
    for name, job in [("Metrics", send_collected), ("Logs", send_logs), ("OverdueRecordings", update_overdue)]:
        attempt(state, name, job, state, now)
        attempt(state, "State", save_state, state)
    state["running"] = False
    attempt(state, "State", save_state, state)


if __name__ == "__main__":
    main()
