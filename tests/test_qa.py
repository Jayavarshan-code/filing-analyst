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


# -- found by auditing real answers ---------------------------------------------------------------------------------


def test_filler_words_do_not_become_the_topic():
    # "anything", "list" and "swung" made real questions search the risks for a word no risk contains
    assert route("Anything new in Apple's risk factors?", FakeFacts).topic == ()
    assert route("List the risk factors Apple removed.", FakeFacts).topic == ()
    assert route("Did Apple add risks while its net income swung?", FakeFacts).topic == ()


def test_ai_is_a_topic_and_a_hyphenated_word_is_split():
    assert route("Has Apple added AI-related risks?", FakeFacts).topic == ("ai",)
    assert route("Which Apple risks involve AI?", FakeFacts).topic == ("ai",)


def test_a_company_name_with_a_hyphen_is_not_a_topic():
    class F(FakeFacts):
        companies = [("KO", "COCA COLA CO")]
    assert route("Did Coca-Cola remove any risk factors?", F).topic == ()


def test_a_short_topic_matches_whole_words_only():
    maintain = risk(0, "Upkeep.", "We must maintain our systems.")
    ai = risk(1, "Models.", "Our AI systems may err.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("new", None, maintain), match("new", None, ai)], {})
    items = risk_answer(route("Which Apple risks involve AI?", FakeFacts), chg)["items"]
    assert [i["heading"] for i in items] == ["Models."]


def test_a_quote_shows_the_topic_even_when_it_is_late_in_a_long_sentence():
    long = "word " * 120 + "tariffs hurt margins. Then more text."
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("new", None, risk(0, "Costs.", long))], {})
    item = risk_answer(route("Does Apple mention tariffs?", FakeFacts), chg)["items"][0]
    assert "tariffs" in item["quote"] and len(item["quote"]) < 420
    assert item["quote"].removeprefix("... ").removesuffix(" ...") in " ".join(long.split())


def test_when_nothing_is_wholly_new_the_reworded_risks_that_gained_the_topic_are_shown():
    ans = risk_answer(route("What new risks about tariffs did Apple add?", FakeFacts), changes_with_only_a_reworded_risk())
    assert ans["counts"]["new"] == 0 and ans["counts"]["modified"] == 1
    assert "reworded" in ans["text"] and ans["items"][0]["quote"] == "New tariffs were imposed in 2026."


def test_a_reworded_risk_counts_only_when_the_topic_is_in_the_added_text():
    old = risk(1, "Trade.", "Tariffs could raise costs. Rates matter.")
    new = risk(1, "Trade.", "Tariffs could raise costs. Rates and wages matter.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("modified", old, new)], {})
    ans = risk_answer(route("What new risks about tariffs did Apple add?", FakeFacts), chg)
    assert ans["items"] == []


def changes_with_only_a_reworded_risk():
    old = risk(1, "Trade measures.", "Tariffs could raise our costs.")
    new = risk(1, "Trade measures.", "Tariffs could raise our costs. New tariffs were imposed in 2026.")
    return RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("modified", old, new)], {})


