"""하루 파이프라인 (C). 수집 → 계산 → 선별 → 출제(검증 포함) → pending 저장을 한 번에 돌린다.

실행 (worker/ 에서):
    python run_daily.py                       # 지난 국내 거래일 기준 한 번
    python run_daily.py --date 2026-11-13     # 그날 기준 (다시 돌리기)
    python run_daily.py --no-llm              # 수집·선별 점수까지만 (Claude 호출 없음, 비용 0)
    python run_daily.py --skip-collect        # 수집은 건너뛰고 DB 에 있는 것으로 선별·출제
    python run_daily.py --schedule            # 매일 08:00 KST 에 실행 (APScheduler, 멈출 때까지)
                                              #   + 평일 15:40(16:10·17:10 재시도)에 그날 국내 가격만 받는다
    python run_daily.py --close-prices        # 오늘 국내 가격만 한 번 (장 마감 뒤, 홈 차트 O/X 정답용)

언제: 아침 08:00 KST. 그때면 전날 국내 장(15:30 마감)과 DART 공시, 미국 장(한국 시각 새벽 마감)이 다 나와 있다.
기준일(target)은 오늘 이전 가장 최근 국내 거래일이다. 카드 날짜는 실행한 날(오늘).

원칙
- 단계 하나가 실패해도 나머지는 계속 돌리고, 마지막에 실패가 있으면 종료 코드 1 (cron·스케줄러가 알 수 있게).
- ETF 수집기는 실패하면 1을 돌려준다 (B 요청 4). 그 값을 그대로 단계 실패로 본다.
- 선별 점수는 compute/source_select.py 의 함수를 쓰고, 여기서는 DB 에서 표를 읽어 넘기기만 한다.
- Claude 는 점수 1점 이상 후보만 분류(Haiku)하고, 고른 최대 4건만 출제(Sonnet)한다.
- 4장 중 1장은 분석 자료 탭과 이어지는 카드다 (generate/lab_link.py): 실적 공시·거시 발표가 있으면 그중 1위,
  없으면 액티브 ETF 움직임 카드 (generate/etf_move_card.py). 나머지 3장은 선별 점수로 고른다.
"""
import argparse
import json
import sys
import traceback
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import config  # noqa: F401  .env 를 읽는다
from compute.source_select import (Candidate, cross_section_scores, own_history_score,
                                   reaction_day, reaction_window_date_only, select)

KST = ZoneInfo("Asia/Seoul")
LOG_PATH = Path(__file__).resolve().parents[1] / "logs" / "run_daily.jsonl"
MAX_CARDS = 4  # 하루 카드 수: 선별 3장 + 분석 자료 연결 카드 1장 (2026-12-01 C 결정. 그 전에는 3장)
MAX_CLASSIFY = 10  # Haiku 분류 상한 (점수 높은 순). 비용을 묶는다
SCHEDULE_TIME = (8, 0)  # KST
# 장 마감(15:30) 뒤 그날 국내 일봉을 한 번 더 받는다 → 홈 종목 차트 O/X 퀴즈 정답(todayClose)이 그날 안에 나온다.
# KRX 자료가 늦게 올라오는 날을 위해 16:10·17:10 에 다시 보고, 이미 받았으면 건너뛴다.
CLOSE_TIMES = [(15, 40), (16, 10), (17, 10)]  # KST
CLOSE_MIN_ROWS = 2000  # 그날 국내 일봉이 이만큼 있으면 이미 받은 것으로 본다 (평소 약 2,700종목)
# 지수 → 장 마감 시각을 볼 시장 (collectors/prices.py INDEXES 와 같은 키)
INDEX_MARKET = {"KS11": "KR", "KQ11": "KR", "IXIC": "US", "US500": "US"}


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class DailyReport:
    target: str
    started_at: str
    steps: list[StepResult] = field(default_factory=list)
    card_ids: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)


