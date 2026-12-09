"""출제 에이전트 (기술확정안 "문제 생성·검증" 6·7·8단계).

사용 예:
    from generate.compose import compose
    result = compose(source, classify_result, card_date=date(2026, 11, 2))
    result.card_id   # 저장된 카드 id (검증을 끝내 통과 못 하면 None)

하는 일
1. 출제: Claude Sonnet 이 1차 자료와 유형·시작 개념을 받고 tools.py 도구를 스스로 불러 숫자·경로를 얻은 뒤
   카드뉴스·단계를 submit_card 도구로 낸다. tool use 루프는 직접 돌리고, API 호출은 MAX_CALLS 번까지만.
2. 검증·수정: 코드가 검사한다 (유형별 단계 순서, 개념 id, 인과 순서는 B의 validators, 차트 숫자는 다시 계산,
   보기·정답 번호, 금지 표현, key_facts). 실패하면 이유를 submit_card 의 결과로 돌려줘 고치게 하고, 최대 MAX_REPAIRS 번.
   통과 여부는 코드가 정한다. 검토 에이전트(독립 풀이)는 담당이 정해지면 review 인자로 붙인다.
3. 저장: 통과하면 cards(status='pending')·card_sources·steps 에 넣고, 이 카드를 만든 compose 호출의
   llm_cost_log 행에 card_id 를 붙인다 (문제 1개당 비용 집계용).
"""
import json
import random
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from compute import indicators
from concepts.regime import Regime, prompt_note, regime_for_month
from db import get_conn
from generate import tools
from generate.classify import ClassifyResult, Concept, load_concepts
from generate.llm_client import SONNET, cost_usd, create
from validate.validators import find_banned, find_duplicates, verify

PROMPT = (Path(__file__).parent / "prompts" / "compose.md").read_text(encoding="utf-8")
MAX_CALLS = 15  # 출제 1건에 쓰는 Sonnet 호출 상한 (수정 포함)
MAX_REPAIRS = 3  # 검증 실패 후 고쳐 쓰기 상한 (기술확정안)
STEP_ORDER = {
    1: ["concept", "quiz", "chart", "judgement"],
    2: ["concept", "quiz", "causal_order", "chart", "judgement"],
    3: ["concept", "judgement"],
}
# 중복 검사: 최근 며칠 치 quiz·chart 문제와 비교한다 (B의 find_duplicates, docs/modules/validators.md)
DUPLICATE_DAYS = 30
DUPLICATE_KINDS = ("quiz", "chart")  # 판단해보기 질문은 틀이 비슷해 다른 사건도 걸리므로 뺀다 (B와 합의)
# 차트 화면이 그릴 기간: 하루를 보는 문제(volume_ratio·rsi)는 end_date 에서 이만큼 앞부터 (달력일)
CHART_DISPLAY_DAYS = 90
# 기간을 보는 문제: 화면도 문제 기간만 그린다 (더 넓게 그리면 기간 밖의 더 큰 막대가 보여 답이 달라진다)
PERIOD_METRICS = ("top_volume_date", "return_pct")


class ComposeError(RuntimeError):
    pass


@dataclass
class ComposeResult:
    card_id: int | None
    card: dict | None
    errors: list[str]  # 마지막 검증 실패 이유 (통과하면 빈 목록)
    calls: int = 0
    repairs: int = 0
    cost_usd: float = 0.0
    request_ids: list[str] = field(default_factory=list)
    # 이 카드를 만들 때 쓴 경기 국면과 근거 (concepts/regime.py, #174). model_info.regime 에 저장한다
    regime: Regime | None = None


# --- 카드 스키마 (submit_card 입력) ---

def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def card_schema() -> dict:
    # 개념 id 는 문자열로 받고 사전에 있는지는 validate_card 가 확인한다
    cid = {"type": "string"}
    ids = {"type": "array", "items": cid}
    text = {"type": "string"}
    texts = {"type": "array", "items": text}

    def step(kind: str, props: dict) -> dict:
        return _obj({"kind": {"type": "string", "const": kind}, "concept_ids": ids, **props})

    return _obj({
        "title": text,
        "slides": {"type": "array", "items": _obj({
            "label": text, "heading": text, "body": text,
            "facts": {"type": "array", "items": _obj({"label": text, "value": text})},
        })},
        "key_facts": {"type": "array", "items": _obj({"text": text, "keywords": texts})},
        "steps": {"type": "array", "items": {"anyOf": [
            step("concept", {"title": text, "body": text,
                             "terms": {"type": "array", "items": _obj({"term": text, "desc": text})}}),
            step("quiz", {"question": text, "options": texts, "answer_index": {"type": "integer"},
                          "explanation": text}),
            step("causal_order", {
                "question": text,
                "items": {"type": "array", "items": _obj({"concept_id": cid, "label": text})},
                "causal": _obj({"start_concept": cid, "change": {"type": "string", "enum": ["up", "down"]},
                                "end_concept": cid, "answer_order": ids,
                                "direction": {"type": "string", "enum": ["up", "down"]}, "evidence_quote": text}),
                "explanation": text,
            }),
            step("chart", {
                "question": text, "ticker": text, "options": texts, "answer_index": {"type": "integer"},
                "explanation": text,
                "chart_check": _obj({"metric": {"type": "string", "enum": list(tools.METRICS)},
                                     "start_date": {"type": ["string", "null"]}, "end_date": text, "value": text}),
            }),
            step("judgement", {"question": text, "context": text, "choices": texts, "chain": ids, "counter": ids}),
        ]}},
    })


