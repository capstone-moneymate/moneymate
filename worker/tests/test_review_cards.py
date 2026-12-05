"""scripts/review_cards.py (탭 1 카드 사람 검수). DB 없이 보여 주기·기록·나누기를 본다."""
from datetime import datetime

import pytest

from scripts import review_cards as rc

CARD = {
    "id": 367, "card_date": "2026-11-19", "card_type": 1, "status": "pending", "ticker": None,
    "title": "SK하이닉스 4.19% 상승, 거래량은 평소 수준",
    "slides": [{"label": "무슨 일이 있었나요?", "heading": "11월 18일 SK하이닉스가 4.19% 올랐어요",
                "body": "전 거래일보다 4.19% 올랐어요.", "facts": [{"label": "종가", "value": "1,144,000원"}]}],
    "source_links": [{"name": "SK하이닉스", "url": "https://example.com/x", "published_date": "2026-11-18"}],
    "model_info": {"model": "sonnet", "reviews": [{"decision": "rejected", "by": "B", "at": "2026-12-01T09:00:00+09:00",
                                                    "reason": "해설 오타"}]},
}
STEPS = [
    {"step_no": 1, "kind": "concept", "content": {"title": "거래량이 뭘까요?", "body": "손바뀜의 양이에요.",
                                                  "terms": [{"term": "거래량", "desc": "거래된 주식 수"}],
                                                  "concept_ids": ["volume_spike"]}, "answer": None},
    {"step_no": 2, "kind": "quiz", "content": {"question": "0.9배는?", "options": ["급증", "조금 적음"],
                                               "concept_ids": ["volume_spike"]},
     "answer": {"correct": 1, "explanation": "평균의 90%예요."}},
    {"step_no": 3, "kind": "causal_order",
     "content": {"question": "순서대로 놓아 보세요.", "items": [{"label": "성장주 가치평가", "concept_id": "growth_valuation"},
                                                          {"label": "기준금리 동결", "concept_id": "rate_hold"}]},
     "answer": {"correct": ["rate_hold", "growth_valuation"], "change": "up", "direction": "down",
                "explanation": "아래쪽으로 힘이 작용해요.", "evidence_quote": "결정: 기준금리 동결"}},
    {"step_no": 4, "kind": "judgement", "content": {"context": "4.19% 올랐어요.", "question": "어떻게 볼까요?",
                                                    "choices": ["지켜봐요", "아직 판단하기 어렵다"]},
     "answer": {"chain": ["volume_spike"], "counter": []}},
]


def test_render_marks_answers_and_order():
    text = rc.render_card(CARD, STEPS)
    assert "#367" in text and "[pending]" in text
    assert "2) 조금 적음   <- 정답" in text
    assert "1) 급증   <- 정답" not in text
    assert "정답 순서: 기준금리 동결 -> 성장주 가치평가" in text  # concept_id 를 이름으로 바꿔 보여 준다
    assert "채점 경로(chain): volume_spike / 반론(counter): -" in text
    assert "숫자: 종가 1,144,000원" in text
    assert "검수 기록: 2026-12-01T09:00:00+09:00 B rejected - 해설 오타" in text


def test_render_shows_banned():
    assert "!! 금지 표현 후보: 사세요" in rc.render_card(CARD, STEPS, ["사세요"])


def test_card_texts_skip_ids_and_urls():
    texts = rc.card_texts(CARD, STEPS)
    assert "평균의 90%예요." in texts and "기준금리 동결" in texts
    assert "volume_spike" not in texts and "https://example.com/x" not in texts


def test_banned_found_in_explanation():
    steps = [dict(STEPS[1], answer={"correct": 1, "explanation": "지금 매수 추천 구간이에요."})]
    assert rc.banned_in(CARD, steps) == ["매수 추천"]
    assert rc.banned_in(CARD, STEPS) == []


def test_review_entry():
    at = datetime(2026, 12, 5, 21, 0, tzinfo=rc.KST)
    assert rc.review_entry("published", " C ", None, at) == {
        "decision": "published", "by": "C", "at": "2026-12-05T21:00:00+09:00"}
    assert rc.review_entry("rejected", "C", "정답이 둘", at)["reason"] == "정답이 둘"


@pytest.mark.parametrize("decision,by,reason", [("rejected", "C", " "), ("published", " ", None), ("pending", "C", None)])
def test_review_entry_refuses(decision, by, reason):
    with pytest.raises(ValueError):
        rc.review_entry(decision, by, reason)


def test_split_bulk_holds_banned_cards():
    bad = dict(CARD, id=2, title="지금 사세요")
    ok, held = rc.split_bulk([CARD, bad], {367: STEPS, 2: []})
    assert ok == [367]
    assert held == {2: ["사세요"]}


def test_parser_requires_by():
    with pytest.raises(SystemExit):
        rc.build_parser().parse_args(["approve", "1"])
    args = rc.build_parser().parse_args(["approve", "--until", "2026-12-04", "--by", "C", "--yes"])
    assert str(args.until) == "2026-12-04" and args.ids == [] and args.yes
