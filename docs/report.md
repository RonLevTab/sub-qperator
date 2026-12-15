# SUB-Qperator: what it does, how well, how fast, what it costs

Measured from 12 to 14 December 2026 with SubQ Savant (`subq-savant-1.4`) and SubQ Snap (`subq-snap-1.3`) on
mock desks shaped like a freight forwarder's: 19,500 past orders from 300 customers (about 2.1M tokens), and a
mailbox of 3,800 mails over three months (about 1.3M tokens) on desks v2r and v2x. Every test was
[pre-registered](../bench/PREREGISTRATION.md) before its first call and run from a frozen copy of the code.

## In short

- **One request reads the desk's whole mailbox and writes down its notices:** what the desk was told about
  sites, customers, products and offices, from which day, and whether a later mail postponed or withdrew it.
  Code checks each notice and picks the ones in force on an order's day. About $0.14 and four minutes for a
  full read; a refresh reuses the cached mailbox.
- **That one request is needed when notices depend on each other.** On notices that need two mails weeks apart
  (a site named by a nickname another mail gave it, a customer under its new name, a start day set by an earlier
  mail), the whole read wrote 10 and 11 of 13 right; the same mailbox read in 128k parts and merged, 2 and 5.
- **On notices that sit in one mail, a 128k reader in parts does as well** (13 and 9 of 14, and 14 and 14 when
  its merge looks each name up, against 12 for the whole read). We report that tie.
- **Each order is then a small read:** the mail alone to find the customer and lane, then that lane's past
  orders and the notices in force, about 33k tokens. On 80 test mails it left 97 of 152 orders ready against
  79 for a 128k search over the mailbox (p = 0.006), at $0.008 a mail against $0.019.
- **Order entry alone does not need a long context.** A keyed 128k read of the customer's lanes filled 95.9% of
  the fields a mail leaves out; the whole 2.1M-token desk in every request 89.6%.

## What it does

- **Mail from any setup:** Connect Outlook or Gmail, a forwarding rule to CloudMailin, Mailgun, SendGrid or
  Postmark, IMAP, a watched folder, upload, paste, or an order typed by hand. Every source becomes raw MIME for
  one parser.
- **Triage first:** SubQ Snap says whether a mail is an order, a notice or neither, in about 1.5 s. A notice
  refreshes the notices; a doubtful mail is read, never dropped.
- **Notices:** a page of what the desk was told, each with its mail and the words it rests on, its state and its
  days. When a new build changes a field on an order waiting for review, that order is flagged, with no model
  call.
- **Your fields:** the operator defines the order (key, type, mandatory, from the mail or from habit); the
  answer schema, the typed model, the form and the checks follow.
- **Review:** the mail with each quote lit, PDFs drawn page by page, the past orders a value followed and the
  notice that set it. Values and notices are marked as written by AI. Edit, approve, or send back with a note.
- **Out:** JSON, CSV, a generic TMS order XML, EDIFACT IFTMIN or your own template, to an outbox or a webhook.

## The notices tests

### Finding the notices

Desk v2r's mailbox holds 14 notices the test orders depend on, among them traps: a restriction postponed by a
later mail, two that start only in 2027, a memo whose Spanish half starts two months after its British half,
and look-alike notices about sites no test order touches. Desk v2x adds 21 mails in 10 chains making 13 more
notices, each needing two mails that fall in different 128k parts ([`bench/linked.py`](../bench/linked.py)).

| Build | Notices in one mail (14) | Notices that need two mails (13) | Calls | Time |
|---|---|---|---|---|
| Whole read, low effort | 12 (v2r); 8 and 11 (v2x) | 10 and 11 | 1 | about 4 min |
| 128k parts, then a merge | 13 and 9 (v2r); 4 and 11 (v2x) | 2 and 5 | 14 | 20 to 25 min |
| 128k parts, each name looked up on its own | 14 and 14 | not run | 14 | |

- **Why the parts miss the linked notices.** Each part is read on its own. The part with "From 7 December Halle
  Nord takes only mega trailers" writes a notice for a site called Halle Nord, which no directory knows; the part
  with "our second warehouse, Rheinuferstraße 108, is called Halle Nord" writes nothing, since that mail alone
  changes nothing. The merge gets one half. The whole read sees both.
- **What the whole read misses.** On both runs, the two notices whose start day was set by an earlier mail
  ("once the new building is open"); on one run, an Italian customer's renamed invoice party.
- **Extras.** The whole read wrote every look-alike notice too, as notices about sites no test order touches,
  with their right values; it invented none. The parts also wrote changes of postal address as invoice notices
  that change no code.
- **Collapses.** Three builds returned no notice that passed the checks, until asked again as registered: a whole read, the
  high-effort whole read, and a merge. SubQ's answers vary from run to run. The high-effort read, asked again,
  was refused after 28 minutes by SubQ's limit of 5M input tokens in flight, shared by the account, and not asked a
  third time; so there is no high-effort result.

### Reading the orders

80 test mails (152 orders), 30 of them touched by a notice (92 orders). Every arm keys the customer's past
orders the same way; only the notice evidence differs. 95% intervals from a paired bootstrap over mails.