def test_every_word_of_a_two_word_topic_must_appear():
    # "export controls" matched any risk containing "control" ("lack of direct control over suppliers")
    both = risk(0, "Trade rules.", "Export controls may limit our sales.")
    one = risk(1, "Suppliers.", "We have a lack of direct control over suppliers.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("new", None, both), match("new", None, one)], {})
    items = risk_answer(route("Does Apple talk about export controls?", FakeFacts), chg)["items"]
    assert [i["heading"] for i in items] == ["Trade rules."]


def test_introduce_asks_for_new_risks_and_disclosures_is_not_a_topic():
    r = route("Did Apple introduce any new risk disclosures?", FakeFacts)
    assert r.changes and r.topic == () and r.labels == ("new",)


def test_one_word_in_heading_and_body_does_not_satisfy_a_two_word_topic():
    # "export" in both the heading and the body counted twice and passed for "export controls"
    only_export = risk(0, "Export sales grow.", "Export volumes rose and export prices held.")
    both = risk(1, "Trade rules.", "Export controls may limit our sales.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("new", None, only_export), match("new", None, both)], {})
    items = risk_answer(route("Does Apple talk about export controls?", FakeFacts), chg)["items"]
    assert [i["heading"] for i in items] == ["Trade rules."]


def test_compare_and_growth_are_not_topics():
    r = route("Compare Apple's revenue growth with changes in its risk disclosures.", FakeFacts)
    assert r.topic == () and r.risks and r.figures


# -- complex questions: the three wrong answers and the refusals around them -----------------------------------------


def test_two_companies_in_one_question_are_refused_not_answered_for_one_of_them():
    for q in ("Compare Apple and Microsoft risks about AI.", "Did Tesla mention losing market share to Apple?"):
        reason = route(q, FakeFacts)
        assert isinstance(reason, str) and "one company at a time" in reason


def test_a_question_across_companies_is_refused_with_the_right_reason():
    reason = route("Which companies mention AI risk?", FakeFacts)
    assert isinstance(reason, str) and "across companies" in reason


def test_a_multi_year_range_is_refused_because_only_two_filings_are_loaded():
    for q in ("What risks did Apple add over the past five years?", "Has Apple's risk language changed since 2019?"):
        reason = route(q, FakeFacts)
        assert isinstance(reason, str) and "two latest" in reason
    assert isinstance(route("What new risks did Apple add this year?", FakeFacts), Route)
    assert isinstance(route("How did Apple's risks change year over year?", FakeFacts), Route)


def test_a_figure_only_question_may_span_years():
    assert isinstance(route("What was Apple's revenue over the past five years?", FakeFacts), Route)


def test_but_not_leaves_a_topic_out_instead_of_requiring_it():
    r = route("What does Apple say about regulation but not antitrust?", FakeFacts)
    assert r.topic == ("regulation",) and r.exclude == ("antitrust",)
    both = risk(0, "Rules.", "Regulation of privacy applies.")
    anti = risk(1, "Competition.", "Regulation and antitrust scrutiny apply.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("new", None, both), match("new", None, anti)], {})
    ans = risk_answer(r, chg)
    assert [i["heading"] for i in ans["items"]] == ["Rules."] and "antitrust" in ans["text"]


def test_a_bare_change_word_with_a_company_is_a_risk_question():
    r = route("Has Apple added anything about artificial intelligence regulation?", FakeFacts)
    assert isinstance(r, Route) and r.risks and r.changes and r.topic == ("ai", "regulation")


def test_a_figure_question_with_added_is_still_a_figure_question():
    r = route("What did Apple add to revenue?", FakeFacts)
    assert r.figures and not r.risks


def test_worried_is_a_risk_word():
    r = route("Is Tesla worried about tariffs on steel?", FakeFacts)
    assert isinstance(r, Route) and r.risks and r.topic[0] == "tariff"


def test_a_lowercase_word_that_is_another_companys_name_does_not_make_two_companies():
    class F(FakeFacts):
        companies = FakeFacts.companies + [("TGT", "Target Corp")]
    assert isinstance(route("Does Apple discuss target markets in its risk factors?", F), Route)


def test_a_company_named_only_by_its_ticker_still_counts_as_a_second_company():
    class F(FakeFacts):
        companies = FakeFacts.companies + [("AMD", "ADVANCED MICRO DEVICES INC")]
    reason = route("Did Apple mention losing market share to AMD?", F)
    assert isinstance(reason, str) and "one company at a time" in reason


def test_a_question_about_removed_risks_is_not_answered_with_reworded_ones():
    old = risk(1, "Trade measures.", "Tariffs could raise our costs.")
    new = risk(1, "Trade measures.", "Tariffs could raise our costs. New tariffs were imposed in 2026.")
    chg = RiskChanges("AAPL", "Apple Inc.", OLD, NEW, [match("modified", old, new)], {})
    ans = risk_answer(route("Did Apple remove any risk factors this year?", FakeFacts), chg)
    assert ans["items"] == [] and ans["counts"] == {"removed": 0}
