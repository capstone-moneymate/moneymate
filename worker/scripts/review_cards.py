"""탭 1 카드 사람 검수 (C). 기술확정안 8단계 "pending 으로 저장 → 팀 확인 후 published" 의 '팀 확인' 도구.

출제(compose)가 검증을 통과한 카드를 pending 으로 저장하면, 사람이 이 스크립트로 읽고 승인(published) 또는
거절(rejected)한다. 서버는 NEWS_INCLUDE_PENDING=false 일 때 published 만 화면에 내려준다 (conventions P8).
누가·언제·왜 정했는지는 cards.model_info.reviews 목록에 한 줄씩 쌓는다.

사용 예 (worker 폴더에서. 운영 서버는 docker exec -it moneymate-scheduler python -m scripts.review_cards ...):
    python -m scripts.review_cards list                       # 검수 대기(pending) 카드 목록
    python -m scripts.review_cards list --status all          # 상태 상관없이 전부
    python -m scripts.review_cards show 367                   # 카드 하나를 슬라이드·단계·정답까지
    python -m scripts.review_cards review --by C              # 대기 카드를 하나씩 보고 승인/거절/건너뛰기
    python -m scripts.review_cards approve 367 368 --by C     # 골라서 승인
    python -m scripts.review_cards reject 367 --by C --reason "정답이 둘로 읽힘"
    python -m scripts.review_cards approve --until 2026-12-04 --by C   # 그날까지 대기 카드 한꺼번에 승인
                                                              # (금지 표현이 걸린 카드는 빼고, 따로 보라고 알려 준다)
"""
import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # worker/ 를 import 경로에

KST = ZoneInfo("Asia/Seoul")
STATUSES = ("pending", "published", "rejected")
DECISIONS = {"approve": "published", "reject": "rejected"}
# 금지 표현 검사에서 뺄 키: 개념 id·주소·차트 숫자처럼 사람이 읽는 문장이 아닌 값
SKIP_KEYS = {"concept_ids", "concept_id", "chain", "counter", "url", "points", "check", "ticker"}


# --- 보여 주기 (DB 없이 테스트) ---

def texts_of(value, out: list[str] | None = None) -> list[str]:
    """JSON 값 안의 문장(문자열)을 순서대로 모은다. SKIP_KEYS 아래는 보지 않는다."""
    out = [] if out is None else out
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, list):
        for v in value:
            texts_of(v, out)
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in SKIP_KEYS:
                texts_of(v, out)
    return out


def card_texts(card: dict, steps: list[dict]) -> list[str]:
    """금지 표현을 찾을 카드 문장 전체: 제목, 슬라이드, 단계 내용, 해설."""
    texts = [card.get("title") or ""]
    texts_of(card.get("slides"), texts)
    for s in steps:
        texts_of(s.get("content"), texts)
        texts_of((s.get("answer") or {}).get("explanation"), texts)
    return texts


def banned_in(card: dict, steps: list[dict]) -> list[str]:
    from validate.validators import find_banned
    return find_banned(card_texts(card, steps))


def _options(lines: list[str], options: list, correct) -> None:
    for i, opt in enumerate(options or []):
        mark = "   <- 정답" if i == correct else ""
        lines.append(f"     {i + 1}) {opt}{mark}")


