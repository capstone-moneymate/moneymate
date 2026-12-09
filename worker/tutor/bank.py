"""개념 퀴즈 문제 은행 (013). 튜터가 퀴즈를 낼 때마다 LLM 으로 새로 만들지 않고, 미리 만들어 둔 문제를 꺼내 쓴다.

왜: 퀴즈 하나를 만드는 데 출제 + 내용 검사로 6초쯤 걸린다 (tutor/quiz.py 의 generate). 출제 호출은 사용자 정보를 받지 않으므로
(종류·개념·설명·쌍/용어만) 미리 만들어 둬도 문제 문장은 같다. 어떤 개념을 어떤 종류로 물을지는 그대로 튜터가 정한다.

꺼내는 규칙 (BankQuizMaker, tutor.agent.Session.quiz_maker 모양)
- 열쇠는 (개념, 종류, variant). variant 는 헷갈리는 쌍의 pair, 짝 맞추기의 terms 를 글자로 쓴 것이다.
  짝 맞추기는 카드의 목표 개념에 따라 용어가 달라져서 개념·종류만으로는 찾지 않는다 (agent.quiz_spec).
- active 이고, 만들 때의 개념 설명 해시가 지금 설명과 같고, 그 사용자가 아직 안 푼 문제 중에서 무작위로 하나.
  안 풀었는지는 concept_answers.bank_quiz_id 로 본다 (source 가 tutor 든 review 든).
  번호가 달라도 그 사용자가 이미 푼 문제와 문제 글이 같으면 푼 것으로 본다 (#316: 은행에 문장이 같은 문제가 여러 개 쌓여
  같은 사람에게 같은 문제가 다시 나갔고, BKT 가 외운 답을 새 증거로 셌다. 문제 글 비교는 quiz.problem_text·stem_key).
- 같은 문제를 쌓지 않는다: 새로 만들 때 이미 있는 문제 글을 avoid 로 알려 주고, 넣을 때 같은 글이 있으면 그 문제를 쓴다.
- reviewed = false 인 문제도 낸다. 문제를 막는 것은 active = false 뿐이다.
- 꺼낼 때마다 보기·칩·사례 순서를 다시 섞는다 (quiz.shuffle).
- 안 푼 문제가 없으면 지금처럼 새로 만들고(generate) 은행에 넣는다.
- 마지막 안 푼 문제를 꺼냈거나 새로 만들었으면, 뒤에서 하나를 더 만들어 채운다 (다음에 기다리지 않게).
  같은 열쇠는 한 번에 하나만 채우고, 채우기가 실패해도 세션에는 영향이 없다.

비용: 미리 채우기(스크립트·뒤에서 채우기)는 이번 달 누적 비용이 월 한도의 FILL_BUDGET_SHARE 를 넘으면 조용히 멈춘다.
한도 끝까지 쓰면 실제 튜터·판단 채점까지 멈추기 때문에 그 몫을 남겨 둔다. 사용자가 기다리는 출제(안 푼 문제가 없을 때)는
지금처럼 llm_client 의 월 한도만 따른다.

명령 (worker 폴더에서)
    python -m tutor.bank fill --dry-run          # 만들 개수와 예상 비용만 본다 (LLM 을 부르지 않는다)
    python -m tutor.bank fill --per 3 --max 60   # 카드 전부 + 복습 개념. 열쇠마다 3개가 되게, 이번 실행에 60개까지 만든다 (비용 발생)
    python -m tutor.bank fill --cards 50,51      # 이 카드들의 개념만
    python -m tutor.bank fill --cards 50,51 --ignore-reserve   # 이번만 여유분을 넘겨서 (월 한도는 지킨다)
    python -m tutor.bank list --unreviewed       # 은행 문제 목록 (id, 개념, 종류, 문제 첫 줄, 정답)
    python -m tutor.bank off 12 15               # 틀린 문제를 끈다 (active = false). on 으로 다시 켠다
    python -m tutor.bank reviewed 12 15          # 훑어봤다는 표시
"""
import argparse
import hashlib
import json
import logging
import random
import threading
from dataclasses import dataclass

