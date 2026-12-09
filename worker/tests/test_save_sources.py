"""collectors/sources.py save_sources: 실제 PostgreSQL 에서 돈다. 테스트가 쓴 것은 끝에 모두 되돌린다(rollback).
DB 가 없으면 건너뛴다."""
from datetime import date

import pytest

from collectors.sources import Source, save_sources


@pytest.fixture
def conn():
    try:
        import psycopg

        from config import DATABASE_URL
        c = psycopg.connect(DATABASE_URL, connect_timeout=3)
        c.execute("SELECT numbers FROM raw_sources LIMIT 0")
    except Exception as e:  # DB 없음, DLL 차단
        pytest.skip(f"raw_sources 가 있는 DB 가 필요해요: {e}")
    c.rollback()
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def _src(numbers):
    return Source("dart", "TEST-391", "capex", "테스트 신규시설투자등", "https://example.test",
                  date(2026, 12, 8), numbers=numbers)


def _numbers(conn):
    return conn.execute("SELECT numbers FROM raw_sources WHERE source_type = 'dart' AND source_key = 'TEST-391'"
                        ).fetchone()[0]


def test_recollect_drops_renamed_key(conn):
    # 배포 전에 옛 이름으로 저장된 줄 (#391)
    save_sources(conn, [_src({"투자금액(원)": 22_800_000_000, "자기자본대비(%)": 200.49})])
    # 다시 수집하면 새 이름만 남는다
    assert save_sources(conn, [_src({"투자금액(원)": 22_800_000_000, "투자금액 자기자본대비(%)": 200.49})]) == 1
    assert _numbers(conn) == {"투자금액(원)": 22_800_000_000, "투자금액 자기자본대비(%)": 200.49}


def test_unchanged_numbers_are_not_rewritten(conn):
    nums = {"투자금액(원)": 1, "투자금액 자기자본대비(%)": 2.0}
    save_sources(conn, [_src(nums)])
    assert save_sources(conn, [_src(nums)]) == 0
