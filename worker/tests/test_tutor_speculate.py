"""튜터 미리 돌리기 (#340, tutor/speculate.py): 가정으로 돌린 결과가 그 자리에서 부른 결과와 같은지, 기록을 안 하는지,
못 쓰는 경우에 전처럼 돌아가는지. 모델은 "마지막 메시지를 보고 답하는" 가짜라서 실제와 가정이 같은 조건에서 같은 답을 받는다."""
import json
import random
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import judge_api
from tests.test_tutor_agent import CMAP, TARGETS, fake_quiz, tool_use
from tutor import agent as ag
from tutor import api as tapi
from tutor import bank
from tutor import speculate as sp
from tutor.mastery import FakeMastery
from tutor.quiz import Quiz

USER = str(uuid.uuid4())
REAL_ALLOWED = sp.allowed   # 아래 setup 이 늘 된다로 바꿔 두기 전의 진짜 함수


def inline(fn):
    """가정을 스레드 없이 바로 돌린다 (돌려주는 스레드는 없다)."""
    fn()


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(ag, "MUST_ASK_REFUSALS", 0)   # 가짜 모델이 선수 개념부터 묻는다 (검사는 test_tutor_agent 에서 본다)
    monkeypatch.setattr(ag, "GO_MAIN_REFUSALS", 0)
    monkeypatch.setenv("TUTOR_SPECULATE", "1")
    monkeypatch.setattr(sp, "allowed", lambda: True)
    fake_quiz(monkeypatch)


@pytest.fixture
def model(monkeypatch):
    """마지막 메시지에 따라 답하는 가짜 모델. 맞히면 다음 퀴즈, 틀리면 설명 → 다른 종류 퀴즈, 퀴즈 3개 뒤에는 끝낸다."""
    calls = []

    def create(module, **kw):
        calls.append({"note": kw["note"], "messages": list(kw["messages"])})
        last = kw["messages"][-1]["content"]
        asked = sum(b["type"] == "tool_use" and b["name"] == "ask_quiz"
                    for m in kw["messages"] if m["role"] == "assistant" for b in m["content"])
        if isinstance(last, str):                       # 시작
            block = tool_use("ask_quiz", concept="순이익", kind="용어 뜻")
        elif last[0]["content"] == "설명을 보여 줬어요.":
            block = tool_use("ask_quiz", concept="순이익", kind="O/X")
        else:
            result = json.loads(last[0]["content"])
            if asked >= 3:
                block = tool_use("go_main")
            elif result["correct"]:
                block = tool_use("ask_quiz", concept="유통 주식 수", kind="틀린 설명" if result["confidence"] == 2 else "용어 뜻")
            else:
                block = tool_use("explain", concept="순이익", definition="번 돈에서 비용을 뺀 거예요.", detail="d", example="e")
        return SimpleNamespace(stop_reason="tool_use", content=[block])

    monkeypatch.setattr(ag, "create", create)
    return calls


def new():
    return ag.Session("u1", CMAP, TARGETS, FakeMastery({"u1": {}}), card="자사주 소각 카드")


def clean(log):
    return [{k: v for k, v in x.items() if k != "spec"} for x in log]


@pytest.mark.parametrize("response, confidence", [(0, 2), (0, 1), (1, 2), (1, 1)])
def test_adopted_result_equals_live_result(model, response, confidence):
    live = ag.start(new())
    ag.answer(live, response, confidence)

    s = ag.start(new())
    spec = sp.start(s, spawn=inline)
    assert sorted(c["note"].split("spec=")[1] for c in model if "spec=" in c["note"]) == \
        sorted(["O1", "O2", "X1", "X1", "X2", "X2"])   # 틀린 가정은 설명 → 퀴즈로 두 번 부른다
    before = len(model)
    ag.grade(s, response, confidence)
    assert spec.take(s) is True
    assert len(model) == before                      # 실제 답 뒤에는 모델을 부르지 않았다
    assert s.status == live.status == "waiting"
    assert s.events == live.events and s.messages == live.messages
    assert clean(s.log) == live.log and all(x["spec"] for x in s.log[1:])
    assert (s.calls, s.quizzes, s.pending[1].concept) == (live.calls, live.quizzes, live.pending[1].concept)
    assert s.hold is None and s.cancel is None and s.spec == ""   # 복사본 전용 값은 실제 세션에 넘어오지 않는다


def test_speculation_writes_nothing(model):
    s = ag.start(new())
    events, messages, log = list(s.events), list(s.messages), [dict(x) for x in s.log]
    sp.start(s, spawn=inline)
    assert s.mastery.p == {"u1": {}}                 # 알 확률을 고치지 않았다
    assert (s.events, s.messages, s.log) == (events, messages, log) and s.status == "waiting" and s.pending


