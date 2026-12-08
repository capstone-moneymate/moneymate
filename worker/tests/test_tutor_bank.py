"""개념 퀴즈 문제 은행 (013, tutor/bank.py). 실제 PostgreSQL(013 까지 적용)에서 돌고 끝에 모두 되돌린다(rollback).
DB 가 없거나 013 이 없으면 DB 테스트는 건너뛴다. LLM 은 부르지 않는다 (qz.generate 를 가짜로 바꾼다).
"""
import json
import random
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

import run_daily
from generate.llm_client import BudgetExceeded
from learner import review, state
from tests.test_tutor_agent import script, tool_use
from tutor import agent as ag
from tutor import bank
from tutor import quiz as qz
from tutor.mastery import DbMastery


@pytest.fixture
def conn():
    try:
        import psycopg

        from config import DATABASE_URL
        c = psycopg.connect(DATABASE_URL, connect_timeout=3)
        c.execute("SELECT bank_quiz_id FROM concept_answers LIMIT 0")
        c.execute("SELECT variant FROM quiz_bank LIMIT 0")
    except Exception as e:  # DB 없음, 013 미적용
        pytest.skip(f"013 이 적용된 DB 가 필요해요: {e}")
    c.rollback()
    try:
        yield c
    finally:
        c.rollback()
        c.close()


@pytest.fixture(autouse=True)
def clean_filling():
    bank._FILLING.clear()
    yield
    bank._FILLING.clear()


def connect_of(conn):
    """BankQuizMaker 에 넘길 connect: 테스트 연결을 그대로 돌려주고 커밋·닫기를 하지 않는다 (끝에 rollback)."""
    @contextmanager
    def connect():
        yield conn
    return connect


class World:
    """노드: 가 ← 마·바 (선수), 나 ← 가·라 (선수), 가 ↔ 다 (헷갈림). 카드 1의 목표는 나, 카드 2의 목표는 가."""

    def __init__(self, conn):
        self.conn, self.tag = conn, uuid.uuid4().hex[:8]
        self.ids = {}
        for name in ("가", "나", "다", "라", "마", "바"):
            self.ids[name] = conn.execute(
                "INSERT INTO concept_nodes (label, description, aliases) VALUES (%s, %s, '{}') RETURNING id",
                (self.n(name), f"{name} 설명")).fetchone()[0]
        for pre, post in (("가", "나"), ("라", "나"), ("마", "가"), ("바", "가")):
            conn.execute("INSERT INTO concept_prereq (pre_id, post_id, votes, total) VALUES (%s, %s, 4, 4)",
                         (self.ids[pre], self.ids[post]))
        conn.execute("INSERT INTO concept_confusable (node_id, other_id, sim) VALUES (%s, %s, 0.8)",
                     (self.ids["가"], self.ids["다"]))
        self.card1, self.card2 = self.card("나"), self.card("가")
        self.user = str(uuid.uuid4())
        conn.execute("INSERT INTO users (id) VALUES (%s::uuid)", (self.user,))
        self.cmap = ag.ConceptMap.from_db(conn)

    def n(self, name):
        return f"{name}{self.tag}"

    def card(self, target):
        card = self.conn.execute("""INSERT INTO cards (card_date, card_type, title, slides)
                                    VALUES ('2026-11-30', 1, '시험', '[]') RETURNING id""").fetchone()[0]
        self.conn.execute("INSERT INTO steps (card_id, step_no, kind, content) VALUES (%s, 0, 'concept', %s::jsonb)",
                          (card, json.dumps({"terms": [{"term": self.n(target), "desc": ""}]}, ensure_ascii=False)))
        return card

    def session(self, card, user=None, maker=None):
        targets = ag.card_targets(self.conn, card)
        return ag.Session(user or self.user, self.cmap, targets, DbMastery(self.conn, card, commit=False),
                          card="시험", card_id=card, quiz_maker=maker)

    def put(self, key, text="문제", **over):
        """은행에 3지선다 한 줄. 정답은 늘 '정답 {text}'."""
        q = qz.Quiz(key.kind, key.concept, {"question": text, "options": [f"정답 {text}", "오답1", "오답2"]}, 0, "해설", 1 / 3)
        bank_id = bank.insert(self.conn, q, key)
        for column, value in over.items():
            self.conn.execute(f"UPDATE quiz_bank SET {column} = %s WHERE id = %s", (value, bank_id))
        return bank_id

    def answered_ids(self, user=None):
        return [r[0] for r in self.conn.execute(
            "SELECT bank_quiz_id FROM concept_answers WHERE user_id = %s::uuid ORDER BY id", (user or self.user,)).fetchall()]


