# 프론트엔드 인계 문서

화면에 실제 API를 연결하는 방법입니다. 요청과 응답의 형식은 [api.md](../docs/policies/api.md), 폴더 설명과 기능별 연결 상태는 [README.md](README.md)를 봅니다.

| 무엇을 하나요? | 어디 |
|---|---|
| 이미 있는 화면에 백엔드를 연결 | 1장, 2장 |
| 새 화면이나 기능을 붙임 | 3장, 4장 |
| 서버가 꼭 지킬 것 확인 | 5장 |
| 연결을 마침 | 6장 |

## 1. 실제 백엔드로 실행하기

1. 백엔드를 `127.0.0.1:8000`에서 실행합니다. 방법은 [backend/README.md](../backend/README.md)에 있습니다.
2. `frontend/.env.development.local` 파일을 만들고 `VITE_USE_MOCK=false`를 적습니다. 이 파일은 깃에 올라가지 않습니다.
3. `frontend` 폴더에서 실행합니다. 이미 켜져 있으면 껐다가 다시 켭니다.
   - 회원 웹: `npm run dev` (`http://localhost:5173`)
   - 관리자 웹: `npm run dev:admin` (`http://localhost:5174`)

화면이 `/api`로 보낸 요청은 백엔드로 전달됩니다. CORS 설정은 필요 없습니다. Mock으로 돌아가려면 2번 파일을 지웁니다.

**Mock은 기능별로 끌 수 없습니다.** 끄면 로그인도 실제 서버에 묻습니다. 그래서 아래 순서로 연결합니다.

1. `/auth/csrf`, `/auth/session`, `/auth/login`
2. `/consents/current`, `/consents` (약관에 동의해야 회원 화면이 열림)
3. 나머지 기능

로그인 API가 만들어지기 전에는 3장의 방법으로 Mock 응답을 추가해 화면을 먼저 만듭니다.

## 2. 이미 화면이 있는 기능

API 주소 앞에는 `/api/v1`이 붙습니다. 화면은 만들어져 있으므로, 서버가 같은 주소와 형식으로 답하면 됩니다.

### 회원 웹

| 기능 | API | 요청 함수 | 형식 |
|---|---|---|---|
| CSRF 쿠키 | `GET /auth/csrf` | `client.ts` | api.md 3장 |
| 로그인 상태, 로그인, 로그아웃 | `GET /auth/session`, `POST /auth/login`, `POST /auth/logout` | `auth.ts` | api.md 3장 |
| Google 로그인, 가입 | `POST /auth/google/start`, `GET`·`POST /auth/google/signup` | `auth.ts` | api.md 3장 |
| 약관 문구, 동의 | `GET /consents/current`, `POST /consents` | `auth.ts` | api.md 3장 |
| 내 동의, 녹음 동의 철회 | `GET /me/consents`, `POST /me/consents/recording_ai/withdraw` | `account.ts` | api.md 3장 |
| 언어 저장 | `PATCH /me/settings` | `account.ts` | api.md 3장 |
| 마이페이지 | `GET /me/dashboard` | `practice.ts` | api.md 4장 |
| 연습 기록, 녹음 재생 | `GET /practice/attempts`, `GET /practice/attempts/{attemptId}/recording-url` | `practice.ts` | api.md 4장 |
| 동작 목록 | `GET /contents` (임시 주소) | `content.ts` | `src/types/content.ts` |
| 탈퇴 본인 확인 | `POST /me/deletion/email-code`, `POST /me/deletion/reauth` | `account.ts` | api.md 6장 |
| 탈퇴 요청, 조회, 취소 | `POST /me/deletion`, `GET /me/deletion`, `POST /me/deletion/cancel` | `account.ts` | api.md 6장 |

요청 함수는 모두 `src/services/api`에 있습니다.

### 관리자 웹

요청 함수는 모두 `admin/adminApi.ts`에 있고, 형식은 api.md 7장입니다.

