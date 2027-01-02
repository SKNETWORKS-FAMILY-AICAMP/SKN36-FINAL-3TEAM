# United Pilates AI 회원 웹과 관리자 웹

실행 방법은 [저장소 README](../README.md), 개발 기준은 [frontend.md](../docs/policies/frontend.md), 실제 백엔드에 연결하는 방법은 [backend/README.md](../backend/README.md)를 봅니다.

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
| `admin` | 관리자 웹. 공통 컴포넌트와 API 모듈은 `src`의 것을 같이 씀 |

## 화면을 만들 때

1. `src/pages`에 화면을 만들고 `src/app/router.tsx`에서 `PreparingPage` 대신 넣습니다.
2. 색상·간격은 `tokens.css`의 변수를 씁니다. 관리자 웹도 같은 변수를 쓰므로, 바꾸면 두 웹을 모두 확인합니다.
3. RingRing 캐릭터는 회원 화면에만 넣고, 발밑 그림자가 있는 `RingRingScene`이나 색 카드인 `RingRingCard`(`src/components/RingRingScene.tsx`)를 씁니다. 화면마다 맞는 `motion`은 `RingRing.tsx`의 이름을 봅니다.
4. 흰 카드는 `card`, 좁은 본문은 `narrow` 클래스(`global.css`)를 씁니다. `narrow`는 태블릿과 웹에서 `--page-zoom`(`tokens.css`)만큼 커집니다.
5. 문구는 `en.json`, `ko.json`, `zh.json`에 같은 이름으로 넣습니다. 하나라도 빠지면 빌드가 실패합니다.

`npm run dev`로 실행하고 `/dev`를 열면 화면 주소와 공통 컴포넌트를 한곳에서 볼 수 있습니다. 개발할 때만 열립니다.

## 로그인과 Mock

- `npm run dev`는 기본으로 가짜 서버(Mock)를 씁니다. 회원 화면을 보려면 `/dev`에서 **로그인됨**을 누르거나 테스트 계정으로 로그인합니다.
- 챗봇도 기본은 Mock입니다. 실제 백엔드에 연결하면 개발 서버에서만 합성 자료로 답합니다.
- 실제 백엔드에 연결하려면 `frontend/.env.development.local` 파일에 `VITE_USE_MOCK=false`를 적고 다시 실행합니다. 로그인, 동의, 언어 변경, 마이페이지, 연습 기록, 탈퇴 요청과 취소, 콘텐츠, FAQ, 문의, 챗봇이 연결되어 있습니다. Google 로그인은 `backend/README.md`대로 설정해야 켜집니다.
- 실제 백엔드에 연결하면 가짜 Google 화면(`/dev/google`)은 열리지 않습니다.
- 빌드 결과에는 Mock이 들어가지 않습니다.
- 새 API는 `services/api`에 함수를 만들고, 같은 응답을 `mocks/server.ts`에 추가합니다. 목록은 `mocks/response.ts`의 `toPage()`로 답합니다.
- 로그인, 약관 동의, 탈퇴 상태에 따른 이동은 `src/session`이 맡으므로 화면마다 확인하지 않습니다.

### 실제 API와 Mock 상태

기본은 회원 화면과 관리자 화면 모두 Mock입니다. 실제 서버와 연결해 확인한 기능은 "실제 API" 칸을 "확인함"으로 바꿉니다. "서버 있음"은 API는 있지만 화면과 연결해 확인한 기록이 없는 것입니다.

