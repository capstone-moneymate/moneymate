"""액티브 ETF 움직임 카드·분석 자료 연결 규칙 테스트 (DB·네트워크 없음). 손계산 예시가 정답이다."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from compute.source_select import Candidate
from generate.etf_move_card import (MIN_MOVE, QTY_FROM, Row, as_quantity, build_source, change_text, moved,
                                    pick_move, row_text, shares_text)
from generate.lab_link import lab_topic, pick

KST = ZoneInfo("Asia/Seoul")
D = date(2026, 11, 27)
Q = date(2026, 9, 30)
TIME, KOACT = "426030", "0015B0"
NAMES = {TIME: "TIME 미국나스닥100액티브", KOACT: "KoAct 미국나스닥성장기업액티브"}


def row(etf, ticker, day, trend=None, shares=100.0, name=None, snapshot=D, prev=None, base=None):
    return Row(etf, snapshot, ticker, name or ticker, shares, day, trend, Q, prev, base)


# --- 고르기 ---

def test_moved_has_lower_bound_only():
    assert (MIN_MOVE, QTY_FROM) == (0.05, 1.0)
    assert moved(0.05) and moved(-0.05) and moved(1.0) and moved(61.165)  # 상한은 없다 (+6,116% 도 쓴다)
    assert not moved(0.0499) and not moved(None)


def test_pick_prefers_both_etfs_same_direction_over_bigger_single_move():
    rows = [
        row(TIME, "AMD", 0.30),                           # 한 곳만 +30%
        row(TIME, "GOOGL", 0.09), row(KOACT, "GOOGL", 0.61),  # 두 곳 모두 늘림 → 먼저
        row(TIME, "MSFT", -0.06), row(KOACT, "MSFT", 0.34),   # 방향이 달라 '함께'가 아니다
    ]
    assert pick_move(rows) == ("GOOGL", "day")


def test_pick_biggest_move_then_ticker_order():
    rows = [row(TIME, "AMD", -0.10), row(KOACT, "MU", -0.49), row(TIME, "KO", 0.49)]
    assert pick_move(rows) == ("KO", "day")          # |0.49| 동점 → 종목 코드 순 (KO < MU)
    assert pick_move(rows, {"KO"}) == ("MU", "day")  # 최근에 나온 종목은 뺀다
    assert pick_move(rows, {"KO", "MU"}) == ("AMD", "day")


def test_pick_skips_small_no_ticker_and_null():
    rows = [
        row(KOACT, None, 0.40),        # 종목 코드가 없는 행 (13F 큰손이 안 가진 종목)
        row(TIME, "NVDA", None),       # 전 거래일에 없던 종목
        row(TIME, "AAPL", 0.049),      # 5% 미만
    ]
    assert pick_move(rows) is None


def test_pick_takes_very_large_move():
    # 배포 DB 11/16: KoAct AVGO 1.03주 → 64.03주 (+6,116%), 같은 날 TIME 은 +22.2%. 두 ETF 모두 늘림 → 먼저
    rows = [row(KOACT, "AVGO", 61.165, shares=64.03, prev=1.03), row(TIME, "AVGO", 0.2222),
            row(TIME, "AMD", 0.97)]
    assert pick_move(rows) == ("AVGO", "day")
    assert pick_move([rows[0], rows[2]]) == ("AVGO", "day")  # 한 곳만이어도 변화가 가장 크다


def test_pick_falls_back_to_trend_only_when_no_day_move():
    rows = [row(TIME, "AMD", 0.01, trend=0.34), row(KOACT, "MU", 0.0, trend=-0.20)]
    assert pick_move(rows) == ("AMD", "trend")
    assert pick_move(rows + [row(TIME, "KO", 0.05, trend=0.9)]) == ("KO", "day")  # 하루 변화가 있으면 그것이 먼저
    assert pick_move([]) is None


# --- 문구 ---

def test_shares_and_row_text():
    assert shares_text(1234.0) == "1,234" and shares_text(54.21) == "54.21"
    r = row(KOACT, "AMD", -0.0983, trend=0.3376, shares=54.21)
    assert row_text(r) == "1CU 기준 보유 54.21주 · 전 거래일 대비 -9.8% · 9/30 대비 +33.8%"


def test_big_change_is_written_as_quantities():
    # 100% 까지는 비율, 넘으면 이전 수량 → 지금 수량 (손계산: 64.03 / 1.03 - 1 = 61.165)
    assert not as_quantity(1.0, 50.0) and as_quantity(1.0001, 50.0)
    assert not as_quantity(61.165, None)                            # 이전 수량을 모르면 비율로
    assert change_text("전 거래일", 0.0938, 96.0, 105.0) == "전 거래일 대비 +9.4%"
    assert change_text("전 거래일", 61.165, 1.03, 64.03) == "전 거래일 1.03주 → 64.03주"
    assert change_text("전 거래일", 61.165, None, 64.03) == "전 거래일 대비 +6,116.5%"
    assert change_text("9/30", 126.87, 1.0, 127.51) == "9/30 1주 → 127.51주"
    avgo = row(KOACT, "AVGO", 61.165, trend=62.5689, shares=64.03, prev=1.03, base=1.01)
    assert row_text(avgo) == "1CU 기준 보유 64.03주 · 전 거래일 1.03주 → 64.03주 · 9/30 1.01주 → 64.03주"
    down = row(KOACT, "NVDA", -0.8781, trend=-0.9492, shares=4.85, prev=39.79, base=95.5)  # 줄임은 100% 를 넘지 않는다
    assert row_text(down) == "1CU 기준 보유 4.85주 · 전 거래일 대비 -87.8% · 9/30 대비 -94.9%"


def test_build_source_big_move_title_uses_quantities():
    rows = [row(KOACT, "AVGO", 61.165, shares=64.03, prev=1.03, name="BROADCOM LTD"),
            row(TIME, "AVGO", 0.2222, shares=55.0, prev=45.0, name="BROADCOM LTD")]
    src = build_source("AVGO", rows, "day", NAMES)
    # 수량은 KoAct 한 곳의 값이라 "2곳"으로 묶지 않는다
    assert src["title"] == "KoAct 미국나스닥성장기업액티브, BROADCOM LTD 보유 수량 전 거래일 1.03주 → 64.03주로 늘림"
    n = src["numbers"]
    assert n[f"{NAMES[KOACT]} (2026-11-27 기준)"] == "1CU 기준 보유 64.03주 · 전 거래일 1.03주 → 64.03주"
    assert n[f"{NAMES[TIME]} (2026-11-27 기준)"] == "1CU 기준 보유 55주 · 전 거래일 대비 +22.2%"
    assert n["고른 기준"].endswith("(두 ETF 가 같은 방향)")


def test_build_source_single_etf_by_hand():
    rows = [row(KOACT, "AMD", -0.0983, trend=0.3376, shares=54.21, name="ADVANCED MICRO DEVICES"),
            row(TIME, "AMD", 0.001, trend=0.02, shares=300.0, name="ADVANCED MICRO DEVICES")]  # TIME 은 안 움직임 → 안 적는다
    src = build_source("AMD", rows, "day", NAMES)
    assert src["source_type"] == "price" and src["category"] == "etf_move"
    assert src["source_key"] == "AMD_etf_move_2026-11-27"
    assert src["title"] == "KoAct 미국나스닥성장기업액티브, ADVANCED MICRO DEVICES 보유 수량 전 거래일 대비 9.8% 줄임"
    assert src["issuer_name"] == NAMES[KOACT] and src["ticker"] == "AMD" and src["market"] == "US"
    assert src["url"].endswith("code=0015B0")
    assert src["published_date"] == D and src["published_at"] == datetime(2026, 11, 27, 15, 30, tzinfo=KST)
    n = src["numbers"]
    assert n["종목"] == "ADVANCED MICRO DEVICES(AMD)" and n["기준일"] == "2026-11-27"
    assert n["고른 기준"] == "액티브 ETF 보유 수량이 전 거래일 대비 가장 많이 바뀐 종목"
    assert n[f"{NAMES[KOACT]} (2026-11-27 기준)"] == "1CU 기준 보유 54.21주 · 전 거래일 대비 -9.8% · 9/30 대비 +33.8%"
    assert not any(k.startswith("TIME") for k in n)
    assert "이유를 밝히지 않는다" in n["읽을 때 주의"]


def test_build_source_two_etfs_together_and_trend_basis():
    rows = [row(TIME, "GOOGL", 0.0938, shares=120.0, name="ALPHABET INC-CL A"),
            row(KOACT, "GOOGL", 0.613, shares=8.5, name="ALPHABET INC-CL A")]
    src = build_source("GOOGL", rows, "day", NAMES)
    assert src["title"] == "액티브 ETF 2곳, ALPHABET INC-CL A 보유 수량 전 거래일 대비 61.3% 늘림"  # 가장 크게 바꾼 값
    assert src["issuer_name"] == NAMES[KOACT]                       # 가장 크게 바꾼 ETF 가 대표
    assert src["numbers"]["고른 기준"].endswith("(두 ETF 가 같은 방향)")
    assert list(src["numbers"])[3:5] == [f"{NAMES[KOACT]} (2026-11-27 기준)", f"{NAMES[TIME]} (2026-11-27 기준)"]

    trend = build_source("AMD", [row(TIME, "AMD", 0.01, trend=0.3376)], "trend", NAMES)
    assert trend["title"] == "TIME 미국나스닥100액티브, AMD 보유 수량 9/30 대비 33.8% 늘림"
    assert trend["numbers"]["고른 기준"] == "액티브 ETF 보유 수량이 분기 말 대비 가장 많이 바뀐 종목"


def test_build_source_rejects_ticker_without_move():
    with pytest.raises(ValueError):
        build_source("AMD", [row(TIME, "AMD", 0.01)], "day", NAMES)


# --- 분석 자료 연결 ---

def test_lab_topic_mapping():
    assert lab_topic({"source_type": "dart", "category": "earnings"}) == "aern"
    assert lab_topic({"source_type": "sec_8k", "category": "earnings"}) == "aern"
    assert lab_topic({"source_type": "macro", "category": "fomc"}) == "amacro"
    assert lab_topic({"source_type": "macro", "category": "bok_rate"}) == "amacro"
    assert lab_topic({"source_type": "price", "category": "etf_move"}) == "aetf"
    assert lab_topic({"source_type": "dart", "category": "buyback"}) is None
    assert lab_topic({"source_type": "price", "category": "stock_move"}) is None
    assert lab_topic(None) is None


def cand(key, vol, ret, concept="x", price=False, **src):
    return Candidate(key, key, datetime(2026, 11, 27, 9, tzinfo=KST), vol_score=vol, ret_score=ret,
                     start_concept=concept, is_price_card=price, extra={"source": {"title": key, **src}})


def test_pick_linked_is_top_scored_linkable_source():
    buyback = cand("자사주", 3, 3, source_type="dart", category="buyback")     # 6점이지만 이어지는 자료가 없다
    earn = cand("실적", 1, 2, source_type="dart", category="earnings")         # 3
    fomc = cand("FOMC", 2, 2, source_type="macro", category="fomc")            # 4 → 1위
    assert pick([buyback, earn, fomc]) is fomc
    assert pick([buyback]) is None


def test_pick_linked_needs_score_and_start_concept():
    zero = cand("실적 0점", 0, 0, source_type="dart", category="earnings")
    no_concept = cand("실적 개념 없음", 3, 3, concept=None, source_type="dart", category="earnings")
    ok = cand("실적", 1, 0, source_type="dart", category="earnings")
    assert pick([zero, no_concept]) is None
    assert pick([zero, no_concept, ok]) is ok
