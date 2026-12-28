#!/bin/bash
# 서버 설치와 배포를 처음부터 끝까지 실행해 본다. AWS에는 연결하지 않는다.
# /opt와 systemd를 실제로 바꾸므로, 쓰고 버리는 Ubuntu 24.04에서만 실행한다. (.github/workflows/server.yml)
#   sudo UP_THROWAWAY_SERVER=yes bash infra/aws/server/test_server.sh
set -euo pipefail
if [ "${UP_THROWAWAY_SERVER:-}" != yes ] || [ -e /opt/united-pilates ]; then
  echo "Run this only on a throwaway server." >&2
  exit 2
fi

root=/opt/united-pilates
tools=infra/aws/server
work=$(mktemp -d)
source=$work/source
cp -R "$(cd "$(dirname "$0")/../../.." && pwd)" "$source"
chown -R root: "$source"
export GIT_CONFIG_GLOBAL=$work/gitconfig
git config --global user.name test
git config --global user.email test@example.com
git config --global init.defaultBranch main
systemctl disable --quiet --now united-pilates.service 2>/dev/null || true

# ---------- 가짜 AWS ----------
# Parameter Store의 응답만 흉내 낸다. 값은 모두 여기서만 쓰는 가짜 값이다.
parameters=/etc/fake-parameters.json
cat > "$work/aws" <<'EOF'
#!/usr/bin/python3
import json, os, sys
names = sys.argv[sys.argv.index("--names") + 1 :]
if not os.path.exists("/etc/fake-parameters.json"):
    sys.exit("fake AWS error")
saved = json.load(open("/etc/fake-parameters.json"))
found = [{"Name": n, "Value": saved[n.rsplit("/", 1)[1]]} for n in names if n.rsplit("/", 1)[1] in saved]
print(json.dumps({"Parameters": found}))
EOF
install -m 755 "$work/aws" /usr/bin/aws
python3 - > "$parameters" <<'EOF'
import json, secrets
print(json.dumps({"DJANGO_SECRET_KEY": secrets.token_hex(40), "POSTGRES_PASSWORD": "ci-only"}))
EOF

# ---------- 도구 ----------
title() { printf '\n== %s\n' "$1"; }
fail() {
  echo "FAILED: $1" >&2
  up-deploy --status >&2 || true
  exit 1
}
same() { [ "$1" = "$2" ] || fail "$3: expected '$2', got '$1'"; }
status() { up-deploy --status 2>/dev/null | sed -n "s/^$1: *//p"; }
refused() {  # 실패해야 하는 명령
  if "$@" > "$work/out" 2>&1; then fail "should fail: $*"; fi
}
says() { grep -q "$1" "$work/out" || { cat "$work/out"; fail "no message: $1"; }; }
wait_until() {
  for _ in $(seq 120); do
    if "$@" 2>/dev/null; then return; fi
    sleep 0.25
  done
  fail "timed out: $*"
}
# 실행 중인 버전, current, 배포 기록이 모두 이 버전이고 남은 파일이 없는지
runs() {
  same "$(status State)" OK "$2: state"
  same "$(status Running)" "$1" "$2: running version"
  same "$(status Current)" "$1" "$2: current"
  same "$(status Recorded)" "$1" "$2: recorded version"
  same "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/healthz)" 200 "$2: healthz"
  [ ! -e "$root/switching" ] || fail "$2: switching is left"
}
# 고친 버전을 만든다. 이름, 바탕이 되는 버전, 바꾸는 명령
variant() {
  git -C "$source" checkout -q -B "$1" "$2"
  (cd "$source" && eval "$3")
  git -C "$source" add -A
  git -C "$source" commit -q --allow-empty -m "$1"
  git -C "$source" rev-parse HEAD
}
is_switched_to() { [ -e "$root/switching" ] && [ "$(readlink "$root/current")" = "$root/releases/$1" ]; }
no_switching() { [ ! -e "$root/switching" ]; }
# 새 버전으로 전환한 순간에 배포를 강제로 끈다. 이름, SHA
kill_during_switch() {
  up-deploy "$1" > /dev/null 2>&1 &
  wait_until is_switched_to "$2"
  pkill -KILL -f "up-deploy $1"
  wait $! 2>/dev/null || true
}

