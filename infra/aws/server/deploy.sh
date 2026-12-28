#!/bin/bash
# 서버의 코드를 바꾼다.
#   sudo up-deploy dev         브랜치, 태그, 또는 40자리 커밋 SHA를 배포
#   sudo up-deploy --rollback  바로 전에 성공한 버전으로 되돌리기
#   sudo up-deploy --status    실행 중인 버전, 배포 기록, 문제가 있는지
#   up-deploy --recover는 서버가 저절로 실행한다. 끊긴 배포를 마저 처리한다.
#
# 커밋마다 releases/<커밋 SHA>에 코드와 가상환경을 함께 새로 만들고, 준비가 끝나면 current만 바꾼다.
# 실행 중인 버전의 폴더는 바꾸지 않으므로, 되돌리면 이전 코드와 그때의 가상환경이 그대로 돌아온다.
set -euo pipefail
export HOME=/root
umask 022
export UV_PYTHON_INSTALL_DIR=/opt/united-pilates/python UV_COMPILE_BYTECODE=1

root=/opt/united-pilates
repo=$root/repo.git
releases=$root/releases
history=$root/deploys.log
switching=$root/switching
attention=$root/NEEDS-ATTENTION
keep=5
tools=infra/aws/server

current_sha() { basename "$(readlink "$root/current" 2>/dev/null)" 2>/dev/null || true; }

# 시각(UTC), 결과, 커밋 SHA, 요청한 이름
history_line() { printf '%s %-11s %s %s\n' "$(date -u +%FT%TZ)" "$1" "$2" "$3"; }
record() { history_line "$@" >> "$history"; }

# 성공한 배포를 차례로 쌓고 되돌린 것은 뺀다. 맨 아래 줄이 지금 버전, 그 위가 바로 전 버전이다.
successful_versions() {
  if [ ! -e "$history" ]; then return; fi
  awk '$2 == "deployed" && $3 != done[n] { done[++n] = $3 } $2 == "rolled-back" && n > 1 { n-- }
    END { for (i = 1; i <= n; i++) print done[i] }' "$history"
}

find_commit() {
  if [[ $1 =~ ^[0-9a-f]{40}$ ]] && git -C "$repo" cat-file -e "$1^{commit}" 2>/dev/null; then
    echo "$1"
  else
    git -C "$repo" -c gc.auto=0 fetch --quiet origin "$1" &&
      git -C "$repo" rev-parse 'FETCH_HEAD^{commit}'
  fi
}

# 새 버전을 따로 준비한다. 지금 실행 중인 버전에는 영향이 없다.
prepare() {
  local sha=$1 dir=$releases/$1 python
  if [ ! -e "$dir/RELEASE" ]; then
    mkdir -p "$dir"
    git -C "$repo" -c tar.umask=0022 archive "$sha" | tar -x -C "$dir"
    chmod 755 "$dir/$tools"/{*.sh,with_env.py}
    python=$(cat "$dir/$tools/python-version")
    (cd "$dir" && uv sync --quiet --locked --no-dev --python "$python" --managed-python)
    sync -f "$dir"  # 전원이 갑자기 꺼져도 덜 쓴 폴더를 완성된 것으로 보지 않게 한다.
    printf 'commit=%s\npython=%s\nuv=%s\n' "$sha" "$python" "$(uv --version | cut -d' ' -f2)" > "$dir/RELEASE"
  fi
  # 바꾸기 전에 설정과 코드를 읽어 본다. DB에는 연결하지 않는다.
  runuser -u united-pilates -- "$dir/$tools/with_env.py" python manage.py check
  runuser -u united-pilates -- "$dir/$tools/with_env.py" gunicorn --check-config --config "../$tools/gunicorn.conf.py" config.wsgi
}

# 준비된 버전으로 바꾸고 다시 켠다. /healthz가 200이어야 성공이다.
activate() {
  local dir=$releases/$1
  ln -sfn "$dir" "$root/current.new" &&
    mv -T "$root/current.new" "$root/current" &&
    cp "$dir/$tools"/united-pilates* /etc/systemd/system/ &&
    systemctl daemon-reload &&
    systemctl enable --quiet united-pilates.service united-pilates-cleanup.timer united-pilates-recover.path &&
    systemctl restart united-pilates.service &&
    systemctl start united-pilates-cleanup.timer &&
    is_healthy
}

