# filing-analyst

One company, one year: what changed in its 10-K risk factors, next to what happened to its reported figures.

This project joins two others and changes neither:

| Project | Reads | Gives |
|---|---|---|
| [sec-risk-diff](https://github.com/Jayavarshan-code/sec-risk-diff) | the risk-factor text of each 10-K | which risks are new, removed or modified, with exact quotes and character offsets |
| [fin-table-rag](https://github.com/Jayavarshan-code/fin-table-rag) | the tagged (inline XBRL) numbers of each 10-K | reported dollar figures, with the fact id each came from |

Both cover the same 105 companies, so a company can be looked up in both by its CIK.

## What it does today

### The filing brief (no model)

```
filing-analyst brief AAPL
filing-analyst brief AAPL --out out/aapl.md
```

For the company's two latest parsed 10-Ks it prints:

- the counts of new, removed, modified and unchanged risks;
- each new risk with a quote and where it sits in the filing (accession and character range);
- the most changed risks, with the sentences that were added;
- a table of headline figures (revenue, operating income, net income, cash from operations, total assets, total
  liabilities) for the same two fiscal years, each with the fact ids behind it.

The brief puts the two kinds of evidence next to each other. It does not say that a risk caused a result.
Nothing in it comes from a model, so it needs no GPU and gives the same output every time.

Run on all 105 companies: 101 give a full brief. IBM, U.S. Bancorp and Wells Fargo keep their statements in an
annual-report exhibit that has no tagged data in the main filing, and Progressive has none of the headline items,
so for those four the brief shows the risk side and says that no figures matched.

### Question answering

```
filing-analyst ask "What new risks did Apple add?"
filing-analyst ask "Does Tesla mention tariffs in its risk factors?"
filing-analyst ask "What new risks did Apple add and what was its revenue?"
```

A rules-based router (no model) names the company, then decides what the question asks for:

| The question has | It is sent to | How it is answered |
|---|---|---|
| risk words ("risk", "risks") | the risk data | by code: new, removed or modified risks (filtered by what the question asks and by topic words), or the risks that mention a topic and whether they are new; each with a verbatim quote and character offsets |
| figure words ("revenue", "net income", "assets", ...) | fin-table-rag's pipeline | the model only plans and sometimes picks a line item; code finds, reads, computes and verifies the figure, or refuses |
| both | both | both answers side by side, with a note that the risk and the figure are separate evidence, not cause and effect |
| neither, or no known company | nobody | a refusal that says why |

A risk-only question never calls the model, so it needs no GPU. If the parser flagged a company's filings (for example
Intel's, which are segmented from the page layout alone), the answer says so.

Topic search is word matching on the risk text, not meaning: "tariff" finds risks that contain "tariff", not every
risk about trade.

## Setup

```
python -m venv .venv
.venv\Scripts\pip install -e ..\sec-risk-diff -e ..\fin-table-rag -e .[dev]
```

The two projects keep their database URLs in their own `.env` files. This project reads them from there and never
stores or prints them; copy `.env.example` to `.env` only if the projects are not in sibling folders.

## Tests

```
.venv\Scripts\python -m pytest
```

The tests use made-up data and need no database or model.

## Limits

- Only the two latest 10-Ks of a company are compared.
- The router is a list of words, so a question phrased without any of them is refused rather than guessed. The combined risk-and-figure path has been tested with made-up data; its figures part has not yet been run end to end against the model.
- Risk matching is word overlap (TF-IDF), not a model; very short additions inside a long risk can be missed.
- Figures are matched to the risk filings by fiscal-year end date, within ten days. A figure missing for either year is left out, not estimated.
- Intel's risk text is segmented by layout alone and is flagged as unreliable in sec-risk-diff.
