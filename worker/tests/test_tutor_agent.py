"""튜터 에이전트 반복: 도구 실행, 퀴즈에서 멈추고 답으로 이어가기, 상한. 모델 응답은 미리 정한 가짜다."""
import json
from types import SimpleNamespace

import pytest

from tutor import agent as ag
from tutor import quiz as qz
from tutor.mastery import FakeMastery
from tutor.quiz import Quiz

# 순이익 → 주당순이익 ← 유통 주식 수 → 자사주 소각
CMAP = ag.ConceptMap(
    ["순이익", "유통 주식 수", "주당순이익", "자사주 소각", "환율"],
    {"순이익": "회사가 번 돈", "주당순이익": "순이익 ÷ 주식 수"},
    [("순이익", "주당순이익", 4), ("유통 주식 수", "주당순이익", 3), ("유통 주식 수", "자사주 소각", 4)],
    {"주당순이익": ["주당순자산"]},
)
TARGETS = ["주당순이익", "자사주 소각"]


@pytest.fixture(autouse=True)
def no_must_ask(monkeypatch):
    """물어야 할 목표 검사(#289)를 끈다. 이 파일의 다른 테스트는 가짜 모델이 선수 개념부터 묻는 대본이라서.
    검사를 보는 테스트는 MUST_ASK_REFUSALS 를 다시 켠다"""
    monkeypatch.setattr(ag, "MUST_ASK_REFUSALS", 0)


def tool_use(name, **inp):
    inp = {"reason": f"{name} 이유", **inp}
    d = {"type": "tool_use", "id": f"tu_{name}_{len(inp)}", "name": name, "input": inp}
    return SimpleNamespace(**d, to_dict=lambda d=d: d)


def text(t):
    d = {"type": "text", "text": t}
    return SimpleNamespace(**d, to_dict=lambda d=d: d)


def script(monkeypatch, *responses):
    """모델 응답을 순서대로 돌려주는 가짜 create. (stop_reason, [블록]) 목록."""
    queue, calls = list(responses), []

    def create(module, **kw):
        calls.append({"module": module, **kw, "messages": list(kw["messages"])})
        stop, blocks = queue.pop(0)
        return SimpleNamespace(stop_reason=stop, content=blocks)

    monkeypatch.setattr(ag, "create", create)
    return calls


def fake_quiz(monkeypatch):
    def make(s, concept, kind):
        if kind == "사례 분류":
            raise qz.QuizError("만들기 실패")
        return qz.Quiz(kind, concept, {"question": "?", "options": ["a", "b", "c"]}, 0, "해설", 1 / 3)
    monkeypatch.setattr(ag, "make_quiz", make)


@pytest.fixture
def no_guard(monkeypatch):
    """끝내기 검사(#254)를 끈다. 다른 것을 보는 테스트가 목표를 남긴 채 go_main 한 번으로 끝나게"""
    monkeypatch.setattr(ag, "GO_MAIN_REFUSALS", 0)


def session(p=None):
    return ag.Session("u1", CMAP, TARGETS, FakeMastery({"u1": p or {}}), card="자사주 소각 카드")


def test_concept_map_from_build_and_ancestors():
    result = {"nodes": [{"id": "c001", "label": "A", "desc": "a"}, {"id": "c002", "label": "B", "desc": "b"}],
              "prereqs": [{"pre_id": "c001", "post_id": "c002", "votes": 4, "total": 4},
                          {"pre_id": "c002", "post_id": "c001", "votes": 3, "total": 4}]}  # 순환: 표 3 쪽을 뺀다
    m = ag.ConceptMap.from_build(result)
    assert m.labels == ["A", "B"] and m.edges == [("A", "B", 4)] and m.desc["B"] == "b"
    assert CMAP.ancestors(["주당순이익"]) == ["순이익", "유통 주식 수", "주당순이익"]
    assert CMAP.ancestors(TARGETS) == ["순이익", "유통 주식 수", "주당순이익", "자사주 소각"]  # 환율은 빠진다


