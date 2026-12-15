# SUB-Qperator

**SUB-Qperator automates a logistics desk's daily manual work, starting with order entry: customer mails in,
finished transport orders out, a person approving each one. One SubQ Savant request reads the desk's whole
mailbox, 5,049 mails and 1.76M tokens, with no chunks and no retrieval, and finds all 13 of the 13 notices that
only make sense when two mails weeks apart are read together (128k chunks of a smaller mailbox: 2 and 5). Every
order after that is a small read, about 33k tokens and $0.008 a mail.**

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

## What it can do

- **Takes mail from any setup:** Outlook or Gmail, IMAP, a forwarding webhook (CloudMailin, Mailgun, SendGrid,
  Postmark), a folder, or upload, drag and paste.
- **Sorts every mail first:** SubQ Snap says order, notice or neither in about 1.5 seconds; a doubtful mail is
  read, never dropped.
- **Reads the attachments:** PDFs, Word files and images go to Savant whole, spreadsheets as text. A value read
  from a file names the file and is marked on the PDF page.
- **Finds several orders in one mail:** a planning PDF with many loads becomes one order per load.
- **Remembers what the desk was told:** one Savant request over the whole mailbox writes down every notice, with
  the mail it came from, the day it starts and whether it was postponed or withdrawn; code applies the ones in
  force on the order's day.
- **Shows where every value came from:** this mail, the customer's past orders, a notice, or the desk's lists,
  with the words lit in the mail or the PDF.
- **Flags open orders a new notice changes**, with no model call.
- **Leaves the decision to a person:** edit, approve, or send back with a note to read again. Nothing is approved
  on its own.
- **Fits any desk:** the fields are defined in Settings or a YAML profile, and the answer schema and the form
  follow.
- **Sends the order out:** JSON, CSV, a TMS order XML, EDIFACT IFTMIN or your own template, to an outbox folder or
  a signed webhook.
- **Learns from approvals:** an approved order joins the history and every edit is kept as a correction.
- **Stays within SubQ's limits:** a token gate, a budget ledger at list price, and a cached mailbox prefix.
- **Runs with no key:** recorded answers in Docker or the static demo.

## Why it takes one request

A search needs a question, and a notice often answers a question no single mail asks. A warehouse writes in
September that its new hall in Hamburg is called Halle Nord, and in November, in German, that Halle Nord takes
only mega trailers from 7 December. A customer announces its new name in September and in November asks to bill
"Arvenne Steel" to its parent. A memo lists the Kestrel customers; weeks later another says when Kestrel goes
live. Read in 128k parts, each half means nothing on its own. Read whole, they fit together.

We tested exactly that. Every test was [pre-registered](bench/PREREGISTRATION.md) before its first call and
run from a frozen copy of the code, and every run is kept, the weak ones too ([results/notices.json](results/notices.json)).

