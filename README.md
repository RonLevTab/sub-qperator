# ContextDesk

**Order entry that reads the whole desk.** Built on SubQ Savant.

A freight forwarder's order desk turns customer mails into transport orders. The mail says where and when.
About half of the order is not in it: the office, the department, the equipment, who pays, which of two
look-alike sites, the goods name the desk uses, the lane's usual weight. A clerk knows those by habit.

ContextDesk gives Savant the habit itself. Every order the desk keyed in the last year, about TBD orders and
TBD tokens, goes into one request, with the mail last. Savant fills the order, or every order when the mail
lists several loads. For each value it says where the value came from: a quote from the mail, or the past
orders it followed. Code checks every value. An operator reviews, edits and approves. The approved order goes
out as the TMS's file and becomes part of the desk the next mail is read with.

![Review screen](docs/screenshots/review.png)

## What we measured

TBD: headline from desk v2, the chart, the table of arms.

## How it uses Savant

- **One request per mail, the whole desk in it.** The request is ordered for the cache: instructions, then
  the field list, the directories and the full order history sorted by customer and date (the stable block,
  byte-identical across mails), then what moved since (orders approved in the app, operator corrections, and
  a pointer to the 250 past orders most like this mail), then the mail and its attachments.
- **Prompt caching.** `prompt_cache_key` is a hash of the stable block. From the second mail on, 99.98% of the
  1.12M-token prefix was cached: about 2 cents an order at list price. The cache cools after a quiet spell;
  the first mail after it pays the full read.
- **Structured output.** The answer is strict `json_schema` built from the operator's own field definitions:
  a list of orders, each field a small object (value, source, quote, past orders, note), inside the subset
  SubQ documents. Pydantic types each value right after.
- **Documents.** PDFs, Word files and images go to Savant inline as file parts. A text PDF, a scanned PDF, a
  Word table, an Excel sheet and a photo of an order each gave 5 of 5 fields right. SubQ reads no Excel, so
  sheets are converted to CSV text first.
- **SubQ Snap decides first whether a mail is an order at all.** One `choice` question on the Decisions API,
  about 0.2 to 1.5 seconds. On 116 mails it sent every one of the 56 orders on and set aside 59 of 60
  invoices, quotes, status questions, newsletters and out-of-office replies. Only the chance of an order
  counts, so a doubtful mail is read rather than dropped.
- **Within SubQ's limits.** A token gate keeps the input tokens in flight under 5M (cached tokens count too),
  and a budget guard keeps a ledger at list price.

## The app

- **Define the fields** in Settings or in a YAML profile: key, type (text, reference, code, enum, date, time,
  integer, weight, decimal), mandatory or not, and whether it comes from the mail or from habit. The answer
  schema, the typed order model and the form follow from it.
- **Connect the mail** of any setup: a forwarding rule to CloudMailin, Mailgun, SendGrid or Postmark (each
  provider's signature or token is checked), IMAP for Microsoft 365, Google Workspace or any host (password
  or OAuth2), a folder, or upload and paste. Every source becomes raw MIME for one parser.
- **Connect the data:** the order history and directories as CSV or JSONL tables.
- **Review:** the mail with each value's quote lit, the past orders a value followed, the customer's recent
  habit for the field, and the checks' flags. Edit, approve, or send it back with a note.
- **Outputs:** JSON, CSV, a generic TMS order XML, EDIFACT IFTMIN, or your own Jinja template, delivered to an
  outbox folder or a signed HTTP webhook, with an optional reply to the sender.
- **Memory:** an approved order joins the history and every edit is kept as a correction; both go after the
  cached block, so the next mail sees them at no cache cost.

## How it is built

```mermaid
flowchart LR
  W[Webhooks, IMAP, folder,<br/>upload, typed by hand] --> P[MIME parser]
  P --> T{Snap: an order?}
  T -- no --> X[Set aside]
  T -- yes --> E[One Savant request:<br/>whole desk + pointer + mail]
  E --> S[shape: typed values,<br/>sources, checks, flags]
  S --> V[Review and approve]
  V --> O[JSON, CSV, TMS XML,<br/>IFTMIN, your template]
  O --> D[Outbox, webhook, reply]
  V --> M[Desk memory:<br/>approved orders, corrections]
  M --> E
```

- **A pure core.** `contextdesk/engine` (prompt, schema, pointer, client, shape, checks, triage), `render`,
  `connectors`, the mail parser and the typed models use no web framework and no database. Reading a mail is
  one function: build the request, call Savant, shape the answer. `shape` is pure, so stored answers are
  checked and scored again for free.
- **One engine, four doors.** The API, the background worker, the command line and the benchmark all call the
  same engine. The benchmark imports the engine, never the app.
- **A layered app.** Routes are thin FastAPI adapters, services hold the rules with no HTTP and no SQL,
  repositories hold SQLite, and one map turns domain errors into status codes.
- **Typed end to end.** Pydantic models are the one source of truth: the answer schema, the API and the
  web app's TypeScript types are generated from them.
- Tests hold each of these rules, and a fingerprint of every request and every shaped answer proves a
  refactor changed neither.

## Where the whole desk matters

We asked the judges' question ourselves before building the benchmark. On a small first desk, where every
customer had about 90 past orders, a well-keyed retrieval that fits 128k tokens held everything Savant needed
and matched the whole desk (92.3% against 90.7% of habit fields, 40 mails). The whole desk wins where a real
desk differs from that: big customers whose history alone is larger than 128k, and mails that list several
loads over several lanes, or for several customers, so no single retrieval key fits them. Desk v2 is built
that way, and its test split was scored once, after the hypotheses were written down
([pre-registration](bench/PREREGISTRATION.md)).

## Run it

```
docker compose up            # http://localhost:8000; recorded Savant answers when .env has no key
cp .env.example .env         # add SUBQ_API_KEY to read your own mails live
```

The benchmark: `uv run python -m bench.generate --out data/desk-v2 --config v2 --verify`, then
`uv run python -m bench.run --arm full_focus --split test`, `bench.score`, `bench.report`.

## Honest limits

- The desks are synthetic, built to resemble a real one; no client data is in this repository.
- One model, one prompt; the arms differ only in the history they show.
- TBD.

## Credits

Built for SubQ's Contextmaxxing contest, from what we learned building Petaron. #BuiltWithSavant