def render_step(step: dict) -> list[str]:
    c, a = step.get("content") or {}, step.get("answer") or {}
    kind = step.get("kind")
    lines = [f"  [{step.get('step_no')}] {kind}"]
    if kind == "concept":
        if c.get("title"):
            lines.append(f"     {c['title']}")
        if c.get("body"):
            lines.append(f"     {c['body']}")
        for t in c.get("terms") or []:
            lines.append(f"     - {t.get('term')}: {t.get('desc')}")
    elif kind in ("quiz", "chart"):
        lines.append(f"     Q. {c.get('question')}")
        _options(lines, c.get("options"), a.get("correct"))
        if chk := a.get("check"):
            lines.append(f"     코드 확인값: {chk.get('metric')} = {chk.get('value')}"
                         f" ({chk.get('start_date')} ~ {chk.get('end_date')})")
    elif kind == "causal_order":
        label = {it.get("concept_id"): it.get("label") for it in c.get("items") or []}
        lines.append(f"     Q. {c.get('question')}")
        lines.append(f"     보기: {' / '.join(label.values())}")
        order = [label.get(x, x) for x in a.get("correct") or []]
        lines.append(f"     정답 순서: {' -> '.join(order)}")
        if a.get("change") or a.get("direction"):
            lines.append(f"     방향: 시작 {a.get('change')} -> 끝 {a.get('direction')}")
        if a.get("evidence_quote"):
            lines.append(f"     근거 인용: {a['evidence_quote']}")
    elif kind == "judgement":
        if c.get("context"):
            lines.append(f"     상황: {c['context']}")
        lines.append(f"     Q. {c.get('question')}")
        _options(lines, c.get("choices"), None)
        lines.append(f"     채점 경로(chain): {', '.join(a.get('chain') or []) or '-'}"
                     f" / 반론(counter): {', '.join(a.get('counter') or []) or '-'}")
    else:
        lines.append(f"     {texts_of(c)}")
    if a.get("explanation"):
        lines.append("     해설: " + str(a["explanation"]).replace("\n", "\n           "))
    return lines


def render_card(card: dict, steps: list[dict], banned: list[str] | None = None) -> str:
    """카드 한 장을 사람이 읽을 글로. 정답은 '<- 정답' 으로 표시한다."""
    lines = [f"===== #{card['id']}  {card.get('card_date')}  유형 {card.get('card_type')}  [{card.get('status')}] =====",
             f"제목: {card.get('title')}"]
    for link in card.get("source_links") or []:
        lines.append(f"출처: {link.get('name')}  {link.get('url')}  ({link.get('published_date')})")
    if card.get("ticker"):
        lines.append(f"종목: {card['ticker']}")
    lines.append("--- 카드뉴스 ---")
    for i, sl in enumerate(card.get("slides") or [], 1):
        head = " | ".join(x for x in (sl.get("label"), sl.get("heading")) if x)
        lines.append(f"  {i}. {head}")
        if sl.get("body"):
            lines.append(f"     {sl['body']}")
        facts = [f"{f.get('label')} {f.get('value')}" for f in sl.get("facts") or []]
        if facts:
            lines.append(f"     숫자: {' · '.join(facts)}")
    lines.append("--- 단계 ---")
    for s in steps:
        lines.extend(render_step(s))
    if banned:
        lines.append(f"!! 금지 표현 후보: {', '.join(banned)}")
    for r in (card.get("model_info") or {}).get("reviews") or []:
        why = f" - {r['reason']}" if r.get("reason") else ""
        lines.append(f"검수 기록: {r.get('at')} {r.get('by')} {r.get('decision')}{why}")
    return "\n".join(lines)


def review_entry(decision: str, by: str, reason: str | None, at: datetime | None = None) -> dict:
    """model_info.reviews 에 쌓는 한 줄. decision 은 published / rejected."""
    if decision not in ("published", "rejected"):
        raise ValueError(f"decision 은 published / rejected: {decision}")
    if not by.strip():
        raise ValueError("검수한 사람(--by)을 적어 주세요")
    if decision == "rejected" and not (reason or "").strip():
        raise ValueError("거절은 이유(--reason)가 필요해요")
    entry = {"decision": decision, "by": by.strip(), "at": (at or datetime.now(KST)).isoformat(timespec="seconds")}
    if reason and reason.strip():
        entry["reason"] = reason.strip()
    return entry


def split_bulk(cards: list[dict], steps_by_card: dict[int, list[dict]]) -> tuple[list[int], dict[int, list[str]]]:
    """한꺼번에 승인할 카드와, 금지 표현이 걸려 따로 봐야 할 카드(id -> 걸린 표현)로 나눈다."""
    ok, held = [], {}
    for c in cards:
        hits = banned_in(c, steps_by_card.get(c["id"], []))
        if hits:
            held[c["id"]] = hits
        else:
            ok.append(c["id"])
    return ok, held


