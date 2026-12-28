#!/bin/bash
# 서버 설치와 배포를 처음부터 끝까지 실행해 본다. AWS에는 연결하지 않는다.
# /opt와 systemd를 실제로 바꾸므로, 쓰고 버리는 Ubuntu 24.04에서만 실행한다. (.github/workflows/server.yml)
#   sudo UP_THROWAWAY_SERVER=yes bash infra/aws/server/test_server.sh
# shellcheck source=infra/aws/server/test_tools.sh
. "$(dirname "$0")/test_tools.sh"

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
says "server was not changed"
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
