"""복습 문제 내기와 채점 (사람2, 계획 2-4·2-7). 오늘 복습할 개념(state.due_reviews)마다 새 문제를 하나 낸다.

- 문제는 사람1의 worker/tutor/quiz.py 가 만든다 (문장은 LLM, 모양 검사·찍어서 맞힐 확률은 코드).
  여기서는 어떤 종류를 낼지 고르고, 정답을 concept_quizzes(011)에 보관하고, 답이 오면 채점해서
  알 확률(BKT)과 복습 일정(FSRS)을 고친 뒤 concept_answers 에 남긴다.
- 종류는 화면 A(보기 고르기) 가운데서 그 사람의 상태로 고른다 (order_kinds, #385). 지난번과 같은 종류는 피하고,
  이미 푼 문제는 은행이 빼므로(tutor/bank.py) 문제를 외워서 맞히기 어렵다.
- "헷갈리는 쌍"은 헷갈리기 쉬운 이웃(concept_confusable, 012. 사람1이 사람 검토를 거쳐 넣는다)이 있는 개념에만 낸다.
  이웃이 여럿이면 유사도(sim)가 높은 것부터, 쌍 문제를 낼 때마다 다음 이웃으로 넘어간다.
- 오늘 복습 목록에 있는 개념만 낸다. 목록이 하루 상한과 복습일을 지키므로 여기서 LLM 호출 수도 같이 묶인다.
- 정답 보기 위치는 코드가 섞는다 (LLM 이 정답을 특정 자리에 두는 버릇이 있어도 찍어서 맞힐 확률이 1/보기 수가 되게).

커밋하지 않는다. 부르는 쪽이 `with get_conn() as conn:` 으로 묶는다.
"""
import json
import random
from datetime import datetime, timezone

from concepts.prereq_check import KNOW_P
from learner import schedule as sc
from learner import state
from tutor.material import concept_desc, pair_desc

SOURCE = "review"
PAIR = "헷갈리는 쌍"
MEANING, WRONG, OX = "용어 뜻", "틀린 설명", "O/X"
# 상태로 고르는 종류. 낸 적 없는 종류끼리는 이 순서가 먼저다. 화면 B(칩)는 아직 안 낸다
KINDS = (MEANING, WRONG)
KINDS_WITH_PAIR = (MEANING, PAIR, WRONG)   # 헷갈리기 쉬운 이웃이 있는 개념
# O/X 는 찍어도 반은 맞아 알 확률을 가늠하기 어렵다. 은행에 다른 종류가 없을 때만 낸다
HALF_P = 0.5   # 이보다 낮으면 모를 가능성이 더 크다 (근거: docs/복습_종류고르기.md)
SHUFFLED = (MEANING, PAIR, WRONG)  # 보기 순서를 섞는 종류. O/X 는 늘 O, X 순서


class NotDue(Exception):
    """오늘 복습 목록에 없는 개념 (복습일이 아니거나 하루 상한을 다 썼다)."""


class QuizNotFound(LookupError):
    """없는 문제이거나 다른 사용자의 문제."""


class AlreadyAnswered(Exception):
    """이미 답한 문제."""


def order_kinds(p_know: float, sure_wrong: bool, last: dict[str, int], has_neighbour: bool = False) -> list[str]:
    """이번에 낼 종류를 먼저 낼 것부터 (#385). 첫째가 이번 종류이고, 나머지는 그 종류가 은행에 없을 때 대신 낼 순서다.
    - 확실해요라고 했는데 틀린 개념 → 헷갈리는 쌍 (비슷한 개념으로 착각했는지)
    - 알 확률 0.5 미만 → 용어 뜻, 0.95(KNOW_P) 미만 → 헷갈리는 쌍, 그 이상 → 틀린 설명. 이웃이 없으면 쌍 대신 틀린 설명
    - 지난번 복습과 같은 종류면 가장 오래 안 낸 종류. 대신 낼 종류도 오래 안 낸 것부터이고 O/X 는 맨 뒤
    last: 이 개념의 복습에서 그 종류를 마지막으로 낸 문제 번호 (낸 적 없으면 없음).
    이렇게 나눈 이유와 참고한 논문, 우리가 정한 부분은 docs/복습_종류고르기.md."""
    kinds = KINDS_WITH_PAIR if has_neighbour else KINDS
    if sure_wrong or HALF_P <= p_know < KNOW_P:
        first = PAIR if has_neighbour else WRONG
    else:
        first = MEANING if p_know < HALF_P else WRONG
    oldest = sorted(kinds, key=lambda k: last.get(k, 0))   # 같으면(낸 적 없음) kinds 순서
    if last and first == max(last, key=last.get):
        first = oldest[0]
    return [first, *(k for k in oldest if k != first), OX]


