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

### Question answering (in progress)

A rules-based router will send the risk part of a question to the risk data and the numeric part to
fin-table-rag's pipeline, and return both answers with their evidence. Not finished; see the repository history.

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
- Risk matching is word overlap (TF-IDF), not a model; very short additions inside a long risk can be missed.
- Figures are matched to the risk filings by fiscal-year end date, within ten days. A figure missing for either year is left out, not estimated.
- Intel's risk text is segmented by layout alone and is flagged as unreliable in sec-risk-diff.
