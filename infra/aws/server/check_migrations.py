"""배포할 버전이 지금 DB와 맞는지 확인한다. deploy.sh가 전환하기 전에 배포할 버전에서 실행한다.

DB는 되돌리지 않는다. 그래서 변경을 둘로 나눈다.
  이전 코드도 그대로 쓸 수 있는 변경: 이전 서버를 켜 둔 채 적용하고, 실패하면 이전 코드로 돌아간다.
  나머지: 사람이 확인한 뒤 --reviewed를 붙여야 한다. 서버를 멈추고 적용하고, 이전 코드로 저절로 돌아가지 않는다.

RDS를 만들기 전(POSTGRES_HOST=db.invalid)에만 DB 없이 서버를 켠다. 처음 설치하는 서버도 DB 오류를 넘기지 않는다.

종료 코드: 0 그대로 전환, 20 마이그레이션한 뒤 전환, 21 서버를 멈추고 마이그레이션한 뒤 전환, 그 밖은 배포를 멈춤
--can-return의 종료 코드: 0 이전 코드로 돌아가도 됨, 30 안 됨, 그 밖은 확인하지 못함
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

MIGRATE = 20
STOP_AND_MIGRATE = 21
CANNOT_RETURN = 30
PROJECT = Path(__file__).resolve().parents[3]


def needs_review(migration, state, connection):
    """이전 코드가 멈추거나, 데이터가 틀리게 저장될 수 있는 변경만 돌려준다. 모르는 종류도 여기에 넣는다.

    제약을 없애는 변경(RemoveConstraint)도 넣는다. 이전 코드는 멈추지 않지만, 중복이나 잘못된 값이 저장될 수 있다.
    """
    from django.db.migrations import operations as ops

    found = []
    for operation in migration.operations:
        before = state.clone()
        operation.state_forwards(migration.app_label, state)
        if isinstance(operation, (ops.CreateModel, ops.AddIndex, ops.RemoveIndex)):
            continue
        if isinstance(operation, (ops.AlterModelOptions, ops.AlterModelManagers)):
            continue
        # 이전 코드는 새 칸을 모른 채 저장한다. 비워 둘 수 있거나 DB가 기본값을 넣어야 한다.
        # 기본값이 있는데 중복을 막는 칸이면, 이전 코드의 두 번째 저장부터 실패한다.
        if isinstance(operation, ops.AddField):
            field = operation.field
            if field.null and not field.has_db_default() or field.has_db_default() and not field.unique:
                continue
        # 화면에 보이는 이름이나 선택지만 바꾸면 DB는 바뀌지 않는다.
        if isinstance(operation, ops.AlterField) and not changes_database(
            operation, migration.app_label, before, state, connection
        ):
            continue
        found.append(operation.describe())
    return found


def changes_database(operation, app_label, before, after, connection):
    try:
        with connection.schema_editor(collect_sql=True, atomic=False) as editor:
            operation.database_forwards(app_label, editor, before, after)
        return any(not line.startswith("--") for line in editor.collected_sql)
    except Exception:  # 아직 없는 표처럼 미리 계산할 수 없으면 사람이 확인한다.
        return True


def show(executor, targets, connection):
    """마이그레이션마다 확인이 필요한 변경을 적고, 하나라도 있으면 True"""
    loader, risky = executor.loader, False
    for key in targets:
        if key not in loader.disk_migrations:
            print(f"  {'.'.join(key)}: REVIEW (not in this version)")
            risky = True
            continue
        migration = loader.graph.nodes[key]
        found = needs_review(migration, loader.project_state(key, at_end=False), connection)
        print(f"  {'.'.join(key)}: {'REVIEW ' + '; '.join(found) if found else 'ok'}")
        risky = risky or bool(found)
    return risky


def ask_running_version(folder, names):
    """배포할 버전에 없는 마이그레이션은 그 파일이 있는 실행 중인 버전에서 확인한다."""
    script = Path(folder) / "infra/aws/server/check_migrations.py" if folder else None
    if not script or not script.exists():
        print(f"  {', '.join(names)}: REVIEW (not in this version)")
        return True
    result = subprocess.run([script.with_name("with_env.py"), "python", script, "--describe", *names])
    return result.returncode != 0


def has_migration(folder, key):
    """그 버전에 이 마이그레이션 파일이 있는지. 패키지의 마이그레이션은 버전마다 따로 있는 가상환경에서 찾는다."""
    from django.apps import apps

    app = Path(apps.get_app_config(key[0]).path).relative_to(PROJECT)
    return (Path(folder) / app / "migrations" / f"{key[1]}.py").exists()


def can_return(executor, folder, connection):
    """지금 DB의 상태로 folder의 이전 코드를 켜도 되는지. 배포에 실패한 뒤 실패한 버전에서 실행한다."""
    from django.apps import apps

    loader = executor.loader
    new = [key for key in sorted(loader.applied_migrations) if key[0] in apps.app_configs]
    # 다음 차례가 atomic = False이면 중간까지 적용됐을 수 있다. 나머지는 PostgreSQL이 통째로 취소한다.
    plan = [item for item, _ in executor.migration_plan(loader.graph.leaf_nodes())]
    if plan and not plan[0].atomic:
        new.append((plan[0].app_label, plan[0].name))
    return not show(executor, [key for key in new if not has_migration(folder, key)], connection)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--running", default="")
    parser.add_argument("--migrate", action="store_true")
    parser.add_argument("--reviewed", action="store_true")
    parser.add_argument("--same", action="store_true")
    parser.add_argument("--describe", nargs="+")
    parser.add_argument("--can-return")
    options = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # 다른 버전에서 나온 설명과 순서가 섞이지 않게 한다.

    if os.environ["POSTGRES_HOST"] == "db.invalid":
        print("Database: not created yet")
        return 0

    sys.path.insert(0, os.getcwd())
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    import django

    django.setup()
    from django.db import OperationalError, connection
    from django.db.migrations.executor import MigrationExecutor

    try:
        executor = MigrationExecutor(connection)
    except OperationalError as error:
        sys.exit(f"Could not read the database: {str(error).strip()}")
    loader = executor.loader

    if options.can_return:
        print(f"Can {Path(options.can_return).name} use the database as it is now?")
        return 0 if can_return(executor, options.can_return, connection) else CANNOT_RETURN

    if options.describe:
        return int(show(executor, [tuple(name.split(".", 1)) for name in options.describe], connection))

    # 1. DB에는 적용됐는데 이 버전에는 없는 것: 예전 코드로 돌아가는 배포
    apps = {app for app, _ in loader.disk_migrations}
    ahead = sorted(key for key in loader.applied_migrations if key not in loader.disk_migrations and key[0] in apps)
    # --same: 지금 켜져 있는 버전을 다시 배포하는 것이면 이미 이 DB를 쓰고 있다.
    if ahead and not options.same:
        print("The database is newer than this version:")
        if ask_running_version(options.running, [".".join(key) for key in ahead]) and not options.reviewed:
            sys.exit("This version may not work with the database. See README.md, then add --reviewed.")

    # 2. 이 버전에 새로 있는 것
    plan, risky = [migration for migration, _ in executor.migration_plan(loader.graph.leaf_nodes())], False
    if not plan:
        print("Migrations: nothing to apply")
        return 0
    if not loader.applied_migrations:
        print(f"Migrations: {len(plan)} for an empty database")
    else:
        print("Migrations to apply:")
        risky = show(executor, [(item.app_label, item.name) for item in plan], connection)
        if risky and not options.reviewed:
            sys.exit(
                "The running version may not work, or may save wrong data, after this. It has to stop before "
                "the change, and it will not come back by itself. See README.md, then add --migrate --reviewed."
            )
    if not options.migrate:
        sys.exit("This version needs migrations. Add --migrate to apply them before switching.")
    return STOP_AND_MIGRATE if risky and options.running else MIGRATE


if __name__ == "__main__":
    sys.exit(main())
