"""튜터 퀴즈 사람 채점 일치도 (사람1, 2026-12-06, #371).

운영 문제 은행에서 뽑은 퀴즈 70개(7종류 × 10)를 채점자 3명이 서로 보지 않고 4항목을 예(1)/아니오(0)로 채점했다.
  q1 정답 맞음  q2 정답 하나뿐  q3 해설 맞음  q4 권유·예측 없음
대표값은 문항 단위 Fleiss κ (4항목 모두 예 = 통과, 실제로 판정한 단위). 항목별·전체 칸·두 사람씩(Cohen κ)도 같이 낸다.
판정: 3명 모두 통과면 통과, 2명 이상 불통과면 끔, 1명만 불통과면 의논.

    python -m eval.kappa eval/data/quiz70_ratings.csv
"""
import argparse
import csv
from itertools import combinations
from pathlib import Path

QS = ("q1", "q2", "q3", "q4")
NAMES = {"q1": "① 정답 맞음", "q2": "② 정답 하나뿐", "q3": "③ 해설 맞음", "q4": "④ 권유·예측 없음"}


def fleiss(units: list[list[int]]) -> tuple[float | None, float]:
    """Fleiss κ 와 관측 일치. units 는 칸마다 채점자들의 0/1. 모두 한쪽 값이면 κ 를 정할 수 없어 None."""
    n = len(units[0])
    agree, zeros = [], 0
    for u in units:
        z = u.count(0)
        zeros += z
        agree.append((z * z + (n - z) ** 2 - n) / (n * (n - 1)))
    po = sum(agree) / len(agree)
    p0 = zeros / (len(units) * n)
    pe = p0 * p0 + (1 - p0) ** 2
    return ((po - pe) / (1 - pe) if pe < 1 else None), po


def cohen(a: list[int], b: list[int]) -> float | None:
    """두 사람의 Cohen κ. 둘 다 한쪽 값만 쓰면 None."""
    po = sum(x == y for x, y in zip(a, b, strict=True)) / len(a)
    pa, pb = sum(a) / len(a), sum(b) / len(b)
    pe = pa * pb + (1 - pa) * (1 - pb)
    return (po - pe) / (1 - pe) if pe < 1 else None


def load(path: Path) -> tuple[list[int], dict[int, dict[int, dict[str, int]]]]:
    """(채점자 목록, {문항: {채점자: {q1..q4: 0/1}}})."""
    items: dict[int, dict[int, dict[str, int]]] = {}
    for r in csv.DictReader(path.open(encoding="utf-8")):
        items.setdefault(int(r["item"]), {})[int(r["rater"])] = {q: int(r[q]) for q in QS}
    raters = sorted({k for v in items.values() for k in v})
    if any(sorted(v) != raters for v in items.values()):
        raise ValueError("문항마다 모든 채점자의 답이 있어야 해요")
    return raters, items


def passed(answer: dict[str, int]) -> int:
    return int(all(answer[q] for q in QS))


def scope(raters, items, value) -> dict:
    """value(답) → 0/1 로 칸을 만든 뒤 Fleiss·관측 일치·두 사람씩 Cohen."""
    units = [[value(items[i][r]) for r in raters] for i in sorted(items)]
    k, po = fleiss(units)
    cols = {r: [u[j] for u in units] for j, r in enumerate(raters)}
    pairs = {f"{a}-{b}": cohen(cols[a], cols[b]) for a, b in combinations(raters, 2)}
    return {"fleiss": k, "agree": po, "pairs": pairs, "n": len(units)}


def summary(raters, items) -> dict:
    out = {"item": scope(raters, items, passed)}
    for q in QS:
        out[q] = scope(raters, items, lambda a, q=q: a[q])
    # 전체 칸: 문항 × 4항목을 칸 하나씩
    flat = {(i, q): {r: {"v": items[i][r][q]} for r in raters} for i in items for q in QS}
    out["cells"] = scope(raters, flat, lambda a: a["v"])
    verdict = {"pass": [], "off": [], "discuss": []}
    for i in sorted(items):
        fails = sum(1 - passed(items[i][r]) for r in raters)
        verdict["pass" if fails == 0 else "off" if fails >= 2 else "discuss"].append(i)
    out["verdict"] = verdict
    return out


def _f(x) -> str:
    return "  -  " if x is None else f"{x:.3f}"


def main() -> None:
    p = argparse.ArgumentParser(description="튜터 퀴즈 사람 채점 일치도")
    p.add_argument("file", help="채점 CSV (예 eval/data/quiz70_ratings.csv)")
    raters, items = load(Path(p.parse_args().file))
    s = summary(raters, items)
    print(f"채점자 {len(raters)}명, 문항 {len(items)}개")
    for key, name in [("item", "문항 단위 (대표)"), *NAMES.items(), ("cells", "전체 칸")]:
        r = s[key]
        pairs = " ".join(f"{k} {_f(v)}" for k, v in r["pairs"].items())
        print(f"{name:14s} 칸 {r['n']:3d}  Fleiss {_f(r['fleiss'])}  일치 {r['agree']:.3f}  두 사람씩 {pairs}")
    v = s["verdict"]
    print(f"통과 {len(v['pass'])}  끔 {len(v['off'])} {v['off']}  의논 {len(v['discuss'])} {v['discuss']}")


if __name__ == "__main__":
    main()
