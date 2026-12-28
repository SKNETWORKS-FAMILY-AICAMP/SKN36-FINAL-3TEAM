"""CloudFront를 거친 요청을 인터넷에서 확인한다. 데이터를 바꾸지 않고, 다른 패키지도 쓰지 않는다.

    uv run python infra/aws/check_web.py 회원주소 관리자주소 화면버킷

주소는 https:// 없이 적는다. 화면버킷은 웹 스택 Outputs의 WebFilesBucket이다. 빼면 S3 직접 접근은 확인하지 못한다. 마지막 줄 RESULT가 결론이다.

    ALL CHECKS PASSED  모두 확인하고 모두 통과함. 이것만 성공이다. 종료 코드 0
    FAILED             하나 이상 틀림. 종료 코드 1
    INCOMPLETE         틀린 것은 없지만 확인하지 못한 것(NOT CHECKED)이 있음. 성공이 아니다. 종료 코드 2

서버 안의 상태(DB, 마이그레이션)는 서버에서 sudo up-check로 확인한다.
"""

import http.client
import json
import re
import sys
from functools import partial
from http.cookies import SimpleCookie

API = "/api/v1"

# 화면에 있어야 하는 보안 헤더의 일부. 전체 값은 04-web.yaml에 있다.
SCREEN_HEADERS = {
    "Strict-Transport-Security": "max-age=",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": "default-src 'self'",
    "Permissions-Policy": "camera=()",
}


class NotReady(Exception):
    """아직 준비하지 않아 확인할 수 없음"""


class Answer:
    def __init__(self, response):
        self.status = response.status
        self.headers = response.headers
        self.body = response.read()

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError:
            raise AssertionError(f"answered {self.status} without JSON") from None

    def expect(self, status, code=None):
        assert self.status == status, f"answered {self.status}, not {status}"
        if code:
            assert self.json().get("code") == code, f"answered another error, not {code}"
        return self


def send(host, path, method="GET", headers=None, body=None, secure=True):
    """다른 주소로 옮기라는 답을 따라가지 않는다."""
    connect = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    connection = connect(host, timeout=30)
    try:
        connection.request(method, path, body, headers or {})
        return Answer(connection.getresponse())
    except (OSError, http.client.HTTPException) as error:
        raise AssertionError(f"no response ({type(error).__name__})") from None
    finally:
        connection.close()


def get_token(host):
    """CSRF 쿠키를 받는다. 방문자가 지어낸 X-Forwarded-Proto는 CloudFront가 덮어써야 한다."""
    answer = send(host, f"{API}/auth/csrf", headers={"X-Forwarded-Proto": "http"}).expect(204)
    cookie = SimpleCookie(answer.headers.get("Set-Cookie", "")).get("csrftoken")
    assert cookie, "no csrftoken cookie"
    assert cookie["secure"], "csrftoken cookie is not Secure"
    assert "no-store" in answer.headers.get("Cache-Control", ""), "no-store is missing"
    return cookie.value, answer.headers.get("X-Cache", "")


def check_server(member, admin):
    answer = send(member, "/healthz").expect(200)
    assert answer.body == b"ok", "another program answered"


def check_https(member, admin):
    for host in (member, admin):
        answer = send(host, "/", secure=False).expect(301)
        assert answer.headers.get("Location") == f"https://{host}/", "moved to another address"
        send(host, f"{API}/auth/csrf", secure=False).expect(403)


def check_cache(member, admin):
    """같은 주소를 두 번 불러 서로 다른 쿠키가 오는지 본다."""
    for host in (member, admin):
        (first, _), (second, cache) = get_token(host), get_token(host)
        assert first != second, "the same cookie came twice"
        assert cache and "hit" not in cache.lower(), f"X-Cache is '{cache}'"


def check_csrf(member, admin):
    """토큰, 쿠키, Host, Origin이 서버까지 그대로 가면 CSRF 확인을 지나, 로그인이 필요하다는 답이 온다."""
    token, _ = get_token(member)
    headers = {"Cookie": f"csrftoken={token}", "Origin": f"https://{member}", "Content-Length": "0"}
    path = f"{API}/auth/logout"
    send(member, path, "POST", headers).expect(403, "CSRF_FAILED")
    send(member, path, "POST", {**headers, "X-CSRFToken": token}).expect(401, "AUTH_REQUIRED")
    other_site = {**headers, "X-CSRFToken": token, "Origin": "https://example.com"}
    send(member, path, "POST", other_site).expect(403, "CSRF_FAILED")


def check_errors(member, admin):
    send(member, f"{API}/no-such-address").expect(404, "NOT_FOUND")


def check_separation(member, admin):
    """회원 주소에서 관리자 API가, 관리자 주소에서 회원 API가 열리지 않아야 한다."""
    send(admin, f"{API}/admin/auth/session").expect(401, "AUTH_REQUIRED")
    for path in ("/admin/auth/session", "/%61dmin/auth/session"):
        send(member, API + path).expect(404, "NOT_FOUND")
    send(admin, f"{API}/auth/session").expect(404, "NOT_FOUND")


