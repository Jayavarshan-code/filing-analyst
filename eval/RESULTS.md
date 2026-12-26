# Router evaluation

Question set: `eval/questions.jsonl`, 170 questions (55 risk, 65 figures, 30 both, 20 neither), split 79 dev / 91 test by a
hash of the question text. Run `filing-analyst eval-router [--split dev|test] [--misses]`.

Where the questions come from:
- risk, both and neither questions: written by the assistant that also wrote the router, in everyday phrasings that include
  ones without the router's own words ("threats", "concerns", "flags");
- figure questions: 35 from fin-table-rag's hand-worded set and 30 sampled from its clean test, not written for this router.

| Router version | Dev (79) | Test (91) |
|---|---|---|
| Word lists as first written | 88.6% (70/79) | 89.0% (81/91) |
| After broadening on the dev misses | 100% (79/79), tuned | **97.8% (89/91), 95% range 92.3% to 99.4%** |

What was changed, all general (not one question at a time):
- everyday synonyms for "risk" (warn, concern, threat, exposure, flag, uncertainty, headwind, ...);
- verbs that ask what the filing says (mention, discuss, describe, say, ...), counted as a risk question when no figure word is present;
- change words (newly, reworded, revised, updated, ...), and "earn" as a figure word;
- company resolution falls back to a name word owned by one company only ("Disney" for Walt Disney Co).

Other test-half results (after tuning): company resolved 79/80, change-versus-topic mode 45/48, kinds of change 30/32, topic words 23/23.

## Caveats

- The same author wrote the router and most of these questions, so the vocabularies are correlated. The test half
  is held out from tuning, but it is not independent of the author's habits. Expect lower numbers on someone else's
  wording. A set of about 40 questions in the project owner's own words, written without looking at the word lists, is
  the fairer next test.
- The test half's first score was seen before tuning (89.0%); its misses were not read and no change was made from them.
- Route scoring says nothing about whether the answers are right. It only checks that a question is sent to the right place.
- 91 questions give a wide interval (about 92% to 99% at 98%).