**Notices that need two mails, weeks apart** (13 of them, planted in a mock desk's mailbox):

| How Savant reads the mailbox | Found |
|---|---|
| **The whole mailbox in one request: 5,049 mails, 1.76M tokens** | **13 of 13** |
| **The whole mailbox in one request: 3,825 mails, 1.34M tokens** | **10 and 11 of 13** (two runs) |
| The same 3,825 mails in 128k parts, then merged | 2 and 5 of 13 (two runs) |

Read in parts, each half of a pair looks like nothing: the parts see "Halle Nord" but not the earlier mail that
says what it is. Read whole, the two meet. On the larger mailbox the whole read found every pair, and its 14
extra rules all trace to look-alike mails that were already in the smaller one, none to the new mail.

Where a notice sits in a single mail, both ways work: the whole read found 12 of 14, and 128k parts up to 14 of
14 once their merge looks each name up. So the one large request earns its place exactly where the mails have to
be read together.

## What it does to the orders

Each order is a small read (about 33k tokens): the customer's past orders, plus the notices in force that day.
Only the notices differ between the rows below.

**The 30 test mails a notice touches** (92 orders):

| Each order is read with | Orders ready to approve as read | Notice fields right |
|---|---|---|
| **Notices from the whole mailbox** | **52 of 92** | **87.6%** |
| Notices from 128k parts | 46 of 92 | 85.4% |
| The mails a 128k search finds | 43 of 92 | 70.8% |
| Past orders only, no mail | 16 of 92 | 25.8% |

**All 80 test mails** (152 orders): with notices from the whole mailbox, **97 of 152 orders** (about 2 in 3) were
ready to approve with no typing, against 79 for a 128k search over the mailbox (McNemar p = 0.006), at **$0.008 a
mail** against $0.019. The search, with a long bundle of mail in every request, left 11 of the 152 orders out; the notices table is small.

- The habit stays intact: 94.8% of the fields the mail leaves out are right, against 93.0% with no mail at all.
- What a mail states is read right: 98.6% of stated values (all 89 stated weights, 21 of 21 unload times, 18 of
  18 equipment types). What remains for the person to check is what no mail says, such as a lane's usual weight.
- With 30 notice mails, the field-level gaps over the 128k parts (+2.2 points) and over search (+16.9) are still
  inside the noise; the order-level gap over search over all 80 mails is not.
- Building the notices from the whole mailbox takes about four minutes and $0.14; the next build reuses the cache.

Order entry on its own does not need a long context, and we measured that too: a keyed 128k read of the
customer's lanes fills 95.9% of the fields the mail leaves out. So SUB-Qperator reads the whole mailbox once, where
only a whole read works, and keeps each order small. How the notices work: [docs/notices.md](docs/notices.md);
the full report: [docs/report.md](docs/report.md).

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

```mermaid
flowchart TD
    subgraph BUILD["Once a day, and when a notice arrives"]
        MB[("The mailbox<br/>every mail ever received")] --> NB["SubQ Savant, one request<br/>whole mailbox + the desk's lists<br/>5,049 mails, 1.76M tokens"]
        NB --> CK["Code checks every notice<br/>its mail, its codes, its days"]
        CK --> RB[("Notices<br/>in force, scheduled, postponed, withdrawn")]
    end
    subgraph ORDER["Every order mail"]
        H[("The customer's past orders<br/>on the lane")] --> RD["SubQ Savant, small read<br/>about 33k tokens"]
        RD --> V["Typed and checked<br/>every value with its source"]
    end
    IN["Mail in<br/>Outlook, Gmail, IMAP, webhook, folder, upload"] --> P["One parser<br/>threads, attachments, duplicates"]
    P --> MB
    P --> S{"SubQ Snap<br/>order, notice or neither?"}
    S -- neither --> X["Set aside"]
    S -- notice --> NB
    S -- order --> RD
    RB -- "notices in force on the mail's day" --> RD
    V --> RV["A person reviews<br/>edit, approve or send back"]
    RB -. flags open orders it changes .-> RV
    RV --> OUT["JSON, CSV, TMS XML, EDIFACT<br/>outbox folder or webhook"]
    RV --> MEM[("Memory<br/>approved orders and corrections")]
    MEM --> H
```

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
`web`) shows the recorded readings only and never asks for one.

### Set it up for your desk

1. **Define your order's fields** under Settings › Fields: for each one a key, a label, its type (text, a reference, a date,
   a time, a number, a weight, a code from one of your lists, or a choice of values), whether it is mandatory, whether it comes
   from the mail, from the customer's habit or either, and one line on what it means. Or write them as YAML:
   [profiles/road-freight.yaml](profiles/road-freight.yaml) is a full example, 21 fields of a road-freight order,
   and Settings › Fields downloads yours. Savant's answer schema, the typed order and the review form all follow
   from this list.
2. **Add your data** under Settings › Data: your past orders and your lists (customers, sites, offices) as CSV or
   JSONL, or copied read-only from your own database ([docs/database.md](docs/database.md)).
3. **Connect your mail** under Settings › Connectors: Outlook, Gmail, IMAP, a forwarding webhook or a folder
   ([docs/connect-mail.md](docs/connect-mail.md)).
4. **Read a mail:** drop or paste one under New order, check the order, and download it as JSON, CSV, TMS XML or
   EDIFACT, or send it to an outbox folder or a webhook (Settings › Connectors).

The notices test, from the desk to the numbers:

```
uv run python -m bench.linked                                     # desk v2x: v2r plus the linked mails
uv run python -m bench.rulebook --data data/desk-v2x --method whole
uv run python -m bench.rulebook --data data/desk-v2x --method chunked
uv run python -m bench.run --arm keyed_rules_whole --split test --data data/desk-v2r --rulebook <rulebook.json>
uv run python -m bench.score --compare <run A> <run B> --data data/desk-v2r
```

## Honest limits

- **Mock data.** The desks and mails are written to look like a freight desk's; no client data is in this
  repository. The two-mail notices were planted to test where a whole read should matter, and every test was
  registered before its first call.
- **Answers vary from run to run.** The whole read found 10, 11 and, on the larger mailbox, 13 of the 13 two-mail
  notices, and 8 to 12 of the 14 in one mail. Now and then a build comes back with no notice that passes the
  checks, with either method; each time it was asked again, it answered in full. The app asks again on its own,
  and an empty build never replaces the notices in use.
- **The 128k rival is ours, built as well as we could.** Its first merge had a bug of our own, reported as it
  ran. Once fixed, and with each name looked up on its own, it found all 14 notices that sit in one mail: there
  the two ways tie, and the whole read earns its place on the notices that need two mails.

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
