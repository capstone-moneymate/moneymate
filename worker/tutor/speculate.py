"""튜터 미리 돌리기 (#340). 사용자가 퀴즈를 푸는 동안, 올 수 있는 답마다 튜터의 다음 행동을 미리 받아 둔다.

왜: 답을 낸 뒤 다음 문제까지 튜터 호출 1번(설명이 끼면 2번, 3~9초)을 화면이 기다렸다 (2026-11-30 측정).
튜터가 답 뒤에 받는 결과는 (정답 여부, 확신) 네 가지뿐이고 알 확률은 코드(BKT)가 계산하므로, 답이 오기 전에 만들 수 있다.
사례 분류만 다르다 (#331): 사례마다 채점해서 결과가 (맞힌 사례 수, 묶은 확신)으로 갈린다. 사례 3개면 여덟 가지다.
알 확률은 맞힌 수로만 정해지고(bkt.update_parts 는 칸 순서와 상관없다) 튜터도 맞힌 수만 받는다 (cases_correct).

하는 일
1. 퀴즈가 나가면 세션을 가정마다 복사한다: 맞음·확실해요 / 맞음·헷갈려요 / 틀림·확실해요 / 틀림·헷갈려요 (CASES).
   사례 분류는 맞힌 수(전부 ~ 0개) × 확실해요·헷갈려요 (cases_for).
2. 복사본마다 "그 답이 왔다"는 결과 메시지를 실제와 같은 함수(agent.answer_message)로 만들어 넣고,
   실제와 같은 튜터 루프(agent._advance)를 다음 퀴즈나 끝까지 돌린다. DB 에는 쓰지 않는다 (mastery.preview).
3. 실제 답을 채점한 뒤(agent.grade) 그 답의 가정을 찾는다. 가정의 결과 메시지가 실제 메시지와 글자까지 같으면
   복사본이 받아 둔 대화·이벤트를 실제 세션에 붙인다. 다르거나 실패했으면 쓰지 않고, 부르는 쪽이 전처럼 그 자리에서 부른다.
튜터의 규칙 글·도구·대화는 그대로다. 튜터가 받는 메시지가 실제와 같아서 고르는 내용도 같은 조건에서 나온다.

비용: 가정 수만큼 튜터 호출이 늘어난다 (카드 1장 약 $0.08 → 약 $0.23, 2026-12-02 운영 기록으로 어림). 그래서
- 환경 변수 TUTOR_SPECULATE=1 일 때만 한다 (기본은 꺼짐)
- 이번 달 비용이 월 한도의 BUDGET_SHARE 를 넘으면 하지 않는다 (카드 만들기와 실제 튜터 호출 몫을 남긴다)
- 실제 답이 오면 쓰이지 않을 가정은 다음 모델 호출 전에 멈춘다 (Session.cancel). 이미 보낸 호출은 끝까지 가고 비용도 든다
비용 기록(llm_cost_log)의 note 에 spec=O2 처럼 붙는다 (O 맞음 / X 틀림, 2 확실해요 / 1 헷갈려요).
사례 분류는 spec=2/3-1 처럼 붙는다 (사례 3개 중 2개 맞힘, 헷갈려요).
"""
import logging
import os
import threading
from dataclasses import dataclass, replace

import config
from tutor import agent as ag

log = logging.getLogger(__name__)

CASES = ((True, 2), (True, 1), (False, 2), (False, 1))   # (정답 여부, 확신). 화면은 확신을 꼭 골라야 답을 낼 수 있다
BUDGET_SHARE = 0.8    # 이번 달 비용이 월 한도의 이 비율을 넘으면 미리 돌리지 않는다
WAIT_S = 60           # 실제 답이 왔을 때 아직 도는 가정을 기다리는 시간. 넘으면 그 자리에서 새로 부른다