def test_ready_tool_by_hand():
    out = ag.tool_ready(session({"순이익": 0.97}))
    # 순이익만 앎 → 유통 주식 수만 준비됨. 두 목표 모두 유통 주식 수를 몰라서 아직
    assert out["ready"] == [{"concept": "유통 주식 수", "p_know": 0.0, "confusable": []}]
    assert out["targets"] == [
        {"concept": "주당순이익", "p_know": 0.0, "state": "선수 개념 모름", "missing": ["유통 주식 수"], "asked": False},
        {"concept": "자사주 소각", "p_know": 0.0, "state": "선수 개념 모름", "missing": ["유통 주식 수"], "asked": False},
    ]
    out = ag.tool_ready(session({"순이익": 0.97, "유통 주식 수": 0.97, "주당순이익": 0.96}))
    assert [t["state"] for t in out["targets"]] == ["앎", "준비됨"]
    assert [r["concept"] for r in out["ready"]] == ["자사주 소각"]


def test_flow_pauses_on_quiz_and_resumes(monkeypatch, no_guard):
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ready_concepts")]),
                   ("tool_use", [tool_use("ask_quiz", concept="유통 주식 수", kind="용어 뜻")]),
                   ("tool_use", [tool_use("explain", concept="유통 주식 수", definition="시장에 도는 주식 수예요.",
                                                  detail="회사가 가진 자사주는 빼요.", example="")]),
                   ("tool_use", [tool_use("go_main")]))
    s = ag.start(session({"순이익": 0.97}))
    assert s.status == "waiting" and s.quizzes == 1 and len(calls) == 2
    assert s.events[-1]["type"] == "quiz" and s.events[-1]["guess_p"] == pytest.approx(0.333)
    assert "key" not in s.events[-1] and 0 not in s.events[-1]["content"].values()   # 정답은 화면에 안 나간다

    s = ag.answer(s, 1, "확신해요")   # 확신했는데 틀림
    assert s.status == "done" and s.finished_by == "go_main" and len(calls) == 4
    assert s.mastery.get_mastery("u1")["유통 주식 수"] == 0.0
    assert [e["tool"] for e in s.log] == ["ready_concepts", "ask_quiz", "explain", "go_main"]
    assert s.log[1]["reason"] == "ask_quiz 이유" and s.log[1]["result"] == {"correct": False, "confidence": "확신해요"}
    assert [e["type"] for e in s.events] == ["quiz", "graded", "explain", "done"]
    assert s.events[2] == {"type": "explain", "concept": "유통 주식 수", "definition": "시장에 도는 주식 수예요.",
                           "detail": "회사가 가진 자사주는 빼요.", "example": ""}   # reason 은 빠지고 칸이 따로 간다
    # 답이 tool_result 로 넘어가고, 모델 설정이 맞다
    last_user = calls[2]["messages"][-1]["content"][0]
    assert last_user["tool_use_id"] == "tu_ask_quiz_3" and '"correct": false' in last_user["content"]
    assert calls[0]["model"] == "claude-opus-5-5" and calls[0]["output_config"] == {"effort": "low"}
    assert calls[0]["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert calls[0]["cache_control"] == {"type": "ephemeral"}
    assert calls[0]["system"] == calls[3]["system"] and calls[0]["tools"] == calls[3]["tools"]  # 캐시 앞부분이 그대로


def test_quiz_error_goes_back_to_agent(monkeypatch, no_guard):
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="사례 분류")]),
                   ("tool_use", [tool_use("go_main")]))
    s = ag.start(session())
    res = calls[1]["messages"][-1]["content"][0]
    assert res["is_error"] and res["content"] == "만들기 실패" and s.finished_by == "go_main" and s.quizzes == 0


@pytest.mark.parametrize("field", ["definition", "detail", "example"])
def test_explain_banned_is_rejected(monkeypatch, no_guard, field):
    args = {"definition": "번 돈에서 비용을 뺀 거예요.", "detail": "d", "example": "e"} | {field: "지금 매수 추천"}
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("explain", concept="순이익", **args)]),
                   ("tool_use", [tool_use("go_main")]))
    s = ag.start(session())
    assert calls[1]["messages"][-1]["content"][0]["is_error"]
    assert not any(e["type"] == "explain" for e in s.events)


def test_limits(monkeypatch):
    fake_quiz(monkeypatch)
    script(monkeypatch,
           ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="O/X")]),
           ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="O/X")]))
    one = session()
    one.max_quizzes = 1                      # 상한은 세션마다 (1-5 평가의 6 / 10 비교, #238)
    s = ag.start(one)
    assert '"max_quizzes": 1' in s.messages[0]["content"]
    s = ag.answer(s, 0, "확신해요")
    assert s.finished_by == "quiz_limit" and s.quizzes == 1

    monkeypatch.setattr(ag, "MAX_CALLS", 2)
    script(monkeypatch, *[("tool_use", [tool_use("ready_concepts")])] * 2)
    assert ag.start(session()).finished_by == "call_limit"