# --- 입력 만들기 ---

def build_system(concepts: list[Concept]) -> str:
    """프롬프트 + 인과 사전. 사전은 매번 같아서 캐시된다."""
    lines = [PROMPT, "", "## 인과 사전 (concept_ids 에는 이 id 만. id | 이름 | 테마)"]
    lines += [f"{c.id} | {c.name} | {c.theme}" for c in concepts]
    return "\n".join(lines)


def source_text(source: dict) -> str:
    """에이전트에게 주는 원문. 검증기가 evidence_quote 를 이 글과 대조한다."""
    numbers = source.get("numbers") or {}
    lines = [source["title"]]
    lines += [f"{k}: {v}" for k, v in numbers.items()]
    return "\n".join(lines)


UNKNOWN_TIME = "확인 안 됨 (장 마감 뒤 공시라면 시장 반응은 다음 거래일에 나오므로 아직 반영되지 않았을 수 있음)"


def release_time(source: dict) -> str:
    """발표 시각. DART 는 시각을 주지 않아 published_at 이 없다 → UNKNOWN_TIME.

    2026-11-16 실데이터: LX세미콘 잠정실적(11/3 접수)은 공시일 -3.24%·거래량 0.61배였지만 다음 거래일
    -13.74%·약 3.3배였다. 시각을 모르는데 공시일 값을 반응으로 해석해 "거래량이 급증하지 않았다"고 썼다.
    프롬프트의 "발표 시각을 모르는 자료" 규칙이 이 표시를 보고 반응 해석을 막는다.
    """
    at = source.get("published_at")
    return at.isoformat(timespec="minutes") if at else UNKNOWN_TIME


def build_user(source: dict, cls: ClassifyResult, etf_rows: list[dict]) -> str:
    lines = [
        f"유형: {cls.card_type}  (단계: {' → '.join(STEP_ORDER[cls.card_type])})",
        f"시작 개념: {cls.start_concept or '없음'}",
        f"분류: {source.get('category') or '-'}",
        f"회사·기관: {source.get('issuer_name') or '-'}",
        f"종목(차트·도구에 쓸 티커): {source.get('ticker') or '-'}",
        f"발표일: {source.get('published_date') or '-'}",
        f"발표 시각: {release_time(source)}",
        "",
        "원문 (evidence_quote 는 이 안의 문장을 그대로):",
        source_text(source),
    ]
    if etf_rows:
        lines += ["", "액티브 ETF 보유 변화 (유형 3 판단해보기 context 에 쓴다. 숫자는 그대로):"]
        lines += [json.dumps(r, ensure_ascii=False, default=str) for r in etf_rows]
    return "\n".join(lines)


def _md(d: date) -> str:
    return f"{d.month}/{d.day}"


def _pct(v) -> str:
    """소수 변화율 → 화면 문구 (0.053097 → '+5.3%'). LLM 이 ×100 을 하지 않게 코드가 바꾼다."""
    return f"{float(v) * 100:+.1f}%"


def etf_row_text(etf_code: str, snapshot: date, shares, trend, day, base: date | None) -> dict:
    """holdings_etf 한 행을 에이전트에게 줄 문구로. trend_chg_pct·day_chg_pct 는 소수이고
    NULL 은 비교 대상이 없다는 뜻 (etf_trend.py: 기준일·전일 스냅샷에 없던 종목 = 신규 편입)."""
    if trend is not None:
        trend_text = f"{_md(base)} 대비 {_pct(trend)}" if base else _pct(trend)
    else:
        trend_text = f"{_md(base)} 이후 신규 편입" if base else "추세 기준일 없음"
    return {
        "etf_code": etf_code,
        "기준일": str(snapshot),
        "보유 수량": f"{int(shares):,}주",
        "분기 말 대비 추세": trend_text,
        "전 거래일 대비": _pct(day) if day is not None else "전 거래일에 없던 종목 (신규)",
    }


