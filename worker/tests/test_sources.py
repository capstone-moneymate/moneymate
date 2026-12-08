"""sources.py 의 변환 함수 (네트워크 없이). DART·ECOS 응답 모양은 각 API 문서의 예시를 따른 가짜 값이다."""
from datetime import date

import pytest

from collectors.sources import (
    MACRO_CALENDAR,
    bok_rate_change,
    dart_rows_to_sources,
    ecos_rows,
    fed_rate_change,
    load_macro_calendar,
    macro_sources_on,
)


def _dart(rcept_no, corp_cls, stock_code, report_nm, corp_name="테스트전자"):
    return {"rcept_no": rcept_no, "corp_cls": corp_cls, "stock_code": stock_code, "corp_name": corp_name,
            "report_nm": report_nm, "rcept_dt": "20261027"}


def test_dart_rows_filter_and_convert():
    rows = [
        _dart("20261027000001", "Y", "5930", "단일판매ㆍ공급계약체결"),
        _dart("20261027000002", "K", "091990", "[기재정정]단일판매ㆍ공급계약체결"),   # 정정 → 제외
        _dart("20261027000003", "N", "123456", "영업(잠정)실적(공정공시)"),          # 코넥스 → 제외
        _dart("20261027000004", "E", " ", "자기주식취득결정"),                      # 비상장 → 제외
        _dart("20261027000005", "K", "091990", "임원ㆍ주요주주특정증권등소유상황보고서"),
    ]
    out = dart_rows_to_sources(rows)
    assert len(out) == 1
    s = out[0]
    assert (s.ticker, s.market, s.category) == ("005930", "KR", "supply_contract")
    assert s.published_date == date(2026, 10, 27)
    assert s.published_at is None  # DART 는 시각을 주지 않는다
    assert s.url.endswith("rcpNo=20261027000001")


def test_macro_calendar_file_and_lookup():
    cal = load_macro_calendar(MACRO_CALENDAR)
    assert {r["kind"] for r in cal} == {"fomc", "bok_rate"}
    # FOMC 10/28 14:00 EDT. 날짜는 미국 현지 날짜로 맞춘다
    out = macro_sources_on(date(2026, 10, 28), cal)
    assert [s.source_key for s in out] == ["fomc_2026_10"]
    assert out[0].ticker == "US500" and out[0].published_at.utcoffset().total_seconds() == -4 * 3600
    assert out[0].numbers["calendar_verified"] is True


def test_bok_rate_change_hold_and_cut():
    rows = [{"TIME": "20261020", "DATA_VALUE": "2.5"}, {"TIME": "20261021", "DATA_VALUE": "2.5"},
            {"TIME": "20261022", "DATA_VALUE": "2.5"}]
    assert bok_rate_change(rows, date(2026, 10, 22)) == {"rate_before": 2.5, "rate_after": 2.5, "decision": "hold"}
    rows[-1]["DATA_VALUE"] = "2.25"
    assert bok_rate_change(rows, date(2026, 10, 22))["decision"] == "cut"
    assert bok_rate_change(rows[:1], date(2026, 10, 20)) is None  # 결정일 전 값이 없음


