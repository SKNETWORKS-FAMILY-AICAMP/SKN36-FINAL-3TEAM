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
bad_monitor=$(variant bad_monitor second "echo 'raise RuntimeError' > $tools/monitor.py; echo broken > $tools/united-pilates-monitor.timer")
no_monitor=$(variant no_monitor second "rm $tools/monitor.py $tools/united-pilates-monitor.*")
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

# ---------- 모니터링 ----------
title "상태와 로그를 보낸다"
same "$(systemctl is-active united-pilates-monitor.timer)" active "monitor timer"
curl -s -o /dev/null -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8000/kim?email=kim@example.com"
printf 'GET /kim HTTP/9\r\nkim: kim\r\n\r\n' > /dev/tcp/127.0.0.1/8000
sleep 1
monitored ServerOk=1 DeployOk=1
monitored ServerOk=1 DeployOk=1 OverdueRecordings=0
grep -q "Invalid request" "$sent-logs" || fail "no server log"
if grep -Eq "kim|127\.0\.0\.1" "$sent-logs"; then fail "personal data in the logs"; fi
if journalctl -u united-pilates.service | grep -E "kim(@|:)|ip=127"; then fail "personal data on the server"; fi

title "서버의 로그에서 정해진 모양의 줄만 CloudWatch로 보낸다"
python3 - "$sent-logs" <<'EOF' || fail "the log filter is wrong"
import json, sys
lines = [event["message"].split(" ", 2)[2] for line in open(sys.argv[1]) for event in json.loads(line)]
print(f"{lines.count('<hidden>')} of {len(lines)} lines are hidden")
for text in ["Listening at", "Booting worker", " GET /healthz 200 ", " GET /<id> ", "Started united-pilates.service", "ServerOk=1"]:
    assert any(text in line for line in lines), text
EOF

title "로그만 보내지 못하거나 거절되면 실패로 세고, 고치면 0이 되며 빠진 로그가 없다"
for broken in down refused; do
  curl -s -o /dev/null -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8000/healthz"
  touch "/etc/fake-logs-$broken"
  systemctl start united-pilates-monitor.service
  monitored ServerOk=1 DeployOk=1 MonitorFailures=1
  rm "/etc/fake-logs-$broken"
  monitored ServerOk=1 MonitorFailures=1  # 지난번의 실패
  monitored ServerOk=1 MonitorFailures=0
done
healthz=$(journalctl -u united-pilates.service -o cat | grep -c " GET /healthz ")
same "$(grep -o " GET /healthz " "$sent-logs" | wc -l)" "$healthz" "sent health checks"

title "실행하다 꺼져도 다음에 알린다"
python3 -c 'import json, sys; s = json.load(open(sys.argv[1])); s["running"] = True; json.dump(s, open(sys.argv[1], "w"))' \
  /var/lib/united-pilates-monitor/state.json
monitored ServerOk=1 MonitorFailures=1
monitored ServerOk=1 MonitorFailures=0

title "CloudWatch로 보내지 못하면 다음에 이어서 보내고, 서버는 그대로다"
pid=$(systemctl show -p MainPID --value united-pilates.service)
touch /etc/fake-cloudwatch-down
systemctl start united-pilates-monitor.service
rm /etc/fake-cloudwatch-down
monitored ServerOk=1
python3 - "$sent-logs" <<'EOF' || fail "logs were lost or sent twice"
import json, sys
lines = [event["message"] for line in open(sys.argv[1]) for event in json.loads(line)]
assert len(lines) == len(set(lines)) and any("AccessDenied" in line for line in lines)
EOF
same "$(systemctl show -p MainPID --value united-pilates.service)" "$pid" "server"

title "실패한 배포를 알리고, 다음 배포가 성공하면 풀린다"
refused up-deploy silent
monitored ServerOk=1 DeployOk=0
up-deploy "$second"
monitored ServerOk=1 DeployOk=1

title "서버가 멈추면 알린다"
systemctl stop united-pilates.service
monitored ServerOk=0 DeployOk=0
systemctl start united-pilates.service

title "모니터링이 고장 난 버전도 배포되고, 되돌리면 모니터링도 돌아온다"
up-deploy bad_monitor
runs "$bad_monitor" "bad_monitor"
if systemctl start united-pilates-monitor.service; then fail "monitor.py should fail"; fi
runs "$bad_monitor" "monitor.py failed"
up-deploy --rollback
runs "$second" "rollback"
monitored ServerOk=1 DeployOk=1

title "모니터링이 없는 예전 버전에서도 알림이 계속된다"
up-deploy no_monitor
runs "$no_monitor" "no_monitor"
same "$(systemctl is-active united-pilates-monitor.timer)" active "monitor timer"
monitored ServerOk=1 DeployOk=1
up-deploy --rollback
runs "$second" "rollback"

title "DB와 API는 따로 확인한다"
up-check | tee "$work/out"
says "Server process *OK"
says "NOT CHECKED"

printf '\nAll server tests passed.\n'
