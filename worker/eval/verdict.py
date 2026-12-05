"""1-5 증거 규칙 재실험 판정 (사람1, 2026-12-04). 돌리기 전에 팀이 정한 기준대로 결과 줄을 읽어 이름표를 붙인다.

비교: 앱 튜터(agent, 12/04 develop) 대 증거 규칙 더한 튜터(agent_evidence). 판정은 이 둘 사이에서만 하고, 그냥 LLM·규칙·고정은 표의 비교용 값만 낸다.
다시 뽑기: 같은 (카드, 학습자, 반복, 선수 효과) 세션을 짝으로 묶어 1000번 뽑는다 (세 조건이 같은 시드라 짝이 맞다).

1단계 (diag, 배우지 않는 학습자): 주 지표 = 판정 오차(Brier), 범위 전체 개념.
   개선      95% 범위 전체가 좋은 쪽 (0 을 포함하지 않음)
   개선 경향 다시 뽑기의 80% 이상에서 좋은 쪽, 95% 범위는 0 을 포함
   나빠짐    95% 범위 전체가 나쁜 쪽
   차이 못 봄 그 밖 ("이 표본에서는 차이를 보지 못했다")
   개선·개선 경향이면 2단계로 간다.
2단계 (main, 선수 효과 셋 합침): 부작용 = 배운 양(목표 개념 앎 비율). 다시 뽑기의 80% 이상에서 차이가 -10%p 보다 위면 통과.
   같이 보고 (판정에 안 씀): 증거 세기, 가르치는 중 AUC, 틀린 목표 뒤 선수 개념으로 내려간 횟수, 헛설명 횟수.
채택: 1단계 개선 경향 이상 + 2단계 부작용 통과.

    python -m eval.verdict logs/eval/evidence/results.jsonl
"""
import argparse
import json
import random
import statistics
from pathlib import Path

from generate.llm_client import ROOT

BASE, NEW = "agent", "agent_evidence"   # 앱 튜터 대 증거 규칙 더한 튜터
N_BOOT = 1000
GO = 0.8            # 1단계 진행, 2단계 부작용 통과에 쓰는 다시 뽑기 비율
SIDE_MARGIN = -0.10  # 배운 양 차이 하한 (10%p)


# --- 지표 (세션 목록 -> 값) ---

def brier(rows, targets_only: bool = False) -> float | None:
    """세션 끝 알 확률과 숨긴 상태(앎 1 / 모름 0)의 차이 제곱 평균. 작을수록 정확하다."""
    errs = []
    for r in rows:
        known = set(r["end_known"])
        for c, p in r["end_p"].items():
            if targets_only and c not in r["targets"]:
                continue
            errs.append((p - (c in known)) ** 2)
    return statistics.fmean(errs) if errs else None


def _quizzes(rows):
    return [h for r in rows for h in r["history"] if "p_before" in h]


def auc(rows) -> float | None:
    """가르치는 중 진단: 퀴즈 직전 알 확률이 그때 숨긴 상태(knew)를 가르는 정도. 같으면 반으로 친다."""
    pts = [(h["p_before"], h["knew"]) for h in _quizzes(rows)]
    pos = [p for p, k in pts if k]
    neg = [p for p, k in pts if not k]
    if not pos or not neg:
        return None
    wins = sum(1.0 if a > b else 0.5 if a == b else 0.0 for a in pos for b in neg)
    return wins / (len(pos) * len(neg))


def evidence(rows) -> float | None:
    """증거 세기 (12/1 2번 지표와 같은 정의): 퀴즈 하나로 숨긴 상태(앎 1 / 모름 0)와의 제곱오차가 줄어든 양의 평균. 클수록 강하다."""
    qs = _quizzes(rows)
    if not qs:
        return None
    return statistics.fmean((h["p_before"] - h["knew"]) ** 2 - (h["p_after"] - h["knew"]) ** 2 for h in qs)


