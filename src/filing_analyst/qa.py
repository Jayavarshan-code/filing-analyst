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

from collections import Counter

from fin_table_rag.tablerag import Facts, _name_key, answer as figures_answer, resolve_company

from .brief import NOTE
from .risks import RiskChanges, added_sentences, reliability_notes, risk_changes

RISK_WORDS = {"risk", "risks", "risky", "warn", "warns", "warned", "warning", "warnings", "concern", "concerns", "threat",
              "threats", "exposure", "exposures", "uncertainty", "uncertainties", "headwind", "headwinds", "vulnerable",
              "vulnerability", "flag", "flags", "flagged", "hazards", "worried", "worry", "worries", "worrying", "fear",
              "fears", "afraid", "anxious", "concerned", "cautious", "caution"}
# verbs that ask what the filing says about a subject: with a company and no figure word, a question about the risk text
TEXT_VERBS = {"mention", "mentions", "mentioned", "discuss", "discusses", "discussed", "describe", "describes", "say",
              "says", "talk", "talks", "cite", "cites", "address", "addresses", "disclose", "discloses", "disclosed"}
CHANGE_WORDS = {"new", "added", "add", "adds", "removed", "remove", "removes", "drop", "drops", "deleted", "dropped", "changed", "change", "changes", "modified",
                "different", "introduced", "emerged", "disclose", "discloses", "disclosed", "latest", "recent", "newly", "reworded",
                "reword", "introduce", "introduces", "rewritten", "revised", "updated", "altered", "amended", "expanded", "softened"}
FIGURE_WORDS = {"revenue", "revenues", "sales", "income", "profit", "earnings", "assets", "liabilities", "cash", "debt",
                "equity", "expenses", "expense", "capex", "margin", "dollars", "much", "eps", "ebitda", "cost", "costs",
                "tax", "taxes", "borrowings", "dividends", "net", "operating", "gross", "total", "earn", "earned", "earns",
                "spend", "spent"}
# change words that, with a company and no figure word, are enough to make a question about the risk factors
IMPLIES_RISKS = {"new", "newly", "added", "add", "adds", "removed", "removes", "dropped", "reworded", "introduced", "introduce",
                 "introduces"}
STOP = {"but", "not", "nor", "no", "yet", "still", "the", "a", "an", "and", "or", "of", "in", "on", "for", "to", "did", "does", "do", "is", "are", "was", "were",
        "what", "which", "how", "its", "it", "their", "this", "last", "year", "years", "from", "with", "about", "any",
        "that", "there", "mention", "mentioned", "company", "10-k", "filing", "factor", "factors", "report", "reported",
        "than", "between", "compared", "versus", "vs", "s", "say", "says", "show", "tell", "me", "has", "have", "had",
        "when", "why", "where", "who", "fiscal", "since", "then", "also", "both", "one"}
# words that carry no subject: they ask about the answer's shape ("anything", "list") or a figure's movement ("rose")
FILLER = {"compare", "compares", "comparison", "growth", "anything", "list", "annual", "been", "section", "sections", "language", "while", "swung", "rise", "rose", "grow",
          "grew", "fall", "fell", "plus", "related", "regarding", "around", "involve", "involves", "concerning", "relate",
          "relates", "include", "includes", "generate", "generated", "disclosure", "disclosures", "last", "its", "ten", "some", "other", "such", "etc"}
SHORT_TOPICS = {"ai", "eu", "uk", "ev", "ip"}  # two-letter subjects that are real topics
CROSS_COMPANY = re.compile(r"\b(?:which|what|any|all|every|each)\s+(?:companies|company|firms|banks|filers|businesses)\b", re.I)
# a span of several years: only the two latest 10-Ks are loaded
TIME_RANGE = re.compile(
    r"\b(?:past|last|previous|prior|preceding)\s+(?:three|four|five|six|seven|eight|nine|ten|\d+)\s+(?:fiscal\s+)?(?:years|decades)\b"
    r"|\bdecades?\b|\bover\s+(?:the\s+)?(?:years|time)\b|\bhistoric(?:al|ally)?\b|\bsince\s+(?:19|20)\d\d\b"
    r"|\b(?:19|20)\d\d\s*(?:-|to|through)\s*(?:19|20)\d\d\b|\bevery\s+year\b|\b(?:three|five|ten)-year\b", re.I)
# "regulation but not antitrust": what follows the marker is a topic to leave out
EXCLUDES = re.compile(r"\b(?:but not|and not|not including|other than|except(?: for)?|excluding|without|aside from|apart from|besides)\b", re.I)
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
    exclude: tuple[str, ...] = ()  # risks that mention any of these words are left out ("... but not antitrust")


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


