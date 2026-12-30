"""monitor.py의 시험. AWS, systemd, Django에는 연결하지 않는다."""

import io
import json
import re
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import monitor

NOW = 1_800_000_000.0
LOG_TEXTS = Path(__file__).resolve().parents[3] / "backend/config/logs.py"
NO_TEXTS = re.compile("x")
REAL_READ_JOURNAL = monitor.read_journal
SITES = {"ALLOWED_HOSTS": "app.test,other.test", "ADMIN_HOSTS": "admin.test", "SITES_READY": "true"}


def access(path, status, method="GET"):
    return f"[30/Dec/2026:00:13:03 +0000] {method} {path} {status} 12ms"


class FakeAws:
    """AWS CLI. fail에 적은 동작은 그 까닭으로 실패한다."""

    def __init__(self, sites=None, fail=()):
        self.sites, self.fail, self.metrics, self.batches = sites or {}, dict(fail), [], []
        self.rejected = {}

    def __call__(self, service, action, *words):
        if action in self.fail:
            raise RuntimeError(f"aws {service} {action}: {self.fail[action]}")
        if action == "get-parameters":
            found = [{"Name": monitor.PARAMETER_PATH + name, "Value": value} for name, value in self.sites.items()]
            return json.dumps({"Parameters": found})
        if action == "put-metric-data":
            data = json.loads(words[words.index("--metric-data") + 1])
            self.metrics.append({item["MetricName"]: item["Value"] for item in data})
        if action == "put-log-events":
            path = words[words.index("--log-events") + 1][len("file://") :]
            self.batches.append(json.loads(Path(path).read_text("utf-8")))
            return json.dumps({"nextSequenceToken": "x", **({"rejectedLogEventsInfo": self.rejected} if self.rejected else {})})
        return "{}"


class MonitorTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state, self.deploys = Path(folder.name) / "state.json", Path(folder.name) / "deploys.log"
        self.deploys.write_text("2026-12-30T00:00:00Z deployed    abc dev\n", "utf-8")
        self.journal = []  # (서비스, 내용)
        self.pages = {"/healthz": (200, b"ok")}
        self.up = {"status": True, "code": 1, "overdue": "0\n", "cleanup": "ActiveState=inactive\nResult=success\n"}
        self.aws = FakeAws(SITES)
        self.pages.update({f"https://{host}/": (200, b"") for host in ("app.test", "admin.test")})
        self.pages["https://app.test/api/v1/auth/csrf"] = (204, b"")
        self.pages["/api/v1/consents/current?language=en"] = (200, b"{}")
        for name, value in {
            "STATE": self.state,
            "DEPLOYS": self.deploys,
            "LOG_TEXTS": LOG_TEXTS,
            "fetch": lambda url, host=None: self.pages.get(url.replace(monitor.SERVER, ""), (None, b"")),
            "run": self.fake_run,
            "aws": lambda *words: self.aws(*words),
            "read_journal": self.read_journal,
        }.items():
            patcher = patch.object(monitor, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, command, timeout):
        if command[0].endswith("up-deploy") and not self.up["status"]:
            raise monitor.CommandFailed("up-deploy --status: exit code 1", self.up["code"])
        if command[0].endswith("up-manage"):
            if self.up["overdue"] is None:
                raise RuntimeError("up-manage clear_recordings --count-overdue: exit code 1")
            return self.up["overdue"]
        return self.up["cleanup"]

    def read_journal(self, cursor, since, units=monitor.UNITS):
        start = int(cursor) + 1 if cursor else 0
        for number, (unit, text) in enumerate(self.journal[start:], start):
            if unit in units:
                yield str(number), NOW + number, unit, text

    def main(self, at=NOW):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(monitor.time, "time", return_value=at), redirect_stdout(out), redirect_stderr(err):
            monitor.main()
        return out.getvalue(), err.getvalue()

    def sent(self):
        return self.aws.metrics[-1]