def learned(rows) -> float | None:
    """배운 양: 세션 끝 목표 개념 앎 비율 (숨긴 상태). 세션을 합쳐 개념 수로 나눈다."""
    total = sum(r["n_targets"] for r in rows)
    return sum(r["targets_known"] for r in rows) / total if total else None


def descents(rows) -> float | None:
    """틀린 목표 바로 다음 퀴즈가 그 목표의 선수 개념인 횟수 (세션당). 목표 먼저 튜터가 원인을 찾아 내려간 것."""
    if not rows:
        return None
    n = 0
    for r in rows:
        hs = r["history"]
        for h, nxt in zip(hs, hs[1:]):
            if h["concept"] in r["targets"] and not h["correct"] and nxt["concept"] in r["prereq"].get(h["concept"], []):
                n += 1
    return n / len(rows)


def wasted(rows) -> float | None:
    """헛설명: 그때 이미 알던 개념을 설명한 횟수 (세션당)."""
    if not rows:
        return None
    return sum(e["knew"] for r in rows for e in r.get("explained", [])) / len(rows)


def false_known(rows, p: float = 0.95) -> float | None:
    """모르는데 '앎'(p 이상)으로 판정한 개념 비율. 전부 찍는 학습자(diag 의 처음 배움)에서 본다."""
    xs = [(c in set(r["end_known"]), v) for r in rows for c, v in r["end_p"].items()]
    unknown = [v for k, v in xs if not k]
    return sum(v >= p for v in unknown) / len(unknown) if unknown else None


# --- 짝 다시 뽑기 ---

class NoPairs(ValueError):
    """두 조건에 같은 세션(짝)이 하나도 없다."""


def pair_key(r) -> tuple:
    return (r["card"], r["profile"], r["seed"], r["prereq_effect"])


def config_of(r) -> tuple:
    """실험 설정: BKT 값, 입력 지문, 채점 방식. 설정이 다른 줄끼리는 짝을 짓지 않는다 (#357 리뷰)."""
    return (r["bkt"], r["inputs"], r.get("grading", "whole"))


def paired(rows_a, rows_b, metric, n: int = N_BOOT, seed: int = 0) -> dict:
    """b - a 차이: 점 추정, 95% 범위, 다시 뽑은 차이들. 짝이 둘 다 있는 세션만 쓴다. 짝이 없으면 NoPairs."""
    a = {pair_key(r): r for r in rows_a}
    b = {pair_key(r): r for r in rows_b}
    keys = sorted(set(a) & set(b))
    if not keys:
        raise NoPairs("같은 (카드, 학습자, 반복, 선수 효과) 세션이 두 조건에 하나도 없어요")
    point = metric([b[k] for k in keys]) - metric([a[k] for k in keys])
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        ks = [rng.choice(keys) for _ in keys]
        va, vb = metric([a[k] for k in ks]), metric([b[k] for k in ks])
        if va is not None and vb is not None:
            diffs.append(vb - va)
    diffs.sort()
    lo, hi = diffs[int(0.025 * len(diffs))], diffs[min(len(diffs) - 1, int(0.975 * len(diffs)))]
    return {"pairs": len(keys), "point": point, "lo": lo, "hi": hi, "diffs": diffs}


def label(res: dict, lower_is_better: bool) -> tuple[str, float]:
    """1단계 이름표와 좋은 쪽 비율 (다시 뽑은 차이 중 좋은 쪽에 있는 몫)."""
    def good(d):
        return d < 0 if lower_is_better else d > 0

    def bad(d):
        return d > 0 if lower_is_better else d < 0

    share = sum(good(d) for d in res["diffs"]) / len(res["diffs"])
    if good(res["lo"]) and good(res["hi"]):
        return "개선", share
    if bad(res["lo"]) and bad(res["hi"]):
        return "나빠짐", share
    if share >= GO:
        return "개선 경향", share
    return "차이 못 봄", share


def side_effect_ok(res: dict, margin: float = SIDE_MARGIN) -> tuple[bool, float]:
    share = sum(d > margin for d in res["diffs"]) / len(res["diffs"])
    return share >= GO, share


# --- 판정 ---

