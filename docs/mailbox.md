# The mailbox test

One order needs little: its mail and about thirty of the customer's past orders. A 128k model with a good
search does that as well as Savant reading the whole desk; we measured it (see the README). So where does a
desk need one large request?

In what it was told besides the orders. A warehouse writes that from 1 December its new docks take mega trailers
only. A customer's accounts team asks for invoices to its holding. A product gets a new name. The desk's own
manager moves the United Kingdom customers to the Gent branch. Those mails come from whoever runs the site or the
account, weeks before the order, among thousands of others, and the order mail never mentions them. A clerk who
read them keys the next order differently.

## The data: desk v2n

`uv run python -m bench.notices` builds `data/desk-v2n` from desk v2 (same tables, same 80 test mails), and adds
`mailbox/mailbox.jsonl`: 6,066 mails from 1 September to 3 December 2026, about 1.5M of Savant's tokens. It holds:

- **14 mails that matter** (13 notices and one postponement), written as their senders would write them, in Dutch, English, German, French or
  Italian, naming a site by its name and address or a customer by its name, never by a code:
  - three docks that take mega trailers only from a day (one of them from 14 December, after some test orders);
  - two memos moving a country's customers to another branch (the United Kingdom from 1 December, the
    Netherlands from 7 December, Spain from 1 February 2027);
  - two invoice addresses (one from 14 December), two renamed products, and one memo naming two new key accounts;
  - a dock rule announced in October and postponed in a second mail in November;
  - a dock rule and an invoice address that start in January 2027.
- **52 look-alike notices** about sites and customers no test order touches: other docks, Christmas closures,
  other invoicing addresses.
- **About 6,000 routine mails** made from the desk's own recent orders: PODs, delays, waiting-time questions,
  quotes, slot confirmations, invoices, holiday hours. Each carries a signature, most a legal footer, and almost
  half quote an earlier mail, as real mail does. They name the same customers and sites as the notices.

The test truth changes where a notice in force on the order's day changes a field: **66 fields** on the 80 test
mails. **26 more fields** a notice concerns stay as they were (the postponed rule, the rules that start later,
the orders before 14 December): reading the notice and changing them anyway is wrong. These 92 are the notice
fields. A field the order mail itself states is never changed: the mail beats a notice.

## The two arms

Both arms read each test mail after the same first reading (version 8, the mail alone), list the same 150 sites
and the same keyed past orders (about 15,000 characters, near 95 orders), and differ only in the mail they hold:

| Arm | Mailbox | Request |
|---|---|---|
| `keyed_search` | the mails a BM25 search ranks highest for the order mail and its keys' names, streets and cities, about 100 of 6,066 | about 120k tokens, a 128k model's window |
| `keyed_mailbox` | all 6,066 mails | about 1.5M tokens, one request |

The search is a fair one: it is given the customer's and the sites' names, streets and cities, so a notice
that names them ranks high. What it cannot do is know that a memo about "customers based in the United Kingdom"
concerns a mail from Birmingham, or that a November mail postpones an October one.

## How it is scored

The primary measure is accuracy on the notice fields, `keyed_mailbox` minus `keyed_search`, with a paired
bootstrap interval over mails. The guard: accuracy on the fields the mail leaves out may not drop by more than one
point. The test was designed after every earlier test result had been read, on the same 80 test mails, and it is
reported as an exploratory test of one claim, never as accuracy in general. The design and every change to it are
in [the pre-registration](../bench/PREREGISTRATION.md), each written before the call it governs.

## Result: a tie

`keyed_search` read all 80 test mails; `keyed_mailbox` read the 30 that carry notice fields and 16 others (cut for
time, recorded before the cut). On the 46 mails both read:

| Measure | 128k + mail search | Whole mailbox, 1.5M tokens |
|---|---|---|
| Notice fields right, on the 45 mails both answered | 82 of 83 | 80 of 83 (86 of 89 with test-035) |
| Notice fields, difference (paired bootstrap, 46 mails) | | +4.5 points [-5.7, +20.5] |
| Same, leaving out test-035 | | -2.4 points [-7.4, +0.0] |
| Habit fields, difference | | +6.0 points [-1.6, +19.2] |
| Orders ready as they are | 60 of 109 | 65 of 109 |

The search arm's one failure, test-035, is SubQ timing out nine times (2.8 hours), not a wrong answer; by the
pre-registered rule it counts. Either way the intervals hold zero: on this mailbox a word search found the notices
too. Reading the requests shows why: the routine mail came from a few templates, so the notices were the only mails
with unusual words, and the search put nearly every notice in every request (the United Kingdom memo and the
key-account memo in all 30). The next test, desk v2r (`docs/rulebook.md`), replaces that mail with mail a model wrote
in many voices and languages, a third of it news that changes no order.

## Reproduce

```
uv run python -m bench.notices
uv run python -m bench.run --arm keyed_search  --split test --data data/desk-v2n --keys-run v2-mail-test-csv-low-r1-p8
uv run python -m bench.run --arm keyed_mailbox --split test --data data/desk-v2n --keys-run v2-mail-test-csv-low-r1-p8 --workers 1
uv run python -m bench.score v2n-keyed_mailbox-test-csv-low-r1-p9 --data data/desk-v2n
uv run python -m bench.score --compare v2n-keyed_search-test-csv-low-r1-p9 v2n-keyed_mailbox-test-csv-low-r1-p9 --data data/desk-v2n
```

In the app, `sub-qperator import-mailbox <file.jsonl | folder of .eml>` imports a desk's earlier mail, and Settings ›
Advanced › Model › Reading › "Keyed search + whole mailbox" reads every order with it and every mail received since.
