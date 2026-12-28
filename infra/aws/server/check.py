"""서버 실행, DB, API를 따로 확인한다. sudo up-check로 실행한다.

/healthz는 서버가 켜졌는지만 알려 주고 DB는 보지 않는다. 그래서 DB와 API는 여기서 따로 확인한다.
배포할 때는 deploy.sh가 전환한 뒤에 실행하고, 실패하면 배포를 끝내지 않는다.
하나라도 실패하면 종료 코드가 1이다. 아직 만들지 않은 것은 NOT CHECKED로 적고 실패로 세지 않는다.
"""

import json
import os
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

SERVER = "http://127.0.0.1:8000"


class NotReady(Exception):
    """아직 만들지 않아 확인할 수 없음"""


class NoRedirect(HTTPRedirectHandler):
    """다른 주소로 옮기라는 답을 따라가지 않는다. 따라가면 화면(HTML)이 와도 성공처럼 보인다."""

    def redirect_request(self, *args):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect)


def get(path, status, host="localhost", not_ready=None):
    """정한 상태 코드가 아니면 실패. 503이고 not_ready의 문구가 있으면 아직 준비하지 않은 것이다."""
    # CloudFront가 붙이는 헤더. 없으면 HTTPS로 옮기라는 답이 온다.
    headers = {"Host": host, "X-Forwarded-Proto": "https", "X-Forwarded-For": "127.0.0.1"}
    try:
        response = OPENER.open(Request(SERVER + path, headers=headers), timeout=15)
    except HTTPError as error:
        response = error
    except OSError as error:
        raise AssertionError(f"{path}: no response ({type(error).__name__})") from None
    with response:
        body = response.read()
        if not_ready and response.status == 503 and not_ready.encode() in body:
            raise NotReady(not_ready)
        assert response.status == status, f"{path} answered {response.status}, not {status}"
        return response.headers, body


def check_server():
    get("/healthz", 200)


def check_database():
    """새로 연결해 본다. 인증서와 주소가 맞지 않으면 실패한다(verify-full)."""
    if os.environ["POSTGRES_HOST"] == "db.invalid":
        raise NotReady("RDS is not created yet")
    query("SELECT 1")


def query(statement):
    import psycopg

    try:
        with psycopg.connect(
            host=os.environ["POSTGRES_HOST"],
            port=os.environ["POSTGRES_PORT"],
            dbname=os.environ["POSTGRES_DB"],
            user=os.environ["POSTGRES_USER"],
            password=os.environ["POSTGRES_PASSWORD"],
            sslmode="verify-full",
            sslrootcert=os.environ["POSTGRES_SSLROOTCERT"],
            connect_timeout=10,
        ) as connection:
            return connection.execute(statement).fetchone()[0]
    except psycopg.Error as error:
        raise AssertionError(str(error).strip()) from None


def check_migrations():
    """적용하지 않은 마이그레이션이 없고, 이 계정이 적용 기록을 고칠 수 없어야 한다."""
    if os.environ["POSTGRES_HOST"] == "db.invalid":
        raise NotReady("RDS is not created yet")
    result = subprocess.run(
        [sys.executable, "manage.py", "migrate", "--check"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    assert result.returncode == 0, "unapplied migrations, or no connection"
    can_change = query("SELECT has_table_privilege('django_migrations', 'INSERT, UPDATE, DELETE, TRUNCATE')")
    assert not can_change, "this account can change django_migrations. Run up-setup-db"


def check_api():
    """회원 화면이 처음 부르는 두 주소. 약관은 DB에서 읽는다."""
    host, _ = get_hosts()
    if os.environ["POSTGRES_HOST"] == "db.invalid":
        raise NotReady("RDS is not created yet")

    headers, _ = get("/api/v1/auth/csrf", 204, host)
    cookies = headers.get_all("Set-Cookie") or []
    assert any(cookie.startswith("csrftoken=") for cookie in cookies), "/api/v1/auth/csrf sent no csrftoken cookie"

    path = "/api/v1/consents/current?language=en"
    headers, body = get(path, 200, host, not_ready="Consent text is missing.")
    assert headers.get_content_type() == "application/json", f"{path} sent {headers.get_content_type()}, not JSON"
    check_consents(path, body)


def get_hosts():
    """회원과 관리자의 첫 주소. 둘 다 없으면 CloudFront를 만들기 전인지 확인한다."""
    member, admin = (os.environ.get(name, "").split(",")[0].strip() for name in ("ALLOWED_HOSTS", "ADMIN_HOSTS"))
    if not member and not admin:
        # 04-web.yaml이 두 주소를 넣은 뒤에 만드는 값. 이 값만 남아 있으면 주소가 사라진 것이다.
        assert not os.environ.get("SITES_READY"), "CloudFront is ready, but ALLOWED_HOSTS and ADMIN_HOSTS are missing"
        raise NotReady("CloudFront is not created yet")
    assert member and admin, "ALLOWED_HOSTS or ADMIN_HOSTS is missing"
    return member, admin


def check_sites():
    """주소가 올바른지, CloudFront를 거치지 않고 Django만으로도 회원과 관리자 API가 나뉘는지 본다."""
    member, admin = get_hosts()
    command = "manage.py check --deploy --tag sites"  # 주소만 본다. Google이나 이메일 설정과 관계없다.
    try:
        result = subprocess.run(
            [sys.executable, *command.split()], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AssertionError(f"could not run {command} ({type(error).__name__})") from None
    assert b"accounts.E004" not in result.stdout, "ALLOWED_HOSTS or ADMIN_HOSTS is wrong, or both have the same address"
    assert result.returncode == 0, f"{command} stopped with an error. Run it with up-manage"
    get("/api/v1/admin/auth/session", 401, admin)
    get("/api/v1/auth/csrf", 204, admin)
    get("/api/v1/admin/auth/session", 404, member)
    get("/api/v1/auth/session", 404, admin)


def check_consents(path, body):
    """docs/policies/api.md에 적은 필드가 모두 있고 비어 있지 않은지"""
    try:
        items = json.loads(body)["items"]
        kinds = {item["kind"] for item in items}
        filled = all(item[name] for item in items for name in ("kind", "version", "language", "content"))
    except (ValueError, KeyError, TypeError):
        raise AssertionError(f"{path} sent JSON without the required fields") from None
    assert filled, f"{path} sent an empty field"
    assert {"terms", "privacy"} <= kinds, f"{path} has no terms or privacy text"


def main():
    failed = False
    for name, check in [
        ("Server process", check_server),
        ("Database (TLS)", check_database),
        ("Migrations", check_migrations),
        ("Member and admin", check_sites),
        ("API", check_api),
    ]:
        try:
            check()
            result = "OK"
        except NotReady as reason:
            result = f"NOT CHECKED: {reason}"
        except AssertionError as error:
            result, failed = f"FAILED: {error}", True
        print(f"{name:<17} {result}")
    sys.exit(failed)


if __name__ == "__main__":
    main()