def cases_for(q) -> list[tuple]:
    """이 퀴즈에 올 수 있는 답: (정답 여부, 확신, 칸별 결과 또는 None) 목록.
    사례 분류는 맞힌 사례 수마다 (agent.grade 가 칸별로 채점하는 조건과 같다, quiz.grade_parts). 확신은 사례별 확신을 묶은 값이라
    맞힌 수와 상관없이 둘 다 나올 수 있다 (quiz.combine_confidence). 칸 순서는 알 확률에 영향이 없어 앞에서부터 맞힌 것으로 둔다."""
    if q.kind == "사례 분류" and isinstance(q.key, list):
        n = len(q.key)
        return [(k == n, confidence, [True] * k + [False] * (n - k)) for k in range(n, -1, -1) for confidence in (2, 1)]
    return [(correct, confidence, None) for correct, confidence in CASES]


def enabled() -> bool:
    return os.environ.get("TUTOR_SPECULATE", "0") == "1"


def allowed() -> bool:
    """비용 여유가 있는가 (tutor/bank.py 의 fill_allowed 와 같은 방식)."""
    from generate.llm_client import month_spent

    return month_spent() < config.LLM_MONTHLY_LIMIT_USD * BUDGET_SHARE


class _Fixed:
    """가정 속의 지식 상태: 그 답을 기록한 뒤의 값으로 고정돼 있고 읽기만 된다."""

    def __init__(self, mastery: dict[str, float]):
        self._m = mastery

    def get_mastery(self, user_id: str) -> dict[str, float]:
        return dict(self._m)

    def answer(self, *args, **kwargs):
        raise RuntimeError("미리 돌리기에서는 답을 기록하지 않아요")


@dataclass
class Branch:
    correct: bool
    confidence: object
    s: ag.Session                        # 실제 세션의 복사본
    stop: threading.Event                # 켜지면 다음 모델 호출 전에 멈춘다
    real: object = None                  # 실제 세션의 지식 상태 (preview 로 읽기만 한다)
    parts: list[bool] | None = None      # 사례 분류: 가정한 칸별 결과 (맞힌 수만 뜻이 있다)
    answer_msg: dict | None = None       # 가정으로 만든 결과 메시지
    base: tuple[int, int, int] = (0, 0, 0)   # 결과 메시지까지 넣은 뒤의 messages·events·log 길이. 그 뒤가 새로 받은 것
    ok: bool = False                     # 다음 퀴즈나 끝까지 갔다
    thread: threading.Thread | None = None


def _run(b: Branch) -> None:
    """복사본에 가정한 답을 넣고 튜터를 돌린다. agent.grade 와 같은 순서이고 기록(mastery.answer)만 뺐다."""
    s = b.s
    try:
        tool_use_id, q = s.pending
        p, after = b.real.preview(s.user, q, b.correct, b.confidence, b.parts)
        s.mastery = _Fixed(after)
        s.log[-1]["result"] = {"correct": b.correct, "confidence": b.confidence}
        # 이 이벤트는 자리만 맞춘다. 실제 세션에는 agent.grade 가 넣은 것(사례별 결과 포함)이 남는다
        s.events.append(ag.graded_event(q, b.correct, b.parts))
        s.pending, s.status = None, "running"
        b.answer_msg = ag.answer_message(tool_use_id, q, b.correct, b.confidence, p, ag.tool_ready(s), b.parts)
        s.messages.append(b.answer_msg)
        b.base = (len(s.messages), len(s.events), len(s.log))
        ag._advance(s)
        b.ok = s.status in ("waiting", "done") and s.finished_by != "cancelled"
    except Exception as e:   # 모델 오류·월 한도·DB 오류: 이 가정은 못 쓴다. 실제 답이 오면 전처럼 그 자리에서 부른다
        log.warning("미리 돌리기 실패 (%s): %s", s.spec, e)


def _thread(fn) -> threading.Thread:
    t = threading.Thread(target=fn, daemon=True)
    t.start()
    return t


