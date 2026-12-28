"""회원 화면이나 관리자 화면을 빌드해 S3에 올린다. 한 번에 한 사이트만 배포한다.

    python3 infra/aws/deploy_web.py member 커밋SHA        dev에 있는 커밋을 빌드해 배포
    python3 infra/aws/deploy_web.py member --history      지금 버전과 배포 이력
    python3 infra/aws/deploy_web.py member --rollback 버전  이력에 있는 버전으로 되돌림
    python3 infra/aws/deploy_web.py member --recover ID   도중에 꺼진 배포를 정리. ID는 --history에 나옴
    python3 infra/aws/deploy_web.py member --inspect 폴더   빌드 결과만 검사. AWS를 쓰지 않음

관리자 화면은 member 대신 admin을 적는다. aws, git, npm 명령이 있어야 하고 다른 패키지는 쓰지 않는다.

버킷의 폴더
    member/, admin/     CloudFront가 읽는 파일. index.html만 바꾸고, assets/는 덮어쓰지도 지우지도 않는다.
    releases/, history/, locks/  버전마다 남기는 index.html, 배포 이력, 배포하는 동안의 잠금. CloudFront도 읽지 못한다.

잠금을 잃은 작업이 화면을 바꾸지 못하게 하는 방법
    바꾸는 파일은 index.html 하나이고, 쓸 때마다 새 표시를 넣어 ETag가 다시 나오지 않게 한다. 모든 작업은
    ETag를 읽고, 잠금을 확인하고, 그 ETag일 때만 쓴다. --recover는 잠금을 가져온 뒤 index.html의 ETag부터
    바꾼다. 그래서 멈췄던 작업이 어느 순간에 다시 움직여도 S3가 쓰기를 거절한다. 이력도 같은 방법으로 쓴다.
"""

import argparse
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import check_web

STACK = "united-pilates-dev-web"
REGION = "ap-southeast-2"
REPOSITORY = Path(__file__).resolve().parents[2]
SITES = {"member": ("build:member", "dist"), "admin": ("build:admin", "dist-admin")}

# 컴퓨터마다 다르게 추측하지 않도록 직접 적는다. 여기에 없는 파일이 있으면 배포하지 않는다.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}
KEEP = "public, max-age=31536000, immutable"  # assets/
ASK = "no-cache"  # index.html. 저장하더라도 쓸 때마다 새것인지 확인한다.

BUILT = {".html", ".js", ".css", ".svg", ".png", ".jpg", ".webp", ".woff2"}  # 빌드 결과에 있어도 되는 종류

# 배포하는 동안 BEAT초마다 살아 있다는 신호를 남긴다. --recover는 WATCH초 동안 신호가 없는지 지켜본다.
BEAT, WATCH = 15, 60

# 처음 배포할 때 index.html 자리에 잠깐 두는 화면
EMPTY = "not-deployed"
EMPTY_SCREEN = f'''<!doctype html><head><meta name="release" content="{EMPTY}"></head>This site is not ready yet.'''
STAMP = re.compile(rb'<meta name="publish" content="[^"]*">')

# 개발할 때만 쓰는 코드에 있는 글자. 이것이 보이면 Mock이나 /dev 화면이 빌드에 들어간 것이다.
DEV_ONLY = re.compile(r"""["'`]/dev["'`/]|http://mock|jsxDEV""")


class DeployError(Exception):
    """배포를 멈추는 까닭"""


class Conflict(DeployError):
    """그사이 다른 배포가 같은 파일을 바꿔 S3가 거절함"""


class LostLock(DeployError):
    """--recover가 이 작업의 잠금을 가져감"""


class Damaged(DeployError):
    """S3에 있는 파일이 없거나 배포한 것과 다름"""


class Broken(DeployError):
    """되돌린 화면도 정상이 아님"""


# ---------- 명령 실행 ----------


def run(command, **options):
    """Windows의 npm.cmd도 찾도록 경로를 먼저 찾는다."""
    program = shutil.which(command[0])
    if not program:
        raise DeployError(f"{command[0]} is not installed")
    return subprocess.run([program, *command[1:]], **options)


def must_run(command, **options):
    if run(command, **options).returncode:
        raise DeployError(f"{' '.join(command[:3])} failed")


