"""05-recordings.yaml의 시험. 꼭 있어야 하는 보호 설정이 빠지면 실패한다. AWS에 연결하지 않는다."""

import re
import unittest
from pathlib import Path

HERE = Path(__file__).parent
TEMPLATE = (HERE / "05-recordings.yaml").read_text("utf-8")
SETTINGS = "\n".join(line for line in TEMPLATE.splitlines() if not line.strip().startswith("#"))


def part(name):
    """Resources 아래의 name 하나"""
    return re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", SETTINGS, re.MULTILINE)[1]


class RecordingsTemplateTests(unittest.TestCase):
    def test_bucket_and_its_policy_stay_when_the_stack_is_deleted(self):
        for name in ["Recordings", "RecordingsPolicy"]:
            self.assertIn("DeletionPolicy: Retain", part(name))
            self.assertIn("UpdateReplacePolicy: Retain", part(name))

    def test_closed_and_encrypted(self):
        bucket = part("Recordings")
        for name in ["BlockPublicAcls", "BlockPublicPolicy", "IgnorePublicAcls", "RestrictPublicBuckets"]:
            self.assertIn(f"{name}: true", bucket)
        self.assertIn("SSEAlgorithm: AES256", bucket)
        self.assertIn("BucketOwnerEnforced", bucket)
        policy = part("RecordingsPolicy")
        self.assertEqual(policy.count("Effect: Deny"), 2)
        self.assertNotIn("Effect: Allow", policy)
        self.assertIn('"aws:SecureTransport": "false"', policy)
        self.assertIn('"aws:SourceVpce"', policy)
        self.assertIn("Action: [s3:GetObject*, s3:PutObject*, s3:DeleteObject*]", policy)

    def test_only_temporary_files_expire(self):
        """Save를 고른 녹음(saving/, original/)은 S3가 저절로 지우지 않는다."""
        bucket = part("Recordings")
        self.assertNotIn("Versioning", bucket)
        self.assertEqual(re.findall(r"Prefix: (\S+)", bucket), ["temp/"])
        self.assertEqual(re.findall(r"Expiration\w*: (\S+)", bucket), ["7"])

    def test_server_can_only_use_the_files(self):
        access = part("ServerAccess")
        actions = {name for name in re.findall(r"s3:\w+|s3:\*", access)}
        self.assertEqual(actions, {"s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"})
        self.assertNotIn('Resource: "*"', access)
        self.assertNotIn("${Recordings.Arn}/*", access)
        for folder in ["temp", "saving", "original"]:
            self.assertIn(f"${{Recordings.Arn}}/{folder}/*", access)
        self.assertRegex(access, r'Action: s3:ListBucket\n(.*\n){3} *"aws:SourceVpce"')

    def test_dev_only(self):
        self.assertIn("AllowedValues: [dev]", SETTINGS)


if __name__ == "__main__":
    unittest.main()
