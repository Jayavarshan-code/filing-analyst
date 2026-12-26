from sec_risk_diff.align import Match
from sec_risk_diff.segment import Risk

from filing_analyst.brief import NOTE
from filing_analyst.qa import Route, answer_question, render, risk_answer, route
from filing_analyst.risks import FilingRef, RiskChanges

OLD = FilingRef("0001-25-000001", "2025-12-31", None)
NEW = FilingRef("0001-26-000001", "2026-12-31", None)


class _Rows:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeFacts:
    companies = [("AAPL", "Apple Inc."), ("TSLA", "Tesla, Inc."), ("MSFT", "MICROSOFT CORP")]

    class conn:
        @staticmethod
        def execute(sql, params):
            return _Rows(("0000320193",))


def risk(idx, heading, body):
    return Risk(idx, None, heading, body, idx * 1000, idx * 1000 + len(body), "bold")


def match(label, old, new, ratio=0.5):
    return Match(label, old, new, 0.0 if label in ("new", "removed") else 0.9, ratio)


def changes():
    ai = risk(0, "AI could harm the company.", "Artificial intelligence may fail. Models can err.")
    tariff_old = risk(1, "Trade measures.", "Tariffs could raise our costs.")
    tariff_new = risk(1, "Trade measures.", "Tariffs could raise our costs. New tariffs were imposed in 2026.")
    gone = risk(2, "A removed risk.", "Nothing about it remains.")
    return RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [
        match("new", None, ai), match("modified", tariff_old, tariff_new), match("removed", gone, None)], {})


# -- routing --------------------------------------------------------------------------------------------------------


def test_a_risk_question_routes_to_risks_only():
    r = route("What new risks did Apple add?", FakeFacts)
    assert isinstance(r, Route) and (r.ticker, r.risks, r.figures, r.changes) == ("AAPL", True, False, True)


def test_a_figures_question_routes_to_figures_only():
    r = route("What was Tesla's net income in 2025?", FakeFacts)
    assert (r.ticker, r.risks, r.figures) == ("TSLA", False, True)


def test_a_question_with_both_parts_routes_to_both():
    r = route("What new risks did Apple add and how did its revenue change?", FakeFacts)
    assert (r.risks, r.figures, r.changes) == (True, True, True)


def test_the_topic_is_what_is_left_after_company_and_routing_words():
    r = route("Does Tesla mention tariffs in its risk factors?", FakeFacts)
    assert r.topic == ("tariff",) and r.risks and not r.changes


def test_an_unknown_company_or_an_off_topic_question_is_not_routed():
    assert isinstance(route("What new risks did Zorg add?", FakeFacts), str)
    assert isinstance(route("What is Apple's favourite colour?", FakeFacts), str)


# -- the risk part --------------------------------------------------------------------------------------------------


def test_the_changes_answer_counts_and_cites_each_risk():
    r = route("What changed in Apple's risks?", FakeFacts)
    out = risk_answer(r, changes())
    assert out["counts"] == {"new": 1, "removed": 1, "modified": 1}
    new = next(i for i in out["items"] if i["label"] == "new")
    assert new["heading"] == "AI could harm the company." and new["accession"] == NEW.accession and new["start"] == 0
    removed = next(i for i in out["items"] if i["label"] == "removed")
    assert removed["accession"] == OLD.accession


def test_a_topic_filters_the_changes():
    r = route("What risks about tariffs changed at Apple?", FakeFacts)
    out = risk_answer(r, changes())
    assert [i["heading"] for i in out["items"]] == ["Trade measures."]


def test_a_topic_question_quotes_the_sentence_that_mentions_it_and_says_if_it_is_new():
    out = risk_answer(route("Does Apple mention artificial intelligence in its risk factors?", FakeFacts), changes())
    assert out["items"][0]["status"] == "new in the latest filing"
    assert out["items"][0]["quote"].startswith("Artificial intelligence may fail")


def test_a_topic_in_no_risk_says_so_instead_of_inventing_one():
    out = risk_answer(route("Does Apple mention submarines in its risk factors?", FakeFacts), changes())
    assert out["items"] == [] and "no risk" in out["text"]


