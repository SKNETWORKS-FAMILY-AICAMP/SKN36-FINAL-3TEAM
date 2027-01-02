# API 연동 규격

화면과 서버가 주고받는 요청과 응답의 기준입니다. 로그인, 동의, 보관, 탈퇴의 이유와 자세한 규칙은 각 정책 문서를 봅니다.

- ✅ 확정 정책 / 🟡 추천, 확인 후 확정 / ⬜ 협의 필요 / LATER 이번 범위 제외
- **표시가 없는 주소, 필드 이름, HTTP 코드는 모두 🟡입니다.**
- **확정된 공통 정책(✅)이 가장 우선입니다.** 이미 만든 코드가 이 문서와 다르면, 문서나 코드를 한쪽에서 바꾸지 말고 먼저 협의합니다.

| 무엇을 찾나요? | 어디 |
|---|---|
| 주소, 데이터 형식, 목록, 오류 | 1장 |
| 누가 어떤 API를 쓸 수 있나 | 2장 |
| 로그인, Google 가입, 동의, 언어 | 3장 |
| 마이페이지, 연습 기록 | 4장 |
| 녹음 제출, 분석 상태, 재시도 | 5장 |
| 탈퇴와 취소 | 6장 |
| 관리자 로그인, 회원, 탈퇴 처리 | 7장 |
| 다른 기능 담당이 정할 API | 8장 |
| 협의할 것, 확인 목록 | 9장, 10장 |

## 1. 공통 규격

| 항목 | 기준 | 상태 |
|---|---|---|
| 기본 주소 | `/api/v1`. 아래 표의 주소 앞에 붙이고, 끝에 `/`를 붙이지 않음. 개발 테스트용 API는 8장 | ✅ |
| 요청하는 곳 | 회원 웹과 관리자 웹이 각자 자기 주소의 `/api`로 요청 | 🟡 |
| 데이터 | UTF-8 JSON. 녹음 제출만 `multipart/form-data` | 🟡 |
| 이름 | JSON은 `motionId`, DB는 `motion_id` | 🟡 |
| ID | 모두 문자열. `attemptId`는 서버가 만든 UUID | 🟡 |
| `motionId` 형식 | 예: `mat-001`. [backend.md](backend.md) 4장 | 🟡 |
| 시간 | ISO 8601 UTC. 예: `2026-12-22T04:00:00Z` | ✅ UTC, 🟡 형식 |
| 화면 표시, 날짜별 집계 | `Australia/Sydney` | ✅ |
| 날짜만 있는 값 | 서버가 시드니 날짜로 계산해 보냄. 예: `2026-12-22` | 🟡 |
| 점수 | 0~100 정수. 없으면 `null` | 🟡 |
| 언어 | `en` / `ko` / `zh` | ✅ 언어, 🟡 값 |
| 난이도 `level` | `beginner` / `intermediate` / `advanced` | 🟡 |
| 분석 상태 `status` | `queued` / `processing` / `completed` / `deferred` / `failed` | ✅ |
| 회원 확인 | 서버가 로그인 정보로 확인. 화면이 보낸 회원 번호, 권한, 점수는 믿지 않음 | ✅ 본인 확인, 🟡 방법 |
| CSRF | `POST`, `PATCH`, `PUT`, `DELETE`에 `X-CSRFToken` 헤더. 로그인 전에 보내는 요청도 같음 | ✅ |
| Mock | 실제 API와 이름, 타입, 상태, 오류가 같음. 실제 회원 정보는 쓰지 않음 | 🟡 |

- 로그인하면 CSRF 토큰이 바뀝니다. 저장해 두지 말고 요청할 때마다 `csrftoken` 쿠키에서 읽습니다.
- 응답에 비밀 값, S3 파일 위치, AI 모델 이름, 프롬프트 버전을 넣지 않습니다.
- 모든 응답에 `Cache-Control: private, no-store`를 붙입니다. 회원 정보가 브라우저나 중간 서버에 저장되지 않게 합니다. (🟡)
- 아래 요청 표의 필드는 "선택"이라고 쓰지 않으면 모두 필수입니다.

### 목록

`page`(number, 기본 1)와 `pageSize`(number, 기본 20, 최대 100)로 요청합니다.

```json
{ "items": [], "page": 1, "pageSize": 20, "total": 0 }
```

### 오류

✅ `code`, `message`, `details` 3개로 통일합니다.

```json
{
  "code": "CONSENT_REQUIRED",
  "message": "Required consent is missing.",
  "details": { "kinds": ["terms", "privacy"] }
}
```

- 화면은 `code`를 보고 회원 언어로 안내합니다. `message`는 개발자용입니다.
- `details`는 더 알려 줄 것이 없으면 `null`입니다.
- 비밀 값, 개인정보, 서버 오류 내용 전체를 넣지 않습니다.

| HTTP | `code` | 뜻 | 화면이 할 일 |
|---|---|---|---|
| 400 | `VALIDATION_ERROR` | 입력 형식이 틀림. `details`에 필드 이름 | 해당 칸에 안내 |
| 401 | `AUTH_REQUIRED` | 로그인하지 않았거나 만료됨 | 시작 화면. 관리자는 관리자 로그인 |
| 401 | `INVALID_CREDENTIALS` | 로그인 정보가 틀림. 무엇이 틀렸는지 구분하지 않음 | 지금 화면에서 안내 |
| 403 | `ACCOUNT_DELETION_PENDING` | 탈퇴 중 | "탈퇴 중" 화면 |
| 403 | `CONSENT_REQUIRED` | 약관·개인정보 동의 필요 | 약관 동의 화면 |
| 403 | `RECORDING_CONSENT_REQUIRED` | 녹음 동의 필요 | 녹음 동의 창 |
| 403 | `REAUTH_REQUIRED` | 탈퇴 전 본인 확인 필요 | 본인 확인 |
| 403 | `OTP_REQUIRED` | OTP를 아직 통과하지 않음 | OTP 입력 |
| 403 | `OTP_LOCKED` | OTP를 여러 번 틀려 잠김. 새로 등록해야 함 | 서버 담당에게 문의하라고 안내 |
| 403 | `CSRF_FAILED` | CSRF 토큰이 없거나 틀림 | 쿠키를 다시 받아 1번만 다시 요청 |
| 403 | `FORBIDDEN` | 권한 없음 | 안내 |
| 404 | `NOT_FOUND` | 없거나 남의 데이터. 구분하지 않음 | 안내 |
| 409 | `CONSENT_VERSION_CHANGED` | 동의 문구가 바뀜 | 새 문구를 다시 표시 |
| 409 | `INVALID_STATE` | 지금 상태에서 할 수 없음 | 새로 조회 |
| 409 | `RETRY_NOT_AVAILABLE` | 다시 분석할 수 없음 | 새로 조회하고 이유 표시 |
| 409 | `DELETION_ALREADY_STARTED` | 삭제가 시작돼 취소할 수 없음 | 안내 |
| 413 | `FILE_TOO_LARGE` | 파일이 너무 큼 | 다시 녹음 |
| 413 | `REQUEST_TOO_LARGE` | 녹음 파일이 아닌 요청 본문이 너무 큼(2.5MB 초과) (🟡) | 안내 |
| 422 | `INVALID_AUDIO`, `AUDIO_TOO_LONG` | 읽을 수 없거나 정해진 형식이 아닌 음성, 120초 초과 | 다시 녹음 |
| 429 | `RATE_LIMITED` | 횟수 초과. 가능하면 `Retry-After` 헤더 | 기다리라고 안내 |
| 500 | `SERVER_ERROR` | 서버 오류 | 다시 시도 안내 |
| 503 | `TEMPORARILY_UNAVAILABLE` | 지금 요청을 받을 수 없음 | 다시 시도 안내 |

- 각 API에는 **그 API에서 특별히 확인할 오류만** 적습니다. 400, 429, 500과 권한 오류는 모든 API에서 나올 수 있습니다.
- 분석을 접수한 뒤 실패한 것은 HTTP 오류가 아닙니다. 조회는 200이고 `status`가 `failed`입니다.

## 2. 접근 권한

서버는 로그인 → 탈퇴 중 → 약관 동의 순서로 확인합니다. (✅)

| 권한 | 누구 |
|---|---|
| 누구나 | 로그인하지 않아도 됨 |
| 로그인 | 로그인한 회원. 탈퇴 중이거나 약관에 동의하지 않은 회원도 포함 |
| 동의 전 가능 | 탈퇴 중이 아닌 회원. 약관에 동의하지 않아도 됨 |
| 회원 | 약관에 동의했고 탈퇴 중이 아닌 회원 |
| 관리자 | 관리자 권한이 있고 OTP를 통과함 (✅) |

상태별로 쓸 수 있는 API는 아래뿐입니다. 근거는 [security.md](security.md) 2장, 4장, 7장입니다.

