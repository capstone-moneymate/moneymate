"""튜터 퀴즈 7종류: 찍어서 맞힐 확률 손계산, 모양 검사, 채점, 출제 재시도. 실제 API 는 부르지 않는다."""
import json
import random
from types import SimpleNamespace

import pytest

from tutor import quiz as qz

# 용어 뜻 출제 응답: 보기는 칸 3개 (#246). to_quiz 가 [correct, wrong_1, wrong_2] 순서, 정답 0 으로 만든다
CHOICE = {"question": "EPS 의 뜻은?", "correct": "주당순이익", "wrong_1": "주가수익비율", "wrong_2": "자기자본",
          "explanation": "순이익을 주식 수로 나눈 값", "wrong_1_why": "주가를 이익으로 나눈 값이에요",
          "wrong_2_why": "회사의 순자산이에요"}   # 오답 보기마다 설명 (#344)
OPTIONS = ["주당순이익", "주가수익비율", "자기자본"]
MATCH_TERMS = ["주당순이익", "순이익", "유통 주식 수"]
MATCH = {"explanation": "e", "pairs": [{"term": "주당순이익", "meaning": "이익을 주식 수로 나눈 값"},
                                       {"term": "순이익", "meaning": "모든 비용과 세금을 뺀 이익"},
                                       {"term": "유통 주식 수", "meaning": "시장에서 거래될 수 있는 주식의 수"}]}
PAIR = {"question": "EPS 는?", "options": ["주당순이익", "주당순자산"], "answer_index": 1, "explanation": "e",
        "wrong_why": "주당순이익은 이익을 주식 수로 나눠요"}


def test_guess_probability_by_hand():
    assert qz.guess_probability("용어 뜻", {"options": [1, 2, 3]}) == pytest.approx(1 / 3)
    assert qz.guess_probability("헷갈리는 쌍", {"options": [1, 2]}) == 0.5
    assert qz.guess_probability("O/X", {}) == 0.5
    # 칩 4개에서 빈칸 2개를 순서대로: 4 × 3 = 12 가지 → 약 8%
    assert qz.guess_probability("칩 빈칸", {"chips": list("abcd"), "sentence": "___ 와 ___"}) == pytest.approx(1 / 12)
    # 짝 3쌍: 3! = 6 가지 → 약 17%
    assert qz.guess_probability("짝 맞추기", {"terms": [1, 2, 3]}) == pytest.approx(1 / 6)
    # 사례 3개를 바구니 2개에: 2³ = 8 가지 → 약 13% (#323)
    assert qz.guess_probability("사례 분류", {"baskets": [1, 2], "cases": [1, 2, 3]}) == pytest.approx(1 / 8)


def test_choice_quiz_ok_and_hides_key():
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE)
    assert q.content == {"question": "EPS 의 뜻은?", "options": OPTIONS}
    assert q.key == 0 and "answer_index" not in q.content
    assert qz.grade(q, 0) and not qz.grade(q, 1)


@pytest.mark.parametrize("change, msg", [
    ({"wrong_1": "주당순이익"}, "같은 보기"),
    ({"wrong_2": " "}, "빈 보기"),
    ({"explanation": "지금 매수 추천"}, "금지 표현"),
])
def test_choice_quiz_errors(change, msg):
    with pytest.raises(qz.QuizError, match=msg):
        qz.to_quiz("용어 뜻", "주당순이익", CHOICE | change)


def test_confusable_pair_must_use_both_names():
    pair = ["주당순이익", "주당순자산"]
    assert qz.to_quiz("헷갈리는 쌍", "주당순이익", PAIR, pair=pair).key == 1
    with pytest.raises(qz.QuizError, match="두 개념 이름"):
        qz.to_quiz("헷갈리는 쌍", "주당순이익", PAIR | {"options": ["EPS", "BPS"]}, pair=pair)
    with pytest.raises(qz.QuizError, match="보기가 2개"):
        qz.to_quiz("헷갈리는 쌍", "주당순이익", PAIR | {"options": pair + ["EPS"]}, pair=pair)
    with pytest.raises(qz.QuizError, match="범위 밖"):
        qz.to_quiz("헷갈리는 쌍", "주당순이익", PAIR | {"answer_index": 2}, pair=pair)


def test_wrong_statement_slots():
    """틀린 설명은 맞는 설명 2칸 + 틀린 설명 1칸. 틀린 설명이 정답이고 보기는 늘 3개 (#246)"""
    data = {"question": "틀린 것은?", "true_1": "가", "true_2": "나", "wrong": "다", "explanation": "e",
            "true_1_why": "가는 맞아요", "true_2_why": "나는 맞아요"}
    q = qz.to_quiz("틀린 설명", "주당순이익", data)
    assert q.content == {"question": "틀린 것은?", "options": ["가", "나", "다"]} and q.key == 2
    assert q.guess_p == pytest.approx(1 / 3)
    with pytest.raises(qz.QuizError, match="같은 보기"):
        qz.to_quiz("틀린 설명", "주당순이익", data | {"wrong": "가"})
    schema = qz._schema_for("틀린 설명")
    assert "options" not in schema["properties"] and schema["required"] == [
        "question", "true_1", "true_2", "wrong", "explanation", "true_1_why", "true_2_why"]


