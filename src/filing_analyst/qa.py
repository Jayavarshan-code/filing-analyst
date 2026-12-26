"""Question answering over both projects.

A rules-based router reads the question and decides what it asks for:

* a **risk** part (what is new or changed in the risk factors, or where a topic shows up), answered by code from the
  parsed risks with verbatim quotes and character offsets;
* a **figures** part (a reported number or a change in one), answered by fin-table-rag's own pipeline, which plans with
  the model and then finds, reads, computes and verifies the figure in code, or refuses.

A question with both parts gets both answers, side by side. The answer never says that a risk caused a result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from fin_table_rag.tablerag import Facts, answer as figures_answer, resolve_company

from .brief import NOTE
from .risks import RiskChanges, reliability_notes, risk_changes

RISK_WORDS = {"risk", "risks", "risky", "warn", "warns", "warned", "warning", "warnings", "concern", "concerns", "threat",
              "threats", "exposure", "exposures", "uncertainty", "uncertainties", "headwind", "headwinds", "vulnerable",
              "vulnerability", "flag", "flags", "flagged", "hazards"}
# verbs that ask what the filing says about a subject: with a company and no figure word, a question about the risk text
TEXT_VERBS = {"mention", "mentions", "mentioned", "discuss", "discusses", "discussed", "describe", "describes", "say",
              "says", "talk", "talks", "cite", "cites", "address", "addresses", "disclose", "discloses", "disclosed"}
CHANGE_WORDS = {"new", "added", "add", "adds", "removed", "remove", "removes", "drop", "drops", "deleted", "dropped", "changed", "change", "changes", "modified",
                "different", "introduced", "emerged", "disclose", "discloses", "disclosed", "latest", "recent", "newly", "reworded",
                "reword", "rewritten", "revised", "updated", "altered", "amended", "expanded", "softened"}
FIGURE_WORDS = {"revenue", "revenues", "sales", "income", "profit", "earnings", "assets", "liabilities", "cash", "debt",
                "equity", "expenses", "expense", "capex", "margin", "dollars", "much", "eps", "ebitda", "cost", "costs",
                "tax", "taxes", "borrowings", "dividends", "net", "operating", "gross", "total", "earn", "earned", "earns",
                "spend", "spent"}
STOP = {"the", "a", "an", "and", "or", "of", "in", "on", "for", "to", "did", "does", "do", "is", "are", "was", "were",
        "what", "which", "how", "its", "it", "their", "this", "last", "year", "years", "from", "with", "about", "any",
        "that", "there", "mention", "mentioned", "company", "10-k", "filing", "factor", "factors", "report", "reported",
        "than", "between", "compared", "versus", "vs", "s", "say", "says", "show", "tell", "me", "has", "have", "had",
        "when", "why", "where", "who", "fiscal", "since", "then", "also", "both", "one"}
QUOTE_CHARS = 320
SHOWN = 6


@dataclass(frozen=True)
class Route:
    ticker: str
    company: str
    risks: bool
    figures: bool
    changes: bool  # the risk part asks what is new or different, not where a topic appears
    topic: tuple[str, ...]  # the words left once the company, routing words and stop words are removed
    labels: tuple[str, ...] = ("new", "removed", "modified")  # which kinds of change the question asks about


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9&\-]+", text.lower().replace("’s", " ").replace("'s", " "))


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def resolve(facts: Facts, question: str) -> tuple[str, str] | None:
    """fin-table-rag's resolver first; then a name word that belongs to one company only ("Disney" for Walt Disney Co)."""
    found = resolve_company(facts, question)
    if found is not None:
        return found
    words = set(_words(question))
    owners: dict[str, set[str]] = {}
    for ticker, name in facts.companies:
        for w in set(_words(name)) - NAME_FILLER:
            owners.setdefault(w, set()).add(ticker)
    hit = {t for w in words if len(w) >= 4 and w in owners and len(owners[w]) == 1 for t in owners[w]}
    if len(hit) == 1:
        ticker = hit.pop()
        return ticker, next(n for t, n in facts.companies if t == ticker)
    return None