def neighbours(conn, node_id: int) -> list[tuple[str, str]]:
    """이 개념과 헷갈리기 쉬운 이웃 (이름, 설명). 유사도가 높은 것부터."""
    rows = conn.execute(
        """SELECT n.label, n.description, n.aliases FROM concept_confusable c
             JOIN concept_nodes n ON n.id = c.other_id
            WHERE c.node_id = %s ORDER BY c.sim DESC NULLS LAST, c.other_id""",
        (node_id,),
    ).fetchall()
    return [(label, concept_desc(conn, label, d, aliases)) for label, d, aliases in rows]


def shuffle_options(content: dict, key: int, rng: random.Random) -> tuple[dict, int]:
    """보기 순서를 섞고 정답 번호를 따라 옮긴다."""
    order = list(range(len(content["options"])))
    rng.shuffle(order)
    return {**content, "options": [content["options"][i] for i in order]}, order.index(key)


def prepare(conn, user_id: str, node_id: int, now: datetime | None = None) -> dict:
    """문제를 내기 전에 확인한다. 아직 안 푼 문제가 있으면 {"pending": 문제}, 없으면 새로 만들 재료
    {"concept", "desc", "kind", "pair", "others"} 를 돌려준다 (pair 는 헷갈리는 쌍일 때만 [개념, 이웃], 아니면 None).
    others 는 이번 종류가 은행에 없을 때 대신 낼 다른 종류들의 {"kind", "desc", "pair"} (#375·#385).
    오늘 복습 목록에 없으면 NotDue."""
    due = state.due_reviews(conn, user_id, now)
    item = next((i for i in due["items"] if i["node_id"] == node_id), None)
    if item is None:
        raise NotDue(node_id)
    row = conn.execute(
        """SELECT q.id, n.label, q.quiz_kind, q.content, q.guess_p FROM concept_quizzes q
             JOIN concept_nodes n ON n.id = q.node_id
            WHERE q.user_id = %s::uuid AND q.node_id = %s AND q.source = %s AND q.answered_at IS NULL
            ORDER BY q.id DESC LIMIT 1""",
        (user_id, node_id, SOURCE),
    ).fetchone()
    if row:
        return {"pending": _out(row[0], node_id, row[1], row[2], row[3], row[4])}
    label, description, aliases = conn.execute(
        "SELECT label, description, aliases FROM concept_nodes WHERE id = %s", (node_id,)).fetchone()
    issued = {kind: (n, last) for kind, n, last in conn.execute(
        """SELECT quiz_kind, count(*), max(id) FROM concept_quizzes
            WHERE user_id = %s::uuid AND node_id = %s AND source = %s GROUP BY quiz_kind""",
        (user_id, node_id, SOURCE),
    ).fetchall()}
    issued_pair = issued.get(PAIR, (0, 0))[0]
    desc = concept_desc(conn, label, description, aliases)
    near = neighbours(conn, node_id)
    kind, *others = order_kinds(item["p_know"], item["reason"] == "sure_wrong",
                                {k: last for k, (_, last) in issued.items()}, bool(near))

    def material(k: str) -> dict:
        if k != PAIR:
            return {"kind": k, "desc": desc, "pair": None}
        other, other_desc = near[issued_pair % len(near)]   # 쌍 문제를 낼 때마다 다음 이웃
        return {"kind": k, "desc": pair_desc(label, desc, other, other_desc), "pair": [label, other]}

    return {"concept": label, **material(kind), "others": [material(k) for k in others]}