# -- the whole answer -----------------------------------------------------------------------------------------------


def _figures(question, facts, chat):
    return {"answerable": True, "value_usd": 1.0, "quote": "Revenue was $1.", "evidence": []}, {"verified": True}


def test_a_risk_only_question_never_calls_the_figures_pipeline():
    def boom(*a, **k):
        raise AssertionError("the figures pipeline (the model) must not be called")

    res = answer_question("What new risks did Apple add?", FakeFacts, None, None, figures_fn=boom,
                          changes_fn=lambda conn, t, cik=None: changes())
    assert res.risks and res.figures is None and res.notes == []


def test_a_figures_only_question_never_reads_the_risks():
    def boom(*a, **k):
        raise AssertionError("risks must not be read")

    res = answer_question("What was Apple's revenue?", FakeFacts, None, None, figures_fn=_figures, changes_fn=boom)
    assert res.figures and res.risks is None


def test_a_question_with_both_parts_gets_both_and_the_no_cause_note():
    res = answer_question("What new risks did Apple add and what was its revenue?", FakeFacts, None, None,
                          figures_fn=_figures, changes_fn=lambda conn, t, cik=None: changes())
    assert res.risks and res.figures and res.notes == [NOTE]
    text = render(res)
    assert "AI could harm the company." in text and "Revenue was $1." in text and NOTE in text


def test_a_refused_figure_is_shown_as_not_answered():
    refused = lambda q, f, c: ({"answerable": False, "value_usd": None, "quote": "no reported figure is exactly 'x'"}, {})
    res = answer_question("What was Apple's revenue?", FakeFacts, None, None, figures_fn=refused)
    assert "not answered" in render(res)


def test_a_company_with_no_parsed_filings_is_said_to_be_unavailable():
    res = answer_question("What new risks did Apple add?", FakeFacts, None, None, changes_fn=lambda c, t, cik=None: None)
    assert res.risks["kind"] == "unavailable"


def test_only_new_risks_are_listed_when_the_question_asks_for_new_ones():
    out = risk_answer(route("What new risks did Apple add?", FakeFacts), changes())
    assert {i["label"] for i in out["items"]} == {"new"}
    out = risk_answer(route("Which risks did Apple drop?", FakeFacts), changes())
    assert {i["label"] for i in out["items"]} == {"removed"}
    out = risk_answer(route("What changed in Apple's risks?", FakeFacts), changes())
    assert {i["label"] for i in out["items"]} == {"new", "removed", "modified"}


def test_flagged_filings_are_called_out_in_the_answer():
    class Conn:
        def execute(self, sql, params):
            self.params = params
            return self

        def fetchone(self):
            return ([{"code": "SEGMENTED_STRUCTURALLY"}],) if self.params == (NEW.accession,) else ([],)

    from filing_analyst.risks import reliability_notes
    assert reliability_notes(Conn(), OLD.accession, NEW.accession) == [f"{NEW.accession}: segmented from the page layout alone"]


def test_everyday_synonyms_for_risk_route_to_the_risk_part():
    for q in ("What new concerns did Tesla flag?", "What does Apple newly warn about?", "Any new threats at Microsoft?"):
        r = route(q, FakeFacts)
        assert isinstance(r, Route) and r.risks, q


def test_a_verb_that_asks_what_the_filing_says_is_a_risk_question_when_no_figure_is_asked():
    r = route("Does Tesla mention patent expirations?", FakeFacts)
    assert r.risks and not r.figures and r.topic == ("patent", "expiration")


def test_reworded_means_modified_and_earn_is_a_figure_word():
    assert route("Which of Apple's risks were reworded?", FakeFacts).labels == ("modified",)
    assert route("What did Apple earn last year?", FakeFacts).figures


def test_a_distinctive_name_word_resolves_the_company_when_the_full_name_is_not_used():
    class Facts(FakeFacts):
        companies = [("DIS", "Walt Disney Co"), ("AAPL", "Apple Inc.")]

    r = route("What risks does Disney mention regarding streaming?", Facts)
    assert isinstance(r, Route) and r.ticker == "DIS"
