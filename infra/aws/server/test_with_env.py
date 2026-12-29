"""with_env.py의 시험. AWS에는 연결하지 않는다."""

import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import with_env

# SES로 바꾸기 전 버전이 읽던 이름. 그 버전으로 되돌릴 수 있게 서버 권한에 남겨 둔다.
OLD_NAMES = ("EMAIL_HOST", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD")
SECRETS = {"DJANGO_SECRET_KEY": "a=b $\"'# c", "POSTGRES_PASSWORD": "test-only"}


class WithEnvTests(unittest.TestCase):
    def run_main(self, parameters, getpwnam=lambda name: None):
        with (
            patch.object(with_env, "read_parameter_store", return_value=parameters),
            patch.object(with_env.sys, "argv", ["with_env.py", "gunicorn", "--version"]),
            patch.object(with_env.os, "chdir"),
            patch.dict(with_env.os.environ),
            patch.object(with_env.os, "execvpe") as run,
            patch.object(with_env.pwd, "getpwnam", getpwnam),
        ):
            with_env.main()
        return run.call_args.args

    def test_passes_values_unchanged(self):
        program, args, env = self.run_main(SECRETS)
        self.assertEqual((program, args), ("gunicorn", ["gunicorn", "--version"]))
        self.assertEqual(env["DJANGO_SECRET_KEY"], SECRETS["DJANGO_SECRET_KEY"])
        self.assertEqual(env["DJANGO_DEBUG"], "False")

    def test_runs_in_its_own_release(self):
        env = self.run_main(SECRETS)[2]
        self.assertEqual(env["PWD"], str(with_env.RELEASE / "backend"))
        self.assertTrue(env["PATH"].startswith(f"{with_env.RELEASE}/.venv/bin:"))

    def test_parameter_store_wins(self):
        env = self.run_main({**SECRETS, "POSTGRES_HOST": "db.example.com"})[2]
        self.assertEqual(env["POSTGRES_HOST"], "db.example.com")

    def test_stops_without_a_secret(self):
        with self.assertRaisesRegex(SystemExit, "POSTGRES_PASSWORD"):
            self.run_main({"DJANGO_SECRET_KEY": "x"})

    def test_stops_on_a_server_made_by_step_3(self):
        with self.assertRaisesRegex(SystemExit, "too old"):
            self.run_main(SECRETS, getpwnam={}.__getitem__)

    def test_debug_cannot_be_turned_on(self):
        for value in ("True", "true", ""):
            with self.subTest(value=value), self.assertRaisesRegex(SystemExit, "DJANGO_DEBUG"):
                self.run_main({**SECRETS, "DJANGO_DEBUG": value})

    def test_reads_only_allowed_names(self):
        asked = []

        def aws(command, **options):
            names = command[command.index("--names") + 1 :]
            asked.extend(names)
            self.assertLessEqual(len(names), 10)
            found = [names[0], with_env.PARAMETER_PATH + "DJANGO_DEBUG", "/other/PATH"]
            items = [{"Name": name, "Value": "x"} for name in found]
            return SimpleNamespace(returncode=0, stdout=json.dumps({"Parameters": items}))

        with patch.object(with_env.subprocess, "run", aws):
            values = with_env.read_parameter_store()
        self.assertEqual(asked, [with_env.PARAMETER_PATH + name for name in with_env.ALLOWED])
        self.assertLessEqual(set(values), set(with_env.ALLOWED))

    def test_server_role_allows_the_same_names_and_old_ones(self):
        template = Path(with_env.__file__).parent.parent / "02-server.yaml"
        names = re.findall(
            r"parameter/united-pilates/\$\{EnvironmentName\}/app/(\S+)", template.read_text(encoding="utf-8")
        )
        self.assertEqual(sorted(names), sorted((*with_env.ALLOWED, *OLD_NAMES)))
        self.assertFalse(set(OLD_NAMES) & set(with_env.ALLOWED))

    def test_this_server_is_always_dev(self):
        """이메일을 시험용 주소로만 보내게 하는 표시. Parameter Store로 바꿀 수 없다."""
        self.assertNotIn("APP_ENV", with_env.ALLOWED)
        self.assertEqual(self.run_main(SECRETS)[2]["APP_ENV"], "dev")


if __name__ == "__main__":
    unittest.main()
