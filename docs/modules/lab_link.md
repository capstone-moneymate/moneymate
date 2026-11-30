> **초안 (Claude 작성, 2026-12-01).** 담당자 C가 읽고 고쳐서 확정한다.

# worker/generate/lab_link.py

- **한 줄 설명:** 탭 1 카드가 분석 자료 탭(`web/src/pages/lab`)의 어느 자료와 이어지는지 정하고, 하루 카드 4장 중 1장을 그런 카드로 채우는 규칙.
- **규칙 (C 결정 2026-12-01):** 하루 카드는 선별 3장 + 분석 자료 연결 카드 1장이다. 그날 분류까지 끝난 후보 중에 이어지는 자료가 있으면 그중 선별 점수 1위를 연결 카드로 쓰고(`pick`), 없으면 액티브 ETF 움직임 카드를 만든다(`etf_move_card.md`). 둘 다 없는 날은 선별 카드로 4장을 채운다.
- **입력:** `raw_sources` 한 행(`source_type`, `category`), 분류까지 끝난 후보 목록(`source_select.Candidate`).
- **하는 일:** `lab_topic(source)` 가 자료 id 를 돌려준다. 실적 공시(`category = 'earnings'`, DART 잠정실적·8-K 실적) → `aern`(실적 발표), 거시 발표(`source_type = 'macro'`, 금통위·FOMC) → `amacro`(경제 지표 일정), ETF 움직임 카드(`category = 'etf_move'`) → `aetf`(액티브 ETF). 그 밖은 `None`. `pick(cands)` 는 `select` 와 같은 조건(점수 1점 이상, 시작 개념 있음, 가격 데이터 카드 아님)에서 이어지는 자료 1건을 `rank_key` 순으로 고른다.
- **출력:** 자료 id 문자열 또는 `None`. 출제 뒤 `stock_move_card.select_info` 가 `cards.model_info.select.lab` 에 남기고, 서버가 카드 응답의 `labTopic` 으로 내려 결과 화면이 "분석 자료에서 ○○ 이어 보기" 버튼을 띄운다(`news_api.md`, `tab1_learn_screens.md`). 연결 카드로 고른 1장만이 아니라 선별 3장 안의 실적·거시 카드에도 `lab` 이 붙는다.
- **주의할 점:** 자료 id 는 `web/src/pages/lab/labData.ts` 의 `LAB_TOPICS` id 와 같아야 한다. 화면은 모르는 id 면 버튼을 만들지 않는다. 분석 자료 10개 중 이어지는 것은 셋뿐이다. 사업보고서·내부자 거래·배당·순매수·공매도·애널리스트 리포트는 수집하는 자료가 없어 이어지는 카드가 없다. 분류는 점수 상위 10건만 하므로(`run_daily.MAX_CLASSIFY`), 그 밖의 실적 공시는 연결 카드 후보가 되지 않는다.
- **테스트 순서:** `tests/test_etf_move_card.py` 의 `test_lab_topic_mapping`·`test_pick_linked_*` → `tests/test_stock_move_card.py` 의 `test_select_info_adds_lab_topic_for_linked_cards`·`test_run_puts_linked_source_last_and_fills_three_from_the_rest`.