def load_etf_rows(ticker: str | None) -> list[dict]:
    """그 종목을 담은 ETF 마다 최신 스냅샷의 수량 변화 (문구로 바꾼 것). DB 가 없으면 빈 목록."""
    if not ticker:
        return []
    try:
        with get_conn() as conn:
            rows = conn.execute(
                """SELECT h.etf_code, h.snapshot_date, h.shares, h.trend_chg_pct, h.day_chg_pct, h.trend_base_date
                   FROM holdings_etf h
                   JOIN (SELECT etf_code, max(snapshot_date) AS d FROM holdings_etf GROUP BY etf_code) m
                     ON h.etf_code = m.etf_code AND h.snapshot_date = m.d
                   WHERE h.ticker = %s ORDER BY h.etf_code""",
                (ticker,),
            ).fetchall()
    except psycopg.Error:
        return []
    return [etf_row_text(*r) for r in rows]


# --- 에이전트 루프 ---

# 카드는 submit_card 도구로 받는다. 카드 스키마를 구조화 출력(output_config.format)으로 걸면
# "compiled grammar is too large"(400)라서, 이 도구만 strict 를 끄고 모양은 코드(shape_errors)가 확인한다.
SUBMIT = "submit_card"


def submit_tool() -> dict:
    return {
        "name": SUBMIT,
        "description": "완성한 카드를 낸다. 코드 검증을 통과하면 끝나고, 실패하면 이유가 오류로 돌아오니 고쳐서 다시 낸다.",
        "input_schema": card_schema(),
    }


@dataclass
class _Run:
    messages: list
    system: str
    ctx: tools.ToolContext
    result: ComposeResult
    submit_id: str | None = None  # 마지막 submit_card 호출 id (검증 결과를 이 id 로 돌려준다)
    pending: list = field(default_factory=list)  # submit_card 와 같이 부른 다른 도구의 결과


def _tool_results(blocks, ctx) -> list[dict]:
    out = []
    for b in blocks:
        content, is_error = tools.run_tool(b.name, b.input, ctx)
        out.append({"type": "tool_result", "tool_use_id": b.id, "content": content, "is_error": is_error})
    return out


def _next_card(run: _Run) -> dict:
    """submit_card 가 올 때까지 호출하고 그 입력(카드)을 돌려준다. 호출 상한을 넘으면 ComposeError."""
    while run.result.calls < MAX_CALLS:
        resp = create(
            "compose",
            note=f"source={run.ctx.ref}",
            model=SONNET,
            max_tokens=16000,
            system=run.system,
            tools=tools.TOOLS + [submit_tool()],
            messages=run.messages,
            cache_control={"type": "ephemeral"},  # 도구·시스템·앞선 대화를 캐시 (루프마다 다시 보내므로)
            output_config={"effort": "medium"},
        )
        run.result.calls += 1
        run.result.cost_usd += cost_usd(SONNET, resp.usage)
        run.result.request_ids.append(resp._request_id)
        run.messages.append({"role": "assistant", "content": resp.content})  # thinking 블록까지 그대로 돌려준다

        uses = [b for b in resp.content if b.type == "tool_use"]
        submits = [b for b in uses if b.name == SUBMIT]
        others = [b for b in uses if b.name != SUBMIT]
        if submits:
            run.pending = _tool_results(others, run.ctx)
            run.submit_id = submits[-1].id
            # 같은 턴에 submit_card 를 두 번 불렀으면 앞의 것은 무시했다고 알려 준다
            run.pending += [{"type": "tool_result", "tool_use_id": b.id, "content": "마지막 제출만 봐요",
                             "is_error": True} for b in submits[:-1]]
            return submits[-1].input
        if resp.stop_reason == "tool_use":
            run.messages.append({"role": "user", "content": _tool_results(others, run.ctx)})  # 병렬 호출 결과는 한 메시지에
            continue
        if resp.stop_reason == "end_turn":
            run.messages.append({"role": "user", "content": f"카드는 {SUBMIT} 도구로 내 주세요."})
            continue
        raise ComposeError(f"출제 응답이 끝나지 않았어요: stop_reason={resp.stop_reason}")
    raise ComposeError(f"호출 상한 {MAX_CALLS}회를 넘었어요")


def _send_back(run: _Run, errors: list[str]) -> None:
    """검증 실패 이유를 submit_card 의 결과로 돌려준다."""
    text = "검증에서 아래 문제가 나왔어요. 고친 카드 전체를 다시 내 주세요.\n- " + "\n- ".join(errors)
    run.messages.append({"role": "user", "content": run.pending + [
        {"type": "tool_result", "tool_use_id": run.submit_id, "content": text, "is_error": True}]})
    run.pending = []


# --- 검증 (코드가 통과 여부를 정한다) ---

