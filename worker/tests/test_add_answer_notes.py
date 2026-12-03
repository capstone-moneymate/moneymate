"""scripts/add_answer_notes.py: 옛 문제 해설 다시 쓰기·오답 설명 채우기 (#344). LLM 은 가짜로 바꾼다."""
import json
from types import SimpleNamespace

import pytest

from scripts import add_answer_notes as an
from tutor import quiz as qz


def fake(monkeypatch, *outs):
    """출제 응답을 차례로 돌려주고, 내용 검사는 통과시킨다. 보낸 user 글을 모은다."""
    queue, sent = list(outs), []

    def create(*_a, **kw):
        sent.append(json.loads(kw["messages"][0]["content"].split("\n")[1]))
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(queue.pop(0)))])

    monkeypatch.setattr(an, "create", create)
    monkeypatch.setattr(qz, "check", lambda q, desc: [])
    return sent


TERM = {"question": "자사주 소각의 뜻은?", "options": ["자사주 매입", "자기 주식을 없애는 것", "유상증자"]}


def test_choice_kind_gets_notes_in_option_order(monkeypatch):
    sent = fake(monkeypatch, {"explanation": "주식 수가 줄어 남은 주식의 몫이 커져요.",
                              "whys": ["자사주 매입은 사들이기만 해서 주식 수가 그대로예요.", "유상증자는 주식을 새로 찍어 늘려요."]})
    q = an.make("자사주 소각", "용어 뜻", TERM, 1, "예전 해설.", "설명")
    assert q.notes == ["자사주 매입은 사들이기만 해서 주식 수가 그대로예요.", "", "유상증자는 주식을 새로 찍어 늘려요."]
    assert sent[0]["wrong_options"] == ["자사주 매입", "유상증자"]
    assert sent[0]["old_explanation"] == "예전 해설."


@pytest.mark.parametrize("kind,content,key,field,value", [
    ("O/X", {"statement": "시가총액은 주가×주식 수예요.", "options": ["O", "X"]}, 0, "answer", "O"),
    ("칩 빈칸", {"sentence": "장이 ___ 때 ___ 가격이 종가예요.", "chips": ["시작할", "끝날", "처음", "마지막"]}, [1, 3],
     "answers_in_blank_order", ["끝날", "마지막"]),
    ("짝 맞추기", {"terms": ["시가", "종가"], "meanings": ["처음 가격", "마지막 가격"]}, [0, 1],
     "pairs", [{"term": "시가", "meaning": "처음 가격"}, {"term": "종가", "meaning": "마지막 가격"}]),
])
def test_explain_only_kinds_rewrite_explanation_without_notes(monkeypatch, kind, content, key, field, value):
    sent = fake(monkeypatch, {"explanation": "시가는 처음, 종가는 끝나는 때의 마지막 가격이에요.", "whys": []})
    q = an.make("종가", kind, content, key, "예전.", "설명")
    assert q.explanation == "시가는 처음, 종가는 끝나는 때의 마지막 가격이에요." and q.notes is None
    assert sent[0][field] == value and "wrong_options" not in sent[0]


def test_explain_only_kind_ignores_whys(monkeypatch):
    fake(monkeypatch, {"explanation": "이유예요.", "whys": ["필요 없는 설명이에요."]})
    q = an.make("시가총액", "O/X", {"statement": "s", "options": ["O", "X"]}, 1, "예전.", "설명")
    assert q.explanation == "이유예요." and q.notes is None


def test_three_sentence_explanation_gives_up_after_tries(monkeypatch):
    bad = {"explanation": "하나예요. 둘이에요. 셋이에요.", "whys": []}
    fake(monkeypatch, *[bad] * an.TRIES)
    with pytest.raises(qz.QuizError):
        an.make("시가총액", "O/X", {"statement": "s", "options": ["O", "X"]}, 0, "예전.", "설명")


def test_case_sort_is_not_a_target():
    assert "사례 분류" not in an.KINDS
    assert set(an.KINDS) == {*qz.NOTE_KINDS, "칩 빈칸", "O/X", "짝 맞추기"}


def test_match_explanation_must_name_every_term(monkeypatch):
    content = {"terms": ["시가", "종가"], "meanings": ["처음 가격", "마지막 가격"]}
    fake(monkeypatch, {"explanation": "종가는 마지막 가격이에요.", "whys": []},
         {"explanation": "시가는 처음, 종가는 마지막 가격이에요.", "whys": []})
    assert an.make("종가", "짝 맞추기", content, [0, 1], "예전.", "설명").explanation == "시가는 처음, 종가는 마지막 가격이에요."


def test_term_name_drops_unit():
    assert an.term_name("지수 기여도(%p)") == "지수 기여도" and an.term_name("시가총액") == "시가총액"
