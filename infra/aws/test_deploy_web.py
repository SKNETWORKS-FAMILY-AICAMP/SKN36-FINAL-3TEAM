"""deploy_web.py, check_web.py의 화면 확인, 04-web.yaml의 화면 주소 규칙의 시험. AWS와 인터넷에 연결하지 않는다."""

import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import check_web
import deploy_web

TEMPLATE = Path(__file__).with_name("04-web.yaml").read_text("utf-8")
HOSTS = {"member": "app.example.com", "admin": "admin.example.com"}
OLD, NEW = "20260101T000000Z-aaaaaaaaaaaa-00000001", "20260102T000000Z-bbbbbbbbbbbb-00000002"
OTHER = "20260103T000000Z-cccccccccccc-00000003"


class Killed(BaseException):
    """전원이 꺼진 것처럼, 뒤처리도 하지 못하고 멈춤"""


class FakeS3:
    """deploy_web.py가 쓰는 aws 명령만 흉내 낸다. before에 넣은 함수는 명령을 실행하기 직전에 부른다."""

    def __init__(self):
        self.files = {}
        self.order = []
        self.before = lambda action, key: None

    def write(self, key, body, metadata=None):
        self.files[key] = {"body": body, "ETag": hashlib.md5(body).hexdigest(), "Metadata": metadata or {}}
        self.order.append(key)

    def __call__(self, *args):
        option = dict(zip(args, args[1:]))
        key = option.get("--key")
        self.before(args[1], key or args[2])
        if args[1] == "list-objects-v2":
            found = [name for name in self.files if name.startswith(option["--prefix"])]
            return {"Contents": [{"Key": name, **self.files[name]} for name in found]}
        if args[1] == "head-object":
            if key not in self.files:
                raise deploy_web.DeployError("404")
            return self.files[key]
        if args[1] in ("put-object", "delete-object"):
            tag = self.files.get(key, {}).get("ETag")
            wanted = option.get("--if-match") if "--if-match" in option else None
            assert wanted or "--if-none-match" in option, "쓰기와 지우기에는 늘 조건이 있어야 한다"
            if wanted and not tag:
                raise deploy_web.DeployError("404")
            if tag != wanted:
                raise deploy_web.Conflict("412")
        if args[1] == "delete-object":
            del self.files[key]
        elif args[1] == "put-object":
            assert option["--checksum-algorithm"] == "SHA256"
            name, _, value = option.get("--metadata", "").partition("=")
            self.write(key, Path(option["--body"]).read_bytes(), {name: value} if name else {})
            return self.files[key]
        elif args[1] == "cp":
            assert args[2].startswith("s3://"), "조건을 붙일 수 없는 cp로 올리지 않는다"
            prefix, only = args[2].split("/", 3)[3], [args[i + 1] for i, word in enumerate(args) if word == "--include"]
            for name, item in list(self.files.items()):
                if name.startswith(prefix) and (not only or name[len(prefix) :] in only):
                    path = Path(args[3]) / name[len(prefix) :]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(item["body"])
        return {}

    def open(self, host, path):
        """두 사이트의 주소로 파일을 읽는다. CloudFront와 04-web.yaml의 규칙을 짧게 옮긴 것"""
        site = {address: name for name, address in HOSTS.items()}.get(host)
        is_file = path.startswith(("/assets/", "/api", "/%", "/..")) or "." in path
        item = self.files.get(f"{site}{path if is_file else '/index.html'}")
        kept, kind = ("immutable", "text/plain") if is_file else ("no-cache", "text/html")
        headers = {**check_web.SCREEN_HEADERS, "Cache-Control": kept, "Content-Type": kind}
        body = item["body"] if item else b""
        return check_web.Answer(SimpleNamespace(status=200 if item else 403, headers=headers, read=lambda: body))


