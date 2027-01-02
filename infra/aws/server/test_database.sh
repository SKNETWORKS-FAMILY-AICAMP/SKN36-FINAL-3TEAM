#!/bin/bash
# 마이그레이션이 있는 배포, 중간 실패, 강제 종료, 되돌리기를 실제 PostgreSQL 16에서 실행해 본다. AWS에는 연결하지 않는다.
# 쓰고 버리는 Ubuntu 24.04에서만 실행한다. postgresql과 pgvector 패키지가 있어야 한다. (.github/workflows/server.yml)
#   sudo UP_THROWAWAY_SERVER=yes bash infra/aws/server/test_database.sh
# shellcheck source=infra/aws/server/test_tools.sh
. "$(dirname "$0")/test_tools.sh"

# ---------- 개발 DB와 운영 DB ----------
# RDS처럼 서로 다른 서버 두 대다. 운영은 이름만 운영이고, 데이터는 없다.
echo "127.0.0.1 db.dev.test db.prod.test" >> /etc/hosts
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=test" -addext "subjectAltName=DNS:db.dev.test,DNS:db.prod.test" \
  -keyout "$work/db.key" -out "$work/db.crt" 2> /dev/null
start_database() {  # 이름, 포트
  pg_createcluster 16 "$1" -p "$2" > /dev/null
  install -o postgres -m 600 "$work/db.key" "/etc/postgresql/16/$1/test.key"
  install -o postgres -m 644 "$work/db.crt" "/etc/postgresql/16/$1/test.crt"
  printf "ssl = on\nssl_key_file = '/etc/postgresql/16/%s/test.key'\nssl_cert_file = '/etc/postgresql/16/%s/test.crt'\n" "$1" "$1" \
    > "/etc/postgresql/16/$1/conf.d/test.conf"
  pg_ctlcluster 16 "$1" start
}
systemctl stop postgresql 2> /dev/null || true  # 5432 포트를 비운다.
# RDS처럼 superuser가 아닌 관리 계정도 pgvector를 만들 수 있게 한다.
echo "trusted = true" >> /usr/share/postgresql/16/extension/vector.control
start_database updev 5432
start_database upprod 5433
sql() { runuser -u postgres -- psql -p "$1" -d "$2" -XAtqc "$3"; }
# RDS의 관리 계정처럼 superuser가 아니다.
sql 5432 postgres "CREATE ROLE up_admin LOGIN CREATEROLE CREATEDB PASSWORD 'admin-ci-only'"
set_parameters() {  # 이름=값 ...
  python3 - "$parameters" "$@" <<'EOF'
import json, sys
path, *items = sys.argv[1:]
values = {**json.load(open(path)), **dict(item.split("=", 1) for item in items)}
json.dump(values, open(path, "w"))
EOF
}

# ---------- 버전 ----------
# 마이그레이션 하나를 더하는 명령. 번호, 내용, atomic
migration() {
  cat <<EOF
cat > backend/accounts/migrations/$1_deploy_test.py <<'PY'
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = ${3:-True}
    dependencies = [("accounts", "$(tr ' ' '\n' <<< "$names" | awk -v now="$1" '$1 < now' | sort | tail -n 1)")]
    operations = [$2]
PY
EOF
}
names=$(cd "$source/backend/accounts/migrations" && basename -s .py -- 0*.py)
names="$names 9001_deploy_test 9002_deploy_test 9003_deploy_test 9004_deploy_test 9005_deploy_test 9006_deploy_test 9007_deploy_test"
run_sql() { printf 'migrations.RunSQL("%s"),' "$1"; }
new_table='migrations.CreateModel("DeployTest", [("id", models.BigAutoField(primary_key=True))]),'
api_error="printf '\nfrom django.http import HttpResponseServerError\nurlpatterns.insert(0, path(\"api/v1/consents/current\", lambda request: HttpResponseServerError()))\n' >> backend/config/urls.py"