| 상태 | 쓸 수 있는 API | 나머지 요청 |
|---|---|---|
| 로그인 전 | "누구나" | 401 `AUTH_REQUIRED` |
| 탈퇴 중 | "누구나", "로그인" | 403 `ACCOUNT_DELETION_PENDING` |
| 약관 동의 전 | "누구나", "로그인", "동의 전 가능" | 403 `CONSENT_REQUIRED` |
| 녹음 동의가 없거나 철회함 | 위 상태에 따른 권한은 그대로. **녹음을 쓰는 기능은 모두 불가** | 403 `RECORDING_CONSENT_REQUIRED` |
| 관리자 OTP 전 | OTP 제출, 관리자 로그아웃 | 403 `OTP_REQUIRED` |

녹음을 쓰는 기능은 아래와 같습니다. 새 기능이 녹음이나 전사문을 외부 AI로 보내면 여기에 추가합니다.

- 녹음 제출, 다시 분석
- 판정 보류 확인 뒤 다시 평가 (⬜ 5장)
- 챗봇 음성 질문 (⬜ 8장)

동의를 철회하면 전에 저장한 녹음도 재생할 수 없습니다. 오류는 403이 아니라 `canPlay: false`와 404입니다. 다시 동의하면 남아 있는 녹음만 재생할 수 있습니다. 기관이 정할 때까지의 임시 기준입니다. (🟡) 문구의 새 버전에 아직 동의하지 않은 것은 철회가 아니므로 재생할 수 있습니다.

정식 API는 Django REST Framework(DRF)로 만듭니다. (✅) 아래는 `backend/config/api.py`에서 한 번에 처리하므로 API마다 따로 만들지 않습니다.

- 로그인 전 요청에도 CSRF를 검사합니다. API에서 `authentication_classes`를 비우면 이 검사가 빠지므로 비우지 않습니다.
- 로그인하지 않은 요청에는 403이 아니라 401을 보냅니다.
- 회원 정보를 바꾸는 API는 `with auth.lock_request(self):` 안에서 저장합니다. 저장하기 직전에 세션과 권한을 다시 확인합니다.
- 기본 권한은 "회원"입니다. 다른 권한이 필요한 API만 `permission_classes`에 적습니다. 아래 표의 이름은 `backend/accounts/auth.py`에 있습니다.
- 오류는 `ApiError(409, "INVALID_STATE")`처럼 보내면 1장의 형식이 됩니다.

| 권한 | 적을 이름 |
|---|---|
| 누구나 | `AllowAny` (DRF) |
| 로그인 | `LoggedIn` |
| 동의 전 가능 | `BeforeConsent` |
| 회원 | 적지 않음 (`Member`) |

관리자 API는 `APIView` 대신 `backend/accounts/admin_auth.py`의 `AdminView`로 만들고, 주소는 `/admin/`으로 시작합니다. 권한을 적지 않으면 OTP까지 통과한 관리자만 쓸 수 있고, 응답하기 직전에 권한을 다시 확인합니다. 저장하는 API는 `with admin_auth.lock_request(self):` 안에서 저장하고, 조회한 것도 `admin_auth.save_log()`로 활동 기록에 남깁니다. 기록하지 못하면 내용을 보내지 않습니다.

## 3. 로그인, 동의, 설정

정책: [security.md](security.md) 1장, 4장

| Method | 주소 | 하는 일 | 권한 |
|---|---|---|---|
| GET | `/auth/csrf` | CSRF 쿠키 받기 | 누구나 |
| POST | `/auth/login` | UP ID/PW 로그인 | 누구나 |
| POST | `/auth/logout` | 지금 기기 로그아웃 | 로그인 |
| GET | `/auth/session` | 회원 상태 | 로그인 |
| POST | `/auth/google/start` | Google 로그인 시작 | 누구나 |
| GET | `/auth/google/callback` | Google 결과 받기. 화면이 부르지 않음 | 누구나 |
| GET | `/auth/google/signup` | Google 가입 대기 중인지 확인 | 누구나 |
| POST | `/auth/google/signup` | 동의하고 가입 완료 | 누구나. 가입 대기 중일 때만 성공 |
| DELETE | `/auth/google/signup` | 가입 그만두기 | 누구나 |
| GET | `/consents/current` | 지금 동의 문구 | 누구나 |
| POST | `/consents` | 동의 저장 | 동의 전 가능 |
| GET | `/me/consents` | 내 동의 상태 | 회원 |
| POST | `/me/consents/recording_ai/withdraw` | 녹음 동의 철회 | 회원 |
| PATCH | `/me/settings` | 언어 변경 | 동의 전 가능 |

`GET /auth/csrf`와 `POST /auth/logout`은 요청 필드가 없고 204를 보냅니다.

### 회원 상태

`GET /auth/session`, `POST /auth/login`, `PATCH /me/settings`가 모두 이 모양을 보냅니다.

```json
{
  "user": {
    "id": "12",
    "displayName": "Sample",
    "memberType": "student",
    "loginMethod": "up",
    "language": "en"
  },
  "deletionPending": false,
  "requiredConsents": ["terms", "privacy"],
  "recordingConsentValid": false
}
```

| 필드 | 타입 | 뜻 |
|---|---|---|
| `user` | object 또는 null | 탈퇴 중이면 `null` |
| `user.memberType` | string | `student` UP 수강생 / `general` 일반 회원 |
| `user.loginMethod` | string | `up` / `google`. 탈퇴할 때 본인 확인 방법을 고르는 데 씀 |
| `deletionPending` | boolean | 탈퇴 중이면 `true` |
| `requiredConsents` | string[] | 동의가 필요한 약관. 없으면 `[]` |
| `recordingConsentValid` | boolean | 녹음 동의가 유효한지 |

- 탈퇴 중이면 `user`는 `null`, `requiredConsents`는 `[]`, `recordingConsentValid`는 `false`로 보냅니다. 화면은 `GET /me/deletion`을 이어서 부릅니다.
- 앱을 열 때와 로그인한 뒤에는 [frontend.md](frontend.md) 2장의 순서대로 이동합니다.

### `POST /auth/login`

| 요청 필드 | 타입 |
|---|---|
| `username` | string |
| `password` | string |

- 응답: 200, 회원 상태
- `username`은 150자, `password`는 128자까지 받습니다. (🟡)
- 오류: 401 `INVALID_CREDENTIALS` (Google 회원, 관리자, 쓸 수 없는 계정도 같음), 429 `RATE_LIMITED`. 429에는 다시 시도할 수 있을 때까지의 초를 `Retry-After` 헤더로 보냅니다. 서버가 접속 IP를 알 수 없으면 503 `TEMPORARILY_UNAVAILABLE`입니다.

### Google 로그인과 가입

아래는 추천입니다. (🟡) 보안 기준은 [security.md](security.md) 1장에 있습니다.

| Method, 주소 | 요청 | 응답 |
|---|---|---|
| `POST /auth/google/start` | HTML 폼. 아래 표 | 302, Google 화면 |
| `GET /auth/google/callback` | Google이 보냄 | 302. 이동할 곳은 아래 표 |
| `GET /auth/google/signup` | 없음 | 200, 가입 대기 상태 |
| `POST /auth/google/signup` | 아래 표 | 201, 회원 상태 |
| `DELETE /auth/google/signup` | 없음 | 204. 가입을 그만두고 가입 대기를 지움 |

#### 시작

| `POST /auth/google/start` 요청 필드 | 타입 | 뜻 |
|---|---|---|
| `csrfmiddlewaretoken` | string | CSRF 토큰 |
| `next` | string, 선택 | 로그인 뒤 이동할 화면 |

- `fetch`로 부르지 않습니다. Google 화면으로 이동해야 하기 때문입니다.
- `next`는 **서버에 적어 둔 회원 웹 경로와 같을 때만** 씁니다. 다른 사이트 주소, `//`로 시작하는 주소, 목록에 없는 경로는 버리고 `/my`로 이동합니다.
- 쓸 수 있는 경로: `/my`, `/my/history`, `/content`, `/practice`, `/search`, `/settings`, `/help`
- `next`는 이동할 화면일 뿐입니다. 로그인이나 본인 확인이 됐다는 근거로 쓰지 않습니다.
- 이미 로그인한 회원이 부르면 Google로 보내지 않고 `/my`로 이동합니다. 다른 계정으로 바뀌는 것을 막습니다.

| 콜백 결과 | 이동 |
|---|---|
| 이미 회원 | `next` 또는 `/my` |
| 처음 온 사람 | 서버에 가입 대기 상태를 저장하고 `/signup/terms` |
| 처음 온 사람인데 이메일이 인증되지 않음 | `/login?error=google_unverified` (✅ 거절, 🟡 값) |
| 처음 온 사람인데 Gmail이나 Google Workspace의 이메일이 아님 | `/login?error=google_external` (🟡 값). 이메일 소유권을 따로 확인하는 기능이 생기기 전까지 거절 |
| 취소, 오류, 로그인할 수 없는 계정 | `/login?error=google` |

