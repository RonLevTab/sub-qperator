# SUB-Qperator

**SUB-Qperator automates a logistics desk's daily manual work, starting with order entry: customer mails in,
finished transport orders out, a person approving each one. One SubQ Savant request reads the desk's whole
mailbox and writes down what the desk was told; every order after that is a small, cheap read.**

A freight forwarder's order desk turns customer mails into transport orders. The mail says where and when. The
rest the desk knows: by habit, from the customer's past orders, and from what it was told by mail. A site takes
only mega trailers from 1 December. A customer bills its parent company from January. A memo hands every
British customer to the Gent office. These **notices** come from anyone, in any language, weeks before the order
they change, and the order mail never mentions them.

SUB-Qperator keeps them. Once a day, and again when a notice arrives, Savant reads the desk's whole mailbox (3,800
mails, 1.3M tokens) and its directories in one request, and writes down every notice: the orders it covers, the
field, the new value, the day it starts, and whether a later mail postponed or withdrew it. Code checks each one
against its mail and the directories. Each order mail is then a small read, about 33k tokens: the customer's own
past orders and the notices in force on the mail's day. Every value says where it came from, in three plain
words: **this mail**, **past orders** (the customer's approved orders, with how many) or a **notice from an old
mail** (who sent it, and when), which links to the notice and its mail. A code looked up in the desk's lists says
which list: the customer list, the site list. A value read from an attachment names the file
(**Attachment · planning_50.pdf**), and the PDF viewer marks it on the page, on the order's own line when one plan
lists several loads.

![Review screen: every value with its source](docs/screenshots/review.png)

| Orders | Notices | A PDF plan, one order per line |
|---|---|---|
| ![Orders](docs/screenshots/orders.png) | ![Notices](docs/screenshots/notices.png) | ![Attachment](docs/screenshots/attachment.png) |

## Why it takes one request

A search needs a question, and a notice often answers a question no single mail asks. A warehouse writes in
September that its new hall in Hamburg is called Halle Nord, and in November, in German, that Halle Nord takes
only mega trailers from 7 December. A customer announces its new name in September and in November asks to bill
"Arvenne Steel" to its parent. A memo lists the Kestrel customers; weeks later another says when Kestrel goes
live. Read in 128k parts, each half means nothing on its own. Read whole, they fit together.

We tested exactly that. Every test was [pre-registered](bench/PREREGISTRATION.md) before its first call and
run from a frozen copy of the code, and every run is reported, ties and failures included
([results/notices.json](results/notices.json)).

| Savant reads | Notices that need two mails weeks apart | Notices in one mail |
|---|---|---|
| **The whole mailbox, one request** | **10 and 11 of 13** | 12 of 14 |
| 13 parts of 128k, then a merge | 2 and 5 of 13 | 13 and 9 of 14 |
| 13 parts, each name looked up on its own | | 14 and 14 of 14 |
| **A third more mail: 5,049 mails, 1.76M tokens, one request** | **13 of 13** | 12 of 14 |

The last row is one run on desk v2xx-130: the same 27 notices with 1,224 more routine mails written around them,
registered before the call ([bench/PREREGISTRATION.md](bench/PREREGISTRATION.md)); its 14 extra rules all come
from the look-alike mails of the smaller desk, none from the new mail.

Notices that sit in one mail are a tie: read in parts, a 128k model finds them as well, once its merge looks
each name up. Notices that need two mails are not. The parts see "Halle Nord" and "Arvenne Steel" but not the
earlier mail that says what they are, and that earlier mail, alone, changes nothing worth writing down.

## What it does to the orders

80 held-out test mails (152 orders), 30 of them touched by a notice (92 orders). Every arm keys the customer's
past orders the same way; only what it is told about notices differs.

| Each order is read with | Ready as they are, notice mails | Notice fields right | Ready as they are, all 80 mails | Cost per mail |
|---|---|---|---|---|
| **Notices from the whole mailbox** | **52 of 92** | **87.6%** | **97 of 152** | **0.8 ct** |
| Notices from 128k parts | 46 of 92 | 85.4% | | |
| Mails a search finds, 128k | 43 of 92 | 70.8% | 79 of 152 | 1.9 ct |
| No mail, past orders only | 16 of 92 | 25.8% | | |

- Over all 80 mails, notices from the whole mailbox left 97 orders ready against 79 for a 128k search over the
  mailbox (McNemar p = 0.006), at less than half the cost per mail. The search's long context of mail made it
  drop whole orders (11 of 152); the notices table is small.
- The notices cost the habit nothing: 94.8% of the fields the mail leaves out are right, against 93.0% with
  no mail at all.
- On the notice fields alone, the leads over the 128k parts (+2.2 points) and over search (+16.9) are within
  the noise of 30 mails.
- A full read of the mailbox costs about 14 ct and four minutes; the next one reuses the cached mailbox.
- What the mail states is read right: 98.6% of the values a mail gives (every one of 89 stated weights, 21 of 21
  stated unload times, 18 of 18 stated equipment types). What is left to check is what no mail gives: a lane's usual
  weight when the mail names none (84% of weights right in all), and the orders of the two notices the build missed.

Order entry alone does not need a long context, and we measured that too: on the same 80 mails a keyed 128k
read of the customer's lanes fills 95.9% of the fields the mail leaves out, the whole 2.1M-token desk in every
request 89.6%. So SUB-Qperator reads the whole mailbox once, where only a whole read works, and keeps each order
small. How the notices work: [docs/notices.md](docs/notices.md); the full report: [docs/report.md](docs/report.md).

## How it uses Savant

- **The notices: one request over the whole mailbox.** The mails oldest first, each with its id, then the
  field list and the directories, then the question. A strict `json_schema` answer: per notice the mail it came
  from, the words it rests on, the field, the orders it covers (sites, customers, customers' countries or all),
  the value it replaces, the new value, the day it starts and ends, and its state (in force, postponed,
  withdrawn). Code then checks every notice: the mail exists, its codes are in the directories, its value is
  one the field allows, its days read. A notice that fails stays on the Notices page, flagged, and reaches no
  order. Code, not the model, picks the notices in force on an order's day.
- **Prompt caching.** The mailbox only grows at the end, so a refresh reuses the cached prefix:
  `prompt_cache_key` hashes the stable block.
- **Each order: two small reads.** The mail alone first, to find the customer and lane; then the customer's
  past orders on that lane, fitted to 128k, and the notices in force, with the mail and its attachments.
  Structured output again: a list of orders, each field with its value, source (mail, past orders, directory or
  notice), the quote, the past orders it followed and a note. Pydantic types each value.
- **Documents.** PDFs, Word files and images go to Savant inline as file parts; Excel is converted to CSV text.
- **SubQ Snap decides first whether a mail is an order, a notice, or neither.** One `choice` question on the
  Decisions API, about 1.5 seconds. A notice refreshes the notices; a doubtful mail is read, never dropped.
- **Within SubQ's limits.** A token gate keeps the input tokens in flight under 5M, and a budget guard keeps a
  ledger at list price.

## The app

- **Notices:** what the desk was told, written down by AI, each with its mail and the words it rests on; in
  force, scheduled, postponed or withdrawn; a rebuild button. When a new build changes a field on an order still
  waiting for review, that order is flagged, with no model call.
- **Review:** the mail with each value's quote lit, the past orders a value followed, the notice that set it, and
  the checks' flags. Edit, approve, or send it back with a note. Values and notices are marked as written by AI.
- **Define the fields** in Settings or in a YAML profile: key, type, mandatory or not, and whether it comes from
  the mail or from habit. The answer schema, the typed order model and the form follow from it.
- **Connect the mail** of any setup, or none: **Connect Outlook** or **Connect Gmail**
  ([docs/connect-mail.md](docs/connect-mail.md)); a forwarding rule to CloudMailin, Mailgun, SendGrid or Postmark;
  IMAP; a folder; or upload, drag and paste.
- **Connect the data:** the order history and directories as CSV or JSONL tables, or copied read-only from the
  desk's own database ([docs/database.md](docs/database.md)).
- **Outputs:** JSON, CSV, a generic TMS order XML, EDIFACT IFTMIN, or your own template, to an outbox folder or
  a signed webhook.
- **Memory:** an approved order joins the history and every edit is kept as a correction.

## How it is built

![How SUB-Qperator reads a mail](docs/architecture.svg)

- **A pure core.** `sub_qperator/engine` (prompt, schema, notices, client, checks, triage) uses no web framework
  and no database. Shaping an answer is pure, so stored answers are checked and scored again for free.
- **One engine, four doors.** The API, the background worker, the command line and the benchmark all call the
  same engine.
- **A layered app.** Thin FastAPI routes, services with the rules, SQLite repositories. The app keeps each build
  of the notices and its notices, and each order records the build it was read with.
- **Typed end to end.** Pydantic models are the one source of truth for the answer schema, the API and the web
  app's TypeScript types.

## Run it

```
cp .env.example .env         # put your SubQ key in SUBQ_API_KEY
docker compose up            # http://localhost:8000; recorded Savant answers when .env has no key
```

Your key stays in `.env` on your machine: the static demo (`sub-qperator export-static`, then `npm run build:static` in
`web`) shows the recorded readings only and never asks for one. With the key set, drop or paste a mail under New
order, check the order, and download it as JSON, CSV, TMS XML or EDIFACT, or send it to an outbox folder or a
webhook (Settings › Connectors). Add your own tables under Settings › Data and connect your mailbox under
Settings › Connectors.

The notices test, from the desk to the numbers:

```
uv run python -m bench.linked                                     # desk v2x: v2r plus the linked mails
uv run python -m bench.rulebook --data data/desk-v2x --method whole
uv run python -m bench.rulebook --data data/desk-v2x --method chunked
uv run python -m bench.run --arm keyed_rules_whole --split test --data data/desk-v2r --rulebook <rulebook.json>
uv run python -m bench.score --compare <run A> <run B> --data data/desk-v2r
```

## Honest limits

- The desks and mails are mock data, written to look like a freight desk's; no client data is in this
  repository. The linked mails were written after we saw notices in one mail tie, to test where a whole read
  should matter; they were pre-registered before any call.
- One or two runs per build, and SubQ's answers vary between runs: the same whole read found 8 and 11 of the 14
  single notices on two runs, and three builds returned no notice that passed the checks until asked again.
- The chunked rival is ours. Its first merge had a bug of our own making, reported as it ran; with each name
  looked up on its own it beat the whole read on notices in one mail.

## Credits

SUB-Qperator is by Ron Lev Tabuchov: order entry for freight forwarders, where one Savant request reads the desk's
whole mailbox and writes down what the desk was told, so each order a customer mails in is filled from the
customer's habit and the notices in force, each value with its source, for a person to check and approve. MIT
licence.

SUB-Qperator is an independent entry to SubQ's Contextmaxxing contest, built on SubQ Savant through the SubQ API;
it is not made or endorsed by SubQ. It was called Qperator until 14 December 2026: the pre-registration
(`bench/PREREGISTRATION.md`) and the run records in `results/` keep the old name and paths as they were recorded.

The demo film uses call-center footage by Yan Krukau from Pexels (free licence) and the track "Tech House Vibes"
from Mixkit (free licence); neither the people filmed nor the musician endorse SUB-Qperator. Every company, person,
address and mail in the film and in this repository is made up.