def test_go_main_refused_while_targets_left(monkeypatch):
    """#254: 목표가 기준 미만이고 퀴즈가 남았으면 go_main 을 거절하고 지금 상태를 돌려준다. GO_MAIN_REFUSALS 번 뒤엔 받는다"""
    calls = script(monkeypatch, *[("tool_use", [tool_use("go_main")])] * 3)
    s = ag.start(session({"주당순이익": 0.97}))          # 자사주 소각만 남음, 퀴즈 0/6
    assert s.finished_by == "go_main" and s.go_main_refused == 2 and len(calls) == 3
    res = calls[1]["messages"][-1]["content"][0]
    # 주당순이익은 알지만 아직 안 물어서 같이 남는다 (A안)
    assert res["is_error"] and "안 물은 목표: 주당순이익, 자사주 소각." in res["content"]
    assert "남은 퀴즈 6개" in res["content"] and '"targets"' in res["content"]
    assert [e.get("refused", False) for e in s.log] == [True, True, False]

    # 목표를 다 알아도 이 세션에서 안 물었으면 거절한다 (A안: 아는 목표도 한 번은 묻는다)
    calls = script(monkeypatch, *[("tool_use", [tool_use("go_main")])] * 3)
    s = ag.start(session({"주당순이익": 0.97, "자사주 소각": 0.95}))
    assert s.go_main_refused == 2 and "안 물은 목표: 주당순이익, 자사주 소각" in calls[1]["messages"][-1]["content"][0]["content"]

    script(monkeypatch, ("tool_use", [tool_use("go_main")]))   # 다 알고 다 물었으면 바로 끝
    s = session({"주당순이익": 0.97, "자사주 소각": 0.95})
    s.events = [{"type": "quiz", "concept": c} for c in TARGETS]
    s.quizzes = 2
    s = ag.start(s)
    assert s.finished_by == "go_main" and s.go_main_refused == 0


def test_ends_without_model_when_no_quizzes_left(monkeypatch):
    """마지막 퀴즈를 채점하면 모델을 다시 부르지 않고 끝낸다 (마지막 문제 뒤 3~5초 기다림을 없앤다)."""
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="용어 뜻")]),
                   ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="O/X")]))
    one = session()
    one.max_quizzes = 2
    s = ag.answer(ag.start(one), 0, "확신해요")          # 아직 하나 남았다: 모델이 다음을 고른다
    assert s.status == "waiting" and len(calls) == 2
    s = ag.answer(s, 0, "확신해요")                      # 퀴즈를 다 썼다: 목표가 남아도 모델을 부르지 않고 끝
    assert s.status == "done" and s.finished_by == "quiz_limit" and len(calls) == 2
    assert [e["type"] for e in s.events][-2:] == ["graded", "done"] and s.events[-1] == {"type": "done", "by": "quiz_limit"}


def test_rules_ask_for_short_text():
    """설명·이유를 짧게 쓰게 한다 (모델은 쓰는 글자 수만큼 오래 걸린다)."""
    text = ag.system()
    assert "40자 안쪽" in text and "50자 안쪽" in text and "explain 은 한 번만" in text


def test_text_only_is_nudged_once(monkeypatch):
    calls = script(monkeypatch, ("end_turn", [text("음..")]), ("end_turn", [text("음..")]))
    s = ag.start(session())
    assert s.finished_by == "no_tool" and calls[1]["messages"][-1]["content"] == "도구 하나를 골라 주세요."
    script(monkeypatch, ("refusal", []))
    assert ag.start(session()).status == "error"


def test_answer_without_pending_raises():
    with pytest.raises(RuntimeError):
        ag.answer(session(), 0, "확신해요")


def test_confusable_pair_needs_neighbor():
    with pytest.raises(qz.QuizError, match="이웃이 없어요"):
        ag.make_quiz(session(), "순이익", "헷갈리는 쌍")


# --- #204 리뷰 반영 ---

def test_unexpected_error_ends_session_and_reraises(monkeypatch):
    def boom(module, **kw):
        raise RuntimeError("API 오류")
    monkeypatch.setattr(ag, "create", boom)
    s = session()
    with pytest.raises(RuntimeError, match="API 오류"):
        ag.start(s)
    assert s.status == "error" and s.finished_by == "stop:RuntimeError"
    assert s.events[-1] == {"type": "done", "by": "stop:RuntimeError"}


