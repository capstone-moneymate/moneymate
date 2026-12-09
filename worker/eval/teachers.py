"""1-5 교사 세 가지 (사람1, #238). 같은 가상 학습자·같은 퀴즈 은행·같은 BKT 로 가르친다.

① fixed  고정 순서: 개념 사전 순서(선수 관계를 보지 않는다)대로 돌아가며 용어 뜻. BKT 를 보지 않는다
② rules  규칙만: 배울 준비가 된(#199 ready) 개념 중 BKT 알 확률이 가장 낮은 것. 종류는 알 확률로 정한다
          (0.5 미만 용어 뜻 / 0.8 미만 사례 분류 / 그 이상 칩 빈칸). 목표 개념이 모두 0.95 를 넘으면 끝
③ agent  튜터 에이전트(tutor.agent, Opus). 제거 실험: no_bkt(알 확률을 늘 처음 값으로 보여 줌), no_prereq(선수 관계 없는 개념 사전).
          확신은 본 비교에서 넘기지 않고(가정 없이 같은 정보로), 따로 잡음 0 / 0.4 로 넣어 효과를 본다 (eval.run 의 conf 설정)
④ plain_llm  그냥 LLM (#319): 같은 모델에게 알 확률·개념 사전·규칙·코드 안전장치 없이 가르치게 한다 (아래 PLAIN_SYSTEM)
공정하게: 세 조건 모두 퀴즈 상한이 같고, 답한 뒤 해설을 보여 준다(학습자가 배울 기회). 틀리면 고정·규칙도 설명을 한 번 보여 준다
(에이전트는 설명을 스스로 고른다). 학습자가 퀴즈를 맞혔는지·알게 됐는지는 숨긴 상태로 기록한다.
"""
import json
import random
from dataclasses import dataclass, field

from concepts.prereq_check import KNOW_P, ready_concepts
from eval.learner import Learner
from learner import bkt
from tutor import agent as ag
from tutor import quiz as qz


class MemMastery:
    """메모리 BKT. 사람2 learner.bkt 와 같은 식. 값은 params (기본 bkt.DEFAULT = 지금 앱의 값). 사람2 가 값을 바꾸기 전에도
    실험에서 다른 값으로 돌려 볼 수 있게 받는다 (eval.run --bkt). blind=True 면 제거 실험 no_bkt:
    갱신은 하지만 늘 처음 값을 보여 준다 (에이전트가 진도를 못 본다)."""

    def __init__(self, concepts, blind: bool = False, params: bkt.Params = bkt.DEFAULT):
        self.params = params
        self.p = {c: params.p_init for c in concepts}
        self.blind = blind
        # 답마다 (개념, 답 전 알 확률, 답 뒤 알 확률). 증거 세기·가르치는 중 진단을 세션 기록으로 바로 계산한다 (2026-12-04)
        self.trace: list[tuple[str, float, float]] = []

    def get_mastery(self, user_id=None) -> dict[str, float]:
        return {c: self.params.p_init for c in self.p} if self.blind else dict(self.p)

    def answer(self, user_id, quiz, response, correct, confidence, **kw) -> float:
        # 사례 분류는 앱(tutor.mastery, #331)처럼 사례마다 채점한 결과로 한 번에 고친다
        parts = kw.get("parts") or qz.grade_parts(quiz, response)
        prev = self.p.get(quiz.concept, self.params.p_init)
        self.p[quiz.concept] = (bkt.update_parts(prev, parts, qz.part_guess(quiz), self.params) if parts
                                else bkt.update(prev, correct, quiz.guess_p, self.params))
        self.trace.append((quiz.concept, prev, self.p[quiz.concept]))
        return self.params.p_init if self.blind else self.p[quiz.concept]


@dataclass
class Episode:
    """세션 하나의 기록. mastered_at: 숨긴 상태로 목표 개념을 모두 알게 된 순간까지 낸 퀴즈 수 (끝까지 못 가면 None)."""
    targets: list[str]
    quizzes: int = 0
    explains: int = 0
    explained: list[dict] = field(default_factory=list)   # 설명마다 {"concept", "knew"}: 이미 아는 개념이면 헛설명
    mastered_at: int | None = None
    history: list[dict] = field(default_factory=list)
    finished_by: str = ""

    def check(self, learner: Learner):
        if self.mastered_at is None and all(learner.knows(t) for t in self.targets):
            self.mastered_at = self.quizzes