class FakeGenerate:
    """qz.generate 대신: 부른 횟수를 세고 번호가 붙은 3지선다를 돌려준다."""

    def __init__(self, monkeypatch, error=None):
        self.calls, self.avoids, self.error = [], [], error
        monkeypatch.setattr(qz, "generate", self)

    def __call__(self, kind, concept, desc, pair=None, terms=None, card_id=None, avoid=None, **_):
        self.calls.append((kind, concept, pair, terms))
        self.avoids.append(list(avoid or []))
        if self.error:
            raise self.error
        text = f"새 문제 {len(self.calls)}"
        return qz.Quiz(kind, concept, {"question": text, "options": [f"정답 {text}", "오답1", "오답2"]}, 0, "해설", 1 / 3)


def maker_of(w, seed=0, allowed=lambda: True, spawn=lambda fn: fn()):
    """뒤에서 채우기를 바로 실행하는 BankQuizMaker (테스트에서 결과를 바로 보려고)."""
    return bank.BankQuizMaker(connect_of(w.conn), random.Random(seed), spawn, allowed)


def draw_and_answer(w, s, concept, kind="용어 뜻"):
    """퀴즈 하나를 꺼내 정답을 내고 기록한다. (퀴즈, 맞았나)."""
    q = s.quiz_maker(s, concept, kind)
    correct = qz.grade(q, q.content["options"].index(next(o for o in q.content["options"] if o.startswith("정답"))))
    s.mastery.answer(s.user, q, q.key, correct, "확신해요")
    return q, correct


# --- DB 없이 ---

def test_variant_and_hash():
    assert bank.variant_of(None, None) == ""
    assert bank.variant_of(["가", "나"], None) != bank.variant_of(["나", "가"], None)   # 순서도 문제의 일부
    assert bank.variant_of(None, ["가", "나", "다"]) == '["가", "나", "다"]'
    assert bank.desc_hash("설명") == bank.desc_hash("설명") != bank.desc_hash("바뀐 설명")


@pytest.mark.parametrize("q, right", [
    (qz.Quiz("용어 뜻", "c", {"question": "?", "options": ["맞음", "틀림1", "틀림2"]}, 0, "", 1 / 3), None),
    (qz.Quiz("칩 빈칸", "c", {"sentence": "___ 와 ___", "chips": ["a", "b", "c", "d"]}, [2, 0], "", 1 / 12), None),
    (qz.Quiz("사례 분류", "c", {"baskets": ["예", "아니오"], "cases": ["w", "x", "y", "z"]}, [0, 1, 1, 0], "", 1 / 16), None),
])
def test_reshuffle_keeps_the_answer(q, right):
    """은행에서 꺼낼 때마다 다시 섞어도 정답 글자는 그대로이고 채점이 맞다."""
    def answer_text(x):
        c = x.content
        if x.kind == "용어 뜻":
            return c["options"][x.key]
        if x.kind == "칩 빈칸":
            return [c["chips"][k] for k in x.key]
        return sorted(zip(c["cases"], x.key))

    orders = set()
    for seed in range(12):
        once = qz.shuffle(q, random.Random(seed))
        twice = qz.shuffle(once, random.Random(seed + 100))   # 은행에 섞인 채 들어간 문제를 또 섞는다
        assert answer_text(twice) == answer_text(q) and qz.grade(twice, twice.key)
        orders.add(json.dumps(twice.content, ensure_ascii=False))
    assert len(orders) > 1   # 순서가 실제로 바뀐다


