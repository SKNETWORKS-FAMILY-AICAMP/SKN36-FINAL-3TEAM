#!/bin/bash
# manage.py를 지금 버전의 서버와 같은 설정과 권한으로 실행한다. 예: sudo up-manage check
# DB 구조는 바꿀 수 없다. 마이그레이션은 up-deploy --migrate로 한다.
set -euo pipefail
exec runuser -u united-pilates -- /opt/united-pilates/current/infra/aws/server/with_env.py python manage.py "$@"
