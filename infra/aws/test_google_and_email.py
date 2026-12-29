"""Google 콜백 주소(04-web.yaml)와 SES(06-email.yaml)의 시험. AWS에 연결하지 않는다."""

import re
import unittest
from pathlib import Path

HERE = Path(__file__).parent


def read(name):
    """주석을 뺀 스택 파일"""
    lines = (HERE / name).read_text("utf-8").splitlines()
    return "\n".join(line for line in lines if not line.strip().startswith("#")) + "\n"


def part(template, name):
    """Resources 아래의 name 하나"""
    return re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", template, re.MULTILINE)[1]


WEB, EMAIL = read("04-web.yaml"), read("06-email.yaml")
ALL = "".join(read(path.name) for path in HERE.glob("0*.yaml"))


class GoogleTests(unittest.TestCase):
    def test_callback_is_on_the_member_site(self):
        checks = (HERE.parents[1] / "backend/accounts/checks.py").read_text("utf-8")
        path = re.search(r'^CALLBACK_PATH = "(.+)"$', checks, re.MULTILINE)[1]
        self.assertIn(f'Value: !Sub "https://${{MemberSite.DomainName}}{path}"', part(WEB, "GoogleCallback"))

    def test_no_stack_makes_or_shows_a_secret(self):
        """CloudFormation은 SecureString을 만들 수 없다. 비밀 값은 사람이 Parameter Store에 직접 넣는다."""
        made = set(re.findall(r'Name: !Sub "/united-pilates/\$\{EnvironmentName\}/app/(\w+)"', ALL))
        self.assertIn("EMAIL_SENDER", made)
        self.assertFalse(
            made
            & {
                "GOOGLE_CLIENT_ID",
                "GOOGLE_CLIENT_SECRET",
                "GOOGLE_ALLOWED_ACCOUNTS",
                "DJANGO_SECRET_KEY",
                "OTP_ENCRYPTION_KEYS",
            }
        )


class EmailTests(unittest.TestCase):
    def test_server_can_only_send_from_one_address_to_the_list(self):
        access = part(EMAIL, "ServerAccess")
        self.assertEqual(re.findall(r"ses:[A-Z*]\w*(?=\n)", access), ["ses:SendEmail"])
        self.assertEqual(access.count("Effect: Allow"), 1)
        self.assertNotIn('Resource: "*"', access)
        self.assertIn('StringEquals: { "ses:FromAddress": !Ref FromAddress }', access)
        self.assertIn('ForAllValues:StringEqualsIgnoreCase: { "ses:Recipients": !Ref TestRecipients }', access)
        self.assertIn('"Null": { "ses:Recipients": "false" }', access)

    def test_server_and_iam_use_the_same_list(self):
        self.assertIn('Value: !Join [",", !Ref TestRecipients]', part(EMAIL, "AllowedRecipients"))
        self.assertIn("Value: !Ref FromAddress", part(EMAIL, "EmailFrom"))

    def test_dev_only_and_no_address_in_the_repository(self):
        self.assertIn("AllowedValues: [dev]", EMAIL)
        self.assertEqual(re.findall(r"[\w.+-]+@[\w-]+\.\w+", EMAIL), [])

    def test_email_does_not_need_another_port(self):
        self.assertNotIn("587", part(read("01-network.yaml"), "AppSecurityGroup"))


if __name__ == "__main__":
    unittest.main()
