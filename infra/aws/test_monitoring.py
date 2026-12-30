"""07-monitoring.yaml, 하루 예산(00-budget.yaml), check_resources.py의 시험. AWS에 연결하지 않는다."""

import io
import json
import re
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import check_resources

HERE = Path(__file__).parent
MONITOR = (HERE / "server/monitor.py").read_text("utf-8")


def read(name):
    """주석을 뺀 스택 파일"""
    lines = (HERE / name).read_text("utf-8").splitlines()
    return "\n".join(line for line in lines if not line.strip().startswith("#")) + "\n"


STACK, BUDGET = read("07-monitoring.yaml"), read("00-budget.yaml")
PARTS = dict(re.findall(r"^  (\w+):\n((?:    .*\n|\n)+)", STACK, re.MULTILINE))
ALARMS = {name: text for name, text in PARTS.items() if "Type: AWS::CloudWatch::Alarm\n" in text}


def constant(name):
    return re.search(rf'^{name} = "(.+)"$', MONITOR, re.MULTILINE)[1]


class StackTests(unittest.TestCase):
    def test_every_metric_has_one_alarm(self):
        sent = set(re.findall(r'values\["(\w+)"\]|values = \{"(\w+)"', MONITOR))
        sent = {first or second for first, second in sent}
        own = [text for text in ALARMS.values() if 'Namespace: !Sub "united-pilates/${EnvironmentName}"' in text]
        self.assertEqual(sorted(re.search(r"MetricName: (\w+)", text)[1] for text in own), sorted(sent))
        self.assertEqual((len(sent), len(ALARMS)), (10, 14))  # 늘리면 비용이 달라진다 (README.md)

    def test_only_a_silent_server_is_a_failure(self):
        silent = [name for name, text in ALARMS.items() if "TreatMissingData: breaching" in text]
        self.assertEqual(silent, ["ServerDown"])
        # 나머지는 값이 없으면 상태를 그대로 둔다. notBreaching이면 확인하지 못했을 때 복구됐다는 메일이 온다.
        self.assertEqual(STACK.count("TreatMissingData: ignore"), len(ALARMS) - 1)
        for name, text in ALARMS.items():
            with self.subTest(name=name):
                self.assertIn("AlarmActions: [!Ref Alerts]", text)
                self.assertIn("OKActions: [!Ref Alerts]", text)

    def test_server_can_only_send(self):
        access = PARTS["ServerAccess"]
        self.assertEqual(re.findall(r"Action: (.+)", access), ["cloudwatch:PutMetricData", "logs:PutLogEvents"])
        self.assertIn('StringEquals: { "cloudwatch:namespace": !Sub "united-pilates/${EnvironmentName}" }', access)
        self.assertIn(":log-group:${ServerLogs}:log-stream:${ServerLogStream}", access)
        self.assertEqual(access.count('Resource: "*"'), 1)  # PutMetricData만

    def test_names_match_the_server(self):
        self.assertEqual(constant("NAMESPACE"), "united-pilates/dev")
        self.assertIn("LogGroupName: !Sub /united-pilates/${EnvironmentName}/server\n", PARTS["ServerLogs"])
        self.assertEqual(constant("LOG_GROUP"), "/united-pilates/dev/server")
        self.assertIn(f"LogStreamName: {constant('LOG_STREAM')}\n", PARTS["ServerLogStream"])

    def test_dev_only_and_no_address_in_the_repository(self):
        self.assertIn("RetentionInDays: 14", PARTS["ServerLogs"])
        for template in [STACK, BUDGET]:
            self.assertIn("AllowedValues: [dev]", template)
            self.assertEqual(re.findall(r"[\w.+-]+@[\w-]+\.\w+", template), [])

    def test_daily_budget(self):
        daily = BUDGET[BUDGET.index("  DailyBudget:") :]
        self.assertIn("TimeUnit: DAILY", daily)
        self.assertIn("IncludeCredit: false", daily)
        self.assertNotIn("FORECASTED", daily)  # 하루 예산에는 쓸 수 없다.
        self.assertRegex(BUDGET, r"DailyLimitUsd:\n(    .*\n)*    Default: 4\n")


class CheckResourcesTests(unittest.TestCase):
    answers = {
        "describe-nat-gateways": {"NatGateways": [{"NatGatewayId": "nat-1", "State": "available"}]},
        "describe-instances": {"Reservations": []},
        "describe-addresses": {"Addresses": [{"AllocationId": "ip-1"}, {"AllocationId": "ip-2", "AssociationId": "x"}]},
        "describe-volumes": {"Volumes": [{"VolumeId": "vol-1", "Size": 20}]},
        "list-exports": {"Exports": [{"Name": "united-pilates-dev-database", "Value": "current"}]},
        "describe-db-instances": {"DBInstances": [{"DBInstanceIdentifier": "current"}, {"DBInstanceIdentifier": "db-old"}]},
        "describe-db-snapshots": {"DBSnapshots": [{"DBSnapshotIdentifier": "snap-1", "SnapshotCreateTime": "2026-12-01T0"}]},
        "describe-log-groups": {"logGroups": [{"logGroupName": "kept"}, {"logGroupName": "x", "retentionInDays": 14}]},
    }

    def run_main(self, fail=""):
        self.asked = []

        def aws(command, **options):
            self.asked.append(command[2])
            return SimpleNamespace(returncode=int(command[2] == fail), stdout=json.dumps(self.answers[command[2]]))

        out = io.StringIO()
        with patch.object(subprocess, "run", aws), redirect_stdout(out), self.assertRaises(SystemExit) as end:
            check_resources.main()
        return out.getvalue(), end.exception.code

    def test_finds_what_is_left(self):
        out, code = self.run_main()
        for name in ["nat-1 (no server is running)", "ip-1", "vol-1 (20 GB)", "db-old", "snap-1 (2026-12-01)", "kept"]:
            self.assertIn(f"  {name}\n", out)
        for name in ["ip-2", "  current", "  x\n"]:
            self.assertNotIn(name, out)
        self.assertFalse(code)

    def test_only_reads(self):
        self.run_main()
        self.assertEqual([name for name in self.asked if not name.startswith(("describe-", "list-"))], [])

    def test_failure_is_not_shown_as_none(self):
        out, code = self.run_main(fail="describe-volumes")
        self.assertIn("Unattached disks: NOT CHECKED", out)
        self.assertIn("db-old", out)
        self.assertTrue(code)


if __name__ == "__main__":
    unittest.main()
