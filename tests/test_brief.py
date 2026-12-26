from types import SimpleNamespace

from fin_table_rag.tablerag import Concept
from sec_risk_diff.align import Match
from sec_risk_diff.segment import Risk

from filing_analyst.brief import NOTE, Brief, render
from filing_analyst.figures import figures_for
from filing_analyst.risks import FilingRef, RiskChanges, added_sentences

OLD = FilingRef("0001-25-000001", "2025-09-27", None)
NEW = FilingRef("0001-26-000001", "2026-09-26", None)


def risk(idx, heading, body="Body text. " * 5, start=0):
    return Risk(idx, None, heading, body, start, start + len(body), "bold")


def match(label, old=None, new=None, ratio=0.0):
    return Match(label, old, new, 0.0 if label in ("new", "removed") else 0.99, ratio)


def changes(matches):
    return RiskChanges("ACME", "Acme Corp", OLD, NEW, matches, {})


class FakeFacts:
    def __init__(self, concepts):
        self._c = concepts

    def concepts(self, ticker):
        return self._c


def concept(name, series, primary=False, occurrences=1):
    c = Concept(name)
    c.series = series
    c.primary = primary
    c.occurrences = occurrences
    return c


# -- added sentences ------------------------------------------------------------------------------------------------


def test_added_sentences_are_the_ones_the_old_text_lacks():
    old = "Demand could fall. Suppliers could fail."
    new = "Demand could fall. Suppliers could fail. A new regulation could limit sales."
    assert added_sentences(old, new) == ["A new regulation could limit sales."]


def test_added_sentences_ignore_case_and_spacing():
    assert added_sentences("Demand  could fall.", "demand could   fall. Costs may rise.") == ["Costs may rise."]


# -- figures --------------------------------------------------------------------------------------------------------


def test_figures_match_the_fiscal_year_ends_of_the_two_filings():
    facts = FakeFacts({
        "us-gaap:Revenues": concept("us-gaap:Revenues", {
            "2024-09-28": (300.0, 1, "A-24", "2023-10-01"),
            "2025-09-27": (400.0, 2, "A-25", "2024-09-29"),
            "2026-09-26": (500.0, 3, "A-26", "2025-09-28")}),
    })
    figures = figures_for(facts, "ACME", "2025-09-27", "2026-09-26")
    assert len(figures) == 1
    f = figures[0]
    assert (f.old_value, f.new_value, f.old_fact, f.new_fact) == (400.0, 500.0, 2, 3)
    assert f.change == 100.0 and f.pct == 25.0


def test_a_figure_without_both_fiscal_years_is_left_out_rather_than_guessed():
    facts = FakeFacts({
        "us-gaap:Revenues": concept("us-gaap:Revenues", {"2026-09-26": (500.0, 3, "A-26", "2025-09-28")}),
        "us-gaap:NetIncomeLoss": concept("us-gaap:NetIncomeLoss", {
            "2025-03-31": (10.0, 4, "A-25", "2024-04-01"), "2026-03-31": (12.0, 5, "A-26", "2025-04-01")}),
    })
    assert figures_for(facts, "ACME", "2025-09-27", "2026-09-26") == []


def test_the_revenue_concept_with_the_latest_period_wins():
    facts = FakeFacts({
        "us-gaap:Revenues": concept("us-gaap:Revenues", {
            "2025-09-27": (1.0, 1, "A", None), "2026-09-26": (2.0, 2, "A", None)}),
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax": concept(
            "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", {
                "2024-09-28": (7.0, 5, "A", None), "2025-09-27": (8.0, 6, "A", None)}),
    })
    figures = figures_for(facts, "ACME", "2025-09-27", "2026-09-26")
    assert figures and figures[0].concept == "us-gaap:Revenues"


def test_percentage_change_is_none_when_the_old_value_is_zero():
    facts = FakeFacts({"us-gaap:OperatingIncomeLoss": concept("us-gaap:OperatingIncomeLoss", {
        "2025-09-27": (0.0, 1, "A", None), "2026-09-26": (5.0, 2, "A", None)})})
    assert figures_for(facts, "ACME", "2025-09-27", "2026-09-26")[0].pct is None


# -- rendering ------------------------------------------------------------------------------------------------------


