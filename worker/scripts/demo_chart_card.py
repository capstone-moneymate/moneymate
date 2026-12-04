"""시연용: 정한 국내 종목의 그날 주가 움직임 카드를 만든다 (탭 1 홈 차트·차트의 지난 뉴스 ○ 준비).

하루 작업(run_daily)은 그날 시장 반응 1위 종목으로만 움직임 카드를 만든다. 이 스크립트는 종목과 날짜를 사람이 정한다.
숫자(종가·등락률·거래량 배수·선별 점수)는 run_daily 와 같은 코드가 prices 에서 계산하고, 문장만 compose 가 쓴다.
"1위 종목"이라는 말은 자료에서 뺀다 (정한 종목이지 1위가 아니다).

사용 예 (worker 폴더에서):
    python -m scripts.demo_chart_card 000660 2026-11-25             # 자료만 보여 준다 (저장·호출 없음)
    python -m scripts.demo_chart_card 000660 2026-11-25 --apply     # 카드 생성. card_date 는 다음 날(2026-11-26)
    python -m scripts.demo_chart_card 000660 2026-12-10 --apply --chart   # 12/11 카드로 만들고 그날 홈 차트로 지정

--chart 는 같은 card_date 의 다른 카드에서 차트 표시(model_info.select.chart)를 내리고 이 카드에만 올린다.
같은 종목·같은 날 움직임 카드가 이미 있으면 새로 만들지 않는다 (--chart 만 주면 그 카드를 차트로 지정).
되돌리기: UPDATE cards SET status = 'rejected' WHERE id = <카드 id> (화면에서 사라진다).
"""
import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # worker/ 를 import 경로에

from compute.source_select import Candidate  # noqa: E402
from db import get_conn  # noqa: E402
from generate import stock_move_card as smc  # noqa: E402


def build(conn, ticker: str, day: date) -> tuple[dict, list[dict], int, int]:
    """(raw_sources 한 줄, 같은 날 자료, 거래량 점수, 수익률 점수). 그날 가격이 없으면 ValueError."""
    from run_daily import Scorer

    bars = smc.recent_bars(conn, ticker, day)
    if len(bars) < 2 or bars[-1][0] != day or not bars[-2][1]:
        raise ValueError(f"{ticker} 의 {day} 가격(또는 전 거래일 가격)이 prices 에 없어요")
    scores = Scorer(conn).kr_scores(day)
    vol_score = int(scores.loc[ticker, "vol_score"]) if ticker in scores.index else 0
    ret_score = int(scores.loc[ticker, "ret_score"]) if ticker in scores.index else 0
    same_day = smc.same_day_sources(conn, ticker, day)
    src = smc.build_source(ticker, smc.stock_name(ticker), day, bars[-1][1], bars[-2][1], bars[-1][2],
                           smc.average_volume([b[2] for b in bars[:-1]]), vol_score, ret_score, same_day)
    src["numbers"]["선별 점수"] = f"거래량 {vol_score} + 수익률 {ret_score} = {vol_score + ret_score}"
    return src, same_day, vol_score, ret_score


def existing_card(conn, source_key: str) -> int | None:
    """이 자료가 대표 자료인 카드 (rejected 제외). 없으면 None."""
    row = conn.execute(
        """SELECT c.id FROM cards c
             JOIN card_sources cs ON cs.card_id = c.id AND cs.is_main
             JOIN raw_sources rs ON rs.id = cs.source_id
            WHERE rs.source_type = 'price' AND rs.source_key = %s AND c.status <> 'rejected'
            ORDER BY c.id LIMIT 1""",
        (source_key,),
    ).fetchone()
    return row[0] if row else None


def mark_chart(conn, card_id: int) -> date:
    """이 카드를 그 card_date 의 홈 차트 카드로 지정하고, 같은 날 다른 카드의 차트 표시는 내린다. card_date 를 돌려준다."""
    (card_date,) = conn.execute("SELECT card_date FROM cards WHERE id = %s", (card_id,)).fetchone()
    conn.execute(
        """UPDATE cards SET model_info = jsonb_set(model_info, '{select,chart}', 'false')
            WHERE card_date = %s AND id <> %s AND model_info -> 'select' ->> 'chart' = 'true'""",
        (card_date, card_id),
    )
    conn.execute(
        """UPDATE cards SET model_info = jsonb_set(
                   jsonb_set(coalesce(model_info, '{}'::jsonb), '{select}',
                             coalesce(model_info -> 'select', '{}'::jsonb)),
                   '{select,chart}', 'true')
            WHERE id = %s""",
        (card_id,),
    )
    return card_date


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ticker", help="국내 종목 코드 6자리 (예: 000660)")
    ap.add_argument("date", help="주가가 움직인 거래일 YYYY-MM-DD")
    ap.add_argument("--card-date", help="카드를 보여 줄 날짜 (없으면 거래일 다음 날)")
    ap.add_argument("--apply", action="store_true", help="저장하고 카드를 만든다 (없으면 자료만 보여 준다)")
    ap.add_argument("--chart", action="store_true", help="그 card_date 의 홈 차트 카드로 지정한다")
    args = ap.parse_args(argv)
    day = date.fromisoformat(args.date)
    card_date = date.fromisoformat(args.card_date) if args.card_date else day + timedelta(days=1)

    with get_conn() as conn:
        try:
            src, same_day, vol_score, ret_score = build(conn, args.ticker, day)
        except ValueError as e:
            print(e)
            return 1
        card_id = existing_card(conn, src["source_key"])
        print(f"{src['title']} · card_date {card_date}" + (f" · 이미 있는 카드 {card_id}" if card_id else ""))
        for k, v in src["numbers"].items():
            print(f"  {k}: {v}")
        if not args.apply:
            print("보기만 했어요. 만들려면 --apply")
            return 0
        if card_id is None:
            src = smc.save_source(conn, src)
            conn.commit()

    if card_id is None:
        from generate.classify import ClassifyResult
        from run_daily import compose_selected, debate_cards, fill_quiz_bank

        cls = ClassifyResult(card_type=1, start_concept=None, reason="시연용 종목 움직임 카드: 유형은 코드가 1로 정함")
        cand = Candidate(source_id=str(src["id"]), event_key=args.ticker, published_at=src["published_at"],
                         vol_score=vol_score, ret_score=ret_score, card_type=1, is_price_card=True,
                         extra={"source": src, "classify": cls, "same_day": same_day})
        (card_id,) = compose_selected([cand], card_date)
        smc.save_select_info(smc.select_info([cand], None))
        print("  토론:", debate_cards([card_id]))
        print("  개념 퀴즈 은행:", fill_quiz_bank([card_id]))

    if args.chart:
        with get_conn() as conn:
            print(f"  홈 차트 지정: card_id={card_id} ({mark_chart(conn, card_id)})")
            conn.commit()
    print(f"완료: card_id={card_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