def test_ox_chips_match_classify():
    ox = qz.to_quiz("O/X", "자사주 소각", {"statement": "소각하면 주식 수가 준다", "answer": True, "explanation": "e"})
    assert ox.content["options"] == ["O", "X"] and ox.key == 0

    chips = {"sentence": "회사가 ___ 를 사서 ___ 하면 주식 수가 준다", "chips": ["자사주", "소각", "배당", "증자"],
             "answers": ["자사주", "소각"], "explanation": "e"}
    q = qz.to_quiz("칩 빈칸", "자사주 소각", chips)
    assert q.key == [0, 1] and qz.grade(q, [0, 1]) and not qz.grade(q, [1, 0])
    with pytest.raises(qz.QuizError, match="빈칸"):
        qz.to_quiz("칩 빈칸", "자사주 소각", chips | {"sentence": "___ 하나뿐"})
    with pytest.raises(qz.QuizError, match="정답 칩"):
        qz.to_quiz("칩 빈칸", "자사주 소각", chips | {"answers": ["자사주", "자사주"]})
    # 1부터 센 번호나 칩에 없는 말은 받지 않는다 (#231: Haiku 가 번호를 1부터 셌다)
    for bad in (["1", "2"], ["자사주", "합병"]):
        with pytest.raises(qz.QuizError, match="정답 칩"):
            qz.to_quiz("칩 빈칸", "자사주 소각", chips | {"answers": bad})
    assert qz.to_quiz("칩 빈칸", "자사주 소각", chips | {"answers": ["소각", "배당"]}).key == [1, 2]
    assert qz.to_quiz("칩 빈칸", "자사주 소각", chips | {"answers": ["자 사주", "소각 "]}).key == [0, 1]   # 띄어쓰기 무시

    m = qz.to_quiz("짝 맞추기", "주당순이익", MATCH, terms=MATCH_TERMS)
    assert m.key == [0, 1, 2] and m.content["terms"][0] == "주당순이익"

    cls = {"baskets": ["해당", "해당 안 함"], "explanation": "e",
           "cases": [{"text": t, "basket": b, "why": f"{t} 이유"} for t, b in [("가", 0), ("나", 1), ("다", 0)]]}
    assert qz.to_quiz("사례 분류", "자사주 소각", cls).key == [0, 1, 0]
    four = cls | {"cases": cls["cases"] + [{"text": "라", "basket": 1, "why": "라 이유"}]}
    with pytest.raises(qz.QuizError, match="사례 3개"):
        qz.to_quiz("사례 분류", "자사주 소각", four)
    one_side = cls | {"cases": [{"text": t, "basket": 0, "why": "이유"} for t in "가나다"]}
    with pytest.raises(qz.QuizError, match="한쪽만"):
        qz.to_quiz("사례 분류", "자사주 소각", one_side)


def _fake(monkeypatch, *payloads):
    queue, calls = list(payloads), []

    def create(module, **kw):
        calls.append({"module": module, **kw})
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(queue.pop(0)))])

    monkeypatch.setattr(qz, "create", create)
    monkeypatch.setattr(qz, "check", lambda q, desc, card_id=None: [])   # 내용 검사는 따로 본다 (아래)
    return calls


def test_generate_retries_bad_shape_then_ok(monkeypatch):
    calls = _fake(monkeypatch, CHOICE | {"wrong_1": "주당순이익"}, CHOICE)
    q = qz.generate("용어 뜻", "주당순이익", "순이익 ÷ 주식 수")
    assert q.content["options"][q.key] == "주당순이익" and len(calls) == 2 and calls[0]["module"] == "tutor_quiz"
    assert '"desc": "순이익 ÷ 주식 수"' in calls[0]["messages"][0]["content"]


def test_generate_gives_up(monkeypatch):
    _fake(monkeypatch, *[CHOICE | {"wrong_1": "주당순이익"}] * 3)
    with pytest.raises(qz.QuizError, match="같은 보기"):
        qz.generate("용어 뜻", "주당순이익", "")
    with pytest.raises(qz.QuizError, match="모르는"):
        qz.generate("없는 종류", "주당순이익", "")


# --- 정답 위치 섞기 (#231) ---

def _chips():
    return qz.to_quiz("칩 빈칸", "자사주 소각", {"sentence": "회사가 ___ 를 사서 ___ 하면", "explanation": "e",
                                              "chips": ["자사주", "소각", "배당", "증자"], "answers": ["자사주", "소각"]})


def test_shuffle_keeps_answer_text():
    import random
    rng = random.Random(1)
    for _ in range(20):
        q = qz.shuffle(qz.to_quiz("용어 뜻", "주당순이익", CHOICE), rng)
        assert q.content["options"][q.key] == "주당순이익" and sorted(q.content["options"]) == sorted(OPTIONS)
        c = qz.shuffle(_chips(), rng)
        assert [c.content["chips"][k] for k in c.key] == ["자사주", "소각"] and c.guess_p == _chips().guess_p
    cls = {"baskets": ["해당", "해당 안 함"], "explanation": "e",
           "cases": [{"text": x, "basket": b, "why": f"{x} 이유"} for x, b in [("가", 0), ("나", 1), ("다", 0)]]}
    s = qz.shuffle(qz.to_quiz("사례 분류", "자사주 소각", cls), random.Random(3))
    assert dict(zip(s.content["cases"], s.key)) == {"가": 0, "나": 1, "다": 0}
    ox = qz.to_quiz("O/X", "자사주 소각", {"statement": "s", "answer": False, "explanation": "e"})
    assert qz.shuffle(ox, rng) == ox                      # O/X 는 늘 O, X