class CheckTests(MonitorTestCase):
    def test_all_good(self):
        self.main()
        self.main(NOW + 300)
        good = {"ServerOk": 1, "DatabaseOk": 1, "SiteOk": 1, "DeployOk": 1, "ServerErrors": 0, "OverdueRecordings": 0}
        good["MonitorFailures"] = 0
        self.assertEqual({name: self.sent()[name] for name in good}, good)
        self.assertEqual(len(self.sent()), 10)  # 무료 지표는 10개까지다.

    def test_server_down_is_one_alert(self):
        """DB와 접속 주소까지 실패로 보내면 같은 장애로 메일이 세 통 온다."""
        self.pages.clear()
        self.main()
        self.assertEqual(self.sent()["ServerOk"], 0)
        self.assertNotIn("DatabaseOk", self.sent())
        self.assertNotIn("SiteOk", self.sent())

    def test_database(self):
        for answer, ok in [
            ((200, b"{}"), 1),
            ((503, b'{"message": "Consent text is missing."}'), 1),
            ((503, b"{}"), 0),
            ((500, b""), 0),
            ((None, b""), 0),
        ]:
            with self.subTest(answer=answer):
                self.state.unlink(missing_ok=True)
                self.pages["/api/v1/consents/current?language=en"] = answer
                self.main()
                self.assertEqual(self.sent()["DatabaseOk"], ok)

    def test_consents_that_disappear_are_a_failure(self):
        """등록하기 전에 없는 것은 정상이지만, 한 번 있던 약관이 사라지면 회원이 로그인할 수 없다."""
        path = "/api/v1/consents/current?language=en"
        missing = (503, b"Consent text is missing.")
        for answer, ok, errors in [(missing, 1, 0), ((200, b"{}"), 1, 0), (missing, 0, 1), ((200, b"{}"), 1, 1)]:
            self.pages[path] = answer
            self.journal.append((monitor.WEB_UNIT, access("/api/v1/consents/current", 503)))
            self.main()
            self.assertEqual((self.sent()["DatabaseOk"], self.sent()["ServerErrors"]), (ok, errors))

    def test_sites(self):
        for url in ["https://app.test/", "https://admin.test/", "https://app.test/api/v1/auth/csrf"]:
            with self.subTest(url=url), patch.dict(self.pages, {url: (502, b"")}):
                self.main()
                self.assertEqual((self.sent()["SiteOk"], self.sent()["DatabaseOk"]), (0, 1))
        self.aws.sites = {"SITES_READY": "true"}  # 주소가 사라졌다.
        self.main()
        self.assertEqual(self.sent()["SiteOk"], 0)

    def test_nothing_is_sent_before_cloudfront(self):
        self.aws.sites = {}
        self.main()
        self.main()
        self.assertNotIn("SiteOk", self.sent())
        self.assertNotIn("DatabaseOk", self.sent())
        self.assertEqual(self.sent()["MonitorFailures"], 0)  # 만들기 전은 실패가 아니다.

    def test_settings_that_disappear_are_a_failure(self):
        """만들기 전으로 보면 DB와 사이트의 확인이 조용히 멈춘다."""
        self.main()
        for sites in [{}, {"ALLOWED_HOSTS": "app.test"}]:
            self.aws.sites = sites
            self.main()
            self.assertEqual(self.sent()["MonitorFailures"], 1)
        self.aws.sites = SITES
        self.main()
        self.assertEqual((self.sent()["MonitorFailures"], self.sent()["SiteOk"]), (0, 1))

    def test_deploy(self):
        for last, status, ok in [
            ("deployed", True, 1),
            ("rolled-back", True, 1),
            ("deployed", False, 0),
            ("restored", True, 0),  # 자동으로 복구됐지만 새 버전은 배포되지 않았다.
            ("failed", True, 0),
            ("interrupted", True, 0),
            ("blocked", False, 0),
        ]:
            with self.subTest(last=last, status=status):
                self.deploys.write_text(f"2026-12-30T00:00:00Z {last:<11} abc dev\n", "utf-8")
                self.up["status"] = status
                self.main()
                self.assertEqual(self.sent()["DeployOk"], ok)

    def test_deploy_that_could_not_be_checked_is_not_a_failed_deploy(self):
        self.up.update(status=False, code=None)  # 시간이 지났거나 명령이 없음
        self.main()
        self.assertNotIn("DeployOk", self.sent())
        self.assertEqual(self.sent()["MonitorFailures"], 1)

    def test_clock_that_went_back_does_not_hide_the_cleanup(self):
        self.main(NOW + 90 * 24 * 3600)
        self.main()
        self.main(NOW + 3000)
        self.assertEqual(self.sent()["CleanupAgeMinutes"], 50)

    def test_cleanup_age(self):
        def show(active, result, minutes_ago=None):
            ended = 0 if minutes_ago is None else (time.clock_gettime(time.CLOCK_MONOTONIC) - minutes_ago * 60) * 1e6
            self.up["cleanup"] = f"ActiveState={active}\nResult={result}\nInactiveEnterTimestampMonotonic={int(ended)}\n"

        def age(after_minutes):
            self.main(NOW + after_minutes * 60)
            return self.sent()["CleanupAgeMinutes"]

        with patch.object(monitor.time, "clock_gettime", return_value=1_000_000.0):
            show("inactive", "success")  # 아직 한 번도 실행하지 않았다.
            self.assertEqual((age(0), age(20)), (0, 20))
            show("inactive", "success", 3)
            self.assertEqual(age(25), 3)
            show("failed", "exit-code", 0)  # 실패한 시각은 성공으로 세지 않는다.
            self.assertEqual(age(70), 48)
            show("activating", "success", 0)  # 실행하는 중에는 결과가 아직 없다.
            self.assertEqual(age(75), 53)
            show("inactive", "success")  # 재부팅하면 systemd의 기록이 사라진다.
            self.assertEqual(age(80), 58)

    def test_overdue_is_counted_once_an_hour(self):
        self.up["overdue"] = "2\n"
        self.main()
        self.assertNotIn("OverdueRecordings", self.sent())
        self.up["overdue"] = "5\n"
        self.main(NOW + 300)
        self.assertEqual(self.sent()["OverdueRecordings"], 2)
        self.up["overdue"] = None
        self.main(NOW + 3600)
        self.main(NOW + 3900)
        self.assertNotIn("OverdueRecordings", self.sent())  # 예전 값을 계속 보내지 않는다.
        self.assertEqual(self.sent()["MonitorFailures"], 1)
        self.up["overdue"] = "0\n"  # 고치면 한 시간을 기다리지 않고 바로 다시 센다.
        self.main(NOW + 4200)
        self.main(NOW + 4500)
        self.assertEqual((self.sent()["OverdueRecordings"], self.sent()["MonitorFailures"]), (0, 0))

    def test_one_broken_check_does_not_stop_the_rest(self):
        """실패한 확인만 빠지고 나머지와 로그는 그대로 간다. 고쳐지면 실패가 0이 되어 알람이 풀린다."""
        self.main()
        self.main()
        everything = set(self.sent())
        for name, lost in {
            "check_server": {"ServerOk", "DatabaseOk", "SiteOk"},
            "read_sites": {"DatabaseOk", "SiteOk"},
            "check_database": {"DatabaseOk"},
            "check_sites": {"SiteOk"},
            "check_deploy": {"DeployOk"},
            "check_cleanup": {"CleanupAgeMinutes"},
            "count_server_errors": {"ServerErrors"},
            "measure_memory": {"MemoryPercent"},
            "measure_disk": {"DiskPercent"},
        }.items():
            with self.subTest(name=name):
                self.journal.append((monitor.WEB_UNIT, access("/healthz", 200)))
                before = len(self.aws.batches)
                with patch.object(monitor, name, side_effect=ValueError("SECRET")):
                    out, err = self.main()
                self.assertIn("ValueError", err)
                self.assertNotIn("SECRET", out + err)
                self.assertEqual(everything - set(self.sent()), lost)
                self.assertEqual(self.sent()["MonitorFailures"], 1)
                self.assertEqual(len(self.aws.batches), before + 1)
                self.main()
                self.assertEqual((set(self.sent()), self.sent()["MonitorFailures"]), (everything, 0))


