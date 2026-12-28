#!/bin/bash
# 새 서버에 한 번 실행한다. 02-server.yaml이 서버를 만들 때 자동으로 실행한다.
# 저장소는 미리 /opt/united-pilates/repo.git에 받아 두어야 한다.
set -euo pipefail
export HOME=/root
umask 022

UV_VERSION=0.11.32
here=$(cd "$(dirname "$0")" && pwd)

# Django를 실행하는 계정과 DB 구조를 바꾸는 계정. 로그인할 수 없고, 코드와 설정을 바꿀 수 없다.
# 계정이 다르므로, Django 서버가 뚫려도 마이그레이션할 때 입력한 비밀번호를 읽을 수 없다.
for user in united-pilates united-pilates-migrate; do
  id "$user" &>/dev/null || useradd --system --no-create-home --shell /sbin/nologin "$user"
done

# uv. 내려받은 파일이 공식 파일과 같은지 확인한다.
case $(uname -m) in
  aarch64) uv_sha=4d4fa08d95b06642e5800df6a22bd71455f23f988269e18da2847971d8c0bf31 ;;
  x86_64) uv_sha=aab924fd522efd06f1c5f3b93a243864fc453132c94b2dc49f1371b528a4b967 ;;
esac
uv_name=uv-$(uname -m)-unknown-linux-gnu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 5 -o "$work/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/$uv_name.tar.gz"
echo "$uv_sha  $work/uv.tar.gz" | sha256sum --check --quiet
tar -xzf "$work/uv.tar.gz" -C "$work"
install -m 755 "$work/$uv_name/uv" /usr/bin/uv

# RDS가 진짜 우리 DB인지 확인할 인증서. 비밀 파일이 아니다.
mkdir -p /etc/united-pilates
curl -fsSL --retry 5 -o /etc/united-pilates/rds-ca.pem \
  https://truststore.pki.rds.amazonaws.com/ap-southeast-2/ap-southeast-2-bundle.pem

# 서버 로그는 디스크에 14일만 둔다. 개발 환경의 기준이다.
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nMaxRetentionSec=14day\nSystemMaxUse=1G\n' > /etc/systemd/journald.conf.d/united-pilates.conf
systemctl restart systemd-journald

# 서버에 접속해서 쓰는 명령. up-deploy는 마지막으로 성공한 배포가 남긴 파일이고, 나머지는 지금 버전의 파일이다.
install -m 755 "$here/deploy.sh" /opt/united-pilates/deploy.sh
ln -sfn /opt/united-pilates/deploy.sh /usr/bin/up-deploy
for name in manage check setup-db; do
  ln -sfn "/opt/united-pilates/current/infra/aws/server/$name.sh" "/usr/bin/up-$name"
done

# 첫 배포가 중간에 꺼져도 정리할 수 있게, 끊긴 배포를 처리하는 기능을 먼저 켠다.
cp "$here"/united-pilates-recover.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet --now united-pilates-recover.path

up-deploy "$1"
