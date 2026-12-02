"""이미 만든 차트 문제 해설에 코드 계산 한 줄을 붙인다 (#327). 새 카드는 compose.step_rows 가 저장할 때 붙인다.

사용 예 (worker 폴더에서):
    python -m scripts.add_chart_calc            # 붙일 줄만 보여 준다 (저장 안 함)
    python -m scripts.add_chart_calc --apply    # 저장

계산은 저장된 화면 차트(content.chart.points)로 한다. 거래량 배수만 직전 252거래일 평균이 필요해 prices 를 읽는다.
이미 "계산:" 줄이 있는 해설은 건너뛴다. 가격이 없어 계산하지 못하면 그 문제만 건너뛰고 이유를 보여 준다.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # worker/ 를 import 경로에

from psycopg.types.json import Jsonb  # noqa: E402

from db import get_conn  # noqa: E402
from generate import compose as cp  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="해설을 고쳐 저장한다 (없으면 보기만)")
    args = ap.parse_args()

    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, card_id, content, answer FROM steps WHERE kind = 'chart' ORDER BY card_id").fetchall()
        changed = 0
        for step_id, card_id, content, answer in rows:
            old = (answer or {}).get("explanation") or ""
            try:
                new = cp.with_calc(old, content.get("ticker", ""), answer.get("check") or {}, content.get("chart") or {})
            except Exception as e:   # 가격이 없는 종목 등: 이 문제만 건너뛴다
                print(f"카드 {card_id} 단계 {step_id}: 건너뜀 ({e})")
                continue
            if new == old:
                continue
            changed += 1
            print(f"카드 {card_id} 단계 {step_id}: {new.splitlines()[-1]}")
            if args.apply:
                conn.execute("UPDATE steps SET answer = %s WHERE id = %s", (Jsonb(answer | {"explanation": new}), step_id))
        print(f"차트 문제 {len(rows)}개 중 {changed}개 {'고침' if args.apply else '고칠 것 (--apply 로 저장)'}")


if __name__ == "__main__":
    main()