def test_next_round_and_done_are_adopted(model):
    s = ag.start(new())
    for _ in range(2):
        spec = sp.start(s, spawn=inline)
        ag.grade(s, 0, 2)
        assert spec.take(s) is True and s.status == "waiting"
    spec = sp.start(s, spawn=inline)                 # 퀴즈 3개 뒤: 가짜 모델이 끝낸다
    ag.grade(s, 0, 2)
    assert spec.take(s) is True
    assert s.status == "done" and s.finished_by == "go_main" and s.events[-1] == {"type": "done", "by": "go_main"}


def test_unusable_cases_fall_back(model):
    s = ag.start(new())
    spec = sp.start(s, spawn=inline)
    ag.grade(s, 0, None)                             # 확신 없이 온 답: 그런 가정은 없다
    n = len(s.messages)
    assert spec.take(s) is False and s.status == "running" and len(s.messages) == n
    ag.resume(s)                                     # 전처럼 그 자리에서 부른다
    assert s.status == "waiting"

    s = ag.start(new())
    spec = sp.start(s, spawn=inline)
    spec.branches[(True, 2)].answer_msg = {"role": "user", "content": "다른 내용"}   # 가정이 실제와 달랐다
    ag.grade(s, 0, 2)
    assert spec.take(s) is False and s.status == "running"


def test_failed_branch_is_not_used(monkeypatch):
    def boom(module, **kw):
        if "spec=" in kw["note"]:
            raise RuntimeError("모델 오류")
        return SimpleNamespace(stop_reason="tool_use", content=[tool_use("ask_quiz", concept="순이익", kind="용어 뜻")])

    monkeypatch.setattr(ag, "create", boom)
    s = ag.start(new())
    spec = sp.start(s, spawn=inline)
    ag.grade(s, 0, 2)
    assert spec.take(s) is False and s.status == "running"   # 실제 세션은 멀쩡하다


def test_cancelled_branches_stop_before_calling(model):
    s = ag.start(new())
    waiting = []
    spec = sp.start(s, spawn=waiting.append)         # 아직 돌리지 않는다
    spec.cancel(keep=spec.branches[(True, 2)])
    before = len(model)
    for fn in waiting:
        fn()
    assert len(model) == before + 1                  # 남긴 가정 하나만 불렀다
    assert [b.ok for b in spec.branches.values()] == [True, False, False, False]


def test_not_started_when_off_last_quiz_or_no_budget(model, monkeypatch):
    s = ag.start(new())
    monkeypatch.setenv("TUTOR_SPECULATE", "0")
    assert sp.start(s, spawn=inline) is None
    monkeypatch.setenv("TUTOR_SPECULATE", "1")
    monkeypatch.setattr(sp, "allowed", lambda: False)
    assert sp.start(s, spawn=inline) is None
    monkeypatch.setattr(sp, "allowed", lambda: True)
    s.max_quizzes = 1                                # 마지막 퀴즈: 답 뒤에 모델을 부르지 않으니 미리 돌릴 것이 없다
    assert sp.start(s, spawn=inline) is None
    assert len(model) == 1


def test_budget_share(monkeypatch):
    import generate.llm_client as lc

    monkeypatch.setattr(sp.config, "LLM_MONTHLY_LIMIT_USD", 10.0)
    monkeypatch.setattr(lc, "month_spent", lambda: 7.9)
    assert REAL_ALLOWED() is True
    monkeypatch.setattr(lc, "month_spent", lambda: 8.0)   # 한도의 80% 에 닿으면 멈춘다
    assert REAL_ALLOWED() is False


def test_bank_skips_the_quiz_being_answered(monkeypatch):
    """지금 풀고 있는 문제는 답이 기록되기 전이라 은행에서 "안 푼 문제"로 보인다. 가정 속에서 다시 꺼내면 안 된다."""
    content = {"question": "순이익이란?", "options": ["a", "b", "c"]}
    other = {"question": "순이익은 무엇을 뺀 것?", "options": ["a", "b", "c"]}
    rows = [(7, content, 0, "해설", 1 / 3), (8, other, 0, "해설", 1 / 3)]
    monkeypatch.setattr(bank, "unseen", lambda conn, user, key: list(rows))

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    maker = bank.BankQuizMaker(Conn, rng=random.Random(0), spawn=lambda fn: None, allowed=lambda: False)
    s = new()
    held = Quiz("용어 뜻", "순이익", content, 0, "해설", 1 / 3, extra={"bank_id": 7})
    s.hold = held
    assert {maker(s, "순이익", "용어 뜻").extra["bank_id"] for _ in range(10)} == {8}
    s.hold = None                                    # 실제 세션: 둘 다 나올 수 있다
    assert {maker(s, "순이익", "용어 뜻").extra["bank_id"] for _ in range(20)} == {7, 8}


# --- API ---

@pytest.fixture
def client(monkeypatch):
    tapi.SESSIONS.clear()
    monkeypatch.setattr(tapi, "new_session", lambda user_id, card_id: ag.Session(
        user_id, CMAP, TARGETS, FakeMastery(), card="자사주 소각 카드", card_id=card_id))
    monkeypatch.setattr(sp, "_thread", inline)
    return TestClient(judge_api.app)


