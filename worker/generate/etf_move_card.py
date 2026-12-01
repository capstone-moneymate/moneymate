"""액티브 ETF 움직임 카드 (C). 분석 자료 연결 카드 자리를 채우는 카드 (generate/lab_link.py).

그날 고른 자료 중에 분석 자료(실적 발표·경제 지표 일정)와 이어지는 것이 없으면, 액티브 ETF 가 최근 보유 수량을
가장 많이 바꾼 종목으로 카드를 만든다. 다 풀면 결과 화면이 분석 자료의 '액티브 ETF' 로 이어 준다.

고르는 규칙 (pick_move):
- 대상: ETF 마다 기준일(target) 이하 가장 최근 스냅샷. 종목 코드(ticker)가 있는 행만 쓴다
  (holdings_etf.ticker 는 13F 큰손도 가진 종목에만 채워진다, conventions P16).
- 값: 전 거래일 대비(day_chg_pct)가 MIN_MOVE 이상 바뀐 종목. 하나도 없으면 분기 말 대비(trend_chg_pct)로 본다.
  MIN_MOVE 는 탭 2 "어제 매니저들이 움직인 종목"(server /api/etf/daily)과 같은 5%. 상한은 없다.
- 순서: 두 ETF 가 같은 방향으로 바꾼 종목 먼저 → 변화가 큰 순 → 종목 코드 순.
- 최근 REPEAT_DAYS 일 안에 이미 이 카드가 된 종목은 뺀다 (같은 종목이 며칠씩 이어 나오지 않게).

자료는 raw_sources 한 줄(source_type 'price', category 'etf_move')로 저장하고 compose 가 유형 3(개념 → 판단해보기)으로 만든다.
source_type 을 'price' 로 둔 것은 1차 자료가 아니라 코드가 DB 에서 계산한 자료라는 뜻이고 (007_price_sources.sql),
run_daily 선별이 'price' 를 빼기 때문에 다음 날 선별 후보로 다시 들어오지 않는다.
숫자는 모두 코드가 문구로 바꿔 넘긴다. 매니저가 바꾼 이유는 자료에 없으므로 쓰지 않는다 (프롬프트 "액티브 ETF 움직임 카드").

큰 변화는 비율 대신 수량으로 적는다 (QTY_FROM, 2026-12-01 C 결정):
- KoAct 는 종목을 다 빼지 않고 1~5주만 남겨 두었다가 다시 늘리는 일이 있어 비율이 수천 % 가 된다.
  배포 DB 11/16 AVGO: 1.03주 → 64.03주 = +6,116%. 그 뒤 일주일 동안 127주 안팎으로 유지돼 오류가 아니라 실제 수량 변화였다.
- "6,116% 늘렸어요" 보다 "1.03주에서 64.03주로 늘렸어요" 가 정확하고 읽기 쉽다.
  그래서 변화가 100% 를 넘으면 이전 스냅샷 수량과 지금 수량을 그대로 적는다.
  (처음에는 100% 넘는 값을 아예 뺐는데, 그러면 가장 크게 움직인 진짜 변화가 빠져서 바꿨다.)

사용 예 (worker/ 에서):
    python -m generate.etf_move_card 2026-11-27   # 그날 기준으로 고른 종목과 자료만 출력 (저장·호출 없음, 비용 0)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from compute.source_select import Candidate
from generate.lab_link import ETF_CATEGORY

KST = ZoneInfo("Asia/Seoul")
MARKET_CLOSE = time(15, 30)
MIN_MOVE = 0.05   # 이만큼은 바뀌어야 "움직였다" (worker config.ETF_TREND_THRESHOLD · server ETF_DAY_THRESHOLD 와 같은 값)
QTY_FROM = 1.0    # 변화가 이보다 크면(2배 넘게) 비율 대신 "이전 수량 → 지금 수량"으로 적는다 (위 설명)
REPEAT_DAYS = 7   # 같은 종목을 다시 고르지 않는 기간 (달력 날짜)
STALE_DAYS = 4    # 스냅샷이 기준일보다 이만큼 넘게 오래됐으면 쓰지 않는다 (수집이 멈춘 날 옛 자료로 카드를 만들지 않게)
BASIS_LABEL = {"day": "전 거래일 대비", "trend": "분기 말 대비"}


@dataclass(frozen=True)
class Row:
    """holdings_etf 한 행 (ETF 하나의 최신 스냅샷에 있는 종목 하나). 변화율은 소수 (0.05 = +5%), 없으면 None.
    prev_shares·base_shares: 그 ETF 의 바로 앞 스냅샷·추세 기준일 스냅샷에 있던 수량 (큰 변화를 수량으로 적을 때 쓴다)."""
    etf_code: str
    snapshot: date
    ticker: str | None
    name: str
    shares: float
    day: float | None
    trend: float | None
    base: date | None
    prev_shares: float | None = None
    base_shares: float | None = None


# ------------------------------------------------------------------
# 1. 순수 규칙 (DB·네트워크 없음, tests/test_etf_move_card.py)
# ------------------------------------------------------------------

def moved(v: float | None) -> bool:
    """카드로 쓸 만큼 바뀌었나: MIN_MOVE 이상 (경계 포함). 상한은 없다."""
    return v is not None and abs(v) >= MIN_MOVE


def pick_move(rows: list[Row], exclude: set[str] = frozenset()) -> tuple[str, str] | None:
    """(종목 코드, 기준). 기준은 'day'(전 거래일 대비) 먼저, 그런 종목이 없으면 'trend'(분기 말 대비). 없으면 None.

    두 ETF 가 같은 방향으로 바꾼 종목 먼저 → 가장 큰 변화 순 → 종목 코드 순.
    """
    for basis in ("day", "trend"):
        by: dict[str, list[float]] = {}
        for r in rows:
            v = getattr(r, basis)
            if r.ticker and r.ticker not in exclude and moved(v):
                by.setdefault(r.ticker, []).append(v)
        if by:
            def key(t: str):
                vs = by[t]
                together = len(vs) >= 2 and (all(v > 0 for v in vs) or all(v < 0 for v in vs))
                return (not together, -max(abs(v) for v in vs), t)
            return min(by, key=key), basis
    return None


def pct(v: float) -> str:
    """소수 변화율 → 문구 (0.0938 → '+9.4%'). LLM 이 ×100 을 하지 않게 코드가 바꾼다 (compose._pct 와 같은 표기)."""
    return f"{v * 100:+,.1f}%"


def shares_text(shares: float) -> str:
    """1CU 수량. KoAct 처럼 소수면 소수 둘째 자리까지, 정수면 쉼표만."""
    return f"{shares:,.0f}" if float(shares).is_integer() else f"{shares:,.2f}"


def direction_word(v: float) -> str:
    return "늘림" if v > 0 else "줄임"


def as_quantity(v: float, before: float | None) -> bool:
    """이 변화를 수량으로 적을까: QTY_FROM 을 넘고(2배 넘게) 이전 수량을 안다."""
    return abs(v) > QTY_FROM and bool(before)


def change_text(when: str, v: float, before: float | None, after: float) -> str:
    """변화 한 가지의 문구. when 은 '전 거래일'·'9/30' 같은 비교 시점.
    보통은 비율('전 거래일 대비 +9.4%'), 큰 변화는 수량('전 거래일 1.03주 → 64.03주')."""
    if as_quantity(v, before):
        return f"{when} {shares_text(before)}주 → {shares_text(after)}주"
    return f"{when} 대비 {pct(v)}"


def base_label(r: Row) -> str:
    return f"{r.base.month}/{r.base.day}" if r.base else "분기 말"


def row_text(r: Row) -> str:
    """ETF 한 곳의 보유 변화 문구."""
    parts = [f"1CU 기준 보유 {shares_text(r.shares)}주"]
    if r.day is not None:
        parts.append(change_text("전 거래일", r.day, r.prev_shares, r.shares))
    if r.trend is not None and r.base:
        parts.append(change_text(base_label(r), r.trend, r.base_shares, r.shares))
    return " · ".join(parts)


def build_source(ticker: str, rows: list[Row], basis: str, etf_names: dict[str, str]) -> dict:
    """raw_sources 한 줄 (collectors.sources.Source 와 같은 칸). numbers 는 compose 프롬프트에 '키: 값'으로 보인다.

    rows: 그 종목을 담은 ETF 의 최신 행들. 그중 기준(basis) 값이 moved 인 행만 적는다 (가장 크게 바꾼 ETF 가 맨 앞).
    """
    shown = sorted((r for r in rows if r.ticker == ticker and moved(getattr(r, basis))),
                   key=lambda r: (-abs(getattr(r, basis)), r.etf_code))
    if not shown:
        raise ValueError(f"{ticker}: {basis} 기준으로 움직인 ETF 가 없어요")
    main = shown[0]
    value = getattr(main, basis)
    snapshot = max(r.snapshot for r in shown)
    name = main.name or ticker
    etf = etf_names.get(main.etf_code, main.etf_code)
    together = len(shown) >= 2 and len({getattr(r, basis) > 0 for r in shown}) == 1
    when = "전 거래일" if basis == "day" else base_label(main)
    before = main.prev_shares if basis == "day" else main.base_shares
    if as_quantity(value, before):  # 수량은 그 ETF 한 곳의 값이라 "2곳"으로 묶지 않는다
        title = (f"{etf}, {name} 보유 수량 {when} {shares_text(before)}주 → {shares_text(main.shares)}주로 "
                 f"{direction_word(value)}")
    else:
        who = "액티브 ETF 2곳" if together else etf
        title = f"{who}, {name} 보유 수량 {when} 대비 {abs(value) * 100:,.1f}% {direction_word(value)}"
    numbers: dict = {
        "종목": f"{name}({ticker})",
        "기준일": snapshot.isoformat(),
        "고른 기준": (f"액티브 ETF 보유 수량이 {BASIS_LABEL[basis]} 가장 많이 바뀐 종목"
                  + (" (두 ETF 가 같은 방향)" if together else "")),
    }
    for r in shown:
        numbers[f"{etf_names.get(r.etf_code, r.etf_code)} ({r.snapshot.isoformat()} 기준)"] = row_text(r)
    numbers["읽을 때 주의"] = ("수량은 ETF 1CU(설정 단위) 기준이라 실제로 사고판 주식 수와 다르다. "
                          "매니저는 바꾼 이유를 밝히지 않는다.")
    return {
        "source_type": "price",
        "source_key": f"{ticker}_{ETF_CATEGORY}_{snapshot.isoformat()}",
        "category": ETF_CATEGORY,
        "title": title,
        "url": f"https://finance.naver.com/item/main.naver?code={main.etf_code}",
        "issuer_name": etf,
        "ticker": ticker,
        "market": "US",
        "published_date": snapshot,
        "published_at": datetime.combine(snapshot, MARKET_CLOSE, KST),
        "numbers": numbers,
    }


# ------------------------------------------------------------------
# 2. DB
# ------------------------------------------------------------------

def load_rows(conn, target: date) -> list[Row]:
    """ETF 마다 target 이하 가장 최근 스냅샷의 행 (종목 코드가 있는 것만). STALE_DAYS 넘게 오래된 스냅샷은 뺀다."""
    rows = conn.execute(
        """SELECT h.etf_code, h.snapshot_date, h.ticker, h.stock_name, h.shares,
                  h.day_chg_pct, h.trend_chg_pct, h.trend_base_date,
                  (SELECT p.shares FROM holdings_etf p
                    WHERE p.etf_code = h.etf_code AND p.raw_code = h.raw_code
                      AND p.snapshot_date = (SELECT max(q.snapshot_date) FROM holdings_etf q
                                             WHERE q.etf_code = h.etf_code AND q.snapshot_date < h.snapshot_date)),
                  (SELECT b.shares FROM holdings_etf b
                    WHERE b.etf_code = h.etf_code AND b.raw_code = h.raw_code
                      AND b.snapshot_date = h.trend_base_date AND b.snapshot_date < h.snapshot_date)
           FROM holdings_etf h
           JOIN (SELECT etf_code, max(snapshot_date) AS d FROM holdings_etf
                 WHERE snapshot_date <= %s GROUP BY etf_code) m
             ON h.etf_code = m.etf_code AND h.snapshot_date = m.d
           WHERE h.ticker IS NOT NULL AND h.snapshot_date >= %s
           ORDER BY h.etf_code, h.ticker""",
        (target, target - timedelta(days=STALE_DAYS)),
    ).fetchall()
    return [Row(r[0], r[1], r[2], r[3] or r[2], float(r[4]),
                None if r[5] is None else float(r[5]), None if r[6] is None else float(r[6]), r[7],
                None if r[8] is None else float(r[8]), None if r[9] is None else float(r[9]))
            for r in rows]


def recent_tickers(conn, target: date) -> set[str]:
    """최근 REPEAT_DAYS 일 안에 이 카드가 된 종목 (카드로 저장된 자료만. 출제에 실패한 자료는 다시 고를 수 있다)."""
    rows = conn.execute(
        """SELECT DISTINCT r.ticker FROM raw_sources r
           WHERE r.source_type = 'price' AND r.category = %s AND r.published_date > %s
             AND EXISTS (SELECT 1 FROM card_sources cs WHERE cs.source_id = r.id)""",
        (ETF_CATEGORY, target - timedelta(days=REPEAT_DAYS)),
    ).fetchall()
    return {r[0] for r in rows if r[0]}


def etf_names() -> dict[str, str]:
    try:
        from collectors.etf_holdings import ETFS

        return dict(ETFS)
    except Exception:  # noqa: BLE001 - 이름을 못 읽어도 코드로 카드를 만든다
        return {}


def choose(conn, target: date, exclude: set[str] = frozenset()) -> dict | None:
    """고른 종목의 raw_sources 한 줄 (저장 전). 고를 종목이 없으면 None."""
    rows = load_rows(conn, target)
    picked = pick_move(rows, set(exclude) | recent_tickers(conn, target))
    if picked is None:
        return None
    ticker, basis = picked
    return build_source(ticker, rows, basis, etf_names())


def prepare(conn, target: date, exclude: set[str] = frozenset()) -> Candidate | None:
    """ETF 움직임 자료를 raw_sources 에 저장하고 출제 후보로 돌려준다. 고를 종목이 없으면 None.

    유형은 코드가 3(개념 → 판단해보기)으로 정한다. 선별 점수는 0 이고(시장 반응으로 고른 카드가 아니다),
    no_chart 로 홈 차트 후보에서 뺀다.
    """
    from generate.classify import ClassifyResult
    from generate.stock_move_card import save_source

    src = choose(conn, target, exclude)
    if src is None:
        return None
    src = save_source(conn, src)
    cls = ClassifyResult(card_type=3, start_concept=None, reason="ETF 움직임 카드: 유형은 코드가 3으로 정함")
    return Candidate(source_id=str(src["id"]), event_key=src["ticker"], published_at=src["published_at"],
                     card_type=3, is_price_card=True,
                     extra={"source": src, "classify": cls, "no_chart": True})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="액티브 ETF 움직임 카드 자료 (고른 종목만 출력)")
    parser.add_argument("date", help="기준 거래일 YYYY-MM-DD")
    args = parser.parse_args(argv)

    from db import get_conn

    with get_conn() as conn:
        src = choose(conn, date.fromisoformat(args.date))
        conn.rollback()
    if src is None:
        print("고를 종목이 없어요 (최근 ETF 스냅샷이 없거나, 5% 이상 바뀐 종목이 없음)")
        return 1
    print(src["title"])
    for k, v in src["numbers"].items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
