"""CloudFront를 거친 로그인을 확인한다. 회원 간 캐시 격리, 관리자 OTP, 세션 분리, 접속 IP 위조를 본다.

    uv run python infra/aws/check_login.py 회원주소 관리자주소

개발 서버에서 테스트 회원과 시험용 관리자로만 실행한다. 비밀번호와 OTP는 실행하면 물어보고 저장하지 않는다.
준비하지 않은 것은 비워 두고 Enter를 누르면 NOT CHECKED가 된다. 결과를 읽는 방법은 check_web.py와 같다.
실제로 로그인하므로 로그인 실패 기록과 관리자 활동 기록이 남는다.
마지막 확인은 일부러 로그인에 많이 실패하므로, 끝난 뒤 1분 동안 이 컴퓨터에서 로그인할 수 없다.
"""

import ipaddress
import json
import time
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
from http.cookies import SimpleCookie

from check_web import API, NotReady, read_hosts, run, send

MEMBERS = ("UP-TEST-001", "UP-TEST-002")  # create_test_data가 만드는 회원
FORGED_IP = "198.51.100.7"  # 문서 예시용 주소라 실제로 쓰는 사람이 없다.
IP_LIMIT = 30  # backend/accounts/login_limits.py의 IP_LIMIT
SERVER_COMMAND = """sudo up-manage shell -c "from allauth.usersessions.models import UserSession as S; \
print(S.objects.filter(user__username='UP-TEST-001').latest('pk').ip)\""""


class Browser:
    """쿠키를 기억하는 브라우저 한 개"""

    def __init__(self, host, prefix=""):
        self.host, self.prefix = host, prefix
        self.cookies = {}

    def call(self, path, data=None, cookies=None, **headers):
        """data가 있으면 POST로 보낸다. cookies를 주면 그 쿠키만 보내고, 받은 쿠키는 기억하지 않는다."""
        sent = self.cookies if cookies is None else cookies
        headers["Cookie"] = "; ".join(f"{name}={value}" for name, value in sent.items())
        body = None
        if data is not None:
            headers |= {
                "Content-Type": "application/json",
                "Origin": f"https://{self.host}",
                "X-CSRFToken": sent.get("csrftoken", ""),
            }
            body = json.dumps(data)
        answer = send(self.host, API + path, "POST" if body else "GET", headers, body)
        answer.cookies = {}
        for line in answer.headers.get_all("Set-Cookie", []):
            answer.cookies.update(SimpleCookie(line))
        if cookies is None:
            self.cookies |= {name: cookie.value for name, cookie in answer.cookies.items()}
        return answer

    def get_session(self, cookies=None):
        return self.call(f"{self.prefix}/auth/session", cookies=cookies)

    def log_out(self):
        self.call(f"{self.prefix}/auth/logout", {}).expect(204)


def expect_cookie(answer, name, path):
    cookie = answer.cookies.get(name)
    assert cookie, f"no {name} cookie"
    assert cookie["secure"] and cookie["httponly"], f"{name} is not Secure and HttpOnly"
    assert cookie["path"] == path, f"{name} is for {cookie['path']}"


# ----- 회원 -----


def log_in(host, username, password, **headers):
    if not password:
        raise NotReady("no test member password")
    browser = Browser(host)
    browser.call("/auth/csrf").expect(204)
    answer = browser.call("/auth/login", {"username": username, "password": password}, **headers)
    expect_cookie(answer.expect(200), "sessionid", "/")
    browser.user_id = answer.json()["user"]["id"]
    return browser


def check_member_cache(member, admin, given):
    """같은 주소를 비로그인, 회원 1, 회원 2가 번갈아 부른다. 앞사람의 응답이 나오면 안 된다."""
    members = [log_in(member, name, given["member"]) for name in MEMBERS]
    assert members[0].user_id != members[1].user_id, "both members have the same ID"
    for _ in range(5):
        Browser(member).get_session().expect(401, "AUTH_REQUIRED")
        for browser in members:
            answer = browser.get_session().expect(200)
            assert answer.json()["user"]["id"] == browser.user_id, "another member's data came"
            assert "hit" not in answer.headers.get("X-Cache", "").lower(), "came from the cache"
    for browser in members:
        browser.log_out()
        browser.get_session().expect(401, "AUTH_REQUIRED")


# ----- 관리자 -----


def enter_password(admin, given):
    if not (given["email"] and given["password"]):
        raise NotReady("no test admin")
    browser = Browser(admin, "/admin")
    browser.call("/auth/csrf").expect(204)
    data = {"email": given["email"], "password": given["password"]}
    answer = browser.call("/admin/auth/login", data).expect(200)
    assert answer.json() == {"otpRequired": True}, "OTP is not required"
    return browser