first=$(variant first HEAD true)
variant too_old first "rm $tools/check_migrations.py" > /dev/null
variant other first "echo '# other' >> backend/config/views.py" > /dev/null
api_down=$(variant api_down first "$api_error")
added=$(variant added first "$(migration 9001 "$new_table")")
added_silent=$(variant added_silent added "$no_response")
variant no_constraint added "$(migration 9002 "migrations.RemoveConstraint('user', 'user_staff_email_unique'),")" > /dev/null
risky=$(variant risky added "$(migration 9002 "$(run_sql "CREATE TABLE risky_2 (); SELECT pg_sleep(4)")")")
variant fails risky "$(migration 9003 "$(run_sql "CREATE TABLE risky_x ()") $(run_sql "SELECT no_such_column")")" > /dev/null
partial=$(variant partial risky "$(migration 9003 "$(run_sql "CREATE TABLE risky_3 ()")")
$(migration 9004 "$(run_sql "SELECT no_such_column")")")
fixed=$(variant fixed partial "$(migration 9004 "$(run_sql "SELECT 1")")")
no_atomic=$(variant no_atomic fixed "$(migration 9005 "$(run_sql "CREATE TABLE risky_5 ()") $(run_sql "SELECT no_such_column")" False)")
no_atomic_fixed=$(variant no_atomic_fixed fixed "$(migration 9005 "$(run_sql "CREATE TABLE IF NOT EXISTS risky_5 ()")" False)")
killed=$(variant killed no_atomic_fixed "$(migration 9006 "$(run_sql "CREATE TABLE risky_6 (); SELECT pg_sleep(4)")")")
power_off=$(variant power_off killed "$(migration 9007 "$(run_sql "CREATE TABLE risky_7 (); SELECT pg_sleep(4)")")")
risky_silent=$(variant risky_silent killed "$(migration 9007 "$(run_sql "CREATE TABLE risky_7 ()")")
$no_response")
git clone -q --bare "$source" "$root/repo.git"

deploy() { up-deploy "$@" <<< "migrate-ci-only"; }
has_table() { [ "$(sql 5432 pilates_dev "SELECT to_regclass('$1') IS NOT NULL")" = t ]; }
is_migrating() { [ -n "$(sql 5432 postgres "SELECT 1 FROM pg_stat_activity WHERE state = 'active' AND query LIKE '%pg_sleep(4)%' AND pid <> pg_backend_pid()")" ]; }
server_pid() { systemctl show -p MainPID --value united-pilates.service; }
is_blocked() {  # 실패한 버전, 설명
  wait_until test -e "$root/NEEDS-ATTENTION"
  wait_until no_switching
  same "$(status State)" "NEEDS ATTENTION" "$2: state"
  same "$(status Running)" - "$2: running version"
  same "$(systemctl is-enabled united-pilates.service || true)" disabled "$2: starts on boot"
  [ -e "$root/releases/$1" ] || fail "$2: the failed version is needed to finish"
  grep -q "blocked *$1" "$root/deploys.log" || fail "$2: no record"
}

is_not_installed() {  # 설명
  same "$(status State)" "NOT RUNNING" "$1: state"
  [ ! -L "$root/current" ] || fail "$1: current is left"
  same "$(ls "$root/releases")" "" "$1: releases"
  no_switching || fail "$1: switching is left"
}

# ---------- 처음 ----------
title "처음 설치할 때 DB에 연결할 수 없으면 실패한다"
set_parameters POSTGRES_HOST=db.dev.test
refused bash "$source/$tools/setup.sh" "$first"
says "Could not read the database"
says "Nothing is running"
is_not_installed "no connection"

title "RDS를 만들기 전에는 DB 없이 설치한다"
set_parameters POSTGRES_HOST=db.invalid
bash "$source/$tools/setup.sh" "$first" | tee "$work/out"
says "Database (TLS) *NOT CHECKED: RDS is not created yet"
cp "$work/db.crt" /etc/united-pilates/rds-ca.pem
runs "$first" "install"

title "STEP 4보다 오래된 버전은 배포하지 않는다"
refused up-deploy too_old
says "older than the first version"
runs "$first" "too_old"

title "운영 DB에는 up-setup-db를 실행할 수 없다"
set_parameters POSTGRES_HOST=db.dev.test
refused up-setup-db
says "not the dev database"

title "개발 DB와 계정 두 개를 만들고, 다시 실행해도 된다"
set_parameters TEST_DATA_HOST=db.dev.test TEST_DATA_DB=pilates_dev ALLOWED_HOSTS=app.test ADMIN_HOSTS=admin.test SITES_READY=true
for _ in 1 2; do up-setup-db <<< $'admin-ci-only\nmigrate-ci-only'; done
same "$(sql 5432 pilates_dev "SELECT pg_get_userbyid(extowner) FROM pg_extension WHERE extname = 'vector'")" up_admin "vector extension"
refused up-setup-db <<< $'admin-ci-only\nci-only'
says "its own password"

title "비밀번호가 틀리면 아무것도 바꾸지 않는다"
pid=$(server_pid)
refused up-deploy first --migrate <<< "wrong"
says "password authentication failed"
same "$(server_pid)" "$pid" "server"

title "빈 DB에 표를 만들고, 확인까지 통과해야 배포가 끝난다"
deploy first --migrate | tee "$work/out"
says "Migrations *OK"
says "API *NOT CHECKED: Consent text is missing"
up-manage create_test_data > /dev/null
up-check | tee "$work/out"
says "API *OK"
runs "$first" "first migration"

title "정리의 성공과 DB 상태를 보낸다"
systemctl start united-pilates-cleanup.service
monitored ServerOk=1 DatabaseOk=1 SiteOk=0 CleanupAgeMinutes=0  # app.test는 없는 주소다.
pg_ctlcluster 16 updev stop -m fast
monitored ServerOk=1 DatabaseOk=0
if systemctl start united-pilates-cleanup.service; then fail "cleanup should fail"; fi
pg_ctlcluster 16 updev start
monitored ServerOk=1 DatabaseOk=1

title "회원과 관리자의 주소가 틀리면 실패한다"
# Google과 이메일은 연결하지 않은 상태다. 그래도 주소가 맞으면 통과해야 한다.
says "Member and admin *OK"
fails_with() {  # 까닭, 이름=값 ...
  local reason=$1
  shift
  set_parameters "$@"
  refused up-check
  says "Member and admin *FAILED: .*$reason"
  set_parameters ALLOWED_HOSTS=app.test ADMIN_HOSTS=admin.test
}
fails_with "is missing" ADMIN_HOSTS=
fails_with "is missing" ALLOWED_HOSTS=
fails_with "same address" ADMIN_HOSTS=app.test
fails_with "is wrong" ADMIN_HOSTS=https://admin.test
fails_with "is wrong" ALLOWED_HOSTS=app.test,10.0.0.5
fails_with "stopped with an error" ADMIN_HOSTS="admin.test,*"

title "두 주소가 모두 없으면: CloudFront를 만들기 전은 미확인, 만든 뒤는 실패"
set_parameters ALLOWED_HOSTS= ADMIN_HOSTS= SITES_READY=
up-check | tee "$work/out"
says "Member and admin *NOT CHECKED: CloudFront is not created yet"
set_parameters SITES_READY=true
refused up-check
says "Member and admin *FAILED: CloudFront is ready"
says "API *FAILED: CloudFront is ready"

title "만든 뒤에 주소가 없으면 배포도 실패하고 이전 버전으로 돌아간다"
refused up-deploy other
says "Member and admin *FAILED"
runs "$first" "missing addresses"
set_parameters ALLOWED_HOSTS=app.test ADMIN_HOSTS=admin.test
systemctl restart united-pilates.service  # 켜진 서버는 다시 켜야 새 값을 읽는다.
wait_until curl -fso /dev/null http://127.0.0.1:8000/healthz
up-check | tee "$work/out"
says "Member and admin *OK"
runs "$first" "separate sites"

title "처음 설치하는 서버도 DB·API가 실패하면 성공이 아니다"
# 서버만 새로 만들고 DB는 이미 있는 상황. 설치하기 전으로 되돌린 뒤 다시 배포한다.
remove_server() {
  systemctl disable --quiet --now united-pilates.service united-pilates-cleanup.timer
  rm -rf "$root/current" "${root:?}/releases" "$root/deploys.log"
}
remove_server
refused up-deploy "$api_down"
says "API *FAILED"
says "did not pass and was removed"
is_not_installed "first install with a broken API"
refused up-deploy added
says "Add --migrate"
is_not_installed "first install with an old database"
up-deploy "$first"
runs "$first" "first install with a database"

title "Django 계정은 데이터만 다루고 표는 바꾸지 못한다"
for statement in "CREATE TABLE x ()" "ALTER TABLE accounts_user ADD x int" "DROP TABLE accounts_user" "TRUNCATE accounts_user"; do
  refused psql "host=db.dev.test dbname=pilates_dev user=pilates_app password=ci-only" -XAtqc "$statement"
  grep -Eq "permission denied|must be owner" "$work/out" || fail "wrong reason: $(cat "$work/out")"
done

title "Django 계정은 마이그레이션 기록을 읽기만 한다"
as_app_account() { psql "host=db.dev.test dbname=pilates_dev user=pilates_app password=ci-only" -XAtqc "$1"; }
records=$(as_app_account "SELECT count(*) FROM django_migrations")
[ "$records" -gt 0 ] || fail "no migration records"
for statement in "INSERT INTO django_migrations (app, name, applied) VALUES ('x', 'x', now())" \
  "UPDATE django_migrations SET name = 'x'" "DELETE FROM django_migrations" "TRUNCATE django_migrations"; do
  refused as_app_account "$statement"
  says "permission denied for table django_migrations"
done
refused up-manage migrate accounts zero --fake
same "$(as_app_account "SELECT count(*) FROM django_migrations")" "$records" "migration records"
as_app_account "UPDATE accounts_user SET first_name = first_name" || fail "ordinary data"
# 누가 권한을 다시 주면 확인에서 드러나고, up-setup-db가 되돌린다.
sql 5432 pilates_dev "GRANT DELETE ON django_migrations TO pilates_app"
refused up-check
says "can change django_migrations"
up-setup-db <<< $'admin-ci-only\nmigrate-ci-only'
up-check

title "운영 DB에는 어떤 설정으로도 테스트 데이터를 만들 수 없다"
sql 5433 postgres "CREATE ROLE pilates_app LOGIN PASSWORD 'ci-only'"
sql 5433 postgres "CREATE DATABASE pilates_dev OWNER pilates_app"
on_production() {
  runuser -u united-pilates -- "$root/current/$tools/with_env.py" \
    env POSTGRES_HOST=db.prod.test POSTGRES_PORT=5433 "$@"
}
on_production python manage.py migrate --noinput > /dev/null
for values in "TEST_DATA_HOST= TEST_DATA_DB=" "TEST_DATA_HOST=db.dev.test" "TEST_DATA_HOST=db.prod.test"; do
  # shellcheck disable=SC2086  # 값마다 따로 넘긴다.
  refused on_production $values python manage.py create_test_data
  echo "$values: $(tail -n 1 "$work/out")"
done
says "dev_test_data"  # 주소까지 잘못 적어도 DB에 권한이 없어서 멈춘다.
same "$(sql 5433 pilates_dev "SELECT count(*) FROM accounts_user")" 0 "members in production"

# ---------- 배포 ----------
title "API가 고장 난 버전은 /healthz가 200이어도 되돌린다"
refused up-deploy api_down
says "API *FAILED"
runs "$first" "api_down"
[ ! -e "$root/releases/$api_down" ] || fail "failed release is left"

title "이전 코드도 쓸 수 있는 변경: 실패하면 이전 코드로 돌아간다"
refused up-deploy added
says "Add --migrate"
refused deploy added_silent --migrate
runs "$first" "added_silent"
has_table accounts_deploytest || fail "the change should stay"
[ ! -e "$root/releases/$added_silent" ] || fail "failed release is left"
deploy added
runs "$added" "added"
up-deploy --rollback
runs "$first" "rollback with a newer database"
deploy added

title "중복을 막는 제약을 없애는 변경도 확인해야 한다"
refused deploy no_constraint --migrate
says "Remove constraint"
says "has to stop"
runs "$added" "no_constraint"

title "이전 코드가 쓸 수 없는 변경: 확인했다고 적지 않으면 거절한다"
pid=$(server_pid)
refused deploy risky --migrate
says "has to stop"
same "$(server_pid)" "$pid" "server"

title "이전 코드가 쓸 수 없는 변경: 서버를 멈추고 적용한다"
deploy risky --migrate --reviewed > "$work/deploy" 2>&1 &
wait_until is_migrating
same "$(systemctl is-active united-pilates.service || true)" inactive "server while migrating"
same "$(systemctl is-enabled united-pilates.service || true)" disabled "server on boot while migrating"
wait $! || { cat "$work/deploy"; fail "risky"; }
runs "$risky" "risky"
same "$(systemctl is-enabled united-pilates.service)" enabled "server on boot"
refused up-deploy --rollback
says "may not work with the database"
runs "$risky" "rollback refused"

title "마이그레이션이 통째로 취소되면 이전 코드로 돌아간다"
refused deploy fails --migrate --reviewed
if has_table risky_x; then fail "should be cancelled"; fi
runs "$risky" "fails"

title "일부만 적용되면 이전 코드로 돌아가지 않는다"
refused deploy partial --migrate --reviewed
is_blocked "$partial" "partial"
has_table risky_3 || fail "the first change should stay"
refused up-deploy "$risky"  # 이전 버전을 손으로 배포해도 막는다.
says "may not work with the database"
deploy fixed --migrate --reviewed
runs "$fixed" "fixed"

title "atomic = False인 마이그레이션은 기록이 없어도 일부가 적용됐다고 본다"
refused deploy no_atomic --migrate --reviewed
is_blocked "$no_atomic" "no_atomic"
deploy no_atomic_fixed --migrate --reviewed
runs "$no_atomic_fixed" "no_atomic_fixed"

title "마이그레이션하는 중에 배포가 강제로 꺼진다: 끝까지 적용됐으면 멈춰 두고, 다시 배포하면 이어진다"
deploy killed --migrate --reviewed > /dev/null 2>&1 &
wait_until is_migrating
pkill -KILL -f "up-deploy killed"
wait $! 2> /dev/null || true
is_blocked "$killed" "killed"
has_table risky_6 || fail "should be applied"
deploy "$killed" --migrate --reviewed
runs "$killed" "finished after kill"

title "마이그레이션까지 함께 꺼진다: DB가 취소하고 이전 코드로 돌아간다"
deploy power_off --migrate --reviewed > /dev/null 2>&1 &
wait_until is_migrating
pkill -KILL -f "up-deploy power_off|manage.py migrate"
wait $! 2> /dev/null || true
wait_until no_switching
wait_until [ "$(status State)" = OK ]
runs "$killed" "power_off"
[ ! -e "$root/releases/$power_off" ] || fail "failed release is left"

title "DB를 바꾼 뒤 새 코드가 켜지지 않으면 이전 코드로 돌아가지 않는다"
wait_until sh -c "! runuser -u postgres -- psql -p 5432 -XAtqc \"SELECT 1 FROM pg_stat_activity WHERE query LIKE '%risky_7%' AND pid <> pg_backend_pid()\" | grep -q 1"
refused deploy risky_silent --migrate --reviewed
is_blocked "$risky_silent" "risky_silent"

title "DB를 확인할 수 없으면 이전 코드를 켜지 않는다"
rm "$root/NEEDS-ATTENTION"
pg_ctlcluster 16 updev stop -m fast
echo "changing $killed $risky_silent risky_silent" > "$root/switching"
is_blocked "$risky_silent" "no database"
grep -q "could not be checked" "$root/NEEDS-ATTENTION" || fail "wrong reason"

printf '\nAll database tests passed.\n'