def companies_named(facts: Facts, question: str) -> list[tuple[str, str]]:
    """Every company the question names (by ticker, by the full name, or by a capitalised first word nobody else shares).
    A company whose matched words are all inside a fuller match ("International" within "Honeywell International") is dropped."""
    low = re.sub(r"[^a-z0-9& ]", " ", question.lower().replace("'s", " ").replace("’s", " "))
    words = set(low.split())
    capitalised = {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9&]+\b", question)}
    first = Counter(_name_key(n)[0] for _, n in facts.companies if _name_key(n))
    hits = []
    for ticker, name in facts.companies:
        key = _name_key(name)
        if not key:
            continue
        by_ticker = len(ticker) > 1 and re.search(rf"\b{re.escape(ticker)}\b", question)
        if by_ticker or (set(key) <= words and (len(key) > 1 or key[0] in capitalised)) or (first[key[0]] == 1 and key[0] in capitalised):
            hits.append((ticker, name, (set(key) & words) | ({ticker.lower()} if by_ticker else set())))
    return [(t, n) for t, n, m in hits if not any(m < other for _, _, other in hits)]


NAME_FILLER = {"inc", "corp", "corporation", "company", "co", "ltd", "plc", "group", "holdings", "the", "and", "of",
               "international", "global", "american", "united", "general", "new", "first", "national", "de", "mn", "oh", "ma"}


def _topic_words(words: list[str], name_words: set[str], wants_figures: bool) -> tuple[str, ...]:
    """What is left of the question once the company, the routing words, filler and figure words are removed."""
    parts = [p for w in words for p in ([w] if w in name_words else re.split(r"-+", w)) if p]  # "AI-related" is two words
    return tuple(dict.fromkeys(
        _stem(w) for w in parts
        if w not in STOP and w not in FILLER and w not in name_words and w not in RISK_WORDS and w not in CHANGE_WORDS
        and w not in FIGURE_WORDS and w not in TEXT_VERBS and (len(w) >= 3 or w in SHORT_TOPICS) and not w.isdigit()
        and not (wants_figures and w in {"operations", "operation"})))


def route(question: str, facts: Facts) -> Route | str:
    """A Route, or the reason the question cannot be routed."""
    if CROSS_COMPANY.search(question):
        return "the question asks across companies; ask about one company at a time"
    named = companies_named(facts, question)
    if len(named) >= 2:
        return ("the question names " + " and ".join(n for _, n in named[:3])
                + "; ask about one company at a time")
    company = resolve(facts, question) or (named[0] if named else None)
    if company is None:
        return "the question does not name one of the companies in the filings"
    ticker, name = company
    question_ai = re.sub(r"artificial intelligence", "AI", question, flags=re.I)
    include_text, _, exclude_text = (lambda m: (question_ai[:m.start()], m.group(0), question_ai[m.end():]) if m
                                     else (question_ai, "", ""))(EXCLUDES.search(question_ai))
    words = _words(include_text)
    name_words = set(_words(name)) | {ticker.lower()}
    wants_figures = any(w in FIGURE_WORDS for w in words)
    wants_risks = any(w in RISK_WORDS for w in words) or (not wants_figures and any(w in TEXT_VERBS for w in words))
    if wants_figures and any(w in TEXT_VERBS for w in words) and any(w in RISK_WORDS for w in words):
        wants_risks = True
    if not wants_figures and any(w in IMPLIES_RISKS for w in words):
        wants_risks = True
    changes = wants_risks and any(w in CHANGE_WORDS for w in words)
    if not wants_risks and not wants_figures:
        return "the question is about neither the risk factors nor a reported figure"
    if wants_risks and TIME_RANGE.search(question):
        return "the question spans several years, but only the two latest 10-Ks are loaded; ask about the latest year against the one before"
    topic = _topic_words(words, name_words, wants_figures)
    exclude = _topic_words(_words(exclude_text), name_words, wants_figures) if exclude_text else ()
    asked = set()
    if changes:
        if set(words) & {"new", "newly", "added", "add", "adds", "introduced", "introduce", "introduces", "emerged"}:
            asked.add("new")
        if set(words) & {"removed", "remove", "removes", "dropped", "drop", "drops", "deleted"}:
            asked.add("removed")
        if set(words) & {"reworded", "reword", "rewritten", "revised", "updated", "altered", "amended", "expanded", "softened"}:
            asked.add("modified")
        if set(words) & {"changed", "change", "changes", "different"}:
            asked.update({"modified", "new", "removed"})
    labels = tuple(l for l in ("new", "removed", "modified") if l in asked) or ("new", "removed", "modified")
    return Route(ticker, name, wants_risks, wants_figures, changes, labels=labels, topic=topic, exclude=exclude)


# ----------------------------------------------------------------------------- the risk part


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE_CHARS else text[:QUOTE_CHARS].rsplit(" ", 1)[0] + " ..."


def _find(text: str, topic: str) -> "re.Match | None":
    """A topic stem at the start of a word ("licens" in "licensing"); a short stem must be the whole word ("ai" is not "maintain")."""
    return re.search(r"\b" + re.escape(topic) + (r"\b" if len(topic) <= 3 else ""), text.lower())


