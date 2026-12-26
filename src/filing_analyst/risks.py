"""The risk side of the brief: the company's two latest 10-Ks and how their risks line up (sec-risk-diff's own aligner)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sec_risk_diff.align import Match, align
from sec_risk_diff.segment import Risk

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class FilingRef:
    accession: str
    report_date: str | None
    source_url: str | None


@dataclass(frozen=True)
class RiskChanges:
    ticker: str
    company: str
    old: FilingRef
    new: FilingRef
    matches: list[Match]
    sources: dict[str, dict]  # label -> {accession, start, end}: where each quoted risk sits in its filing

    def of(self, label: str) -> list[Match]:
        return [m for m in self.matches if m.label == label]


def latest_two(conn, ticker: str, cik: str | None = None) -> tuple[str, str, FilingRef, FilingRef] | None:
    """The two latest parsed 10-Ks. A ticker the risk database does not list (GOOG for Alphabet's GOOGL) is found by CIK."""
    row = conn.execute("SELECT cik, name FROM companies WHERE upper(ticker) = upper(%s)", (ticker,)).fetchone()
    if row is None and cik:
        row = conn.execute("SELECT cik, name FROM companies WHERE cik = %s", (cik,)).fetchone()
    if row is None:
        return None
    cik, name = row
    filings = conn.execute(
        "SELECT accession, report_date, source_url FROM filings WHERE cik = %s AND form LIKE '10-K%%'"
        " AND item1a_status = 'found' ORDER BY report_date DESC NULLS LAST LIMIT 2", (cik,)).fetchall()
    if len(filings) < 2:
        return None
    new, old = (FilingRef(a, str(d) if d else None, u) for a, d, u in filings)
    return cik, name, old, new


def load_risks(conn, accession: str) -> list[Risk]:
    rows = conn.execute(
        "SELECT idx, category, heading, body, start_offset, end_offset, signature FROM risks"
        " WHERE accession = %s ORDER BY idx", (accession,)).fetchall()
    return [Risk(*row) for row in rows]


def risk_changes(conn, ticker: str, cik: str | None = None) -> RiskChanges | None:
    found = latest_two(conn, ticker, cik)
    if found is None:
        return None
    _, name, old, new = found
    matches = align(load_risks(conn, old.accession), load_risks(conn, new.accession))
    return RiskChanges(ticker.upper(), name, old, new, matches, {})


def added_sentences(old_body: str, new_body: str, limit: int = 2) -> list[str]:
    """Sentences of the new text that the old text does not contain: what a modified risk gained."""
    known = {_norm(s) for s in _SENTENCE.split(old_body) if s.strip()}
    fresh = [s.strip() for s in _SENTENCE.split(new_body) if s.strip() and _norm(s) not in known]
    return fresh[:limit]


def _norm(sentence: str) -> str:
    return re.sub(r"\s+", " ", sentence).strip().lower()


UNRELIABLE = {"SEGMENTED_STRUCTURALLY": "segmented from the page layout alone",
              "RISK_EMPTY_BODY": "has risks without any body text", "RISK_VERY_LARGE": "has risks of unusual length",
              "RISK_STYLES_MIXED": "mixes several heading styles", "CATEGORY_LOOKS_LIKE_RISK": "has category labels that look like risks"}


def reliability_notes(conn, *accessions: str) -> list[str]:
    """What the parser itself flagged about these filings, in plain words (empty when nothing was flagged)."""
    notes: list[str] = []
    for accession in accessions:
        row = conn.execute("SELECT quality_flags FROM filings WHERE accession = %s", (accession,)).fetchone()
        for flag in (row[0] if row and row[0] else []):
            reason = UNRELIABLE.get(flag.get("code"))
            if reason and f"{accession}: {reason}" not in notes:
                notes.append(f"{accession}: {reason}")
    return notes