def test_shuffle_spreads_answer_position():
    # LLM 이 정답을 늘 0번에 두어도 섞은 뒤에는 세 자리에 고루 간다 (300번 중 자리마다 70번 넘게)
    import random
    rng = random.Random(0)
    pos = [qz.shuffle(qz.to_quiz("용어 뜻", "주당순이익", CHOICE), rng).key for _ in range(300)]
    assert all(pos.count(k) > 70 for k in range(3))


def test_generate_shuffles(monkeypatch):
    import random
    _fake(monkeypatch, *[CHOICE] * 30)
    keys = {qz.generate("용어 뜻", "주당순이익", "", rng=random.Random(i)).key for i in range(30)}
    assert keys == {0, 1, 2}


# --- 내용 검사 (#234) ---

def test_claims_by_kind():
    c = _chips()   # 해설 "e"
    cl = qz.claims(c)
    assert cl[0] == ("회사가 [자사주] 를 사서 [소각] 하면", True) and cl[-1] == ("해설: e", True)
    body = cl[1:-1]
    assert len(body) == 11 and not any(ok for _, ok in body)            # 4 × 3 = 12 가지 중 정답 1개 빼고 모두 거짓
    assert ("회사가 [소각] 를 사서 [자사주] 하면", False) in body           # 정답 두 칩을 바꿔 넣은 것 (#237 리뷰)
    assert ("회사가 [배당] 를 사서 [증자] 하면", False) in body
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE)
    assert qz.claims(q) == [("'주당순이익'의 뜻: 주당순이익", True), ("'주당순이익'의 뜻: 주가수익비율", False),
                            ("'주당순이익'의 뜻: 자기자본", False),
                            ("보기 '주가수익비율' 가 '주당순이익'의 뜻이 아닌 이유: 주가를 이익으로 나눈 값이에요", True),
                            ("보기 '자기자본' 가 '주당순이익'의 뜻이 아닌 이유: 회사의 순자산이에요", True),   # 오답 설명 (#344)
                            ("해설: 순이익을 주식 수로 나눈 값", True)]
    wrong = qz.to_quiz("틀린 설명", "주당순이익", {"question": "q", "true_1": "가", "true_2": "나", "wrong": "다",
                                               "explanation": " ", "true_1_why": "가 이유", "true_2_why": "나 이유"})
    assert [ok for _, ok in qz.claims(wrong)] == [True, True, False, True, True]   # 빈 해설은 넣지 않는다
    cls = {"baskets": ["기업", "상장기업"], "explanation": "",
           "cases": [{"text": x, "basket": b, "why": f"{x} 이유"} for x, b in [("가", 0), ("나", 1), ("다", 0)]]}
    got = qz.claims(qz.to_quiz("사례 분류", "자사주 소각", cls))
    assert got[:4] == [("'가' → 기업", True), ("'가' → 상장기업", False), ("'나' → 기업", False), ("'나' → 상장기업", True)]
    assert len(got) == 9                                                # 사례마다 두 바구니 (#237 리뷰) + 사례 이유 3개
    assert got[6:] == [("'가' 가 기업 인 이유: 가 이유", True), ("'나' 가 상장기업 인 이유: 나 이유", True),
                       ("'다' 가 기업 인 이유: 다 이유", True)]                # 사례 이유도 참이어야 한다 (#331)


def _judge(monkeypatch, judges, advice=False, natural=True):
    """검사 호출 가짜: 문장 번호 순서대로 judges 를 답한다. 보낸 글도 남긴다."""
    sent = []

    def create(module, **kw):
        sent.append(kw["messages"][0]["content"])
        items = [{"no": i + 1, "reason": "r", "judge": j} for i, j in enumerate(judges)]
        out = {"items": items, "advice": advice, "natural_reason": "nr", "natural": natural}
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(out))])

    monkeypatch.setattr(qz, "create", create)
    return sent


def test_check_compares_each_statement(monkeypatch):
    # 문장: 보기 3개 + 오답 설명 2개 (#344). 해설은 비워서 빠진다
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": ""})
    sent = _judge(monkeypatch, ["참", "거짓", "거짓", "참", "참"])
    assert qz.check(q, "순이익 ÷ 주식 수") == []
    assert "answer" not in sent[0] and "참" not in sent[0].split("</check>")[0].split("statements")[1]   # 정답은 안 보여 준다
    _judge(monkeypatch, ["참", "참", "거짓", "참", "참"])        # 오답 보기도 참이라 함 → 정답이 둘
    assert len(qz.check(q, "")) == 1
    _judge(monkeypatch, ["애매", "거짓", "거짓", "참", "참"])     # 참이어야 할 문장이 애매면 탈락
    assert "애매" in qz.check(q, "")[0]
    _judge(monkeypatch, ["참", "애매", "거짓", "참", "참"])       # 거짓이어야 할 문장이 애매(말이 안 됨)면 통과: 학습자에게도 오답
    assert qz.check(q, "") == []
    _judge(monkeypatch, ["참", "거짓", "거짓", "참", "거짓"])     # 오답 설명이 틀린 말이면 탈락 (#344)
    assert "자기자본" in qz.check(q, "")[0]
    _judge(monkeypatch, ["참", "거짓", "거짓", "참", "참"], advice=True)
    assert qz.check(q, "") == ["매수·매도 권유나 주가 예측이 있어요"]
    _judge(monkeypatch, ["참", "거짓", "거짓", "참"])               # 문장 하나를 빼먹음
    assert qz.check(q, "") == ["5번 문장을 판단하지 않았어요"]