def check_database(member, admin):
    """회원이 처음 보는 약관. DB에서 읽는다."""
    answer = send(member, f"{API}/consents/current?language=en")
    if answer.status == 503 and answer.json().get("message") == "Consent text is missing.":
        raise NotReady("consent text is not in the database")
    kinds = {item["kind"] for item in answer.expect(200).json()["items"]}
    assert {"terms", "privacy"} <= kinds, "no terms or privacy text"


def find_assets(html):
    return re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)


def find_release(body):
    """deploy_web.py가 index.html에 적은 버전"""
    found = re.search(rb'<meta name="release" content="([^"]+)"', body)
    return found and found.group(1).decode()


def get_release_file(release):
    return f"/assets/release-{release}.txt"


def get_screen(host):
    answer = send(host, "/")
    if answer.status == 403 or find_release(answer.body) == "not-deployed":
        raise NotReady(f"{host} has no screens. Run deploy_web.py")
    answer.expect(200)
    assert find_assets(answer.body.decode()), "/ is not a screen"
    return answer


def check_screen(host):
    """새로고침, 저장 시간, 보안 헤더. 없는 파일과 API 주소는 화면으로 바뀌지 않아야 한다."""
    screen = get_screen(host)
    assert screen.headers.get("Cache-Control") == "no-cache", "index.html must not be kept"
    for name, value in SCREEN_HEADERS.items():
        assert value in screen.headers.get(name, ""), f"{name} is missing or wrong"
    for path in ("/my/history", "/members/1?page=2", "/no-such-page"):
        assert send(host, path).expect(200).body == screen.body, f"{path} is not the screen"
    for path in find_assets(screen.body.decode()):
        answer = send(host, path).expect(200)
        assert "immutable" in answer.headers.get("Cache-Control", ""), f"{path} is not kept"
        assert "html" not in answer.headers.get("Content-Type", "html"), f"{path} is HTML"
    for path in ("/assets/no-such-file.js", "/assets/no-such-file", "/api", "/%61pi/v1/auth/session"):
        assert send(host, path).status >= 400, f"{path} must be an error"


def check_apart(host, other):
    """이 사이트의 화면 파일과 배포 이력이 다른 주소나 다른 경로로 열리지 않아야 한다.

    글꼴처럼 두 사이트에 똑같이 있는 파일은 양쪽에서 열리는 것이 정상이라, 이 버전에만 있는 파일로 본다.
    """
    release = find_release(get_screen(host).body)
    assert release, f"{host} was not deployed with deploy_web.py"
    path = get_release_file(release)
    assert send(host, path).expect(200).body == release.encode(), f"{path} is wrong on {host}"
    assert send(other, path).status >= 400, f"{path} opens on {other}"
    for folder in ("member", "admin", "releases", "history", "locks"):
        for path in (f"/{folder}/index.html", f"/../{folder}/index.html", f"/%2e%2e/{folder}/index.html"):
            assert send(host, path).status >= 400, f"{path} opens on {host}"


def check_bucket(bucket, site):
    host = f"{bucket}.s3.ap-southeast-2.amazonaws.com"
    for path in (f"/{site}/index.html", f"/releases/{site}/", f"/?list-type=2&prefix={site}/"):
        send(host, path).expect(403)


def check_screens(member, admin):
    for host in (member, admin):
        check_screen(host)


def check_files_apart(member, admin):
    check_apart(member, admin)
    check_apart(admin, member)


def check_direct(bucket, member, admin):
    if not bucket:
        raise NotReady("give the bucket name as the third value")
    for site in ("member", "admin"):
        check_bucket(bucket, site)


def run(checks, *args):
    """차례로 확인하고 결론을 적은 뒤 끝낸다. 확인하지 못한 것이 있으면 성공으로 끝내지 않는다."""
    results = {"OK": 0, "NOT CHECKED": 0, "FAILED": 0}
    for name, check in checks:
        reason = ""
        try:
            check(*args)
            result = "OK"
        except NotReady as error:
            result, reason = "NOT CHECKED", f": {error}"
        except AssertionError as error:
            result, reason = "FAILED", f": {error}"
        results[result] += 1
        print(f"{name:<20} {result}{reason}", flush=True)

    counts = ", ".join(f"{count} {result}" for result, count in results.items())
    if results["FAILED"]:
        print(f"RESULT: FAILED ({counts})")
        sys.exit(1)
    if results["NOT CHECKED"]:
        print(f"RESULT: INCOMPLETE ({counts}). This is not a pass.")
        sys.exit(2)
    print(f"RESULT: ALL CHECKS PASSED ({counts})")


def read_hosts():
    hosts = sys.argv[1:]
    if len(hosts) != 2 or any("/" in host for host in hosts):
        sys.exit(f"Usage: {sys.argv[0]} MEMBER_HOST ADMIN_HOST [BUCKET] (without https://)")
    return hosts


CHECKS = [
    ("Server", check_server),
    ("HTTPS only", check_https),
    ("No API cache", check_cache),
    ("CSRF and Host", check_csrf),
    ("JSON errors", check_errors),
    ("Member and admin", check_separation),
    ("API and database", check_database),
    ("Screens", check_screens),
    ("Screens apart", check_files_apart),
]

if __name__ == "__main__":
    bucket = sys.argv.pop() if len(sys.argv) == 4 else None
    run([*CHECKS, ("S3 is closed", partial(check_direct, bucket))], *read_hosts())
