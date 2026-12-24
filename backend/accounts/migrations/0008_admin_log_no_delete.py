from django.db import migrations

# 활동 기록을 지우려고 하면 거절한다. 보관 기간이 승인되기 전이므로 오래된 줄도 지울 수 없다.
# 테이블을 통째로 비우는 것(TRUNCATE)도 막는다. 자동 테스트의 임시 DB(test_로 시작)만 예외다.
BLOCK_DELETE = """
CREATE FUNCTION accounts_adminlog_block_delete() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'TRUNCATE' AND starts_with(current_database(), 'test_') THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'admin_log_immutable: admin logs cannot be deleted'
        USING ERRCODE = 'check_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER admin_log_no_delete
BEFORE DELETE ON accounts_adminlog
FOR EACH ROW EXECUTE FUNCTION accounts_adminlog_block_delete();

CREATE TRIGGER admin_log_no_truncate
BEFORE TRUNCATE ON accounts_adminlog
FOR EACH STATEMENT EXECUTE FUNCTION accounts_adminlog_block_delete();
"""

ALLOW_DELETE = """
DROP TRIGGER admin_log_no_truncate ON accounts_adminlog;
DROP TRIGGER admin_log_no_delete ON accounts_adminlog;
DROP FUNCTION accounts_adminlog_block_delete();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0007_admin_auth"),
    ]

    operations = [migrations.RunSQL(BLOCK_DELETE, ALLOW_DELETE)]
