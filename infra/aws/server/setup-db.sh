#!/bin/bash
# 개발 DB와 DB 계정을 만든다: sudo up-setup-db
# 관리 계정의 비밀번호를 입력하므로 Django 서버와 다른 계정으로 실행한다.
set -euo pipefail
exec runuser -u united-pilates-migrate -- /opt/united-pilates/current/infra/aws/server/with_env.py python ../infra/aws/server/setup_db.py
