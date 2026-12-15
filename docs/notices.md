# Notices: what the desk was told, read from the whole mailbox

An order desk keys most fields from habit: what this customer's past orders show. Some changes never show in past
orders yet: a site that takes mega trailers only from 1 December, a customer that moves its invoices to a new
address from the 14th, a manager's memo that hands every British customer to the Gent office. They arrive by mail,
from anyone, in any language, weeks before the order they change, and the order mail never mentions them.

SUB-Qperator keeps them as **notices**. Savant reads the desk's whole mailbox in one request and writes down each notice
that changes how orders are keyed: the orders it covers (sites, customers, customers' countries, or every order),
the field, the value it replaces, the new value, the days it holds, and whether a later mail postponed or withdrew
it. Code checks each one: the mail it cites exists, its codes are in the directories, its value is one the field
allows, its days read. Each order is then a small read: the mail, the customer's keyed past orders (the habit), and
the checked notices in force on the mail's day. A value set by a notice says so and links to it.

## Why one read of the whole mailbox

A search needs a question. Reading one order, it can look for the customer's name or the sites; it cannot know that
a memo about "customers based in the United Kingdom" concerns this one, that a later mail postponed the rule it
found, or that a notice in Dutch about "onze nieuwe docks" is the site the order loads at. Writing the notices down
has no question at all: every change anywhere in the mail, and how later mail changed it. That is the read that
needs the whole mailbox at once.

## How it is measured

Desk v2r's mailbox (3,804 mails, 1.34M tokens, written in six languages by `bench/realmail.py`) hides 14 notices
the test orders depend on, with traps: a restriction a later mail postponed, two that start in 2027, a memo whose
two halves start two months apart, and look-alikes about sites no test order touches. Desk v2x adds 21 mails in 10
chains making 13 notices that each need two mails weeks apart (`bench/linked.py`). Every test was pre-registered
before its first call ([PREREGISTRATION.md](../bench/PREREGISTRATION.md)).

- **Notices that need two mails:** the whole read wrote 10 and 11 of 13 right on two runs; the same mailbox read in
  13 parts of 128k and merged, 2 and 5.
- **Notices in one mail:** a tie. The whole read 12 of 14; the parts 13 and 9, and 14 and 14 when the merge looks
  each name up on its own.
- **Orders read with them:** on the 30 test mails a notice touches, 52 of 92 orders ready with notices from the
  whole mailbox, 46 with notices from the parts, 43 with a 128k mail search, 16 with no mail. On all 80 test mails,
  97 of 152 against 79 for the search (p = 0.006), at $0.008 a mail against $0.019.

Every build, ties and failures included, is in [results/notices.json](../results/notices.json); the full write-up
is in [report.md](report.md).

## Where it lives

- `sub_qperator/engine/rulebook.py`: the request, the strict schema, the checks, the notices in force on a day, the
  chunked rival.
- `sub_qperator/app/services/rulebook.py`: kept builds, a rebuild when triage sees a notice (at most every 15 minutes)
  and daily, and an alert on each order waiting for review that a new notice would change.
- `bench/rulebook.py`, `bench/realmail.py`, `bench/run.py`: the test.