def test_error_while_making_quiz_also_ends_session(monkeypatch):
    def make(s, concept, kind):
        raise RuntimeError("월 한도")   # QuizError 가 아닌 오류 (BudgetExceeded 같은)
    monkeypatch.setattr(ag, "make_quiz", make)
    script(monkeypatch, ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="O/X")]))
    s = session()
    with pytest.raises(RuntimeError):
        ag.start(s)
    assert s.status == "error" and s.pending is None


def test_demo_wrong_answer_is_never_the_key():
    from tutor.demo import wrong_answer
    for key in ([0, 1, 1, 0], [1, 0, 0, 1], [0, 1, 0, 1], [0, 0, 1, 1]):   # 사례 분류 (뒤집어도 같은 것 포함)
        q = qz.Quiz("사례 분류", "c", {"baskets": ["a", "b"], "cases": list("abcd")}, key, "", 1 / 16)
        assert not qz.grade(q, wrong_answer(q))
    chips = qz.Quiz("칩 빈칸", "c", {"sentence": "___ ___", "chips": list("abcd")}, [2, 3], "", 1 / 12)
    assert not qz.grade(chips, wrong_answer(chips))
    choice = qz.Quiz("용어 뜻", "c", {"question": "?", "options": ["a", "b", "c"]}, 2, "", 1 / 3)
    assert not qz.grade(choice, wrong_answer(choice))


def test_measure_counts_multiple_tools_as_miss():
    from scripts.measure_tutor_latency import choice_key
    one = tool_use("ask_quiz", concept="순이익", kind="틀린 설명")
    two = [one, tool_use("explain", concept="순이익", definition="t", detail="t", example="t")]
    assert choice_key([one]) == "ask_quiz:틀린 설명"
    assert choice_key(two) == "(도구 2개)" and choice_key([]) == "(도구 없음)"


def test_quiz_maker_replaces_generation(monkeypatch):
    # 1-5 평가의 퀴즈 은행: quiz_maker 를 주면 Haiku 출제(make_quiz) 대신 그걸 쓴다 (#238)
    monkeypatch.setattr(ag, "make_quiz", lambda *a: pytest.fail("make_quiz 를 부르면 안 된다"))
    script(monkeypatch, ("tool_use", [tool_use("ask_quiz", concept="순이익", kind="용어 뜻")]))
    got = []
    s = session()
    s.quiz_maker = lambda s_, c, k: got.append((c, k)) or Quiz("용어 뜻", c, {"question": "q", "options": ["a", "b", "c"]},
                                                              0, "e", 1 / 3)
    s = ag.start(s)
    assert got == [("순이익", "용어 뜻")] and s.status == "waiting"


def test_start_and_answer_carry_current_state(monkeypatch, no_guard):
    # #281: 처음 메시지와 퀴즈 답 결과에 ready_concepts 와 같은 상태를 넣어 상태 확인 호출을 줄인다
    import json
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="유통 주식 수", kind="용어 뜻")]),
                   ("tool_use", [tool_use("go_main")]))
    s = session({"순이익": 0.97})
    before = json.dumps(ag.tool_ready(s), ensure_ascii=False)   # 퀴즈 전 상태 (must_ask 는 퀴즈 수에 따라 바뀐다, #289)
    s = ag.start(s)
    first = calls[0]["messages"][0]["content"]
    assert "<state>" in first and before in first
    s = ag.answer(s, 0, "확신해요")
    res = json.loads(calls[1]["messages"][-1]["content"][0]["content"])
    assert res["correct"] is True and res["state"] == ag.tool_ready(s)   # 답 반영 뒤 상태
    assert res["state"]["targets"][0]["concept"] == "주당순이익"


