"""모든 테이블과 컬럼에 한글 설명이 있는지 실제 PostgreSQL에서 확인한다. (docs/handover/database.md)"""

import re

from django.db import connection
from django.test import TestCase

# 테이블과 컬럼의 설명. 컬럼 번호 0은 테이블 자신이다.
COMMENTS = """
SELECT c.relname || coalesce('.' || a.attname, ''), d.description
FROM pg_class c
JOIN (
    SELECT attrelid, attnum, attname FROM pg_attribute WHERE attnum > 0 AND NOT attisdropped
    UNION ALL
    SELECT oid, 0, NULL FROM pg_class
) a ON a.attrelid = c.oid
LEFT JOIN pg_description d
    ON d.classoid = 'pg_class'::regclass AND d.objoid = c.oid AND d.objsubid = a.attnum
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
ORDER BY c.relname, a.attnum
"""


def find_missing():
    """설명이 없거나 한글이 없는 곳. SQL의 글자 비교는 DB의 문자 설정에 따라 달라져서 한글은 파이썬으로 찾는다."""
    with connection.cursor() as cursor:
        cursor.execute(COMMENTS)
        return [name for name, text in cursor.fetchall() if not re.search("[가-힣]", text or "")]


class DbCommentTests(TestCase):
    def test_every_table_and_column_has_a_comment(self):
        self.assertEqual(
            find_missing(), [], "새 마이그레이션에 COMMENT ON을 추가하세요. 방법: docs/handover/database.md"
        )

    def test_missing_comments_are_found(self):
        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE public.comment_test (id int, memo text, note text)")
            cursor.execute("COMMENT ON COLUMN public.comment_test.id IS '번호'")
            cursor.execute("COMMENT ON COLUMN public.comment_test.memo IS 'memo'")
            cursor.execute("COMMENT ON COLUMN public.comment_test.note IS 'é 中文'")
        self.assertEqual(find_missing(), ["comment_test", "comment_test.memo", "comment_test.note"])
