"""튜터의 지식 상태 (사람1, #201 → #230). 튜터는 두 함수만 쓴다:
    get_mastery(user_id) -> {개념 이름: 알 확률}
    answer(user_id, quiz, response, correct, confidence, response_ms=, answer_changes=) -> 새 알 확률
미리 돌리기(tutor/speculate.py)는 여기에 preview(user_id, quiz, correct, confidence) 를 더 쓴다: 기록하지 않고
"그 답이 오면" 의 (새 알 확률, 그 뒤의 get_mastery 값)만 계산한다.

DbMastery (실제): 사람2의 BKT(learner/state.py)로 알 확률을 고치고, 튜터 답을 concept_answers 에 남긴다.
    source='tutor', card_id, attempt_no. 사람2의 확신 점검과 고스트("개념 단계 N문제 필요")가 이 기록을 읽는다.
    문제 은행(tutor/bank.py)에서 꺼낸 문제면 bank_quiz_id 도 남긴다 (quiz.extra["bank_id"], 013).
    시도 번호: 개념 단계는 카드의 첫 답 단계보다 먼저 푼다. 다시 풀 때 그 시점의 user_answers 최대 번호는 아직 지난
    시도라서, 개념 단계 답은 "그 사용자·카드의 최대 번호 + 1"(기록 없으면 1)을 써야 이어서 풀 본 문제와 같은 시도로 묶인다
    (사람2와 맞춘 규칙, #216). 세션에서 처음 답할 때 한 번 정하고 그 세션의 답은 모두 같은 번호다.
    커밋: 답 하나마다 알 확률 갱신과 답 기록을 함께 커밋한다 (state.py 는 커밋하지 않고 부르는 쪽이 한다).
    LLM 이 다음 도구를 고르기 전에 커밋해서, 그 호출이 실패해도 학습자의 답은 남는다.

FakeMastery (DB 없는 테스트용): 갱신 규칙이 일부러 단순하다 (BKT 가 아니다. 숫자에 근거가 없으니 평가·발표에 쓰지 않는다).
    맞힘 + 확신해요 → 0.97 (앎), 맞힘 + 애매해요 → 0.75 이상, 틀림 → 0.30 이하
"""
import json
import struct
from dataclasses import dataclass, field
from typing import Protocol

from learner import bkt, state
from learner.schedule import normalize_confidence
from tutor import quiz as qz

SURE, UNSURE = "확신해요", "애매해요"   # learner.schedule.normalize_confidence 가 받는 글자 (2 / 1)


class Mastery(Protocol):
    def get_mastery(self, user_id: str) -> dict[str, float]: ...

    def answer(self, user_id: str, quiz, response, correct: bool, confidence, *,
               response_ms: int | None = None, answer_changes: int | None = None,
               parts: list[bool] | None = None) -> float: ...

    def preview(self, user_id: str, quiz, correct: bool, confidence,
                parts: list[bool] | None = None) -> tuple[float, dict[str, float]]: ...


@dataclass
class FakeMastery:
    p: dict[str, dict[str, float]] = field(default_factory=dict)  # user -> {concept: p_know}

    def get_mastery(self, user_id: str) -> dict[str, float]:
        return dict(self.p.get(user_id, {}))

    def update(self, user_id: str, concept: str, correct: bool, confidence: str, guess_p: float = 0.0) -> float:
        """답 하나를 반영하고 새 알 확률을 돌려준다. guess_p 는 쓰지 않는다 (진짜 BKT 만 쓴다)."""
        cur = self.p.setdefault(user_id, {}).get(concept, 0.0)
        if correct and confidence == SURE:
            new = 0.97
        elif correct:
            new = max(cur, 0.75)
        else:
            new = min(cur, 0.30)
        self.p[user_id][concept] = new
        return state.NewP(new, cur)

    def answer(self, user_id, quiz, response, correct, confidence, *, response_ms=None, answer_changes=None,
               parts=None) -> float:
        return self.update(user_id, quiz.concept, correct, confidence, quiz.guess_p)

    def preview(self, user_id, quiz, correct, confidence, parts=None) -> tuple[float, dict[str, float]]:
        after = FakeMastery({user_id: self.get_mastery(user_id)})   # 복사본에만 반영한다
        p = after.update(user_id, quiz.concept, correct, confidence, quiz.guess_p)
        return p, after.get_mastery(user_id)