class DeployTests(unittest.TestCase):
    def setUp(self):
        self.s3 = FakeS3()
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.screen = io.StringIO()
        self.bad = set()  # 확인에서 떨어지는 버전
        self.at_check = lambda: None  # 화면을 확인하기 직전에 부르는 함수
        real_check = deploy_web.check_site

        def check_site(bucket, site, hosts, release):
            self.at_check()
            assert release not in self.bad, "wrong"
            real_check(bucket, site, hosts, release)

        for change in (
            patch.object(deploy_web, "aws", self.s3),
            patch.object(deploy_web, "read_stack", return_value=("bucket", HOSTS)),
            patch.object(deploy_web, "check_site", check_site),
            patch.object(deploy_web, "Heartbeat", lambda job: nullcontext()),
            patch.object(deploy_web.time, "sleep"),
            patch.object(check_web, "send", self.s3.open),
            redirect_stdout(self.screen),
        ):
            self.enterContext(change)

    def make_build(self, name, script="1"):
        folder = self.work / name
        shutil.rmtree(folder, ignore_errors=True)
        (folder / "assets").mkdir(parents=True)
        (folder / "assets" / f"{name}.js").write_text(script)
        (folder / "favicon.svg").write_text(name)
        html = f'<head><link href="/favicon.svg"><script src="/assets/{name}.js"></script></head>'
        (folder / "index.html").write_text(html)
        return folder

    def save(self, release, name):
        folder = self.make_build(name)
        deploy_web.inspect(folder)
        deploy_web.mark(folder, release)
        files = deploy_web.find_files(folder)
        deploy_web.upload_assets("bucket", "member", files)
        deploy_web.save_release("bucket", "member", release, "a" * 40, files)

    def switch(self, release, action="deploy"):
        deploy_web.switch("bucket", "member", HOSTS, release, action)

    def deploy(self, release, name):
        self.save(release, name)
        self.switch(release)

    def recover(self):
        """잠겨 있으면 정리한다. 이전 버전으로 돌아간 것도 정리된 것이다."""
        lock = deploy_web.read_json("bucket", "locks/member.json")
        if lock:
            try:
                deploy_web.recover("member", lock["id"])
            except deploy_web.DeployError as error:
                self.assertRegex(str(error), "^member is .* checked$")

    def stops(self, message, error=deploy_web.DeployError):
        return self.assertRaisesRegex(error, message)

    def read_history(self):
        return deploy_web.read_history("bucket", "member")[::-1]

    def history(self):
        return [(item["action"], item["result"], item["release"], item["current"]) for item in self.read_history()]

    def assertSettled(self, *releases):
        """화면이 한 버전의 것이고, 이력의 마지막 줄과 같고, 잠금이 남지 않아야 한다. 지금 버전을 돌려준다."""
        current = deploy_web.read_current("bucket", "member")[0]
        current = None if current == deploy_web.EMPTY else current
        self.assertIn(current, releases)
        if current:
            deploy_web.check_site("bucket", "member", HOSTS, current)
        items = self.read_history()
        self.assertNotIn("running", [item["result"] for item in items])
        self.assertEqual(items[-1]["current"] if items else None, current)
        self.assertNotIn("locks/member.json", self.s3.files)
        return current

    def test_only_the_screen_changes_and_old_files_stay(self):
        self.deploy(OLD, "old")
        old = {key for key in self.s3.files if key.startswith("member/assets/")}
        self.s3.order.clear()
        self.deploy(NEW, "new")
        site = [key for key in self.s3.order if key.startswith("member/")]
        self.assertEqual(site[-1], "member/index.html")
        self.assertTrue(all(key.startswith("member/assets/") for key in site[:-1]))
        self.assertLess(old, set(self.s3.files))
        self.assertSettled(NEW)

    def test_favicon_moves_to_assets(self):
        """바꾸는 파일이 index.html 하나뿐이어야 버전이 섞이지 않는다."""
        self.deploy(OLD, "old")
        index = self.s3.files["member/index.html"]["body"].decode()
        name = re.search(r'href="/(assets/favicon-[0-9a-f]{12}\.svg)"', index).group(1)
        self.assertEqual(self.s3.files[f"member/{name}"]["body"], b"old")
        self.assertNotIn("member/favicon.svg", self.s3.files)
        folder = self.make_build("a", 'show("/favicon.svg")')
        with self.stops("index.html only"):
            deploy_web.inspect(folder)
        (self.make_build("b") / "robots.txt").write_text("")
        with self.stops("unexpected file"):
            deploy_web.inspect(folder.parent / "b")

    def test_rollback(self):
        self.deploy(OLD, "old")
        self.deploy(NEW, "new")
        deploy_web.rollback("member", OLD)
        self.assertSettled(OLD)
        for release, message in [(OLD, "already"), (OTHER, "no such version")]:
            with self.stops(message):
                deploy_web.rollback("member", release)
        self.assertEqual(self.history()[-1], ("rollback", "done", OLD, OLD))

    def test_failed_check_goes_back(self):
        self.deploy(OLD, "old")
        self.save(NEW, "new")
        self.bad = {NEW}
        with self.stops(f"member is {OLD}. This was checked"):
            self.switch(NEW)
        self.assertSettled(OLD)
        self.assertEqual(self.history()[-1], ("deploy", "failed", NEW, OLD))

    def test_ctrl_c_goes_back(self):
        self.deploy(OLD, "old")

        def press():
            self.at_check = lambda: None
            raise KeyboardInterrupt

        self.at_check = press
        with self.stops(f"member is {OLD}"):
            self.deploy(NEW, "new")
        self.assertSettled(OLD)

    def test_first_deploy_that_fails_leaves_no_screen(self):
        self.bad = {NEW}
        with self.stops("not deployed"):
            self.deploy(NEW, "new")
        self.assertSettled(None)
        self.assertNotIn("member/index.html", self.s3.files)
        self.assertEqual(self.history(), [("deploy", "failed", NEW, None)])

    def test_first_deploy_that_fails_does_not_delete_another_deploy(self):
        """지우기 직전에 다른 배포가 성공하면 그 화면을 남긴다."""

        def other_deploy(action, key):
            if action == "delete-object" and key == "member/index.html":
                self.s3.write(key, b"other", {"release": OTHER})

        self.s3.before = other_deploy
        self.bad = {NEW}
        with self.stops("not finished"):
            self.deploy(NEW, "new")
        self.assertEqual(self.s3.files["member/index.html"]["body"], b"other")

    def test_failed_deploy_keeps_a_change_made_by_hand(self):
        self.deploy(OLD, "old")
        self.save(NEW, "new")
        self.save(OTHER, "other")

        def change():
            self.at_check = lambda: None
            deploy_web.put_index("bucket", "member", deploy_web.read_index("bucket", "member", OTHER), OTHER,
                                 self.s3.files["member/index.html"]["ETag"])  # fmt: skip
            raise AssertionError("wrong")

        self.at_check = change
        with self.stops(f"member is {OTHER}"):
            self.switch(NEW)
        self.assertSettled(OTHER)

    def test_deploy_and_rollback_do_not_run_together(self):
        self.deploy(OLD, "old")
        self.deploy(NEW, "new")
        self.save(OTHER, "other")
        stopped = []

        def try_others():
            for run in (lambda: deploy_web.rollback("member", OLD), lambda: self.switch(OTHER)):
                with self.stops("another deploy of member is running"):
                    run()
                stopped.append(run)

        self.at_check = try_others
        self.switch(OTHER)
        self.assertEqual(len(stopped), 2)
        self.at_check = lambda: None
        self.assertSettled(OTHER)

    # ---------- 도중에 꺼지거나 멈춘 배포 ----------

    def try_every_moment(self, do, run, check, first, bad):
        """S3 명령을 하나 실행하기 직전마다 do를 부르며 run을 끝까지 되풀이한다. check에는 do를 불렀는지 알려 준다."""
        for number in range(200):
            with self.subTest(first=first, bad=bad, moment=number):
                self.setUp()
                if not first:
                    self.deploy(OLD, "old")
                self.save(NEW, "new")
                self.save(OTHER, "other")
                self.bad = {NEW} if bad else set()
                left = iter(range(number))

                def before(action, key, left=left):
                    if next(left, None) is None:
                        self.s3.before = lambda action, key: None
                        do()

                self.s3.before = before
                run()
                called = self.s3.before is not before
                self.s3.before = lambda action, key: None
                self.bad = set()
                check(called)
            if not called:
                self.assertGreater(number, 5)
                return
        self.fail("run does not end")

    def switch_or_stop(self):
        try:
            self.switch(NEW)
        except (Killed, deploy_web.DeployError):
            pass

    def test_killed_at_any_moment(self):
        """어디에서 꺼져도 --recover가 한 버전으로 맞추고 이력을 남긴다."""

        def kill():
            def stay_dead(action, key):
                raise Killed

            self.s3.before = stay_dead
            raise Killed

        for first in (True, False):

            def check(called, first=first):
                self.recover()
                self.assertSettled(NEW, None if first else OLD)

            for bad in (True, False):
                self.try_every_moment(kill, self.switch_or_stop, check, first, bad)

    def test_paused_at_any_moment_while_another_recovers(self):
        """멈춘 사이에 다른 창이 정리하면, 다시 움직인 배포는 화면도 이력도 바꾸지 못한다."""
        for first in (True, False):
            state = []

            def recover(state=state):
                self.recover()
                state[:] = [deploy_web.read_current("bucket", "member"), self.history()]

            def check(called, first=first, state=state):
                current = self.assertSettled(NEW, None if first else OLD)
                if called and state[1] and state[1][-1][2] == NEW:  # 이 배포를 정리했음
                    self.assertEqual(self.history(), state[1])
                    self.assertEqual(state[0][0], current)

            for bad in (True, False):
                self.try_every_moment(recover, self.switch_or_stop, check, first, bad)

    def test_paused_at_any_moment_while_another_deploys(self):
        """정리한 뒤 다른 버전까지 배포했으면 그 버전이 그대로 남는다."""
        locked = []

        def recover_and_deploy():
            locked[:] = [deploy_web.read_json("bucket", "locks/member.json")]
            self.recover()
            self.switch(OTHER)

        def check(called):
            if called and locked[0]:
                self.assertSettled(OTHER)
            elif called:  # 잠그기 전이거나 다 끝난 뒤
                self.assertSettled(NEW, OTHER)

        for first in (True, False):
            for bad in (True, False):
                self.try_every_moment(recover_and_deploy, self.switch_or_stop, check, first, bad)

    def test_recover_paused_at_any_moment(self):
        """--recover를 하던 창이 멈춘 사이에 또 다른 --recover가 끝내도 같다."""

        def check(called):
            self.recover()
            self.assertSettled(NEW, OLD)

        for bad in (True, False):
            for action, prefix, nth in [("put-object", "member/index", 1), ("put-object", "history/", 2),
                                        ("delete-object", "locks/", 1)]:  # fmt: skip

                def run(action=action, prefix=prefix, nth=nth):
                    outer, seen = self.s3.before, []

                    def kill(now, key):
                        seen.append(now == action and key.startswith(prefix))
                        if sum(seen) >= nth:
                            raise Killed

                    self.s3.before = kill
                    self.switch_or_stop()
                    self.s3.before = lambda action, key: None
                    lock = deploy_web.read_json("bucket", "locks/member.json")
                    self.s3.before = outer
                    try:
                        deploy_web.recover("member", lock["id"])
                    except deploy_web.DeployError:
                        pass

                self.try_every_moment(self.recover, run, check, False, bad)

    def test_stale_write_after_the_lock_check(self):
        """검수에서 찾은 상황: 잠금을 확인한 직후 멈추고, 그사이 --recover가 이전 버전으로 되돌림"""
        self.deploy(OLD, "old")
        self.save(NEW, "new")

        def pause(action, key):
            if action == "put-object" and key == "member/index.html":
                self.s3.before = lambda action, key: None
                with self.stops(f"member is {OLD}"):
                    deploy_web.recover("member", deploy_web.read_json("bucket", "locks/member.json")["id"])

        self.s3.before = pause
        with self.stops("--recover took over"):
            self.switch(NEW)
        self.assertSettled(OLD)
        self.assertEqual(self.history()[1:], [("deploy", "failed", NEW, OLD)])

    def test_running_deploy_is_not_recovered(self):
        """오래 걸려도 신호가 오면 정리하지 않는다. 신호가 멈췄거나 다른 작업의 신호이면 정리할 수 있다."""
        for owner, beats, running in [("me", 2, True), ("me", 1, False), ("other", 2, False), ("me", 0, False)]:
            with self.subTest(owner=owner, beats=beats):
                left = iter(range(beats))

                def beat(*args, owner=owner, left=left):
                    number = next(left, None)
                    if number is not None:
                        self.s3.write("locks/member-alive.json", json.dumps({"owner": owner, "beat": number}).encode())

                self.s3.files.clear()
                beat()
                with patch.object(deploy_web.time, "sleep", beat):
                    self.assertEqual(deploy_web.is_running("bucket", "member", "me"), running)
        self.deploy(OLD, "old")
        self.save(NEW, "new")

        def try_recover():
            lock = deploy_web.read_json("bucket", "locks/member.json")
            with self.stops("not the unfinished"):
                deploy_web.recover("member", "another")
            with patch.object(deploy_web, "is_running", return_value=True), self.stops("still running"):
                deploy_web.recover("member", lock["id"])

        self.at_check = try_recover
        self.switch(NEW)
        self.at_check = lambda: None
        self.assertSettled(NEW)
        with self.stops("nothing to recover"):
            deploy_web.recover("member", "another")

    # ---------- 이력 ----------

    def test_history_that_cannot_be_saved(self):
        """화면은 바뀌었는데 결과를 저장하지 못하면 잠금이 남아 다음 배포를 막고, --recover가 기록을 채운다."""
        self.deploy(OLD, "old")
        self.save(NEW, "new")
        tries = []

        def refuse(action, key):
            if action == "put-object" and key.startswith("history/"):
                tries.append(key)
                if len(tries) > 1:
                    raise deploy_web.DeployError("no network")

        self.s3.before = refuse
        with self.stops("not finished.*--recover"):
            self.switch(NEW)
        self.assertEqual(len(tries), 4)
        self.assertEqual(len(set(tries)), 1)
        self.assertNotIn("DONE: member is " + NEW, self.screen.getvalue())
        with self.stops("another deploy"):
            self.switch(OLD)
        deploy_web.show_history("member")
        self.assertRegex(self.screen.getvalue(), r"UNFINISHED deploy[^\0]*--recover \d{8}T")

        self.s3.before = lambda action, key: None
        self.recover()
        self.assertSettled(NEW)
        self.assertEqual(self.history(), [("deploy", "done", OLD, OLD), ("deploy", "done", NEW, NEW)])

    def test_nothing_changes_without_history(self):
        self.deploy(OLD, "old")
        self.save(NEW, "new")

        def refuse(action, key):
            if key.startswith("history/"):
                raise deploy_web.DeployError("no network")

        self.s3.before = refuse
        with self.stops("nothing was changed, but member is locked"):
            self.switch(NEW)
        self.s3.before = lambda action, key: None
        self.assertEqual(deploy_web.read_current("bucket", "member")[0], OLD)
        self.recover()
        self.assertSettled(OLD)

    def test_history_saved_but_the_answer_was_lost(self):
        self.save(NEW, "new")
        real, lost = self.s3.__call__, []

        def lose(*args):
            answer = real(*args)
            if args[1] == "put-object" and b'"done"' in self.s3.files.get(args[5], {}).get("body", b"") and not lost:
                lost.append(args)
                raise deploy_web.DeployError("timeout")
            return answer

        with patch.object(deploy_web, "aws", lose):
            self.switch(NEW)
        self.assertEqual(len(lost), 1)
        self.assertSettled(NEW)

    def test_history_shows_a_change_by_hand(self):
        self.deploy(OLD, "old")
        deploy_web.show_history("member")
        self.assertNotIn("WARNING", self.screen.getvalue())
        self.s3.write("member/index.html", b"by hand", {"release": OTHER})
        deploy_web.show_history("member")
        self.assertIn("WARNING", self.screen.getvalue())

    def test_ids_never_repeat(self):
        with patch.object(deploy_web, "now", return_value="20260101T000000Z"):
            self.assertEqual(len({deploy_web.make_id() for _ in range(1000)}), 1000)

    # ---------- 파일의 내용 ----------

    def test_damaged_version_is_not_used(self):
        """크기가 같아도 내용이 다르면 잠그기 전에 멈춘다."""
        self.deploy(OLD, "old")
        self.deploy(NEW, "new")
        before = self.history()
        for key in ("member/assets/old.js", f"releases/member/{OLD}/index.html"):
            item = self.s3.files[key]
            for body in (b"x" * len(item["body"]), None):
                if body:
                    self.s3.write(key, body)
                else:
                    del self.s3.files[key]
                with self.subTest(key, body=body), self.stops("missing or different"):
                    deploy_web.rollback("member", OLD)
                self.assertSettled(NEW)
                self.assertEqual(self.history(), before)
            self.s3.files[key] = item

    def test_going_back_to_a_damaged_version_is_not_a_success(self):
        """되돌린 화면이 정상이 아니면 broken으로 남기고, 안내한 대로 파일을 지우고 다시 배포하면 고쳐진다."""
        for damage in (lambda key: self.s3.write(key, b"x"), lambda key: self.s3.files.pop(key)):
            self.setUp()
            self.deploy(OLD, "old")
            self.save(NEW, "new")

            def fail(damage=damage):
                damage("member/assets/old.js")
                self.at_check = lambda: None
                raise AssertionError("wrong")

            self.at_check = fail
            with self.stops(rf"member is {OLD}, but it does not work[^\0]*aws s3 rm s3://bucket/member/assets/old\.js",
                            deploy_web.Broken):  # fmt: skip
                self.switch(NEW)
            self.assertEqual(self.history()[-1], ("deploy", "broken", NEW, OLD))
            self.assertNotIn("locks/member.json", self.s3.files)
            deploy_web.show_history("member")
            self.assertIn("BROKEN: version " + OLD, self.screen.getvalue())
            with self.stops("missing or different"):
                deploy_web.rollback("member", OLD)
            self.s3.files.pop("member/assets/old.js", None)
            self.deploy(OTHER, "old")
            self.assertSettled(OTHER)

    def test_recover_does_not_accept_a_damaged_version(self):
        self.deploy(OLD, "old")
        self.save(NEW, "new")

        def die():
            raise Killed

        for damaged, result, error in [
            (["new"], "failed", "This was checked"),
            (["new", "old"], "broken", "does not work"),
        ]:
            with patch.object(deploy_web, "settle", side_effect=Killed), self.stops("not finished"):
                self.at_check = die
                self.switch(NEW)
            self.at_check = lambda: None
            for name in damaged:
                self.s3.write(f"member/assets/{name}.js", b"x")
            with self.subTest(damaged), self.stops(error):
                deploy_web.recover("member", deploy_web.read_json("bucket", "locks/member.json")["id"])
            self.assertEqual(self.history()[-1], ("deploy", result, NEW, OLD))
            self.s3.write("member/assets/new.js", b"1")

    def test_screen_that_does_not_open_after_going_back(self):
        """S3는 맞지만 주소로 열리지 않으면 정상 복구가 아니다. 고친 뒤 같은 버전을 다시 확인할 수 있다."""
        self.deploy(OLD, "old")
        self.save(NEW, "new")
        self.bad = {OLD, NEW}
        with self.stops(f"member is {OLD}, but it does not work: wrong", deploy_web.Broken):
            self.switch(NEW)
        self.assertEqual(self.history()[-1][1], "broken")
        self.bad = set()
        deploy_web.rollback("member", OLD)
        self.assertEqual(self.assertSettled(OLD), OLD)

    def test_stored_file_is_not_replaced(self):
        self.s3.write("member/assets/new.js", b"2")
        with self.stops("missing or different"):
            self.deploy(NEW, "new")
        self.assertEqual(self.s3.files["member/assets/new.js"]["body"], b"2")
        self.assertFalse([key for key in self.s3.files if key.startswith(("releases/", "locks/", "history/"))])

    def test_same_name_uploaded_at_the_same_time(self):
        """목록을 읽은 뒤에 다른 배포가 같은 이름을 올림. 내용이 같으면 그대로 쓰고, 다르면 멈춘다."""
        for body, stops in ((b"1", False), (b"2", True)):
            self.setUp()

            def other_upload(action, key, body=body):
                if action == "put-object" and key == "member/assets/new.js":
                    self.s3.write(key, body)

            self.s3.before = other_upload
            with self.subTest(body), self.stops("missing or different") if stops else nullcontext():
                self.save(NEW, "new")
            self.assertEqual(self.s3.files["member/assets/new.js"]["body"], body)
            self.assertEqual(f"releases/member/{NEW}/release.json" in self.s3.files, not stops)

    def test_every_write_has_a_new_etag(self):
        """ETag가 다시 나오면 멈췄던 배포의 쓰기가 통과하고, CloudFront도 이전 화면을 계속 줄 수 있다."""
        self.deploy(OLD, "old")
        tags = {self.s3.files["member/index.html"]["ETag"]}
        for _ in range(5):
            etag = self.s3.files["member/index.html"]["ETag"]
            body = self.s3.files["member/index.html"]["body"]
            tags.add(deploy_web.put_index("bucket", "member", body, OLD, etag))
        self.assertEqual(len(tags), 6)
        self.assertEqual(len(deploy_web.STAMP.findall(self.s3.files["member/index.html"]["body"])), 1)
        self.assertSettled(OLD)

    def test_wrong_build_stops(self):
        for number, script in enumerate(['go("/dev")', "go(`/dev/google`)", 'fetch("http://mock")', "jsxDEV()"]):
            with self.subTest(script), self.assertRaisesRegex(deploy_web.DeployError, "development code"):
                deploy_web.inspect(self.make_build(f"dev{number}", script))
        for name, change in [
            ("map", lambda folder: (folder / "assets" / "a.js.map").write_text("")),
            ("lost", lambda folder: (folder / "assets" / "lost.js").unlink()),
            ("empty", lambda folder: (folder / "index.html").unlink()),
        ]:
            folder = self.make_build(name)
            change(folder)
            with self.subTest(name), self.assertRaises(deploy_web.DeployError):
                deploy_web.inspect(folder)

    def test_build_does_not_get_local_settings(self):
        names = {"VITE_USE_MOCK": "true", "NODE_ENV": "development", "AWS_SECRET_ACCESS_KEY": "x", "KEPT": "1"}

        def run(command, **options):
            if "archive" in command:
                with deploy_web.zipfile.ZipFile(self.work / "source.zip", "w"):
                    pass
            if command[0] == "npm":
                self.assertTrue(set(options["env"]) & set(names) == {"KEPT"})
                commands.append(command[1:3])
            return SimpleNamespace(returncode=0)

        for site in ("member", "admin"):
            commands = []
            with patch.dict(deploy_web.os.environ, names), patch.object(deploy_web, "run", run):
                deploy_web.build(site, "a" * 40, self.work)
            self.assertEqual(commands, [["ci", "--ignore-scripts"], ["run", f"build:{site}"]])