- 화면은 위의 세 값만 안내 문구로 바꾸고, 나머지 값은 무시합니다. 주소에 이메일을 넣지 않습니다.
- 이미 회원이면 Google 고유 번호(`sub`)로 찾으므로 이메일이 바뀌어도 로그인됩니다. 저장한 이메일을 바꾸는 기준은 [security.md](security.md) 1장에 있습니다.

#### 가입 대기 확인

`GET /auth/google/signup` 응답 200. 서버가 세션에 저장한 가입 대기 상태를 확인해서 보냅니다.

```json
{ "pending": true, "displayName": "Sample", "email": "sample@example.com" }
```

가입 대기 중이 아니면 `pending`은 `false`, 나머지는 `null`입니다. 가입 대기는 30분 뒤에 끝나고, 그 뒤에는 가입할 수 없습니다. (🟡) DB에서 지워지는 때는 [security.md](security.md) 1장에 있습니다. 서버에 Google 설정이 없으면 `POST /auth/google/start`는 `/login?error=google`로 이동합니다.

`/signup/terms` 화면은 아래 순서로 확인합니다. **401만 보고 Google 신규 가입으로 판단하지 않습니다.**

| 순서 | 확인 | 화면 |
|---|---|---|
| 1 | `GET /auth/google/signup`의 `pending`이 `true` | Google 가입 동의 |
| 2 | `GET /auth/session`이 200이고 `deletionPending`이 `true` | "탈퇴 중" |
| 3 | `GET /auth/session`이 200이고 `requiredConsents`가 있음 | UP 첫 로그인, 재동의 |
| 4 | `GET /auth/session`이 200이고 둘 다 아님 | 마이페이지 |
| 5 | `GET /auth/session`이 401 | 로그인 화면 |

#### 가입 완료

| `POST /auth/google/signup` 요청 필드 | 타입 |
|---|---|
| `language` | string |
| `consents` | `{ kind: string, version: string, agreed: true }[]`. 약관과 개인정보 둘 다 |

- 가입이 끝나기 전에는 회원이 없습니다. 회원과 동의는 한 번에 저장하고, 가입 대기 상태는 지웁니다.
- 이름과 이메일은 요청으로 받지 않고 서버가 Google에서 받은 값을 씁니다.
- 오류: 409 `INVALID_STATE` (가입 대기 중이 아니거나 시간이 지남, 이미 가입됨), 400 `VALIDATION_ERROR` (필수 동의가 빠짐), 409 `CONSENT_VERSION_CHANGED`

### `GET /consents/current`

| 요청(query) | 타입 |
|---|---|
| `language` | string |
| `kind` | string, 선택. `terms` / `privacy` / `recording_ai`. 없으면 모두 |

응답 200

```json
{
  "items": [
    { "kind": "terms", "version": "v1", "language": "en", "content": "..." }
  ]
}
```

- 오류: 503 `TEMPORARILY_UNAVAILABLE` (약관이나 개인정보 문구, 또는 `kind`로 고른 문구가 등록되지 않음) (🟡)

### `POST /consents`

약관 첫 동의, 재동의, 녹음 동의에 모두 씁니다. 여러 동의를 배열로 한 번에 보냅니다. (🟡 팀 확인 필요)

| 요청 필드 | 타입 |
|---|---|
| `language` | string. 동의할 때 본 언어 |
| `consents` | `{ kind: string, version: string, agreed: true }[]` |

- 응답: 200, 내 동의 상태. 동의 시각은 서버가 정합니다.
- 서버는 배열 전체를 먼저 확인하고 한 번에 저장합니다. 하나라도 잘못됐으면 아무것도 저장하지 않습니다. (🟡)
- `agreed`는 `true`만 받습니다. 같은 `kind`가 두 번 있으면 400입니다. (🟡)
- 오류: 409 `CONSENT_VERSION_CHANGED`. 예전 버전은 저장하지 않습니다.

### `GET /me/consents`

응답 200. `terms`, `privacy`, `recording_ai` 3개를 모두 보냅니다. 아래는 1개만 적은 예입니다.

```json
{
  "items": [
    {
      "kind": "recording_ai",
      "valid": true,
      "agreedVersion": "v1",
      "currentVersion": "v1",
      "agreedAt": "2026-12-22T04:00:00Z",
      "withdrawnAt": null
    }
  ]
}
```

동의한 적이 없으면 `agreedVersion`, `agreedAt`, `withdrawnAt`이 `null`입니다. 등록된 문구가 없으면 `currentVersion`도 `null`입니다.

### `POST /me/consents/recording_ai/withdraw`

- 요청 필드: 없음
- 응답: 200, 내 동의 상태. 이미 철회했어도 200입니다.
- 진행 중인 분석과 저장된 데이터의 처리는 [security.md](security.md) 4장, 9장을 따릅니다.

### `PATCH /me/settings`

| 요청 필드 | 타입 |
|---|---|
| `language` | string |

- 응답: 200, 회원 상태

## 4. 마이페이지와 연습 기록

계산 규칙: [database.md](database.md) 6장

| Method | 주소 | 하는 일 | 권한 |
|---|---|---|---|
| GET | `/me/dashboard` | 점수, 잔디, 이어서 하기 | 회원 |
| GET | `/practice/attempts` | 내 연습 기록 | 회원 |
| GET | `/practice/attempts/{attemptId}` | 연습 1개의 상태와 결과 | 회원, 본인 것만 |
| GET | `/practice/attempts/{attemptId}/recording-url` | 보관된 녹음 재생 주소 | 회원, 본인 것만 |
| GET | `/practice/attempts/{attemptId}/recording?token=...` | 위 주소가 가리키는 녹음 소리 | 회원, 본인 것만 |

### `GET /me/dashboard`

요청 필드는 없습니다. 응답 200

```json
{
  "highestScore": 90,
  "latestScore": 82,
  "recentFiveAverage": 84,
  "recentFiveCount": 5,
  "streakDays": 3,
  "timeZone": "Australia/Sydney",
  "activity": [{ "date": "2026-12-22", "count": 2 }],
  "resume": { "motionId": "mat-001", "level": "beginner" }
}
```

| 필드 | 타입 | 뜻 |
|---|---|---|
| `highestScore`, `latestScore` | number 또는 null | 전체 기간 최고, 가장 최근 완료 기록 |
| `recentFiveAverage` | number 또는 null | 최근 완료 기록 5개까지의 평균. 반올림한 정수 |
| `recentFiveCount` | number | 평균에 쓴 기록 수. 0~5 |
| `streakDays` | number | 연속 연습 일수 |
| `activity` | array | 최근 12주 제출 횟수. 실패·보류도 세고 다시 분석은 세지 않음. 0회인 날도 포함해 날짜순으로 보냄. ⬜ 시작일과 주 경계는 협의. 정하기 전에는 오늘까지 84일 |
| `resume` | object 또는 null | 가장 최근에 제출한 동작과 난이도 |

- 최근 점수와 최근 5회는 같은 기준(제출 시각)으로 정렬합니다. (🟡)
- 완료 기록이 없으면 점수 3개는 `null`, `recentFiveCount`는 0입니다.
- 이어서 할 동작이 없어졌거나 숨겨졌을 때의 처리는 ⬜ 콘텐츠 담당과 협의합니다.

### `GET /practice/attempts`

요청(query)은 `page`, `pageSize`입니다. 1장의 범위를 벗어나면 400입니다. 모든 상태를 최신순으로 보냅니다. 응답 200

```json
{
  "items": [
    {
      "attemptId": "9e2d7d61-6ce5-471c-8f78-ccd2e94273af",
      "motionId": "mat-001",
      "level": "beginner",
      "status": "completed",
      "overallScore": 82,
      "saveOriginal": true,
      "canPlay": true,
      "createdAt": "2026-12-22T04:00:00Z"
    }
  ],
  "page": 1,
  "pageSize": 20,
  "total": 1
}
```

- 목록에서는 필드를 생략하지 않습니다. 완료되지 않았으면 `overallScore`가 `null`입니다.
- `canPlay`는 원본이 보관됐고 지금 재생할 수 있을 때만 `true`입니다. 조건은 5장 "저장 선택과 녹음 보관"에 있습니다.
- 동작 이름과 영상 주소를 어디서 가져올지는 ⬜ 콘텐츠 담당과 협의합니다.
- 화면은 동작 목록을 이 응답과 따로 부릅니다. 동작 이름을 받지 못해도 기록과 점수는 보여 주고, 이름 자리에 `motionId`를 표시합니다. 이때 "이어서 하기"는 누를 수 없습니다. (🟡)

