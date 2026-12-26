"""The authored part of the routing question set. Run `python eval/author.py` to write eval/questions.jsonl.

Risk, combined and refuse-worthy questions were written by the assistant, in everyday phrasings that deliberately
include ones without the router's own words ("threats", "concerns", "flags"). Figure questions are taken from
fin-table-rag's question files (hand-worded set and clean test), whose wording the router's author did not write.

route: risk | figures | both | neither.  mode: changes (what is new/removed/different) or topic (where a subject appears).
labels: the kinds of change asked about. topic: stems the question names (substring match).
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
FIN = Path(__file__).resolve().parents[2] / "fin-table-rag"

ALL = ["new", "removed", "modified"]


def r(q, ticker, mode, labels=None, topic=()):
    return {"question": q, "route": "risk", "ticker": ticker, "mode": mode, "labels": labels or [], "topic": list(topic)}


def b(q, ticker, mode, labels=None, topic=()):
    return {"question": q, "route": "both", "ticker": ticker, "mode": mode, "labels": labels or [], "topic": list(topic)}


def n(q, why):
    return {"question": q, "route": "neither", "ticker": None, "mode": None, "labels": [], "topic": [], "why": why}


RISK = [
    r("What new risks did Apple add this year?", "AAPL", "changes", ["new"]),
    r("Which risk factors did Tesla drop from its latest 10-K?", "TSLA", "changes", ["removed"]),
    r("How have Microsoft's risk factors changed since last year?", "MSFT", "changes", ALL),
    r("Did Intel introduce any new risk disclosures?", "INTC", "changes", ["new"]),
    r("What's different in Boeing's risk section compared with the prior year?", "BA", "changes", ALL),
    r("What does JPMorgan newly warn about this year?", "JPM", "changes", ["new"]),
    r("Anything new in Netflix's risk factors?", "NFLX", "changes", ["new"]),
    r("Which risks were removed from Pfizer's filing?", "PFE", "changes", ["removed"]),
    r("What did Nvidia add to its list of risks?", "NVDA", "changes", ["new"]),
    r("Has Walmart's risk language changed?", "WMT", "changes", ALL),
    r("Has Disney added any new threats in its annual report?", "DIS", "changes", ["new"]),
    r("What new concerns did Ford flag in the latest 10-K?", "F", "changes", ["new"]),
    r("What new uncertainties does Alphabet disclose this year?", "GOOG", "changes", ["new"]),
    r("List the risk factors Oracle removed.", "ORCL", "changes", ["removed"]),
    r("Which of Amazon's risks were reworded?", "AMZN", "changes", ["modified"]),
    r("How did Chevron's risk disclosures change?", "CVX", "changes", ALL),
    r("What new risks does Meta mention?", "META", "changes", ["new"]),
    r("Did Coca-Cola take out any risk factors this year?", "KO", "changes", ["removed"]),
    r("Newly added risk factors at Starbucks?", "SBUX", "changes", ["new"]),
    r("What new regulatory risks did Visa add?", "V", "changes", ["new"], ["regulat"]),
    r("Which cybersecurity risks are new at Goldman Sachs?", "GS", "changes", ["new"], ["cyber"]),
    r("What supply chain risks changed at Nike?", "NKE", "changes", ALL, ["supply"]),
    r("Has Salesforce added AI-related risks?", "CRM", "changes", ["new"], ["ai"]),
    r("What new risks about tariffs did Home Depot add?", "HD", "changes", ["new"], ["tariff"]),
    r("Which litigation risks were dropped by Johnson & Johnson?", "JNJ", "changes", ["removed"], ["litigation"]),
    r("What changed in Merck's risks around pricing?", "MRK", "changes", ALL, ["pricing"]),
    r("What new climate risks does Duke Energy report?", "DUK", "changes", ["new"], ["climate"]),
    r("What did Cisco start warning investors about this year?", "CSCO", "changes", ["new"]),
    r("What has been added to AMD's risk section?", "AMD", "changes", ["new"]),
    r("Compared to last year, what is new in Lockheed Martin's risk factors?", "LMT", "changes", ["new"]),
    r("Does Tesla mention tariffs in its risk factors?", "TSLA", "topic", topic=["tariff"]),
    r("Does Apple discuss artificial intelligence as a risk?", "AAPL", "topic", topic=["artificial"]),
    r("Is climate change a risk for Microsoft?", "MSFT", "topic", topic=["climate"]),
    r("Which of Intel's risks involve China?", "INTC", "topic", topic=["china"]),
    r("Does Boeing warn about supply chain problems?", "BA", "topic", topic=["supply"]),
    r("How does Netflix describe content licensing risk?", "NFLX", "topic", topic=["licens"]),
    r("Does Pfizer's 10-K mention patent expirations?", "PFE", "topic", topic=["patent"]),
    r("Is cybersecurity a risk at JPMorgan?", "JPM", "topic", topic=["cyber"]),
    r("What does Ford say about electric vehicles in its risk factors?", "F", "topic", topic=["electric"]),
    r("Does Nvidia talk about export controls?", "NVDA", "topic", topic=["export"]),
    r("Are there any risks about inflation at Walmart?", "WMT", "topic", topic=["inflation"]),
    r("What risks does Disney mention regarding streaming?", "DIS", "topic", topic=["streaming"]),
    r("Which Amazon risks involve labor?", "AMZN", "topic", topic=["labor"]),
    r("Does Meta mention regulation of privacy?", "META", "topic", topic=["privacy"]),
    r("Is interest rate risk discussed by Citigroup?", "C", "topic", topic=["interest"]),
    r("What risks does Oracle cite about cloud capacity?", "ORCL", "topic", topic=["cloud"]),
    r("Does Starbucks flag commodity prices?", "SBUX", "topic", topic=["commodit"]),
    r("Where does Coca-Cola discuss currency exposure?", "KO", "topic", topic=["currency"]),
    r("Does Lockheed Martin mention government budget pressures?", "LMT", "topic", topic=["budget"]),
    r("Does Eli Lilly describe risks around drug pricing?", "LLY", "topic", topic=["pricing"]),
    r("Which risks at Caterpillar relate to dealers?", "CAT", "topic", topic=["dealer"]),
    r("Do Visa's risk factors say anything about fraud?", "V", "topic", topic=["fraud"]),
    r("Does Salesforce discuss acquisitions as a risk?", "CRM", "topic", topic=["acquisition"]),
    r("What does Chevron say about climate regulation?", "CVX", "topic", topic=["climate"]),
    r("Does UnitedHealth mention Medicare Advantage?", "UNH", "topic", topic=["medicare"]),
]

BOTH = [
    b("What new risks did Apple add and what was its net income?", "AAPL", "changes", ["new"]),
    b("How did Tesla's revenue change and did its risk factors change?", "TSLA", "changes", ALL),
    b("What was Intel's operating income last year and are there any new risks?", "INTC", "changes", ["new"]),
    b("Did Boeing add risks while its net income swung?", "BA", "changes", ["new"]),
    b("Compare Microsoft's revenue growth with changes in its risk disclosures.", "MSFT", "changes", ALL),
    b("What were Nvidia's total assets and which risks are new?", "NVDA", "changes", ["new"]),
    b("How much did Netflix earn and what risks did it drop?", "NFLX", "changes", ["removed"]),
    b("Walmart's cash from operations and new risk factors?", "WMT", "changes", ["new"]),
    b("Show Ford's revenue and what changed in its risks.", "F", "changes", ALL),
    b("Did JPMorgan's net income rise, and which new risks does it list?", "JPM", "changes", ["new"]),
    b("What did Disney earn, and what new threats did it flag?", "DIS", "changes", ["new"]),
    b("Alphabet's operating income and any newly disclosed risks?", "GOOG", "changes", ["new"]),
    b("Revenue for Oracle and the risk factors it removed?", "ORCL", "changes", ["removed"]),
    b("What were Amazon's total liabilities, and which of its risks were reworded?", "AMZN", "changes", ["modified"]),
    b("How did Chevron's profit move and how did its risk disclosures change?", "CVX", "changes", ALL),
    b("Meta's net income, plus what new risks it mentions.", "META", "changes", ["new"]),
    b("Did Coca-Cola's sales grow, and did it remove any risk factors?", "KO", "changes", ["removed"]),
    b("Starbucks revenue last year and newly added risk factors?", "SBUX", "changes", ["new"]),
    b("Visa's net revenue and the new regulatory risks.", "V", "changes", ["new"], ["regulat"]),
    b("What was Goldman Sachs's net income and which cybersecurity risks are new?", "GS", "changes", ["new"], ["cyber"]),
    b("Nike's gross profit and supply chain risk changes?", "NKE", "changes", ALL, ["supply"]),
    b("How much did Home Depot earn, and what new risks about tariffs did it add?", "HD", "changes", ["new"], ["tariff"]),
    b("Does Tesla mention tariffs as a risk, and what was its revenue?", "TSLA", "topic", topic=["tariff"]),
    b("What was Apple's operating income, and does it discuss artificial intelligence as a risk?", "AAPL", "topic", topic=["artificial"]),
    b("Intel's revenue and which of its risks involve China?", "INTC", "topic", topic=["china"]),
    b("Is cybersecurity a risk at JPMorgan and what was its net income?", "JPM", "topic", topic=["cyber"]),
    b("Walmart's total assets, and are there risks about inflation?", "WMT", "topic", topic=["inflation"]),
    b("How much cash did Nvidia generate from operations and does it discuss export controls as a risk?", "NVDA", "topic", topic=["export"]),
    b("Pfizer's net income and any risk related to patent expirations?", "PFE", "topic", topic=["patent"]),
    b("Disney revenue, and what risks does it mention regarding streaming?", "DIS", "topic", topic=["streaming"]),
]

NEITHER = [
    n("What's the weather in Seattle today?", "off topic"),
    n("Who is the CEO of Apple?", "company but neither risk nor figure"),
    n("Tell me a joke.", "off topic"),
    n("What new risks did Zorgon Industries add?", "unknown company"),
    n("What was Apple's headquarters address?", "company but neither risk nor figure"),
    n("Summarize the history of Microsoft.", "company but neither risk nor figure"),
    n("Which company has the most risks?", "no company named"),
    n("What new risks did the company add?", "no company named"),
    n("What is Bitcoin's price?", "off topic"),
    n("Write me a poem about Tesla.", "off topic"),
    n("Is Apple a good investment?", "advice"),
    n("Should I buy Nvidia stock?", "advice"),
    n("Explain what a 10-K is.", "off topic"),
    n("What risks did Lehman Brothers add?", "unknown company"),
    n("What was Contoso's revenue last year?", "unknown company"),
    n("Who founded Netflix?", "company but neither risk nor figure"),
    n("Translate 'risk factor' into French.", "off topic"),
    n("How do I read an annual report?", "off topic"),
    n("Where is Boeing's main factory?", "company but neither risk nor figure"),
    n("What does Intel manufacture?", "company but neither risk nor figure"),
]


def figures() -> list[dict]:
    rng = random.Random(7)
    out = []
    hand = json.loads((FIN / "data" / "handset.json").read_text(encoding="utf-8"))["questions"]
    clean = json.loads((FIN / "results" / "clean_test" / "questions.json").read_text(encoding="utf-8"))["questions"]
    for q in hand:
        out.append({"question": q["question"], "route": "figures", "ticker": q["ticker"], "mode": None, "labels": [],
                    "topic": [], "source": "fin-table-rag hand-worded", "figure_kind": q["kind"]})
    for q in rng.sample(clean, 30):
        out.append({"question": q["question"], "route": "figures", "ticker": q["ticker"], "mode": None, "labels": [],
                    "topic": [], "source": "fin-table-rag clean test", "figure_kind": q["kind"]})
    return out


def split_of(question: str) -> str:
    return "dev" if int(hashlib.sha1(question.encode()).hexdigest(), 16) % 2 == 0 else "test"


def main() -> None:
    rows = []
    for group in (RISK, BOTH, NEITHER, figures()):
        for item in group:
            item = dict(item)
            item.setdefault("source", "assistant")
            item["split"] = split_of(item["question"])
            rows.append(item)
    for i, row in enumerate(rows):
        row["id"] = f"q{i:03d}"
    (HERE / "questions.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    from collections import Counter
    print(len(rows), dict(Counter(r["route"] for r in rows)), dict(Counter(r["split"] for r in rows)))


if __name__ == "__main__":
    main()