def test_api_answer_returns_next_quiz_at_once(client, model):
    r = client.post("/tutor/start", json={"user_id": USER, "card_id": 17}).json()
    sid = r["session_id"]
    assert r["status"] == "waiting" and len(model) == 1          # 시작만으로는 미리 돌리지 않는다 (미리 시작해 둔 세션)
    client.get(f"/tutor/{sid}", params={"user_id": USER})        # 화면이 세션을 열었다 → 첫 퀴즈의 미리 돌리기
    assert len(model) == 1 + 6
    client.get(f"/tutor/{sid}", params={"user_id": USER})        # 또 불러도 다시 하지 않는다
    assert len(model) == 7

    r = client.post(f"/tutor/{sid}/answer", json={"user_id": USER, "answer": 1, "confidence": 2}).json()
    # 틀림·확실해요 가정이 끝나 있었다: 채점 + 설명 + 다음 퀴즈가 한 응답에 온다 (화면이 기다리지 않는다)
    assert r["status"] == "waiting" and [e["type"] for e in r["events"]] == ["graded", "explain", "quiz"]
    assert r["events"][0]["correct"] is False and r["quizzes"] == 2
    assert len(model) == 7 + 6                                   # 다음 퀴즈의 미리 돌리기가 바로 시작됐다

    r = client.post(f"/tutor/{sid}/answer", json={"user_id": USER, "answer": 0, "confidence": 1}).json()
    assert r["status"] == "waiting" and [e["type"] for e in r["events"]] == ["graded", "quiz"] and r["quizzes"] == 3
    r = client.post(f"/tutor/{sid}/answer", json={"user_id": USER, "answer": 0, "confidence": 2}).json()
    assert r["status"] == "done" and [e["type"] for e in r["events"]] == ["graded", "done"]
    got = client.get(f"/tutor/{sid}", params={"user_id": USER}).json()
    assert [e["type"] for e in got["events"]] == ["quiz", "graded", "explain", "quiz", "graded", "quiz", "graded", "done"]


def test_api_without_confidence_goes_live(client, model):
    r = client.post("/tutor/start", json={"user_id": USER, "card_id": 17}).json()
    sid = r["session_id"]
    client.get(f"/tutor/{sid}", params={"user_id": USER})
    r = client.post(f"/tutor/{sid}/answer", json={"user_id": USER, "answer": 0}).json()
    assert r["status"] == "running" and [e["type"] for e in r["events"]] == ["graded"]   # 전처럼: 채점만 먼저
    e = tapi.SESSIONS[sid]
    assert e.lock.acquire(timeout=5)
    e.lock.release()
    got = client.get(f"/tutor/{sid}", params={"user_id": USER}).json()
    assert got["status"] == "waiting" and got["quizzes"] == 2


def test_api_off_by_default(client, model, monkeypatch):
    monkeypatch.delenv("TUTOR_SPECULATE")
    r = client.post("/tutor/start", json={"user_id": USER, "card_id": 17}).json()
    client.get(f"/tutor/{r['session_id']}", params={"user_id": USER})
    assert len(model) == 1 and tapi.SESSIONS[r["session_id"]].spec is None


# --- 진짜 BKT (DB) ---

@pytest.fixture
def conn():
    try:
        import psycopg

        from config import DATABASE_URL
        c = psycopg.connect(DATABASE_URL, connect_timeout=3)
        c.execute("SELECT p_know FROM user_concept_state LIMIT 0")
    except Exception as e:  # DB 없음, 009 미적용
        pytest.skip(f"009 가 적용된 DB 가 필요해요: {e}")
    c.rollback()
    try:
        yield c
    finally:
        c.rollback()
        c.close()


def test_preview_equals_what_gets_recorded(conn):
    """preview 가 돌려준 값이, 같은 답을 실제로 기록한 뒤의 값(answer 가 돌려주는 알 확률, get_mastery 로 읽은 값)과 같아야
    가정의 결과 메시지가 실제와 글자까지 같아진다. p_know 는 REAL 이라 저장하면 깎이는 것까지 맞는지 본다."""
    from learner import state
    from tutor.mastery import DbMastery

    label = f"미리{uuid.uuid4().hex[:8]}"
    conn.execute("INSERT INTO concept_nodes (label) VALUES (%s)", (label,))
    user = str(uuid.uuid4())
    conn.execute("INSERT INTO users (id) VALUES (%s::uuid)", (user,))
    m = DbMastery(conn, commit=False)
    answers = [(False, 1 / 3), (True, 1 / 3), (True, 1 / 2), (False, 1 / 24), (True, 1 / 4), (True, 1 / 6), (True, 1 / 3)]
    for correct, guess in answers:
        q = Quiz("용어 뜻", label, {"question": "?", "options": ["a", "b", "c"]}, 0, "해설", guess)
        p, after = m.preview(user, q, correct, 2)
        assert state.get_mastery(conn, user)[label] != after[label]          # 아직 기록하지 않았다
        real = state.update(conn, user, label, correct, guess, 2, kind="용어 뜻")
        assert p == real and after == state.get_mastery(conn, user)