### `GET /practice/attempts/{attemptId}/recording-url`

요청 필드는 없습니다. 응답 200

```json
{ "url": "/api/v1/practice/attempts/.../recording?token=...", "expiresAt": "2026-12-22T04:05:00Z" }
```

- 응답에 `Cache-Control: no-store`를 붙입니다.
- 주소는 5분 동안 열립니다. (🟡) 화면은 저장해 두지 않고 재생할 때마다 새로 받습니다.
- `url`은 우리 서버의 주소입니다. 화면은 `token`을 직접 만들지 않고 받은 주소를 그대로 씁니다. (🟡)
- 오류: 404 `NOT_FOUND`. 남의 녹음, 임시 파일, 만료·삭제된 파일, 녹음 동의를 철회한 회원이 모두 같습니다. 503 `TEMPORARILY_UNAVAILABLE` (저장소에 연결할 수 없거나, 권한이 없거나, 저장소가 다른 DB의 것임)

### `GET /practice/attempts/{attemptId}/recording?token=...`

녹음 소리를 보냅니다. (🟡) 응답은 JSON이 아니라 WAV(`audio/x-wav`)이고 `Cache-Control: no-store`를 붙입니다.

- 요청마다 로그인, 탈퇴, 녹음 동의 철회, 본인 녹음, 만료를 다시 확인합니다. 주소를 받은 뒤에 하나라도 바뀌면 거절합니다.
- `Range`로 일부만 요청하면 206으로 그 부분만 보냅니다. 소리의 앞뒤를 옮길 때 브라우저가 씁니다. 범위가 틀리면 416입니다.
- 오류: 401 `AUTH_REQUIRED`(로그아웃), 403 `ACCOUNT_DELETION_PENDING`(탈퇴 중), 404 `NOT_FOUND`(만료된 주소, 다른 회원, 다른 연습, 동의 철회), 503 `TEMPORARILY_UNAVAILABLE`

## 5. 녹음 제출과 분석

처리 순서와 중복 방지: [backend.md](backend.md) 6장. 파일 보관: [database.md](database.md) 5장

⬜ **녹음·AI 평가 담당자가 확인하기 전까지 이 장의 주소와 필드는 확정하지 않습니다.** 평가 기준의 항목, 비중, 점수 계산은 [backend.md](backend.md) 6장에 있습니다. (🟡 파일럿 제안)

| Method | 주소 | 하는 일 | 권한 |
|---|---|---|---|
| POST | `/practice/attempts` | 녹음 제출 | 회원 + 녹음 동의 |
| GET | `/practice/attempts/{attemptId}` | 상태와 결과 | 회원, 본인 것만 |
| POST | `/practice/attempts/{attemptId}/retry` | 다시 분석 | 회원 + 녹음 동의, 본인 것만 |
| ⬜ | 판정 보류 확인, 다시 평가 | 담당자 결정 | - |
| ⬜ | 문장 듣기(TTS) | 담당자 결정 | - |

Discard는 제출 전에 화면에서 끝나므로 API가 없습니다. 점수나 전사문을 화면이 저장하는 API도 만들지 않습니다.

### `POST /practice/attempts`

| 요청 필드 | 타입 | 뜻 |
|---|---|---|
| `audio` | file | 녹음. 16kHz, 모노, 16비트 PCM WAV만. 120초, 12MiB(12,582,912바이트)까지 (🟡 형식과 크기. [backend.md](backend.md) 7장) |
| `motionId` | string | 동작 |
| `level` | string | 난이도 |
| `saveOriginal` | boolean | Save & get feedback은 `true`, Feedback only는 `false` |
| `requestKey` | string | 화면이 제출마다 만드는 고유 번호 |

응답 202

```json
{ "attemptId": "9e2d7d61-6ce5-471c-8f78-ccd2e94273af", "status": "queued" }
```

| 경우 | 응답 |
|---|---|
| 같은 `requestKey`로 같은 내용과 녹음을 다시 보냄 | 202, 처음 만든 `attemptId`와 지금 상태. 분석을 또 하지 않음 |
| 같은 `requestKey`인데 동작, 난이도, 저장 선택, 녹음 중 하나라도 다름 | 409 `INVALID_STATE`. 처음 연습은 그대로 |
| 같은 `requestKey`인데 처음 녹음이 지워졌거나 파일이 없어 비교할 수 없음 | 409 `INVALID_STATE`. `details`는 `{ "reason": "recording_unavailable", "attemptId": "..." }`. 길이가 같아도 같은 녹음으로 보지 않음 |
| 저장소에 연결할 수 없거나 녹음을 읽지 못함 | 503 `TEMPORARILY_UNAVAILABLE`. 잠시 뒤 같은 `requestKey`로 다시 보냄 |
| 녹음 동의가 없거나 철회함, 지금 문구 버전에 동의하지 않음 | 403 `RECORDING_CONSENT_REQUIRED` |
| 없거나 승인되지 않은 동작 | 400 `VALIDATION_ERROR` |
| 120초 초과 | 422 `AUDIO_TOO_LONG` |
| 읽을 수 없는 음성, 정해진 형식이 아닌 음성 | 422 `INVALID_AUDIO` |
| 12,582,912바이트보다 큰 파일 | 413 `FILE_TOO_LARGE` |

### `GET /practice/attempts/{attemptId}`

분석 중 화면과 피드백 화면이 같이 씁니다. 상태와 상관없이 늘 보내는 필드는 아래입니다.

| 필드 | 타입 | 뜻 |
|---|---|---|
| `attemptId`, `motionId`, `level`, `createdAt` | string | 연습 정보 |
| `status` | string | 분석 상태 |
| `rubricVersion` | string | 평가 기준 버전 |
| `runNo` | number | 실행 번호. 다시 분석할 때 보냄 (⬜) |
| `saveOriginal`, `canPlay` | boolean | 저장 선택, 재생 가능 여부 |
| `canRetry` | boolean | 다시 분석할 수 있는지. 서버가 판단 |
| `retryBlockedReason` | string 또는 null | 다시 분석할 수 없는 이유 |
| `recordingExpiresAt` | string 또는 null | 녹음이 삭제될 시각. 정해지지 않았으면 `null` |

상태마다 다른 필드는 `null`로 보내지 않고 **생략**합니다.

| `status` | `overallScore`, `criteria`, `correction` | `transcript` | `failureReason` | `canRetry` |
|---|---|---|---|---|
| `queued`, `processing` | 생략 | 생략 | 생략 | `false` |
| `completed` | 있음 | 있음 | 생략 | `false` |
| `deferred` | 생략 | 있음 | 생략 | 서버 판단 |
| `failed` | 생략 | 생략 | 있음 | 서버 판단 |

완료 응답 200

```json
{
  "attemptId": "9e2d7d61-6ce5-471c-8f78-ccd2e94273af",
  "motionId": "mat-001",
  "level": "beginner",
  "createdAt": "2026-12-22T04:00:00Z",
  "status": "completed",
  "rubricVersion": "v0.5-test",
  "runNo": 1,
  "overallScore": 87,
  "criteria": [
    { "key": "completeness", "score": 80, "reason": "..." },
    { "key": "accuracy", "score": 100, "reason": "..." },
    { "key": "structure", "score": 85, "reason": "..." },
    { "key": "teaching", "score": 70, "reason": "..." },
    { "key": "naturalness", "score": 100, "reason": "..." }
  ],
  "transcript": "...",
  "correction": "...",
  "saveOriginal": true,
  "canPlay": true,
  "canRetry": false,
  "retryBlockedReason": null,
  "recordingExpiresAt": null
}
```

- `criteria`의 항목은 평가 기준 버전마다 다를 수 있습니다. 화면은 `key`로 이름을 찾고, 모르는 `key`는 그대로 표시합니다. 예전 버전의 기록도 같은 모양으로 보냅니다. (🟡)
- `reason`은 한 문장, `correction`은 영어 한 문장입니다. (🟡)

실패 응답 200

```json
{
  "attemptId": "9e2d7d61-6ce5-471c-8f78-ccd2e94273af",
  "motionId": "mat-001",
  "level": "beginner",
  "createdAt": "2026-12-22T04:00:00Z",
  "status": "failed",
  "rubricVersion": "v0.5-test",
  "runNo": 1,
  "failureReason": "ai_error",
  "saveOriginal": true,
  "canPlay": false,
  "canRetry": true,
  "retryBlockedReason": null,
  "recordingExpiresAt": "2026-12-23T04:01:00Z"
}
```

| `failureReason` | 다시 분석 |
|---|---|
| `ai_error` | 녹음이 남아 있고 횟수가 남으면 가능 |
| `consent_outdated` | 새 문구에 동의하고 녹음과 횟수가 남아 있으면 가능 |
| `consent_withdrawn`, `account_deletion` | 불가 |