def test_check_chip_blank_sentence_must_read_naturally(monkeypatch):
    # 2026-12-03 배포 화면: "회사 돈은 [줄어들] 한다". 사실은 맞아도 정답을 넣은 문장이 어색하면 탈락
    q = qz.to_quiz("칩 빈칸", "자사주 취득", {"sentence": "주식을 ___ 하는 것을 자사주 취득이라 하며, 이때 회사 돈은 ___ 한다.",
                                          "explanation": "", "chips": ["사들이는", "줄어들", "파는", "늘어나"],
                                          "answers": ["사들이는", "줄어들"]})
    judges = ["참"] + ["거짓"] * 11
    sent = _judge(monkeypatch, judges, natural=False)
    got = qz.check(q, "")
    assert len(got) == 1 and "어색" in got[0] and "[줄어들] 한다" in got[0]
    assert "이때 회사 돈은 줄어들 한다." in sent[0]            # 정답을 넣은 문장을 빈칸 표시 없이 따로 보낸다
    _judge(monkeypatch, judges, natural=True)
    assert qz.check(q, "") == []
    # 다른 종류는 문장 꼴을 묻지 않고, natural 이 false 로 와도 보지 않는다
    c = qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": ""})
    sent = _judge(monkeypatch, ["참", "거짓", "거짓", "참", "참"], natural=False)
    assert qz.check(c, "") == [] and "natural_text" not in sent[0]


def test_generate_retries_when_check_fails(monkeypatch):
    calls = _fake(monkeypatch, CHOICE, CHOICE)
    verdicts = iter([["1번 틀림"], []])
    monkeypatch.setattr(qz, "check", lambda q, desc, card_id=None: next(verdicts))
    q = qz.generate("용어 뜻", "주당순이익", "")
    assert q.content["options"][q.key] == "주당순이익" and len(calls) == 2
    _fake(monkeypatch, *[CHOICE] * 3)
    monkeypatch.setattr(qz, "check", lambda q, desc, card_id=None: ["늘 틀림"])
    with pytest.raises(qz.QuizError, match="내용 검사 탈락"):
        qz.generate("용어 뜻", "주당순이익", "")


def test_pairs_and_ox_are_checked(monkeypatch):
    """O/X 는 틀린 문장도 쓰게 되면서 (#316), 헷갈리는 쌍은 오답 설명이 보이면서 (#345 리뷰) 내용 검사를 거친다."""
    _fake(monkeypatch, PAIR)
    seen = []
    monkeypatch.setattr(qz, "check", lambda q, *a, **k: seen.append(q.kind) or [])
    assert qz.generate("헷갈리는 쌍", "주당순이익", "", pair=["주당순이익", "주당순자산"]).kind == "헷갈리는 쌍"
    assert seen == ["헷갈리는 쌍"] and "O/X" in qz.CHECK_KINDS
    pair = qz.to_quiz("헷갈리는 쌍", "주당순이익", PAIR, pair=["주당순이익", "주당순자산"])
    assert qz.claims(pair) == [
        ("질문 \"EPS 는?\" 의 답은 '주당순이익'", False), ("질문 \"EPS 는?\" 의 답은 '주당순자산'", True),
        ("보기 '주당순이익' 가 질문의 답이 아닌 이유: 주당순이익은 이익을 주식 수로 나눠요", True), ("해설: e", True)]
    ox = qz.to_quiz("O/X", "자사주 소각", {"statement": "소각하면 주식 수가 는다", "answer": False, "explanation": ""})
    assert qz.claims(ox) == [("소각하면 주식 수가 는다", False)]


def test_ox_false_statement_must_be_judged_false(monkeypatch):
    """X 문장은 거짓으로 확인돼야 한다. 애매(상황에 따라 다름)면 탈락 (#317 리뷰). 다른 종류의 오답은 그대로 애매도 받는다."""
    ox = qz.to_quiz("O/X", "자사주 소각", {"statement": "소각하면 주식 수가 는다", "answer": False, "explanation": ""})
    _judge(monkeypatch, ["거짓"])
    assert qz.check(ox, "") == []
    _judge(monkeypatch, ["애매"])
    assert "거짓이어야" in qz.check(ox, "")[0]
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": ""})
    _judge(monkeypatch, ["참", "애매", "거짓", "참", "참"])
    assert qz.check(q, "") == []


# --- O/X 맞는 문장·틀린 문장, 같은 문제 피하기 (#316) ---

OX_TRUE = {"statement": "자사주를 소각하면 발행주식 수가 줄어든다", "answer": True, "explanation": "e"}
OX_FALSE = {"statement": "자사주를 소각하면 발행주식 수가 늘어난다", "answer": False, "explanation": "e"}


def test_ox_truth_is_chosen_by_code(monkeypatch):
    calls = _fake(monkeypatch, OX_TRUE, OX_FALSE)
    q = qz.generate("O/X", "자사주 소각", "", truth=False)         # O 를 낸 첫 응답은 정한 것과 달라 다시 낸다
    assert q.key == 1 and len(calls) == 2
    assert '"truth": false' in calls[0]["messages"][0]["content"]
    with pytest.raises(qz.QuizError, match="정한 것과 달라요"):
        qz.to_quiz("O/X", "자사주 소각", OX_TRUE, truth=False)


