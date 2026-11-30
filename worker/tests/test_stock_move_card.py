"""차트 종목 카드 규칙 테스트 (DB·네트워크 없음). 손계산 예시가 정답이다."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

import run_daily as rd
from compute.source_select import Candidate
from generate.stock_move_card import (MIN_MARKET_CAP, average_volume, build_source, chart_candidate, is_big,
                                      is_stock_source, select_info, top_reactor, with_stock_card)

KST = ZoneInfo("Asia/Seoul")


def cand(key, vol, ret, ticker=None, market=None, price=False, **src_extra):
    src = {"title": key, "ticker": ticker, "market": market, **src_extra}
    return Candidate(key, key, datetime(2026, 11, 17, 9, tzinfo=KST), vol_score=vol, ret_score=ret,
                     start_concept="x", is_price_card=price, extra={"source": src})


def test_is_stock_source_only_kr_us_with_ticker():
    assert is_stock_source({"ticker": "005930", "market": "KR"})
    assert is_stock_source({"ticker": "NVDA", "market": "US"})
    assert not is_stock_source({"ticker": "KS11", "market": "INDEX"})  # 지수
    assert not is_stock_source({"ticker": None, "market": None})       # 거시 발표
    assert not is_stock_source(None)


def test_chart_candidate_is_top_score_stock():
    rate = cand("금리", 3, 3)                       # 점수 6이지만 종목이 아니다
    hynix = cand("하이닉스", 2, 2, "000660", "KR")  # 4
    nvda = cand("엔비디아", 3, 2, "NVDA", "US")     # 5 → 1위
    assert chart_candidate([rate, hynix, nvda]) is nvda
    assert chart_candidate([rate]) is None


def test_chart_candidate_tie_prefers_volume():
    a = cand("A", 1, 3, "000001", "KR")  # 4, 거래량 1
    b = cand("B", 3, 1, "000002", "KR")  # 4, 거래량 3 → 이긴다 (rank_key)
    assert chart_candidate([a, b]) is b


def test_with_stock_card_keeps_picked_when_stock_exists():
    picked = [cand("금리", 3, 3), cand("하이닉스", 1, 1, "000660", "KR")]
    filler = cand("반응1위", 3, 3, "123450", "KR", price=True)
    assert with_stock_card(picked, filler, 3) == picked


def test_with_stock_card_drops_lowest_macro_when_full():
    a, b, c = cand("금리", 3, 3), cand("고용", 2, 1), cand("물가", 1, 1)  # 6, 3, 2 → 물가가 최하위
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    assert with_stock_card([a, b, c], filler, 3) == [a, b, filler]


def test_with_stock_card_adds_when_room_or_empty():
    a = cand("금리", 3, 3)
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    assert with_stock_card([a], filler, 3) == [a, filler]
    assert with_stock_card([], filler, 3) == [filler]  # 자료가 하나도 없는 날에도 차트는 나온다
    assert with_stock_card([a], None, 3) == [a]        # 고를 종목이 없으면 그대로


# --- 시가총액 하한 (2026-12-01: 공시 카드에서 차트를 고를 때도 본다) ---

CAPS = {"000660": 400e12, "111110": 0.2e12, "222220": 0.9e12, "123450": 5e12}  # 원. 하한은 1조


def test_is_big_kr_needs_cap_us_and_unknown_caps_pass():
    assert MIN_MARKET_CAP == 1e12
    small, big = cand("작은회사", 3, 3, "111110", "KR"), cand("하이닉스", 1, 1, "000660", "KR")
    assert not is_big(small, CAPS) and is_big(big, CAPS)
    assert not is_big(cand("상장 첫날", 3, 3, "999990", "KR"), CAPS)  # 시가총액 표에 없으면 작은 것으로 본다
    assert is_big(cand("엔비디아", 1, 1, "NVDA", "US"), CAPS)          # 미국 종목은 하한을 보지 않는다
    assert is_big(small, None)                                         # 시가총액을 못 받은 날은 하한을 보지 않는다
    assert not is_big(cand("금리", 3, 3), CAPS)                        # 종목 카드가 아니다
    etf = cand("ETF 움직임", 0, 0, "NVDA", "US", price=True)
    etf.extra["no_chart"] = True
    assert not is_big(etf, CAPS)                                       # ETF 움직임 카드는 차트 후보가 아니다


def test_chart_candidate_prefers_big_over_higher_score_small():
    small = cand("작은회사", 3, 3, "111110", "KR")  # 6점이지만 2천억
    big = cand("하이닉스", 1, 1, "000660", "KR")    # 2점, 400조 → 차트
    assert chart_candidate([small, big], CAPS) is big
    assert chart_candidate([small, big]) is small   # 시가총액을 못 받으면 예전처럼 점수 1위


def test_chart_candidate_falls_back_to_small_when_no_big():
    a, b = cand("A", 2, 1, "111110", "KR"), cand("B", 3, 3, "222220", "KR")  # 둘 다 하한 아래
    assert chart_candidate([a, b], CAPS) is b  # 차트는 항상 하나: 종목 카드 전체에서 점수 1위


def test_with_stock_card_swaps_lowest_when_only_small_stocks():
    a, b, c = cand("A", 3, 3, "111110", "KR"), cand("B", 2, 2, "222220", "KR"), cand("금리", 1, 1)
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    assert with_stock_card([a, b, c], filler, 3, CAPS) == [a, b, filler]   # 최하위(금리 2점)를 뺀다
    assert with_stock_card([a, b], filler, 3, CAPS) == [a, b, filler]      # 자리가 있으면 더한다
    big = cand("하이닉스", 1, 1, "000660", "KR")
    assert with_stock_card([a, big, c], filler, 3, CAPS) == [a, big, c]    # 하한을 넘는 종목 카드가 있으면 그대로


def test_with_stock_card_counts_linked_card_as_chart_card():
    a, b = cand("A", 3, 3, "111110", "KR"), cand("금리", 1, 1)
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    linked = cand("하이닉스 실적", 2, 2, "000660", "KR")  # 분석 자료 연결 카드가 큰 회사면 그것이 차트가 된다
    assert with_stock_card([a, b], filler, 3, CAPS, [linked]) == [a, b]


def scores(rows):
    df = pd.DataFrame(rows, columns=["ticker", "vol_score", "ret_score", "abn_volume"])
    df["score"] = df["vol_score"] + df["ret_score"]
    return df.set_index("ticker")


def test_top_reactor_highest_score_common_stock():
    s = scores([
        ("005930", 1, 1, 0.5),
        ("000660", 3, 2, 2.0),   # 5 → 1위
        ("000665", 3, 3, 9.0),   # 우선주(끝자리 5)는 지수·차트에서 뺀다
        ("035720", 2, 2, 1.0),
    ])
    assert top_reactor(s) == "000660"
    assert top_reactor(s, exclude={"000660"}) == "035720"  # 이미 고른 종목은 뺀다


def test_top_reactor_ties_and_empty():
    s = scores([("000100", 2, 2, 1.0), ("000200", 3, 1, 0.1), ("000300", 3, 1, 0.9)])
    assert top_reactor(s) == "000300"  # 4점 동점 → 거래량 점수 3 → abn_volume 큰 쪽
    assert top_reactor(scores([("000100", 0, 0, 1.0)])) is None  # 1점 이상만
    assert top_reactor(pd.DataFrame()) is None  # 그날 국내 가격이 없으면 빈 표


def test_top_reactor_market_cap_floor():
    s = scores([
        ("010470", 2, 2, 4.9),   # 4점 1위지만 시가총액 300억 → 하한 아래
        ("000660", 2, 1, 2.0),   # 3점, 시가총액 150조 → 고른다
        ("035720", 1, 1, 1.0),
    ])
    caps = {"010470": 3e10, "000660": 1.5e14, "035720": 2e13}
    assert top_reactor(s) == "010470"                     # 시가총액을 모르면 점수 1위
    assert top_reactor(s, caps=caps) == "000660"          # 1조 원 이상 중 점수 1위
    assert top_reactor(s, {"000660"}, caps) == "035720"   # 빼기와 함께 쓴다
    small = {"010470": 3e10, "000660": 5e11, "035720": 9e11}
    assert top_reactor(s, caps=small) == "010470"         # 하한을 넘는 종목이 없으면 하한 없이


def test_average_volume_skips_missing_and_zero():
    assert average_volume([100, None, 300]) == 200
    assert average_volume([None, None]) is None
    assert average_volume([0, 0]) is None
    assert average_volume(list(range(1, 31)), n=20) == sum(range(11, 31)) / 20  # 직전 20일만


def test_build_source_numbers_by_hand():
    same = [{"title": "단일판매·공급계약 체결"}]
    src = build_source("000660", "SK하이닉스", date(2026, 11, 17), 210000, 200000, 5_000_000, 1_000_000,
                       3, 2, same)
    n = src["numbers"]
    assert n["등락률(%)"] == 5.0 and n["방향"] == "상승"   # 210000 / 200000 - 1 = 5%
    assert n["평소 대비 거래량(배)"] == 5.0               # 5,000,000 / 1,000,000
    assert n["같은 날 자료 1"] == "단일판매·공급계약 체결"
    assert src["source_type"] == "price" and src["category"] == "stock_move"
    assert src["ticker"] == "000660" and src["market"] == "KR"   # 차트를 그릴 수 있는 종목 자료
    assert src["source_key"] == "000660_stock_move_2026-11-17"
    assert src["title"] == "SK하이닉스 5.00% 상승 · 거래량 평소의 5.0배"


def test_build_source_without_same_day_says_none():
    src = build_source("000660", "SK하이닉스", date(2026, 11, 17), 190000, 200000, None, None, 0, 2, [])
    assert src["numbers"]["같은 날 자료"] == "이 종목에 대한 공시 없음"
    assert "평소 대비 거래량(배)" not in src["numbers"]
    assert src["numbers"]["방향"] == "하락"


def test_select_info_marks_only_chart_card():
    rate = cand("금리", 3, 3)
    nvda = cand("엔비디아", 3, 2, "NVDA", "US")
    failed = cand("하이닉스", 2, 2, "000660", "KR")  # 출제 실패 → card_id 없음 → 빠진다
    rate.extra["card_id"], nvda.extra["card_id"] = 11, 12
    info = select_info([rate, nvda, failed], nvda)
    assert info == {
        11: {"score": 6, "vol_score": 3, "ret_score": 3, "stock": False, "chart": False},
        12: {"score": 5, "vol_score": 3, "ret_score": 2, "stock": True, "chart": True},
    }


def etf_cand():
    c = cand("ETF 움직임", 0, 0, "NVDA", "US", price=True, source_type="price", category="etf_move")
    c.extra["no_chart"] = True
    return c


def test_select_info_adds_lab_topic_for_linked_cards():
    earn = cand("하이닉스 실적", 2, 2, "000660", "KR", source_type="dart", category="earnings")
    fomc = cand("FOMC", 3, 3, source_type="macro", category="fomc")
    etf = etf_cand()
    buyback = cand("자사주", 1, 1, "111110", "KR", source_type="dart", category="buyback")
    for i, c in enumerate([earn, fomc, etf, buyback], 21):
        c.extra["card_id"] = i
    info = select_info([earn, fomc, etf, buyback], earn)
    assert [info[i].get("lab") for i in (21, 22, 23, 24)] == ["aern", "amacro", "aetf", None]
    assert "lab" not in info[24]                                      # 이어지는 자료가 없으면 키도 없다
    assert info[23]["stock"] is False and info[23]["chart"] is False  # ETF 카드는 차트 후보가 아니다


# --- run_daily 연결 ---

def pipeline(monkeypatch, tmp_path, cands, filler, etf=None, caps=None):
    calls = []
    monkeypatch.setattr(rd, "LOG_PATH", tmp_path / "run_daily.jsonl")
    monkeypatch.setattr(rd, "load_caps", lambda t: caps)
    monkeypatch.setattr(rd, "etf_move_candidate", lambda t, p: calls.append("etf_move") or etf)
    monkeypatch.setattr(rd, "score_sources", lambda d: cands)
    monkeypatch.setattr(rd, "classify_candidates", lambda c: c)
    monkeypatch.setattr(rd, "stock_move_candidate", lambda t, p: calls.append("stock_move") or filler)
    monkeypatch.setattr(rd, "compose_selected",
                        lambda p, d: calls.append(("compose", [c.extra["source"]["title"] for c in p])) or [1])
    monkeypatch.setattr(rd, "ensure_chart_card", lambda p, t, d: calls.append("chart") or [])
    monkeypatch.setattr(rd, "debate_cards", lambda ids: "ok")
    monkeypatch.setattr(rd, "refresh_now_views", lambda d: "ok")
    return calls


def test_run_macro_only_day_swaps_lowest_for_reactor(monkeypatch, tmp_path):
    # 이어지는 자료도 ETF 카드도 없는 날: 선별 카드로 4장을 채우고, 종목 카드가 없어 최하위를 반응 1위로 바꾼다
    macro = [cand("금리", 3, 3), cand("고용", 2, 1), cand("물가", 1, 1), cand("환율", 1, 0)]
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    calls = pipeline(monkeypatch, tmp_path, macro, filler)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert calls[:3] == ["etf_move", "stock_move", ("compose", ["금리", "고용", "물가", "반응1위"])]
    assert calls[3] == "chart"


def test_run_with_stock_card_does_not_look_for_reactor(monkeypatch, tmp_path):
    picked = [cand("금리", 3, 3), cand("하이닉스", 1, 1, "000660", "KR")]
    calls = pipeline(monkeypatch, tmp_path, picked, None)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert "stock_move" not in calls
    assert ("compose", ["금리", "하이닉스"]) in calls


def test_run_puts_linked_source_last_and_fills_three_from_the_rest(monkeypatch, tmp_path):
    # 하루 4장 = 선별 3장 + 분석 자료 연결 카드 1장. 실적 공시가 있으면 ETF 카드는 찾지 않는다
    a = cand("자사주A", 3, 3, "000660", "KR", source_type="dart", category="buyback")        # 6
    b = cand("수주B", 3, 2, "222220", "KR", source_type="dart", category="supply_contract")   # 5
    c = cand("수주C", 2, 2, "111110", "KR", source_type="dart", category="supply_contract")   # 4
    d = cand("자사주D", 2, 1, "333330", "KR", source_type="dart", category="buyback")         # 3 → 자리가 없어 빠진다
    low = cand("실적E", 1, 1, "444440", "KR", source_type="dart", category="earnings")        # 2
    top = cand("실적F", 1, 2, "555550", "KR", source_type="dart", category="earnings")        # 3 → 연결 카드
    calls = pipeline(monkeypatch, tmp_path, [a, b, c, d, low, top], None, caps=CAPS)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert "etf_move" not in calls and "stock_move" not in calls
    assert ("compose", ["자사주A", "수주B", "수주C", "실적F"]) in calls


def test_run_without_linked_source_adds_etf_card(monkeypatch, tmp_path):
    a = cand("자사주A", 3, 3, "000660", "KR", source_type="dart", category="buyback")
    b = cand("수주B", 3, 2, "222220", "KR", source_type="dart", category="supply_contract")
    calls = pipeline(monkeypatch, tmp_path, [a, b], None, etf=etf_cand(), caps=CAPS)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert calls[0] == "etf_move" and "stock_move" not in calls
    assert ("compose", ["자사주A", "수주B", "ETF 움직임"]) in calls


def test_run_small_cap_disclosures_get_big_reactor_for_chart(monkeypatch, tmp_path):
    # 11/26~28 처럼 작은 회사 공시만 고른 날: 선별 3장 중 최하위를 빼고 시가총액 하한을 넘는 반응 1위 종목 카드를 넣는다
    a = cand("수주A", 3, 3, "111110", "KR", source_type="dart", category="supply_contract")  # 2천억
    b = cand("자사주B", 3, 2, "222220", "KR", source_type="dart", category="buyback")        # 9천억
    c = cand("수주C", 2, 1, "333330", "KR", source_type="dart", category="supply_contract")  # 표에 없음
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    calls = pipeline(monkeypatch, tmp_path, [a, b, c], filler, etf=etf_cand(), caps=CAPS)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert ("compose", ["수주A", "자사주B", "반응1위", "ETF 움직임"]) in calls


def test_split_linked_drops_same_company_from_the_rest():
    earn = cand("하이닉스 실적", 3, 3, "000660", "KR", source_type="dart", category="earnings")
    same = cand("하이닉스 자사주", 3, 2, "000660", "KR", source_type="dart", category="buyback")
    other = cand("수주", 1, 1, "111110", "KR", source_type="dart", category="supply_contract")
    earn.event_key = same.event_key = "000660"
    linked, rest = rd.split_linked([same, earn, other])
    assert linked is earn and rest == [other]
    assert rd.split_linked([same, other]) == (None, [same, other])


def test_run_without_any_source_still_makes_chart_card(monkeypatch, tmp_path):
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    calls = pipeline(monkeypatch, tmp_path, [], filler)
    rd.run(date(2026, 11, 17), date(2026, 11, 18), collect=False)
    assert ("compose", ["반응1위"]) in calls


def test_ensure_chart_card_retries_when_stock_compose_failed(monkeypatch):
    import generate.stock_move_card as smc

    rate = cand("금리", 3, 3)
    rate.extra["card_id"] = 11
    hynix = cand("하이닉스", 2, 2, "000660", "KR")  # 출제 실패 (card_id 없음)
    filler = cand("반응1위", 3, 2, "123450", "KR", price=True)
    seen, saved = [], []
    monkeypatch.setattr(rd, "stock_move_candidate", lambda t, p: seen.append([c.event_key for c in p]) or filler)
    monkeypatch.setattr(rd, "load_caps", lambda t: None)

    def fake_compose(p, d):
        p[0].extra["card_id"] = 13
        return [13]

    monkeypatch.setattr(rd, "compose_selected", fake_compose)
    monkeypatch.setattr(smc, "save_select_info", lambda info: saved.append(info))
    assert rd.ensure_chart_card([rate, hynix], date(2026, 11, 17), date(2026, 11, 18)) == [13]
    assert seen == [["금리", "하이닉스"]]  # 실패한 하이닉스는 빼고 다음 종목을 고른다
    assert saved[0][13]["chart"] is True and saved[0][11]["chart"] is False


def test_ensure_chart_card_marks_existing_stock_card(monkeypatch):
    import generate.stock_move_card as smc

    nvda = cand("엔비디아", 3, 2, "NVDA", "US")
    nvda.extra["card_id"] = 12
    saved = []
    monkeypatch.setattr(rd, "stock_move_candidate", lambda t, p: (_ for _ in ()).throw(AssertionError("안 불려야 함")))
    monkeypatch.setattr(rd, "load_caps", lambda t: None)
    monkeypatch.setattr(smc, "save_select_info", lambda info: saved.append(info))
    assert rd.ensure_chart_card([nvda], date(2026, 11, 17), date(2026, 11, 18)) == []
    assert saved == [{12: {"score": 5, "vol_score": 3, "ret_score": 2, "stock": True, "chart": True}}]


def _no_reactor(t, p):
    raise AssertionError("반응 1위 종목을 다시 찾으면 안 된다")


def test_ensure_chart_card_marks_big_stock_not_higher_score_small(monkeypatch):
    import generate.stock_move_card as smc

    small = cand("작은회사", 3, 3, "111110", "KR")
    big = cand("반응1위", 3, 2, "123450", "KR", price=True)
    small.extra["card_id"], big.extra["card_id"] = 31, 32
    saved = []
    monkeypatch.setattr(rd, "stock_move_candidate", _no_reactor)
    monkeypatch.setattr(rd, "load_caps", lambda t: CAPS)
    monkeypatch.setattr(smc, "save_select_info", lambda info: saved.append(info))
    assert rd.ensure_chart_card([small, big], date(2026, 11, 17), date(2026, 11, 18)) == []
    assert saved[0][32]["chart"] is True and saved[0][31]["chart"] is False


def test_ensure_chart_card_does_not_make_second_move_card(monkeypatch):
    """하한을 넘는 종목이 없어 하한 없이 고른 움직임 카드가 이미 있으면 또 만들지 않는다 (그 카드가 차트)."""
    import generate.stock_move_card as smc

    move = cand("작은 반응1위", 3, 3, "111110", "KR", price=True)
    move.extra["card_id"] = 41
    saved = []
    monkeypatch.setattr(rd, "stock_move_candidate", _no_reactor)
    monkeypatch.setattr(rd, "load_caps", lambda t: CAPS)
    monkeypatch.setattr(smc, "save_select_info", lambda info: saved.append(info))
    assert rd.ensure_chart_card([move], date(2026, 11, 17), date(2026, 11, 18)) == []
    assert saved[0][41]["chart"] is True