# 정확히 200일 때만 켜진 것으로 본다. 302 같은 다른 응답은 실패다.
is_healthy() {
  local status
  status=$(curl -sS --noproxy 127.0.0.1 --max-time 10 --retry 10 --retry-delay 1 --retry-connrefused \
    -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/healthz) || true
  if [ "$status" != 200 ]; then
    echo "/healthz answered ${status:-nothing}, not 200." >&2
    return 1
  fi
}

# ---------- 전환 중 표시 ----------
# switching은 전환하는 동안에만 있는 파일이다. 배포가 강제로 꺼지거나 서버가 재부팅되면 남고,
# united-pilates-recover.path가 이를 보고 up-deploy --recover를 실행한다.
#   started <이전 SHA 또는 -> <새 SHA> <요청한 이름>   아직 성공하지 않음: 이전 버전으로 되돌린다
#   confirmed <배포 기록 한 줄>                       성공함: 기록을 마저 남긴다
save_switching() {
  echo "$1" > "$switching.new"
  sync "$switching.new"
  mv "$switching.new" "$switching"
  sync -f "$root"
}

# 성공을 확정한다. 어느 줄에서 꺼져도 recover가 이어서 마치므로 실행 중인 버전과 기록이 어긋나지 않는다.
finish() {
  if ! grep -Fxqs "$1" "$history"; then echo "$1" >> "$history"; fi
  # 되돌릴 때는 새 버전이 아니라 이 파일을 쓴다. 새 버전의 스크립트가 고장 나도 되돌릴 수 있다.
  install -m 755 "$root/current/$tools/deploy.sh" "$root/deploy.sh.new"
  mv "$root/deploy.sh.new" "$root/deploy.sh"
  rm -f "$attention"
  sync -f "$root"
  rm -f "$switching"
}

# ---------- 되돌리기 ----------
# 사람이 봐야 하는 상태를 남긴다. 다음 배포가 성공하면 지워진다.
need_attention() {
  cat > "$attention" <<EOF
$(date -u +%FT%TZ) $1
Expected version: $old
Failed version:   $new
What to do:
  1. sudo journalctl -u united-pilates -n 50
  2. If settings or AWS access were wrong, fix them first.
  3. sudo up-deploy $old
  4. If it still fails, create the server again (infra/aws/README.md).
EOF
  cat "$attention" >&2
}

# 처음 설치하다 실패했다. 돌아갈 버전이 없으므로 설치하기 전으로 만든다.
undo_first() {
  systemctl disable --quiet --now united-pilates.service united-pilates-cleanup.timer
  rm -f "$root/current"
  if [ -n "$new" ]; then rm -rf "${releases:?}/$new"; fi
  rm -f "$switching"
  echo "The first version did not start and was removed. Nothing is running. Try again with up-deploy." >&2
}

# 이전 버전으로 되돌리고, 실패한 버전의 폴더를 지운다.
go_back() {
  if [ "$old" = - ]; then
    undo_first
    return
  fi
  echo "Going back to $old." >&2
  if ! activate "$old"; then
    record failed "$old" restore
    return 1
  fi
  record restored "$old" "$name"
  if [ "$new" != "$old" ]; then rm -rf "${releases:?}/$new"; fi
  rm -f "$attention" "$switching"
}

# 바꾼 뒤에 실패하거나 접속이 끊겨 멈추면 실행된다.
restore() {
  local code=$?
  trap '' HUP INT TERM
  set +e
  journalctl -u united-pilates.service -n 20 --no-pager
  echo "The new version did not start." >&2
  record failed "$new" "$name"
  # 서버가 재부팅되는 중이면 되돌리지 못한다. switching이 남으므로 다시 켜진 뒤 recover가 한 번 더 한다.
  go_back
  exit $((code ? code : 1))
}

# 전환하던 배포가 끝맺지 못하고 사라졌을 때 마저 처리한다.
recover() {
  local step rest old new name
  if [ ! -e "$switching" ]; then return; fi
  read -r step rest < "$switching" || true
  if [ "$step" = confirmed ]; then
    finish "$rest"
    echo "A finished deployment was recorded: $rest"
    return
  fi
  read -r old new name <<< "$rest"
  echo "An interrupted deployment of $new was found."
  record interrupted "$new" "$name"
  if ! go_back; then
    need_attention "Automatic recovery failed. The server may be down."
    rm -f "$switching"  # 끝없이 반복하지 않는다.
    return 1
  fi
}