def test_ox_truth_is_about_half(monkeypatch):
    import random
    calls = _fake(monkeypatch, *[OX_TRUE] * 40)
    truths = []
    for i in range(40):
        try:
            qz.generate("O/X", "자사주 소각", "", rng=random.Random(i), tries=1)
            truths.append(True)
        except qz.QuizError:
            truths.append(False)
    assert 10 <= sum(truths) <= 30                                 # 정답 O 만 내지 않는다
    assert all('"truth": ' in c["messages"][0]["content"] for c in calls)


def test_generate_avoids_same_problem(monkeypatch):
    other = CHOICE | {"question": "주당순이익(EPS)이 뜻하는 것은?"}
    calls = _fake(monkeypatch, CHOICE, other)
    same = "EPS의 뜻은 ? / 자기자본 / 주가수익비율 / 주당순이익"    # 띄어쓰기·문장부호·보기 순서만 다른 같은 문제
    q = qz.generate("용어 뜻", "주당순이익", "", avoid=[same])
    assert q.content["question"] == other["question"] and len(calls) == 2
    assert '"avoid": ["EPS의 뜻은 ? / 자기자본' in calls[0]["messages"][0]["content"]
    _fake(monkeypatch, *[CHOICE] * 3)
    with pytest.raises(qz.QuizError, match="문제 글이 같아요"):
        qz.generate("용어 뜻", "주당순이익", "", avoid=[same])
    # 질문이 같아도 보기가 다르면 다른 문제다 (틀린 설명·용어 뜻은 질문이 거의 늘 같다)
    _fake(monkeypatch, CHOICE)
    assert qz.generate("용어 뜻", "주당순이익", "", avoid=["EPS 의 뜻은? / 가 / 나 / 다"]).kind == "용어 뜻"


def test_problem_text_ignores_shuffled_order():
    a = {"baskets": ["해당", "해당 안 함"], "cases": ["가", "나", "다", "라"]}
    b = {"baskets": ["해당", "해당 안 함"], "cases": ["라", "다", "나", "가"]}
    assert qz.problem_text("사례 분류", a) == qz.problem_text("사례 분류", b)
    assert qz.stem_key("'매출액'의 뜻으로, 가장 알맞은 것은?") == qz.stem_key("\"매출액\" 의 뜻으로 가장 알맞은 것은")
    assert qz.problem_text("O/X", {"statement": "s", "options": ["O", "X"]}) == "s"
    # 따옴표 하나로 정렬 순서가 바뀌어도 같은 문제 (#317 리뷰)
    cases = ["매출 증가", "비용 증가", "이익 증가", "주식 발행"]
    quoted = ["매출 증가", "\"비용 증가\"", "이익 증가", "주식 발행"]
    assert qz.stem_key(qz.problem_text("사례 분류", {"cases": cases})) == qz.stem_key(qz.problem_text("사례 분류", {"cases": quoted}))
    x = {"question": "틀린 것은?", "options": ["가", "나", "다"]}
    assert qz.problem_text("틀린 설명", x) == qz.problem_text("틀린 설명", x | {"options": ["다", "가", "나"]})
    assert qz.problem_text("틀린 설명", x) != qz.problem_text("틀린 설명", x | {"options": ["가", "나", "라"]})


def test_chip_blank_uses_sonnet_others_haiku(monkeypatch):
    from generate.llm_client import HAIKU, SONNET
    chip = {"sentence": "회사가 ___ 를 사서 ___ 하면", "chips": ["자사주", "소각", "배당", "증자"],
            "answers": ["자사주", "소각"], "explanation": "e"}
    calls = _fake(monkeypatch, chip, CHOICE)
    qz.generate("칩 빈칸", "자사주 소각", "")
    qz.generate("용어 뜻", "주당순이익", "")
    assert [c["model"] for c in calls] == [SONNET, HAIKU] and qz.CHECK_MODEL == HAIKU


def test_wrong_explanation_fails_check(monkeypatch):
    # 보기는 맞는데 해설이 틀린 퀴즈: 마지막 문장(해설)이 거짓이면 탈락 (#237 리뷰)
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": "순이익 100원, 주식 10주면 주당순이익은 1원"})
    _judge(monkeypatch, ["참", "거짓", "거짓", "참", "참", "거짓"])
    problems = qz.check(q, "")
    assert len(problems) == 1 and "해설" in problems[0]


