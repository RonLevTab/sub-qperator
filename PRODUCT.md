# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The primary user is an order-desk operator at a freight forwarder. Every day customers mail in transport orders
(pick-ups, loads, call-offs) in many languages and shapes; the operator turns each one into a TMS order: customer,
sites, dates, equipment, goods, office and the desk's own codes. Today that is typed by hand. In SUB-Qperator the
operator opens an order that arrives already filled, checks each value against where it came from, corrects what is
wrong, and approves it so it leaves for the TMS.

A second audience sees the product without using it daily: the judges of the SubQ Contextmaxxing contest, through a
film, screenshots, the README and a demo they can run. The UI is designed for the operator first; the judges should
see a real working tool.

## Product Purpose

SUB-Qperator automates a logistics desk's daily manual work, starting with order entry: customer mails in, finished
orders out, a person approving each one. Success is an order the operator can approve as read, with every value
traceable to its source.

## Positioning

Three things together, none of which a neighbouring tool can truthfully copy:

- Every value shows its source in plain words: this mail, past orders (the customer's approved orders, with how
  many), a list (customer list, site list), or a notice from an old mail (who sent it, and when).
- The rulebook: once a day, and when a notice arrives, one SubQ Savant request reads the desk's whole mailbox
  (3,804 mails, 1.34M tokens in the sample desk) and its lists, and writes down every notice in force: rules that
  change how orders are keyed, often spread over two mails weeks apart.
- Orders done for the operator: each order mail is then a small read (about 33k tokens) with the customer's past
  orders and the rules in force on the mail's day, and arrives filled; a person approves.

## Operating Context

- Main surfaces: Orders (the desk's queue with figures on top), the order review (the mail, its attachments and the
  customer's past orders beside the order form; each field with its source line; Approve), Notices (the rulebook:
  every notice with its scope, value, start day, state and the quote from its mail), Settings (Fields, Data,
  Connectors, Advanced).
- Outputs: JSON, CSV, a TMS order XML, EDIFACT IFTMIN, or a template, to an outbox folder or a webhook.
- Runs locally with Docker or uv; with no API key it replays recorded SubQ Savant readings. A static demo build
  (hash router, recorded data) is the public demo.
- The operator reads the screen for hours: dense tables, forms with 20+ fields, long mails.

## Capabilities and Constraints

- Stack: Vite + React + TypeScript, hand-written CSS with tokens (`web/src/styles/tokens.css`), no component
  library. Light and dark themes; the theme is stored under `qperator-theme`.
- Sources have fixed colour roles today: this mail blue, past orders purple, lists teal, a notice magenta.
- Field marks: required fields, flags (warn / info), an edited value with "Reset to Savant's value".
- The SubQ key is set in `.env`, never in a page.
- Tests: vitest + Testing Library (DOM tests), and the static demo must pass `qperator demo-check`.

## Brand Commitments

- Name: SUB-Qperator. Mark: three stacked bands (blue, purple, teal) in a rounded square.
- Built on SubQ Savant, named plainly; no other brand, no Petaron branding.
- Plain words in the UI: sources and states said the way a desk says them.

## Evidence on Hand

- A synthetic sample desk (`.example` domains, made-up companies and people): 13 mails, 40 orders, 27 notices,
  past orders and directories. All demo data is made up and must stay labelled as such.
- Measured results in `results/` and the README (pre-registered): two-mail notices 10 and 11 of 13 with the whole
  mailbox in one request; 97 of 152 orders ready as read; 0.8 ct per mail.
- No customers, testimonials or production deployments exist; none may be implied.

## Product Principles

- The operator's check comes first: every value can be traced to its source in one glance.
- Show the work, not a claim: the screen shows the mail, the past orders and the notice behind a value.
- Plain words over jargon; the desk's own vocabulary.
- Nothing leaves without a person's approval.

## Accessibility & Inclusion

Long sessions at a desk: readable type at default zoom, contrast at WCAG AA in both themes, full keyboard use of the
review (Approve on Ctrl+Enter), and identity never carried by colour alone (every source also has its words).