# 준비하다 멈춘 폴더에는 RELEASE가 없다.
remove_unfinished() {
  local dir
  for dir in "$releases"/*/; do
    if [ -d "$dir" ] && [ ! -e "$dir/RELEASE" ]; then rm -rf "$dir"; fi
  done
}

# 전환하기 전에 실패했다. 이번에 새로 만든 폴더만 지운다.
cancel() {
  if [ "$is_new" = yes ]; then rm -rf "${releases:?}/$new"; fi
  if [ "$old" = - ]; then
    echo "Not installed. Nothing is running." >&2
  else
    echo "Nothing was changed. The running version is still $old." >&2
  fi
}

# 지금 버전과 최근에 준비한 버전 몇 개만 남긴다. 지운 버전도 같은 SHA로 다시 만들 수 있다.
remove_old_releases() {
  local dir kept=0
  while read -r dir; do
    if [ "$dir" = "$new" ] || [ "$dir" = "$old" ]; then continue; fi
    kept=$((kept + 1))
    if [ $kept -gt $((keep - 2)) ]; then rm -rf "${releases:?}/$dir"; fi
  done < <(ls -1t "$releases")
}

# 실제로 켜져 있는 버전. current나 기록이 아니라 실행 중인 프로그램의 폴더를 본다.
running_sha() {
  local pid
  pid=$(systemctl show -p MainPID --value united-pilates.service)
  if [ "${pid:-0}" != 0 ]; then basename "$(dirname "$(readlink "/proc/$pid/cwd")")"; fi
}

# 실행 중인 버전, current, 마지막 성공 기록이 모두 같아야 정상이다. 아니면 종료 코드가 1이다.
show_status() {
  local running current recorded state=OK
  running=$(running_sha)
  current=$(current_sha)
  recorded=$(successful_versions | tail -n 1)
  if [ -e "$switching" ]; then
    state="DEPLOYING, or an interrupted deployment"
  elif [ -e "$attention" ]; then
    state="NEEDS ATTENTION"
  elif [ -z "$running" ]; then
    state="NOT RUNNING"
  elif [ "$running" != "$current" ] || [ "$running" != "$recorded" ]; then
    state="MISMATCH. Run: sudo up-deploy <commit>"
  fi
  printf 'State:    %s\nRunning:  %s\nCurrent:  %s\nRecorded: %s\n' "$state" "${running:--}" "${current:--}" "${recorded:--}"
  if [ -e "$root/current/RELEASE" ]; then cat "$root/current/RELEASE"; fi
  if [ -e "$history" ]; then tail -n 10 "$history"; fi
  if [ -e "$attention" ]; then cat "$attention"; fi
  [ "$state" = OK ]
}

main() {
  local result
  if [ $# -ne 1 ]; then
    echo "Usage: up-deploy <branch, tag or commit> | --rollback | --status" >&2
    exit 2
  fi
  if [ "$1" = --status ]; then
    show_status
    exit
  fi

  # 한 번에 하나만 배포한다. 끝나거나 중간에 꺼지면 잠금은 저절로 풀린다.
  exec 9> /run/lock/united-pilates-deploy.lock
  if [ "$1" = --recover ]; then
    flock 9  # 진행 중인 배포가 끝날 때까지 기다린다. 제대로 끝났으면 할 일이 없다.
    recover
    exit
  fi
  if ! flock --wait 2 9; then
    echo "Another deployment is running." >&2
    exit 1
  fi
  recover || true  # 되돌리지 못했어도 새 배포로 고칠 수 있다.
  mkdir -p "$releases"
  remove_unfinished

  name=$1
  old=$(current_sha)
  old=${old:--}
  if [ "$name" = --rollback ]; then
    result=rolled-back
    new=$(successful_versions | tail -n 2 | head -n 1)
    if [ -z "$new" ] || [ "$new" = "$old" ]; then
      echo "There is no earlier version." >&2
      exit 1
    fi
  else
    result=deployed
    new=$(find_commit "$name")
  fi

  echo "Preparing $new"
  is_new=no
  if [ ! -e "$releases/$new/RELEASE" ]; then is_new=yes; fi
  trap cancel EXIT
  trap 'exit 1' HUP INT TERM
  prepare "$new"
  trap restore EXIT
  save_switching "started $old $new $name"
  activate "$new"
  trap '' HUP INT TERM
  save_switching "confirmed $(history_line "$result" "$new" "$name")"
  trap - EXIT
  finish "$(cut -d' ' -f2- "$switching")"
  remove_old_releases
  echo "Running $new"
  echo "Only the server process was checked. Run up-check for the database and the API."
}

main "$@"