class MonitorFailureTests(MonitorTestCase):
    """서버는 정상인데 모니터링만 실패하는 상황"""

    def failures(self):
        self.main()
        self.assertEqual(self.sent()["ServerOk"], 1)
        return self.sent()["MonitorFailures"]

    def test_log_upload(self):
        self.journal.append((monitor.WEB_UNIT, access("/healthz", 200)))
        self.aws.fail = {"put-log-events": "AccessDenied"}
        self.assertEqual([self.failures() for _ in range(3)], [0, 1, 1])  # 지표를 먼저 보내므로 다음 번에 센다.
        self.aws.fail = {}
        self.assertEqual([self.failures() for _ in range(2)], [1, 0])

    def test_answer_that_cannot_be_read(self):
        self.journal.append((monitor.WEB_UNIT, access("/healthz", 200)))
        with patch.object(monitor, "put_logs", side_effect=ValueError):
            self.main()
        self.assertEqual(self.failures(), 1)

    def test_state_that_cannot_be_saved(self):
        """저장하지 못하면 정리의 경과 시간이 늘 0이고 로그도 되풀이된다. 그 번의 지표에서 바로 드러나야 한다."""
        with patch.object(monitor, "save_state", side_effect=OSError):
            self.assertGreaterEqual(self.failures(), 1)
            self.assertGreaterEqual(self.failures(), 1)
        self.assertEqual(self.failures(), 0)

    def test_broken_state(self):
        for text in ["", "{", "[]"]:
            self.state.write_text(text, "utf-8")
            self.assertEqual([self.failures(), self.failures()], [1, 0])

    def test_run_that_was_killed(self):
        """시간이나 메모리 한도로 꺼지면 스스로 실패를 적을 수 없다."""
        with patch.object(monitor, "send_logs", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.main()
        self.assertEqual([self.failures(), self.failures()], [1, 0])


class ServerErrorTests(MonitorTestCase):
    def count(self, *lines):
        return sum(monitor.is_server_error(line) for line in lines)

    def test_503_is_expected_only_with_a_reason(self):
        for path in ["contents", "contents/reformer-001", "admin/contents", "chat", "consents/current", "me/dashboard"]:
            with self.subTest(path=path):
                line = access(f"/api/v1/{path}", 503)
                self.assertEqual(self.count(line), 1)  # 주소만으로는 빼지 않는다.
                self.assertEqual(self.count(line + " (not set up)"), 0)
                self.assertEqual(self.count(access(f"/api/v1/{path}", 500) + " (not set up)"), 1)
        self.assertFalse(monitor.is_server_error(access("/api/v1/consents/current", 503), consents_missing=True))
        self.assertTrue(monitor.is_server_error(access("/api/v1/consents/current", 500), consents_missing=True))
        self.assertTrue(monitor.is_server_error(access("/api/v1/auth/login", 503), consents_missing=True))

    def test_other_errors_count(self):
        self.assertEqual(self.count(access("/healthz", 200), access("/api/v1/auth/session", 404)), 0)
        crash = "[2026-12-30 00:00:00 +0000] [12] [CRITICAL] WORKER TIMEOUT (pid:15)"
        killed = "[2026-12-30 00:00:00 +0000] [12] [ERROR] Worker (pid:15) was sent SIGKILL! Perhaps out of memory?"
        self.assertEqual(self.count(crash, killed, "[2026-12-30 00:00:00 +0000] [12] [INFO] Booting worker"), 2)

    def test_error_is_counted_once_and_not_lost(self):
        self.journal.append((monitor.WEB_UNIT, access("/api/v1/me/dashboard", 500)))
        self.aws.fail = {"put-metric-data": "AccessDenied"}
        self.main()
        self.aws.fail = {}
        self.main(NOW + 300)
        self.assertEqual(self.sent()["ServerErrors"], 1)  # 보내지 못한 오류는 다음에 다시 센다.
        self.main(NOW + 600)
        self.assertEqual(self.sent()["ServerErrors"], 0)


class LogTests(MonitorTestCase):
    def lines(self):
        return [event["message"].split(" ", 2)[2] for batch in self.aws.batches for event in batch]

    def test_continues_after_failure_and_restart(self):
        first, second, third = (access("/healthz", status) for status in (200, 500, 503))
        self.journal += [(monitor.WEB_UNIT, first), (monitor.CLEANUP_UNIT, second)]
        self.aws.fail = {"put-log-events": "ServiceUnavailable"}
        self.assertIn("Logs failed: aws logs put-log-events: ServiceUnavailable", self.main()[1])
        self.assertEqual(self.sent()["ServerOk"], 1)  # 로그를 보내지 못해도 지표는 간다.
        self.aws.fail = {}
        self.main()
        self.journal.append((monitor.WEB_UNIT, third))
        self.main()
        self.main()
        self.assertEqual(self.lines(), [first, second, third])

    def test_line_sent_twice_is_identical(self):
        """AWS가 받았지만 답이 오기 전에 꺼지면 다시 보낸다. 시각과 내용이 같아야 한 줄로 합쳐 볼 수 있다."""
        self.journal += [(monitor.WEB_UNIT, "same"), (monitor.WEB_UNIT, "same")]
        with patch.object(monitor, "save_state", side_effect=OSError):
            self.main()
        self.main()
        first, second = self.aws.batches
        self.assertEqual(first, second)
        self.assertNotEqual(first[0]["message"], first[1]["message"])  # 원래 두 줄이던 것은 두 줄로 남는다.

    def test_batch_limits(self):
        def batch(entries):
            entries = ((str(number), at, monitor.WEB_UNIT, text) for number, (at, text) in enumerate(entries))
            events, cursor = monitor.make_batch(entries, NOW, NO_TEXTS)[:2]
            size = sum(len(event[2].encode()) + 26 for event in events)
            self.assertLess(size, 1_048_576)
            self.assertEqual(events, sorted(events))
            return len(events), cursor

        self.assertEqual(batch([(NOW, "x")] * 6000), (5000, "4999"))
        with patch.object(monitor, "BATCH_BYTES", 1000):
            count, cursor = batch([(NOW, "x")] * 300)
        self.assertEqual((str(count - 1), count), (cursor, 16))
        self.assertEqual(batch([(NOW - 80_000, "x"), (NOW - 90_000, "x"), (NOW, "x")]), (3, "2"))
        self.assertEqual(batch([(NOW - 86_400, "x"), (NOW, "x")]), (1, "0"))
        self.assertEqual(batch([(NOW - 14 * 86_400, "x")]), (0, "0"))  # 받아 주지 않는 로그는 건너뛴다.
        self.assertEqual(batch([]), (0, None))

    def refuse(self, **info):
        """줄 네 개를 보내고 AWS가 일부를 거절했을 때. 다음에 보내는 줄의 번호를 돌려준다."""
        self.journal[:] = [(monitor.WEB_UNIT, access("/healthz", status)) for status in (201, 202, 203, 204)]
        self.state.unlink(missing_ok=True)
        self.aws.batches.clear()
        self.aws.rejected = info
        error = self.main()[1]
        self.aws.rejected = {}
        self.main()
        self.assertEqual(self.sent()["MonitorFailures"], 1)
        self.main()
        self.assertEqual(self.sent()["MonitorFailures"], 0)
        return error, [event["message"].split()[-2] for batch in self.aws.batches[1:] for event in batch]

    def test_part_of_the_batch_is_refused(self):
        """명령은 성공해도 답에 거절된 줄이 있을 수 있다."""
        self.assertEqual(self.refuse(tooNewLogEventStartIndex=2), ("Logs failed: CloudWatch refused 2 new lines\n", ["203", "204"]))
        self.assertEqual(self.refuse(tooNewLogEventStartIndex=0)[1], ["201", "202", "203", "204"])
        # 너무 오래된 줄은 다시 보내도 받지 않는다. 뒤의 로그가 막히지 않게 넘어가되 알린다.
        self.assertEqual(self.refuse(tooOldLogEventEndIndex=1), ("Logs failed: CloudWatch refused 1 old lines\n", []))
        self.assertEqual(self.refuse(expiredLogEventEndIndex=3)[0], "Logs failed: CloudWatch refused 3 old lines\n")
        self.assertEqual(self.refuse(tooOldLogEventEndIndex=1, tooNewLogEventStartIndex=3)[1], ["204"])

    def test_refused_line_that_was_read_first(self):
        """시각 순서와 읽은 순서가 다르면, 가장 먼저 읽은 거절된 줄부터 다시 보낸다."""
        entries = [("a", NOW - 9, "u", "x"), ("b", NOW, "u", "x"), ("c", NOW - 5, "u", "x")]
        events, _, _ = monitor.make_batch(iter(entries), NOW, NO_TEXTS)
        self.assertEqual([event[3] for event in events], [None, "b", "a"])
        state = {}
        with patch.object(monitor, "read_journal", lambda *args: iter(entries)), self.assertRaises(RuntimeError):
            self.aws.rejected = {"tooNewLogEventStartIndex": 1}
            monitor.send_logs(state, NOW)
        self.assertEqual(state, {"logs_cursor": "a"})

    def test_long_lines_are_read(self):
        """--all이 없으면 journalctl이 4KB가 넘는 줄을 빈 값으로 준다."""
        with patch.object(monitor.subprocess, "Popen", side_effect=OSError) as start, self.assertRaises(OSError):
            list(REAL_READ_JOURNAL(None, NOW, [monitor.WEB_UNIT]))
        self.assertIn("--all", start.call_args.args[0])

    def test_old_and_future_lines(self):
        entries = [("a", NOW - 14 * 86_400, "u", "x"), ("b", NOW + 9 * 86_400, "u", "x")]
        events, cursor, old = monitor.make_batch(iter(entries), NOW, NO_TEXTS)
        self.assertEqual(([event[0] for event in events], cursor, old), ([int(NOW * 1000)], "b", 1))

    def test_unreadable_message_does_not_block_the_rest(self):
        self.assertEqual(monitor.read_text([236, 160, 149]), "정")
        for value in [None, ["a", "b"], [999], 3]:
            self.assertEqual(monitor.read_text(value), "")

    def test_without_the_stack_it_only_says_so(self):
        """07-monitoring.yaml을 만들기 전이거나 권한이 없을 때"""
        self.journal.append((monitor.WEB_UNIT, "x"))
        self.aws.fail = {name: "AccessDenied" for name in ["put-metric-data", "put-log-events", "get-parameters"]}
        self.assertEqual(self.main()[1].count("AccessDenied"), 3)


class PrivacyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(monitor, "LOG_TEXTS", LOG_TEXTS):
            cls.texts = monitor.read_log_texts()

    def clean(self, text):
        return monitor.clean(text, self.texts)

    def test_access_line(self):
        for path, expected in [
            ("/healthz", "/healthz"),
            ("/api/v1/me/dashboard", "/api/v1/me/dashboard"),
            ("/api/v1/admin/members/42", "/api/v1/admin/members/<id>"),
            ("/api/v1/practice/attempts/6f1c0f0e-0d3c-4c53-9a56-7e0f3a1b2c3d/retry", "/api/v1/practice/attempts/<id>/retry"),
            ("/api/v1/contents/kim-yuna", "/api/v1/contents/<id>"),
            ("/api/v1/kimyuna", "/api/v1/<id>"),
            ("/kim%40example.com/x", "/<id>/<id>"),
        ]:
            for status in [200, 301, 400, 404, 503]:
                with self.subTest(path=path, status=status):
                    self.assertEqual(self.clean(access(path, status)), access(expected, status))
        self.assertIn(" <hidden> ", self.clean(access("/", 200, "KIMYUNA")))
        self.assertTrue(self.clean(access("/api/v1/chat", 503) + " (not set up)").endswith(" (not set up)"))

    def test_only_known_lines_are_sent(self):
        """새로운 모양의 비밀 값도 막히도록, 모르는 줄은 내용을 찾지 않고 통째로 숨긴다."""
        for text in [
            "password=hunter2",
            "POSTGRES_PASSWORD: abc",
            "Set-Cookie: sessionid=abc; HttpOnly",
            "Authorization: Bearer abc",
            "token abc",
            "kim@example.com",
            "Kim Yuna",
            "client 203.0.113.9",
            "psycopg.OperationalError: password authentication failed for user kim",
            "DETAIL:  Key (email)=(kim) already exists.",
            "    raise ValueError('kim')",
            '  File "/home/kim/secret.py", line 3, in get',
            "[2026-12-30 00:00:00 +0000] [7] [WARNING] Invalid request from ip=203.0.113.9: kim",
            "[2026-12-30 00:00:00 +0000] [7] [ERROR] Error handling request GET /x?code=kim",
            "[2026-12-30 00:00:00 +0000] [7] [INFO] kim",
            access("/healthz", 200) + " kim",
            "ServerOk=1 token=abc",
            "Logs failed: kim",
            "Started kim.service - kim.",
            "정리할 녹음 2개, 연결되지 않은 임시 파일 0개 kim",
            "정리하지 못함: 김유나",
            "Going back to kim.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.clean(text), monitor.HIDDEN)

    def test_django_line_keeps_only_allowed_texts(self):
        start = "[2026-12-30 00:13:03,123] ERROR practice.recordings /opt/united-pilates/current/backend/practice/s3.py:69 "
        for text in ["Recording storage failed: ClientError", "Google login refused: GOOGLE_* settings are missing.", "(hidden)"]:
            self.assertEqual(self.clean(start + text), start + text)
        for text in ["Recording storage failed: temp/kim.wav", "password is abc", "Recording storage failed: ClientError kim"]:
            self.assertEqual(self.clean(start + text), start + monitor.HIDDEN)
        request = start.replace("practice.recordings", "django.request")
        self.assertEqual(self.clean(request + "GET /api/v1/admin/members/<int:user_id> 500"), request + "GET /api/v1/admin/members/<id> 500")
        self.assertEqual(self.clean(start + "GET /api/v1/me/dashboard 500"), start + monitor.HIDDEN)
        with patch.object(monitor, "LOG_TEXTS", Path("/nowhere")):  # 목록을 읽지 못하면 모두 숨긴다.
            self.assertEqual(monitor.clean(start + "Recording storage failed: ClientError", monitor.read_log_texts()), start + monitor.HIDDEN)

    def test_useful_lines_stay(self):
        for text in [
            "[2026-12-30 00:13:03 +0000] [71] [CRITICAL] WORKER TIMEOUT (pid:99)",
            "[2026-12-30 00:13:03 +0000] [71] [WARNING] Invalid request",
            "united-pilates-cleanup.service: Main process exited, code=exited, status=1/FAILURE",
            "united-pilates-cleanup.service: Failed with result 'exit-code'.",
            "Traceback (most recent call last):",
            "django.db.utils.OperationalError",
            "django.core.exceptions.DisallowedHost",
            "2026-12-30T00:13:03Z Automatic recovery failed. The server may be down.",
            "정리할 녹음 2개, 연결되지 않은 임시 파일 0개",
            "정리하지 못함: StorageUnavailable",
            "CommandError: 3개를 정리하지 못했습니다. 다시 실행하면 이어서 합니다.",
            "ServerOk=1 MemoryPercent=6.5 MonitorFailures=0",
            "Logs failed: aws logs put-log-events: AccessDenied",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.clean(text), text)
        line = f'  File "/opt/united-pilates/releases/{"ab12" * 10}/backend/config/urls.py", line 3, in get'
        self.assertEqual(self.clean(line), '  File "ab12ab12/backend/config/urls.py", line 3, in get')


class ToolTests(unittest.TestCase):
    def test_command_errors_show_only_the_kind(self):
        script = "echo 'An error occurred (AccessDenied) when calling X: arn:aws:iam::123456789012:role' >&2; exit 254"
        with self.assertRaises(RuntimeError) as caught:
            monitor.run(["/bin/sh", "-e", "-u", "-c", script], 5)
        self.assertEqual(str(caught.exception), "sh -e -u: AccessDenied")
        with self.assertRaisesRegex(RuntimeError, "TimeoutExpired"):
            monitor.run(["/bin/sleep", "5"], 0.1)

    def test_runs_on_the_python_of_the_server(self):
        """Amazon Linux 2023의 Python 3.9. 저장소의 다른 파일도 부르지 않는다."""
        import ast

        text = Path(monitor.__file__).read_text("utf-8")
        ast.parse(text, feature_version=(3, 9))
        self.assertNotRegex(text, r"(?m)^(import|from) (check|with_env|django|boto)")


if __name__ == "__main__":
    unittest.main()