| `retryBlockedReason` | 화면 안내 ([frontend.md](frontend.md) 7장) |
|---|---|
| `in_progress` | 기다리기 |
| `account_deletion` | 다시 분석할 수 없음 |
| `consent_withdrawn` | 다시 동의하고 새로 녹음 |
| `recording_expired` | 다시 녹음 |
| `limit_reached` | 다시 녹음 |
| `consent_outdated` | 새 문구에 동의 |

- 이유가 여러 개면 위쪽 것을 보냅니다. `completed`면 `null`입니다.
- ⬜ 상태 조회 간격과 남은 재시도 횟수를 보낼지는 담당자와 협의합니다.

#### 저장 선택과 녹음 보관

✅ 정책은 [security.md](security.md) 5장, 파일을 옮기는 순서는 [database.md](database.md) 5장입니다. 응답에는 아래처럼 나타납니다.

| 상황 | `canPlay` | `recordingExpiresAt` |
|---|---|---|
| Save, `completed`, 원본 보관 성공. 다시 분석해서 완료된 것도 같음 | `true` | 보관 기간이 끝나는 시각. 기간 승인 전에는 `null` |
| Save, `completed`, 원본을 아직 옮기는 중이거나 옮기지 못함 | `false` | 정해진 시각이 있으면 그 시각, 없으면 `null` |
| 보관한 원본이 만료되거나 삭제됨 | `false` | `null` |
| Feedback only, `completed` | `false` | `null` |
| **Save를 골랐어도** `deferred`, `failed` | `false` | 처음 보류·실패한 때부터 24시간 뒤 |
| Feedback only, `deferred`, `failed` | `false` | 위와 같음 |
| 다시 분석했지만 또 실패 | `false` | 처음 정한 시각 그대로 |

- `canPlay`는 아래를 **모두** 만족할 때만 `true`입니다. `status`가 `completed`인 것만으로 켜지 않습니다.
  1. `status`가 `completed`이고 Save를 골랐음
  2. S3 보관 폴더에 원본 저장이 확인됨
  3. 삭제되지 않았고 만료 시각이 지나지 않음
  4. 녹음 동의를 철회한 상태가 아님 (🟡 임시 기준, 1장)
- 재생 주소를 만들기 직전에 S3에 파일이 있는지 다시 확인합니다. 없으면 404입니다. (🟡)
- `deferred`와 `failed`에서는 "24시간 후"라고 고정해서 쓰지 않고, `recordingExpiresAt`을 시드니 시각이나 남은 시간으로 바꿔 표시합니다. 시각이 지났거나 `null`이면 이 안내를 숨깁니다.
- 동의 철회나 탈퇴로 멈춘 경우의 삭제 시점은 [security.md](security.md) 4장, 7장을 따릅니다.

### `POST /practice/attempts/{attemptId}/retry`

⬜ 요청을 구분하는 방법은 녹음·AI 평가 담당자와 협의한 뒤 확정합니다. 아래는 추천입니다.

| 요청 필드 | 타입 | 뜻 |
|---|---|---|
| `runNo` | number | 화면이 마지막으로 조회한 실행 번호. 연습 조회 응답의 값을 그대로 보냄 |

| 경우 | 응답 | 분석 |
|---|---|---|
| `runNo`가 서버와 같고 다시 분석할 수 있음 | 202, 제출 응답과 같은 모양 | 실행 번호를 1 올리고 1번 실행 |
| `runNo`가 서버보다 작음. 두 번 눌렀거나 늦게 온 요청 | 202, 지금 상태 | 실행하지 않음. 횟수도 늘지 않음 |
| `runNo`가 서버보다 큼, 1보다 작음, 정수가 아님 | 400 `VALIDATION_ERROR`. `details`는 `{ "runNo": "invalid" }` | 실행하지 않음. 횟수도 늘지 않음 |
| 다시 분석할 수 없음 | 409 `RETRY_NOT_AVAILABLE` | 실행하지 않음 |
| 녹음 동의가 없거나 철회함, 지금 문구 버전에 동의하지 않음 | 403 `RECORDING_CONSENT_REQUIRED` | 실행하지 않음 |

- 서버는 `runNo`를 먼저 비교하고, 같을 때만 다시 분석할 수 있는지 확인합니다. 비교부터 실행 번호를 올릴 때까지 연습을 잠급니다. `attemptId`는 그대로입니다.
- 실행 번호는 이미 DB에 있는 값이라 새 칸이 필요 없습니다.

### 평가 결과 저장

화면용 API가 아닙니다. AI 평가는 Django 안에 있으므로 (🟡) 서버 안에서 연습 기록 기능의 저장 함수를 부릅니다. ⬜ 함수 이름과 형식은 담당자와 협의합니다.

| 넘길 때 | 넘길 값 |
|---|---|
| 항상 | 연습 번호, 실행 번호, 상태 |
| `completed` | 기준별 점수와 이유, 전사문, 교정 문장, 평가 기준 버전, STT 모델(`stt_model`), 평가 모델(`evaluation_model`), 프롬프트 버전(`prompt_version`) |
| `deferred` | 전사문, STT 모델(`stt_model`) |
| `failed` | 실패 이유 |

저장 함수는 `backend/practice/attempts.py`의 `save_result()`입니다. (🟡)

- 약속과 다른 값이면 아무것도 저장하지 않고 `InvalidResult` 오류를 냅니다. 부른 쪽은 `failed`로 다시 넘겨 분석을 끝냅니다.
- 종합 점수는 넘기지 않습니다. 저장 함수가 기준별 점수의 가중합으로 계산하고, 넘기면 `InvalidResult`입니다.
- 기준별 점수는 `key`, `score`(0~100 정수), `reason`이 모두 있어야 합니다. 그 버전의 항목이 빠지거나 겹치거나 모르는 항목이 있으면 `InvalidResult`입니다.
- 항목이 정해지기 전의 버전 `v0.1-test`만 예전 규칙대로 종합 점수를 받고 항목 이름은 확인하지 않습니다.
- ⬜ 전사문과 STT 모델은 전사문 테이블이 확정된 뒤에 받습니다. 그전에는 저장하지 않습니다.

저장 함수는 저장함(`saved`) / 이미 저장됨(`already_saved`) / 버림(`discarded`) 중 하나를 돌려줍니다. 버리는 조건은 [backend.md](backend.md) 6장, 저장할 칸은 [database.md](database.md) 5장을 따릅니다.

## 6. 탈퇴

정책: [security.md](security.md) 7장

| Method | 주소 | 하는 일 | 권한 |
|---|---|---|---|
| POST | `/me/deletion/email-code` | Google 회원에게 이메일 코드 보내기 | 동의 전 가능 |
| POST | `/me/deletion/reauth` | 본인 확인 | 동의 전 가능 |
| POST | `/me/deletion` | 탈퇴 요청 | 동의 전 가능 |
| GET | `/me/deletion` | 탈퇴 상태 | 로그인 |
| POST | `/me/deletion/cancel` | 탈퇴 취소 | 로그인 |

### 본인 확인 방법

| 회원 | 방법 | 상태 |
|---|---|---|
| UP | 비밀번호 | 🟡 |
| Google | 저장된 이메일로 6자리 코드. 소유권을 확인한 주소만 저장함 | ✅ |

Google 재로그인은 본인 확인으로 쓰지 않습니다. Google이 비밀번호를 다시 입력하게 하는 요청을 지원하지 않기 때문입니다.

### `POST /me/deletion/email-code`

요청 필드는 없습니다. 이메일 주소는 화면에서 받지 않습니다. 서버에 저장한 이메일 중 소유권을 확인한 주소로만 보냅니다. 응답 202

```json
{ "maskedEmail": "s***@example.com", "expiresAt": "2026-12-22T04:05:00Z" }
```

- 코드는 숫자 6자리이고 5분 동안 유효합니다. 새로 받으면 예전 코드는 쓸 수 없습니다. (🟡)
- 코드는 요청한 회원과 로그인 세션에 연결합니다. 다른 회원이나 다른 기기에서 보내면 틀린 코드로 처리합니다. (🟡)
- 60초 뒤부터 다시 받을 수 있습니다. 발송과 입력의 전체 횟수 제한은 [security.md](security.md) 7장을 따릅니다. (🟡)
- 서버에는 코드를 해시로만 저장하고 로그에 남기지 않습니다.
- 오류: 429 `RATE_LIMITED` (너무 자주 받음), 409 `INVALID_STATE` (UP 회원이거나 소유권을 확인한 이메일이 없음), 503 `TEMPORARILY_UNAVAILABLE` (이메일을 보내지 못했거나 이메일 설정이 없음)
- 보내지 못한 것도 발송 횟수에 셉니다. (🟡)
- 로그인하면서 저장된 이메일이 바뀌면 보낸 코드와 본인 확인 기록은 모두 무효입니다. 횟수는 그대로 셉니다.
- 소유권을 확인할 수 없는 이메일로 로그인하면 위와 같이 무효로 하고, 확인된 이메일로 다시 로그인할 때까지 409를 보냅니다. 화면은 코드 입력칸을 닫고 United Pilates 문의를 안내합니다.
- 이메일을 받을 수 없는 회원에게는 United Pilates에 문의하도록 안내합니다. (🟡)