import config
from tutor import agent as ag
from tutor import quiz as qz

log = logging.getLogger(__name__)

FILL_BUDGET_SHARE = 0.7   # 미리 채우기는 월 한도의 이 비율까지만 쓴다 (나머지는 실제 튜터·판단 채점 몫)
DEFAULT_PER = 3           # 열쇠마다 미리 만들어 둘 문제 수
DEFAULT_MAX = 60          # 한 번 실행에 만드는 문제 수 상한
DAILY_MAX = 30            # run_daily 가 하루에 채우는 상한
# 문제 하나의 예상 비용 (USD). llm_cost_log 에 tutor_quiz 기록이 없을 때 쓰는 어림값이다.
# 출제 1번 + (CHECK_KINDS 는) 내용 검사 1번, 다시 만드는 경우를 1.3배로 쳤다. 칩 빈칸은 출제가 Sonnet 이라 비싸다
COST_GUESS = {"칩 빈칸": 0.008}
COST_GUESS_DEFAULT = 0.001
RETRY_FACTOR = 1.3


def desc_hash(desc: str) -> str:
    return hashlib.sha256((desc or "").encode("utf-8")).hexdigest()[:16]


def variant_of(pair: list[str] | None, terms: list[str] | None) -> str:
    """꺼낼 때 맞춰 보는 글자. 순서도 문제의 일부라 그대로 둔다 (짝 맞추기 정답은 용어 순서 기준)."""
    v = pair or terms
    return json.dumps(v, ensure_ascii=False) if v else ""


@dataclass(frozen=True)
class Key:
    concept: str
    kind: str
    desc: str
    pair: tuple[str, ...] | None = None
    terms: tuple[str, ...] | None = None

    @property
    def variant(self) -> str:
        return variant_of(list(self.pair) if self.pair else None, list(self.terms) if self.terms else None)

    @property
    def lock_id(self) -> tuple[str, str, str]:
        return (self.concept, self.kind, self.variant)


def key_for(s, concept: str, kind: str) -> Key:
    """세션에서 이 (개념, 종류)의 열쇠. 낼 수 없는 종류면 QuizError (make_quiz 와 같은 규칙)."""
    desc, pair, terms = ag.quiz_spec(s, concept, kind)
    return Key(concept, kind, desc, tuple(pair) if pair else None, tuple(terms) if terms else None)


# --- DB ---

def _node_id(conn, concept: str) -> int:
    row = conn.execute("SELECT id FROM concept_nodes WHERE label = %s", (concept,)).fetchone()
    if row is None:
        raise qz.QuizError(f"개념 사전에 없는 개념이에요: {concept}")
    return row[0]


def _stem(kind: str, content: dict) -> str:
    return qz.stem_key(qz.problem_text(kind, content))


def _usable_rows(conn, key: Key) -> list[tuple]:
    """이 열쇠로 지금 낼 수 있는 문제 (active, 설명 해시가 같은 것): (id, content) 목록, id 순."""
    return conn.execute(
        """SELECT b.id, b.content FROM quiz_bank b JOIN concept_nodes n ON n.id = b.node_id
           WHERE n.label = %s AND b.quiz_kind = %s AND b.variant = %s AND b.desc_hash = %s AND b.active
           ORDER BY b.id""",
        (key.concept, key.kind, key.variant, desc_hash(key.desc))).fetchall()


def bank_texts(conn, key: Key) -> list[str]:
    """이 열쇠의 은행 문제 글 (새로 만들 때 avoid 로 넘긴다)."""
    return [qz.problem_text(key.kind, c) for _, c in _usable_rows(conn, key)]


