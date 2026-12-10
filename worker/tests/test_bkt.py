"""learner/bkt.py 손계산 테스트 (사람2, 계획 2-3). DB·API 없음.
기본값은 처음 0.25, 배움 0.2, 실수 0.1 (2026-11-25 에 처음 0.3·배움 0.1 에서 바꿈. 근거는 docs/modules/learner_bkt.md)."""
import pytest

from learner import bkt


def test_correct_matches_hand_calc():
    # 0.225 / (0.225 + 0.1875) = 0.5455, 배움 0.2 → 0.5455 + 0.4545 × 0.2 = 0.6364
    assert bkt.posterior(0.25, True, 0.25) == pytest.approx(0.225 / 0.4125)
    assert bkt.update(0.25, True, 0.25) == pytest.approx(0.6364, abs=1e-4)


def test_wrong_matches_hand_calc():
    # 0.025 / (0.025 + 0.5625) = 0.0426, 배움 0.2 → 0.0426 + 0.9574 × 0.2 = 0.2340
    assert bkt.posterior(0.25, False, 0.25) == pytest.approx(0.025 / 0.5875)
    assert bkt.update(0.25, False, 0.25) == pytest.approx(0.2340, abs=1e-4)


def test_repeated_correct_reaches_know():
    # 0.25 → 0.64 → 0.89 → 0.97: 4지선다는 세 번 연달아 맞혀야 0.95 를 넘는다
    p, seen = bkt.DEFAULT.p_init, []
    for _ in range(3):
        p = bkt.update(p, True, 0.25)
        seen.append(round(p, 2))
    assert seen == [0.64, 0.89, 0.97]
    assert bkt.corrects_to_know(0.25) == 3
    assert bkt.corrects_to_know(1 / 3) == 4      # 3지선다 (복습 문제의 용어 뜻·틀린 설명)


def test_easier_to_guess_means_weaker_evidence():
    # O/X(추측 0.5)를 맞힌 것은 칩 빈칸(추측 0.08)을 맞힌 것보다 덜 올린다
    ox, chips = bkt.update(0.25, True, 0.5), bkt.update(0.25, True, 1 / 12)
    assert ox < bkt.update(0.25, True, 0.25) < chips
    # 0.225 / (0.225 + 0.375) = 0.375 → 0.375 + 0.625 × 0.2 = 0.5
    assert ox == pytest.approx(0.5)
    assert bkt.corrects_to_know(0.5) == 5
    assert bkt.corrects_to_know(1 / 12) == 2


def test_wrong_after_know_drops_but_not_to_zero():
    # 0.95 에서 한 번 틀림: 0.095 / (0.095 + 0.0375) = 0.717 → 0.717 + 0.283 × 0.2 = 0.774 (실수일 수 있으니 바닥까지 안 내린다)
    assert bkt.update(0.95, False, 0.25) == pytest.approx(0.7736, abs=1e-4)


def test_never_drops_below_learn_rate():
    # 계속 틀려도 알 확률은 배울 확률(0.2) 아래로 내려가지 않는다: 베이즈 갱신이 0 에 가까워져도 배움 반영이 0.2 를 더한다
    p = bkt.DEFAULT.p_init
    for _ in range(10):
        p = bkt.update(p, False, 1 / 3)
        assert p >= bkt.DEFAULT.p_learn
    assert p == pytest.approx(0.2353, abs=1e-4)


def test_old_and_new_defaults_need_almost_the_same_corrects():
    # 민감도: 2026-11-25 에 바꾸기 전 값(처음 0.3, 배움 0.1)과 지금 값의 "안다"까지 연달아 맞힐 횟수. O/X 만 한 번 다르다
    old = bkt.Params(p_init=0.3, p_learn=0.1)
    got = {g: (bkt.corrects_to_know(g, old), bkt.corrects_to_know(g)) for g in (1 / 12, 0.25, 1 / 3, 0.5)}
    assert got == {1 / 12: (2, 2), 0.25: (3, 3), 1 / 3: (4, 4), 0.5: (6, 5)}


def test_guess_zero_does_not_lock_at_one():
    p = bkt.update(0.3, True, 0.0)   # 추측 0 은 0.01 로 올려 쓴다
    assert p < 1
    assert bkt.update(p, False, 0.0) < p


def test_guess_clamped_to_range():
    assert bkt.clamp_guess(0.0) == bkt.GUESS_MIN
    assert bkt.clamp_guess(0.9) == bkt.GUESS_MAX
    assert bkt.update(0.3, True, 0.9) == bkt.update(0.3, True, 0.5)


def test_stays_in_range():
    for p in (0.0, 0.001, 0.5, 0.999, 1.0):
        for correct in (True, False):
            for g in (0.0, 0.06, 0.25, 0.5):
                assert 0 <= bkt.update(p, correct, g) <= 1