class HeartbeatTests(unittest.TestCase):
    def test_beats_until_the_work_ends(self):
        beats, enough = [], threading.Event()

        def put_json(bucket, key, value):
            beats.append((key, value["owner"], value["beat"]))
            if len(beats) == 2:
                raise deploy_web.DeployError("no network")  # 한 번 실패해도 계속한다.
            if len(beats) == 4:
                enough.set()

        job = SimpleNamespace(bucket="bucket", site="member", owner="me")
        with patch.object(deploy_web, "put_json", put_json), patch.object(deploy_web, "BEAT", 0.001):
            with deploy_web.Heartbeat(job):
                self.assertTrue(enough.wait(10))
            count = len(beats)
            time.sleep(0.02)
        self.assertEqual(len(beats), count)
        self.assertEqual({beat[:2] for beat in beats}, {("locks/member-alive.json", "me")})
        self.assertEqual(len(set(beats)), count)


class ScreenTests(unittest.TestCase):
    """화면 확인이 틀린 사이트를 통과시키지 않는지 본다."""

    HTML = b'<script src="/assets/a.js"></script>'

    def setUp(self):
        headers = {**check_web.SCREEN_HEADERS, "Cache-Control": "no-cache", "Content-Type": "text/html"}
        file = {"Cache-Control": "immutable", "Content-Type": "text/javascript"}
        self.answers = {"/": (200, headers, self.HTML), "/assets/a.js": (200, file, b"1")}
        self.enterContext(patch.object(check_web, "send", self.send))

    def send(self, host, path):
        is_file = "." in path or path.startswith(("/assets/", "/api", "/%61pi"))
        status, headers, body = self.answers.get(path) or ((403, {}, b"") if is_file else self.answers["/"])
        return check_web.Answer(SimpleNamespace(status=status, headers=headers, read=lambda: body))

    def test_passes(self):
        check_web.check_screen("app.example.com")

    def test_no_screens_yet(self):
        for answer in ((403, {}, b""), (200, {}, deploy_web.EMPTY_SCREEN.encode())):
            self.answers["/"] = answer
            with self.assertRaises(check_web.NotReady):
                check_web.check_screen("app.example.com")

    def test_problems(self):
        ok, headers, html = self.answers["/"]
        for name, change in {
            "refresh": {"/no-such-page": (403, {}, b"")},
            "missing file is a screen": {"/assets/no-such-file.js": (ok, headers, html)},
            "API is a screen": {"/api": (ok, headers, html)},
            "file is HTML": {"/assets/a.js": (ok, {**headers, "Cache-Control": "immutable"}, html)},
            "file is not kept": {"/assets/a.js": (ok, {"Content-Type": "text/javascript"}, b"1")},
            "index.html is kept": {"/": (ok, {**headers, "Cache-Control": "max-age=60"}, html)},
            **{f"no {key}": {"/": (ok, {**headers, key: ""}, html)} for key in check_web.SCREEN_HEADERS},
        }.items():
            with self.subTest(name), patch.dict(self.answers, change), self.assertRaises(AssertionError):
                check_web.check_screen("app.example.com")

    def open_sites(self, member_files, admin_files):
        """두 사이트가 각자 가진 파일만 여는 상태"""
        files = {HOSTS["member"]: member_files, HOSTS["admin"]: admin_files}

        def send(host, path):
            body = files[host].get(path)
            return check_web.Answer(SimpleNamespace(status=200 if body else 403, headers={}, read=lambda: body or b""))

        return patch.object(check_web, "send", send)

    def make_site(self, release):
        index = f'<meta name="release" content="{release}"><script src="/assets/same.js"></script>'
        return {"/": index.encode(), "/assets/same.js": b"1", check_web.get_release_file(release): release.encode()}

    def test_same_file_on_both_sites_is_fine(self):
        with self.open_sites(self.make_site(OLD), self.make_site(NEW)):
            check_web.check_files_apart(*HOSTS.values())

    def test_files_open_on_the_other_site(self):
        member, admin = self.make_site(OLD), self.make_site(NEW)
        for files in [(member, {**member, **admin}), ({**admin, **member}, admin), (member, member)]:
            with self.subTest(files), self.open_sites(*files), self.assertRaisesRegex(AssertionError, "opens on"):
                check_web.check_files_apart(*HOSTS.values())
        for path in ("/admin/index.html", "/releases/index.html", "/../locks/index.html"):
            with self.subTest(path), self.open_sites({**member, path: b"1"}, admin):
                with self.assertRaisesRegex(AssertionError, "opens on"):
                    check_web.check_files_apart(*HOSTS.values())

    def test_site_shows_the_new_version_as_it_was_built(self):
        site = self.make_site(NEW)
        hashes = {path.lstrip("/") or "index.html": deploy_web.get_hash(body) for path, body in site.items()}
        for name in ("check_screen", "check_bucket"):
            self.enterContext(patch.object(check_web, name))
        self.enterContext(patch.object(deploy_web, "read_json", return_value={"sha256": hashes}))
        sleep = self.enterContext(patch.object(deploy_web.time, "sleep"))
        site["/"] += b'<meta name="publish" content="1">'
        read = self.enterContext(patch.object(deploy_web, "read", return_value=site["/"]))
        with self.open_sites(site, {}):
            deploy_web.check_site("bucket", "member", HOSTS, NEW)
            sleep.assert_not_called()
            for index, message in [(site["/"].replace(b'"1"', b'"2"'), "did not appear"), (b"other", "is not")]:
                read.return_value = index
                with self.assertRaisesRegex(AssertionError, message):
                    deploy_web.check_site("bucket", "member", HOSTS, NEW)
            read.return_value = site["/"]
        with self.open_sites({**site, "/assets/same.js": b"2"}, {}):
            with self.assertRaisesRegex(AssertionError, "changed on the way"):
                deploy_web.check_site("bucket", "member", HOSTS, NEW)


class TemplateTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_screen_addresses(self):
        block = TEMPLATE.split("  ScreenAddress:\n")[1].split("FunctionCode: |\n")[1].split("\n\n")[0]
        screens = ["/", "/my", "/content/reformer-001", "/members/1", "/apis", "/account/deletion-pending"]
        same = ["/index.html", "/favicon.svg", "/assets/a.js", "/assets/none", "/healthz", "/api", "/api/v1/none",
                "/%61pi/v1/none", "/%", "/admin/index.html"]  # fmt: skip
        code = f"""{block}
        const read = (uri) => handler({{ request: {{ uri }} }}).uri;
        console.log(JSON.stringify({json.dumps(screens + same)}.map(read)));"""
        result = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), ["/index.html"] * len(screens) + same)

    def test_only_screens_are_changed(self):
        """새로고침, 캐시, 보안 헤더는 화면에만 붙고, API와 /healthz는 저장하지 않고 그대로 보낸다."""
        self.assertEqual(TEMPLATE.count("!GetAtt ScreenAddress.FunctionARN"), 2)
        server = re.findall(r"PathPattern: (/api/\*|/healthz)\n(.*?)!Ref AWS::NoValue", TEMPLATE, re.DOTALL)
        self.assertEqual([path for path, _ in server], ["/api/*", "/healthz", "/api/*"])
        for path, block in server:
            with self.subTest(path):
                self.assertIn("TargetOriginId: server", block)
                self.assertIn("4135ea2d-6df8-44a3-9df3-4b5a84be39ad", block)  # CachingDisabled
                self.assertIn("216adef6-5c7f-47e4-b989-5492eafa07d3", block)  # AllViewer
                self.assertNotRegex(block, "Screen|ResponseHeadersPolicyId")
        self.assertNotIn("ResponsePagePath", TEMPLATE)

    def test_cache(self):
        """index.html은 저장 시간을 강제로 늘리지 않고, 이름에 해시가 있는 파일만 오래 저장한다."""
        self.assertRegex(TEMPLATE, r"MinTTL: 0\n +DefaultTTL: 0\n")
        for site in ("Member", "Admin"):
            block = TEMPLATE.split(f"  {site}Site:\n")[1].split("CustomErrorResponses")[0]
            screens, files = block.split("DefaultCacheBehavior:")[1].split("- PathPattern: /assets/*")
            files = files.split("- !If")[0]
            self.assertIn("CachePolicyId: !Ref ScreenCache", screens)
            self.assertIn("CachePolicyId: 658327ea-f89d-4fab-a63d-7e88639e58f6", files)  # CachingOptimized
            for part in (screens, files):
                self.assertIn(f"ResponseHeadersPolicyId: !Ref {site}Headers", part)

    def test_security_headers(self):
        """Google 로그인, 영상, 녹음이 막히지 않는 값인지, 관리자 사이트에는 그 예외가 없는지 본다."""
        member, admin = (TEMPLATE.split(f"  {site}Headers:\n")[1].split("\n\n")[0] for site in ("Member", "Admin"))
        for block in (member, admin):
            for text in ("default-src 'self'", "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'",
                         "FrameOption: DENY", "strict-origin-when-cross-origin", "AccessControlMaxAgeSec: 3600",
                         "ContentTypeOptions", "camera=(), geolocation=()"):  # fmt: skip
                self.assertIn(text, block)
            self.assertNotIn("unsafe", block)
        for text in ("form-action 'self' https://accounts.google.com;", "media-src 'self' https: http: blob:;",
                     "upgrade-insecure-requests", "microphone=(self)"):  # fmt: skip
            self.assertIn(text, member)
        self.assertIn("form-action 'self';", admin)
        self.assertIn("microphone=()", admin)
        self.assertNotIn("media-src", admin)

    def test_sites_read_only_their_folder(self):
        folders = re.findall(r'Resource: !Sub "\$\{WebFiles.Arn\}/(.+)"', TEMPLATE)
        self.assertEqual(folders, ["member/*", "admin/*"])


if __name__ == "__main__":
    unittest.main()