def test_refill_runs_once_per_key():
    """같은 열쇠를 동시에 여러 번 채우지 않는다."""
    waiting = []
    m = bank.BankQuizMaker(None, spawn=waiting.append, allowed=lambda: False)
    key = bank.Key("개념", "용어 뜻", "설명")
    assert m.refill(key) is True and m.refill(key) is False
    assert m.refill(bank.Key("개념", "O/X", "설명")) is True     # 다른 열쇠는 따로
    waiting[0]()                                                 # 끝나면 다시 채울 수 있다
    assert m.refill(key) is True


def test_refill_failure_is_swallowed(monkeypatch):
    """채우기가 실패해도(모델 오류) 예외가 밖으로 나오지 않는다."""
    gen = FakeGenerate(monkeypatch, error=RuntimeError("모델 오류"))
    m = bank.BankQuizMaker(None, spawn=lambda fn: fn(), allowed=lambda: True)
    assert m.refill(bank.Key("개념", "용어 뜻", "설명")) is True and len(gen.calls) == 1
    assert not bank._FILLING


def test_daily_job_survives_fill_failure(monkeypatch):
    """은행 채우기가 죽어도 하루 작업은 그 단계를 실패로 남기지 않는다."""
    def boom(*a, **k):
        raise RuntimeError("DB 없음")

    monkeypatch.setattr(bank, "fill_cards", boom)
    report = run_daily.DailyReport("2026-11-30", "now")
    out = run_daily.run_step(report, "개념 퀴즈 은행 채우기", run_daily.fill_quiz_bank, [1])
    assert out.startswith("건너뜀") and report.ok and report.steps[-1].ok


# --- DB ---

