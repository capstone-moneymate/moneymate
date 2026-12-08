"""문제 재료: 출제와 문제 은행에 넘기는 개념 설명 글. 튜터(tutor/agent.py)와 복습(learner/review.py)이 같이 쓴다 (#385).

은행은 설명 글의 해시까지 맞아야 문제를 꺼낸다 (tutor/bank.py). 튜터와 복습이 설명을 따로 만들어 글이 달라지면 같은 개념인데도
서로의 문제를 못 쓰고, 복습 자리만 비어 그 자리에서 만드느라 8~15초를 기다렸다 (2026-12-08). 그래서 글은 여기서만 만든다.
"""


def concept_desc(conn, label: str, description: str | None, aliases: list[str] | None) -> str:
    """개념 설명. 노드에 설명이 없으면(본 문제가 만든 노드) 카드의 개념 단계가 같은 용어를 풀이한 문장, 그것도 없으면 빈 글.
    가장 먼저 나온 카드를 쓴다: 최근 카드를 쓰면 새 카드가 나올 때마다 글이 바뀌어 은행 문제를 못 쓰게 된다."""
    if description:
        return description
    row = conn.execute(
        """SELECT t->>'desc' FROM steps s, jsonb_array_elements(s.content->'terms') t
            WHERE s.kind = 'concept' AND jsonb_typeof(s.content->'terms') = 'array'
              AND (t->>'term' = %s OR t->>'term' = ANY(%s)) AND coalesce(t->>'desc', '') <> ''
            ORDER BY s.id LIMIT 1""",
        (label, list(aliases or [])),
    ).fetchone()
    return row[0] if row else ""


def pair_desc(concept: str, desc: str, other: str, other_desc: str) -> str:
    """헷갈리는 쌍 문제의 근거 글. 두 개념의 설명을 이름과 함께 넘겨야 LLM 이 한쪽에만 맞는 설명을 쓸 수 있다."""
    return "\n".join(f"{name}: {d}" for name, d in ((concept, desc), (other, other_desc)) if d)
