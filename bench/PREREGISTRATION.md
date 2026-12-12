# Pre-registration: does Savant need the whole desk?

Written before any test mail was sent to the model, and committed and tagged (`bench-v1-freeze`) before
the test runs. Choices made on the dev set are listed at the bottom with the reason. Nothing here changes
after the test results are seen; a change to a method afterwards is reported as a new, post-hoc version.

## Setup

- Model: `subq-savant-1.4`, one request per mail, the same instructions, schema and checks in every arm.
  Only the history Savant is shown differs.
- Desk: `data/desk-v1` (seed 7): ~120 customers, ~14,000 past orders over 18 months (~1.1M tokens as
  CSV), ~600 sites, plus 200 distractor customers for the scale arm.
- Test set: 120 mails (90 drawn in proportion to the desk's recent volume, 30 boosters carrying hard
  tags), one order per mail, never seen during development (25% of mail templates occur only in test).
- Arms: `mail` (no history), `window60`, `window180`, `bm25` and `keyed` (retrieval that fits a 128k
  model, about 800 rows), `oracle` (retrieval keyed on the true customer and lane), `full` (the whole
  desk), `full_dist` (the whole desk plus 200 other customers, ~2.3M tokens; 50 test mails).
- Unit of analysis: the mail. Intervals: paired bootstrap over mails, 2000 draws, seed 11; Wilson for
  per-mail rates; exact McNemar for orders ready.

## Hypotheses

- **H1 (primary).** Habit-field accuracy (fields the mail does not state, scored right when OK, NEAR or
  correctly empty) is higher for `full` than for `keyed`: the 95% interval of the paired difference
  lies above 0.
- **H2 (primary).** More orders are ready as they are (no edit on any field except the two times) for
  `full` than for `keyed`, by the same interval rule; McNemar's p reported beside it.
- **Guard G.** `full` makes no more wrong fills (WRONG plus SPURIOUS per 100 orders) than `keyed` by more
  than 2 at the interval's upper bound. If it does, the README says "fills more, errs more".
- **H3 (secondary).** On `old_lane` mails, `full` beats `window60` on habit accuracy (interval above 0).
- **H4 (secondary).** On `sender_not_customer` and `principal_unnamed` mails, `full` beats `keyed`.
- **H5 (secondary).** `full_dist` loses at most 3 points of habit accuracy against `full` on the same 50
  mails (interval lower bound above -3).

Every other split is exploratory and labelled so.

## Reported, whatever the outcome

Mandatory fields first (right / wrong / empty per field), habit and stated accuracy, orders ready /
1-2 edits / 3+ edits, wrong fills per 100, invented dates per 100, per challenge tag, the checks' flags,
latency p50 / p95, prompt / cached / output / reasoning tokens, cost per order at list price ($0.10 per M
input, $0.01 per M cached, $0.50 per M output; runs made while the API was free were not billed).

## README sentences, written before the results

- H1 holds: "On 120 held-out synthetic mails, Savant reading the whole desk (N orders, X tokens) filled
  the fields the mail leaves out right A% of the time, against B% for the best retrieval we fitted in
  128k tokens with the same model and prompt (+D points, 95% interval [lo, hi])."
- H1 fails: "A well-keyed retrieval under 128k matched the whole desk on this set (D points, [lo, hi])."
  Followed only by pre-registered slices (H3, H4) where they hold.
- If `oracle` is close to `full`: "Most of the gain is not having to know which customer and lane to look up."

## Choices made on the dev set (filled in before the freeze tag)

- History format: CSV unless grouped is at least 2 points better on dev habit accuracy (JSONL only if 5).
- Effort: low unless high is at least 2 points better on dev habit accuracy.
- Prompt version: the `PROMPT_VERSION` at the freeze tag.
