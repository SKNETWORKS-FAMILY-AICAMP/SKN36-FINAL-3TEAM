# United Pilates AI 회원 웹

실행 방법은 [저장소 README](../README.md), 개발 기준은 [frontend.md](../docs/policies/frontend.md)를 봅니다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `src/app` | 화면 주소(`router.tsx`), 공통 메뉴 |
| `src/pages` | 화면 |
| `src/components` | 공통 컴포넌트 |
| `src/features` | 챗봇 등 기능별 코드 |
| `src/i18n` | 영어·한국어·중국어 문구 |
| `src/styles` | 디자인 토큰(`tokens.css`), 공통 CSS |

## 화면을 만들 때

1. `src/pages`에 화면을 만들고 `src/app/router.tsx`에서 `PreparingPage` 대신 넣습니다.
2. 색상·간격은 `tokens.css`의 변수를 씁니다.
3. 문구는 `en.json`, `ko.json`, `zh.json`에 같은 이름으로 넣습니다. 하나라도 빠지면 빌드가 실패합니다.

`npm run dev`로 실행하고 `/dev`를 열면 화면 주소와 공통 컴포넌트를 한곳에서 볼 수 있습니다. 개발할 때만 열립니다.
