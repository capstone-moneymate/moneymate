> 초안입니다. 담당자가 읽고 직접 고쳐서 확정해 주세요.

# server: GET /api/lab/13f (com.moneymate.lab)

**한 줄 설명**: 분석 자료 탭의 "실제로는 이렇게 생겼어요" 장에 보여 줄 실제 13F 한 조각을 내려 준다.

**입력**: 없음. 어느 큰손인지는 코드에 고정(`LabService.FILER_KEY = "buffett"`), 종목 수도 고정(`TOP = 3`).

**하는 일**
- `holdings_13f` 에서 그 큰손의 가장 최근 분기(`max(period_end)`)만 골라, 보유 주식 수(`shares`)가 많은 순서로 3건 읽는다. 수량이 같으면 cusip 순.
- 숫자는 DB 값을 그대로 내려 준다. 계산하지 않는다.

**출력**: `{filerName, periodEnd, filedAt, holdings: [{ticker, issuerName, shares}]}`. 날짜는 YYYY-MM-DD. 기록이 없으면 앞의 셋은 null, `holdings` 는 빈 배열. 모양은 `web/src/types/lab.ts` 와 같다.

**주의할 점**
- 읽기 전용이다. 아무것도 쓰지 않는다.
- `holdings_13f` 에는 금액이 없어서 "큰 순서"는 보유 금액이 아니라 **주식 수** 기준이다. 화면에도 그렇게 적는다.
- `ticker` 는 cusip_map 에서 못 찾으면 null 이다. 화면은 그때 `issuerName` 을 보여 준다.
- 액티브 ETF 실제 자료는 기존 `GET /api/etf/daily` 를 그대로 쓰고, 경제 지표 일정은 서버 API 없이 화면에 넣은 일정표(`web/src/pages/lab/labCalendar.ts`, 원본은 `worker/collectors/macro_calendar.csv`)를 쓴다.

**테스트**: `cd server; .\gradlew.bat test --tests "com.moneymate.lab.*"` (DB 없이 가짜 Repository) `LabServiceTest` 2개: 저장소 순서·값 그대로와 티커 null, 기록 없을 때 빈 응답. **실제 DB로 SQL 확인은 아직 안 함** (Docker를 띄운 뒤 `curl localhost:8080/api/lab/13f`).
- **진행 기록 (014, 2026-11-30)**: `GET /api/lab/progress?userId=` 가 `{items:[{topicId, status, right, total}]}` 를 준다(기록이 없으면 빈 목록). `PUT /api/lab/progress {userId, topicId, status, right, total}` 로 자료 하나의 기록을 넣거나 덮어쓴다. status 는 started / done, done 이면 total 은 1 이상이고 right 는 total 이하여야 한다(아니면 400). topicId 는 영문 소문자·숫자 1~20자. 이미 done 인 줄에 started 가 와도 되돌리지 않는다(SQL). userId 는 다른 API 처럼 `UserGuard` 가 확인한다(계정 UUID 는 로그인 세션에서만). 자료와 문제는 화면에 들어 있는 고정 내용이라 서버는 채점하지 않고 결과만 받아 둔다. 표는 `lab_progress`(사용자·자료마다 한 줄). 테스트: `LabServiceTest`(순서·값 그대로, done 저장, started 는 점수 버림, 잘못된 점수 거절). 로컬 서버를 테스트 DB 에 붙여 저장·되돌리지 않기·목록·400 을 직접 불러 확인했다.