| 기능 | API |
|---|---|
| 로그인, OTP | `POST /admin/auth/login`, `POST /admin/auth/otp` |
| 로그인 상태, 로그아웃 | `GET /admin/auth/session`, `POST /admin/auth/logout` |
| 회원 목록, 상세 | `GET /admin/members`, `GET /admin/members/{userId}` |
| 탈퇴 요청 목록, 상세 | `GET /admin/deletions`, `GET /admin/deletions/{requestId}` |
| 삭제 시작, 재처리 | `POST /admin/deletions/{requestId}/start`, `/retry` |

삭제 시작과 재처리 버튼은 실제 서버에 연결하면 꺼집니다. 삭제·보관 기준이 승인된 뒤 `admin/pages/DeletionPage.tsx`에서 엽니다.

## 3. 새 API를 붙이는 순서

검색을 예로 듭니다. 주소와 필드는 담당자가 정한 것으로 바꿉니다.

1. `src/types`에 응답 타입을 적습니다.
2. `src/services/api`에 요청 함수를 만듭니다. `fetch`를 직접 쓰지 않습니다. CSRF와 로그인 만료를 `request`가 처리합니다.

   ```ts
   export function search(keyword: string) {
     const query = new URLSearchParams({ keyword })
     return request<{ items: Motion[] }>('GET', `/search?${query}`)
   }
   ```

3. `src/mocks/server.ts`의 `handle`에 같은 주소의 가짜 응답을 넣습니다. 회원만 쓰는 API는 `/contents` 옆에 둡니다.

   ```ts
   if (url.pathname === '/search') return json(200, { items: mockMotions })
   ```

4. 화면에서 `useLoad`로 불러옵니다. 로딩, 오류, 다시 시도를 구분할 수 있습니다. 오류일 때 `LoadError`에 `code`를 넘기면 연결 끊김과 서버 오류를 다르게 안내합니다. 사용 예는 `src/pages/practice/PracticePage.tsx`입니다.
5. 새 화면이면 `src/app/router.tsx`에서 그 주소의 준비 중 화면을 새 화면으로 바꿉니다.
6. 문구는 `src/i18n/locales`의 `en.json`, `ko.json`, `zh.json`에 모두 넣습니다.

## 4. 기능별로 붙일 자리

아래 기능의 주소와 형식은 각 담당자가 정합니다.

### 녹음, 검토, 피드백

| 할 일 | 자리 |
|---|---|
| 녹음·검토 화면 | `src/pages/record/RecordPage.tsx`의 `TODO(INTEGRATION)`. `motion.motionId`와 `level`을 바로 쓸 수 있음 |
| 피드백 화면 | `src/app/router.tsx`의 `/practice/feedback/:attemptId` |
| 녹음 제출 | `src/services/api/client.ts`는 지금 JSON만 보냄. 파일을 보내려면 `FormData`를 그대로 보내는 코드를 먼저 추가 |

- 로그인과 녹음 동의는 이 자리에 오기 전에 확인합니다. 서버도 제출할 때마다 다시 확인해야 합니다.
- 제출한 뒤 서버가 `/practice/attempts`와 `/me/dashboard`에 결과를 반영하면 마이페이지에 나타납니다.

### 콘텐츠, 검색, 도움말

| 할 일 | 자리 |
|---|---|
| 동작 목록 API | `src/services/api/content.ts`, `src/types/content.ts` |
| 콘텐츠 화면 | `src/app/router.tsx`의 `/content`, `/content/:motionId`, `/content/:motionId/video` |
| 검색 결과 | `src/pages/SearchPage.tsx`. 검색어는 주소의 `q` |
| 도움말, 문의 | `src/app/router.tsx`의 `/help` |

- 마이페이지, 연습 기록, 동작 선택, 녹음 화면이 모두 동작 목록을 씁니다. 화면에 필요한 값은 `motionId`, `name`, `apparatus`(`mat` / `reformer`)입니다.
- 연습 기록에는 `motionId`만 남습니다. 숨긴 동작도 이름을 조회할 수 있어야 합니다.

### 챗봇

