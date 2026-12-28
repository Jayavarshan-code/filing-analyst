"""filing-analyst brief TICKER [--out FILE]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .brief import build, render


def store_data() -> int:
    from . import store
    from .sources import ROOT, risk_connection

    with risk_connection() as conn:
        done = store.store_all(conn, ROOT)
        states = list(done["results"].values())
        print(f"questions: {done['questions']} stored; results: {len(states)} files "
              f"({states.count('loaded')} loaded, {states.count('replaced')} replaced, {states.count('unchanged')} unchanged)")
        stored = conn.execute(f"SELECT count(*) FROM {store.SCHEMA}.eval_questions").fetchone()[0]
        print(f"in Postgres: {stored} questions")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="filing-analyst")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("brief", help="risk changes and reported figures for one company, side by side")
    b.add_argument("ticker")
    b.add_argument("--out", help="write the brief to this markdown file instead of printing it")
    q = sub.add_parser("ask", help="answer a question about risks, figures or both")
    q.add_argument("question")
    e = sub.add_parser("eval-router", help="score the router on the labelled question set (no model needed)")
    e.add_argument("--split", choices=["dev", "test", "all"], default="all")
    e.add_argument("--misses", action="store_true", help="list every question that was routed wrongly")
    sub.add_parser("store", help="keep the labelled questions and the audit results in Postgres (schema filing_analyst)")
    args = parser.parse_args(argv)
    if args.command == "store":
        return store_data()
    if args.command == "eval-router":
        return eval_router(args.split, args.misses)
    if args.command == "ask":
        return ask(args.question)
    text = render(build(args.ticker))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


def eval_router(split: str, show_misses: bool) -> int:
    from fin_table_rag.tablerag import Facts

    from . import evalset
    from .sources import facts_connection

    sys.stdout.reconfigure(encoding="utf-8")
    raw = facts_connection()
    try:
        facts = Facts(raw)
        rows = evalset.load()
        for name in (["dev", "test"] if split == "all" else [split]):
            part = [r for r in rows if r["split"] == name]
            results = evalset.score(part, facts)["results"]
            print(evalset.report(results, name))
            if show_misses:
                print("\n".join(evalset.misses(results)))
            print()
    finally:
        raw.close()
    return 0


class _LazyChat:
    """The model client is made only when the figures part needs it, so risk-only questions never touch the GPU."""

    def __init__(self):
        self._chat = None

    def __getattr__(self, name):
        if self._chat is None:
            from fin_table_rag.ollama import Chat
            self._chat = Chat()
        return getattr(self._chat, name)


def ask(question: str) -> int:
    from fin_table_rag.tablerag import Facts

    from . import qa
    from .sources import facts_connection, risk_connection

    sys.stdout.reconfigure(encoding="utf-8")
    raw, conn = facts_connection(), risk_connection()
    try:
        print(qa.render(qa.answer_question(question, Facts(raw), conn, _LazyChat())))
    finally:
        raw.close()
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