def run_step(report: DailyReport, name: str, fn, *args):
    """fn 을 실행하고 결과를 기록한다. 예외도 실패로 남기고 다음 단계로 간다. fn 이 int 를 돌려주면 0이 성공."""
    try:
        out = fn(*args)
    except Exception as e:  # 한 단계가 죽어도 하루 파이프라인은 계속 간다
        traceback.print_exc()
        report.steps.append(StepResult(name, False, f"{e.__class__.__name__}: {e}"))
        return None
    if isinstance(out, int) and not isinstance(out, bool) and out != 0:
        report.steps.append(StepResult(name, False, f"종료 코드 {out}"))
    else:
        report.steps.append(StepResult(name, True, out if isinstance(out, str) else ""))
    print(f"[{'OK ' if report.steps[-1].ok else 'ERR'}] {name} {report.steps[-1].detail}")
    return out


# ------------------------------------------------------------------
# 1. 수집·계산 (각 모듈의 함수·main 을 그대로 부른다)
# ------------------------------------------------------------------

def collect_prices(target: date) -> str:
    from collectors.prices import INDEXES, fetch_index, fetch_kr_daily, save_prices
    from db import get_conn

    with get_conn() as conn:
        n = save_prices(conn, fetch_kr_daily(target))
        for key in INDEXES:
            save_prices(conn, fetch_index(key, target - timedelta(days=10), target + timedelta(days=1)))
    return f"국내 {target} {n}종목 + 지수 {len(INDEXES)}개"


def collect_closing_prices(today: date) -> str:
    """장 마감 뒤 그날(today) 국내 전 종목 일봉 + 국내 지수 2개. 휴장일이거나 KRX 자료가 아직 없으면 0종목.
    이미 CLOSE_MIN_ROWS 이상 받았으면 다시 받지 않는다 (16:10·17:10 재시도용). 다음 날 08:00 수집이 같은 날을 덮어써도 된다."""
    from collectors.prices import fetch_index, fetch_kr_daily, save_prices
    from db import get_conn

    with get_conn() as conn:
        have = conn.execute(
            "SELECT count(*) FROM prices WHERE market = 'KR' AND market_date = %s", (today,)
        ).fetchone()[0]
        if have >= CLOSE_MIN_ROWS:
            return f"국내 {today} 이미 {have}종목"
        n = save_prices(conn, fetch_kr_daily(today))
        if n:
            for key in ("KS11", "KQ11"):
                save_prices(conn, fetch_index(key, today - timedelta(days=10), today + timedelta(days=1)))
    return f"국내 {today} {n}종목" + (" + 국내 지수 2개" if n else " (휴장이거나 아직 자료 없음)")


def run_close(today: date) -> DailyReport:
    """장 마감 뒤 가격만 받는 짧은 실행. run_daily.jsonl 에 target=today 로 남는다."""
    report = DailyReport(today.isoformat(), datetime.now(KST).isoformat(timespec="seconds"))
    run_step(report, "장 마감 국내 가격", collect_closing_prices, today)
    write_log(report)
    return report