NAME_FILLER = {"inc", "corp", "corporation", "company", "co", "ltd", "plc", "group", "holdings", "the", "and", "of",
               "international", "global", "american", "united", "general", "new", "first", "national", "de", "mn", "oh", "ma"}


def route(question: str, facts: Facts) -> Route | str:
    """A Route, or the reason the question cannot be routed."""
    company = resolve(facts, question)
    if company is None:
        return "the question does not name one of the companies in the filings"
    ticker, name = company
    words = _words(question)
    name_words = set(_words(name)) | {ticker.lower()}
    wants_figures = any(w in FIGURE_WORDS for w in words)
    wants_risks = any(w in RISK_WORDS for w in words) or (not wants_figures and any(w in TEXT_VERBS for w in words))
    if wants_figures and any(w in TEXT_VERBS for w in words) and any(w in RISK_WORDS for w in words):
        wants_risks = True
    changes = wants_risks and any(w in CHANGE_WORDS for w in words)
    if not wants_risks and not wants_figures:
        return "the question is about neither the risk factors nor a reported figure"
    topic = tuple(dict.fromkeys(
        _stem(w) for w in words
        if w not in STOP and w not in name_words and w not in RISK_WORDS and w not in CHANGE_WORDS
        and w not in FIGURE_WORDS and w not in TEXT_VERBS and len(w) >= 3 and not w.isdigit()))
    asked = set()
    if changes:
        if set(words) & {"new", "newly", "added", "add", "adds", "introduced", "emerged"}:
            asked.add("new")
        if set(words) & {"removed", "remove", "removes", "dropped", "drop", "drops", "deleted"}:
            asked.add("removed")
        if set(words) & {"reworded", "reword", "rewritten", "revised", "updated", "altered", "amended", "expanded", "softened"}:
            asked.add("modified")
        if set(words) & {"changed", "change", "changes", "different"}:
            asked.update({"modified", "new", "removed"})
    labels = tuple(l for l in ("new", "removed", "modified") if l in asked) or ("new", "removed", "modified")
    return Route(ticker, name, wants_risks, wants_figures, changes, labels=labels, topic=topic)


# ----------------------------------------------------------------------------- the risk part


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE_CHARS else text[:QUOTE_CHARS].rsplit(" ", 1)[0] + " ..."


def _hits(text: str, topic: tuple[str, ...]) -> int:
    low = text.lower()
    return sum(1 for t in topic if t in low)