def test_state_carries_quizzes_left(monkeypatch):
    # 상한까지 남은 퀴즈 수를 상태에 넣는다: 튜터가 대화를 보고 세다가 틀려, 퀴즈가 남았는데 끝내려다 거절당했다
    import json
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="주당순이익", kind="용어 뜻")]),
                   ("tool_use", [tool_use("go_main")]),          # 목표와 퀴즈가 남았다: 거절된다
                   ("tool_use", [tool_use("ask_quiz", concept="주당순이익", kind="O/X")]))
    s = session()
    s.max_quizzes = 3
    assert ag.tool_ready(s)["quizzes_left"] == 3
    s = ag.start(s)
    assert '"quizzes_left": 3' in calls[0]["messages"][0]["content"]          # 처음 상태
    s = ag.answer(s, 1, "확신해요")
    answered = json.loads(calls[1]["messages"][-1]["content"][0]["content"])
    assert answered["state"]["quizzes_left"] == 2                              # 답 결과의 상태
    refused = calls[2]["messages"][-1]["content"][0]["content"]
    assert "남은 퀴즈 2개" in refused and '"quizzes_left": 2' in refused        # 끝내기 거절 글의 상태
    assert s.status == "waiting" and ag.tool_ready(s)["quizzes_left"] == 1
    assert "quizzes_left" in ag.SYSTEM


# --- 물어야 할 목표 (#289) ---

@pytest.fixture
def must(monkeypatch):
    monkeypatch.setattr(ag, "MUST_ASK_REFUSALS", 2)


def test_first_question_is_lowest_target_then_card_order():
    assert ag.must_ask(session()) == "주당순이익"                                  # 둘 다 0 → 카드 순서
    assert ag.must_ask(session({"주당순이익": 0.5, "자사주 소각": 0.3})) == "자사주 소각"   # 낮은 쪽
    assert ag.must_ask(session({"주당순이익": 0.252, "자사주 소각": 0.248})) == "주당순이익"  # 보이는 값(0.25)이 같으면 카드 순서
    assert ag.must_ask(session({"주당순이익": 0.96})) == "자사주 소각"               # 이미 아는 목표는 빼고
    assert ag.must_ask(session({"주당순이익": 0.96, "자사주 소각": 0.95})) == "자사주 소각"  # 다 알아도 한 번은 묻는다 (낮은 쪽)
    s = session()
    s.order = "prereq_first"
    assert ag.must_ask(s) is None                                                  # 예전 규칙(1-5 비교용)에는 안 씀
    assert ag.tool_ready(session())["must_ask"] == "주당순이익"
    assert ag.order_label("target_first") != "target_first" and ag.order_label("prereq_first") == "prereq_first"


def test_other_concept_is_refused_then_accepted(monkeypatch, must, no_guard):
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="유통 주식 수", kind="용어 뜻")]),
                   ("tool_use", [tool_use("ask_quiz", concept="자사주 소각", kind="용어 뜻")]),
                   ("tool_use", [tool_use("ask_quiz", concept="유통 주식 수", kind="용어 뜻")]))
    s = ag.start(session())
    assert s.status == "waiting" and s.ask_refused == 2 and len(calls) == 3
    assert [e.get("refused", False) for e in s.log] == [True, True, False]   # 2번 거절한 뒤에는 받는다
    err = calls[1]["messages"][-1]["content"][0]
    assert err["is_error"] and "주당순이익" in err["content"]
    assert s.pending[1].concept == "유통 주식 수"


def test_required_concept_is_accepted(monkeypatch, must, no_guard):
    fake_quiz(monkeypatch)
    script(monkeypatch, ("tool_use", [tool_use("ask_quiz", concept="주당순이익", kind="O/X")]))
    s = ag.start(session())
    assert s.status == "waiting" and s.ask_refused == 0 and s.pending[1].kind == "O/X"   # 종류는 모델이 고른다


def test_cover_unasked_targets_when_quizzes_run_short():
    s = session()
    s.max_quizzes, s.quizzes = 6, 4
    s.events = [{"type": "quiz", "concept": c} for c in ("주당순이익", "순이익", "유통 주식 수", "주당순이익")]
    assert ag.must_ask(s) is None                    # 남은 2 > 안 물은 목표 1 (자사주 소각): 아직 모델이 고른다
    s.quizzes = 5
    assert ag.must_ask(s) == "자사주 소각"            # 남은 1 = 안 물은 목표 1
    s.mastery = FakeMastery({"u1": {"자사주 소각": 0.96}})
    assert ag.must_ask(s) == "자사주 소각"            # 이미 알아도 안 물었으면 묻는다 (A안)
    s = session({"주당순이익": 0.4})
    s.max_quizzes, s.quizzes, s.events = 6, 3, [{"type": "quiz", "concept": "순이익"}] * 3
    assert ag.must_ask(s) is None                    # 남은 3 > 안 물은 목표 2
    s.quizzes, s.events = 4, [{"type": "quiz", "concept": "순이익"}] * 4
    assert ag.must_ask(s) == "자사주 소각"            # 남은 2 = 안 물은 목표 2 → 그중 알 확률 낮은 것 (0 < 0.4)
    s.events.append({"type": "quiz", "concept": "자사주 소각"})
    s.quizzes = 5
    assert ag.must_ask(s) == "주당순이익"             # 하나 물은 뒤 남은 1 = 안 물은 1


