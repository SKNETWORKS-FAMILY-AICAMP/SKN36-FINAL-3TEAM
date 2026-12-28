# test_server.sh와 test_database.sh가 함께 쓰는 준비와 도구
# shellcheck shell=bash disable=SC2034
set -euo pipefail
if [ "${UP_THROWAWAY_SERVER:-}" != yes ] || [ -e /opt/united-pilates ]; then
  echo "Run this only on a throwaway server." >&2
  exit 2
fi

root=/opt/united-pilates
tools=infra/aws/server
work=$(mktemp -d)
source=$work/source
cp -R "$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)" "$source"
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
