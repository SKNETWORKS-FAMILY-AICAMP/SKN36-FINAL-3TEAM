#!/bin/bash
# DB 연결과 실제 API를 확인한다. 데이터는 바꾸지 않는다: sudo up-check
set -euo pipefail
exec runuser -u united-pilates -- /opt/united-pilates/current/infra/aws/server/with_env.py python ../infra/aws/server/check.py