### `POST /me/deletion/reauth`

| 요청 필드 | 타입 | 뜻 |
|---|---|---|
| `password` | string, UP 회원만 | 비밀번호 |
| `code` | string, Google 회원만 | 이메일로 받은 숫자 6자리 |

응답 200

```json
{ "reauthenticated": true, "expiresAt": "2026-12-22T04:05:00Z" }
```

| 오류 | 경우 |
|---|---|
| 400 `VALIDATION_ERROR` | 회원 종류에 맞는 필드가 없음 |
| 401 `INVALID_CREDENTIALS` | 비밀번호나 코드가 틀림, 코드가 만료됨 |
| 429 `RATE_LIMITED` | 실패 횟수를 넘음. 비밀번호는 로그인 실패와 합쳐서 셈. 코드는 5번 틀리면 새로 받아야 함. 하루 전체 횟수를 넘으면 새 코드로도 할 수 없음 (🟡) |

성공하면 서버 세션에 회원 번호와 확인 시각을 저장합니다. 5분 동안 유효하고 한 번만 씁니다. 코드도 한 번 쓰면 다시 쓸 수 없습니다. (🟡)

| 본인 확인 기록 | 다시 쓸 수 있는지 (🟡) |
|---|---|
| 탈퇴가 접수됨 | 없음. 기록이 세션과 함께 지워지고, 탈퇴를 취소해도 다시 확인해야 함 |
| 서버 오류로 접수하지 못함 | 5분 안에 같은 기기에서 다시 요청할 수 있음 |
| 5분이 지남, 다른 회원, 다른 기기 | 없음. 403 `REAUTH_REQUIRED` |

### `POST /me/deletion`

요청 필드는 없습니다. 서버가 본인 확인 기록을 확인합니다. 응답 202

```json
{
  "status": "received",
  "requestedAt": "2026-12-22T04:00:00Z",
  "scheduledAt": "2026-12-29T04:00:00Z",
  "canCancel": true,
  "language": "en"
}
```

- 응답을 보낸 뒤 모든 기기의 로그인이 끝납니다. 화면은 시작 화면으로 이동합니다.
- `scheduledAt`은 삭제를 **시작할 수 있는** 시각입니다. 삭제가 끝나는 시각으로 안내하지 않습니다.
- 오류: 403 `REAUTH_REQUIRED` (본인 확인 기록이 없거나, 다른 회원의 것이거나, 5분이 지남)

### `GET /me/deletion`

- 요청 필드: 없음
- 응답: 200, 위와 같은 모양. 탈퇴 요청이 없으면 `null`입니다.
- `language`는 "탈퇴 중" 화면의 언어입니다. 이때는 회원 상태의 `user`가 `null`이라 여기서 보냅니다.

### `POST /me/deletion/cancel`

- 요청 필드: 없음
- 응답: 200, 회원 상태(3장). `requiredConsents`가 있으면 약관 동의 화면으로 이동합니다. 탈퇴 요청이 없거나 이미 취소했어도 같습니다. (🟡)
- 오류: 409 `DELETION_ALREADY_STARTED`. 삭제가 시작되면 로그인도 끊기므로 401이 먼저 나올 수 있습니다.

## 7. 관리자

정책: [security.md](security.md) 2장, 3장, 7장

| Method | 주소 | 하는 일 | 권한 |
|---|---|---|---|
| POST | `/admin/auth/login` | 이메일·비밀번호 확인 | 누구나 |
| POST | `/admin/auth/otp` | OTP 확인 | 비밀번호를 통과한 관리자 |
| GET | `/admin/auth/session` | 로그인 상태 | 관리자 |
| POST | `/admin/auth/logout` | 로그아웃. 204 | 비밀번호를 통과한 관리자 |
| GET | `/admin/overview` | 운영 현황 집계 | 관리자 |
| POST | `/admin/members/search` | 회원 목록, 검색 | 관리자 |
| GET | `/admin/members/{userId}` | 회원 상세 | 관리자 |
| GET | `/admin/deletions` | 탈퇴 요청 목록 | 관리자 |
| GET | `/admin/deletions/{requestId}` | 탈퇴 요청 상세 | 관리자 |
| POST | `/admin/deletions/{requestId}/start` | 삭제 시작 | 관리자 |
| POST | `/admin/deletions/{requestId}/retry` | 실패한 항목만 다시 | 관리자 |

- 화면이 스스로 보내는 요청에는 `X-Background: 1` 헤더를 붙입니다.
- 로그인, 조회, 삭제 처리는 서버가 활동 기록에 남깁니다 ([database.md](database.md) 3장). 활동 기록을 보는 API는 만들지 않습니다.
- 전사문, 교정 문장, 녹음 재생 주소는 보내지 않습니다.

### 로그인

| 주소 | 요청 필드 | 응답 200 | 오류 |
|---|---|---|---|
| `/admin/auth/login` | `email` string, `password` string | `{ "otpRequired": true }` | 401 `INVALID_CREDENTIALS` (회원 계정도 같음), 429 |
| `/admin/auth/otp` | `code` string, 숫자 6자리 | 아래 | 401 `INVALID_CREDENTIALS`, 401 `AUTH_REQUIRED` (비밀번호를 통과한 지 5분이 지남), 403 `OTP_LOCKED`, 429, 503 |
| `/admin/auth/session` | 없음 | 아래 | 401 `AUTH_REQUIRED`, 403 `OTP_REQUIRED` |

```json
{ "admin": { "id": "1", "displayName": "Admin" }, "expiresAt": "2026-12-22T08:00:00Z" }
```

`expiresAt`은 최대 로그인 시간이 끝나는 시각입니다. `code`는 앞자리 0이 사라지지 않게 문자열로 보냅니다.

### `POST /admin/members/search`

이메일과 UP ID가 주소와 접속 로그에 남지 않게 검색 조건을 본문으로 받습니다. 저장하는 것은 없습니다. (🟡 주소와 방식)

| 요청 필드 | 타입 |
|---|---|
| `keyword` | string, 선택. 이메일이나 UP ID의 일부. 대소문자와 앞뒤 공백은 구분하지 않음. 254자까지 |
| `memberType` | string, 선택. `student` / `general` |
| `page`, `pageSize` | number, 선택 |

응답 200

```json
{
  "items": [
    {
      "userId": "12",
      "upId": null,
      "email": "sample@example.com",
      "memberType": "general",
      "joinedAt": "2026-12-22T04:00:00Z",
      "attemptCount": 8,
      "highestScore": 90,
      "latestScore": 82,
      "recentFiveAverage": 84,
      "deletionStatus": null
    }
  ],
  "page": 1,
  "pageSize": 20,
  "total": 1
}
```

- `upId`는 UP가 발급한 ID입니다. Google 회원은 `null`입니다. (✅ 표시·검색)
- UP 회원은 `email`이 `null`일 수 있습니다. 이때 화면은 `upId`로 회원을 구분합니다.
- `deletionStatus`는 탈퇴 요청이 없으면 `null`, 있으면 아래 `status`와 같은 값입니다.
- 최근에 가입한 회원부터 보냅니다. 조건에 맞는 회원이 없으면 200과 빈 `items`를 보냅니다. (🟡 순서)
- 관리자 계정과 권한을 해제한 예전 관리자 계정은 목록과 상세에 나오지 않습니다.
- 점수와 횟수는 마이페이지와 같은 방법으로 계산합니다 ([database.md](database.md) 6장).
- 탈퇴가 끝난 회원의 `upId`는 `null`입니다. ID를 서버가 임의의 값으로 바꾸기 때문입니다.
- 서버와 앞단 서버는 요청 본문을 로그에 남기지 않습니다. 활동 기록에도 검색어를 적지 않습니다.

### `GET /admin/overview`

요청 필드는 없습니다. 응답의 `date`는 집계 시점의 시드니 날짜(YYYY-MM-DD), `timeZone`은 `Australia/Sydney`입니다.

| 응답 필드 | PostgreSQL 집계 기준 |
|---|---|
| `enabledMembers` | 활성 상태의 수강생·일반 회원 계정, 관리자 제외 |
| `membersJoinedToday` | 시드니 자정부터 조회 시점까지 생성된 수강생·일반 회원 계정, 관리자 제외 |
| `practiceSubmissionsToday` | 같은 기간에 생성된 연습 제출 기록, 같은 제출의 재분석은 한 건으로 집계 |
| `unansweredInquiries` | 현재 답변 본문과 답변 시간이 모두 없는 문의 |