def log_in_admin(admin, given):
    browser = enter_password(admin, given)
    code = input("  New OTP code (wait until it changes): ").strip()
    answer = browser.call("/admin/auth/otp", {"code": code}).expect(200)
    expect_cookie(answer, "admin_sessionid", f"{API}/admin")
    assert answer.cookies["admin_sessionid"]["samesite"] == "Strict", "not SameSite=Strict"
    return browser, code


def check_otp(member, admin, given):
    """비밀번호만으로는 들어갈 수 없고, 틀린 번호와 이미 쓴 번호는 거절된다."""
    browser = enter_password(admin, given)
    browser.get_session().expect(403, "OTP_REQUIRED")
    browser.call("/admin/auth/otp", {"code": "000000"}).expect(401, "INVALID_CREDENTIALS")
    browser.get_session().expect(403, "OTP_REQUIRED")
    browser, code = log_in_admin(admin, given)
    browser.get_session().expect(200)
    browser.log_out()
    browser.get_session().expect(401, "AUTH_REQUIRED")
    again = enter_password(admin, given)
    again.call("/admin/auth/otp", {"code": code}).expect(401, "INVALID_CREDENTIALS")


def check_sessions(member, admin, given):
    """회원 쿠키로 관리자 API를, 관리자 쿠키로 회원 API를 쓸 수 없다. 한쪽이 로그아웃해도 다른 쪽은 그대로다."""
    user = log_in(member, MEMBERS[0], given["member"])
    staff, _ = log_in_admin(admin, given)
    user_key, staff_key = user.cookies["sessionid"], staff.cookies["admin_sessionid"]
    for name in ("sessionid", "admin_sessionid"):
        staff.get_session({name: user_key}).expect(401, "AUTH_REQUIRED")
        user.get_session({name: staff_key}).expect(401, "AUTH_REQUIRED")
    user.get_session().expect(200)
    staff.get_session().expect(200)
    user.log_out()
    staff.get_session().expect(200)
    staff.log_out()
    staff.get_session().expect(401, "AUTH_REQUIRED")


# ----- 접속 IP -----


def check_stored_ip(member, admin, given):
    """지어낸 IP로 로그인한 뒤, 서버가 저장한 IP를 사람이 서버에서 읽어 입력한다."""
    browser = log_in(member, MEMBERS[0], given["member"], **{"X-Forwarded-For": FORGED_IP})
    print(f"  Run this on the server:\n  {SERVER_COMMAND}")
    text = input("  IP shown on the server: ").strip()
    browser.log_out()
    if not text:
        raise NotReady("the stored IP was not entered")
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        raise NotReady("that is not an IP address") from None
    assert text != FORGED_IP, "the server believed the forged IP"
    assert ip.is_global, "the server stored an internal IP. Check TRUSTED_PROXY_COUNT"
    if input(f"  Is {ip} the public IP of this computer? (y/n): ").strip().lower() != "y":
        raise AssertionError("the server stored another IP")


def check_ip_limit(member, admin, given):
    """IP를 매번 다르게 지어내도 한 IP로 세어 막혀야 한다. 없는 아이디만 써서 회원은 잠기지 않는다."""
    browser = Browser(member)
    browser.call("/auth/csrf").expect(204)

    def fail(number):
        data = {"username": f"no-such-member-{number}", "password": "wrong-password"}
        forged = {"X-Forwarded-For": f"198.51.100.{number}"}
        return browser.call("/auth/login", data, dict(browser.cookies), **forged).status

    started = time.monotonic()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(fail, range(1, IP_LIMIT + 6)))
    assert set(answers) <= {401, 429}, f"answered {sorted(set(answers))}"
    if 429 not in answers and time.monotonic() - started > 50:  # 1분 안에 30번을 채워야 막힌다.
        raise NotReady("the server was too slow to reach the limit. Run it again")
    assert 429 in answers, "forged IPs avoided the limit"


def main():
    hosts = read_hosts()
    print("Test accounts only. Press Enter to skip.")
    given = {
        "member": getpass("Password of UP-TEST-001 and UP-TEST-002: "),
        "email": input("Test admin email: ").strip(),
        "password": getpass("Test admin password: "),
    }
    checks = [
        ("Member cache", check_member_cache),
        ("Admin OTP", check_otp),
        ("Separate sessions", check_sessions),
        ("Stored IP", check_stored_ip),
        ("IP limit", check_ip_limit),
    ]
    run(checks, *hosts, given)


if __name__ == "__main__":
    main()