def pick(rows, setting, condition, profile=None):
    return [r for r in rows if r["setting"] == setting and r["condition"] == condition
            and (profile is None or r["profile"] == profile)]


def stage1(rows) -> dict:
    base, new = pick(rows, "diag", BASE), pick(rows, "diag", NEW)
    try:
        res = paired(base, new, brier)
    except NoPairs as e:
        return {"error": f"1단계: {e}"}
    name, share = label(res, lower_is_better=True)
    out = {"label": name, "share_better": share, **{k: res[k] for k in ("pairs", "point", "lo", "hi")},
           "go": name in ("개선", "개선 경향")}
    out["brier"] = {c: brier(pick(rows, "diag", c)) for c in ("fixed", "rules", BASE, NEW, "plain_llm")}
    out["brier_targets"] = {c: brier(pick(rows, "diag", c), targets_only=True) for c in (BASE, NEW, "plain_llm")}
    out["guess_all_false_known"] = {c: false_known(pick(rows, "diag", c, "처음 배움"))
                                    for c in ("fixed", "rules", BASE, NEW, "plain_llm")}
    return out


def stage2(rows) -> dict:
    base, new = pick(rows, "main", BASE), pick(rows, "main", NEW)
    try:
        res = paired(base, new, learned)
    except NoPairs as e:
        return {"error": f"2단계: {e}"}
    ok, share = side_effect_ok(res)
    conds = (BASE, NEW, "plain_llm")
    out = {"side_effect_ok": ok, "share_above_margin": share, **{k: res[k] for k in ("pairs", "point", "lo", "hi")}}
    for name, f in (("learned", learned), ("evidence", evidence), ("auc", auc), ("descents", descents), ("wasted", wasted)):
        out[name] = {c: f(pick(rows, "main", c)) for c in conds}
    return out


def ablation(rows) -> dict:
    """제거 실험 (앱 튜터에서 부품 빼기, 선수 효과 0.5). 비교 기준은 같은 세션(짝)의 main agent 0.5 칸.
    조건마다 기준과 둘 다 있는 세션만 써서, 중간에 끊긴 실행도 같은 세션끼리 비교한다 (#357 리뷰)."""
    base05 = {pair_key(r): r for r in pick(rows, "main", BASE) if r["prereq_effect"] == 0.5}
    out = {}
    for c in ("agent_no_bkt", "agent_no_prereq"):
        rs = {pair_key(r): r for r in pick(rows, "ablation", c)}
        keys = sorted(set(base05) & set(rs))
        b, x = [base05[k] for k in keys], [rs[k] for k in keys]
        out[c] = {"pairs": len(keys), "base_learned": learned(b), "learned": learned(x),
                  "base_auc": auc(b), "auc": auc(x)}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="1-5 증거 규칙 재실험 판정")
    p.add_argument("file", help="결과 파일 (예 logs/eval/evidence/results.jsonl)")
    args = p.parse_args()
    path = Path(args.file)
    if not path.is_absolute():
        path = ROOT / path
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    configs = sorted({config_of(r) for r in rows})
    if len(configs) > 1:   # 설정이 섞이면 어느 줄끼리 짝지을지 모호하다 (#357 리뷰)
        raise SystemExit(f"결과 파일에 실험 설정(BKT, 입력 지문, 채점)이 {len(configs)}가지 섞여 있어요: {configs}. "
                         "설정마다 --out 을 따로 두고 다시 돌려 주세요.")
    out = {}
    if pick(rows, "diag", BASE) and pick(rows, "diag", NEW):
        out["stage1"] = stage1(rows)
    if pick(rows, "main", BASE) and pick(rows, "main", NEW):
        out["stage2"] = stage2(rows)
    if pick(rows, "ablation", "agent_no_bkt") or pick(rows, "ablation", "agent_no_prereq"):
        out["ablation"] = ablation(rows)
    if "go" in out.get("stage1", {}) and "side_effect_ok" in out.get("stage2", {}):
        out["adopt"] = out["stage1"]["go"] and out["stage2"]["side_effect_ok"]
    (path.parent / "verdict.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