def _strings(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return []


_PY = {"string": str, "integer": int, "array": list, "object": dict, "null": type(None)}


def shape_errors(value, schema: dict, path: str = "card") -> list[str]:
    """card_schema 모양 확인 (submit_card 가 strict 가 아니어서). 필드 빠짐·타입·const·enum 만 본다."""
    if "anyOf" in schema:
        options = schema["anyOf"]
        if isinstance(value, dict) and "kind" in value:  # 단계는 kind 로 맞는 모양을 고른다
            options = [o for o in options if o.get("properties", {}).get("kind", {}).get("const") == value["kind"]]
        if not options:
            return [f"{path}: 알 수 없는 kind {value.get('kind')}"]
        found = [shape_errors(value, o, path) for o in options]
        return min(found, key=len)
    types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if not any(isinstance(value, _PY[t]) and not (t == "integer" and isinstance(value, bool)) for t in types):
        return [f"{path}: {'/'.join(types)} 이어야 해요"]
    if "const" in schema and value != schema["const"]:
        return [f"{path}: {schema['const']} 이어야 해요"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {', '.join(map(str, schema['enum']))} 중 하나여야 해요"]
    errors = []
    if isinstance(value, dict):
        errors += [f"{path}.{k}: 빠졌어요" for k in schema.get("required", []) if k not in value]
        errors += [e for k, sub in schema.get("properties", {}).items() if k in value
                   for e in shape_errors(value[k], sub, f"{path}.{k}")]
    if isinstance(value, list) and "items" in schema:
        errors += [e for i, v in enumerate(value) for e in shape_errors(v, schema["items"], f"{path}[{i}]")]
    return errors


# 연도가 있으면 -./ 모두, 연도가 없으면 '/' 와 'M월 D일'만 날짜로 본다 ('3.0', '16.48' 은 숫자)
_DATE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})|(\d{1,2})/(\d{1,2})|(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_NUM = re.compile(r"[+\-−]?\d+(?:,\d{3})*(?:\.\d+)?")


def _dates_in(text: str) -> list[tuple[int | None, int, int]]:
    """보기 문장 속 날짜 (연, 월, 일). '2026-10-30', '10/30', '10월 30일' 모두 읽는다."""
    out = []
    for m in _DATE.finditer(text):
        if m.group(1):
            out.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
        elif m.group(4):
            out.append((None, int(m.group(4)), int(m.group(5))))
        else:
            out.append((None, int(m.group(6)), int(m.group(7))))
    return out


def _numbers_in(text: str) -> list[tuple[float, float]]:
    """보기 문장 속 숫자와 그 표기의 허용 오차. '약 +16.5%'는 소수 한 자리라 ±0.05, '3배'는 ±0.5.
    날짜 안의 숫자(2026-10-30 의 -10 등)는 빼고 읽는다."""
    text = _DATE.sub(" ", text)
    out = []
    for raw in _NUM.findall(text):
        s = raw.replace(",", "").replace("−", "-")
        decimals = len(s.split(".")[1]) if "." in s else 0
        out.append((float(s), max(tools.TOLERANCE, 0.5 * 10 ** -decimals)))
    return out


def option_matches(option: str, metric: str, expected) -> bool:
    """보기 문장에 코드가 계산한 값이 들어 있는가. 표기('3'/'3.0'/'3배', '10월 30일')가 달라도 숫자로 비교한다."""
    if metric == "top_volume_date":
        y, m, d = map(int, str(expected).split("-"))
        return any((oy is None or oy == y) and (om, od) == (m, d) for oy, om, od in _dates_in(option))
    return any(abs(v - float(expected)) <= tol for v, tol in _numbers_in(option))


# 어림말은 숫자 바로 앞에 올 때만 본다 ('약 2.8%' 는 어림, '-1.5% 약세' 의 '약' 은 아니다)
_HEDGE = re.compile(r"(?:약|거의|대략)\s*[+\-−]?\d")


def option_format(option: str) -> tuple[tuple[int, ...], bool] | None:
    """보기의 숫자 표기 (숫자마다 소수 자리 수, '약' 같은 어림말이 있나). 숫자가 없으면 None. 날짜 속 숫자는 읽지 않는다."""
    text = _DATE.sub(" ", option)
    nums = _NUM.findall(text)
    if not nums:
        return None
    decimals = tuple(len(s.split(".")[1]) if "." in s else 0 for s in (n.replace(",", "") for n in nums))
    return decimals, bool(_HEDGE.search(text))


def _decimals_differ(fmts: list[tuple[tuple[int, ...], bool]]) -> bool:
    """숫자 개수가 같으면 자리마다 비교한다 ('20일 평균의 약 18.36배' 는 앞의 20 이 아니라 18.36 이 다르다).
    개수가 다르면 마지막 숫자끼리 비교한다."""
    decs = [d for d, _ in fmts]
    if len({len(d) for d in decs}) == 1:
        return any(len({d[i] for d in decs}) > 1 for i in range(len(decs[0])))
    return len({d[-1] for d in decs}) > 1


def option_format_errors(options: list[str], metric: str) -> list[str]:
    """숫자 보기끼리 표기가 같아야 한다 (#257). 정답만 코드가 계산한 '18.36배'이고 오답이 '약 5배'면 차트를 안 봐도
    가장 정확한 숫자를 골라 맞힌다 (2026-11-26 카드 39장 중 30장). 정답 판정은 표기의 자리 수만큼 오차를 봐서
    ('약 18.4배' 는 18.36 과 같음) 반올림해 써도 된다. 날짜 문제와 숫자 없는 보기('평균과 비슷')는 보지 않는다."""
    if metric == "top_volume_date":
        return []
    fmts = [f for f in (option_format(o) for o in options) if f is not None]
    if fmts and (_decimals_differ(fmts) or len({h for _, h in fmts}) > 1):
        return [f"보기 숫자 표기가 서로 달라요 ({' / '.join(options)}). 정답만 자세한 숫자면 차트를 안 봐도 맞혀요. "
                "모든 숫자 보기를 같은 소수 자리 수로 쓰고, '약'은 모두 붙이거나 모두 빼세요 (예: 약 2.8배 / 약 1.5배 / 약 5.0배)"]
    return []


def option_errors(options: list[str], answer_index: int, metric: str, expected) -> list[str]:
    """정답 보기에 확인한 값이 있고, 다른 보기에는 없어야 한다 (정답이 하나로 읽히게). 숫자 표기도 같아야 한다."""
    fmt = option_format_errors(options, metric)
    if fmt:
        return fmt
    hits = [i for i, o in enumerate(options) if option_matches(o, metric, expected)]
    if answer_index not in hits:
        return [f"정답 보기({answer_index}번 '{options[answer_index]}')에 코드가 확인한 값 {expected} 이 없어요. "
                "answer_index 나 보기 문장을 고치세요"]
    if len(hits) > 1:
        return [f"확인한 값 {expected} 이 보기 여러 개({', '.join(map(str, hits))}번)에 들어 있어 정답이 하나로 읽히지 않아요"]
    return []


def problem_text(question: str, options: list[str]) -> str:
    """중복 비교용 문장: question + 보기 문장. 새 문제와 예전 문제를 같은 형식으로 만든다 (#53 리뷰, B와 합의)."""
    return " ".join([question, *options]).strip()


def card_problem_texts(card: dict) -> list[str]:
    return [problem_text(s["question"], s["options"]) for s in card.get("steps", [])
            if s.get("kind") in DUPLICATE_KINDS]


def load_past_problems(card_date: date, days: int = DUPLICATE_DAYS) -> list[str]:
    """steps 에서 card_date 이전 days 일 동안 낸 quiz·chart 문제 (rejected 카드 제외)."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT s.content FROM steps s JOIN cards c ON c.id = s.card_id
               WHERE s.kind = ANY(%s) AND c.status <> 'rejected'
                 AND c.card_date >= %s AND c.card_date <= %s""",
            (list(DUPLICATE_KINDS), card_date - timedelta(days=days), card_date),
        ).fetchall()
    return [problem_text(r[0].get("question", ""), r[0].get("options", [])) for r in rows]