def aws(*args):
    result = run(["aws", *args, "--region", REGION, "--output", "json"], capture_output=True, text=True)
    if result.returncode:
        changed = re.search("PreconditionFailed|ConditionalRequestConflict", result.stderr)
        raise (Conflict if changed else DeployError)(f"aws {args[0]} {args[1]}: {result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip().startswith("{") else {}


# ---------- 빌드 ----------


def build(site, commit, work):
    """커밋에 있는 파일만 새 폴더에 꺼내 빌드한다. 고치던 코드와 내 컴퓨터의 .env는 들어가지 않는다."""
    git = ["git", "-C", str(REPOSITORY)]
    must_run([*git, "fetch", "--quiet", "origin", "dev"])
    if run([*git, "merge-base", "--is-ancestor", commit, "FETCH_HEAD"], stderr=subprocess.DEVNULL).returncode:
        raise DeployError("this commit is not in dev")
    archive = work / "source.zip"
    must_run([*git, "-c", "core.autocrlf=false", "archive", "--format=zip", "-o", str(archive), commit, "frontend"])
    with zipfile.ZipFile(archive) as files:
        files.extractall(work)

    command, output = SITES[site]
    folder = work / "frontend"
    # 빌드 결과를 바꾸는 값과 AWS 로그인 정보는 빌드에 넘기지 않는다.
    env = {name: value for name, value in os.environ.items() if not re.match("VITE_|NODE_ENV$|AWS_", name, re.I)}
    must_run(["npm", "ci", "--ignore-scripts", "--engine-strict", "--no-audit", "--no-fund"], cwd=folder, env=env)
    must_run(["npm", "run", command], cwd=folder, env=env)
    return folder / output


def find_files(folder):
    return {path.relative_to(folder).as_posix(): path for path in sorted(folder.rglob("*")) if path.is_file()}


def find_root_files(files):
    return [name for name in files if not name.startswith("assets/") and name != "index.html"]


def inspect(folder):
    """올려도 되는 빌드인지 본다. 파일 목록을 돌려준다."""
    files = find_files(folder)
    if "index.html" not in files:
        raise DeployError(f"no index.html in {folder}")
    for name, path in files.items():
        if path.suffix not in BUILT:
            raise DeployError(f"unexpected file: {name}")
        if path.suffix in (".html", ".js"):
            found = DEV_ONLY.search(path.read_text("utf-8"))
            if found:
                raise DeployError(f"{name} has development code: {found.group()}")
    index = files["index.html"].read_text("utf-8")
    scripts = [path.read_text("utf-8") for path in files.values() if path.suffix in (".js", ".css")]
    for name in find_root_files(files):
        if f'"/{name}"' not in index or any(f"/{name}" in script for script in scripts):
            raise DeployError(f"{name} must be used in index.html only. Import it in the code to use it there")
    used = check_web.find_assets(index)
    missing = [name for name in used if name.lstrip("/") not in files]
    if not used or missing:
        raise DeployError(f"index.html needs missing files: {missing}")
    return files


def make_id():
    """시각 순서로 늘어서고, 같은 순간에 만들어도 겹치지 않는다."""
    return f"{now('%Y%m%dT%H%M%S.%fZ')}-{secrets.token_hex(4)}"


def mark(folder, release):
    """화면에 버전을 적고, 이 버전에만 있는 작은 파일을 더한다.

    두 사이트에 이름과 내용이 같은 파일이 있을 수 있으므로, 교차 접근은 이 버전에만 있는 파일로 확인한다.
    favicon.svg처럼 이름이 바뀌지 않는 파일은 이름에 해시를 넣어 assets/로 옮긴다. 바꾸는 파일이 index.html
    하나뿐이어야 서로 다른 버전의 파일이 섞이지 않는다.
    """
    index = folder / "index.html"
    text = index.read_text("utf-8")
    files = find_files(folder)
    for name in find_root_files(files):
        path = files[name]
        moved = f"assets/{path.stem}-{get_hash(path.read_bytes())[:12]}{path.suffix}"
        path.replace(folder / moved)
        text = text.replace(f'"/{name}"', f'"/{moved}"')
    index.write_text(text.replace("</head>", f'<meta name="release" content="{release}"></head>', 1), "utf-8")
    (folder / check_web.get_release_file(release).lstrip("/")).write_text(release, "utf-8")


# ---------- S3 ----------


def read_stack():
    outputs = aws("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"][0]["Outputs"]
    values = {item["OutputKey"]: item["OutputValue"] for item in outputs}
    hosts = {"member": values["MemberAddress"], "admin": values["AdminAddress"]}
    return values["WebFilesBucket"], {site: address.replace("https://", "") for site, address in hosts.items()}


def list_files(bucket, prefix, folder=None):
    """폴더를 뺀 이름으로 찾은 파일의 정보. 폴더를 적지 않으면 prefix가 폴더다."""
    found = aws("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix).get("Contents", [])
    return {item["Key"][len(folder or prefix) :]: item for item in found}


def put(bucket, key, path, *options, cache=ASK):
    """S3가 받은 내용을 SHA-256으로 확인하고 저장한다. 새 ETag를 돌려준다."""
    return aws("s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(path),
               "--content-type", CONTENT_TYPES[path.suffix], "--cache-control", cache,
               "--checksum-algorithm", "SHA256", *options)["ETag"]  # fmt: skip


def put_bytes(bucket, key, body, *options):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / Path(key).name
        path.write_bytes(body)
        return put(bucket, key, path, *options)


def put_json(bucket, key, value, *options):
    return put_bytes(bucket, key, json.dumps(value, indent=2).encode(), *options)


def unless_changed(etag):
    """읽은 뒤로 바뀌지 않았을 때만 쓴다. 없던 파일이면 지금도 없어야 한다."""
    return ("--if-match", etag) if etag else ("--if-none-match", "*")


def delete(bucket, key, etag):
    aws("s3api", "delete-object", "--bucket", bucket, "--key", key, "--if-match", etag)


def download(bucket, prefix, folder, names=()):
    only = ["--exclude", "*", *(word for name in names for word in ("--include", name))] if names else []
    aws("s3", "cp", f"s3://{bucket}/{prefix}", str(folder), "--recursive", "--only-show-errors", *only)
    return find_files(Path(folder))


def read(bucket, key):
    """내용. 없으면 None"""
    with tempfile.TemporaryDirectory() as folder:
        prefix, _, name = key.rpartition("/")
        files = download(bucket, f"{prefix}/", folder, [name])
        return files[name].read_bytes() if name in files else None


def read_json(bucket, key):
    return json.loads(read(bucket, key) or "null")


def get_etag(bucket, key):
    """없으면 None. 내용도 필요하면 ETag를 먼저 읽는다. 그사이 바뀌면 이 ETag로는 쓸 수 없어 안전하다."""
    return list_files(bucket, key, key).get("", {}).get("ETag")


def read_current(bucket, site):
    """지금 화면의 버전과 ETag. 버전은 index.html에 함께 적혀 있어 둘이 어긋나지 않는다."""
    if not get_etag(bucket, f"{site}/index.html"):
        return None, None
    head = aws("s3api", "head-object", "--bucket", bucket, "--key", f"{site}/index.html")
    return head["Metadata"].get("release"), head["ETag"]


def put_index(bucket, site, body, release, etag):
    """사이트의 index.html을 바꾼다. 같은 화면이라도 새 표시를 넣어 ETag가 늘 달라지게 한다."""
    stamp = f'<meta name="publish" content="{make_id()}">'.encode()
    body = STAMP.sub(b"", body)
    body = body.replace(b"</head>", stamp + b"</head>", 1) if b"</head>" in body else body + stamp
    label = ("--metadata", f"release={release}") if release else ()
    return put_bytes(bucket, f"{site}/index.html", body, *label, *unless_changed(etag))


# ---------- 버전 ----------


def get_hash(body):
    return hashlib.sha256(body).hexdigest()


def find_damaged(files, hashes):
    return [
        name for name, wanted in hashes.items() if name not in files or get_hash(files[name].read_bytes()) != wanted
    ]


def explain_damaged(bucket, site, names):
    """고치는 방법까지 적는다."""
    lines = [f"  aws s3 rm s3://{bucket}/{site}/{name}" for name in names if name.startswith("assets/")]
    steps = ["delete them and deploy that commit again:", *lines] if lines else ["deploy that commit again"]
    return f"missing or different files in S3: {', '.join(names)}\nTo fix it, " + "\n".join(steps)


def upload_assets(bucket, site, files):
    """S3에 없을 때만 올린다. 이미 있으면 내용을 비교하고, 다르면 덮어쓰지 않고 멈춘다."""
    assets = {name: path for name, path in files.items() if name.startswith("assets/")}
    stored = list_files(bucket, f"{site}/assets/", f"{site}/")

    def upload(name):
        """그사이 다른 배포가 같은 이름을 올렸으면 그 이름을 돌려준다."""
        try:
            put(bucket, f"{site}/{name}", assets[name], *unless_changed(None), cache=KEEP)
        except Conflict:
            return name

    with ThreadPoolExecutor(8) as pool:
        refused = set(pool.map(upload, [name for name in assets if name not in stored]))
    existing = {name: get_hash(path.read_bytes()) for name, path in assets.items() if name in stored or name in refused}
    if existing:
        with tempfile.TemporaryDirectory() as folder:
            damaged = find_damaged(download(bucket, f"{site}/", folder, existing), existing)
        if damaged:
            raise Damaged(explain_damaged(bucket, site, damaged))


def save_release(bucket, site, release, commit, files):
    """되돌릴 때 쓸 파일. assets/는 이미 있으므로 이름과 SHA-256만 적는다. release.json이 있어야 다 저장된 것이다."""
    prefix = f"releases/{site}/{release}/"
    put(bucket, prefix + "index.html", files["index.html"], *unless_changed(None))
    hashes = {name: get_hash(path.read_bytes()) for name, path in files.items()}
    put_json(bucket, prefix + "release.json", {"release": release, "commit": commit, "sha256": hashes},
             *unless_changed(None))  # fmt: skip


def read_release(bucket, site, release):
    saved = read_json(bucket, f"releases/{site}/{release}/release.json")
    if not saved:
        raise Damaged(f"no such version: {release}")
    return saved


def read_index(bucket, site, release):
    """저장해 둔 버전의 index.html. SHA-256이 다르면 쓰지 않는다."""
    saved = read_release(bucket, site, release)
    body = read(bucket, f"releases/{site}/{release}/index.html")
    if body is None or get_hash(body) != saved["sha256"]["index.html"]:
        raise Damaged(f"version {release} (commit {saved['commit']}): " + explain_damaged(bucket, site, ["index.html"]))
    return body


def check_assets(bucket, site, release):
    """이 버전이 쓰는 assets/를 S3에서 모두 내려받아 SHA-256을 확인한다."""
    saved = read_release(bucket, site, release)
    hashes = {name: value for name, value in saved["sha256"].items() if name.startswith("assets/")}
    with tempfile.TemporaryDirectory() as folder:
        damaged = find_damaged(download(bucket, f"{site}/", folder, hashes), hashes)
    if damaged:
        raise Damaged(f"version {release} (commit {saved['commit']}): " + explain_damaged(bucket, site, damaged))


# ---------- 잠금과 이력 ----------


class Job:
    """한 사이트를 바꾸는 작업. 잠금이 있는 동안 하나만 있다.

    이력은 화면을 바꾸기 전에 running으로 먼저 저장하고, 끝나면 결과로 바꾼 뒤에 잠금을 푼다. 결과를 저장하지
    못하면 잠금이 남아 다음 배포를 막으므로, 기록 없는 배포가 생기지 않는다.
    """

    def __init__(self, bucket, site, record, etag=None):
        """etag를 주면 그 잠금을 이어받는다."""
        self.bucket, self.site, self.record, self.owner = bucket, site, record, make_id()
        self.lock, self.history = f"locks/{site}.json", f"history/{site}/{record['id']}.json"
        try:
            self.etag = put_json(bucket, self.lock, {**record, "owner": self.owner}, *unless_changed(etag))
        except Conflict:
            raise DeployError(f"another deploy of {site} is running. If it was killed, see --history") from None

    def check(self):
        if get_etag(self.bucket, self.lock) != self.etag:
            raise LostLock

    def make_entry(self, previous):
        """number는 이력의 순서. 컴퓨터마다 시계가 달라 시각으로는 순서를 알 수 없다."""
        last = max((item["number"] for item in read_history(self.bucket, self.site)), default=0)
        return {**self.record, "number": last + 1, "previous": previous, "result": "running"}

    def begin(self, previous):
        """무엇을 바꾸려는지 적는다. 이것을 적기 전에는 화면을 바꾸지 않는다."""
        self.entry = self.make_entry(previous)
        self.entry_etag = put_json(self.bucket, self.history, self.entry, *unless_changed(None))

    def take_over(self, previous):
        """이력도 이어받아 앞선 작업이 더 쓰지 못하게 한다. 이미 끝난 작업이면 False"""
        for _ in range(5):
            etag = get_etag(self.bucket, self.history)
            self.entry = read_json(self.bucket, self.history) or self.make_entry(previous)
            if self.entry["result"] != "running":
                return False
            self.entry = {**self.entry, "recovered": self.owner}
            try:
                self.entry_etag = put_json(self.bucket, self.history, self.entry, *unless_changed(etag))
                return True
            except Conflict:  # 앞선 작업이 방금 이력을 씀. 다시 읽는다.
                continue
        raise DeployError("the history keeps changing")

    def finish(self, result, problem=None):
        """실제로 올라가 있는 버전과 결과를 저장하고 잠금을 푼다. 지금 버전을 돌려준다."""
        current = read_current(self.bucket, self.site)[0]
        entry = {**self.entry, "result": result, "current": current, "problem": problem, "finished": now()}
        for wait in (2, 5, None):
            try:
                put_json(self.bucket, self.history, entry, *unless_changed(self.entry_etag))
                break
            except Conflict:
                if read_json(self.bucket, self.history) != entry:
                    raise LostLock from None
                break  # 응답만 받지 못했고 이미 저장됨
            except DeployError:
                if wait is None:
                    raise
                time.sleep(wait)
        self.release()
        return current

    def release(self):
        try:
            delete(self.bucket, self.lock, self.etag)
        except DeployError:  # 결과를 저장한 뒤 --recover가 가져갔으면 그쪽이 잠금을 푼다.
            if get_etag(self.bucket, self.lock) == self.etag:
                raise


class Heartbeat:
    """작업하는 동안 살아 있다는 신호를 남긴다. --recover가 이것을 보고 아직 하고 있는 작업은 건드리지 않는다."""

    def __init__(self, job):
        self.bucket, self.key, self.owner = job.bucket, f"locks/{job.site}-alive.json", job.owner
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while True:
            try:
                put_json(self.bucket, self.key, {"owner": self.owner, "beat": make_id()})
            except (DeployError, OSError):  # 다음 신호 때 다시 한다.
                pass
            if self.stop.wait(BEAT):
                return

    def __enter__(self):
        self.thread.start()

    def __exit__(self, *error):
        self.stop.set()
        self.thread.join()


def is_running(bucket, site, owner):
    """WATCH초 동안 신호가 새로 오는지 본다. 두 컴퓨터의 시계가 달라도 된다."""
    key = f"locks/{site}-alive.json"
    before = read_json(bucket, key)
    print(f"Checking for {WATCH} seconds that the deploy has stopped", flush=True)
    time.sleep(WATCH)
    after = read_json(bucket, key)
    return bool(after) and before != after and after["owner"] == owner


# ---------- 배포 ----------


def now(form="%Y%m%dT%H%M%SZ"):
    return datetime.now(timezone.utc).strftime(form)


def wait_for(ready, message):
    """CloudFront의 모든 지점에 퍼지지 않았을 수 있어 잠깐 기다린다."""
    for _ in range(20):
        if ready():
            return
        time.sleep(3)
    raise AssertionError(message)


def check_site(bucket, site, hosts, release):
    """인터넷에서 S3에 있는 바로 그 화면이 보이고, 이 버전으로 빌드한 것과 같은지 본다."""
    host, other = hosts[site], hosts["admin" if site == "member" else "member"]
    hashes = read_release(bucket, site, release)["sha256"]
    index = read(bucket, f"{site}/index.html")
    assert index and get_hash(STAMP.sub(b"", index)) == hashes["index.html"], f"index.html is not {release}"
    wait_for(lambda: check_web.send(host, "/").body == index, f"{release} did not appear on {host}")
    check_web.check_screen(host)
    for path in check_web.find_assets(index.decode()):
        assert get_hash(check_web.send(host, path).body) == hashes[path[1:]], f"{path} was changed on the way"
    check_web.check_apart(host, other)
    check_web.check_bucket(bucket, site)


def go_back(job):
    """이 작업이 올린 버전이 있으면 이전 버전으로 바꾼다. 다른 사람이 바꾼 것은 그대로 둔다."""
    current, etag = read_current(job.bucket, job.site)
    if current not in (job.entry["release"], EMPTY):
        return
    previous = job.entry["previous"]
    if current == EMPTY or previous in (None, EMPTY):  # 처음 배포한 것이 실패함
        job.check()
        delete(job.bucket, f"{job.site}/index.html", etag)
    else:
        body = read_index(job.bucket, job.site, previous)
        job.check()
        put_index(job.bucket, job.site, body, previous, etag)


def settle(job, hosts):
    """되돌리고, 되돌린 화면이 실제로 정상인지 확인한다. 정상이 아니면 그 까닭을 돌려준다."""
    bucket, site = job.bucket, job.site
    try:
        go_back(job)
        current = read_current(bucket, site)[0]
        if current not in (None, EMPTY):
            check_assets(bucket, site, current)
            check_site(bucket, site, hosts, current)
        else:
            wait_for(
                lambda: not check_web.find_release(check_web.send(hosts[site], "/").body),
                "the old screen is still open",
            )
    except (Damaged, AssertionError, check_web.NotReady, OSError, http.client.HTTPException) as error:
        return str(error) or type(error).__name__


def complete(job, hosts, change):
    """바꾸고 확인한다. 실패하면 되돌린다. 어느 쪽이든 실제 상태와 같은 이력을 남긴다."""
    site, release = job.site, job.entry["release"]
    stopped = problem = None
    try:
        change()
        check_site(job.bucket, site, hosts, release)
    except BaseException as error:  # Ctrl+C로 멈춰도 되돌린다.
        stopped = error
        print(f"FAILED: {error or type(error).__name__}", flush=True)
    try:
        if stopped:
            problem = settle(job, hosts)
        result = "broken" if problem else "failed" if stopped else "done"
        current = job.finish(result, problem) or "not deployed"
    except LostLock:
        raise DeployError("--recover took over this deploy, so it stopped here. See --history") from None
    except BaseException as error:
        reason = error if isinstance(error, DeployError) else type(error).__name__
        raise DeployError(f"not finished: {reason}. {site} is locked. See --history, then use --recover") from error
    if problem:
        raise Broken(f"{site} is {current}, but it does not work: {problem}")
    if stopped:
        raise DeployError(f"{site} is {current}. This was checked")
    print(f"DONE: {site} is {current}. Before: {job.entry['previous'] or 'nothing'}")


def switch(bucket, site, hosts, release, action):
    body = read_index(bucket, site, release)  # 잠그기 전에 확인하므로, 손상됐으면 아무것도 바뀌지 않는다.
    check_assets(bucket, site, release)
    job = Job(bucket, site, {"id": make_id(), "action": action, "release": release, "started": now()})
    with Heartbeat(job):
        previous, etag = read_current(bucket, site)
        try:
            job.begin(previous)
        except Conflict:
            raise DeployError("--recover took over this deploy. Nothing was changed") from None
        except DeployError as error:
            raise DeployError(f"nothing was changed, but {site} is locked: {error}. See --history") from error

        def change():
            # 파일이 없을 때는 ETag로 막을 수 없으므로, 빈 화면을 먼저 두고 그 ETag를 쓴다.
            known = etag or put_index(bucket, site, EMPTY_SCREEN.encode(), EMPTY, None)
            job.check()
            put_index(bucket, site, body, release, known)

        complete(job, hosts, change)


def deploy(site, commit):
    bucket, hosts = read_stack()
    if "IfMatch" not in aws("s3api", "delete-object", "--generate-cli-skeleton"):
        raise DeployError("AWS CLI is too old. Update it first")
    with tempfile.TemporaryDirectory() as folder:
        built = build(site, commit, Path(folder))
        inspect(built)
        release = f"{now()}-{commit[:12]}-{secrets.token_hex(4)}"
        mark(built, release)
        files = find_files(built)
        upload_assets(bucket, site, files)
        save_release(bucket, site, release, commit, files)
        switch(bucket, site, hosts, release, "deploy")


def rollback(site, release):
    bucket, hosts = read_stack()
    history = read_history(bucket, site)
    if read_current(bucket, site)[0] == release and not (history and history[0]["result"] == "broken"):
        raise DeployError("this is already the current version")
    switch(bucket, site, hosts, release, "rollback")


def block_old_writer(bucket, site):
    """index.html의 ETag를 바꿔, 앞선 작업이 알고 있는 ETag로는 쓰지 못하게 한다. 지금 버전을 돌려준다."""
    for _ in range(5):
        current, etag = read_current(bucket, site)
        if not etag:
            return None
        try:
            put_index(bucket, site, read(bucket, f"{site}/index.html") or b"", current, etag)
            return current
        except Conflict:  # 앞선 작업이 방금 씀. 다시 읽는다.
            continue
    raise DeployError("index.html keeps changing")


def recover(site, job_id):
    """꺼진 배포를 이어받는다. 새 버전이 올라가 있고 확인도 통과하면 성공으로, 아니면 되돌리고 실패로 남긴다."""
    bucket, hosts = read_stack()
    etag = get_etag(bucket, f"locks/{site}.json")
    record = read_json(bucket, f"locks/{site}.json")
    if not etag or not record:
        raise DeployError("nothing to recover")
    if record["id"] != job_id:
        raise DeployError("this is not the unfinished deploy. See --history")
    if is_running(bucket, site, record.pop("owner")):
        raise DeployError("this deploy is still running. Stop it in its window first, or wait until it ends")
    job = Job(bucket, site, record, etag)
    with Heartbeat(job):
        if not job.take_over(read_current(bucket, site)[0]):
            job.release()  # 결과까지 저장하고 잠금을 풀기 전에 꺼짐
            print(f"DONE: {site} is {job.entry['current'] or 'not deployed'}. It had ended as {job.entry['result']}")
            return
        current = block_old_writer(bucket, site)

        def change():
            if current != record["release"]:
                raise DeployError("it stopped before the new version appeared")
            check_assets(bucket, site, current)

        complete(job, hosts, change)


def read_history(bucket, site):
    """최근 것부터"""
    with tempfile.TemporaryDirectory() as folder:
        files = download(bucket, f"history/{site}/", folder)
        items = [json.loads(path.read_text("utf-8")) for path in files.values()]
    return sorted(items, key=lambda item: item["number"], reverse=True)


def show_history(site):
    bucket, _ = read_stack()
    current = read_current(bucket, site)[0]
    current = None if current == EMPTY else current
    print(f"NOW {current or 'not deployed'}")
    lock = read_json(bucket, f"locks/{site}.json")
    items = read_history(bucket, site)
    if lock:
        print(f"UNFINISHED {lock['action']} of {lock['release']}, started {lock['started']}\n"
              f"  If its window is closed: deploy_web.py {site} --recover {lock['id']}")  # fmt: skip
    elif items and current != items[0].get("current"):
        print("WARNING: NOW is different from the history. Someone changed S3 by hand")
    if items and items[0]["result"] == "broken":
        print(f"BROKEN: {items[0]['problem']}")
    for item in items[:20]:
        print(f"{item['id']}  {item['action']} {item['result']}  {item['release']}  "
              f"before: {item['previous'] or 'nothing'}")  # fmt: skip


def matches(pattern, message):
    def read(value):
        if not re.fullmatch(pattern, value):
            raise argparse.ArgumentTypeError(message)
        return value

    return read


def main():
    parser = argparse.ArgumentParser(description="Build and deploy one site")
    parser.add_argument("site", choices=SITES)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("commit", nargs="?", type=matches("[0-9a-f]{40}", "use the full 40-character SHA"))
    what.add_argument("--rollback", metavar="VERSION", type=matches(r"\d{8}T\d{6}Z(-[0-9a-f]+)+", "see --history"))
    what.add_argument("--recover", metavar="ID", type=matches(r"\d{8}T\d{6}\.\d{6}Z-[0-9a-f]{8}", "see --history"))
    what.add_argument("--history", action="store_true")
    what.add_argument("--inspect", metavar="FOLDER", type=Path)
    args = parser.parse_args()
    try:
        if args.commit:
            deploy(args.site, args.commit)
        elif args.rollback:
            rollback(args.site, args.rollback)
        elif args.recover:
            recover(args.site, args.recover)
        elif args.history:
            show_history(args.site)
        else:
            print(f"OK: {len(inspect(args.inspect))} files")
    except Broken as error:
        print(f"BROKEN: {error}", file=sys.stderr)
        sys.exit(3)
    except DeployError as error:
        sys.exit(f"STOPPED: {error}")


if __name__ == "__main__":
    main()
