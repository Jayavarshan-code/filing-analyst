"""The figures side of the brief: a few headline numbers for the same two fiscal years, from fin-table-rag's fact store.

Only dollar figures that the filing reports itself are used, each with the fact id and accession it came from.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from fin_table_rag.tablerag import Concept, Facts

# (label, candidate concepts in order of preference)
# Cash from operations at a bank swings with its trading and funding activity, not with its business; the brief says so.
VOLATILE_FOR_BANKS = "Cash from operations"

ITEMS: list[tuple[str, tuple[str, ...]]] = [
    ("Revenue", ("us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                 "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax")),
    ("Operating income", ("us-gaap:OperatingIncomeLoss",)),
    ("Net income", ("us-gaap:NetIncomeLoss", "us-gaap:ProfitLoss")),
    ("Cash from operations", ("us-gaap:NetCashProvidedByUsedInOperatingActivities",)),
    ("Total assets", ("us-gaap:Assets",)),
    ("Total liabilities", ("us-gaap:Liabilities",)),
]
TOLERANCE_DAYS = 10


@dataclass(frozen=True)
class Figure:
    label: str
    concept: str
    old_end: str
    new_end: str
    old_value: float
    new_value: float
    old_fact: int
    new_fact: int
    old_accession: str
    new_accession: str

    @property
    def change(self) -> float:
        return self.new_value - self.old_value

    @property
    def pct(self) -> float | None:
        """Percentage change, or None when it would mislead: an old value of zero, a negative old value, or a sign change."""
        if self.old_value <= 0 or self.new_value < 0:
            return None
        return 100.0 * self.change / self.old_value

    @property
    def pct_note(self) -> str:
        if self.pct is not None:
            return f"{self.pct:+.1f}%"
        if self.old_value == 0:
            return "n/m, was zero"
        if (self.old_value < 0) != (self.new_value < 0) and self.new_value != 0:
            return "n/m, sign changed"
        return "n/m, negative base"


def _near(ends: list[str], target: str | None) -> str | None:
    if target is None:
        return None
    day = dt.date.fromisoformat(target)
    best = min(ends, key=lambda e: abs((dt.date.fromisoformat(e) - day).days), default=None)
    if best is not None and abs((dt.date.fromisoformat(best) - day).days) <= TOLERANCE_DAYS:
        return best
    return None


def _pick(concepts: dict[str, Concept], names: tuple[str, ...]) -> Concept | None:
    present = [concepts[n] for n in names if n in concepts]
    if not present:
        return None
    return max(present, key=lambda c: (max(c.series), c.primary, c.occurrences))


def figures_for(facts: Facts, ticker: str, old_report: str | None, new_report: str | None) -> list[Figure]:
    """Headline figures for the fiscal years the two risk filings cover (matched on the period end date)."""
    concepts = facts.concepts(ticker)
    out: list[Figure] = []
    for label, names in ITEMS:
        concept = _pick(concepts, names)
        if concept is None:
            continue
        ends = sorted(concept.series)
        new_end, old_end = _near(ends, new_report), _near(ends, old_report)
        if new_end is None or old_end is None or new_end == old_end:
            continue
        new_value, new_fact, new_acc, _ = concept.series[new_end]
        old_value, old_fact, old_acc, _ = concept.series[old_end]
        out.append(Figure(label, concept.name, old_end, new_end, float(old_value), float(new_value),
                          old_fact, new_fact, old_acc, new_acc))
    return out