### `GET /admin/members/{userId}`

- 요청 필드: 없음
- 응답: 200, 목록의 한 항목과 같은 모양
- 오류: 404 `NOT_FOUND`. 없는 번호와 관리자 계정의 번호가 같습니다.

### `GET /admin/deletions`, `GET /admin/deletions/{requestId}`

목록 요청(query)은 `status`(string, 선택), `page`, `pageSize`입니다. 목록은 1장의 모양이고 취소한 요청도 넣어 최근 요청부터 보냅니다. (🟡 순서) 한 항목은 아래에서 `items`를 뺀 것입니다. 상세 응답 200

```json
{
  "requestId": "3",
  "userId": "12",
  "upId": null,
  "email": "sample@example.com",
  "status": "partial_failed",
  "requestedAt": "2026-12-22T04:00:00Z",
  "scheduledAt": "2026-12-29T04:00:00Z",
  "startedAt": "2026-12-30T01:00:00Z",
  "completedAt": null,
  "isDue": false,
  "canStart": false,
  "items": [
    { "item": "recording", "status": "failed", "tryCount": 1, "processedAt": "2026-12-30T01:00:05Z" },
    { "item": "practice", "status": "pending", "tryCount": 0, "processedAt": null }
  ]
}
```

| 필드 | 값 |
|---|---|
| `status` | `received` / `processing` / `partial_failed` / `completed` / `cancelled` |
| `items[].status` | `pending` / `success` / `failed` |
| `items[].item` | [database.md](database.md) 7장의 항목 |
| `isDue` | boolean. 접수 상태이고 7일이 지났는지. "처리할 요청"으로 표시할 때만 씀 (🟡) |
| `canStart` | boolean. 지금 삭제를 시작할 수 있는지. `isDue`가 `true`이고 삭제·보관 기준이 승인됐을 때만 `true`. **승인 전에는 항상 `false`** |

`completed`는 "내부 삭제 완료"로만 표시합니다.

### `POST /admin/deletions/{requestId}/start`, `/retry`

**삭제·보관 기준이 승인되기 전에는 상태와 상관없이 항상 409 `INVALID_STATE`, `details.reason`은 `not_approved`입니다.** (✅ 거절, 🟡 이유 값) 시도한 것만 활동 기록에 남기고 아무 데이터도 바꾸지 않습니다. `items`도 그전에는 항상 빈 배열입니다. 아래는 승인된 뒤의 형식입니다.

- 요청 필드: 없음
- 응답: 202, 위 상세와 같은 모양. 진행 상태는 상세를 다시 조회합니다.

| 오류 | 경우 |
|---|---|
| 409 `INVALID_STATE` | 7일이 지나지 않음, 이미 시작함, 취소됨, 다시 처리할 항목이 없음. `details.reason`에 `not_due` / `already_started` / `cancelled` / `nothing_to_retry` |
| 404 `NOT_FOUND` | 없는 요청 |

### 콘텐츠 저장의 오류

`GET`, `POST /admin/contents`, `PATCH /admin/contents/{motionId}`. `PATCH`는 보낸 항목만 바꿉니다.

| 오류 | 뜻 | 화면 |
|---|---|---|
| 503 `TEMPORARILY_UNAVAILABLE`, `details` 없음 | 저장하지 않았음 | 다시 시도 안내 |
| 503 `TEMPORARILY_UNAVAILABLE`, `details`는 `{ "save": "unconfirmed" }` | 저장을 요청했지만 반영됐는지 확인하지 못함 | 저장 여부를 확인하지 못했다고 안내. 다시 저장하기 전에 목록에서 지금 값을 읽음 |

500이나 연결 끊김도 저장됐을 수 있어 화면은 미확정으로 다룹니다. 수정 버전은 없어, 값을 읽은 뒤 저장하기 전에 다른 관리자가 바꾸면 덮어쓸 수 있습니다.

## 8. 다른 기능 담당이 정할 API

⬜ 주소와 JSON은 각 담당자가 정합니다. 1장과 2장의 공통 규칙만 같이 씁니다. "생각할 점"은 참고용입니다.

