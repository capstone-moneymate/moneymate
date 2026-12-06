"""eval.kappa 손계산 (#371)."""
from pathlib import Path

import pytest

from eval import kappa as kp

DATA = Path(__file__).resolve().parents[1] / "eval" / "data" / "quiz70_ratings.csv"


def test_fleiss_by_hand():
    # 3명 × 4칸: 예예예 / 아아아 / 예예아 / 예예예
    # 아니오 4/12 → pe = (1/3)² + (2/3)² = 5/9. 칸별 일치 1, 1, 1/3, 1 → po = 5/6
    # κ = (5/6 - 5/9) / (1 - 5/9) = 5/8
    k, po = kp.fleiss([[1, 1, 1], [0, 0, 0], [1, 1, 0], [1, 1, 1]])
    assert po == pytest.approx(5 / 6) and k == pytest.approx(5 / 8)


def test_fleiss_all_same_is_undefined():
    k, po = kp.fleiss([[1, 1, 1], [1, 1, 1]])
    assert k is None and po == 1


def test_cohen_by_hand():
    # 일치 3/4, 예 비율 3/4·1/2 → pe = 3/8 + 1/8 = 1/2 → κ = (3/4 - 1/2) / (1/2) = 1/2
    assert kp.cohen([1, 1, 0, 1], [1, 1, 0, 0]) == pytest.approx(0.5)


def test_verdict_rules():
    ok = dict.fromkeys(kp.QS, 1)
    bad = ok | {"q3": 0}
    items = {1: {1: ok, 2: ok, 3: ok}, 2: {1: bad, 2: bad, 3: ok}, 3: {1: bad, 2: ok, 3: ok}}
    assert kp.summary([1, 2, 3], items)["verdict"] == {"pass": [1], "off": [2], "discuss": [3]}


def test_real_data_2026_12_06():
    """채점 시트 3개 (의논 전, 2026-12-06 확인한 값)."""
    raters, items = kp.load(DATA)
    s = kp.summary(raters, items)
    assert len(raters) == 3 and len(items) == 70
    assert s["item"]["fleiss"] == pytest.approx(0.754, abs=1e-3)
    assert s["cells"]["fleiss"] == pytest.approx(0.838, abs=1e-3)
    assert s["q1"]["fleiss"] == pytest.approx(1.0) and s["q4"]["fleiss"] is None
    assert s["verdict"]["off"] == [1, 15, 49, 58] and s["verdict"]["discuss"] == [31, 38]
    assert len(s["verdict"]["pass"]) == 64