def validate_card(card: dict, card_type: int, concept_ids: set[str], ctx: tools.ToolContext,
                  past_problems: list[str] | None = None) -> list[str]:
    """past_problems: 중복 검사용 예전 문제 문장 (load_past_problems). None 이면 중복 검사를 하지 않는다."""
    errors = shape_errors(card, card_schema())
    if errors:
        return errors[:10]  # 모양이 틀리면 내용 검사는 하지 않는다
    errors = []
    steps = card.get("steps", [])
    kinds = [s["kind"] for s in steps]
    if kinds != STEP_ORDER[card_type]:
        errors.append(f"유형 {card_type} 단계 순서는 {' → '.join(STEP_ORDER[card_type])} 이어야 해요 (지금 {' → '.join(kinds)})")
    if not 2 <= len(card.get("slides", [])) <= 3:
        errors.append("카드뉴스는 2~3장이어야 해요")
    facts = card.get("key_facts", [])
    if not 2 <= len(facts) <= 4 or any(not f["keywords"] for f in facts):
        errors.append("key_facts 는 2~4개이고 각각 keywords 가 1개 이상 있어야 해요")

    # 금지 표현은 B의 검증기 하나로 본다 (목록: validate/banned_terms.txt)
    hits = find_banned(_strings(card))
    if hits:
        errors.append(f"매수·매도 권유나 예측 표현이 있어요: {', '.join(hits)}")
    if past_problems:
        errors += find_duplicates(card_problem_texts(card), past_problems)

    for no, s in enumerate(steps, 1):
        where = f"{no}단계({s['kind']})"
        # judgement 의 chain·counter 도 A의 채점이 개념 이름을 찾는 id 라 같이 본다
        used = s["concept_ids"] + (s["chain"] + s["counter"] if s["kind"] == "judgement" else [])
        unknown = sorted(set(used) - concept_ids)
        if unknown:
            errors.append(f"{where}: 사전에 없는 개념 {', '.join(unknown)}")
        if s["kind"] in ("quiz", "chart"):
            n = len(s["options"])
            if not 2 <= n <= 4:
                errors.append(f"{where}: 보기는 2~4개여야 해요")
            if not 0 <= s["answer_index"] < n:
                errors.append(f"{where}: answer_index {s['answer_index']} 가 보기 범위 밖이에요")
        if s["kind"] == "causal_order":
            c = s["causal"]
            report = verify(c, ctx.source_text, regime=ctx.regime)
            errors += [f"{where}: {e}" for e in report.errors]
            if sorted(i["concept_id"] for i in s["items"]) != sorted(c["answer_order"]):
                errors.append(f"{where}: items 개념과 정답 순서 개념이 달라요")
            if s["concept_ids"] != c["answer_order"]:
                errors.append(f"{where}: concept_ids 는 정답 순서 그대로여야 해요")
        if s["kind"] == "chart":
            try:
                out = tools.validate_chart_answer(ticker=s["ticker"], **s["chart_check"])
                if not out["passed"]:
                    errors.append(f"{where}: {out['error']}")
                elif 0 <= s["answer_index"] < len(s["options"]):
                    errors += [f"{where}: {e}" for e in option_errors(s["options"], s["answer_index"],
                                                                       out["metric"], out["expected"])]
            except tools.ToolError as e:
                errors.append(f"{where}: 차트 정답을 확인할 수 없어요 ({e})")
            except psycopg.Error:
                errors.append(f"{where}: 가격 DB 에 연결하지 못해 차트 정답을 확인할 수 없어요")
        if s["kind"] == "judgement":
            if not 2 <= len(s["choices"]) <= 3:
                errors.append(f"{where}: choices 는 2~3개여야 해요")
            if card_type == 2 and not s["chain"]:
                errors.append(f"{where}: 유형 2는 chain(근거 인과 경로)이 있어야 해요")
    return errors


