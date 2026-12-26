"""Scoring the router on the labelled question set (eval/questions.jsonl). Route scoring needs no model and no database
beyond the company list, so it can be run at any time.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .qa import Route, route

ROUTES = ("risk", "figures", "both", "neither")
DEFAULT_SET = Path(__file__).resolve().parents[2] / "eval" / "questions.jsonl"


def load(path: Path = DEFAULT_SET) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n trials."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def predict(question: str, facts) -> dict:
    r = route(question, facts)
    if isinstance(r, str):
        return {"route": "neither", "ticker": None, "mode": None, "labels": [], "topic": [], "reason": r}
    kind = "both" if r.risks and r.figures else "risk" if r.risks else "figures"
    return {"route": kind, "ticker": r.ticker, "mode": ("changes" if r.changes else "topic") if r.risks else None,
            "labels": list(r.labels) if r.changes else [], "topic": list(r.topic) if r.risks else [], "reason": ""}


def _topic_hit(expected: list[str], predicted: list[str]) -> bool:
    joined = " ".join(predicted)
    return all(any(e in p or p in e for p in predicted) or e in joined for e in expected)


def judge(row: dict, got: dict) -> dict:
    ok = {"route": got["route"] == row["route"]}
    if row["route"] != "neither":
        ok["ticker"] = got["ticker"] == row["ticker"]
    if row["route"] in ("risk", "both"):
        ok["mode"] = got["mode"] == row["mode"]
        if row["mode"] == "changes":
            ok["labels"] = set(got["labels"]) == set(row["labels"]) if got["mode"] == "changes" else False
        if row["topic"]:
            ok["topic"] = _topic_hit(row["topic"], got["topic"])
    return ok


def score(rows: list[dict], facts) -> dict:
    results = []
    for row in rows:
        got = predict(row["question"], facts)
        results.append((row, got, judge(row, got)))
    return {"results": results}


def report(results: list, label: str) -> str:
    n = len(results)
    lines = [f"== {label}: {n} questions"]
    k = sum(1 for _, _, ok in results if ok["route"])
    lo, hi = wilson(k, n)
    lines.append(f"route correct: {k}/{n} = {k / n:.1%} (95% range {lo:.1%} to {hi:.1%})" if n else "no questions")
    confusion: dict[str, Counter] = defaultdict(Counter)
    for row, got, _ in results:
        confusion[row["route"]][got["route"]] += 1
    lines.append("expected \\ predicted      " + "  ".join(f"{r:>8}" for r in ROUTES) + "   recall")
    for exp in ROUTES:
        total = sum(confusion[exp].values())
        if total:
            right = confusion[exp][exp]
            lines.append(f"{exp:<24}" + "  ".join(f"{confusion[exp][p]:>8}" for p in ROUTES) + f"   {right}/{total} = {right / total:.0%}")
    for field, name in (("ticker", "company resolved"), ("mode", "change-vs-topic mode"), ("labels", "kinds of change"), ("topic", "topic words")):
        have = [ok[field] for _, _, ok in results if field in ok]
        if have:
            lo, hi = wilson(sum(have), len(have))
            lines.append(f"{name}: {sum(have)}/{len(have)} = {sum(have) / len(have):.0%} (95% range {lo:.0%} to {hi:.0%})")
    return "\n".join(lines)


def misses(results: list) -> list[str]:
    out = []
    for row, got, ok in results:
        bad = [k for k, v in ok.items() if not v]
        if bad:
            out.append(f"[{row['id']}] wants {row['route']}/{row.get('ticker')}, got {got['route']}/{got['ticker']} "
                       f"(wrong: {', '.join(bad)}) | {row['question']}")
    return out
