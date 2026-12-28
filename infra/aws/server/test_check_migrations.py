"""check_migrations.py가 변경을 나누는 기준의 시험. DB는 메모리에만 만든다."""

import unittest

import django
from django.conf import settings

if not settings.configured:
    settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
    django.setup()

from check_migrations import needs_review
from django.db import connection, migrations, models
from django.db.migrations.state import ModelState, ProjectState

UNIQUE = models.UniqueConstraint(fields=["name"], name="one_name")
CHECK = models.CheckConstraint(condition=~models.Q(name=""), name="has_name")


def make_state():
    fields = [("id", models.BigAutoField(primary_key=True)), ("name", models.CharField(max_length=20, unique=True))]
    state = ProjectState()
    state.add_model(ModelState("app", "Item", fields, {"constraints": [UNIQUE, CHECK]}))
    return state


class NeedsReviewTests(unittest.TestCase):
    def review(self, *operations):
        migration = migrations.Migration("0002_test", "app")
        migration.operations = operations
        return needs_review(migration, make_state(), connection)

    def test_changes_that_can_break_the_data_need_review(self):
        text = models.CharField(max_length=20)
        for label, operation in {
            "중복 방지 삭제": migrations.RemoveConstraint("item", "one_name"),
            "값 검사 삭제": migrations.RemoveConstraint("item", "has_name"),
            "칸의 중복 방지 삭제": migrations.AlterField("item", "name", text),
            "빈 값 허용": migrations.AlterField(
                "item", "name", models.CharField(max_length=20, unique=True, null=True)
            ),
            "제약 추가": migrations.AddConstraint(
                "item", models.CheckConstraint(condition=models.Q(id__gt=0), name="x")
            ),
            "묶음 중복 방지 변경": migrations.AlterUniqueTogether("item", {("id", "name")}),
            "기본값이 있는 중복 방지 칸": migrations.AddField(
                "item", "code", models.CharField(max_length=9, unique=True, db_default="x")
            ),
            "기본값이 없는 칸": migrations.AddField("item", "code", models.CharField(max_length=9, default="x")),
            "칸 삭제": migrations.RemoveField("item", "name"),
            "표 삭제": migrations.DeleteModel("Item"),
            "SQL": migrations.RunSQL("SELECT 1"),
            "코드": migrations.RunPython(migrations.RunPython.noop),
        }.items():
            with self.subTest(label):
                self.assertEqual(len(self.review(operation)), 1)

    def test_one_risky_change_is_enough(self):
        safe = migrations.AddField("item", "memo", models.TextField(null=True))
        self.assertEqual(len(self.review(safe, migrations.RemoveConstraint("item", "one_name"))), 1)

    def test_changes_the_previous_code_can_use(self):
        for label, operation in {
            "새 표": migrations.CreateModel("Other", [("id", models.BigAutoField(primary_key=True))]),
            "비워 둘 수 있는 칸": migrations.AddField("item", "memo", models.TextField(null=True)),
            "DB가 채우는 칸": migrations.AddField("item", "count", models.IntegerField(db_default=0)),
            "색인": migrations.AddIndex("item", models.Index(fields=["name"], name="name_index")),
            "보이는 이름": migrations.AlterField("item", "name", models.CharField("이름", max_length=20, unique=True)),
        }.items():
            with self.subTest(label):
                self.assertEqual(self.review(operation), [])


if __name__ == "__main__":
    unittest.main()