# --- DB 행으로 바꾸기 ---

def _shuffled(items: list[dict], answer: list[str], seed: str) -> list[dict]:
    """정답 순서와 다르게 섞는다. 같은 자료면 늘 같은 순서 (재현용)."""
    out = list(items)
    random.Random(seed).shuffle(out)
    if len(out) > 1 and [i["concept_id"] for i in out] == answer:
        out = out[1:] + out[:1]
    return out


def chart_display_range(check: dict) -> dict:
    """차트 화면이 그릴 기간 (B의 ChartStep.tsx 가 읽는다). 끝은 확인한 날(end_date).
    기간 문제(PERIOD_METRICS)는 시작 = 문제 기간 시작(start_date) 그대로라 화면에 문제 기간만 보인다.
    하루 문제(volume_ratio·rsi)는 시작 = end_date 에서 CHART_DISPLAY_DAYS 앞. 날짜는 'YYYY-MM-DD'."""
    end = date.fromisoformat(check["end_date"])
    if check.get("metric") in PERIOD_METRICS and check.get("start_date"):
        start = date.fromisoformat(check["start_date"])
    else:
        start = end - timedelta(days=CHART_DISPLAY_DAYS)
    return {"start_date": start.isoformat(), "end_date": end.isoformat()}


# 하이라이트(파란 막대)는 문제가 직접 가리키는 하루에만 둔다. 기간 문제에 두면 정답(가장 많은 날 등)을 드러낼 수 있다
HIGHLIGHT_METRICS = ("volume_ratio", "rsi")
HIGHLIGHT_LABEL = "문제의 날"


def chart_data(ticker: str, check: dict) -> dict:
    """차트 화면이 그릴 값 (B의 web/src/types/chart.ts ChartData 모양). 출제 때 저장해 정답 확인 값과 화면이 같게 한다.

    points: 표시 기간(chart_display_range)의 날짜·종가·거래량. RSI 는 rsi 문제에만 넣는다.
    RSI 는 calc_rsi 와 같은 범위(마지막 252거래일)로 indicators.rsi_series 를 돌려 잘라서, 확인한 날 값이 정답과 같다.
    highlight: 하루 문제(volume_ratio·rsi)만 그날(데이터의 마지막 거래일).
    """
    metric = check.get("metric")
    rng = chart_display_range(check)
    start, end = date.fromisoformat(rng["start_date"]), date.fromisoformat(rng["end_date"])
    n = tools.AVG_DAYS if metric == "rsi" else tools.AVG_DAYS * 2
    df = tools.load_prices(ticker, end, n)
    rsi = indicators.rsi_series(df["close"].astype(float).tolist()) if metric == "rsi" else None
    points = []
    for i, r in enumerate(df.itertuples()):
        if r.market_date < start:
            continue
        point = {"date": str(r.market_date), "close": float(r.close), "volume": int(r.volume)}
        if rsi is not None:
            point["rsi"] = rsi[i]
        points.append(point)
    out = {"points": points}
    if metric in HIGHLIGHT_METRICS and points:
        out["highlight"] = {"date": points[-1]["date"], "label": HIGHLIGHT_LABEL}
    return out


CALC_MARK = "계산:"   # 해설에 이미 붙였는지 알아보는 머리말 (scripts/add_chart_calc.py 가 두 번 붙이지 않게)


def _day(d: str) -> str:
    """'2026-11-24' → '11월 24일'"""
    x = date.fromisoformat(d)
    return f"{x.month}월 {x.day}일"


