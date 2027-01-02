"""개발 DB와 DB 계정 두 개를 만든다. RDS를 만든 뒤 한 번 실행한다: sudo up-setup-db

  pilates_app      Django 서버가 쓴다. 데이터를 읽고 쓰기만 하고 표를 만들거나 바꿀 수 없다.
                   마이그레이션 기록(django_migrations)은 읽기만 한다.
  pilates_migrate  마이그레이션할 때만 쓰는 DB의 주인. 서버는 이 비밀번호를 모른다.

다시 실행해도 이미 있는 DB와 데이터는 바꾸지 않는다. 두 계정의 비밀번호와 권한만 맞춘다.
"""

import os
import sys
from getpass import getpass

import psycopg
from psycopg.sql import SQL, Identifier, Literal

ADMIN_USER = "up_admin"
MIGRATE_USER = "pilates_migrate"  # deploy.sh와 같은 이름
TEST_DATA_ROLE = "dev_test_data"  # backend/accounts/local_only.py와 같은 이름


def create_migration_table(password):
    """Django가 첫 마이그레이션 때 만드는 표를 Django의 기능으로 똑같이 만든다. 이미 있으면 그대로 둔다."""
    os.environ.update(DJANGO_SETTINGS_MODULE="config.settings", POSTGRES_USER=MIGRATE_USER, POSTGRES_PASSWORD=password)
    sys.path.insert(0, os.getcwd())
    import django

    django.setup()
    from django.db import connection
    from django.db.migrations.recorder import MigrationRecorder

    MigrationRecorder(connection).ensure_schema()
    connection.close()


def main():
    host, port = os.environ["POSTGRES_HOST"], os.environ["POSTGRES_PORT"]
    name, user = os.environ["POSTGRES_DB"], os.environ["POSTGRES_USER"]
    # 개발용 스택(03-database.yaml)이 만든 DB인지 확인한다. 운영 DB에는 테스트 데이터 권한을 만들지 않는다.
    if (os.environ.get("TEST_DATA_HOST"), os.environ.get("TEST_DATA_DB")) != (host, name):
        sys.exit(
            "This is not the dev database. TEST_DATA_HOST and TEST_DATA_DB must match POSTGRES_HOST and POSTGRES_DB."
        )

    def connect(account, password, database):
        try:
            return psycopg.connect(
                host=host,
                port=port,
                dbname=database,
                user=account,
                password=password,
                sslmode="verify-full",
                sslrootcert=os.environ["POSTGRES_SSLROOTCERT"],
                autocommit=True,  # CREATE DATABASE는 트랜잭션 안에서 실행할 수 없다.
            )
        except psycopg.OperationalError as error:
            sys.exit(f"Could not connect: {error}")

    admin_password = getpass(f"Password of {ADMIN_USER} (not shown): ")
    migrate_password = getpass(f"Password of {MIGRATE_USER} (not shown): ")
    if migrate_password in ("", admin_password, os.environ["POSTGRES_PASSWORD"]):
        sys.exit(f"{MIGRATE_USER} needs its own password.")

    with connect(ADMIN_USER, admin_password, "postgres") as connection:

        def exists(query, value):
            return connection.execute(query, [value]).fetchone() is not None

        database, owner = Identifier(name), Identifier(MIGRATE_USER)
        for item in (user, MIGRATE_USER, TEST_DATA_ROLE):
            if not exists("SELECT 1 FROM pg_roles WHERE rolname = %s", item):
                connection.execute(SQL("CREATE ROLE {}").format(Identifier(item)))
                print(f"Role {item}: created")

        # 비밀번호는 암호화한 값으로 보낸다. DB 로그에 원래 값이 남을 수 없다.
        for account, value in ((user, os.environ["POSTGRES_PASSWORD"]), (MIGRATE_USER, migrate_password)):
            password = connection.pgconn.encrypt_password(value.encode(), account.encode(), b"scram-sha-256").decode()
            connection.execute(SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(Identifier(account), Literal(password)))
        connection.execute(SQL("GRANT {} TO {}").format(Identifier(TEST_DATA_ROLE), Identifier(user)))
        print(f"Roles {user}, {MIGRATE_USER}: passwords set")

        if exists("SELECT 1 FROM pg_database WHERE datname = %s", name):
            print(f"Database {name}: already exists, not changed")
        else:
            # 다른 계정을 주인으로 정하려면 관리 계정이 잠시 그 계정에 속해야 한다.
            connection.execute(SQL("GRANT {} TO CURRENT_USER").format(owner))
            try:
                connection.execute(SQL("CREATE DATABASE {} OWNER {}").format(database, owner))
            finally:
                connection.execute(SQL("REVOKE {} FROM CURRENT_USER").format(owner))
            print(f"Database {name}: created")

        # 챗봇 검색에 쓰는 확장. RDS에서는 관리 계정만 만들 수 있어서 마이그레이션보다 먼저 만든다.
        connection.execute(SQL("GRANT {} TO CURRENT_USER").format(owner))
        try:
            with connect(ADMIN_USER, admin_password, name) as app_database:
                app_database.execute("CREATE EXTENSION IF NOT EXISTS vector")
        finally:
            connection.execute(SQL("REVOKE {} FROM CURRENT_USER").format(owner))
        print("Extension vector: ready")

    # 지금 있는 표와 앞으로 마이그레이션이 만들 표를 앱 계정이 읽고 쓸 수 있게 한다.
    # 마이그레이션 기록은 예외다. 고칠 수 있으면 적용하지 않은 변경을 적용한 것처럼 속일 수 있다.
    # 첫 마이그레이션이 만들 표를 먼저 만들어 두어, 앱 계정이 고칠 수 있는 순간이 없게 한다.
    create_migration_table(migrate_password)
    with connect(MIGRATE_USER, migrate_password, name) as connection, connection.transaction():
        for grant in (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON {}TABLES {}TO {}",
            "GRANT USAGE, SELECT ON {}SEQUENCES {}TO {}",
        ):
            now = SQL(grant).format(SQL("ALL "), SQL("IN SCHEMA public "), Identifier(user))
            later = SQL(grant).format(SQL(""), SQL(""), Identifier(user))
            connection.execute(now)
            connection.execute(SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA public ") + later)
        connection.execute(SQL("REVOKE ALL ON django_migrations FROM {}").format(Identifier(user)))
        connection.execute(SQL("GRANT SELECT ON django_migrations TO {}").format(Identifier(user)))
        print(f"Role {user}: may read and write data, not change tables or migration records")


if __name__ == "__main__":
    main()