def test_tie_goes_to_target_that_other_targets_need():
    # 카드 17 처럼 목표 하나가 다른 목표의 선수 개념이면, 알 확률이 같을 때 그 목표를 먼저 묻는다 (#289)
    # 순이익 → 주당순이익, 유통 주식 수 → 주당순이익·자사주 소각. 목표 순서는 주당순이익, 자사주 소각, 유통 주식 수
    s = ag.Session("u1", CMAP, ["주당순이익", "자사주 소각", "유통 주식 수"], FakeMastery({"u1": {}}))
    assert ag.must_ask(s) == "유통 주식 수"                     # 다른 목표 2개의 선수 → 카드 순서가 마지막이어도 먼저
    s.mastery = FakeMastery({"u1": {"유통 주식 수": 0.3}})
    assert ag.must_ask(s) == "주당순이익"                       # 알 확률이 먼저다 (0.0 < 0.3), 그다음 카드 순서
    # 간접 선수도 센다: 가 → 나 → 다 에서 가 는 다 의 선수
    chain = ag.ConceptMap(["가", "나", "다"], {}, [("가", "나", 3), ("나", "다", 3)])
    s = ag.Session("u1", chain, ["다", "나", "가"], FakeMastery({"u1": {}}))
    assert ag.must_ask(s) == "가"


def test_graded_has_mastery_before_and_after():
    # 시연용 막대: 이 답을 반영하기 전·후의 알 확률을 graded 에 담는다 (#383)
    q = qz.Quiz("용어 뜻", "순이익", {"question": "?", "options": ["a", "b"]}, 0, "", 0.5)
    s = session({"순이익": 0.5})
    s.status, s.pending, s.log = "waiting", ("t1", q), [{"tool": "ask_quiz"}]
    ag.grade(s, 1, 2)
    assert s.events[-1]["know"] == {"before": 0.5, "after": 0.3}   # FakeMastery: 틀리면 0.3


def test_sort_quiz_graded_has_parts_and_notes():
    # 사례 분류는 사례마다 맞았는지·이유를 graded 에 담고, 사례별 확신을 묶어 넘긴다 (#331)
    q = qz.Quiz("사례 분류", "유통 주식 수", {"baskets": ["해당", "아님"], "cases": ["가", "나", "다"]}, [0, 1, 1], "해설",
                1 / 8, notes=["가 이유", "나 이유", "다 이유"])
    s = session({"순이익": 0.97})
    s.status, s.pending, s.log = "waiting", ("t1", q), [{"tool": "ask_quiz"}]
    ag.grade(s, [0, 1, 0], None, case_confidence=[1, 1, 2])   # 셋째를 확실하다고 했는데 틀림
    g = s.events[-1]
    assert g["type"] == "graded" and g["correct"] is False
    assert g["parts"] == [True, True, False] and g["notes"] == ["가 이유", "나 이유", "다 이유"]
    assert s.log[-1]["result"] == {"correct": False, "confidence": 2}
    sent = json.loads(s.messages[-1]["content"][0]["content"])
    assert sent["cases_correct"] == "2/3"
    # 이유가 없는 예전 문제는 notes 를 빼고 보낸다. 다른 종류에는 parts 가 없다
    s.status, s.pending = "waiting", ("t2", qz.Quiz("사례 분류", "유통 주식 수", q.content, [0, 1, 1], "해설", 1 / 8))
    ag.grade(s, [0, 1, 1], 2)
    assert s.events[-1]["parts"] == [True, True, True] and "notes" not in s.events[-1]
    s.status, s.pending = "waiting", ("t3", qz.Quiz("용어 뜻", "유통 주식 수", {"question": "?", "options": ["a", "b"]}, 0, "", 0.5))
    ag.grade(s, 0, 2)
    assert "parts" not in s.events[-1]

# --- 이미 아는 목표도 한 번은 묻기 (A안, 2026-12-03) ---