no_response="sed -i 's#^HEALTH_PATH = .*#HEALTH_PATH = \"/nope\"#' backend/config/views.py"
redirect="sed -i 's#return HttpResponse(\"ok\".*#from django.http import HttpResponseRedirect; return HttpResponseRedirect(\"/x\")#' backend/config/views.py"
slow_start="printf '\ndef when_ready(server):\n    import time\n\n    time.sleep(6)\n' >> $tools/gunicorn.conf.py"

# 작업 중인 파일도 함께 시험하도록 지금 상태를 커밋한다.
first=$(variant first HEAD true)
second=$(variant second first true)
silent=$(variant silent first "$no_response")
moved=$(variant moved first "$redirect")
broken=$(variant broken first "echo 'raise RuntimeError' >> backend/config/urls.py")
slow=$(variant slow first "$slow_start")
git clone -q --bare "$source" "$root/repo.git"

# ---------- 처음 설치 ----------
title "처음 설치가 실패하면 폴더와 current를 남기지 않는다"
refused bash "$source/$tools/setup.sh" "$silent"
says "was removed"
[ ! -e "$root/current" ] && [ ! -L "$root/current" ] || fail "current is left"
same "$(ls "$root/releases")" "" "releases"
no_switching || fail "switching is left"
same "$(systemctl is-active united-pilates.service)" inactive "server"
same "$(status State)" "NOT RUNNING" "state"
refused up-deploy --rollback

title "처음 설치하다 강제로 꺼져도 같다"
kill_during_switch slow "$slow"
wait_until no_switching
[ ! -L "$root/current" ] || fail "current is left"
same "$(ls "$root/releases")" "" "releases"

title "커밋 SHA로 다시 설치한다"
up-deploy "$first"
runs "$first" "first install"

# ---------- 배포 ----------
title "켜지지 않는 버전은 되돌리고 지운다"
refused up-deploy broken
says "Nothing was changed"
runs "$first" "broken"
refused up-deploy silent
runs "$first" "silent"
refused up-deploy moved
says "answered 302"
runs "$first" "moved"
for sha in "$broken" "$silent" "$moved"; do [ ! -e "$root/releases/$sha" ] || fail "failed release is left"; done

title "동시에 배포할 수 없다"
up-deploy slow > /dev/null 2>&1 &
wait_until is_switched_to "$slow"
refused up-deploy second
says "Another deployment"
wait $!
runs "$slow" "slow"
up-deploy --rollback
runs "$first" "rollback"

title "전환 중에 강제로 꺼지면 이전 버전으로 돌아간다"
kill_during_switch slow "$slow"
wait_until no_switching
wait_until [ "$(status State)" = OK ]
runs "$first" "killed"
grep -q "interrupted *$slow" "$root/deploys.log" || fail "no interrupted record"

title "성공을 확정한 직후에 꺼지면 기록을 마저 남긴다"
up-deploy second
line=$(tail -n 1 "$root/deploys.log")
systemctl stop united-pilates-recover.path
for left in "기록하기 전" "기록한 뒤"; do
  if [ "$left" = "기록하기 전" ]; then sed -i '$d' "$root/deploys.log"; fi
  echo "confirmed $line" > "$root/switching"
  up-deploy --recover
  same "$(grep -Fxc "$line" "$root/deploys.log")" 1 "$left"
  runs "$second" "$left"
done
systemctl start united-pilates-recover.path

title "자동 복구도 실패하면 알리고, 원인을 고친 뒤 배포하면 풀린다"
variant silent2 second "$no_response" > /dev/null
mv "$parameters" "$parameters.off"  # Parameter Store를 읽지 못하는 상황
echo "started $second $silent silent" > "$root/switching"
wait_until test -e "$root/NEEDS-ATTENTION"
wait_until systemctl --quiet is-failed united-pilates-recover.service
same "$(status State)" "NEEDS ATTENTION" "state"
no_switching || fail "it would retry forever"
grep -q "sudo up-deploy $second" "$root/NEEDS-ATTENTION" || fail "no instructions"
mv "$parameters.off" "$parameters"
up-deploy "$second"
runs "$second" "fixed by hand"

title "DB와 API는 따로 확인한다"
up-check | tee "$work/out"
says "Server process *OK"
says "NOT CHECKED"

printf '\nAll server tests passed.\n'
