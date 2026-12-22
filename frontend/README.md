# United Pilates AI 회원 웹

실행 방법은 [저장소 README](../README.md), 개발 기준은 [frontend.md](../docs/policies/frontend.md)를 봅니다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `src/app` | 화면 주소(`router.tsx`), 공통 메뉴 |
| `src/pages` | 화면 |
| `src/components` | 공통 컴포넌트 |
| `src/features` | 챗봇 등 기능별 코드 |
| `src/services/api` | API 요청과 오류 처리 |
| `src/services/useLoad.ts` | 화면에 필요한 값 불러오기(로딩, 오류, 다시 시도) |
| `src/session` | 로그인 상태와 접근 제한 |
| `src/mocks` | 개발용 가짜 서버 |
| `src/types` | API 응답 타입 |
| `src/i18n` | 영어·한국어·중국어 문구 |
| `src/styles` | 디자인 토큰(`tokens.css`), 공통 CSS |

## 화면을 만들 때

1. `src/pages`에 화면을 만들고 `src/app/router.tsx`에서 `PreparingPage` 대신 넣습니다.
2. 색상·간격은 `tokens.css`의 변수를 씁니다.
3. 문구는 `en.json`, `ko.json`, `zh.json`에 같은 이름으로 넣습니다. 하나라도 빠지면 빌드가 실패합니다.

`npm run dev`로 실행하고 `/dev`를 열면 화면 주소와 공통 컴포넌트를 한곳에서 볼 수 있습니다. 개발할 때만 열립니다.

## 로그인과 Mock

- `npm run dev`는 기본으로 가짜 서버(Mock)를 씁니다. 회원 화면을 보려면 `/dev`에서 **로그인됨**을 누르거나 테스트 계정으로 로그인합니다.
- 챗봇은 Mock이 아니라 실제 백엔드에 요청합니다.
- 실제 백엔드에 연결하려면 `frontend/.env.development.local` 파일에 `VITE_USE_MOCK=false`를 적고 다시 실행합니다. 회원 API가 만들어진 뒤에 쓸 수 있습니다.
- 실제 백엔드에 연결하면 가짜 Google 화면(`/dev/google`)은 열리지 않습니다.
- 빌드 결과에는 Mock이 들어가지 않습니다.
- 새 API는 `services/api`에 함수를 만들고, 같은 응답을 `mocks/server.ts`에 추가합니다.
- 로그인, 약관 동의, 탈퇴 상태에 따른 이동은 `src/session`이 맡으므로 화면마다 확인하지 않습니다.

`npm test`로 자동 테스트를 실행합니다.

## 임시로 만든 부분

나중에 고쳐야 하는 코드에는 아래 주석을 남기고 [TODO.md](TODO.md)에도 적습니다. 고치면 주석과 목록을 함께 지웁니다.

| 주석 | 쓰는 곳 |
|---|---|
| `TODO(TEMP)` | 임시 디자인, 이미지, 문구, 데이터 |
| `TODO(INTEGRATION)` | 실제 API와 백엔드 연동 |
| `TODO(PENDING)` | 협의나 기관 승인이 필요한 것 |
| `TODO(LATER)` | 추후 개발할 기능 |

주석에는 무엇을, 언제 고치는지만 적습니다.