# --- DB ---

CARD_COLS = "id, card_date, card_type, status, title, slides, ticker, source_links, model_info"


def _dicts(cur) -> list[dict]:
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def load_cards(conn, status: str = "pending", on: date | None = None, until: date | None = None) -> list[dict]:
    where, args = [], []
    if status != "all":
        where.append("status = %s")
        args.append(status)
    if on:
        where.append("card_date = %s")
        args.append(on)
    if until:
        where.append("card_date <= %s")
        args.append(until)
    sql = f"SELECT {CARD_COLS} FROM cards" + (f" WHERE {' AND '.join(where)}" if where else "")
    return _dicts(conn.execute(sql + " ORDER BY card_date, id", args))


def load_steps(conn, card_ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {i: [] for i in card_ids}
    if not card_ids:
        return out
    cur = conn.execute("SELECT card_id, step_no, kind, content, answer FROM steps WHERE card_id = ANY(%s)"
                       " ORDER BY card_id, step_no", (card_ids,))
    for row in _dicts(cur):
        out[row["card_id"]].append(row)
    return out


def set_status(conn, card_ids: list[int], decision: str, by: str, reason: str | None = None) -> list[int]:
    """카드 상태를 바꾸고 검수 기록을 남긴다. 이미 그 상태인 카드는 건드리지 않는다. 바뀐 id 를 돌려준다.
    승인하면 published_at 을 지금으로, 거절하면 비운다 (published_at = 지금 게시 중인 시작 시각)."""
    from psycopg.types.json import Jsonb

    entry = review_entry(decision, by, reason)
    cur = conn.execute(
        """UPDATE cards
              SET status = %(s)s::text,
                  published_at = CASE WHEN %(s)s::text = 'published' THEN now() ELSE NULL END,
                  model_info = COALESCE(model_info, '{}'::jsonb)
                               || jsonb_build_object('reviews', COALESCE(model_info -> 'reviews', '[]'::jsonb) || %(e)s)
            WHERE id = ANY(%(ids)s) AND status <> %(s)s::text
        RETURNING id""",
        {"s": decision, "e": Jsonb([entry]), "ids": list(card_ids)})
    return sorted(r[0] for r in cur.fetchall())


# --- 명령 ---

def cmd_list(conn, args) -> None:
    cards = load_cards(conn, args.status, on=args.date)
    steps = load_steps(conn, [c["id"] for c in cards])
    for c in cards:
        hits = banned_in(c, steps[c["id"]])
        flag = f"  !! {', '.join(hits)}" if hits else ""
        print(f"#{c['id']:<5} {c['card_date']}  유형{c['card_type']}  {c['status']:<9} {c['title']}{flag}")
    print(f"-- {len(cards)}장")


def _load_one(conn, card_id: int) -> tuple[dict, list[dict]] | None:
    rows = _dicts(conn.execute(f"SELECT {CARD_COLS} FROM cards WHERE id = %s", (card_id,)))
    if not rows:
        return None
    return rows[0], load_steps(conn, [card_id])[card_id]


def cmd_show(conn, args) -> None:
    for cid in args.ids:
        found = _load_one(conn, cid)
        if found is None:
            print(f"#{cid}: 없는 카드예요")
            continue
        card, steps = found
        print(render_card(card, steps, banned_in(card, steps)))
        print()


def cmd_decide(conn, args, decision: str) -> None:
    if args.until:
        if decision != "published":
            sys.exit("--until 은 승인(approve)에만 써요. 거절은 카드 id 를 골라 주세요")
        cards = load_cards(conn, "pending", until=args.until)
        ok, held = split_bulk(cards, load_steps(conn, [c["id"] for c in cards]))
        print(f"{args.until} 까지 대기 {len(cards)}장 중 승인할 카드 {len(ok)}장")
        for cid, hits in held.items():
            print(f"  빼 둔 카드 #{cid}: 금지 표현 후보 {', '.join(hits)} -> show 로 보고 따로 정해 주세요")
        if not ok:
            return
        if not args.yes and input("승인할까요? [y/N] ").strip().lower() != "y":
            print("하지 않았어요")
            return
        ids = ok
    else:
        if not args.ids:
            sys.exit("카드 id 나 --until 날짜를 주세요")
        ids = args.ids
    changed = set_status(conn, ids, decision, args.by, args.reason)
    conn.commit()
    print(f"{decision}: {len(changed)}장 {changed}")
    if skipped := sorted(set(ids) - set(changed)):
        print(f"바뀌지 않음 (없는 id 이거나 이미 {decision}): {skipped}")


def cmd_review(conn, args) -> None:
    review_entry("published", args.by, None)  # --by 확인을 먼저
    cards = load_cards(conn, "pending", on=args.date)
    steps = load_steps(conn, [c["id"] for c in cards])
    done = {"published": 0, "rejected": 0, "skip": 0}
    for n, card in enumerate(cards, 1):
        print(f"\n({n}/{len(cards)})")
        print(render_card(card, steps[card["id"]], banned_in(card, steps[card["id"]])))
        while True:
            ans = input("[a] 승인  [r] 거절  [s] 건너뛰기  [q] 그만 > ").strip().lower()
            if ans in ("a", "r", "s", "q"):
                break
        if ans == "q":
            break
        if ans == "s":
            done["skip"] += 1
            continue
        reason = None
        if ans == "r":
            while not (reason := input("거절 이유 > ").strip()):
                pass
        decision = "published" if ans == "a" else "rejected"
        set_status(conn, [card["id"]], decision, args.by, reason)
        conn.commit()  # 한 장마다 저장해서 중간에 멈춰도 앞 결정은 남는다
        done[decision] += 1
    print(f"\n승인 {done['published']} · 거절 {done['rejected']} · 건너뜀 {done['skip']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="탭 1 카드 사람 검수 (pending -> published / rejected)")
    sub = p.add_subparsers(dest="cmd", required=True)

    ls = sub.add_parser("list", help="카드 목록")
    ls.add_argument("--status", choices=(*STATUSES, "all"), default="pending")
    ls.add_argument("--date", type=date.fromisoformat, help="이 card_date 만")

    sh = sub.add_parser("show", help="카드 자세히 보기")
    sh.add_argument("ids", nargs="+", type=int)

    rv = sub.add_parser("review", help="대기 카드를 하나씩 보고 정하기")
    rv.add_argument("--by", required=True, help="검수한 사람 (기록에 남는다)")
    rv.add_argument("--date", type=date.fromisoformat, help="이 card_date 만")

    for name in DECISIONS:
        d = sub.add_parser(name, help="승인" if name == "approve" else "거절")
        d.add_argument("ids", nargs="*", type=int)
        d.add_argument("--by", required=True, help="검수한 사람 (기록에 남는다)")
        d.add_argument("--reason", help="이유 (거절은 꼭)")
        if name == "approve":
            d.add_argument("--until", type=date.fromisoformat, help="이 날짜까지 대기 카드 한꺼번에 승인")
            d.add_argument("--yes", action="store_true", help="묻지 않고 승인")
        else:
            d.set_defaults(until=None, yes=False)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    from db import get_conn

    with get_conn() as conn:
        if args.cmd == "list":
            cmd_list(conn, args)
        elif args.cmd == "show":
            cmd_show(conn, args)
        elif args.cmd == "review":
            cmd_review(conn, args)
        else:
            if args.cmd == "reject" and not (args.reason or "").strip():
                sys.exit("거절은 --reason 이 필요해요")
            cmd_decide(conn, args, DECISIONS[args.cmd])


if __name__ == "__main__":
    main()
