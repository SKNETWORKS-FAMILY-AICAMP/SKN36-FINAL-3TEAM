#!/usr/bin/python3
"""이 버전의 폴더와 가상환경에서, 설정을 환경변수로 넣고 명령을 실행한다. 예: with_env.py gunicorn ...

settings.env의 값에 Parameter Store의 값을 덮어쓴다. 비밀 값은 디스크에 저장하지 않는다.
서버에 처음부터 있는 Python 3.9로 실행하므로 다른 패키지를 쓰지 않는다.
"""

import json
import os
import pwd
import subprocess
import sys
from pathlib import Path

REGION = "ap-southeast-2"
PARAMETER_PATH = "/united-pilates/dev/app/"
# current가 다른 버전으로 바뀌어도, 켜진 서버는 처음에 켠 버전의 폴더를 계속 쓴다.
RELEASE = Path(__file__).resolve().parents[3]
SETTINGS_FILE = Path(__file__).resolve().parent / "settings.env"

REQUIRED = ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD")
# Parameter Store에서 읽는 값은 이것뿐이다. 02-server.yaml의 서버 권한도 같은 이름만 허용한다.
# 이름을 추가하면 두 곳을 함께 고친다. DJANGO_DEBUG나 PATH처럼 서버의 동작을 바꾸는 값은 넣지 않는다.
ALLOWED = (
    *REQUIRED,
    "POSTGRES_HOST",
    "TEST_DATA_HOST",
    "TEST_DATA_DB",
    "ALLOWED_HOSTS",
    "ADMIN_HOSTS",
    "SITES_READY",  # 값은 up-check만 본다.
    "OTP_ENCRYPTION_KEYS",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_CALLBACK_URL",
    "GOOGLE_ALLOWED_ACCOUNTS",
    "EMAIL_SENDER",
    "EMAIL_FROM",
    "EMAIL_ALLOWED_RECIPIENTS",
    "RECORDING_STORAGE",
    "RECORDING_BUCKET",
)


def read_file(path):
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def read_parameter_store():
    """ALLOWED의 이름만 요청한다. 아직 만들지 않은 값은 건너뛴다."""
    values = {}
    for start in range(0, len(ALLOWED), 10):  # 한 번에 10개까지 요청할 수 있다.
        names = [PARAMETER_PATH + name for name in ALLOWED[start : start + 10]]
        command = ["/usr/bin/aws", "ssm", "get-parameters", "--region", REGION, "--with-decryption", "--output", "json"]
        result = subprocess.run([*command, "--names", *names], stdout=subprocess.PIPE, timeout=60)
        if result.returncode:  # 까닭은 aws가 stderr에 적는다. 값은 나오지 않는다.
            sys.exit("Could not read Parameter Store.")
        for item in json.loads(result.stdout)["Parameters"]:
            name = item["Name"][len(PARAMETER_PATH) :]
            if item["Name"] in names:
                values[name] = item["Value"]
    return values


def check_server():
    """STEP 3의 setup.sh로 만든 서버에는 마이그레이션 계정과 새 up-deploy가 없다. 배포하기 전에 여기서 멈춘다."""
    try:
        pwd.getpwnam("united-pilates-migrate")
    except KeyError:
        sys.exit("This server is too old for this version. Create the server stack again (infra/aws/README.md).")


def main():
    check_server()
    values = {**read_file(SETTINGS_FILE), **read_parameter_store()}
    missing = [name for name in REQUIRED if not values.get(name)]
    if missing:
        sys.exit(f"Missing in Parameter Store under {PARAMETER_PATH}: {', '.join(missing)}")
    # 공용 서버에서는 개발 모드를 켤 수 없다. 켜면 오류 화면에 설정과 입력값이 나온다.
    if values.get("DJANGO_DEBUG") != "False":
        sys.exit("DJANGO_DEBUG must be False on this server.")
    backend = str(RELEASE / "backend")
    os.chdir(backend)
    path = f"{RELEASE / '.venv' / 'bin'}:/usr/bin:/bin"
    os.environ["PATH"] = path  # 아래 명령을 이 버전의 가상환경에서 찾는다.
    os.execvpe(sys.argv[1], sys.argv[1:], {**os.environ, **values, "PWD": backend})


if __name__ == "__main__":
    main()