def test_params_change_result():
    # 민감도 분석: 배움을 0 으로 두면 베이즈 갱신 값 그대로
    no_learn = bkt.Params(p_learn=0.0)
    assert bkt.update(0.25, True, 0.25, no_learn) == pytest.approx(0.225 / 0.4125)
    # 실수를 0.05 로 줄이면 맞힘의 증거가 조금 더 세다
    assert bkt.update(0.3, True, 0.25, bkt.Params(p_slip=0.05)) > bkt.update(0.3, True, 0.25)
    # 처음 알 확률이 낮으면 더 많이 맞혀야 한다
    assert bkt.corrects_to_know(0.25, bkt.Params(p_init=0.1)) >= bkt.corrects_to_know(0.25)


def test_bad_values_rejected():
    with pytest.raises(ValueError):
        bkt.update(1.2, True, 0.25)
    with pytest.raises(ValueError):
        bkt.Params(p_slip=1.0)


def test_update_parts_hand_calc():
    # 사례 분류 사례 3개, 사례 하나 찍기 1/2 (#331). 처음 0.25·실수 0.1·배움 0.2
    # 2개 맞힘: 아는 0.25×0.9×0.9×0.1 = 0.02025, 모르는 0.75×0.5³ = 0.09375 → 0.1776, 배움 → 0.1776 + 0.8224×0.2 = 0.3421
    assert bkt.update_parts(0.25, [True, True, False], 0.5) == pytest.approx(0.3421, abs=1e-4)
    # 다 맞힘: 0.18225 / (0.18225 + 0.09375) = 0.6603 → 0.7283. 전체 정답 한 번(찍기 1/8)이면 0.7647 로 비슷하다
    assert bkt.update_parts(0.25, [True, True, True], 0.5) == pytest.approx(0.7283, abs=1e-4)
    assert bkt.update(0.25, True, 1 / 8) == pytest.approx(0.7647, abs=1e-4)
    # 2개 맞혔는데 전체 오답 한 번으로 보면 0.0370 → 0.2296 (사례별보다 낮다)
    assert bkt.update(0.25, False, 1 / 8) < bkt.update_parts(0.25, [True, True, False], 0.5)
    # 칸 하나면 update 와 같다. 배움 반영은 칸 수와 상관없이 한 번
    assert bkt.update_parts(0.4, [False], 0.5) == pytest.approx(bkt.update(0.4, False, 0.5))
    with pytest.raises(ValueError):
        bkt.update_parts(0.25, [], 0.5)


def test_capped_at_p_max():
    # 상한 0.99: 여러 번 맞혀도 0.99 에서 멈춘다 (전에는 1 에 붙어 저장할 때 1.0 이 됐다)
    p = bkt.DEFAULT.p_init
    for _ in range(30):
        p = bkt.update(p, True, 1 / 12)
    assert p == bkt.P_MAX
    assert bkt.update(bkt.P_MAX, True, 0.25) == bkt.P_MAX
    assert bkt.update_parts(bkt.P_MAX, [True, True, True], 0.5) == bkt.P_MAX
    # 상한이 "안다" 기준(0.95)보다 위라서 맞혀야 하는 횟수는 그대로다
    assert [bkt.corrects_to_know(g) for g in (1 / 12, 0.25, 1 / 3, 0.5)] == [2, 3, 4, 5]


def test_wrong_at_p_max_drops_hand_calc():
    # 0.99 에서 4지선다를 틀림: 0.099 / (0.099 + 0.01×0.75) = 0.9296 → 0.9296 + 0.0704 × 0.2 = 0.9437
    assert bkt.update(0.99, False, 0.25) == pytest.approx(0.9437, abs=1e-4)
    # O/X: 0.099 / (0.099 + 0.005) = 0.9519 → 0.9615.  칩 빈칸(1/12): 0.099 / (0.099 + 0.009167) = 0.9153 → 0.9322
    assert bkt.update(0.99, False, 0.5) == pytest.approx(0.9615, abs=1e-4)
    assert bkt.update(0.99, False, 1 / 12) == pytest.approx(0.9322, abs=1e-4)
    # 사례 3개(찍기 1/2) 중 1개 맞힘: 아는 0.99×0.9×0.1×0.1 = 0.00891, 모르는 0.01×0.125 = 0.00125 → 0.8770 → 0.9016
    assert bkt.update_parts(0.99, [True, False, False], 0.5) == pytest.approx(0.9016, abs=1e-4)


def test_stored_one_is_no_longer_stuck():
    # 이미 1.0 으로 저장된 값: 계산 전에 0.99 로 내려서 틀리면 0.99 에서 틀린 것과 똑같이 내려간다
    assert bkt.update(1.0, False, 0.25) == bkt.update(0.99, False, 0.25) < 0.95
    assert bkt.update(0.99999994, False, 0.25) == bkt.update(0.99, False, 0.25)
    assert bkt.update_parts(1.0, [False, False, False], 0.5) == bkt.update_parts(0.99, [False, False, False], 0.5) < 0.6
    assert bkt.update(1.0, True, 0.25) == bkt.P_MAX

