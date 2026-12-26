"""The filing brief: risk changes and reported figures for one company, side by side, with where each came from.

No model is involved. The brief puts the two kinds of evidence next to each other and does not claim that one caused the other.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fin_table_rag.tablerag import Facts, dollars

from .figures import VOLATILE_FOR_BANKS, Figure, figures_for
from .risks import RiskChanges, added_sentences, risk_changes
from .sources import facts_connection, risk_connection

QUOTE_CHARS = 320
MODIFIED_SHOWN = 8
NEW_SHOWN = 12

NOTE = ("The risk changes and the figures are shown side by side. They are separate pieces of evidence from the same "
        "filings; this brief does not say that one caused the other.")


@dataclass
class Brief:
    ticker: str
    company: str
    changes: RiskChanges | None
    figures: list[Figure] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def build(ticker: str, risk_conn=None, facts: Facts | None = None) -> Brief:
    own_risk = risk_conn is None
    risk_conn = risk_conn or risk_connection()
    own_facts = facts is None
    raw = facts_connection() if own_facts else None
    facts = facts or Facts(raw)
    try:
        row = facts.conn.execute("SELECT MIN(cik) FROM filings WHERE ticker = ?", (ticker.upper(),)).fetchone()
        cik = str(row[0]).zfill(10) if row and row[0] else None
        changes = risk_changes(risk_conn, ticker, cik)
        if changes is None:
            return Brief(ticker.upper(), ticker.upper(), None, [],
                         [f"{ticker.upper()}: no two parsed 10-Ks with a found Item 1A in the risk database"])
        problems: list[str] = []
        figures = figures_for(facts, ticker.upper(), changes.old.report_date, changes.new.report_date)
        if not figures:
            problems.append("no reported figures matched the two fiscal years of the risk filings")
        return Brief(ticker.upper(), changes.company, changes, figures, problems)
    finally:
        if own_risk:
            risk_conn.close()
        if own_facts and raw is not None:
            raw.close()


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE_CHARS else text[:QUOTE_CHARS].rsplit(" ", 1)[0] + " ..."


def _cite(accession: str, start: int, end: int) -> str:
    return f"{accession}, characters {start}-{end}"


def _money(value: float) -> str:
    return f"-{dollars(-value)}" if value < 0 else dollars(value)


def render(brief: Brief) -> str:
    lines = [f"# {brief.company} ({brief.ticker}): filing brief", ""]
    if brief.changes is None:
        return "\n".join(lines + [f"Not available. {p}" for p in brief.problems]) + "\n"
    c = brief.changes
    lines += [f"Fiscal years compared: report dates {c.old.report_date} and {c.new.report_date} "
              f"(filings {c.old.accession} and {c.new.accession}).", "", f"_{NOTE}_", ""]

    counts = {label: len(c.of(label)) for label in ("unchanged", "modified", "new", "removed")}
    lines += ["## Risk factors", "",
              f"{counts['new']} new, {counts['removed']} removed, {counts['modified']} modified, "
              f"{counts['unchanged']} unchanged ({sum(counts.values())} in total).", ""]

    new = c.of("new")
    if new:
        lines += [f"### New risks ({len(new)})", ""]
        for m in new[:NEW_SHOWN]:
            r = m.new
            lines += [f"- **{r.heading}**", f"  > {_quote(r.body)}", f"  ({_cite(c.new.accession, r.start, r.end)})"]
        if len(new) > NEW_SHOWN:
            lines.append(f"- ... and {len(new) - NEW_SHOWN} more")
        lines.append("")
    removed = c.of("removed")
    if removed:
        lines += [f"### Removed risks ({len(removed)})", ""]
        for m in removed[:NEW_SHOWN]:
            r = m.old
            lines += [f"- **{r.heading}** ({_cite(c.old.accession, r.start, r.end)})"]
        lines.append("")
    modified = sorted(c.of("modified"), key=lambda m: m.ratio)
    if modified:
        lines += [f"### Modified risks ({len(modified)}; the {min(len(modified), MODIFIED_SHOWN)} most changed)", ""]
        for m in modified[:MODIFIED_SHOWN]:
            lines.append(f"- **{m.new.heading}** (text similarity {m.ratio:.0%})")
            for sentence in added_sentences(m.old.body, m.new.body):
                lines.append(f"  > added: {_quote(sentence)}")
            lines.append(f"  ({_cite(c.new.accession, m.new.start, m.new.end)})")
        lines.append("")

    lines += ["## Reported figures", ""]
    if brief.figures:
        lines += [f"| Item | {brief.figures[0].old_end} | {brief.figures[0].new_end} | Change | Source facts |",
                  "|---|---:|---:|---:|---|"]
        for f in brief.figures:
            pct = f.pct_note
            lines.append(f"| {f.label} | {_money(f.old_value)} | {_money(f.new_value)} | {_money(f.change)} ({pct}) "
                         f"| fact {f.old_fact} ({f.old_accession}), fact {f.new_fact} ({f.new_accession}) |")
        lines.append("")
    if any(f.label == VOLATILE_FOR_BANKS and (f.pct is None or abs(f.pct) > 100) for f in brief.figures):
        lines += ["_Cash from operations moved by more than 100% or changed sign. For banks and brokers this line swings with trading "
                  "and funding flows, so such a move says little about the business._", ""]
    for p in brief.problems:
        lines += [f"_{p}._", ""]
    return "\n".join(lines).rstrip() + "\n"