def test_known_targets_are_still_asked_once():
    known = {"주당순이익": 0.97, "자사주 소각": 0.96}
    s = session(known)
    assert ag.must_ask(s) == "자사주 소각"                               # 첫 질문: 알 확률 낮은 쪽
    assert [t["asked"] for t in ag.tool_ready(s)["targets"]] == [False, False]
    s.events, s.quizzes = [{"type": "quiz", "concept": "자사주 소각"}], 1
    assert ag.must_ask(s) == "주당순이익"                                # 모르는 목표가 없으면 안 물은 목표를 바로
    assert [t["asked"] for t in ag.tool_ready(s)["targets"]] == [False, True]
    s.events.append({"type": "quiz", "concept": "주당순이익"})
    s.quizzes = 2
    assert ag.must_ask(s) is None and ag._open_targets(s) == []          # 다 물었다: 끝낼 수 있다
    s = session({"주당순이익": 0.97})                                    # 모르는 목표가 먼저
    assert ag.must_ask(s) == "자사주 소각"
    s.events, s.quizzes = [{"type": "quiz", "concept": "자사주 소각"}], 1
    assert ag.must_ask(s) is None                                        # 남은 5 > 안 물은 1: 모르는 목표가 있어 모델이 고른다
    assert ag._open_targets(s) == ["주당순이익", "자사주 소각"]
    s = session(known)
    s.order = "prereq_first"
    assert ag._open_targets(s) == []                                     # 예전 규칙(1-5 비교용)은 그대로


def test_known_target_first_check_needs_hard_kind(monkeypatch, must, no_guard):
    fake_quiz(monkeypatch)
    calls = script(monkeypatch,
                   ("tool_use", [tool_use("ask_quiz", concept="자사주 소각", kind="O/X")]),
                   ("tool_use", [tool_use("ask_quiz", concept="자사주 소각", kind="칩 빈칸")]))
    s = ag.start(session({"주당순이익": 0.97, "자사주 소각": 0.96}))
    assert s.status == "waiting" and s.ask_refused == 1 and s.pending[1].kind == "칩 빈칸"
    err = calls[1]["messages"][-1]["content"][0]
    assert err["is_error"] and "칩 빈칸·사례 분류" in err["content"]
    assert "asked" in ag.SYSTEM and "칩 빈칸·사례 분류" in ag.SYSTEM


def test_hard_kind_rule_gives_way_and_skips_unknown(monkeypatch, must, no_guard):
    fake_quiz(monkeypatch)                     # 가짜 출제는 사례 분류를 못 만든다
    script(monkeypatch, *[("tool_use", [tool_use("ask_quiz", concept="자사주 소각", kind="용어 뜻")])] * 3)
    s = ag.start(session({"주당순이익": 0.97, "자사주 소각": 0.96}))
    assert s.ask_refused == 2 and s.pending[1].kind == "용어 뜻"            # 두 번 거절한 뒤에는 받는다
    script(monkeypatch, ("tool_use", [tool_use("ask_quiz", concept="자사주 소각", kind="O/X")]))
    s = ag.start(session({"주당순이익": 0.97}))
    assert s.ask_refused == 0 and s.pending[1].kind == "O/X"               # 모르는 목표는 종류를 막지 않는다
    assert not ag._needs_check_kind(s, "순이익")                           # 목표가 아닌 개념도


def test_unknown_target_wins_over_known_with_same_shown_p():
    # 0.949 와 0.95 는 둘 다 0.95 로 보이지만 앞의 것만 모른다: 카드 순서보다 먼저 (#347 리뷰)
    s = session({"주당순이익": 0.95, "자사주 소각": 0.949})
    s.max_quizzes, s.quizzes, s.events = 6, 4, [{"type": "quiz", "concept": "순이익"}] * 4
    assert ag.must_ask(s) == "자사주 소각"


def test_known_target_rules_only_in_target_first_prompt():
    # 아는 목표도 한 번 묻기는 target_first 글에만. prereq_first(1-5 비교용)는 예전 글 그대로 (#347 리뷰)
    new, old = ag.system("target_first"), ag.system("prereq_first")
    assert "asked" in new and "모르거나 안 물은 목표가 남았고" in new and "모르는 목표가 없으면 아직 안 물은 목표를 묻는다" in new
    assert "asked" not in old and "안 물은 목표가 남았고" not in old and "{" not in old
    assert "목표 개념을 모두 알게 되면(알 확률 0.95 이상) go_main 을 부른다." in old