def _price(ticker: str, v: float) -> str:
    """국내 종목(6자리)은 원 단위 정수, 그 밖(지수·미국 종목)은 소수 2자리까지"""
    return f"{v:,.0f}원" if re.fullmatch(r"\d{6}", ticker) else f"{v:,.2f}".rstrip("0").rstrip(".")


def calc_line(ticker: str, check: dict, chart: dict) -> str | None:
    """차트 문제의 정답을 어떻게 구했는지 한 줄 (#327). 숫자는 화면 차트와 같은 값(chart.points)과 tools 로 코드가 계산한다.
    해설은 모델이 써서 계산식이 빠지면 학습자가 왜 그 값인지 모른다. rsi 는 식이 길어 붙이지 않는다(None)."""
    metric, points = check.get("metric"), chart.get("points") or []
    if not points:
        return None
    if metric == "return_pct":
        a, b = points[0], points[-1]
        pct = indicators.pct_return(a["close"], b["close"])
        return (f"{CALC_MARK} {_day(a['date'])} 종가 {_price(ticker, a['close'])} → {_day(b['date'])} 종가 "
                f"{_price(ticker, b['close'])}, ({_price(ticker, b['close'])} − {_price(ticker, a['close'])}) ÷ "
                f"{_price(ticker, a['close'])} ≈ {pct:+.1f}%")
    if metric == "volume_ratio":
        end = check["end_date"]
        vols = tools.load_prices(ticker, date.fromisoformat(end), tools.AVG_DAYS + 1)["volume"].astype(float).tolist()
        *before, today = vols
        avg = sum(before) / len(before)
        return (f"{CALC_MARK} {_day(end)} 거래량 {today:,.0f}주 ÷ 직전 {len(before)}거래일 평균 {avg:,.0f}주 "
                f"≈ {indicators.volume_ratio(vols):.1f}배")
    if metric == "top_volume_date":
        top = min(points, key=lambda p: (-p["volume"], p["date"]))   # 같으면 이른 날 (top_volume_days 와 같게)
        return f"{CALC_MARK} 기간 중 거래량이 가장 많은 날은 {_day(top['date'])} ({top['volume']:,}주)"
    return None


def with_calc(explanation: str, ticker: str, check: dict, chart: dict) -> str:
    """해설 끝에 계산 한 줄을 붙인다. 이미 붙어 있거나 붙일 식이 없으면 그대로."""
    if CALC_MARK in (explanation or ""):
        return explanation
    line = calc_line(ticker, check, chart)
    return f"{explanation.rstrip()}\n{line}" if line else explanation


def step_rows(card: dict, seed: str) -> list[dict]:
    """steps 테이블 행 (content 는 화면에 내려보내는 부분, answer 는 서버만 보는 정답).
    chart 단계는 가격을 읽어 content.chart 를 채운다 (DB 필요)."""
    rows = []
    for no, s in enumerate(card["steps"], 1):
        kind, content, answer = s["kind"], {"concept_ids": s["concept_ids"]}, None
        if kind == "concept":
            content |= {"title": s["title"], "body": s["body"], "terms": s["terms"]}
        elif kind in ("quiz", "chart"):
            content |= {"question": s["question"], "options": s["options"]}
            if kind == "chart":
                content["ticker"] = s["ticker"]
                content |= chart_display_range(s["chart_check"])
                content["chart"] = chart_data(s["ticker"], s["chart_check"])
            answer = {"correct": s["answer_index"], "explanation": s["explanation"]}
            if kind == "chart":
                answer["check"] = s["chart_check"]
                answer["explanation"] = with_calc(s["explanation"], s["ticker"], s["chart_check"], content["chart"])
        elif kind == "causal_order":
            c = s["causal"]
            content |= {"question": s["question"], "items": _shuffled(s["items"], c["answer_order"], seed)}
            answer = {"correct": c["answer_order"], "explanation": s["explanation"], "change": c["change"],
                      "direction": c["direction"], "evidence_quote": c["evidence_quote"]}
        elif kind == "judgement":
            # 탭 3 기록: 답안 API 는 content.concept_ids, 판단 채점은 answer.chain 으로 user_concepts 에 쌓는다.
            # 같은 개념으로 쌓이게 chain 개념을 concept_ids 에도 넣는다 (순서 유지, 중복 없이. B 요청)
            content["concept_ids"] = list(dict.fromkeys(s["concept_ids"] + s["chain"]))
            content |= {"question": s["question"], "context": s["context"], "choices": s["choices"]}
            answer = {"chain": s["chain"], "counter": s["counter"]}  # A의 채점이 경로·반박 개념으로 쓴다
        rows.append({"step_no": no, "kind": kind, "content": content, "answer": answer})
    return rows