def watch_us_tickers() -> list[str]:
    """8-K 를 볼 미국 종목: 탭 2 에 나오는 종목 (가장 최근 겹침 결과). 없으면 빈 목록."""
    from db import get_conn

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT DISTINCT ticker FROM overlap_results
               WHERE calc_date = (SELECT max(calc_date) FROM overlap_results)"""
        ).fetchall()
    return sorted(r[0] for r in rows if r[0] and not r[0].isdigit())


def collect_sources(target: date) -> str:
    """공시·거시 발표·미국 8-K 를 따로 받는다. 하나가 실패해도 나머지는 받고, 끝에 실패한 것만 모아 올린다.

    예전에는 한 줄로 이어 불러서 2026-12-08 공시(DART) 시간 초과 때 거시·8-K 까지 못 받았다.
    """
    from collectors import sources

    jobs = [("공시", ["dart", target.isoformat(), "--save"]),
            ("거시 발표", ["macro", target.isoformat(), "--save"])]
    us = watch_us_tickers()
    if us:
        jobs.append(("미국 8-K", ["sec", target.isoformat(), *us, "--save"]))
    done, failed = [], []
    for name, argv in jobs:
        try:
            code = sources.main(argv)
        except Exception as e:  # noqa: BLE001  하나 때문에 나머지를 멈추지 않는다
            traceback.print_exc()
            failed.append(f"{name}: {e.__class__.__name__}: {str(e)[:120]}")
            continue
        if code == 0:
            done.append(name)
        else:
            failed.append(f"{name}: 종료 코드 {code}")
    if failed:
        raise RuntimeError(f"받음 {', '.join(done) or '없음'} / 실패 {'; '.join(failed)}")
    return f"받음 {', '.join(done)}"


def collect_etf(target: date) -> int:
    """target 부터 최근 거래일까지 빠진 날만 받는다 (#87 리뷰). 평소(08:00)에는 today 와 같고,
    --date 로 다시 돌리거나 전날 수집이 실패했을 때도 그날 스냅샷이 채워져 ETF 추세 계산 날짜와 맞는다."""
    from collectors import etf_holdings

    return etf_holdings.main(["backfill", target.isoformat()])  # 실패하면 1 (B 요청 4)


def compute_etf_trend(target: date) -> int:
    from compute import etf_trend

    return etf_trend.main(["--date", target.isoformat(), "--save"])


# ------------------------------------------------------------------
# 2. 선별 점수 (DB 표 → source_select 함수)
# ------------------------------------------------------------------

def load_series(conn, ticker: str, until: date, n: int = 300) -> pd.DataFrame:
    """그 종목의 until 이하 마지막 n 거래일. 컬럼 market_date, close, volume (오름차순)."""
    rows = conn.execute(
        """SELECT market_date, close, volume FROM prices WHERE ticker = %s AND market_date <= %s
           ORDER BY market_date DESC LIMIT %s""",
        (ticker, until, n),
    ).fetchall()
    df = pd.DataFrame(rows, columns=["market_date", "close", "volume"]).iloc[::-1].reset_index(drop=True)
    df["close"] = df["close"].astype(float)
    return df


def own_scores_on(series: pd.DataFrame, day: date) -> dict:
    """지수·미국 종목: 그날까지의 거래량·일간 수익률로 자기 과거 252일 대비 점수 (source_select.own_history_score)."""
    s = series[series["market_date"] <= day]
    if s.empty or s["market_date"].iloc[-1] != day:
        return {"vol_score": 0, "ret_score": 0, "score": 0}
    returns = s["close"].pct_change().dropna().tolist()
    return own_history_score(s["volume"].astype(float).tolist(), returns)


def kr_day_table(conn, day: date) -> pd.DataFrame:
    """그날 국내 전 종목 ticker, volume, chg_pct (전 거래일 종가 대비 %)."""
    rows = conn.execute(
        """SELECT p.ticker, p.volume, (p.close / prev.close - 1) * 100
           FROM prices p
           JOIN LATERAL (SELECT close FROM prices q WHERE q.ticker = p.ticker AND q.market_date < p.market_date
                         ORDER BY q.market_date DESC LIMIT 1) prev ON true
           WHERE p.market = 'KR' AND p.market_date = %s AND prev.close > 0""",
        (day,),
    ).fetchall()
    df = pd.DataFrame(rows, columns=["ticker", "volume", "chg_pct"])
    df["chg_pct"] = df["chg_pct"].astype(float)
    return df


class Scorer:
    """반응일마다 국내 전 종목 점수표를 한 번만 만든다."""

    def __init__(self, conn):
        self.conn = conn
        self._kr: dict[date, pd.DataFrame] = {}
        self._calendar: dict[str, list[date]] = {}

    def calendar(self, market: str, ticker: str | None) -> list[date]:
        key = "KS11" if market == "KR" else ("IXIC" if market == "US" else ticker)
        if key not in self._calendar:
            self._calendar[key] = load_series(self.conn, key, date.today(), 400)["market_date"].tolist()
        return self._calendar[key]

    def kr_scores(self, day: date) -> pd.DataFrame:
        if day not in self._kr:
            from collectors.prices import load_volume_history

            table = kr_day_table(self.conn, day)
            history = load_volume_history(self.conn, table["ticker"].tolist(), day)
            self._kr[day] = cross_section_scores(table, history).set_index("ticker")
        return self._kr[day]

    def score(self, src: dict) -> tuple[int, int]:
        """(거래량 점수, 수익률 점수). 반응일 후보 중 합이 가장 큰 날. 볼 종목이 없으면 (0, 0)."""
        market, ticker = src.get("market"), src.get("ticker")
        if not ticker or market not in ("KR", "US", "INDEX"):
            return 0, 0
        days_cal = self.calendar(market, ticker)
        close_market = INDEX_MARKET.get(ticker) if market == "INDEX" else market  # 지수는 그 시장의 마감 시각
        if src.get("published_at") and close_market in ("KR", "US"):
            day = reaction_day(src["published_at"], close_market, days_cal)
            days = [day] if day else []
        else:  # DART·거시 발표처럼 시각을 모르면 당일과 다음 거래일 (데이터가 있는 날만)
            days = reaction_window_date_only(src["published_date"], days_cal)
        best = (0, 0)
        for d in days:
            if market == "KR":
                table = self.kr_scores(d)
                row = table.loc[ticker] if ticker in table.index else None
                s = (int(row["vol_score"]), int(row["ret_score"])) if row is not None else (0, 0)
            else:
                o = own_scores_on(load_series(self.conn, ticker, d), d)
                s = (o["vol_score"], o["ret_score"])
            best = max(best, s, key=sum)
        return best


def load_day_sources(conn, target: date) -> list[dict]:
    """기준일(target) 직전 거래일 다음 날부터 target 까지 나온 1차 자료. 주말·휴일 발표도 다음 거래일에 잡힌다.
    이미 카드가 된 자료는 뺀다 (#87 리뷰). 같은 --date 로 다시 돌려도 같은 자료로 또 출제하지 않는다."""
    prev = conn.execute(
        "SELECT max(market_date) FROM prices WHERE ticker = 'KS11' AND market_date < %s", (target,)
    ).fetchone()[0] or target - timedelta(days=1)
    cur = conn.execute(
        """SELECT id, source_type, source_key, category, title, url, issuer_name, ticker, market,
                  published_date, published_at, numbers
           FROM raw_sources r
           WHERE published_date > %s AND published_date <= %s
             AND source_type <> 'price'  -- 차트 종목 카드 자료(stock_move)는 stock_move_card 단계가 따로 쓴다
             AND NOT EXISTS (SELECT 1 FROM card_sources cs WHERE cs.source_id = r.id)
           ORDER BY id""",
        (prev, target),
    )
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def event_key(src: dict) -> str:
    """같은 회사·사건 판정 (source_select.select 가 1건만 남긴다). 회사는 종목, 거시는 분류."""
    return src.get("ticker") or src.get("issuer_name") or f"{src['source_type']}:{src['category']}"


def to_candidate(src: dict, vol: int, ret: int) -> Candidate:
    published = src.get("published_at") or datetime.combine(src["published_date"], datetime.min.time(), KST)
    return Candidate(source_id=str(src["id"]), event_key=event_key(src), published_at=published,
                     vol_score=vol, ret_score=ret, extra={"source": src})


def score_sources(target: date) -> list[Candidate]:
    from db import get_conn

    with get_conn() as conn:
        sources = load_day_sources(conn, target)
        scorer = Scorer(conn)
        cands = [to_candidate(s, *scorer.score(s)) for s in sources]
    print(f"  자료 {len(cands)}건, 1점 이상 {sum(c.score >= 1 for c in cands)}건")
    return cands


# ------------------------------------------------------------------
# 3. 분류(Haiku) → 고르기 → 출제(Sonnet, 검증·pending 저장 포함)
# ------------------------------------------------------------------

def classify_candidates(cands: list[Candidate]) -> list[Candidate]:
    """점수 1점 이상 중 상위 MAX_CLASSIFY 건만 분류한다. card_type·start_concept·theme 을 채운다."""
    from generate.classify import classify, load_concepts, load_edges, load_etf_tickers

    concepts, edges, etf = load_concepts(), load_edges(), load_etf_tickers()
    theme = {c.id: c.theme for c in concepts}
    top = sorted((c for c in cands if c.score >= 1), key=lambda c: -c.score)[:MAX_CLASSIFY]
    for c in top:
        r = classify(c.extra["source"], concepts, edges, etf)
        c.card_type, c.start_concept, c.theme = r.card_type, r.start_concept, theme.get(r.start_concept)
        c.extra["classify"] = r
    return top


def compose_selected(picked: list[Candidate], card_date: date) -> list[int]:
    """고른 자료마다 출제. 만든 카드 id 는 c.extra['card_id'] 에도 남긴다 (차트 카드 표시용)."""
    from generate.compose import compose
    from generate.stock_move_card import link_same_day

    ids = []
    for c in picked:
        res = compose(c.extra["source"], c.extra["classify"], card_date)
        print(f"  {c.extra['source']['title'][:30]} → card_id={res.card_id} 호출 {res.calls}회 "
              f"${res.cost_usd:.3f} {('; '.join(res.errors))[:120]}")
        if res.card_id:
            ids.append(res.card_id)
            c.extra["card_id"] = res.card_id
            if c.extra.get("same_day"):  # 차트 종목 카드: 같은 날 그 종목 자료를 출처로 묶는다
                link_same_day(res.card_id, c.extra["same_day"])
    if picked and not ids:
        raise RuntimeError("고른 자료로 카드를 하나도 만들지 못했어요")
    return ids


def load_caps(target: date) -> dict[str, float] | None:
    """그날 국내 전 종목 시가총액 (홈 차트 하한용, stock_move_card.market_caps). 못 받으면 None → 하한을 보지 않는다."""
    from generate.stock_move_card import market_caps

    return market_caps(target)


def etf_move_candidate(target: date, picked: list[Candidate]) -> Candidate | None:
    """분석 자료 연결 카드 후보: 액티브 ETF 가 보유 수량을 가장 많이 바꾼 종목 (generate/etf_move_card.py).
    이미 고른 종목은 뺀다. 고를 종목이 없으면 None."""
    from db import get_conn
    from generate.etf_move_card import prepare

    exclude = {c.extra["source"].get("ticker") for c in picked if c.extra.get("source", {}).get("ticker")}
    with get_conn() as conn:
        cand = prepare(conn, target, exclude)
        conn.commit()
    if cand:
        print(f"  분석 자료 연결 카드 후보: {cand.extra['source']['title']}")
    return cand


def split_linked(top: list[Candidate]) -> tuple[Candidate | None, list[Candidate]]:
    """(분석 자료와 이어지는 자료 1건, 나머지 후보). 같은 회사·사건의 다른 자료는 나머지에서도 뺀다."""
    from generate.lab_link import pick

    linked = pick(top)
    if linked is None:
        return None, list(top)
    return linked, [c for c in top if c is not linked and c.event_key != linked.event_key]


def stock_move_candidate(target: date, picked: list[Candidate]) -> Candidate | None:
    """그날 시장 반응 1위 국내 종목의 움직임 카드 후보 (generate/stock_move_card.py). 이미 고른 종목은 뺀다."""
    from db import get_conn
    from generate.stock_move_card import prepare

    exclude = {c.extra["source"].get("ticker") for c in picked if c.extra.get("source", {}).get("ticker")}
    with get_conn() as conn:
        cand = prepare(conn, target, Scorer(conn).kr_scores(target), exclude)
        conn.commit()
    if cand:
        print(f"  차트 종목 카드 후보: {cand.extra['source']['title']} (점수 {cand.score})")
    return cand


def ensure_chart_card(picked: list[Candidate], target: date, card_date: date) -> list[int]:
    """출제 뒤: 시가총액 하한을 넘는 종목 카드 중 점수 1위를 차트 카드로 표시한다 (cards.model_info.select.chart).
    그런 카드를 하나도 만들지 못했으면(출제 실패 등) 시장 반응 1위 종목 카드를 한 번 더 만들어 본다
    (이미 종목 움직임 카드를 만든 날은 다시 만들지 않는다: 하한을 넘는 종목이 없어 하한 없이 고른 날).
    새로 만든 카드 id 를 돌려준다."""
    from generate.stock_move_card import (chart_candidate, is_big, is_stock_candidate, save_select_info,
                                          select_info)

    caps = load_caps(target)
    made = [c for c in picked if c.extra.get("card_id")]
    new_ids: list[int] = []
    has_move_card = any(c.is_price_card and is_stock_candidate(c) for c in made)
    if not any(is_big(c, caps) for c in made) and not has_move_card:
        filler = stock_move_candidate(target, picked)  # 출제에 실패한 종목은 빼고 다음 종목
        if filler is not None:
            new_ids = compose_selected([filler], card_date)
            made.append(filler)
    chart = chart_candidate([c for c in made if c.extra.get("card_id")], caps)
    save_select_info(select_info(made, chart))
    if chart is None:
        raise RuntimeError("차트를 그릴 종목 카드를 만들지 못했어요")
    print(f"  차트 카드: card_id={chart.extra['card_id']} {chart.extra['source'].get('ticker')}")
    return new_ids


def debate_cards(card_ids: list[int]) -> str:
    """판단해보기 피드백용 낙관·비관 토론 (A, generate/debate.py). 토론이 rejected 여도 채점은 토론 없이 되므로
    단계 실패로 보지 않는다. 예외(DB·API 오류)만 실패."""
    from generate.debate import generate

    results = generate(card_ids)
    for r in results:
        print(f"  card_id={r.card_id} 토론 {r.status} 호출 {r.calls}회 {('; '.join(r.errors))[:120]}")
    return f"published {sum(r.status == 'published' for r in results)}/{len(results)}"


def request_new_concepts(card_ids: list[int]) -> str:
    """오늘 카드의 개념 단계 용어 중 개념 사전에 없는 것을 logs/concept_requests.jsonl 에 요청으로 쌓는다 (사람1, #266).
    개념 사전은 고치지 않는다 (사람이 검토 파일에서 정한 뒤 build_map → load_map). 요청이 없어도 성공."""
    from concepts.concept_requests import run
    from db import get_conn

    with get_conn() as conn:
        out = run(conn, card_ids)
    for r in out:
        print(f"  card_id={r['card_id']} 새 용어 {r['term']} ({'제안 있음' if r['suggestion'] else '두 답이 달라 제안 없음'})")
    return f"요청 {len(out)}개"


# ------------------------------------------------------------------
# 실행
# ------------------------------------------------------------------

# ------------------------------------------------------------------
# 4. 탭 2 카드 ③ 지금은 갱신 (기준일 이후 주가·자료·오늘 배운 개념은 날마다 바뀐다)
# ------------------------------------------------------------------

def fill_quiz_bank(card_ids: list[int]) -> str:
    """오늘 만든 카드의 개념 퀴즈를 문제 은행에 미리 채운다 (tutor/bank.py, 013). 실패해도 하루 작업은 실패로 치지 않는다:
    은행이 비어 있어도 튜터는 그 자리에서 문제를 만들어 낸다. 월 한도 여유분을 넘으면 조용히 멈춘다."""
    try:
        from db import get_conn
        from tutor import bank

        return bank.fill_cards(get_conn, card_ids, limit=bank.DAILY_MAX)
    except Exception as e:  # noqa: BLE001  채우기 때문에 하루 작업을 실패로 남기지 않는다
        return f"건너뜀 ({e.__class__.__name__}: {e})"


def load_published_reasons(conn) -> list[tuple[date, str, list[dict]]]:
    """가장 최근 13F 분기의 published 이유 카드 (분기, 티커, reasons JSON). 카드 ②는 분기마다 scripts/run_reasons.py 가 만든다."""
    return conn.execute(
        """SELECT big_period_end, ticker, reasons FROM stock_reasons
           WHERE status = 'published' AND big_period_end = (SELECT max(big_period_end) FROM stock_reasons)
           ORDER BY ticker""",
    ).fetchall()


def refresh_now_views(today: date) -> str:
    """published 이유 카드마다 미국 종목 가격을 기준일부터 채우고 카드 ③(now_view)을 다시 만든다.

    결과는 "갱신 n/m종목" 문자열 (run_step 은 int 를 종료 코드로 보므로 개수를 int 로 돌려주지 않는다).
    종목 하나가 실패해도 나머지는 계속하고, 하나라도 실패하면 마지막에 예외로 단계 실패를 알린다.
    """
    from collectors.prices import fetch_us, save_prices
    from db import get_conn
    from generate import reasons, stock_now

    done, failed = 0, []
    with get_conn() as conn:
        rows = load_published_reasons(conn)
    for period, ticker, raw in rows:
        try:
            with get_conn() as conn:
                save_prices(conn, fetch_us(ticker, period - timedelta(days=10), today))
                conn.commit()
            now = stock_now.generate({"ticker": ticker}, period, reasons.reasons_from_json(raw), today)
            with get_conn() as conn:
                done += reasons.save_now_view(conn, period, ticker, now.to_json())
                conn.commit()
        except Exception as e:  # noqa: BLE001  종목 하나 때문에 나머지를 멈추지 않는다
            failed.append(f"{ticker}: {e.__class__.__name__}: {str(e)[:80]}")
    summary = f"갱신 {done}/{len(rows)}종목"
    if failed:
        raise RuntimeError(f"{summary}, 실패: {'; '.join(failed)}")
    return summary


def previous_trading_day(today: date) -> date:
    from collectors.prices import kr_trading_days

    return kr_trading_days(today - timedelta(days=1), 1)[-1]


def run(target: date, card_date: date, collect: bool = True, llm: bool = True) -> DailyReport:
    report = DailyReport(target.isoformat(), datetime.now(KST).isoformat(timespec="seconds"))
    if collect:
        run_step(report, "가격", collect_prices, target)
        run_step(report, "1차 자료", collect_sources, target)
        run_step(report, "ETF 구성종목", collect_etf, target)
        run_step(report, "ETF 추세", compute_etf_trend, target)
    cands = run_step(report, "선별 점수", score_sources, target) or []
    if llm:
        top = (run_step(report, "분류", classify_candidates, cands) or []) if cands else []
        # 분석 자료 연결 카드 1장: 실적 공시·거시 발표가 있으면 그중 1위, 없으면 액티브 ETF 움직임 카드 (lab_link)
        linked, rest = split_linked(top)
        picked = select(rest, MAX_CARDS - 1)
        if linked is None:
            linked = run_step(report, "분석 자료 연결 카드", etf_move_candidate, target, picked)
        if linked is None:  # 이어지는 자료도, 움직인 ETF 종목도 없는 날은 선별 카드로 4장을 채운다
            picked = select(top, MAX_CARDS)
        others = [linked] if linked else []
        # 탭 1 차트 규칙: 하루 카드 중 최소 1장은 시가총액 하한을 넘는 종목 카드. 없으면 점수 최하위를 빼고 시장 반응 1위 종목 카드
        from generate.stock_move_card import is_big, with_stock_card

        caps = load_caps(target)
        if not any(is_big(c, caps) for c in [*picked, *others]):
            filler = run_step(report, "차트 종목 카드", stock_move_candidate, target, [*picked, *others])
            picked = with_stock_card(picked, filler, MAX_CARDS - len(others), caps, others)
        picked = [*picked, *others]
        print(f"  고른 자료 {len(picked)}건: " + ", ".join(c.extra["source"]["title"][:20] for c in picked))
        report.card_ids = (run_step(report, "출제", compose_selected, picked, card_date) or []) if picked else []
        report.card_ids += run_step(report, "차트 카드 표시", ensure_chart_card, picked, target, card_date) or []
        if report.card_ids:
            run_step(report, "토론", debate_cards, report.card_ids)
            run_step(report, "개념 사전 새 용어 요청", request_new_concepts, report.card_ids)
            run_step(report, "개념 퀴즈 은행 채우기", fill_quiz_bank, report.card_ids)
    if llm:  # --no-llm 이면 문장 없는 카드 ③으로 덮어쓰지 않게 건너뛴다
        run_step(report, "탭2 지금은", refresh_now_views, card_date)
    write_log(report)
    print(f"\n{'완료' if report.ok else '실패한 단계가 있어요'}: 카드 {report.card_ids or '없음'}")
    return report


def write_log(report: DailyReport, path: Path | None = None) -> None:
    path = path or LOG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({**asdict(report), "ok": report.ok}, ensure_ascii=False) + "\n")


def schedule() -> None:
    """매일 SCHEDULE_TIME(KST)에 run. 프로세스가 떠 있는 동안만 돈다 (배포 때는 컨테이너로 띄운다)."""
    from apscheduler.schedulers.blocking import BlockingScheduler

    sched = BlockingScheduler(timezone=KST)

    def job():
        today = datetime.now(KST).date()
        run(previous_trading_day(today), today)

    def close_job():
        today = datetime.now(KST).date()
        if today.weekday() < 5:  # 주말은 장이 없다 (공휴일은 KRX 가 빈 표를 줘서 0종목으로 끝난다)
            run_close(today)

    sched.add_job(job, "cron", hour=SCHEDULE_TIME[0], minute=SCHEDULE_TIME[1], misfire_grace_time=3600)
    for h, m in CLOSE_TIMES:
        sched.add_job(close_job, "cron", hour=h, minute=m, misfire_grace_time=1800)
    closes = "·".join(f"{h:02d}:{m:02d}" for h, m in CLOSE_TIMES)
    print(f"매일 {SCHEDULE_TIME[0]:02d}:{SCHEDULE_TIME[1]:02d} KST 에 실행합니다. "
          f"평일 {closes} 에는 그날 국내 가격만 받습니다. 멈추려면 Ctrl+C")
    sched.start()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="하루 파이프라인")
    parser.add_argument("--date", help="기준 거래일 YYYY-MM-DD (없으면 오늘 이전 가장 최근 국내 거래일)")
    parser.add_argument("--skip-collect", action="store_true", help="수집·계산을 건너뛴다")
    parser.add_argument("--no-llm", action="store_true", help="분류·출제를 건너뛴다 (Claude 호출 없음)")
    parser.add_argument("--schedule", action="store_true", help="매일 08:00 KST 에 실행 (+ 평일 장 마감 뒤 국내 가격)")
    parser.add_argument("--close-prices", action="store_true", help="오늘(또는 --date) 국내 가격만 받는다 (장 마감 뒤)")
    args = parser.parse_args(argv)
    if args.schedule:
        schedule()
        return 0
    today = datetime.now(KST).date()
    if args.close_prices:
        report = run_close(date.fromisoformat(args.date) if args.date else today)
        return 0 if report.ok else 1
    target = date.fromisoformat(args.date) if args.date else previous_trading_day(today)
    report = run(target, today, collect=not args.skip_collect, llm=not args.no_llm)
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
