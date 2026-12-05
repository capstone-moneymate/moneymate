"""eval.verdict 지표·판정 손계산 (2026-12-04 증거 규칙 재실험)."""
import pytest

from eval import verdict as vd


def row(**kw):
    base = {"setting": "diag", "condition": "agent_evidence", "card": 17, "profile": "처음 배움", "seed": 2,
            "prereq_effect": 0.5, "targets": ["T"], "prereq": {"T": ["P"]}, "end_p": {}, "end_known": [],
            "history": [], "explained": [], "targets_known": 0, "n_targets": 1}
    return {**base, **kw}


def test_brier_all_and_targets():
    # T: 0.9, 앎 → 0.01 / P: 0.3, 모름 → 0.09. 전체 평균 0.05, 목표만 0.01
    r = row(end_p={"T": 0.9, "P": 0.3}, end_known=["T"])
    assert vd.brier([r]) == pytest.approx(0.05)
    assert vd.brier([r], targets_only=True) == pytest.approx(0.01)


def test_auc_with_tie():
    # 앎 0.8·0.4, 모름 0.4·0.2 → 짝 4개: 이김 3, 같음 1 → (3 + 0.5) / 4
    h = [{"p_before": 0.8, "knew": True}, {"p_before": 0.4, "knew": True},
         {"p_before": 0.4, "knew": False}, {"p_before": 0.2, "knew": False}]
    assert vd.auc([row(history=h)]) == pytest.approx(0.875)


def test_evidence_moves_toward_truth():
    # 앎: 0.25 → 0.75 면 0.75² - 0.25² = 0.5625 - 0.0625 = 0.5 / 모름: 0.5 → 0.6 이면 0.25 - 0.36 = -0.11. 평균 0.195
    h = [{"p_before": 0.25, "p_after": 0.75, "knew": True}, {"p_before": 0.5, "p_after": 0.6, "knew": False}]
    assert vd.evidence([row(history=h)]) == pytest.approx(0.195)


def test_learned_descents_wasted():
    h = [{"concept": "T", "correct": False}, {"concept": "P", "correct": True},
         {"concept": "T", "correct": False}, {"concept": "T", "correct": True}]
    r1 = row(history=h, targets_known=1, n_targets=2, explained=[{"concept": "P", "knew": True}, {"concept": "T", "knew": False}])
    r2 = row(history=[], targets_known=1, n_targets=2)
    assert vd.learned([r1, r2]) == pytest.approx(0.5)
    assert vd.descents([r1, r2]) == pytest.approx(0.5)   # T 틀림 → P 한 번 (T 틀림 → T 는 아님), 세션 2개
    assert vd.wasted([r1, r2]) == pytest.approx(0.5)


def test_false_known():
    r = row(end_p={"T": 0.96, "P": 0.5, "Q": 0.99}, end_known=["Q"])
    assert vd.false_known([r]) == pytest.approx(0.5)   # 모르는 T·P 중 T 만 0.95 이상


def test_label_rules():
    def res(lo, hi, diffs):
        return {"lo": lo, "hi": hi, "diffs": diffs}
    assert vd.label(res(-0.03, -0.01, [-0.02] * 10), lower_is_better=True)[0] == "개선"
    assert vd.label(res(-0.03, 0.01, [-0.01] * 8 + [0.01] * 2), lower_is_better=True)[0] == "개선 경향"
    assert vd.label(res(-0.03, 0.01, [-0.01] * 7 + [0.01] * 3), lower_is_better=True)[0] == "차이 못 봄"
    assert vd.label(res(0.01, 0.03, [0.02] * 10), lower_is_better=True)[0] == "나빠짐"
    assert vd.label(res(0.01, 0.03, [0.02] * 10), lower_is_better=False)[0] == "개선"


def test_side_effect():
    assert vd.side_effect_ok({"diffs": [-0.05] * 8 + [-0.2] * 2})[0] is True
    assert vd.side_effect_ok({"diffs": [-0.05] * 7 + [-0.2] * 3})[0] is False


def test_paired_uses_same_sessions():
    a = [row(seed=s, condition="agent", end_p={"T": 0.5}, end_known=["T"]) for s in (2, 3)]
    b = [row(seed=s, condition="agent_evidence", end_p={"T": 0.9}, end_known=["T"]) for s in (2, 3)]
    res = vd.paired(a, b, vd.brier, n=50)
    assert res["pairs"] == 2
    assert res["point"] == pytest.approx(0.01 - 0.25)
    assert res["lo"] == res["hi"] == pytest.approx(-0.24)   # 짝마다 차이가 같아 범위도 한 점


def test_no_pairs_reported_not_crash():
    # 시드가 서로 달라 짝이 없으면 계산하지 않고 그 단계에 오류 글을 남긴다 (#357 리뷰)
    rows = [row(condition="agent", seed=2, end_p={"T": 0.5}), row(condition="agent_evidence", seed=3, end_p={"T": 0.5})]
    with pytest.raises(vd.NoPairs):
        vd.paired(rows[:1], rows[1:], vd.brier)
    assert "error" in vd.stage1(rows)


def test_ablation_uses_matched_sessions():
    # 기준 시드 2·3 중 제거 실험이 시드 2 만 있으면 시드 2 끼리만 비교한다 (#357 리뷰)
    base = [row(setting="main", condition="agent", seed=2, targets_known=0, n_targets=1),
            row(setting="main", condition="agent", seed=3, targets_known=1, n_targets=1)]
    abl = [row(setting="ablation", condition="agent_no_bkt", seed=2, targets_known=0, n_targets=1)]
    out = vd.ablation(base + abl)["agent_no_bkt"]
    assert out["pairs"] == 1 and out["base_learned"] == 0.0 and out["learned"] == 0.0


def test_config_of_separates_grading():
    assert vd.config_of({"bkt": "x", "inputs": "y"}) != vd.config_of({"bkt": "x", "inputs": "y", "grading": "parts"})