def save_pending(card: dict, cls: ClassifyResult, source: dict, card_date: date, result: ComposeResult) -> int:
    """카드·출처·단계를 한 트랜잭션으로 저장한다. 단계 행(차트 데이터는 가격 DB 를 읽는다)은 트랜잭션을 열기 전에
    만든다. 그래서 가격을 못 읽으면 아무것도 쓰지 않고 ToolError·psycopg.Error 가 올라간다 (compose 가 errors 로 바꾼다)."""
    rows = step_rows(card, seed=str(source.get("source_key") or source["id"]))
    ticker = source.get("ticker") if cls.card_type == 3 else None
    links = [{"name": source.get("issuer_name") or source.get("source_type"), "url": source["url"],
              "published_date": str(source.get("published_date"))}]
    model_info = {"model": SONNET, "calls": result.calls, "repairs": result.repairs,
                  "cost_usd": round(result.cost_usd, 6)}
    if result.regime is not None:
        model_info["regime"] = result.regime.to_json()
    with get_conn() as conn:
        card_id = conn.execute(
            """INSERT INTO cards (card_date, card_type, status, title, slides, start_concept, ticker,
                                  key_facts, source_links, model_info)
               VALUES (%s, %s, 'pending', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (card_date, cls.card_type, card["title"], Jsonb(card["slides"]), cls.start_concept, ticker,
             Jsonb(card["key_facts"]), Jsonb(links), Jsonb(model_info)),
        ).fetchone()[0]
        conn.execute("INSERT INTO card_sources (card_id, source_id, is_main) VALUES (%s, %s, true)",
                     (card_id, source["id"]))
        for r in rows:
            conn.execute("INSERT INTO steps (card_id, step_no, kind, content, answer) VALUES (%s, %s, %s, %s, %s)",
                         (card_id, r["step_no"], r["kind"], Jsonb(r["content"]),
                          Jsonb(r["answer"]) if r["answer"] is not None else None))
        # 이 카드를 만든 호출의 비용 로그에 card_id 를 붙인다 (llm_client 가 note 맨 앞에 request_id 를 쓴다)
        for rid in result.request_ids:
            conn.execute("UPDATE llm_cost_log SET card_id = %s WHERE note LIKE %s", (card_id, f"request_id={rid}%"))
    return card_id


# --- 실행 ---

def compose(source: dict, cls: ClassifyResult, card_date: date, concepts: list[Concept] | None = None,
            save: bool = True, review=None, regime: Regime | None = None) -> ComposeResult:
    """source: raw_sources 한 행 (id, source_type, source_key, title, url, category, issuer_name, ticker,
    published_date, numbers). review: (card) -> 실패 이유 목록. 검토 에이전트가 생기면 넘긴다.
    regime: 경기 국면 (주지 않으면 card_date 의 달로 concepts/regime.py 가 정한다, #174)."""
    concepts = concepts or load_concepts()
    ids = [c.id for c in concepts]
    ref = f"{source.get('source_type')}:{source.get('source_key')}"
    regime = regime or regime_for_month(card_date.year, card_date.month)
    # ETF 움직임 카드는 자료(numbers)에 고른 ETF 의 변화가 이미 들어 있다 (etf_move_card.build_source 가 값 범위도 걸렀다)
    etf_rows = [] if source.get("category") == "etf_move" else load_etf_rows(source.get("ticker"))
    user = build_user(source, cls, etf_rows)
    if note := prompt_note(regime):
        user += "\n" + note
    run = _Run(
        messages=[{"role": "user", "content": user}],
        system=build_system(concepts),
        ctx=tools.ToolContext(source_text=source_text(source), ref=ref, regime=regime.name),
        result=ComposeResult(card_id=None, card=None, errors=[], regime=regime),
    )
    res = run.result
    try:
        past = load_past_problems(card_date)
    except psycopg.Error as e:
        # DB 를 못 읽어도 출제는 계속한다. 중복 검사만 건너뛴다
        print(f"예전 문제를 읽지 못해 중복 검사를 건너뜁니다 ({e.__class__.__name__})", file=sys.stderr)
        past = None
    try:
        card = _next_card(run)
        while True:
            errors = validate_card(card, cls.card_type, set(ids), run.ctx, past)
            if not errors and review:
                errors = review(card)
            res.card, res.errors = card, errors
            if not errors or res.repairs >= MAX_REPAIRS:
                break
            res.repairs += 1
            _send_back(run, errors)
            card = _next_card(run)
    except ComposeError as e:
        res.errors = [str(e)]
    if save and res.card and not res.errors:
        # 검증까지 통과한 카드가 저장에서 실패해도 예외로 끝내지 않고 이유를 남긴다 (run_daily 가 다음 자료로 넘어간다)
        try:
            res.card_id = save_pending(res.card, cls, source, card_date, res)
        except tools.ToolError as e:
            res.errors = [f"차트 데이터를 만들지 못해 저장하지 않았어요 ({e})"]
        except psycopg.Error as e:
            res.errors = [f"DB 에 저장하지 못했어요 ({e.__class__.__name__}: {e})"]
    return res
