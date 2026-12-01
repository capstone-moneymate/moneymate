"""분석 자료 연결 (C). 탭 1 카드가 '분석 자료' 탭(web/src/pages/lab)의 어느 자료와 이어지는지 정한다.

규칙 (2026-12-01 C 결정):
- 하루 카드 4장 중 1장은 분석 자료와 이어지는 카드다 (run_daily 가 자리를 하나 따로 둔다).
- 그날 고를 수 있는 자료 중에 이어지는 자료(실적 공시·거시 발표)가 있으면 그중 선별 점수 1위 (pick).
- 없으면 액티브 ETF 움직임 카드를 만든다 (generate/etf_move_card.py).
- 이어지는 자료 id 는 cards.model_info.select.lab 에 남기고 (stock_move_card.select_info),
  서버가 카드 응답의 labTopic 으로 내려 결과 화면이 "분석 자료에서 이어 보기" 버튼을 띄운다.

자료 id 는 web/src/pages/lab/labData.ts 의 LAB_TOPICS id 와 같아야 한다 (화면이 그 id 로 자료를 찾는다).
분석 자료 10개 중 탭 1 자료와 이어지는 것은 셋뿐이다. 나머지(사업보고서·내부자 거래·배당·순매수·공매도·애널리스트)는
수집하는 자료가 없어 이어지는 카드가 없다.
"""
from __future__ import annotations

from compute.source_select import Candidate, rank_key

EARNINGS = "aern"  # 실적 발표
ETF = "aetf"       # 액티브 ETF
MACRO = "amacro"   # 경제 지표 일정
ETF_CATEGORY = "etf_move"


def lab_topic(source: dict | None) -> str | None:
    """raw_sources 한 행 → 이어지는 분석 자료 id. 이어지는 자료가 없으면 None.

    - 실적 공시 (DART 잠정실적, 8-K 실적. category 'earnings') → 실적 발표
    - 거시 발표 (금통위·FOMC. source_type 'macro') → 경제 지표 일정
    - ETF 움직임 카드 (category 'etf_move') → 액티브 ETF
    """
    if not source:
        return None
    if source.get("category") == ETF_CATEGORY:
        return ETF
    if source.get("category") == "earnings":
        return EARNINGS
    if source.get("source_type") == "macro":
        return MACRO
    return None


def pick(cands: list[Candidate]) -> Candidate | None:
    """분류까지 끝난 후보 중 분석 자료와 이어지는 자료 1건: 선별 점수 1위 (동점은 source_select.rank_key).

    source_select.select 와 같은 조건만 본다 (점수 1점 이상, 시작 개념 있음, 가격 데이터 카드 아님). 없으면 None.
    """
    pool = [c for c in cands
            if c.score >= 1 and c.start_concept and not c.is_price_card and lab_topic(c.extra.get("source"))]
    return min(pool, key=rank_key) if pool else None