class Speculation:
    """퀴즈 하나에 대한 미리 돌리기. 만들 때 세션을 복사하므로, 세션이 바뀌지 않는 동안(세션 잠금을 쥐고) 만든다.
    spawn: 가정 하나를 돌리는 방법 (테스트에서는 바로 실행하고 None 을 돌려준다)."""

    def __init__(self, s: ag.Session, cases=None, spawn=None):
        spawn = spawn or _thread
        self.tool_use_id = s.pending[0]
        self.branches: dict[tuple, Branch] = {}   # 열쇠: (정답 여부, 확신), 사례 분류는 (정답 여부, 확신, 맞힌 수)
        for correct, confidence, *rest in (cases if cases is not None else cases_for(s.pending[1])):
            parts = rest[0] if rest else None
            stop = threading.Event()
            label = f"{sum(parts)}/{len(parts)}-{confidence}" if parts is not None else f"{'O' if correct else 'X'}{confidence}"
            copy = replace(s, messages=list(s.messages), events=list(s.events), log=[dict(x) for x in s.log],
                           spec=label, hold=s.pending[1], cancel=stop.is_set)
            key = (correct, confidence) if parts is None else (correct, confidence, sum(parts))
            self.branches[key] = Branch(correct, confidence, copy, stop, real=s.mastery, parts=parts)
        for b in self.branches.values():
            b.thread = spawn(lambda b=b: _run(b))

    def cancel(self, keep: Branch | None = None) -> None:
        for b in self.branches.values():
            if b is not keep:
                b.stop.set()

    def take(self, s: ag.Session, wait: bool = True) -> bool | None:
        """agent.grade(s) 뒤에 부른다. 실제 답과 같은 가정의 결과를 세션에 붙인다.
        True: 붙였다 (세션이 다음 퀴즈를 기다리거나 끝났다). False: 쓸 수 없다 → 부르는 쪽이 agent.resume(s).
        None: 그 가정이 아직 도는 중이다 (wait=False 일 때만. 뒤에서 wait=True 로 다시 부른다)."""
        # 실제 답의 결과 메시지와 글자까지 같은 메시지를 만든 가정을 찾는다 (사례 분류는 맞힌 수까지 메시지에 들어 있다).
        # 가정이 아직 메시지를 못 만들었으면(퀴즈가 나가자마자 답이 온 경우) 없는 것으로 본다
        b = next((x for x in self.branches.values() if x.answer_msg is not None and x.answer_msg == s.messages[-1]), None)
        self.cancel(keep=b)
        if b is None:
            return False
        if b.thread is not None and b.thread.is_alive():
            if not wait:
                return None
            b.thread.join(WAIT_S)
            if b.thread.is_alive():
                b.stop.set()
                return False
        return _adopt(s, b)


def _adopt(s: ag.Session, b: Branch) -> bool:
    n_msg, n_ev, n_log = b.base
    f = b.s
    # 가정이 실제와 같았는지: 결과 메시지가 글자까지 같아야 한다 (알 확률·상태가 예상과 다르면 여기서 걸린다)
    if not b.ok or s.status != "running" or (len(s.messages), len(s.events), len(s.log)) != b.base \
            or s.messages[-1] != b.answer_msg:
        return False
    s.messages.extend(f.messages[n_msg:])
    s.log.extend({**x, "spec": f.spec} for x in f.log[n_log:])
    s.calls, s.quizzes = f.calls, f.quizzes
    s.go_main_refused, s.ask_refused = f.go_main_refused, f.ask_refused
    s.pending = f.pending
    # agent 와 같은 순서: 이벤트를 먼저 넣고 상태를 바꾼다 (GET 은 잠금 없이 읽는다)
    s.events.extend(f.events[n_ev:])
    s.finished_by = f.finished_by
    s.status = f.status
    return True


def start(s: ag.Session, spawn=None) -> Speculation | None:
    """지금 기다리는 퀴즈의 미리 돌리기를 시작한다. 하지 않으면 None:
    꺼져 있음 / 기다리는 퀴즈가 없음 / 마지막 퀴즈(답 뒤에 모델을 부르지 않는다) / 비용 여유 없음."""
    if not enabled() or s.status != "waiting" or not s.pending or s.quizzes >= s.max_quizzes:
        return None
    try:
        if not allowed():
            return None
    except Exception as e:   # 비용을 못 읽으면 하지 않는다 (없어도 되는 기능)
        log.warning("미리 돌리기 비용 확인 실패: %s", e)
        return None
    return Speculation(s, spawn=spawn)