def _hits(text: str, topic: tuple[str, ...]) -> int:
    return sum(1 for t in topic if _find(text, t))


def _matches_topic(risk, topic) -> int:
    """0 if the risk does not cover the topic, else a rank score. A risk covers it when every word of a short topic (60% of
    a long one) appears in its heading or body: each word counts once, wherever it appears."""
    if not topic:
        return 1
    heading, body = _hits(risk.heading, topic), _hits(risk.body, topic)
    covered = sum(1 for t in topic if _find(risk.heading, t) or _find(risk.body, t))
    needed = len(topic) if len(topic) <= 2 else (len(topic) * 3 + 4) // 5
    return 3 * heading + body if covered >= needed else 0


def _window(sentence: str, topic: tuple[str, ...]) -> str:
    """The sentence, cut to a readable length around the first topic word so the quote shows what was asked about.
    A cut leaves the words verbatim and marks the cut with "..."."""
    text = " ".join(sentence.split())
    if len(text) <= QUOTE_CHARS:
        return text
    hit = next((m for t in topic if (m := _find(text, t))), None)
    start = 0
    if hit is not None and hit.start() > QUOTE_CHARS - 80:
        start = text.rfind(" ", 0, max(0, hit.start() - 80)) + 1
    end = start + QUOTE_CHARS
    clipped = text[start:end]
    if end < len(text):
        clipped = clipped.rsplit(" ", 1)[0] + " ..."
    return ("... " if start else "") + clipped


def _quote_with(risk, topic, old_body: str | None = None) -> str:
    """A sentence of the risk that mentions the topic. For a modified risk, a sentence the old text did not have."""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", risk.body) if x.strip()]
    if old_body is not None:
        fresh = added_sentences(old_body, risk.body, limit=len(sentences))
        if fresh:
            sentences = fresh
    best = max(sentences, key=lambda x: _hits(x, topic), default="") if topic else ""
    if best and _hits(best, topic):
        return _window(best, topic)
    return _window(sentences[0] if sentences else risk.body, topic)


def _item(risk, accession: str, **extra) -> dict:
    return {"heading": risk.heading, "quote": _quote_with(risk, extra.pop("topic", ()), extra.pop("old_body", None)),
            "accession": accession, "start": risk.start, "end": risk.end, **extra}


def _gained_topic(m, topic) -> bool:
    """A reworded risk counts for a topic only when the topic is in text the earlier filing did not have."""
    if not topic or m.old is None or m.new is None:
        return True
    return any(_hits(x, topic) for x in added_sentences(m.old.body, m.new.body, limit=10_000))


def _left_out(route: "Route") -> str:
    return f" (leaving out risks that mention {' '.join(route.exclude)!r})" if route.exclude else ""


def _excluded(risk, exclude: tuple[str, ...]) -> bool:
    return bool(exclude) and _hits(f"{risk.heading} {risk.body}", exclude) > 0


def _picked(changes: RiskChanges, labels, topic, exclude=()) -> list:
    return [(label, m) for label in labels for m in changes.of(label)
            if _matches_topic(m.new or m.old, topic) and not _excluded(m.new or m.old, exclude)
            and (label != "modified" or _gained_topic(m, topic))]


def risk_answer(route: Route, changes: RiskChanges) -> dict:
    topic = route.topic
    old, new = changes.old.accession, changes.new.accession
    if route.changes:
        labels = route.labels
        picked = _picked(changes, labels, topic, route.exclude)
        reworded = False
        if not picked and "modified" not in labels and "new" in labels:
            # nothing is wholly new or gone: the change a reader wants is in the risks that were reworded
            picked, labels, reworded = _picked(changes, ("modified",), topic, route.exclude), (*labels, "modified"), True
        items = [_item(m.new or m.old, new if m.new else old, label=label, topic=topic,
                       old_body=m.old.body if label == "modified" and m.old and m.new else None)
                 for label, m in picked[:SHOWN * 2]]
        counts = {label: sum(1 for l, _ in picked if l == label) for label in labels}
        said = ", ".join(f"{counts[l]} {l}" for l in route.labels)
        text = (f"{route.company}: {said} risk(s)"
                + (f" matching {' '.join(topic)!r}" if topic else "") + _left_out(route)
                + f" between the filings {old} and {new}.")
        if reworded:
            text += (f" No risk is wholly {' or '.join(route.labels)}; {counts['modified']} existing risk(s) were reworded."
                     + (" Each quote below is a sentence the earlier filing did not contain." if counts["modified"] else ""))
        return {"kind": "changes", "text": text, "items": items, "counts": counts}
    found = []
    for risk in (m.new for m in changes.matches if m.new):
        score = _matches_topic(risk, topic)
        if score and not _excluded(risk, route.exclude):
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
    text = (f"{route.company}: {len(found)} risk(s) in the latest filing mention {' '.join(topic)!r}{_left_out(route)}."
            if found else f"{route.company}: no risk in the latest filing mentions {' '.join(topic)!r}{_left_out(route)}.")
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
