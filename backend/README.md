# 백엔드 로컬 실행

Python 3.13과 uv를 사용합니다. 아래 명령은 프로젝트 루트에서 실행합니다.

```powershell
uv sync
$env:DJANGO_SECRET_KEY = uv run python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
uv run python backend/manage.py runserver 127.0.0.1:8000
```

## 화면 연동 확인

1. Django를 켜둔 상태로 별도 터미널에서 `frontend` 폴더로 이동해 `npm run dev`를 실행합니다.
2. `http://localhost:5173/api/health/`에서 `{"status":"ok"}`를 확인합니다.
3. `http://localhost:5173/`에서 **Ask AI**를 열고 질문을 보냅니다. `This is a test reply from Django.`가 표시되면 연결이 정상입니다.

## 챗봇 테스트 API

`POST /api/chat/`

요청 예시
```json
{"question": "What is Pilates?"}
```

응답 예시
```json
{"answer": "This is a test reply from Django.", "sources": []}
```

React는 Django의 CSRF 토큰을 받아 전송합니다. 현재 API는 DB 없이 예시 답변을 반환합니다. 실제 교재 검색과 출처 표시는 자료 확인 후 연동합니다. 첫 마이그레이션은 회원 모델과 `AUTH_USER_MODEL` 설정을 함께 확인한 뒤 진행합니다.