class DbMastery:
    """사람2의 BKT + concept_answers 기록. conn 은 psycopg 연결. commit=False 는 테스트(끝에 rollback)용."""

    SOURCE = "tutor"

    def __init__(self, conn, card_id: int | None = None, *, commit: bool = True):
        self.conn, self.card_id, self.commit = conn, card_id, commit
        self._attempt: dict[str, int | None] = {}

    def get_mastery(self, user_id: str) -> dict[str, float]:
        return state.get_mastery(self.conn, user_id)

    def attempt_no(self, user_id: str) -> int | None:
        """이 세션의 시도 번호. 카드가 없으면(카드 밖에서 부른 튜터) 비운다."""
        if user_id not in self._attempt:
            if self.card_id is None:
                self._attempt[user_id] = None
            else:
                (last,) = self.conn.execute(
                    "SELECT COALESCE(MAX(attempt_no), 0) FROM user_answers WHERE user_id = %s::uuid AND card_id = %s",
                    (user_id, self.card_id)).fetchone()
                self._attempt[user_id] = last + 1
        return self._attempt[user_id]

    def answer(self, user_id, quiz, response, correct, confidence, *, response_ms=None, answer_changes=None,
               parts=None) -> float:
        attempt = self.attempt_no(user_id)
        p = state.update(self.conn, user_id, quiz.concept, correct, quiz.guess_p, confidence,
                         response_ms=response_ms, answer_changes=answer_changes, kind=quiz.kind,
                         parts=parts, part_guess=qz.part_guess(quiz) if parts else None)   # 사례별 BKT (#331)
        (node_id,) = self.conn.execute("SELECT id FROM concept_nodes WHERE label = %s", (quiz.concept,)).fetchone()
        self.conn.execute(
            """INSERT INTO concept_answers (user_id, node_id, source, card_id, attempt_no, quiz_kind, guess_p, quiz,
                                            answer, is_correct, confidence, response_ms, answer_changes, bank_quiz_id)
               VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s)""",
            (user_id, node_id, self.SOURCE, self.card_id, attempt, quiz.kind, quiz.guess_p,
             json.dumps(quiz.content, ensure_ascii=False), json.dumps(response, ensure_ascii=False), correct,
             normalize_confidence(confidence), response_ms, answer_changes,
             quiz.extra.get("bank_id")),   # 문제 은행에서 꺼낸 문제면 그 id (013). 다음에 "안 푼 문제"를 고를 때 쓴다
        )
        if self.commit:
            self.conn.commit()
        return p

    def preview(self, user_id, quiz, correct, confidence, parts=None) -> tuple[float, dict[str, float]]:
        """그 답이 오면 어떻게 되는지만 계산한다 (미리 돌리기, tutor/speculate.py). DB 에 쓰지 않는다.
        돌려주는 값: (answer 가 돌려줄 새 알 확률, 그 답을 기록한 뒤 get_mastery 가 돌려줄 값).
        알 확률은 정답과 추측 확률로만 바뀐다 (learner/state.py _apply 의 1번과 같은 식). 확신은 복습 일정에만 쓰여서 여기서는 안 쓴다.
        parts(사례 분류의 사례마다 맞았는지)가 있으면 answer 처럼 칸별 결과로 한 번에 고친다 (bkt.update_parts, #331).
        user_concept_state.p_know 는 REAL(4바이트)이라 저장하면 값이 조금 깎이고, 읽는 방법에 따라 받는 값도 조금 다르다.
        실제와 소수 끝자리까지 같게 하려고 두 가지를 맞춘다 (tests/test_tutor_speculate.py 가 실제 DB 로 확인한다):
        - 고치기 전 값: _apply 처럼 REAL 칸을 그대로 읽는다 (기록이 없으면 처음 값을 REAL 로 바꾼 것)
        - 고친 뒤 값: get_mastery 는 COALESCE 때문에 8바이트로 넓힌 값을 받는다. 4바이트로 깎은 값을 넣는다"""
        m = self.get_mastery(user_id)
        row = self.conn.execute(
            """SELECT COALESCE(s.p_know, %s::real)
                 FROM concept_nodes n
                 LEFT JOIN user_concept_state s ON s.node_id = n.id AND s.user_id = %s::uuid
                WHERE n.label = %s""",
            (bkt.DEFAULT.p_init, user_id, quiz.concept)).fetchone()
        if row is None:
            raise state.UnknownConcept(quiz.concept)
        if parts:
            p = bkt.update_parts(float(row[0]), parts, qz.part_guess(quiz))
        else:
            p = bkt.update(float(row[0]), bool(correct), quiz.guess_p)
        m[quiz.concept] = struct.unpack("f", struct.pack("f", p))[0]
        return p, m



class ShortConnMastery:
    """DbMastery 와 같은 일을 하되, 읽고 쓸 때만 DB 연결을 잠깐 연다 (튜터 API, #240).
    튜터는 한 요청 안에서 모델(Opus)을 여러 번 부르므로 그동안 연결을 잡고 있지 않게 한다 (learner/api.py 의 복습 문제와 같은 원칙).
    connect() 는 `with` 로 쓰는 psycopg 연결을 돌려준다 (끝까지 성공하면 커밋). 시도 번호는 세션 동안 기억한다."""

    def __init__(self, connect, card_id: int | None = None):
        self.connect, self.card_id = connect, card_id
        self._attempt: dict[str, int | None] = {}

    def get_mastery(self, user_id: str) -> dict[str, float]:
        with self.connect() as conn:
            return state.get_mastery(conn, user_id)

    def answer(self, user_id, quiz, response, correct, confidence, *, response_ms=None, answer_changes=None,
               parts=None) -> float:
        with self.connect() as conn:
            m = DbMastery(conn, self.card_id, commit=False)   # 커밋은 with 블록이 끝날 때
            m._attempt = self._attempt
            return m.answer(user_id, quiz, response, correct, confidence, response_ms=response_ms,
                            answer_changes=answer_changes, parts=parts)

    def preview(self, user_id, quiz, correct, confidence, parts=None) -> tuple[float, dict[str, float]]:
        with self.connect() as conn:
            return DbMastery(conn, self.card_id, commit=False).preview(user_id, quiz, correct, confidence, parts)