def test_the_brief_cites_where_every_new_risk_sits_and_does_not_claim_cause():
    c = changes([
        match("new", None, risk(0, "AI could harm us.", "AI technologies bring new risks. " * 3, start=1000)),
        match("removed", risk(1, "An old risk."), None),
        match("unchanged", risk(2, "Same."), risk(3, "Same."), 1.0),
    ])
    text = render(Brief("ACME", "Acme Corp", c, [], []))
    assert "1 new, 1 removed, 0 modified, 1 unchanged (3 in total)" in text
    assert "AI could harm us." in text and "0001-26-000001, characters 1000-" in text
    assert NOTE in text
    assert "caused" in NOTE and "does not say" in NOTE


def test_a_company_without_two_parsed_filings_gets_a_clear_message():
    text = render(Brief("ZZZ", "ZZZ", None, [], ["ZZZ: no two parsed 10-Ks with a found Item 1A in the risk database"]))
    assert "Not available" in text and "ZZZ" in text


def test_missing_figures_are_reported_not_hidden():
    c = changes([])
    text = render(Brief("ACME", "Acme Corp", c, [], ["no reported figures matched the two fiscal years"]))
    assert "no reported figures matched" in text


def test_a_ticker_missing_from_the_risk_database_is_found_by_cik():
    from filing_analyst.risks import latest_two

    class Conn:
        def execute(self, sql, params):
            self.last = (sql, params)
            return self

        def fetchone(self):
            return None if "upper(ticker)" in self.last[0] and self.last[1] == ("GOOG",) and not hasattr(self, "by_cik") \
                else ("0001652044", "Alphabet Inc.")

        def fetchall(self):
            return [("A-26", "2026-12-31", None), ("A-25", "2025-12-31", None)]

    conn = Conn()
    assert latest_two(conn, "GOOG") is None
    conn.by_cik = True
    found = latest_two(conn, "GOOG", "0001652044")
    assert found and found[1] == "Alphabet Inc." and found[3].accession == "A-26"


def _fig(old, new):
    from filing_analyst.figures import Figure
    return Figure("Net income", "us-gaap:NetIncomeLoss", "2025-12-31", "2026-12-31", old, new, 1, 2, "A", "B")


def test_percent_change_is_not_given_when_the_base_is_negative_or_the_sign_changes():
    assert _fig(100.0, 150.0).pct_note == "+50.0%"
    assert _fig(-100.0, 50.0).pct is None and _fig(-100.0, 50.0).pct_note == "n/m, sign changed"
    assert _fig(-100.0, -300.0).pct_note == "n/m, negative base"
    assert _fig(100.0, -20.0).pct_note == "n/m, sign changed"
    assert _fig(0.0, 5.0).pct_note == "n/m, was zero"
    assert _fig(100.0, 0.0).pct_note == "-100.0%"


def test_the_brief_warns_that_cash_from_operations_is_volatile_for_banks():
    from filing_analyst.figures import Figure
    fig = Figure("Cash from operations", "us-gaap:NetCashProvidedByUsedInOperatingActivities", "2025-12-31",
                 "2026-12-31", -10.0, 20.0, 1, 2, "A", "B")
    text = render(Brief("ACME", "Acme Corp", changes([]), [fig], []))
    assert "banks and brokers" in text and "n/m, sign changed" in text


def test_the_bank_note_is_left_out_when_cash_from_operations_moves_normally():
    from filing_analyst.figures import Figure
    fig = Figure("Cash from operations", "us-gaap:NetCashProvidedByUsedInOperatingActivities", "2025-12-31",
                 "2026-12-31", 100.0, 120.0, 1, 2, "A", "B")
    assert "banks and brokers" not in render(Brief("ACME", "Acme Corp", changes([]), [fig], []))


def test_negative_amounts_are_written_with_the_minus_before_the_dollar_sign():
    from filing_analyst.figures import Figure
    fig = Figure("Net income", "us-gaap:NetIncomeLoss", "2025-12-31", "2026-12-31", 1.0e9, -2.0e9, 1, 2, "A", "B")
    text = render(Brief("ACME", "Acme Corp", changes([]), [fig], []))
    assert "-$2" in text and "$-" not in text