def _ask(q: qz.Quiz, learner: Learner, mastery, ep: Episode, conf_on: bool = True):
    """퀴즈 하나: 학습자가 답하고 → BKT 갱신 → 해설을 보고 배울 기회. (정답 여부, 확신) 을 돌려준다."""
    knew = learner.knows(q.concept)
    ans, conf = learner.respond(q)
    correct = qz.grade(q, ans)
    ep.quizzes += 1
    mastery.answer("sim", q, ans, correct, conf if conf_on else None)
    learned = learner.study(q.concept, "feedback")
    ep.history.append({"concept": q.concept, "kind": q.kind, "correct": correct, "knew": knew, "learned": learned})
    ep.check(learner)
    return correct, conf


def _explain(concept: str, learner: Learner, ep: Episode):
    ep.explained.append({"concept": concept, "knew": learner.knows(concept)})
    learner.study(concept, "explain")
    ep.explains += 1
    ep.check(learner)


def fixed(scope, targets, learner: Learner, draw, mastery, cap: int) -> Episode:
    ep = Episode(targets)
    ep.check(learner)
    i = misses = 0
    while ep.quizzes < cap:
        c = scope[i % len(scope)]
        i += 1
        try:
            q = draw(None, c, "용어 뜻")
        except qz.QuizError:
            misses += 1
            if misses >= len(scope):   # 한 바퀴 내내 없다: 은행에 용어 뜻 퀴즈가 없음 (그대로 두면 끝나지 않는다, #239 리뷰)
                raise qz.QuizError("퀴즈 은행에 이 범위의 용어 뜻 퀴즈가 없어요") from None
            continue
        misses = 0
        correct, _ = _ask(q, learner, mastery, ep)
        if not correct:
            _explain(c, learner, ep)
    ep.finished_by = "quiz_limit"
    return ep


RULE_KINDS = (("용어 뜻", 0.5), ("사례 분류", 0.8), ("칩 빈칸", 1.01))
FALLBACK = ("용어 뜻", "사례 분류", "틀린 설명", "O/X")


def rule_kind(p: float) -> str:
    return next(k for k, upper in RULE_KINDS if p < upper)


def rules(scope, targets, edges, learner: Learner, draw, mastery, cap: int) -> Episode:
    ep = Episode(targets)
    ep.check(learner)
    while ep.quizzes < cap:
        m = mastery.get_mastery()
        if all(m[t] >= KNOW_P for t in targets):
            ep.finished_by = "all_known"
            return ep
        ready = [c for c in ready_concepts("sim", scope, edges, m) if m[c] < KNOW_P]
        if not ready:   # 순환을 끊은 개념 사전이라 뿌리는 늘 준비됨. 그래도 없으면 범위에서 가장 낮은 것
            ready = [c for c in scope if m[c] < KNOW_P]
        c = min(ready, key=lambda x: (m[x], scope.index(x)))
        q = None
        for kind in (rule_kind(m[c]), *FALLBACK):
            try:
                q = draw(None, c, kind)
                break
            except qz.QuizError:
                continue
        if q is None:
            break
        correct, _ = _ask(q, learner, mastery, ep)
        if not correct:
            _explain(c, learner, ep)
    ep.finished_by = ep.finished_by or "quiz_limit"
    return ep


def agent(cmap: ag.ConceptMap, targets, learner: Learner, draw, mastery, cap: int, title: str = "",
          order: str = ag.DEFAULT_ORDER, evidence: bool = False) -> tuple[Episode, ag.Session]:
    """튜터 에이전트로 가르친다 (Opus 호출, 비용 발생). 설명 사건이 오면 학습자가 배울 기회를 얻는다.
    확신은 학습자가 낸 것을 그대로 넘긴다 (Learner.conf_noise 가 None 이면 None).
    evidence=True 는 앱에 넣지 않은 증거 규칙 두 줄을 더한 튜터 (1-5 조건 agent_evidence, tutor.agent.EVIDENCE_LINES)."""
    ep = Episode(targets)
    ep.check(learner)
    s = ag.Session("sim", cmap, targets, mastery, card=title, max_quizzes=cap, quiz_maker=draw, order=order,
                   evidence=evidence)
    seen = 0
    s = ag.start(s)
    while True:
        for e in s.events[seen:]:
            if e["type"] == "explain":
                _explain(e["concept"], learner, ep)
        seen = len(s.events)
        if s.status != "waiting":
            ep.finished_by = s.finished_by or s.status
            return ep, s
        _, q = s.pending
        knew = learner.knows(q.concept)
        ans, conf = learner.respond(q)
        ep.quizzes += 1
        learned = learner.study(q.concept, "feedback")   # 답한 뒤 해설 (화면의 graded 이벤트)
        ep.history.append({"concept": q.concept, "kind": q.kind, "correct": qz.grade(q, ans), "knew": knew,
                           "learned": learned})
        ep.check(learner)
        s = ag.answer(s, ans, conf)   # 확신은 학습자가 낸 그대로 (기본 None: 본 비교는 확신 없이)