def _matches_topic(risk, topic) -> int:
    if not topic:
        return 1
    heading, body = _hits(risk.heading, topic), _hits(risk.body, topic)
    needed = max(1, (len(topic) + 1) // 2)
    return 3 * heading + body if max(heading, body) >= needed or heading + body >= needed else 0


def _quote_with(risk, topic) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", risk.body)
    for s in sentences:
        if topic and _hits(s, topic):
            return _clip(s)
    return _clip(risk.body)


def _item(risk, accession: str, **extra) -> dict:
    return {"heading": risk.heading, "quote": _quote_with(risk, extra.pop("topic", ())), "accession": accession,
            "start": risk.start, "end": risk.end, **extra}


def risk_answer(route: Route, changes: RiskChanges) -> dict:
    topic = route.topic
    old, new = changes.old.accession, changes.new.accession
    if route.changes:
        picked = []
        for label in route.labels:
            for m in changes.of(label):
                risk = m.new or m.old
                if _matches_topic(risk, topic):
                    picked.append((label, m))
        items = [_item(m.new or m.old, new if m.new else old, label=label, topic=topic) for label, m in picked[:SHOWN * 2]]
        counts = {label: sum(1 for l, _ in picked if l == label) for label in route.labels}
        said = ", ".join(f"{counts[l]} {l}" for l in route.labels)
        text = (f"{route.company}: {said} risk(s)"
                + (f" matching {' '.join(topic)!r}" if topic else "") + f" between the filings {old} and {new}.")
        return {"kind": "changes", "text": text, "items": items, "counts": counts}
    found = []
    for risk in (m.new for m in changes.matches if m.new):
        score = _matches_topic(risk, topic)
        if score:
            found.append((score, risk))
    found.sort(key=lambda p: -p[0])
    if not topic:
        return {"kind": "topic", "text": "no topic was found in the question to search the risks for", "items": []}
    before = {m.old.index for m in changes.matches if m.old and m.new and _matches_topic(m.old, topic)}
    items = []
    for score, risk in found[:SHOWN]:
        match = next(m for m in changes.matches if m.new is risk)
        status = "new in the latest filing" if match.label == "new" else (
            "in both filings" if match.old is not None and match.old.index in before else "in the latest filing")
        items.append(_item(risk, new, topic=topic, status=status))
    text = (f"{route.company}: {len(found)} risk(s) in the latest filing mention {' '.join(topic)!r}."
            if found else f"{route.company}: no risk in the latest filing mentions {' '.join(topic)!r}.")
    return {"kind": "topic", "text": text, "items": items}


# ----------------------------------------------------------------------------- the whole answer


@dataclass
class Result:
    question: str
    route: Route | None
    refusal: str | None = None
    risks: dict | None = None
    figures: dict | None = None
    notes: list[str] = field(default_factory=list)


def answer_question(question: str, facts: Facts, risk_conn, chat, *,
                    figures_fn: Callable = figures_answer, changes_fn: Callable = risk_changes) -> Result:
    r = route(question, facts)
    if isinstance(r, str):
        return Result(question, None, refusal=r)
    result = Result(question, r)
    if r.risks:
        cik = facts.conn.execute("SELECT MIN(cik) FROM filings WHERE ticker = ?", (r.ticker,)).fetchone()
        changes = changes_fn(risk_conn, r.ticker, str(cik[0]).zfill(10) if cik and cik[0] else None)
        if changes is None:
            result.risks = {"kind": "unavailable", "text": f"{r.company}: no two parsed 10-Ks in the risk database", "items": []}
        else:
            result.risks = risk_answer(r, changes)
            try:
                flagged = reliability_notes(risk_conn, changes.old.accession, changes.new.accession)
            except Exception:  # a test double or a closed connection: the answer still stands
                flagged = []
            if flagged:
                result.notes.append("The risk parser flagged these filings, so some items may be wrong: " + "; ".join(flagged))
    if r.figures:
        reply, trace = figures_fn(question, facts, chat)
        result.figures = {"reply": reply, "trace": trace}
    if r.risks and r.figures:
        result.notes.append(NOTE)
    return result


def render(result: Result) -> str:
    if result.route is None:
        return f"Cannot answer: {result.refusal}.\n"
    out = [f"**{result.route.company} ({result.route.ticker})**", ""]
    if result.risks is not None:
        out += ["Risk factors: " + result.risks["text"]]
        for item in result.risks["items"]:
            label = item.get("label") or item.get("status")
            tag = f" [{label}]" if label else ""
            out += [f"- {item['heading']}{tag}", f"  > {item['quote']}",
                    f"  ({item['accession']}, characters {item['start']}-{item['end']})"]
        out.append("")
    if result.figures is not None:
        reply = result.figures["reply"]
        if reply.get("answerable"):
            out += ["Reported figure: " + str(reply.get("quote"))]
            for ev in reply.get("evidence", [])[:2]:
                out.append(f"  (fact {ev.get('fact_id')}, {ev.get('accession')}, period ending {ev.get('period_end')})")
        else:
            out += ["Reported figure: not answered. " + str(reply.get("quote"))]
        out.append("")
    out += [f"_{n}_" for n in result.notes]
    return "\n".join(out).rstrip() + "\n"