| 기능 | 화면 | 지금 쓰는 응답 | 실제 API |
|---|---|---|---|
| 로그인, 로그아웃, 로그인 유지 | 있음 | Mock | 확인함 |
| Google 로그인과 가입 | 있음 | Mock (`/dev/google`) | 서버 있음. 실제 Google 계정으로는 확인 전 |
| 약관·녹음 동의와 철회 | 있음 | Mock | 확인함 |
| 회원별 언어 저장 | 있음 | Mock | 확인함 |
| 탈퇴 본인 확인(UP 비밀번호) | 있음 | Mock | 확인함 |
| 탈퇴 본인 확인(Google 이메일 코드) | 있음 | Mock, 이메일은 보내지 않음 | 서버 있음. 실제 이메일 발송은 확인 전 |
| 탈퇴 요청과 취소 | 있음 | Mock | 확인함. 실제 데이터는 지우지 않음 |
| 마이페이지, 연습 기록 | 있음 | Mock | 확인함 |
| 보관한 녹음 재생 | 있음 | Mock | 확인함. 내 컴퓨터에 저장한 합성 녹음으로만 |
| 녹음 제출, 분석 상태, 다시 분석 | 개발용 `/dev`에만 있음 | Mock | 서버 있음. 로컬 테스트 DB의 테스트 회원만 가능 |
| 녹음, 피드백 화면 | 없음("준비 중") | 없음 | 없음 |
| 동작 목록, 검색, 상세 | 있음 | Mock | 서버 있음. Neo4j가 없으면 로컬에서 시험용 동작 1개 |
| FAQ, 문의 | 있음 | Mock | 확인함 |
| 관리자 로그인과 OTP | 있음 | Mock | 확인함 |
| 관리자 회원 조회, 탈퇴 요청 조회 | 있음 | Mock | 확인함 |
| 관리자 삭제 시작과 다시 처리 | 있음 | Mock, 실제 데이터는 지우지 않음 | 승인 전이라 서버가 항상 거절 |
| 관리자 FAQ, 문의 답변, 운영 현황 | 있음 | Mock | 확인함 |
| 관리자 콘텐츠 | 있음 | Mock | 서버 있음. Neo4j가 필요해 확인 전 |
| 관리자 AI 사용량·비용 | 없음("준비 중") | 없음 | 없음 |
| 챗봇 | 있음 | Mock | 서버 있음. 개발 환경에서만 합성 자료로 답하고, 배포 서버는 503 |

테스트 비밀번호와 인증 코드는 `src/mocks`와 `admin/mocks`에만 있습니다. `/dev`와 `/dev/google`은 `npm run dev`에서만 열립니다.

## 관리자 웹

회원 웹과 별도 사이트입니다. `npm run dev:admin`으로 실행하고 `http://localhost:5174/dev`에서 관리자 상태를 바꿉니다. 테스트 계정과 OTP도 그 화면에 있습니다.

- `npm run build`는 회원 웹을 `dist`에, 관리자 웹을 `dist-admin`에 만듭니다. 하나만 만들려면 `npm run build:member`나 `npm run build:admin`을 씁니다. AWS 배포는 [infra/aws/README.md](../infra/aws/README.md)를 봅니다.
- 문구는 한국어로만 씁니다.
- 가짜 서버는 `admin/mocks/server.ts`에 있습니다. 실제 관리자 권한은 서버가 요청마다 확인해야 합니다.
- 회원과 관리자는 쿠키가 달라서, 한 브라우저에서 두 웹을 같이 열어도 로그인이 섞이지 않습니다.

Mock으로는 확인할 수 없어, 실제 백엔드에 연결할 때 확인할 것:

- [ ] 관리자 로그인과 OTP의 실패 제한, 잠금 해제 시간
- [x] 회원과 관리자의 세션·쿠키 분리
- [x] 삭제·보관 기준이 승인되기 전에는 서버도 삭제 시작과 재처리를 거절
- [ ] 이메일 인증 코드의 만료, 다시 보내기, 횟수 제한
- [ ] 탈퇴를 요청하면 모든 기기에서 로그아웃
- [ ] 녹음 동의를 철회한 뒤 분석과 결과 저장 중단
- [ ] 다른 회원의 정보 접근 차단
- [ ] 회원별 연습 기록과 점수 분리 (Mock은 모든 계정이 같은 예시를 씀)
- [ ] 실제 녹음 파일의 재생과 접근 권한

디자인 최종 검수 때 확인할 것:

- [ ] 영어·한국어·중국어 번역과 글자 잘림
- [ ] 모바일·태블릿·웹의 접근성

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