# --- ④ 그냥 LLM (#319) ---
# 같은 모델(Opus, effort low)에게 우리가 만든 것을 빼고 가르치게 한다. "LLM 을 그냥 붙인 것과 뭐가 다르냐"에 답하는 비교 조건.
# 빼는 것: 알 확률(BKT) 상태, 선수 관계·헷갈리는 짝, 목표 먼저·종류 고르는 규칙, 코드 안전장치(#254 끝내기 거절, #289 must_ask),
#          도구 입력의 reason. 퀴즈 결과는 맞음/틀림만 돌려준다.
# 같게 두는 것: 모델, 학습자, 퀴즈 은행, 마지막 시험, 퀴즈 상한, 모델 호출 상한(ag.MAX_CALLS), 할 수 있는 행동(퀴즈·설명·끝내기).
# 개념 이름은 목표와 범위(선수 개념 포함) 모두 알려 준다. 무엇이 무엇의 기초인지는 알려 주지 않는다.
PLAIN_SYSTEM = (
    "너는 경제 초보자 학습 서비스의 튜터다. 학습자가 뉴스를 읽기 전에 <lesson> 의 목표 개념을 가르친다. "
    "도구로 퀴즈를 내거나 개념을 설명할 수 있고, 다 가르쳤으면 go_main 으로 끝낸다. "
    "퀴즈는 <lesson> 의 max_quizzes 개까지 낼 수 있다. <lesson> 에 max_explains 가 있으면 설명은 그 횟수까지다. "
    "한 번에 도구 하나만 부른다. "
    "매수·매도 권유나 주가 예측은 쓰지 않는다."
)


def plain_tools(concepts) -> list[dict]:
    def tool(name, desc, props):
        return {"name": name, "description": desc, "strict": True,
                "input_schema": {"type": "object", "properties": props, "required": list(props),
                                 "additionalProperties": False}}
    concept = {"type": "string", "enum": list(concepts)}
    return [
        tool("ask_quiz", "개념 하나를 퀴즈로 낸다. 학습자가 답하면 맞았는지가 돌아온다.",
             {"concept": concept, "kind": {"type": "string", "enum": list(qz.KINDS)}}),
        tool("explain", "개념을 짧게 설명한다.", {"concept": concept, "text": {"type": "string"}}),
        tool("go_main", "가르치기를 끝낸다.", {}),
    ]