def test_answer_in_case_finds_verdict_sentences():
    # 2026-12-02 배포 화면의 사례 (#324): 결론으로 끝나거나 바구니 이름이 들어 있으면 답이 보인다
    baskets = ["발행주식 총수에 해당함", "발행주식 총수에 해당 안 함"]
    bad = ["E회사가 회사 내부에 보관 중인 자기주식까지 포함하여 세어 본 주식 수 전체는 발행주식 총수에 해당한다.",
           "D회사 주식을 오늘 사고판 투자자 수는 D회사가 발행한 주식 전체 수를 나타낸다.",
           "C회사가 금고주로 보유 중인 자기주식은 빼고, 그 나머지만 총수로 본다.",
           "B회사가 발행한 보통주와 우선주를 합한 수는 발행주식 총수에 들어간다",
           "F회사 직원이 가진 우리사주는 발행주식 총수에 해당하는지 따져 본다"]   # 바구니 이름 '발행주식총수에해당'
    for case in bad:
        assert qz.answer_in_case({"baskets": baskets, "cases": ["A회사가 자사주를 소각했다", case]}) == case
    ok = ["A회사가 사들여 금고에 보관 중인 자기주식 50만 주", "B회사가 발행한 보통주 1,000만 주와 우선주 200만 주",
          "오늘 하루 D회사 주식을 사고판 투자자 수", "자사주를 매입한 뒤 모두 소각했다."]
    assert qz.answer_in_case({"baskets": baskets, "cases": ok}) is None
    # 짧은 바구니 이름(3글자 미만)은 보지 않는다: '해당' 이 상황 문장에 우연히 들어가도 괜찮다
    assert qz.answer_in_case({"baskets": ["해당", "아님"], "cases": ["해당 기간에 주식을 사들였다"]}) is None


def test_case_quiz_with_answer_in_case_is_rejected():
    cls = {"baskets": ["주식 수가 줄어든다", "주식 수가 그대로다"], "explanation": "e",
           "cases": [{"text": t, "basket": b, "why": f"{t} 이유"} for t, b in [("사들인 자사주를 소각했다", 0),
                                                           ("자사주를 금고에 보관하니 주식 수가 그대로다", 1),
                                                           ("현금 배당을 했다", 1)]]}
    with pytest.raises(qz.QuizError, match="결론"):
        qz.to_quiz("사례 분류", "자사주 소각", cls)


def test_fit_cases_trims_old_four_case_quiz_keeping_both_baskets():
    # 은행에 쌓인 사례 4개 문제 (#323). 손계산: 바구니 0 이 하나뿐(가)이면 가는 빠지지 않는다
    old = qz.Quiz("사례 분류", "c", {"baskets": ["예", "아니오"], "cases": ["가", "나", "다", "라"]}, [0, 1, 1, 1], "", 1 / 16)
    for seed in range(30):
        f = qz.fit_cases(old, random.Random(seed))
        pairs = dict(zip(f.content["cases"], f.key))
        assert len(pairs) == 3 and pairs["가"] == 0 and set(f.key) == {0, 1}
        assert all(dict(zip(old.content["cases"], old.key))[t] == k for t, k in pairs.items())
        assert f.guess_p == pytest.approx(1 / 8) and f.content["baskets"] == ["예", "아니오"]
    new = qz.Quiz("사례 분류", "c", {"baskets": ["예", "아니오"], "cases": ["가", "나", "다"]}, [0, 1, 1], "", 1 / 8)
    assert qz.fit_cases(new, random.Random(0)) is new
    choice = qz.Quiz("용어 뜻", "c", {"question": "?", "options": ["a", "b", "c"]}, 0, "", 1 / 3)
    assert qz.fit_cases(choice, random.Random(0)) is choice

# --- 사례마다 (#331) ---

def _cases_quiz():
    cls = {"baskets": ["해당", "해당 안 함"], "explanation": "e",
           "cases": [{"text": t, "basket": b, "why": f"{t} 이유"} for t, b in [("가", 0), ("나", 1), ("다", 1)]]}
    return qz.to_quiz("사례 분류", "자사주 소각", cls)


def test_case_notes_follow_shuffle_and_fit():
    q = _cases_quiz()
    assert q.notes == ["가 이유", "나 이유", "다 이유"]
    for seed in range(10):
        s = qz.shuffle(q, random.Random(seed))
        assert [n.split()[0] for n in s.notes] == s.content["cases"]      # 이유가 사례를 따라간다
    old = qz.Quiz("사례 분류", "c", {"baskets": ["예", "아니오"], "cases": ["가", "나", "다", "라"]}, [0, 1, 1, 1], "", 1 / 16,
                  notes=["가 이유", "나 이유", "다 이유", "라 이유"])
    f = qz.fit_cases(old, random.Random(1))
    assert [n.split()[0] for n in f.notes] == f.content["cases"]
    bare = qz.Quiz("사례 분류", "c", {"baskets": ["예", "아니오"], "cases": ["가", "나", "다"]}, [0, 1, 1], "", 1 / 8)
    assert qz.shuffle(bare, random.Random(0)).notes is None                # 예전 문제는 이유가 없다
    no_why = {"baskets": ["해당", "해당 안 함"], "explanation": "e",
              "cases": [{"text": t, "basket": b, "why": " "} for t, b in [("가", 0), ("나", 1), ("다", 1)]]}
    with pytest.raises(qz.QuizError, match="이유"):
        qz.to_quiz("사례 분류", "자사주 소각", no_why)


def test_grade_parts_and_combine_confidence():
    q = _cases_quiz()   # 정답 [0, 1, 1]
    assert qz.grade_parts(q, [0, 1, 0]) == [True, True, False] and not qz.grade(q, [0, 1, 0])
    assert qz.grade_parts(q, [0, 1]) is None                                 # 답 모양이 다르면 None
    assert qz.grade_parts(qz.to_quiz("용어 뜻", "주당순이익", CHOICE), 0) is None
    assert qz.part_guess(q) == 0.5
    # 틀린 사례를 확실하다고 했으면 확실(= 확실한데 틀림), 아니면 하나라도 헷갈리면 헷갈려요
    assert qz.combine_confidence([True, True, False], [1, 1, 2]) == 2
    assert qz.combine_confidence([True, True, False], [2, 2, 1]) == 1
    assert qz.combine_confidence([True, True, True], [2, 2, 2]) == 2
    assert qz.combine_confidence([True, True, True], [2, 1, 2]) == 1
    assert qz.combine_confidence([True, True, True], [2, 2]) is None