| Each order is read with | Notice fields | Habit fields | Ready (30 mails) | Ready (80 mails) | Orders left out | Tokens a mail | Cost a mail |
|---|---|---|---|---|---|---|---|
| Notices from the whole mailbox | 87.6% | 94.8% | 52 of 92 | 97 of 152 | 1 of 152 | 33k | $0.0081 |
| Notices from 128k parts | 85.4% | 88.2% | 46 of 92 | | 4 of 92 | 42k | $0.0100 |
| Mails a 128k search finds | 70.8% | 77.0% | 43 of 92 | 79 of 152 | 11 of 152 | 145k | $0.0185 |
| No mail, past orders only | 25.8% | 93.0% | 16 of 92 | | 0 | 34k | $0.0088 |

- **The pre-registered measure, notice fields:** whole read minus parts +2.2 points [-11.4, +18.4], minus
  search +16.9 [-2.2, +41.0]: no difference beyond the noise of 30 mails.
- **Orders ready on all 80 mails:** 97 against 79 for the search, McNemar p = 0.006; habit fields +13.4
  [+2.9, +25.3]. Much of the gap is orders the search left out: a long context of mail made it skip loads.
- **What the mail states is read right** on all 80 mails: 98.6% of stated values, every one of 89 stated
  weights, 21 of 21 stated unload times, 18 of 18 stated equipment types. The misses are values no mail gives: a
  lane's usual weight when the mail names none (all 23 wrong or missing weights, mostly close, such as
  17,430 for the desk's 17,600), habit clocks, and 10 orders under the two notices the build missed.
- **The guard holds:** the notices cost the habit nothing (94.8% against 93.0% with no mail, +1.9 [+0.7, +3.0]).
- **Wrong fills per 100 orders:** 51.3 for whole-read notices against 42.8 for the search, which made fewer
  fills because it left orders out.

## Order entry without notices (desk v2, 12 and 13 December)

| Savant sees | Tokens a mail | Fields the mail leaves out | Orders ready | Wrong fills per 100 orders | Cost a mail |
|---|---|---|---|---|---|
| Keyed search, 128k, version 6 | 99k | 95.9% | 99 of 152 | 48.0 | $0.0114 |
| The whole desk + pointer, version 6 | 2.30M | 89.6% | 86 of 152 | 52.6 | $0.0356 |
| Keyed search, 128k, version 5 (pre-registered) | 92k | 92.3% | 68 of 152 | 72.4 | $0.0149 |
| The whole desk + pointer, version 5 (pre-registered) | 2.09M | 88.9% | 66 of 152 | 73.7 | $0.0277 |
| Keyword search (BM25), 128k | 95k | 88.5% | 64 of 152 | 78.3 | $0.0108 |
| The mail only | 58k | 25.0% | 0 of 152 | 107.9 | $0.0052 |

The pre-registered hypotheses that the whole desk beats keyed search all failed (fields the mail leaves out
-3.4 points [-11.0, +1.7]; [results/hypotheses.json](../results/hypotheses.json)). Version 6, made after
reading the test (customer codes in the answer schema, a load count before the orders, the desk's own goods
name), raised both, and keyed search stayed ahead. The desk's habits are per customer and lane, so the mail's
own customer and lanes are the right keys for a short read.

## What changed (desk v2)

One request per watched field read the whole year of orders and listed where the desk's habits changed. Against
the 119 changes the generator planted: the whole year found 23 at 100% precision; the same history in 128k
pieces found 81 at 77%; keyword search 7. The pieces won, and the app keeps the page as a tool, not as the case
for a long context.

## Latency and cost

At SubQ's list price ($0.10 per M input, $0.01 per M cached, $0.50 per M output). The runs were made while the
API was free, except two retries after 09:00 on 14 December.

- **A full read of the mailbox:** 1.34M tokens, about 4 minutes, about $0.14 cold; asked again with the mailbox
  cached, under $0.03.
- **An order, read with notices:** two calls (the mail alone, then the read), p50 145 s on 14 December, when SubQ
  was slow for every account; $0.0081 a mail.
- **Snap triage:** about 1.5 s.

## What we learned about Savant

- **A whole read of 1.3M tokens writes a careful list,** but it varies: the same read wrote 8 and 11 of the same
  14 notices on two runs, and once collapsed to one notice citing a mail that does not exist. Ask again when
  a build returns nothing, and check every notice against its mail.
- **It rewords and translates quotes and names mails in its own words** unless each mail carries an id to cite;
  the checks find the mail by its id, or by its words.
- **The cache works at 2M tokens:** 98.9% of each whole-desk prompt was cached over 80 mails.
- **About one call in 30 hangs** and answers when asked again; our client times out at 20 minutes. On the night of
  13 to 14 December single order reads took 20 to 30 minutes for hours.
- **Strict JSON schema holds** with 21 fields of five properties, enums of 305 codes and lists of orders.

## Limits

- The desks and mails are mock data written by us; no client data is in this repository. The linked mails
  were written after the single-mail notices tied, to test where a whole read should matter, and
  pre-registered before any call.
- One or two runs per build and one per order arm, so the intervals are wide.
- The chunked rival is ours, and its merge had a bug of our own making at first; it is reported as it ran.

## Reproduce

```
uv run python -m bench.linked                                     # desk v2x from desk v2r
uv run python -m bench.rulebook --data data/desk-v2x --method whole --effort low --score
uv run python -m bench.rulebook --data data/desk-v2x --method chunked --effort low
uv run python -m bench.run --arm keyed_rules_whole --split test --data data/desk-v2r --rulebook <rulebook.json>
uv run python -m bench.score --compare <run A> <run B> --data data/desk-v2r
```
