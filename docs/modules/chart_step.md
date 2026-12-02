> **초안 (Claude 작성, 2026-11-07 · 2026-11-16 #106 반영).** 담당자 B가 읽고 고쳐서 확정한다.

# web/src/pages/tab1/steps/ChartStep.tsx

- **한 줄 설명**: 탭 1 차트 읽기 단계의 가격·거래량 차트. `lightweight-charts`로 그리며, 카드 API가 단계와 함께 내려 준 `step.chart`를 그린다.
- **입력**: `chart`(카드 API의 `steps.content.chart`, C의 compose.py가 출제 때 계산해 저장)와 종목(`ticker`). `QuizView`가 `step.chart`를 넘긴다. `chart`는 `points`(날짜, 종가, 거래량, RSI 문제면 RSI)와 `highlight`(문제에서 말하는 날). 형식은 `types/chart.ts`.
- **하는 일**: 위 칸에 종가 선, 아래 칸에 거래량 막대를 그린다. `highlight` 날의 막대는 파란색이다. RSI 값이 있으면 맨 아래에 RSI 칸을 더하고, 축을 0~100으로 고정해 70·30 기준선이 항상 보이게 한다. `chart`가 없거나 `points`가 비면(#82 전에 만든 카드) 안내 문구를 보여 준다. 따로 불러오지 않아서 "불러오는 중" 상태는 없다.
- **출력**: 화면. 질문·보기·채점은 `QuizView`가 그대로 맡는다.
- **주의할 점**: 화면은 숫자를 계산하지 않고 받은 값만 그린다(CLAUDE.md "정답은 코드가"). 정답을 드러내는 날은 `highlight`에 넣지 않는다(예: "거래량이 가장 많았던 날" 문제). 손가락으로 차트를 밀어도 페이지가 스크롤되게 확대·이동을 껐다. 출처 로고가 거래량 막대를 가려 `attributionLogo`를 끄고, 라이선스가 요구하는 TradingView 링크는 차트 아래 설명에 넣었다. 출제 때 값을 고정하므로 가격을 다시 수집해도 이미 낸 문제의 차트는 바뀌지 않는다. 목 모드(web 기본)에서는 `mocks/chart.ts`의 가상 값을 `mocks/cardDetail.ts`의 차트 단계 `chart` 칸에 넣어 쓰고, `cardDetail.ts`의 목 정답과 맞춰 두었다. 단계 id로 목을 찾던 `api/charts.ts`(`useChart`)는 #106에서 지웠다.
- **테스트**: web에는 단위 테스트 환경이 없어 브라우저로 확인한다. `cd web && pnpm dev` 후 `/news/mock-rate-hold/learn`(유형 2), `/news/mock-kospi-3up/learn`(유형 1)을 차트 단계를 지나 판단해보기까지 진행한다. 2026-11-07 Edge 390×844에서 두 흐름 모두 콘솔 오류 없음, 가로 스크롤 없음, 버튼이 아래 메뉴에 가리지 않음을 확인했다. RSI 칸과 데이터 없음 화면은 브라우저에서 응답을 바꿔 확인했다(목 데이터에는 RSI가 없다). 실제 휴대폰으로는 확인하지 않았다. 2026-11-16(#106) Chromium 390×844에서 다시 확인: 목 모드 두 카드 모두 차트(금리 카드는 "파란 막대: 발표 날") 그려짐, 실제 API 모드(`VITE_USE_MOCK=false`)에서 카드 API 응답을 바꿔 끼워 `chart` 있음(RSI 칸 포함)·없음(안내 문구, 보기 선택 가능) 확인, 콘솔 오류·가로 스크롤 없음. 실제 서버·DB의 카드로는 확인하지 않았다.
- **#327**: 가격 축은 16000.00 대신 16,000 (1,000 이상은 소수 없이). 해설 끝의 "계산: …" 줄(저장할 때 worker 가 붙이는 계산식, docs/modules/add_chart_calc.md)은 `AnswerFeedback` 이 해설과 나눠 작은 글자로 보여 준다.