# --- 보기 고르기 오답 설명 (#344) ---

def test_choice_notes_by_kind():
    """오답 보기마다 설명, 정답 보기 자리는 빈 글자 (보기 순서)."""
    assert qz.to_quiz("용어 뜻", "주당순이익", CHOICE).notes == ["", "주가를 이익으로 나눈 값이에요", "회사의 순자산이에요"]
    wrong = {"question": "q", "true_1": "가", "true_2": "나", "wrong": "다", "explanation": "e",
             "true_1_why": "가 이유", "true_2_why": "나 이유"}
    assert qz.to_quiz("틀린 설명", "c", wrong).notes == ["가 이유", "나 이유", ""]
    pair = ["주당순이익", "주당순자산"]
    assert qz.to_quiz("헷갈리는 쌍", "c", PAIR, pair=pair).notes == ["주당순이익은 이익을 주식 수로 나눠요", ""]
    assert qz.to_quiz("헷갈리는 쌍", "c", PAIR | {"answer_index": 0}, pair=pair).notes == ["", "주당순이익은 이익을 주식 수로 나눠요"]


@pytest.mark.parametrize("change, msg", [
    ({"wrong_1_why": " "}, "설명"),                      # 오답 설명이 비었다
    ({"wrong_2_why": "가" * (qz.NOTE_MAX + 1)}, "너무 길어요"),   # 화면에 한 줄로 붙으니 길면 다시 낸다
])
def test_choice_notes_required_and_short(change, msg):
    with pytest.raises(qz.QuizError, match=msg):
        qz.to_quiz("용어 뜻", "주당순이익", CHOICE | change)
    assert qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"wrong_2_why": "가" * qz.NOTE_MAX}).notes[2] == "가" * qz.NOTE_MAX


def test_choice_notes_follow_shuffle():
    for seed in range(20):
        q = qz.shuffle(qz.to_quiz("용어 뜻", "주당순이익", CHOICE), random.Random(seed))
        by_option = dict(zip(q.content["options"], q.notes, strict=True))
        assert by_option == {"주당순이익": "", "주가수익비율": "주가를 이익으로 나눈 값이에요", "자기자본": "회사의 순자산이에요"}


def test_wrong_note_only_for_picked_wrong_option():
    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE)   # 정답 0
    assert qz.wrong_note(q, 1) == "주가를 이익으로 나눈 값이에요"
    assert qz.wrong_note(q, 2) == "회사의 순자산이에요"
    assert qz.wrong_note(q, 0) is None                 # 맞혔다
    assert qz.wrong_note(q, 5) is None and qz.wrong_note(q, None) is None and qz.wrong_note(q, True) is None
    old = qz.Quiz("용어 뜻", "c", q.content, 0, "e", 1 / 3)   # 예전 은행 문제: 설명이 없다
    assert qz.wrong_note(old, 1) is None
    ox = qz.to_quiz("O/X", "c", {"statement": "s", "answer": True, "explanation": "e"})
    assert qz.wrong_note(ox, 1) is None                # O/X 는 해설만


def test_graded_event_carries_picked_note():
    from tutor import agent as ag

    q = qz.to_quiz("용어 뜻", "주당순이익", CHOICE)
    assert ag.graded_event(q, False, None, 2)["note"] == "회사의 순자산이에요"
    assert "note" not in ag.graded_event(q, True, None, 0)
    assert "note" not in ag.graded_event(q, False)     # 미리 돌리기의 자리 맞춤 이벤트는 답을 모른다


def test_sentences_split_on_end_marks_not_numbers():
    assert qz.sentences("7.8% 올랐어요. 왜냐하면요! 끝(주가×수)") == ["7.8% 올랐어요.", "왜냐하면요!", "끝(주가×수)"]
    assert qz.sentences("") == []
    # 띄어쓰기 없이 붙은 문장도 나눈다. 끝맺음 뒤 따옴표·괄호는 같은 문장 (#345 리뷰)
    assert qz.sentences("가예요.나예요!다예요") == ["가예요.", "나예요!", "다예요"]
    assert qz.sentences("'자사주 매입이에요.'처럼 쓰지 않아요.") == ["'자사주 매입이에요.'처럼 쓰지 않아요."]
    assert qz.sentences("1,000÷50,000=0.02라서 -2%예요.") == ["1,000÷50,000=0.02라서 -2%예요."]


def test_explanation_at_most_two_sentences():
    """해설이 세 문장이면 다시 낸다 (2026-12-03 실제 출제 6개 중 3개가 세 문장, #344). 모든 종류에 같다."""
    three = "가예요. 나예요. 다예요."
    with pytest.raises(qz.QuizError, match="2문장"):
        qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": three})
    with pytest.raises(qz.QuizError, match="2문장"):
        qz.to_quiz("O/X", "c", {"statement": "s", "answer": True, "explanation": three})
    with pytest.raises(qz.QuizError, match="2문장"):   # 띄어쓰기 없이 붙여도 세 문장 (#345 리뷰)
        qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": "가예요.나예요.다예요."})
    assert qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"explanation": "가예요. 나예요."}).explanation == "가예요. 나예요."


