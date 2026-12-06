# worker/eval/kappa.py

- **한 줄 설명**: 튜터 퀴즈를 사람 여러 명이 따로 채점한 결과로 일치도(Fleiss κ, 두 사람씩 Cohen κ)와 통과·끔·의논 판정을 낸다 (#371).
- **입력**: CSV 한 줄 = 문항 × 채점자. 칸은 `item, bank_id, kind, concept, rater, q1..q4` (1 = 예, 0 = 아니오). 2026-12-06 데이터는 `worker/eval/data/quiz70_ratings.csv` (채점자 익명 1·2·3). 실행은 `cd worker && python -m eval.kappa eval/data/quiz70_ratings.csv`.
- **하는 일**: 문항 단위(4항목 모두 예 = 통과), 항목별, 전체 칸(문항 × 항목)마다 Fleiss κ·관측 일치·두 사람씩 Cohen κ. 모두 한쪽 값이면 κ 를 정할 수 없어 `-`. 판정은 모두 통과 → 통과, 2명 이상 불통과 → 끔, 1명만 → 의논.
- **출력**: 화면에 표. 함수 `summary` 는 같은 값을 dict 로.
- **주의할 점**: κ 는 의논 전 시트로 낸다 (의논 뒤 고친 값으로 내면 일치도가 부풀려진다). 대표값은 실제 판정 단위인 문항 단위. '아니오'가 적으면 칸 하나에 κ 가 크게 움직인다. 결과와 해석은 `docs/findings.md` "튜터 퀴즈 사람 채점".
- **테스트**: `tests/test_eval_kappa.py` (Fleiss 3명 × 4칸 손계산 5/8, 모두 같으면 정할 수 없음, Cohen 손계산 1/2, 판정 규칙, 실제 데이터 값).