def test_unseen_first_random_and_recorded(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    ids = {w.put(key, f"문제{i}") for i in range(3)}

    got = []
    for _ in range(2):
        q, correct = draw_and_answer(w, s, w.n("나"))
        assert correct and q.extra["bank_id"] in ids
        got.append(q.extra["bank_id"])
    assert len(set(got)) == 2 and gen.calls == []          # 안 푼 문제부터, 새로 만들지 않는다
    assert w.answered_ids() == got                          # 은행 문제 id 가 답 기록에 남는다

    # 늘 첫 번째 문제만 나가지 않는다: 새 사용자들의 첫 문제가 여러 가지다
    firsts = set()
    for seed in range(12):
        user = str(uuid.uuid4())
        conn.execute("INSERT INTO users (id) VALUES (%s::uuid)", (user,))
        s2 = w.session(w.card1, user, maker_of(w, seed))
        firsts.add(s2.quiz_maker(s2, w.n("나"), "용어 뜻").extra["bank_id"])
    assert len(firsts) > 1


def test_seen_by_review_also_counts(conn, monkeypatch):
    """복습(source = review)에서 푼 은행 문제도 푼 것으로 본다."""
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    a, b = w.put(key, "문제a"), w.put(key, "문제b")
    conn.execute("""INSERT INTO concept_answers (user_id, node_id, source, quiz_kind, is_correct, bank_quiz_id)
                    VALUES (%s::uuid, %s, 'review', '용어 뜻', true, %s)""", (w.user, w.ids["나"], a))
    assert s.quiz_maker(s, w.n("나"), "용어 뜻").extra["bank_id"] == b


def test_all_seen_generates_and_stores(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    assert bank.usable(conn, key) == 0

    q, correct = draw_and_answer(w, s, w.n("나"))            # 은행이 비었다: 새로 만들어 내고 은행에 넣는다
    assert correct and q.content["question"] == "새 문제 1"
    row = conn.execute("SELECT reviewed, active, desc_hash FROM quiz_bank WHERE id = %s", (q.extra["bank_id"],)).fetchone()
    assert row == (False, True, bank.desc_hash("나 설명"))
    assert len(gen.calls) == 2 and bank.usable(conn, key) == 2   # 하나는 지금 낸 것, 하나는 다음을 위해 뒤에서 채운 것

    q2, _ = draw_and_answer(w, s, w.n("나"))                 # 다음에는 기다리지 않는다 (뒤에서 채운 문제)
    assert q2.content["question"] == "새 문제 2" and q2.extra["bank_id"] != q.extra["bank_id"]


def test_last_unseen_triggers_refill(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    w.put(key, "문제a"), w.put(key, "문제b")

    draw_and_answer(w, s, w.n("나"))
    assert gen.calls == [] and bank.usable(conn, key) == 2    # 아직 하나 남았다: 채우지 않는다
    draw_and_answer(w, s, w.n("나"))
    assert len(gen.calls) == 1 and bank.usable(conn, key) == 3   # 마지막 문제를 꺼냈다: 뒤에서 하나 채운다


def test_reserve_stops_refill_but_session_goes_on(conn, monkeypatch):
    """월 한도 여유분을 넘으면 뒤에서 채우지 않는다. 퀴즈는 그대로 나간다."""
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w, allowed=lambda: False))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    only = w.put(key, "문제a")
    q, correct = draw_and_answer(w, s, w.n("나"))
    assert correct and q.extra["bank_id"] == only and gen.calls == [] and bank.usable(conn, key) == 1


def test_key_includes_pair_and_terms(conn, monkeypatch):
    """짝 맞추기는 카드의 목표에 따라 용어가 달라진다: 용어가 다르면 다른 열쇠다."""
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s1, s2 = w.session(w.card1, maker=maker_of(w)), w.session(w.card2, maker=maker_of(w))
    k1, k2 = bank.key_for(s1, w.n("가"), "짝 맞추기"), bank.key_for(s2, w.n("가"), "짝 맞추기")
    assert k1.terms == (w.n("가"), w.n("나"), w.n("라")) and k2.terms == (w.n("가"), w.n("마"), w.n("바"))
    assert k1.variant != k2.variant
    w.put(k1, "카드1 용어")
    assert bank.usable(conn, k1) == 1 and bank.usable(conn, k2) == 0
    assert bank.unseen(conn, w.user, k2) == []               # 카드 2에서는 카드 1의 문제를 내지 않는다
    pair = bank.key_for(s1, w.n("가"), "헷갈리는 쌍")
    assert pair.pair == (w.n("가"), w.n("다")) and pair.variant != bank.key_for(s1, w.n("가"), "용어 뜻").variant
    with pytest.raises(qz.QuizError):                         # 이웃이 없는 개념은 헷갈리는 쌍을 낼 수 없다 (make_quiz 와 같다)
        bank.key_for(s1, w.n("나"), "헷갈리는 쌍")


# --- 같은 문제 (#316) ---

def copy_of(w, key, bank_id):
    """bank_id 와 문제 글이 같은 줄을 하나 더 (배포 은행에 쌓여 있던 중복처럼). insert 는 이제 중복을 넣지 않아서 SQL 로."""
    return w.conn.execute(
        """INSERT INTO quiz_bank (node_id, quiz_kind, pair, terms, variant, content, answer_key, explanation, guess_p, desc_hash)
           SELECT node_id, quiz_kind, pair, terms, variant, content, answer_key, explanation, guess_p, desc_hash
           FROM quiz_bank WHERE id = %s RETURNING id""", (bank_id,)).fetchone()[0]


def answer_raw(w, quiz_content, bank_id=None, node="나"):
    w.conn.execute("""INSERT INTO concept_answers (user_id, node_id, source, quiz_kind, quiz, is_correct, bank_quiz_id)
                      VALUES (%s::uuid, %s, 'tutor', '용어 뜻', %s::jsonb, true, %s)""",
                   (w.user, w.ids[node], json.dumps(quiz_content, ensure_ascii=False), bank_id))


def test_same_text_with_other_id_counts_as_seen(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    a, b = w.put(key, "문제a"), w.put(key, "문제b")
    a2 = copy_of(w, key, a)
    assert bank.usable(conn, key) == 2                        # 같은 글은 하나로 센다
    # a 를 풀었다 (보기 순서는 섞여 기록된다): 번호가 다른 a2 도 푼 것으로 본다
    answer_raw(w, {"question": "문제a", "options": ["오답1", "정답 문제a", "오답2"]}, a)
    assert [r[0] for r in bank.unseen(conn, w.user, key)] == [b]
    # 은행 문제가 아니어도(그 자리에서 만든 문제, bank_quiz_id 없음) 글이 같으면 푼 것으로 본다. 띄어쓰기·문장부호는 무시
    answer_raw(w, {"question": " 문제 b? ", "options": ["오답2", "정답 문제b", "오답1"]})
    assert bank.unseen(conn, w.user, key) == []
    assert a2 != a and gen.calls == []


def test_sort_quiz_shown_cases_count_as_seen_in_other_rows(conn, monkeypatch):
    """예전 사례 4개 줄은 3개로 줄여 낸다 (#323). 푼 3개를 다 품은 다른 줄도 푼 것으로 본다 (#332 리뷰)."""
    w, _ = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "사례 분류")

    def row(cases):
        q = qz.Quiz("사례 분류", key.concept, {"baskets": ["예", "아니오"], "cases": cases}, [0, 1, 1, 1], "", 1 / 16)
        return bank.insert(conn, q, key)

    a, b, c = row(["가", "나", "다", "라"]), row(["가", "나", "다", "마"]), row(["바", "사", "아", "자"])
    # a 를 꺼내 라를 빼고 가·나·다를 보여 줬다 (기록에는 보여 준 3개만, 순서는 섞여서)
    w.conn.execute("""INSERT INTO concept_answers (user_id, node_id, source, quiz_kind, quiz, is_correct, bank_quiz_id)
                      VALUES (%s::uuid, %s, 'tutor', '사례 분류', %s::jsonb, true, %s)""",
                   (w.user, w.ids["나"], json.dumps({"baskets": ["예", "아니오"], "cases": ["다", "가", "나"]},
                                                    ensure_ascii=False), a))
    assert [r[0] for r in bank.unseen(conn, w.user, key)] == [c]   # b 는 가·나·다를 다 품어서 뺀다
    assert b not in (a, c)


def test_insert_skips_same_text(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    a = w.put(key, "문제a")
    assert w.put(key, "문제 a.") == a and bank.usable(conn, key) == 1   # 같은 글이면 새로 넣지 않고 그 id
    assert w.put(key, "문제b") != a and bank.usable(conn, key) == 2


def test_new_quiz_avoids_seen_and_bank_texts(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    a = w.put(key, "문제a")
    answer_raw(w, {"question": "문제a", "options": ["정답 문제a", "오답1", "오답2"]}, a)
    answer_raw(w, {"question": "예전에 만든 문제", "options": ["x", "y", "z"]})
    q = s.quiz_maker(s, w.n("나"), "용어 뜻")                # 안 푼 문제가 없다: 새로 만든다
    assert q.content["question"] == "새 문제 1"
    heads = [[t.split(" / ")[0] for t in a] for a in gen.avoids]
    assert set(heads[0]) == {"문제a", "예전에 만든 문제"}       # 푼 문제 + 은행 문제를 피하라고 넘긴다 (보기까지 붙은 글)
    assert "새 문제 1" in heads[1]                             # 뒤에서 채울 때는 방금 넣은 문제도 피한다


def test_last_distinct_text_triggers_refill(conn, monkeypatch):
    """안 푼 줄이 2개여도 글이 같으면 마지막 하나로 본다: 뒤에서 채운다."""
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    copy_of(w, key, w.put(key, "문제a"))
    draw_and_answer(w, s, w.n("나"))
    assert len(gen.calls) == 1


def test_inactive_and_stale_are_skipped_unreviewed_is_served(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    s = w.session(w.card1, maker=maker_of(w, allowed=lambda: False))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    w.put(key, "꺼진 문제", active=False)
    w.put(key, "옛 설명으로 만든 문제", desc_hash="old")
    ok = w.put(key, "안 훑어본 문제")                          # reviewed = false 여도 낸다
    assert [r[0] for r in bank.unseen(conn, w.user, key)] == [ok]
    assert s.quiz_maker(s, w.n("나"), "용어 뜻").extra["bank_id"] == ok and gen.calls == []
    assert bank.set_flag(conn, [ok], "active", False) == 1   # 사람이 끄면 더는 나가지 않는다
    assert bank.unseen(conn, w.user, key) == []


def test_plan_and_fill(conn, monkeypatch):
    w, gen = World(conn), FakeGenerate(monkeypatch)
    todo = bank.plan(conn, [w.card1], per=2)
    by = {(k.concept, k.kind): n for k, n in todo}
    # 카드 1의 범위는 나 + 선수 개념(가, 라, 마, 바). 종류마다 2개씩 모자라다
    assert by[(w.n("나"), "용어 뜻")] == 2 and by[(w.n("가"), "헷갈리는 쌍")] == 2 and by[(w.n("가"), "짝 맞추기")] == 2
    assert (w.n("나"), "헷갈리는 쌍") not in by and (w.n("다"), "용어 뜻") not in by   # 낼 수 없는 종류, 범위 밖 개념
    key = next(k for k, _ in todo if (k.concept, k.kind) == (w.n("나"), "용어 뜻"))
    w.put(key, "이미 있음")
    assert dict(((k.concept, k.kind), n) for k, n in bank.plan(conn, [w.card1], per=2))[(w.n("나"), "용어 뜻")] == 1
    w.put(key, "이미 있음 2")
    assert (w.n("나"), "용어 뜻") not in {(k.concept, k.kind) for k, _ in bank.plan(conn, [w.card1], per=2)}   # 충분하면 건너뜀

    r = bank.fill(connect_of(conn), [(key, 5)], limit=3, allowed=lambda: True, log_fn=lambda *_: None)
    assert r == {"made": 3, "failed": 0, "stopped": "상한"} and len(gen.calls) == 3 and bank.usable(conn, key) == 5
    n, cost = bank.estimate(conn, [(key, 5)], limit=3)
    assert n == 3 and cost > 0


def test_fill_stops_quietly_on_budget(conn, monkeypatch):
    w = World(conn)
    key = bank.Key(w.n("나"), "용어 뜻", "나 설명")
    gen = FakeGenerate(monkeypatch)
    r = bank.fill(connect_of(conn), [(key, 3)], allowed=lambda: False, log_fn=lambda *_: None)   # 여유분을 넘었다
    assert r == {"made": 0, "failed": 0, "stopped": "월 한도 여유분"} and gen.calls == []
    FakeGenerate(monkeypatch, error=BudgetExceeded("한도"))                                       # llm_client 가 막았다
    r = bank.fill(connect_of(conn), [(key, 3)], allowed=lambda: True, log_fn=lambda *_: None)
    assert r["made"] == 0 and r["stopped"] == "월 한도"
    FakeGenerate(monkeypatch, error=qz.QuizError("모양 틀림"))                                    # 출제 실패는 세고 계속 간다
    r = bank.fill(connect_of(conn), [(key, 2)], allowed=lambda: True, log_fn=lambda *_: None)
    assert r == {"made": 0, "failed": 2, "stopped": ""}


def test_cli_ignore_reserve(conn, monkeypatch, capsys):
    """fill 명령: 여유분을 넘었으면 멈추고, --ignore-reserve 를 주면 이번만 채운다. --dry-run 은 만들지 않는다."""
    import db

    w, gen = World(conn), FakeGenerate(monkeypatch)
    monkeypatch.setattr(db, "get_conn", connect_of(conn))
    monkeypatch.setattr(bank, "fill_allowed", lambda: False)
    base = ["fill", "--cards", str(w.card2), "--per", "1", "--max", "2"]
    assert bank.main([*base, "--dry-run"]) == 0 and gen.calls == []
    assert "예상 비용" in capsys.readouterr().out
    assert bank.main(base) == 0 and gen.calls == []
    assert "월 한도 여유분" in capsys.readouterr().out
    assert bank.main([*base, "--ignore-reserve"]) == 0 and len(gen.calls) == 2
    assert "넣음 2개" in capsys.readouterr().out


def test_fill_allowed_uses_reserve(monkeypatch):
    import config
    from generate import llm_client

    monkeypatch.setattr(config, "LLM_MONTHLY_LIMIT_USD", 10.0)
    monkeypatch.setattr(llm_client, "month_spent", lambda now=None: 6.99)
    assert bank.fill_allowed() is True
    monkeypatch.setattr(llm_client, "month_spent", lambda now=None: 7.0)   # 월 한도의 70% 에 닿으면 멈춘다
    assert bank.fill_allowed() is False


def test_tutor_session_uses_bank(conn, monkeypatch):
    """튜터가 ask_quiz 를 고르면 은행 문제가 나가고, 답하면 은행 문제 id 가 기록된다. 튜터의 판단은 그대로 모델이 한다."""
    w, gen = World(conn), FakeGenerate(monkeypatch)
    monkeypatch.setattr(ag, "GO_MAIN_REFUSALS", 0)
    s = w.session(w.card1, maker=maker_of(w))
    key = bank.key_for(s, w.n("나"), "용어 뜻")
    a, b = w.put(key, "문제a"), w.put(key, "문제b")
    script(monkeypatch, ("tool_use", [tool_use("ask_quiz", concept=w.n("나"), kind="용어 뜻")]),
           ("tool_use", [tool_use("go_main")]))
    ag.start(s)
    quiz = s.events[-1]
    assert s.status == "waiting" and quiz["type"] == "quiz" and quiz["content"]["question"] in ("문제a", "문제b")
    right = next(i for i, o in enumerate(quiz["content"]["options"]) if o.startswith("정답"))
    ag.answer(s, right, "확신해요")
    assert s.status == "done" and [e["type"] for e in s.events][-2:] == ["graded", "done"] and s.events[-2]["correct"]
    assert w.answered_ids() in ([a], [b]) and gen.calls == []


# --- 복습 문제도 은행에서 (#354, learner/api.make_quiz 가 take 를 부른다) ---

def review_key(w, name="가", kind="용어 뜻"):
    """복습(learner/review.prepare)이 만드는 열쇠: 노드 설명이 있으면 그 설명. 튜터 열쇠와 같아야 은행을 같이 쓴다."""
    return bank.Key(w.n(name), kind, f"{name} 설명")


def answer_in_review(w, key, content, user=None):
    """복습에서 푼 기록 (learner/review.answer 처럼: bank_quiz_id 없이 문제 내용만 남는다)."""
    w.conn.execute(
        """INSERT INTO concept_answers (user_id, node_id, source, quiz_kind, guess_p, quiz, answer, is_correct)
           VALUES (%s::uuid, %s, 'review', %s, 0.33, %s::jsonb, '0', true)""",
        (user or w.user, w.ids[key.concept[:-len(w.tag)]], key.kind, json.dumps(content, ensure_ascii=False)))


def test_review_key_is_the_tutor_key(conn):
    """복습과 튜터가 같은 열쇠를 쓴다: 한쪽이 만든 문제를 다른 쪽이 꺼낸다."""
    w = World(conn)
    s = w.session(w.card2)
    assert bank.key_for(s, w.n("가"), "용어 뜻") == review_key(w)
    # 헷갈리는 쌍도 같은 글(두 개념 설명)을 쓴다 (#385)
    state.update(conn, w.user, w.n("가"), True, 0.25, now=datetime.now(timezone.utc) - timedelta(days=10))
    plan = review.prepare(conn, w.user, w.ids["가"])
    pair = bank.key_for(s, w.n("가"), "헷갈리는 쌍")
    assert plan["kind"] == "헷갈리는 쌍" and (pair.desc, list(pair.pair)) == (plan["desc"], plan["pair"])


def test_fill_plan_includes_review_concepts(conn):
    """카드에 없는 개념도 누군가 복습할 개념이면 채운다. 쌍은 이웃마다, 이미 있는 만큼은 뺀다 (#385)."""
    w = World(conn)
    conn.execute("INSERT INTO concept_confusable (node_id, other_id, sim) VALUES (%s, %s, 0.7), (%s, %s, 0.9)",
                 (w.ids["다"], w.ids["라"], w.ids["다"], w.ids["가"]))

    def mine(todo):
        return {(k.kind, k.pair and k.pair[1]): n for k, n in todo if k.concept == w.n("다")}

    assert mine(bank.plan_all(conn, [w.card1, w.card2])) == {}          # 다 는 카드의 목표도 선수도 아니다
    state.update(conn, w.user, w.n("다"), True, 0.25)
    w.put(bank.Key(w.n("다"), "용어 뜻", "다 설명"), "하나")
    want = {("용어 뜻", None): 2, ("틀린 설명", None): 3, ("O/X", None): 3,
            ("헷갈리는 쌍", w.n("가")): 3, ("헷갈리는 쌍", w.n("라")): 3}
    assert mine(bank.plan_all(conn, [w.card1, w.card2])) == want
    state.update(conn, w.user, w.n("가"), True, 0.25)                   # 카드에도 있고 복습도 하는 개념은 한 번만
    keys = [k for k, _ in bank.plan_all(conn, [w.card2])]
    assert len(keys) == len(set(keys))


def test_review_takes_from_the_bank_without_llm(conn, monkeypatch):
    """은행에 안 푼 문제가 있으면 LLM 을 부르지 않고 꺼낸다 (튜터 세션 없이)."""
    w = World(conn)
    gen = FakeGenerate(monkeypatch)
    key = review_key(w)
    a, b = w.put(key, "하나"), w.put(key, "둘")
    q = maker_of(w, spawn=lambda fn: None).take(key, w.user)
    assert gen.calls == [] and q.extra["bank_id"] in (a, b)


def test_take_without_make_only_uses_the_bank(conn, monkeypatch):
    """make=False: 안 푼 문제가 있으면 꺼내고, 없으면 만들지 않고 None (복습 대체 문제, #375)."""
    w = World(conn)
    gen = FakeGenerate(monkeypatch)
    key = review_key(w)
    spawned = []
    maker = maker_of(w, spawn=spawned.append)
    assert maker.take(key, w.user, make=False) is None
    a = w.put(key, "하나")
    assert maker.take(key, w.user, make=False).extra["bank_id"] == a   # 마지막 안 푼 문제여도
    assert gen.calls == [] and spawned == []                            # 뒤에서 채우기도 하지 않는다 (#376 리뷰)
    maker.take(key, w.user)
    assert len(spawned) == 1                                            # 기본(make=True)은 그대로 채운다


def test_review_skips_what_the_user_already_solved_in_review(conn, monkeypatch):
    """복습 기록에는 은행 번호가 없지만, 문제 글이 같으면 푼 것으로 보고 다시 내지 않는다."""
    w = World(conn)
    gen = FakeGenerate(monkeypatch)
    key = review_key(w)
    a, b = w.put(key, "하나"), w.put(key, "둘")
    solved = conn.execute("SELECT content FROM quiz_bank WHERE id = %s", (a,)).fetchone()[0]
    answer_in_review(w, key, {**solved, "options": list(reversed(solved["options"]))})   # 섞인 순서로 풀었다
    for seed in range(6):
        assert maker_of(w, seed, spawn=lambda fn: None).take(key, w.user).extra["bank_id"] == b
    assert gen.calls == []


def test_review_makes_new_when_all_solved_and_shares_it(conn, monkeypatch):
    """안 푼 문제가 없으면 만들고 은행에 넣는다. 그 문제를 다른 사용자의 튜터가 꺼낸다."""
    w = World(conn)
    gen = FakeGenerate(monkeypatch)
    key = review_key(w)
    a = w.put(key, "하나")
    answer_in_review(w, key, conn.execute("SELECT content FROM quiz_bank WHERE id = %s", (a,)).fetchone()[0])
    q = maker_of(w, spawn=lambda fn: None).take(key, w.user)
    assert len(gen.calls) == 1 and "하나" in " ".join(gen.avoids[0])   # 푼 문제를 피해서 만든다
    new_id = q.extra["bank_id"]
    assert new_id != a and conn.execute("SELECT quiz_kind FROM quiz_bank WHERE id = %s", (new_id,)).fetchone()[0] == "용어 뜻"
    other = str(uuid.uuid4())
    conn.execute("INSERT INTO users (id) VALUES (%s::uuid)", (other,))
    s = w.session(w.card2, user=other, maker=maker_of(w, spawn=lambda fn: None))
    got = {s.quiz_maker(s, w.n("가"), "용어 뜻").extra["bank_id"] for _ in range(8)}
    assert new_id in got and len(gen.calls) == 1