- 코드는 `src/features/chatbot`에 있고, 지금은 테스트용 `/api/chat/`에 직접 요청합니다. Mock 설정과 상관없이 실제 백엔드가 필요합니다. 백엔드가 꺼져 있으면 502가 나옵니다.
- `/api/v1`로 옮기고 `request`를 쓰면 로그인 만료도 함께 처리됩니다.

### 관리자 현황, 콘텐츠·FAQ, 문의

`admin/router.tsx`에서 준비 중 화면을 새 화면으로 바꿉니다. 범위를 먼저 협의합니다.

조회는 `useLoad` 대신 `admin/pages/useAdminLoad.ts`를 씁니다. 새로고침과 자동 조회가 이용 시간에 들어가지 않게 요청마다 표시해 줍니다. 사용 예는 `admin/pages/MembersPage.tsx`입니다.

## 5. 서버가 꼭 지킬 것

| 할 것 | 지키지 않으면 |
|---|---|
| 로그인하지 않았거나 만료되면 403이 아니라 401 `AUTH_REQUIRED` | 로그인 화면으로 가지 않음 |
| 오류는 `{ "code", "message", "details" }` 모양 | 모든 오류가 "서버 오류"로 보임 |
| CSRF 토큰이 틀리면 403 `CSRF_FAILED` | 토큰을 새로 받아 다시 보내지 않음 |
| `csrftoken` 쿠키는 JavaScript가 읽을 수 있게 둠(`HttpOnly` 사용 안 함) | 로그인을 포함한 모든 변경 요청이 거절됨 |
| 주소 끝에 `/`를 붙이지 않음 | 404가 되거나 `POST` 요청이 실패함 |
| ID는 문자열, 시각은 UTC. 예: `2026-12-22T04:00:00Z` | 기록을 찾지 못하거나 시각이 어긋남 |
| 로그인과 OTP 실패를 서버가 제한하고 429 `RATE_LIMITED`로 답함. 정한 시간이 지나면 잠금을 풂 | 계속 시도할 수 있거나, 관리자가 계속 로그인하지 못함 |
| 삭제·보관 기준이 승인되기 전에는 `/admin/deletions/{requestId}/start`, `/retry`를 서버에서도 거절 | 화면의 버튼을 막아도 실제 회원 데이터가 삭제될 수 있음 |
| 관리자 요청의 `X-Background: 1`은 이용 시간에서 제외 | 자리를 비워도 로그아웃되지 않음 |
| `/admin/members?keyword=`의 `?` 뒤를 로그에 남기지 않음 | 이메일과 UP ID가 로그에 남음 |

권한은 화면이 아니라 서버가 요청마다 확인합니다. 화면의 접근 제한은 안내용입니다.

## 6. 연결을 마치면

- [ ] 형식을 바꿨으면 먼저 협의하고 `api.md`, `src/types`, Mock을 같이 고쳤다.
- [ ] 실제 서버로 성공, 오류, 로그인 만료를 확인했다.
- [ ] [README.md](README.md)의 "실제 API" 칸을 "확인함"으로 바꿨다.
- [ ] 해결한 `TODO(...)` 주석과 [TODO.md](TODO.md)의 줄을 함께 지웠다.
- [ ] `npm run build`, `npm run lint`, `npm test`가 통과한다.

## 7. 연결 전에 협의할 것

| 항목 | 지금 화면이 쓰는 값 |
|---|---|
| 동의 여러 개를 한 번에 보내는 형식 | `POST /consents`에 `{ language, consents: [...] }` |
| Google 가입을 그만둘 때의 주소 | `DELETE /auth/google/signup` |
| 동작 목록의 주소와 형식 | `GET /contents`, 응답 `{ items: [...] }` |
| 난이도 전달 방식 | 주소의 `?level=beginner` |
| 관리자 OTP 실패 제한 | 5번 틀리면 5분 동안 막음 (Mock의 임시 값) |
| 관리자 웹 폴더와 배포 주소 | `frontend/admin`, 개발 주소 5174 |

나머지 미정 항목은 [TODO.md](TODO.md)의 `TODO(PENDING)`에 있습니다.