def save(conn, user_id: str, node_id: int, quiz, rng: random.Random | None = None) -> dict:
    """만든 문제(tutor.quiz.Quiz)를 보관하고 화면용 모양으로 돌려준다. 정답은 돌려주지 않는다."""
    content, key = quiz.content, quiz.key
    if quiz.kind in SHUFFLED:
        content, key = shuffle_options(content, key, rng or random.Random())
    (quiz_id,) = conn.execute(
        """INSERT INTO concept_quizzes (user_id, node_id, source, quiz_kind, guess_p, content, answer_key, explanation)
           VALUES (%s::uuid, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s) RETURNING id""",
        (user_id, node_id, SOURCE, quiz.kind, quiz.guess_p, json.dumps(content, ensure_ascii=False),
         json.dumps(key), quiz.explanation),
    ).fetchone()
    return _out(quiz_id, node_id, quiz.concept, quiz.kind, content, quiz.guess_p)


def answer(conn, user_id: str, quiz_id: int, picked, confidence=None, *, response_ms: int | None = None,
           answer_changes: int | None = None, now: datetime | None = None) -> dict:
    """답 하나를 채점하고 반영한다: 알 확률·복습 일정(state.update) → concept_answers 기록 → 문제에 답한 시각.
    돌려주는 값: {correct, key, explanation, concept, p_know, p_know_before, due_at}."""
    now = now or datetime.now(timezone.utc)
    row = conn.execute(
        """SELECT q.node_id, n.label, q.quiz_kind, q.guess_p, q.content, q.answer_key, q.explanation, q.answered_at
             FROM concept_quizzes q JOIN concept_nodes n ON n.id = q.node_id
            WHERE q.id = %s AND q.user_id = %s::uuid AND q.source = %s FOR UPDATE OF q""",
        (quiz_id, user_id, SOURCE),
    ).fetchone()
    if row is None:
        raise QuizNotFound(quiz_id)
    node_id, label, kind, guess_p, content, key, explanation, answered_at = row
    if answered_at is not None:
        raise AlreadyAnswered(quiz_id)
    correct = picked == key
    p_know = state.update(conn, user_id, label, correct, float(guess_p), confidence, response_ms=response_ms,
                          answer_changes=answer_changes, kind=kind, now=now)
    conn.execute(
        """INSERT INTO concept_answers (user_id, node_id, source, quiz_kind, guess_p, quiz, answer, is_correct,
                                        confidence, response_ms, answer_changes, created_at)
           VALUES (%s::uuid, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s)""",
        (user_id, node_id, SOURCE, kind, guess_p, json.dumps(content, ensure_ascii=False), json.dumps(picked),
         correct, sc.normalize_confidence(confidence), response_ms, answer_changes, now),
    )
    conn.execute("UPDATE concept_quizzes SET answered_at = %s WHERE id = %s", (now, quiz_id))
    (due_at,) = conn.execute(
        "SELECT due_at FROM user_concept_state WHERE user_id = %s::uuid AND node_id = %s", (user_id, node_id)).fetchone()
    return {"correct": correct, "key": key, "explanation": explanation, "concept": label, "p_know": p_know,
            "p_know_before": p_know.before, "due_at": due_at}


def _out(quiz_id: int, node_id: int, concept: str, kind: str, content: dict, guess_p: float) -> dict:
    # DB 의 REAL 은 자릿수가 짧아서(0.33333334) 새로 낸 문제와 다시 읽은 문제의 값이 같도록 4자리로 맞춘다
    return {"quiz_id": quiz_id, "node_id": node_id, "concept": concept, "kind": kind, "content": content,
            "guess_p": round(float(guess_p), 4)}