def _answered(conn, user_id: str, key: Key) -> list[dict]:
    """그 사용자가 이 개념·종류에서 이미 푼 문제의 화면 내용 (은행 문제든 그 자리에서 만든 문제든, 튜터든 복습이든)."""
    rows = conn.execute(
        """SELECT a.quiz FROM concept_answers a JOIN concept_nodes n ON n.id = a.node_id
           WHERE a.user_id = %s::uuid AND n.label = %s AND a.quiz_kind = %s AND a.quiz IS NOT NULL ORDER BY a.id""",
        (user_id, key.concept, key.kind)).fetchall()
    return [r[0] for r in rows if isinstance(r[0], dict)]


def answered_texts(conn, user_id: str, key: Key) -> list[str]:
    """그 사용자가 이 개념·종류에서 이미 푼 문제 글."""
    return [qz.problem_text(key.kind, c) for c in _answered(conn, user_id, key)]


def _case_set(content: dict) -> frozenset[str]:
    """사례 분류의 사례 글 묶음 (정리한 글자, 순서 무시)."""
    return frozenset(qz.stem_key(c) for c in content.get("cases") or [])


def insert(conn, q: qz.Quiz, key: Key) -> int:
    """문제 하나를 은행에 넣고 id 를 돌려준다 (reviewed = false). 커밋은 부르는 쪽이 한다.
    같은 열쇠에 문제 글이 같은 문제가 이미 있으면 넣지 않고 그 id 를 돌려준다 (#316).
    확인과 넣기 사이에 다른 연결(그 자리 출제와 뒤에서 채우기)이 같은 문제를 넣지 않게, 열쇠마다 트랜잭션 잠금을 먼저 잡는다
    (pg_advisory_xact_lock, 커밋·롤백 때 풀린다. #317 리뷰)."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                 (f"quiz_bank|{key.concept}|{key.kind}|{key.variant}|{desc_hash(key.desc)}",))
    stem = _stem(key.kind, q.content)
    for bank_id, content in _usable_rows(conn, key):
        if _stem(key.kind, content) == stem:
            return bank_id
    (bank_id,) = conn.execute(
        """INSERT INTO quiz_bank (node_id, quiz_kind, pair, terms, variant, content, answer_key, explanation, guess_p, desc_hash,
                                answer_notes)
           VALUES (%s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s::jsonb) RETURNING id""",
        (_node_id(conn, key.concept), key.kind,
         json.dumps(list(key.pair), ensure_ascii=False) if key.pair else None,
         json.dumps(list(key.terms), ensure_ascii=False) if key.terms else None,
         key.variant, json.dumps(q.content, ensure_ascii=False), json.dumps(q.key, ensure_ascii=False),
         q.explanation, q.guess_p, desc_hash(key.desc),
         json.dumps(q.notes, ensure_ascii=False) if q.notes else None)).fetchone()   # 사례 이유·오답 설명 (015, #331·#344)
    return bank_id


def usable(conn, key: Key) -> int:
    """이 열쇠로 지금 낼 수 있는 서로 다른 문제 수 (active, 설명 해시가 같은 것. 문제 글이 같은 것은 하나로 센다, #316)."""
    return len({_stem(key.kind, c) for _, c in _usable_rows(conn, key)})


def unseen(conn, user_id: str, key: Key) -> list[tuple]:
    """그 사용자가 아직 안 푼 문제: (id, content, answer_key, explanation, guess_p, answer_notes) 목록, id 순.
    번호가 달라도 이미 푼 문제와 문제 글이 같으면 뺀다 (#316).
    사례 분류는 푼 사례 묶음이 은행 줄의 사례 안에 다 들어 있어도 뺀다: 예전 사례 4개 줄은 꺼낼 때 3개로 줄여 내므로(#323)
    기록에는 보여 준 3개만 남아 문제 글이 같지 않다. 그러면 같은 3개를 품은 다른 줄이 다시 나올 수 있었다 (#332 리뷰)."""
    answered = _answered(conn, user_id, key)
    done = {qz.stem_key(qz.problem_text(key.kind, c)) for c in answered}
    done_cases = [s for s in map(_case_set, answered) if s] if key.kind == "사례 분류" else []
    rows = conn.execute(
        """SELECT b.id, b.content, b.answer_key, b.explanation, b.guess_p, b.answer_notes
           FROM quiz_bank b JOIN concept_nodes n ON n.id = b.node_id
           WHERE n.label = %s AND b.quiz_kind = %s AND b.variant = %s AND b.desc_hash = %s AND b.active
             AND NOT EXISTS (SELECT 1 FROM concept_answers a
                             WHERE a.user_id = %s::uuid AND a.bank_quiz_id = b.id)
           ORDER BY b.id""",
        (key.concept, key.kind, key.variant, desc_hash(key.desc), user_id)).fetchall()
    return [r for r in rows if _stem(key.kind, r[1]) not in done
            and not any(s <= _case_set(r[1]) for s in done_cases)]


# --- 미리 채우기의 비용 여유 ---

def fill_allowed() -> bool:
    """미리 채워도 되는가: 이번 달 누적 비용이 월 한도의 FILL_BUDGET_SHARE 아래일 때만."""
    from generate.llm_client import month_spent

    return month_spent() < config.LLM_MONTHLY_LIMIT_USD * FILL_BUDGET_SHARE


# --- 꺼내기 ---

_FILLING: set[tuple[str, str, str]] = set()   # 지금 뒤에서 채우고 있는 열쇠
_FILL_LOCK = threading.Lock()


def _thread(fn) -> None:
    threading.Thread(target=fn, daemon=True).start()


class BankQuizMaker:
    """은행에서 퀴즈를 꺼내는 quiz_maker. connect() 는 `with` 로 쓰는 DB 연결을 돌려준다 (끝까지 성공하면 커밋).
    DB 연결은 읽고 쓸 때만 잠깐 연다 (ShortConnMastery 와 같은 원칙). 모델을 부르는 동안에는 잡고 있지 않는다.
    rng: 고르기·섞기에 쓰는 난수 (테스트에서 고정). spawn: 뒤에서 채우기를 돌리는 방법 (테스트에서는 바로 실행)."""

    def __init__(self, connect, rng: random.Random | None = None, spawn=_thread, allowed=fill_allowed):
        self.connect, self.rng, self.spawn, self.allowed = connect, rng or random.Random(), spawn, allowed

    def __call__(self, s, concept: str, kind: str) -> qz.Quiz:
        return self.take(key_for(s, concept, kind), s.user, s.card_id, getattr(s, "hold", None))

    def take(self, key: Key, user: str, card_id: int | None = None, hold: qz.Quiz | None = None,
             make: bool = True, refill: bool | None = None) -> qz.Quiz | None:
        """이 열쇠로 그 사용자가 안 푼 문제를 꺼낸다. 없으면 새로 만들어 은행에 넣는다.
        튜터 세션 없이도 쓴다: 복습 문제(learner/api.py)는 세션이 없어서 열쇠를 직접 만들어 넘긴다 (#354).
        make=False 면 은행에 있는 것만 꺼내고, 없으면 만들지 않고 None (복습, #375·#385).
        refill: 마지막 안 푼 문제를 꺼냈을 때 뒤에서 하나 더 만들지. 비우면 make 와 같다."""
        concept, kind = key.concept, key.kind
        with self.connect() as conn:
            rows = unseen(conn, user, key)
        # 미리 돌리기(tutor/speculate.py): 지금 풀고 있는 문제는 답이 아직 기록되지 않아 "안 푼 문제"로 보인다. 같은 문제를 빼 둔다.
        # 답이 기록된 뒤 unseen 이 빼는 것과 같게: 같은 줄, 문제 글이 같은 줄, (사례 분류) 지금 사례를 다 품은 줄
        if hold is not None and (hold.concept, hold.kind) == (concept, kind):
            held_id, held_stem = hold.extra.get("bank_id"), _stem(kind, hold.content)
            held_cases = _case_set(hold.content) if kind == "사례 분류" else frozenset()
            rows = [r for r in rows if r[0] != held_id and _stem(kind, r[1]) != held_stem
                    and not (held_cases and held_cases <= _case_set(r[1]))]
        if kind == "사례 분류":   # 예전에 쌓인, 사례에 결론이 들어 있는 문제는 내지 않는다 (#324)
            rows = [r for r in rows if not qz.answer_in_case(r[1])]
        if rows:
            bank_id, content, answer_key, explanation, guess_p, notes = self.rng.choice(rows)
            q = qz.Quiz(kind, concept, content, answer_key, explanation, guess_p, notes=notes or None)   # 사례 이유·오답 설명 (#331·#344)
            q = qz.shuffle(qz.fit_cases(q, self.rng), self.rng)   # 예전 사례 4개 문제는 3개로 (#323)
            q.extra["bank_id"] = bank_id
            # 마지막 안 푼 문제를 꺼냈다 (문제 글이 같은 것은 하나로 센다): 다음 것을 뒤에서 만들어 둔다.
            # 복습에서 대신 낸 종류는 뒤에서도 만들지 않는다 (#376 리뷰)
            if (make if refill is None else refill) and len({_stem(kind, r[1]) for r in rows}) == 1:
                self.refill(key, card_id)
            return q
        if not make:
            return None
        # 안 푼 문제가 없다: 지금처럼 새로 만든다 (사용자가 기다린다). 만든 문제는 은행에 넣어 다른 사용자가 쓰게 한다.
        # 그 사용자가 푼 문제와 은행 문제를 avoid 로 알려 같은 문제를 다시 만들지 않게 한다 (#316)
        avoid = self._avoid(key, user)
        q = qz.generate(kind, concept, key.desc, list(key.pair) if key.pair else None,
                        list(key.terms) if key.terms else None, card_id=card_id, avoid=avoid)
        try:
            with self.connect() as conn:
                q.extra["bank_id"] = insert(conn, q, key)
        except Exception as e:   # 은행에 못 넣어도 퀴즈는 낸다 (답은 bank_quiz_id 없이 기록된다)
            log.warning("만든 퀴즈를 은행에 넣지 못했어요 (%s / %s): %s", concept, kind, e)
        self.refill(key, card_id)
        return q

    def _avoid(self, key: Key, user: str | None = None) -> list[str]:
        """새로 만들 때 피할 문제 글: 그 사용자가 푼 문제 + 은행 문제. 읽기에 실패하면 빈 목록 (출제는 그대로 한다)."""
        try:
            with self.connect() as conn:
                return (answered_texts(conn, user, key) if user else []) + bank_texts(conn, key)
        except Exception as e:
            log.warning("피할 문제 글을 읽지 못했어요 (%s / %s): %s", key.concept, key.kind, e)
            return []

    def refill(self, key: Key, card_id: int | None = None) -> bool:
        """뒤에서 문제 하나를 만들어 채운다. 같은 열쇠를 이미 채우고 있으면 하지 않는다. 시작했으면 True."""
        with _FILL_LOCK:
            if key.lock_id in _FILLING:
                return False
            _FILLING.add(key.lock_id)

        def work():
            try:
                if not self.allowed():
                    return
                avoid = self._avoid(key)
                q = qz.generate(key.kind, key.concept, key.desc, list(key.pair) if key.pair else None,
                                list(key.terms) if key.terms else None, card_id=card_id, avoid=avoid)
                with self.connect() as conn:
                    insert(conn, q, key)
            except Exception as e:   # 한도, 모델 오류, DB 오류: 세션과 상관없이 조용히 끝낸다
                log.warning("은행 채우기 실패 (%s / %s): %s", key.concept, key.kind, e)
            finally:
                with _FILL_LOCK:
                    _FILLING.discard(key.lock_id)

        try:
            self.spawn(work)
        except Exception as e:
            with _FILL_LOCK:
                _FILLING.discard(key.lock_id)
            log.warning("은행 채우기를 시작하지 못했어요: %s", e)
            return False
        return True


# --- 미리 채우기 (스크립트, run_daily) ---

def all_card_ids(conn) -> list[int]:
    """개념 단계가 있는 카드 전부 (id 순)."""
    return [r[0] for r in conn.execute("SELECT DISTINCT card_id FROM steps WHERE kind = 'concept' ORDER BY card_id").fetchall()]


def plan(conn, card_ids: list[int], per: int = DEFAULT_PER) -> list[tuple[Key, int]]:
    """채울 것: 카드들의 목표 개념 + 선수 개념 × 종류마다 per 개가 되게. (열쇠, 모자란 수) 목록.
    여러 카드에 같은 열쇠가 나오면 한 번만 센다. 낼 수 없는 종류(이웃이 없는 헷갈리는 쌍 등)는 건너뛴다."""
    cmap = ag.ConceptMap.from_db(conn)
    seen: set[tuple[str, str, str]] = set()
    out: list[tuple[Key, int]] = []
    for card in card_ids:
        targets = ag.card_targets(conn, card)
        if not targets:
            continue
        s = ag.Session("bank", cmap, targets, None, card_id=card)
        for concept in cmap.ancestors(targets):
            for kind in qz.KINDS:
                try:
                    key = key_for(s, concept, kind)
                except qz.QuizError:
                    continue
                if key.lock_id in seen:
                    continue
                seen.add(key.lock_id)
                need = per - usable(conn, key)
                if need > 0:
                    out.append((key, need))
    return out


def plan_review(conn, per: int = DEFAULT_PER) -> list[tuple[Key, int]]:
    """복습에서 낼 것 (#385): 누군가 복습할 개념(복습 일정이 있는 노드) × 복습 종류, 헷갈리는 쌍은 이웃마다.
    카드 기준(plan)에는 카드에 없는 개념과 두 번째 이웃부터가 빠져 있어, 복습하는 사람이 기다렸다."""
    from learner import review

    out: list[tuple[Key, int]] = []
    for node_id, label, description, aliases in conn.execute(
            """SELECT id, label, description, aliases FROM concept_nodes
                WHERE id IN (SELECT node_id FROM user_concept_state WHERE stability IS NOT NULL) ORDER BY id""").fetchall():
        desc = review.concept_desc(conn, label, description, aliases)
        keys = [Key(label, kind, desc) for kind in (*review.KINDS, review.OX)]
        keys += [Key(label, review.PAIR, review.pair_desc(label, desc, other, other_desc), (label, other))
                 for other, other_desc in review.neighbours(conn, node_id)]
        out += [(key, per - n) for key in keys if (n := usable(conn, key)) < per]
    return out


def plan_all(conn, card_ids: list[int], per: int = DEFAULT_PER) -> list[tuple[Key, int]]:
    """카드에서 낼 것 다음에 복습에서 낼 것. 겹치는 열쇠는 한 번만."""
    return list(dict(plan(conn, card_ids, per) + plan_review(conn, per)).items())


def cost_per_quiz(conn, kind: str) -> float:
    """문제 하나의 예상 비용 (USD). llm_cost_log 의 tutor_quiz 호출 평균으로 어림하고, 기록이 없으면 COST_GUESS."""
    def avg(check: bool) -> float | None:
        # note 모양: 출제 "... stop=end_turn {종류} {개념}", 내용 검사 "... stop=end_turn 검사 {종류} {개념}"
        row = conn.execute(
            f"""SELECT avg(cost_usd) FROM llm_cost_log
                WHERE module = 'tutor_quiz' AND note LIKE %s AND note {'LIKE' if check else 'NOT LIKE'} %s""",
            (f"% {kind} %", "% 검사 %")).fetchone()
        return float(row[0]) if row and row[0] is not None else None

    gen = avg(False)
    if gen is None:
        return COST_GUESS.get(kind, COST_GUESS_DEFAULT)
    chk = (avg(True) or 0.0) if kind in qz.CHECK_KINDS else 0.0
    return (gen + chk) * RETRY_FACTOR


def estimate(conn, todo: list[tuple[Key, int]], limit: int) -> tuple[int, float]:
    """이번 실행에 만들 문제 수(상한까지)와 예상 비용."""
    n, cost = 0, 0.0
    for key, need in todo:
        take = min(need, limit - n)
        if take <= 0:
            break
        n += take
        cost += take * cost_per_quiz(conn, key.kind)
    return n, cost


def fill(connect, todo: list[tuple[Key, int]], limit: int = DEFAULT_MAX, allowed=fill_allowed, log_fn=print) -> dict:
    """todo 를 limit 개까지 만들어 은행에 넣는다. 문제 하나마다 따로 커밋한다 (중간에 멈춰도 만든 것은 남는다).
    월 한도 여유분을 넘었거나 llm_client 가 한도로 막으면 조용히 멈춘다. {"made", "failed", "stopped"} 를 돌려준다."""
    from generate.llm_client import BudgetExceeded

    made = failed = 0
    stopped = ""
    for key, need in todo:
        with connect() as conn:
            avoid = bank_texts(conn, key)   # 같은 문제를 다시 만들지 않게 (#316)
        for _ in range(need):
            if made >= limit:
                stopped = "상한"
                break
            if not allowed():
                stopped = "월 한도 여유분"
                break
            try:
                q = qz.generate(key.kind, key.concept, key.desc, list(key.pair) if key.pair else None,
                                list(key.terms) if key.terms else None, avoid=avoid)
            except BudgetExceeded:
                stopped = "월 한도"
                break
            except qz.QuizError as e:
                failed += 1
                log_fn(f"   {key.concept} / {key.kind}: 출제 실패 {str(e)[:80]}")
                continue
            with connect() as conn:
                insert(conn, q, key)
            avoid.append(qz.problem_text(key.kind, q.content))
            made += 1
        if stopped:
            break
    return {"made": made, "failed": failed, "stopped": stopped}


def fill_cards(connect, card_ids: list[int] | None = None, per: int = DEFAULT_PER, limit: int = DEFAULT_MAX,
               allowed=fill_allowed, log_fn=print) -> str:
    """카드들과 복습 개념의 은행을 채우고 한 줄 결과를 돌려준다 (run_daily 가 쓴다). card_ids 를 비우면 개념 단계가 있는 카드 전부."""
    with connect() as conn:
        todo = plan_all(conn, card_ids if card_ids is not None else all_card_ids(conn), per)
    if not todo:
        return "채울 것이 없어요"
    r = fill(connect, todo, limit, allowed, log_fn)
    tail = f", 멈춤: {r['stopped']}" if r["stopped"] else ""
    return f"은행에 {r['made']}개 넣음 (모자란 {sum(n for _, n in todo)}개 중, 출제 실패 {r['failed']}번{tail})"


# --- 목록 보기·끄기 ---

def first_line(kind: str, content: dict) -> str:
    c = content
    text = c.get("question") or c.get("statement") or c.get("sentence") or " / ".join(map(str, c.get("terms") or c.get("cases") or []))
    return str(text).replace("\n", " ")[:70]


def answer_text(kind: str, content: dict, key) -> str:
    """정답을 사람이 읽는 글자로 (목록에서 틀린 문제를 찾을 때)."""
    c = content
    try:
        if kind in ("용어 뜻", "헷갈리는 쌍", "틀린 설명", "O/X"):
            return str(c["options"][key])
        if kind == "칩 빈칸":
            return ", ".join(c["chips"][k] for k in key)
        if kind == "짝 맞추기":
            return " / ".join(f"{t} = {c['meanings'][k]}" for t, k in zip(c["terms"], key))
        if kind == "사례 분류":
            return " / ".join(f"{t} → {c['baskets'][k]}" for t, k in zip(c["cases"], key))
    except (KeyError, IndexError, TypeError):
        pass
    return json.dumps(key, ensure_ascii=False)


def list_rows(conn, concept: str | None = None, unreviewed: bool = False, inactive: bool = False) -> list[tuple]:
    where, args = [], []
    if concept:
        where.append("n.label = %s")
        args.append(concept)
    if unreviewed:
        where.append("NOT b.reviewed")
    if not inactive:
        where.append("b.active")
    sql = ("SELECT b.id, n.label, b.quiz_kind, b.content, b.answer_key, b.active, b.reviewed "
           "FROM quiz_bank b JOIN concept_nodes n ON n.id = b.node_id"
           + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY n.label, b.quiz_kind, b.id")
    return conn.execute(sql, args).fetchall()


def set_flag(conn, ids: list[int], column: str, value: bool) -> int:
    if column not in ("active", "reviewed"):
        raise ValueError(column)
    return conn.execute(f"UPDATE quiz_bank SET {column} = %s WHERE id = ANY(%s)", (value, ids)).rowcount


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="개념 퀴즈 문제 은행")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fill", help="은행을 채운다 (LLM 비용 발생)")
    f.add_argument("--per", type=int, default=DEFAULT_PER, help="(개념, 종류, 쌍/용어)마다 둘 문제 수")
    f.add_argument("--max", type=int, default=DEFAULT_MAX, help="이번 실행에 만들 문제 수 상한")
    f.add_argument("--cards", default="", help="쉼표로 나눈 카드 id. 비우면 개념 단계가 있는 카드 전부")
    f.add_argument("--dry-run", action="store_true", help="만들 개수와 예상 비용만 출력하고 끝낸다")
    f.add_argument("--ignore-reserve", action="store_true",
                   help="이번 실행만 여유분(월 한도의 70%)을 넘겨서 채운다. 월 한도 자체는 그대로 지킨다")
    ls = sub.add_parser("list", help="은행 문제 목록")
    ls.add_argument("--concept", default=None)
    ls.add_argument("--unreviewed", action="store_true", help="아직 훑어보지 않은 것만")
    ls.add_argument("--inactive", action="store_true", help="꺼 둔 문제도 같이")
    for name, text in (("off", "문제를 끈다 (active = false)"), ("on", "문제를 다시 켠다"), ("reviewed", "훑어봤다고 표시한다")):
        sp = sub.add_parser(name, help=text)
        sp.add_argument("ids", type=int, nargs="+")
    args = p.parse_args(argv)
    from db import get_conn

    if args.cmd == "fill":
        cards = [int(x) for x in args.cards.split(",") if x.strip()] or None
        with get_conn() as conn:
            todo = plan(conn, cards, args.per) if cards else plan_all(conn, all_card_ids(conn), args.per)
            n, cost = estimate(conn, todo, args.max)
        from generate.llm_client import month_spent

        spent, cap = month_spent(), config.LLM_MONTHLY_LIMIT_USD * FILL_BUDGET_SHARE
        print(f"모자란 문제 {sum(x for _, x in todo)}개 (열쇠 {len(todo)}개). 이번 실행에 {n}개까지 만들어요. 예상 비용 약 ${cost:.2f}")
        print(f"이번 달 누적 ${spent:.2f}, 미리 채우기는 ${cap:.2f} (월 한도의 {FILL_BUDGET_SHARE:.0%})까지")
        if args.dry_run or not todo:
            return 0
        # 손으로 돌릴 때만 여유분을 넘길 수 있다 (시연할 카드를 달 끝에 채울 때). llm_client 의 월 한도는 그대로 막는다
        r = fill(get_conn, todo, args.max, allowed=(lambda: True) if args.ignore_reserve else fill_allowed)
        print(f"넣음 {r['made']}개, 출제 실패 {r['failed']}번" + (f", 멈춤: {r['stopped']}" if r["stopped"] else ""))
        return 0
    with get_conn() as conn:
        if args.cmd == "list":
            for bank_id, label, kind, content, key, active, reviewed in list_rows(conn, args.concept, args.unreviewed, args.inactive):
                mark = ("" if active else "[꺼짐] ") + ("" if reviewed else "[안 봄] ")
                print(f"{bank_id:>5} {mark}{label} / {kind}: {first_line(kind, content)}\n      정답: {answer_text(kind, content, key)}")
        else:
            column, value = {"off": ("active", False), "on": ("active", True), "reviewed": ("reviewed", True)}[args.cmd]
            print(f"{set_flag(conn, args.ids, column, value)}개 바꿈")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