def test_ecos_rows_error_payload():
    # 실제 ECOS 응답 모양 (2026-10-28): 오류는 RESULT 로 온다
    assert ecos_rows({"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}) == []
    with pytest.raises(RuntimeError, match="INFO-100"):
        ecos_rows({"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}})
    rows = [{"TIME": "20261022", "DATA_VALUE": "3"}]
    assert ecos_rows({"StatisticSearch": {"list_total_count": 1, "row": rows}}) == rows


def test_fed_rate_change_uses_next_day():
    # FRED 는 결정 다음 날부터 새 목표가 찍힌다. 9/16 결정 → 9/17 3.75 → 4.00
    series = [(date(2026, 9, 15), 3.75), (date(2026, 9, 16), 3.75), (date(2026, 9, 17), 4.0)]
    assert fed_rate_change(series, date(2026, 9, 16)) == {"rate_before": 3.75, "rate_after": 4.0, "decision": "hike"}
    # 한은처럼 당일 값을 보면 3.75 → 3.75 동결로 잘못 판정된다
    assert bok_rate_change([{"TIME": t.strftime("%Y%m%d"), "DATA_VALUE": str(v)} for t, v in series],
                           date(2026, 9, 16))["decision"] == "hold"
    # 다음 날 값이 아직 없으면 판정하지 않는다
    assert fed_rate_change(series[:2], date(2026, 9, 16)) is None


def test_fill_dart_numbers_keeps_going_when_one_document_fails(monkeypatch, capsys):
    import requests

    from collectors import dart_numbers, sources

    srcs = dart_rows_to_sources([
        _dart("20261027000001", "Y", "005930", "단일판매ㆍ공급계약체결"),
        _dart("20261027000002", "K", "035720", "주식소각결정"),
    ])

    def fake_fetch(rcept_no, api_key=None):
        if rcept_no.endswith("1"):
            raise requests.ConnectionError("끊김")
        return "<TABLE><TR><TD>4. 소각예정금액(원)</TD><TD>1,000</TD></TR></TABLE>"

    monkeypatch.setattr(dart_numbers, "fetch_document", fake_fetch)
    assert sources.fill_dart_numbers(srcs, "key") == 1
    assert srcs[0].numbers == {}
    assert srcs[1].numbers == {"소각예정금액(원)": 1000}
    assert "원문 숫자를 못 읽었어요" in capsys.readouterr().err


def test_fill_sec_earnings_only_for_earnings_and_survives_sec_errors(monkeypatch):
    from datetime import date as _date

    import requests

    from collectors import sec_numbers, sources
    from collectors.sources import Source

    def src(cat, ticker):
        return Source("sec_8k", f"{ticker}-{cat}", cat, f"{ticker} 8-K", "u", _date(2026, 4, 29), ticker=ticker,
                      market="US")

    srcs = [src("earnings", "MSFT"), src("material_agreement", "MSFT"), src("earnings", "FAIL")]
    monkeypatch.setattr(sec_numbers, "load_ciks", lambda: {"MSFT": 1, "FAIL": 2})

    def fetch(cik):
        if cik == 2:
            raise requests.ConnectionError("SEC")
        return {"facts": {}}

    monkeypatch.setattr(sec_numbers, "fetch_facts", fetch)
    monkeypatch.setattr(sec_numbers, "earnings_numbers", lambda facts, d: {"매출액": 1})
    assert sources.fill_sec_earnings(srcs) == 1
    assert srcs[0].numbers == {"매출액": 1}
    assert srcs[1].numbers == {} and srcs[2].numbers == {}  # 계약 공시는 안 채우고, SEC 오류는 비워 둔다


# --- 연결 끊김·시간 초과는 다시 묻는다 (2026-12-08 운영 opendart 시간 초과) ---

class _Res:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def test_get_json_retries_timeout_then_succeeds(monkeypatch):
    import requests

    from collectors import sources

    tries, waits = [], []

    def fake_get(url, params=None, timeout=None):
        tries.append(url)
        if len(tries) < 3:
            raise requests.ConnectTimeout("시간 초과")
        return _Res({"status": "000"})

    monkeypatch.setattr(sources.requests, "get", fake_get)
    monkeypatch.setattr(sources.time, "sleep", waits.append)
    assert sources.get_json("https://x", name="DART 목록") == {"status": "000"}
    assert len(tries) == 3 and waits == [5, 10]  # 5초, 10초 쉬고 세 번째에 성공


def test_get_json_gives_up_without_key_in_message(monkeypatch):
    import requests

    from collectors import sources

    def fake_get(url, params=None, timeout=None):
        raise requests.ConnectionError(f"{url}?crtfc_key={params['crtfc_key']} 연결 실패")

    monkeypatch.setattr(sources.requests, "get", fake_get)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError) as e:
        sources.get_json("https://x", {"crtfc_key": "SECRET"}, name="DART 목록")
    assert str(e.value) == "DART 목록 요청 3번 실패: ConnectionError"
    assert e.value.__cause__ is None and e.value.__suppress_context__  # 키가 든 원래 오류는 붙이지 않는다


def test_get_json_does_not_retry_other_errors(monkeypatch):
    from collectors import sources

    tries = []

    class NotJson:
        def json(self):
            raise ValueError("JSON 아님")

    def fake_get(url, params=None, timeout=None):
        tries.append(1)
        return NotJson()

    monkeypatch.setattr(sources.requests, "get", fake_get)
    with pytest.raises(ValueError):
        sources.get_json("https://x", name="DART 목록")
    assert tries == [1]
