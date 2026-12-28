#!/bin/bash
# manage.py를 지금 버전의 서버와 같은 설정과 권한으로 실행한다. 예: sudo up-manage migrate
set -euo pipefail
exec runuser -u united-pilates -- /opt/united-pilates/current/infra/aws/server/with_env.py python manage.py "$@"