@pytest.mark.parametrize("note, ok", [
    ("주가수익비율은 주가를 이익으로 나눈 값이에요.", True),
    ("그건 자사주 매입이에요.", False),           # 해설 뒤에 붙으면 무엇을 가리키는지 모른다
    ("이 보기도 맞는 설명이에요.", False),
    # 두 문장이어도 짧으면 쓴다 (#375: 2026-12-06 배포 복습 '종가' 가 이 검사로 3번 연속 탈락해 출제 실패)
    ("열릴 때 처음 거래된 가격은 시가예요. 종가는 장이 끝날 때 마지막으로 거래된 가격이에요.", True),
    ("자사주 매입이에요.주식 수는 그대로예요.", True),
    ("시가예요. 종가와 시점이 반대예요.}", False),   # JSON 찌꺼기 (#375)
])
def test_note_names_the_option(note, ok):
    if ok:
        assert qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"wrong_1_why": note}).notes[1] == note
    else:
        with pytest.raises(qz.QuizError, match="오답 설명"):
            qz.to_quiz("용어 뜻", "주당순이익", CHOICE | {"wrong_1_why": note})


def test_match_pairs_by_name_not_order():
    """짝 맞추기는 뜻을 용어 이름으로 맞춘다. 뜻이 다른 순서로 와도 용어 순서대로 놓는다."""
    rev = MATCH | {"pairs": MATCH["pairs"][::-1]}
    m = qz.to_quiz("짝 맞추기", "주당순이익", rev, terms=MATCH_TERMS)
    assert m.content["meanings"] == [p["meaning"] for p in MATCH["pairs"]] and m.key == [0, 1, 2]
    spaced = MATCH | {"pairs": [{"term": "유통주식수", "meaning": "시장에서 거래될 수 있는 주식의 수"}, *MATCH["pairs"][:2]]}
    assert qz.to_quiz("짝 맞추기", "주당순이익", spaced, terms=MATCH_TERMS).content["meanings"][2].startswith("시장")   # 띄어쓰기 무시
    bad = {
        "terms 와 같아야": [MATCH["pairs"][0], MATCH["pairs"][1], {"term": "자기자본", "meaning": "x"}],
        "두 번": [MATCH["pairs"][0], MATCH["pairs"][0], MATCH["pairs"][2]],
        "같은 뜻": [MATCH["pairs"][0], {"term": "순이익", "meaning": "이익을 주식 수로 나눈 값"}, MATCH["pairs"][2]],
        "용어 이름": [MATCH["pairs"][0], {"term": "순이익", "meaning": "순이익: 최종 이익"}, MATCH["pairs"][2]],
    }
    for why, pairs in bad.items():
        with pytest.raises(qz.QuizError, match=why):
            qz.to_quiz("짝 맞추기", "주당순이익", MATCH | {"pairs": pairs}, terms=MATCH_TERMS)


def test_match_is_checked_every_pairing():
    """짝 맞추기도 내용 검사: 용어마다 모든 뜻을 문장으로, 짝인 뜻만 참."""
    assert "짝 맞추기" in qz.CHECK_KINDS
    m = qz.to_quiz("짝 맞추기", "주당순이익", MATCH, terms=MATCH_TERMS)
    cl = qz.claims(m)
    assert len(cl) == 10 and cl[-1] == ("해설: e", True)
    assert [ok for _, ok in cl[:9]] == [True, False, False, False, True, False, False, False, True]
    assert cl[1] == ("'주당순이익'의 뜻: 모든 비용과 세금을 뺀 이익", False)


def test_match_swapped_meanings_fail_check(monkeypatch):
    """뜻 자리가 엇갈린 문제 (2026-12-06 배포 은행 id 247 같은 것): 검사기가 문장의 참·거짓대로 답하면 탈락한다."""
    swapped = qz.Quiz("짝 맞추기", "주당순이익", {"terms": MATCH_TERMS, "meanings": [p["meaning"] for p in MATCH["pairs"]][::-1]},
                      [0, 1, 2], "e")
    truth = {f"'{t}'의 뜻: {p['meaning']}" for t, p in zip(MATCH_TERMS, MATCH["pairs"])}
    _judge(monkeypatch, [qz.TRUE if t in truth else qz.FALSE for t, _ in qz.claims(swapped)[:9]] + [qz.TRUE])
    assert qz.check(swapped, "")   # 정답 짝으로 둔 '주당순이익 → 유통 주식 수의 뜻' 이 거짓이라 탈락


def test_match_problem_text_ignores_meaning_order():
    a = {"terms": MATCH_TERMS, "meanings": ["가", "나", "다"]}
    assert qz.problem_text("짝 맞추기", a) == qz.problem_text("짝 맞추기", a | {"meanings": ["다", "가", "나"]})


def test_prompts_limit_absolute_wording():
    """'항상' 같은 단정 표현: 출제는 예외가 없을 때만 쓰고, 검사는 예외가 있으면 거짓으로 본다 (2026-12-06 사람 채점 1번, #375).
    실제 모델이 거르는지는 채점한 70개로 확인했다 (docs/modules/tutor_quiz.md)."""
    assert "예외가 없을 때만" in qz.SYSTEM and "항상" in qz.SYSTEM
    assert "예외가 하나라도 있으면 거짓" in qz.CHECK_SYSTEM