| 기능 | 정할 것 | 생각할 점 |
|---|---|---|
| 콘텐츠 목록, 상세, 영상 | `motionId`, 표시 이름, 영상 접근 방법, 없거나 숨긴 동작 처리 | 연습 기록에는 `motionId`만 남으므로 숨긴 동작의 이름도 조회할 수 있어야 함. 평가할 수 없는 동작은 녹음 전에 알 수 있어야 함 |
| 검색 | 검색어, 언어, 필터, 결과 종류, 이동할 동작 | 검색어를 외부 AI로 보내면 챗봇과 같은 [security.md](security.md) 6장 기준이 필요. 한국어·중국어 검색어로도 찾아지는지 확인 |
| 챗봇 | 앞 대화를 보내는 방법, 사용량 초과. 지금 응답은 [아래](#챗봇) | 대화를 서버에 저장하지 않으므로 앞 대화를 화면이 보낼지 결정. 답변의 링크는 실제로 있는 동작인지 서버가 확인 |
| 챗봇 음성 질문 | 음성을 글로 바꾸는 API | 녹음 동의가 필요. 녹음·AI 평가의 STT를 같이 쓸지 결정 |
| FAQ, 문의 | 조회, 제출, 답변, 상태 | 번역이 없는 FAQ는 영어로 보냄. 문의는 본인 것만 조회. 두 번 제출되지 않게 함 |
| 관리자 콘텐츠, FAQ, 문의 | 추가, 수정, 삭제 범위 | 활동 기록에 남김. 연습 기록이 있는 동작을 지우면 기록에서 이름을 찾을 수 없음 |
| 관리자 운영 현황 확장 | 이용 시간, AI/API 사용량과 비용 | 이용 시간의 기준과 실제 호출 계측·비용 산정 방식을 결정 |
| STT, 평가 | 보류 기준, 자동 재시도의 구현, 파일럿 제안인 값의 확정 | 브라우저마다 녹음 형식이 달라 화면이 WAV로 바꿔야 함. 외부 AI를 부르기 직전마다 동의를 확인. 점수가 빠지거나 0~100을 벗어난 결과를 걸러 냄 |
| 판정 보류 확인 | 전사문 수정 여부, 다시 평가하는 방법 | 수정할 수 있으면 말하지 않은 문장으로 점수를 올릴 수 있음. 재시도 횟수에 넣을지도 결정 |
| TTS | 읽을 문장을 넘기는 방법, 음성을 받는 방법 | 아무 문장이나 받으면 비용이 커질 수 있음. 저장한 음성도 탈퇴할 때 지울 대상인지 확인 |
| 탈퇴 삭제 함수 | 녹음, 문의, 챗봇 대화를 지우는 함수 | 여러 번 불러도 괜찮아야 함. 이미 없는 데이터는 성공으로 처리 |

### 콘텐츠 상세

`GET /api/v1/contents/{motionId}`

연습 기록에서 동작 이름과 영상 링크를 가져올 때 씁니다. 응답 200

```json
{
  "motionId": "reformer-001",
  "name": "Example motion",
  "apparatus": "reformer",
  "videoUrl": null,
  "source": {"title": "Synthetic notes", "edition": "Demo", "pageStart": 7, "pageEnd": 9}
}
```

- 영상이 없는 동작은 `videoUrl`이 `null`입니다.
- 동작이 없거나 비공개면 `404 NOT_FOUND`를 반환합니다. 출처를 공개한 상세 응답에만 `source`를 포함합니다.
- 관리자 콘텐츠 등록·수정에서 `sourcePageStart`, `sourcePageEnd`, `sourcePublished`로 쪽수와 출처 공개 여부를 지정합니다. 공개하려면 교재명·판본·쪽수가 모두 필요합니다. 쪽수는 양의 정수이며, 끝 쪽수는 시작 쪽수 이상이어야 합니다.

### 챗봇

`POST /api/v1/chat`

```json
{
  "question": "And the breathing?",
  "manual": "mat",
  "motionId": "mat-001",
  "listedMotionIds": ["mat-001", "mat-002"],
  "history": [{"question": "Example motion?", "answer": "The notes describe it."}]
}
```

| 이름 | 필수 | 뜻 |
|---|---|---|
| `question` | 예 | 앞뒤 공백을 뺀 100자까지 |
| `manual` | 예 | 찾을 교재. `mat` 또는 `reformer`. 고른 교재에서만 찾습니다. |
| `motionId` | 아니요 | 회원이 고른 동작이나 바로 앞에서 답한 동작 |
| `listedMotionIds` | 아니요 | 바로 앞에서 보여 준 동작 목록. 순서대로 70개까지 |
| `history` | 아니요 | 최근 문답 3개까지. `question`은 300자, `answer`는 2000자까지 |

서버는 대화를 저장하지 않습니다. 화면이 이어서 묻는 데 필요한 값만 함께 보냅니다.

응답 200

```json
{
  "answer": "The notes describe a check.",
  "sources": ["Synthetic notes · p. 2–3"],
  "motionLinks": [{"motionId": "mat-001", "name": "Example motion", "apparatus": "mat"}]
}
```

- 답변은 질문한 언어로 보냅니다. 화면은 답변과 출처를 번역하지 않고 그대로 보여 줍니다. (✅)
- `sources`와 `motionLinks`는 답변에 쓴 교재 내용으로 서버가 만듭니다. 교재에 없는 내용을 물으면 `sources`가 비어 있고 `motionLinks`가 없습니다. 답변에 동작 이름이 나와도 모델이 근거로 고르지 않았으면 붙이지 않습니다.
- 아래 `code`가 있으면 안내입니다. `CLARIFY`는 `answer`를 그대로 보여 주고, 나머지는 회원 설정 언어의 안내를 보여 줍니다.

| `code` | 뜻 | 함께 보내는 값 |
|---|---|---|
| `NO_EVIDENCE` | 모델이 답하지 않았거나, 한 번 다시 만든 답변도 검사를 통과하지 못함 | 없음 |
| `OFF_TOPIC` | 필라테스와 상관없는 질문이나 인사 | 없음 |
| `MEDICAL` | 통증, 부상, 임신, 질병처럼 의료 판단이 필요한 질문. 답하지 않음 | 없음 |
| `CLARIFY` | 뜻이 두 가지로 읽혀 되물음. `answer`는 질문한 언어의 질문 | 없음 |
| `CHOOSE_MOTION` | 이름이 맞는 동작이 여러 개. 고르면 같은 질문을 `motionId`와 함께 다시 보냄 | `choices` |
| `MOTION_LIST` | 조건에 맞는 동작 목록 | `motionLinks`, `sources`(교재 이름, 한 장의 동작뿐이면 장 이름도), 전체 수 `total` |

- `choices`의 형식은 `motionLinks`와 같습니다.
- 동작이 5개보다 많으면 화면은 5개만 먼저 보여 주고 나머지는 버튼으로 펼칩니다.
- 통증, 부상, 임신, 질병을 물으면 답하지 않고 의료 전문가와 상담하도록 안내합니다. 분명한 낱말은 모델을 부르기 전에 막고, 나머지는 모델이 질문을 읽고 가립니다.
- 모델에 연결하지 못하거나 교재가 저장되지 않았으면 503 `TEMPORARILY_UNAVAILABLE`입니다.

### 지금 있는 개발 테스트용 API

로컬 환경에서 화면과 Django의 연결 및 교재 검색을 확인합니다.

| Method | 주소 | 요청 | 성공 응답 200 |
|---|---|---|---|
| GET | `/api/health/` | 없음 | `{"status":"ok"}` |
| POST | `/api/chat/` | `{"question":"..."}` | `{"answer":"...","sources":["..."]}` |

- 챗봇은 로컬 `data/reformer/reformer_section_chunks.json`에서 동작명과 소제목 키워드로 교재 문단을 찾습니다. `sources`는 교재명·동작명·소제목·페이지를 담은 문자열 배열입니다.
- 근거를 못 찾으면 200과 안내 문구, 빈 `sources`를 반환합니다. 검색 파일이 누락되거나 읽을 수 없으면 503과 `{"error":"..."}`를 반환합니다.
- `/api/health/`는 CSRF 쿠키도 보냅니다. `/api/chat/`에는 `X-CSRFToken` 헤더가 필요합니다.
- 잘못된 JSON, 비어 있는 질문, 100자를 넘는 질문에는 400과 `{"error":"..."}`를 보냅니다.
- `/api/chat/`과 `/api/health/`는 지금 주소와 응답 형식을 그대로 유지합니다. 1장의 `/api/v1`과 공통 오류 형식은 정식 API에만 적용합니다. (✅)
- 운영 서버에서는 `/api/chat/` 테스트 API를 열지 않습니다. `DEBUG`가 꺼지면 404가 됩니다. (✅) `/api/health/`를 운영에 남길지는 배포 구성을 정할 때 협의합니다. (⬜)

### 로드밸런서 상태 확인

| Method | 주소 | 요청 | 성공 응답 200 |
|---|---|---|---|
| GET, HEAD | `/healthz` | 없음 | `ok` (글자) |

- 로드밸런서만 부릅니다. 화면은 쓰지 않습니다. (✅)
- 허용한 주소와 HTTPS를 확인하지 않는 유일한 주소입니다. 회원 정보, 쿠키, DB를 다루지 않고, 서버가 요청에 답하는지만 알려 줍니다. (✅)

LATER: 수강생 코드, Google 외 간편로그인, 강사 대시보드, 최근 30일 통계, 마케팅 동의

## 9. 협의할 것

| 항목 | 추천 | 협의할 기능 |
|---|---|---|
| 이미 만든 코드와 다른 주소, 필드 | ✅ 정책은 그대로 두고, 🟡 주소와 필드는 비교해서 하나로 맞춤 | 전체 |
| Google 시작, 가입 대기 | 3장 | 회원·기록 |
| 탈퇴 코드를 보낼 이메일 발송 서비스 | AWS SES 시드니 리전 | 회원·기록 |
| 잔디 시작일과 주 경계 | 오늘을 포함한 84일 | 회원·기록 |
| 5장 전체, 평가 결과 저장 함수 | 5장 | 녹음·AI 평가 |
| 다시 분석 요청을 구분하는 방법 | 실행 번호(`runNo`)로 비교 | 녹음·AI 평가 |
| 연습 기록에 표시할 동작 이름과 영상 링크 | 콘텐츠 API에서 `motionId`로 조회. 8장에 제안이 있음. 주소와 응답 형식은 협의 | 공통·콘텐츠 |
| 8장 전체 | 없음 | 각 기능 담당 |

기관 승인이 필요한 항목은 [security.md](security.md) 9장을 봅니다.

## 10. PR 전 확인

보안 항목은 [security.md](security.md) 10장에서 함께 확인합니다.

- [ ] 이미 있는 API의 주소와 필드를 협의 없이 바꾸지 않았다.
- [ ] Mock과 실제 API의 이름, 타입, 생략하는 필드가 같다.
- [ ] 로그인 전, 탈퇴 중, 약관 동의 전, 녹음 동의 철회에서 2장의 표대로 응답한다.
- [ ] (배포 전) 운영 서버에서 테스트용 챗봇 API가 열리지 않는다.
- [ ] 로그인하지 않은 요청은 403이 아니라 401이다.
- [ ] 로그인하지 않고 `/signup/terms`를 바로 열면 가입 화면이 아니라 로그인 화면으로 간다.
- [ ] `next`에 다른 사이트 주소를 넣으면 `/my`로 이동한다.
- [ ] 탈퇴 코드가 틀리거나 만료됐거나 이미 쓴 것이면 거절된다. 5번 틀리면 새로 받아야 한다.
- [ ] 본인 확인 없이 탈퇴 화면 주소를 바로 열어 요청하면 403 `REAUTH_REQUIRED`가 나온다.
- [ ] 이미 로그인한 회원이 Google 로그인을 시작해도 다른 계정으로 바뀌지 않는다.
- [ ] 이메일이 없는 UP 회원을 UP ID로 찾을 수 있다.
- [ ] Save를 골라도 실패하면 재생할 수 없고, 화면에 실제 삭제 시각이 나온다. 다시 실패해도 시각이 늘지 않는다.
- [ ] 평가가 완료돼도 원본을 S3에 보관하지 못했으면 `canPlay`가 `false`다.
- [ ] 분석 상태 5개의 응답이 5장의 표와 같다.
- [ ] 같은 제출과 재시도를 두 번 보내도 분석은 한 번만 실행된다.
- [ ] 서버보다 큰 `runNo`로 다시 분석하면 400이 나오고 횟수가 늘지 않는다.
- [ ] 완료 기록이 0개, 1~4개, 5개 이상일 때 마이페이지 점수가 맞다.
- [ ] 시드니에서 날짜가 바뀌는 시각 앞뒤의 기록이 맞는 날짜에 들어간다.
- [ ] 탈퇴 취소와 삭제 시작이 동시에 오면 하나만 처리된다.
- [ ] 응답이 바뀌었으면 이 문서와 Mock을 같이 고치고 담당자에게 알렸다.

## 관련 문서

- [frontend.md](frontend.md): 화면
- [backend.md](backend.md): 처리와 저장 순서
- [database.md](database.md): 테이블과 계산
- [security.md](security.md): 로그인, 동의, 보관, 탈퇴
- [ai.md](ai.md): 평가·음성 처리