def plain_llm(scope, targets, learner: Learner, draw, mastery, cap: int, title: str = "",
              max_explains: int | None = None) -> tuple[Episode, dict]:
    """그냥 LLM 으로 가르친다 (Opus 호출, 비용 발생). mastery 는 기록용으로 갱신만 하고 모델에게 보여 주지 않는다.
    max_explains: 설명 상한 (None 이면 없음). 가상 학습자는 설명 한 번을 퀴즈 해설과 같은 배울 기회로 쳐서, 상한 없는
    그냥 LLM 이 설명을 많이 할수록 유리했다 (#319 첫 결과: 세션 평균 4.5번, 에이전트 2.5번, 에이전트 최대 4번).
    상한을 두면 lesson 에 알려 주고, 넘는 explain 은 오류로 돌려주고 세지 않는다.
    돌려주는 dict: calls(모델 호출 수), log(도구·입력)."""
    ep = Episode(targets)
    ep.check(learner)
    lesson = {"card": title, "targets": list(targets), "concepts": list(scope), "max_quizzes": cap}
    if max_explains is not None:
        lesson["max_explains"] = max_explains
    messages = [{"role": "user", "content": f"<lesson>\n{json.dumps(lesson, ensure_ascii=False)}\n</lesson>\n가르치기를 시작해."}]
    tools, calls, log, nudged = plain_tools(scope), 0, [], False
    while True:
        if calls >= ag.MAX_CALLS:
            ep.finished_by = "call_limit"
            break
        calls += 1
        resp = ag.create("eval_plain", note=f"plain call={calls}", model=ag.MODEL, max_tokens=4000, system=PLAIN_SYSTEM,
                         tools=tools, tool_choice={"type": "auto", "disable_parallel_tool_use": True},
                         output_config={"effort": ag.EFFORT}, messages=messages, cache_control={"type": "ephemeral"})
        messages.append({"role": "assistant", "content": [b.to_dict() for b in resp.content]})
        uses = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not uses:
            if resp.stop_reason == "end_turn" and not nudged:   # 에이전트와 같게: 글만 쓰면 한 번만 다시 부탁
                nudged = True
                messages.append({"role": "user", "content": "도구 하나를 골라 주세요."})
                continue
            ep.finished_by = "no_tool" if resp.stop_reason == "end_turn" else f"stop:{resp.stop_reason}"
            break
        u = uses[0]
        args = dict(u.input)
        log.append({"tool": u.name, "input": {k: v for k, v in args.items() if k != "text"}})
        if u.name == "go_main":
            ep.finished_by = "go_main"
            break
        if u.name == "explain":
            if max_explains is not None and ep.explains >= max_explains:
                messages.append({"role": "user", "content": [ag._result(u.id, "설명 상한이에요. 퀴즈를 내거나 끝내 주세요.", True)]})
                continue
            _explain(args["concept"], learner, ep)
            messages.append({"role": "user", "content": [ag._result(u.id, "설명을 보여 줬어요.")]})
            continue
        if u.name == "ask_quiz":
            try:
                q = draw(None, args["concept"], args["kind"])
            except qz.QuizError as e:
                messages.append({"role": "user", "content": [ag._result(u.id, str(e), True)]})
                continue
            correct, _ = _ask(q, learner, mastery, ep, conf_on=False)
            if ep.quizzes >= cap:   # 에이전트와 같게: 마지막 퀴즈 뒤에는 모델을 부르지 않고 끝낸다
                ep.finished_by = "quiz_limit"
                break
            messages.append({"role": "user", "content": [ag._result(u.id, {"concept": q.concept, "correct": correct})]})
            continue
        messages.append({"role": "user", "content": [ag._result(u.id, f"모르는 도구: {u.name}", True)]})
    return ep, {"calls": calls, "log": log}


PRIOR_KIND, PRIOR_PER = "용어 뜻", 2


def prior_record(card_bank: dict, scope, learner: Learner, mastery, rng: random.Random, per: int = PRIOR_PER) -> list[dict]:
    """과거 기록: 세션 전에 학습자가 범위의 개념마다 은행의 용어 뜻 퀴즈 앞 per 개를 혼자 푼다 (교사 없음).
    실제 서비스에서는 BKT 가 카드를 넘어 쌓여서, 기초를 아는 학습자는 앞선 카드에서 이미 맞힌 기록이 있다. 기록이 없으면
    아는 선수 개념도 처음 값(p_init)에서 시작해 퀴즈 6개를 확인에만 쓴다 (2026-11-24 기록 없이 돌린 규칙 조건에서 확인).
    답은 세션과 같은 respond / grade 로 숨긴 상태대로 (아는 개념도 실수, 모르는 개념은 찍기). 배우지 않는다 (지난 일).
    교사에게 숨긴 상태가 아니라 잡음 섞인 답 기록만 BKT 로 넘긴다. 세션 퀴즈 수에 세지 않는다. 씨앗이 따로라 세 조건이 같다."""
    saved, learner.rng = learner.rng, rng
    out = []
    try:
        for c in scope:
            for d in card_bank["teach"].get(f"{c}|{PRIOR_KIND}", [])[:per]:
                q = qz.Quiz(**d)
                ans, _ = learner.respond(q)
                correct = qz.grade(q, ans)
                mastery.answer("sim", q, ans, correct, None)
                out.append({"concept": c, "correct": correct})
    finally:
        learner.rng = saved
    return out


def final_test(test_bank: dict, targets, learner: Learner, rng: random.Random) -> tuple[int, int]:
    """마지막 고정 시험: 목표 개념마다 시험용 퀴즈 (가르칠 때 안 쓴 것). 배우지 않고 답만. (맞힘, 문제 수)."""
    saved, learner.rng = learner.rng, rng
    right = total = 0
    try:
        for t in targets:
            for d in test_bank.get(t, []):
                q = qz.Quiz(**d)
                ans, _ = learner.respond(q)
                right += qz.grade(q, ans)
                total += 1
    finally:
        learner.rng = saved
    return right, total
