# Commit map

On 14 December 2026, before the repo went public, the commit messages were rewritten to drop the tool lines
at their end (`Co-Authored-By`, `Claude-Session`). Contents, authors and dates are unchanged; the hashes changed.
`bench/PREREGISTRATION.md` and the run records cite commits by their old hashes. This is the map, oldest first.

| Old | New | Date (CET) | Commit |
|---|---|---|---|
| f1692b8 | c963154 | 2026-12-12 11:58 | Typed data model, profile, engine and benchmark runner on SubQ Savant |
| bd28b00 | 411bc2f | 2026-12-12 11:58 | Keep LF line endings in the repo |
| fe1c32d | 1e81553 | 2026-12-12 12:06 | Core tests, fixes they found, documents and pre-registration |
| b25a663 | 75cec73 | 2026-12-12 12:07 | Triage on SubQ Snap: is a mail an order? |
| a41d19d | ac30280 | 2026-12-12 12:28 | Output renderers, triage eval and the bench report |
| 8a78189 | 8fec998 | 2026-12-12 12:28 | Drop an unused noqa |
| c006a1b | 6d57a15 | 2026-12-12 12:29 | Docker image and compose; two principles in the prompt |
| 19c6abd | bdc9541 | 2026-12-12 12:36 | Email connectors for any mail setup |
| 5facc4c | f590403 | 2026-12-12 12:38 | Retrieval arms fill a 128k window; the history heading says which orders |
| 5ba0d49 | 3b18a56 | 2026-12-12 12:47 | Web app: queue, review with sources, settings and results |
| f5109a4 | 404eaef | 2026-12-12 12:54 | App backend in layers: routes, services, repositories |
| 6e5df35 | cfe8145 | 2026-12-12 12:56 | The synthetic desk and the dev mails (seed 7) |
| 0aac811 | 3de585d | 2026-12-12 13:10 | Desk generator, test split, distractors and calibration |
| 4fd164f | 249118f | 2026-12-12 13:24 | Fix the BM25 arm: an attribute shadowed the method |
| 6650ce3 | 1234a10 | 2026-12-12 14:30 | A pointer after the whole desk: the past orders most like the mail |
| 26e049b | 9ba0e92 | 2026-12-12 14:37 | Several orders per mail: one answer holds a list of orders |
| 91be3b4 | 111f93e | 2026-12-12 14:37 | Pre-register desk v2's hypotheses; desk v1 becomes the pilot |
| 8238d95 | 0f5f03a | 2026-12-12 14:45 | App: several orders per mail, the pointer rows, both run shapes |
| e863cf6 | 5ce0505 | 2026-12-12 14:46 | A mail's cost is shared over its orders in the list |
| ba2da71 | cdbc619 | 2026-12-12 14:48 | Web: several orders per mail |
| a782845 | 364a1e1 | 2026-12-12 15:03 | Connector labels keep acronyms upper case (SSL, URL, STARTTLS) |
| e94c992 | f5959dd | 2026-12-12 15:19 | Run ids name the desk; a script for headless screenshots |
| caaf80c | 0669b81 | 2026-12-12 15:21 | Desk v2: a year of a real-sized, lopsided desk and multi-load mails |
| f313fb3 | 40a25e2 | 2026-12-12 15:27 | Ask again once when Savant answers with an empty list of orders |
| e8da26c | c941b01 | 2026-12-12 15:45 | Report on the product method: paired intervals, challenge tags, desk v2 names |
| 236cbf8 | 06bcdeb | 2026-12-12 15:46 | Ask again when an answer is cut off or unreadable, not only when empty |
| b786cd9 | 299a7e8 | 2026-12-12 15:49 | Tests: asking again, the report and run names |
| 9d10183 | 1debc5b | 2026-12-12 17:11 | The pointer names the sender and lists its newest orders first |
| 5dbb42c | e805636 | 2026-12-12 17:16 | Orders by hand: a document on its own, or fields typed into a blank form |
| 4d25fb1 | 6cd4848 | 2026-12-12 17:17 | Pre-registration: the method rule applied, and the pointer amendment (dev only) |
| 670e71a | f2ffb46 | 2026-12-12 17:20 | The prompt holds principles; each field's form and meaning say what it holds |
| fb10619 | 6c4df3c | 2026-12-12 17:20 | Pre-registration: the amendment names prompt version 4 |
| ba57809 | 27ab204 | 2026-12-12 17:34 | A fingerprint of every request and every shaped answer, to prove refactors change neither |
| 65253f6 | f7f783c | 2026-12-12 17:45 | CI, a test that holds the layer rules, and the README's architecture |
| 4868895 | 85e0021 | 2026-12-12 18:07 | Webhooks: one module per job instead of one file of 842 lines |
| 8e56dc6 | 88c29e7 | 2026-12-12 18:15 | Web: Chrome-style tabs, orders typed or uploaded by hand, and an API contract |
| 4cd8a00 | 3d76fb1 | 2026-12-12 18:26 | Generator: bench/desk builds the world, bench/gen writes the mails |
| 03e3f72 | 7de6ff3 | 2026-12-12 18:26 | Webhooks: a display name with an umlaut and a comma arrives as one sender |
| f70a6af | 1299580 | 2026-12-12 18:36 | One read pipeline for the app and the benchmark; checks, field types and the pointer in one place each |
| b38c279 | efbd7c9 | 2026-12-12 18:41 | Webhooks: a lone surrogate in a payload becomes U+FFFD instead of a 500 |
| 80360a0 | f196177 | 2026-12-12 18:43 | Output cap 40,000 tokens for every reading, as amended before any test call |
| 313e0bd | c10e1ba | 2026-12-12 18:44 | Demo on desk v2; the static export carries the profile YAML |
| 11e963b | fc156f9 | 2026-12-12 20:06 | Web: nothing overlaps or crosses a border at any width, and a script that checks it |
| c8dca6c | dda4c10 | 2026-12-12 20:06 | Scorer: latency split into cold reads and warm first tries, and how many calls were retried |
| 4b5b9fc | fbdb014 | 2026-12-12 20:35 | Version 5: the history lists each customer's newest orders first, in every arm |
| bde9828 | dbfc4dc | 2026-12-12 20:38 | Tests: the history and the pointer list each customer's newest orders first |
| c5473df | 03821b4 | 2026-12-12 21:28 | Checks: a quote Savant read from a PDF is noted, not flagged as missing |
| 14112d7 | 6e75f24 | 2026-12-12 21:28 | Demo: real recorded Savant readings of eleven desk-v2 mails and three non-orders |
| 7baec18 | 8bdf94c | 2026-12-12 21:31 | Tests: the quote note for unread files, the replay model's name, crowded load tabs |
| 8f40a35 | 4d7156b | 2026-12-12 21:31 | Pre-registration: version 5 passed its rule on dev, so the test uses it |
| e533677 | 968fc8e | 2026-12-12 21:31 | Pre-registration: the rule was applied at 21:30, as the tag records |
| 61b36c4 | 7e68c87 | 2026-12-12 22:08 | Docs: a diagram of the system, from mail in to the order out and back into the desk |
| ed9b19d | b900c5c | 2026-12-13 00:15 | Version 6, post-hoc: listed customer codes, a load count, the desk's goods name |
| e74b342 | 18849f8 | 2026-12-13 00:18 | Tests for version 6; an empty directory code is not listed |
| 52d685c | fec9167 | 2026-12-13 01:38 | What changed: one request over the whole desk lists where its habits changed |
| 5b55e90 | 1c60345 | 2026-12-13 01:41 | What changed: a piece is split until its request fits 128k; tests; the Results page shows it |
| 2ca05d6 | 3d67430 | 2026-12-13 01:58 | What changed: an oversize piece splits at a customer boundary; bench and app tests |
| d24038b | a114d8f | 2026-12-13 01:59 | MIT licence |
| a7f7b66 | f2e1359 | 2026-12-13 02:01 | What changed: a page test |
| d173723 | 07805df | 2026-12-13 02:09 | Results: a What changed tile in the headline; brag output ignored |
| e02ac18 | 661c530 | 2026-12-13 02:12 | Results: one prompt version per comparison; a later version of the method is a post-hoc row |
| 950d414 | 63df25e | 2026-12-13 10:16 | Version 7, post-hoc: the goods name follows the customer's own lane, newest name first |
| b12c525 | b5ebf36 | 2026-12-13 10:34 | Snap as a second opinion on Savant's codes; every scored run in the repo |
| 930842d | 724580e | 2026-12-13 10:36 | Version 6 on the test, the Snap check, and a page of every iteration |
| cd7d73e | 5440c67 | 2026-12-13 11:28 | What changed, scored: the whole desk finds 23 of 119 planted changes, 128k pieces 81, search 7 |
| f7a5cb2 | 8079802 | 2026-12-13 11:48 | What changed, narrowed: the whole history each time, the question about a quarter of the customers |
| 746e06e | ff6cacf | 2026-12-13 11:49 | Pre-registration: version 6 for the keyed arm, and the groups arm of What changed, recorded as post-hoc and exploratory |
| 9c9b320 | dacc35e | 2026-12-13 11:49 | Pre-registration: the two notes were written at 11:49, not 12:40 |
| 98d20ca | 6e8d711 | 2026-12-13 12:03 | What changed, rows: every 4th customer over the whole desk, one row each, the evidence before the verdict |
| 3586aed | 2122432 | 2026-12-13 12:07 | The client can stream: a quiet gap is a stall, an answer turning into blank space is cut off |
| 1084a75 | 2de945e | 2026-12-13 12:09 | The code checks tested with planted defects: 10,051 of 10,082 caught, a plausible habit never |
| da9c22d | 0187bda | 2026-12-13 12:12 | contextdesk demo-check: the demo's recorded answers read again with no key, ending DEMO OK |
| ded64d0 | f411568 | 2026-12-13 12:13 | The review line says it was one request and how many past orders it read |
| 25590a3 | a764f8c | 2026-12-13 12:23 | The web package says its licence too: MIT |
| bdfd48d | a18bdff | 2026-12-13 12:23 | Tests for streaming, the rows arm, planted defects, the Snap check, the iterations page and demo-check |
| 8f0b6a7 | a8a3ba3 | 2026-12-13 12:35 | Pre-registration: version 7 on all 80 test mails (post-hoc); the rows arm and the ends pilot, both stopped |
| 4624686 | dee8631 | 2026-12-13 12:38 | The desk's history from its own database: one read-only query per table, copied by sync-tables |
| 898e7f6 | a9e86db | 2026-12-13 13:51 | Keyed search with version 6's fixes on the 80 test mails (post-hoc): 95.9% of the fields the mail leaves out, 99 of 152 orders ready |
| 0407d4e | 3d7bb8a | 2026-12-13 14:00 | Version 8 (post-hoc): an answer that counts 0 loads is asked again; full_keyed, the whole desk with keyed search's rows as its pointer |
| 4174ee7 | a0823dc | 2026-12-13 14:02 | Tests for version 8: a count of 0 loads is asked again once; full_keyed's pointer, prefix and labels (by an Opus subagent) |
| 38cae06 | f2b5e20 | 2026-12-13 14:20 | What changed: a check arm, the 128k pieces' finds checked field by field by the whole history (exploratory) |
| 1fca357 | 90f31de | 2026-12-13 14:28 | Rename ContextDesk to Qperator: the package, the command, QPERATOR_* settings, the web app, Docker and docs |
| 0c4dc4d | 1b61027 | 2026-12-13 14:37 | Connect Outlook and Connect Gmail: one sign-in, then the inbox over IMAP; Sync now for a table with a database |
| dde65e3 | 469f3b5 | 2026-12-13 16:06 | The app reads the way the benchmark measures: keyed search in the engine, and a reading method setting |
| 8c35fc2 | c10be01 | 2026-12-13 16:59 | Version 7 on the 80 test mails (post-hoc): goods 149 of 152, 92.7% of the fields the mail leaves out; keyed search with version 6 still better (-3.1 [-5.6, -1.2]) |
| a6c690b | d1e4feb | 2026-12-13 17:07 | A keys-only first question, measured on the 30 dev mails (exploratory): as accurate, 17 s faster at the median; not adopted |
| fe61136 | 4019cb0 | 2026-12-13 17:15 | Version 8 on the 80 test mails (post-hoc): keyed search 95.3% (as version 6), BM25 92.6% |
| 3582a2a | 3f134c3 | 2026-12-13 20:19 | The mailbox test: does one order need the whole mailbox? Desk v2n, prompt version 9, two arms |
| 9cfd790 | 93cb981 | 2026-12-13 20:26 | The app reads the whole mailbox: reading method keyed_mailbox and qperator import-mailbox |
| 24ba245 | bf515ee | 2026-12-13 21:23 | docs/mailbox.md: the mailbox test, how it is built, scored and reproduced; pre-registration notes on the restarts |
| 4bf0c77 | 6f357b1 | 2026-12-14 00:12 | The mailbox test on desk v2n: a tie. 128k search 82 of 83 notice fields, whole mailbox 80 of 83 on the same 45 mails |
| c37d1bb | 9a985ad | 2026-12-14 00:52 | The notices test: Savant reads the whole mailbox once and writes down the desk's notices; desk v2r |
| 17557b0 | acad2b9 | 2026-12-14 00:53 | Pre-registration of the notices test, 00:52, code at c37d1bb, before any call on desk v2r |
| e6b8e44 | dccdd17 | 2026-12-14 00:53 | The app keeps the desk's notices: builds kept in SQLite, refreshed on a notice, alerts on open orders |
| 099864f | cdbcc59 | 2026-12-14 01:20 | Notices: cite a mail by its id, find it by its words, the forms in the question (post-hoc fix, prompt 11) |
| cf0788e | 92b80d1 | 2026-12-14 01:21 | Pre-registration: the post-hoc fix of 01:20, before the builds run again |
| 5d2b474 | bd52082 | 2026-12-14 01:22 | Merge branch 'main' into app/rulebook |
| 14177f4 | ff211f8 | 2026-12-14 01:23 | A stored mail carries its id in the mailbox, so a notice can cite it |
| 8686da0 | 446e73c | 2026-12-14 01:36 | Say on screen that the values and notices are written by AI |
| 046d150 | 431c9c2 | 2026-12-14 02:16 | Desk v2x: notices that need two mails weeks apart; the merge keeps its own clause |
| c9719d5 | 55db01f | 2026-12-14 02:17 | Pre-registration: the linked-mails test on desk v2x, and tonight's deviations |
| 9476e7a | cc39156 | 2026-12-14 02:25 | Tests for desk v2x, the merge text and scoring by group; v2x names its own manifest |
| bfed280 | ebbc20d | 2026-12-14 02:37 | Merge branch 'main' into app/rulebook |
| 3435303 | b396704 | 2026-12-14 03:01 | Worker test: count the order read only; the desk's first notices may build beside it |
| 1937415 | 0ed18ba | 2026-12-14 03:14 | CLI: import-notices keeps a recorded build of the desk's notices, for the demo |
| 76068c1 | 912c025 | 2026-12-14 10:46 | Notices are the default reading: a keyed read of the customer's past orders and the notices in force |
| d14d974 | 0dd1bc6 | 2026-12-14 10:47 | Results of the notices tests: every build and every arm, ties and collapses included |
| 9bfd53e | 3bc5d89 | 2026-12-14 10:51 | README, report and pre-registration outcome around the notices result |
| 9815544 | de21cad | 2026-12-14 11:22 | Demo on the notices: desk v2r mails, the recorded build and readings; Notices page in the static demo |
| 0d6a00c | 23aff15 | 2026-12-14 15:41 | Static demo: a three-step guide, and your own mail runs with the key in .env |
| 7199ae6 | 694fec1 | 2026-12-14 17:29 | An empty mandatory field blocks Approve; What changed says it needs a key |
| 22faa51 | 54946d4 | 2026-12-14 17:41 | UI: an Analytics tab, a cleaner Notices page, resizable Fields columns |
| 32e0093 | e7c5a18 | 2026-12-14 19:39 | Orders opens with the desk's KPIs on top; the Analytics tab goes |
| be6d559 | 18ddcc6 | 2026-12-14 20:09 | Plain sources, three tabs, Settings with Advanced; the README says what it is for |
| eb945d8 | f5a54cd | 2026-12-14 20:15 | A notice has its own colour on the review page |
| 3872389 | 61b164f | 2026-12-14 20:30 | The build typechecks the app code only |
| 42d3e31 | c5913db | 2026-12-14 20:39 | README: credit the film's footage and music |
| 991e054 | beed5fa | 2026-12-14 22:54 | Rename Qperator to SUB-Qperator, code included |
| 6f94aaf | dbfcb6b | 2026-12-14 23:04 | The plate: a new look for the whole app |
| f1ccf2a | 103cfe7 | 2026-12-14 23:05 | Back to the original look |
| 3077742 | e145dd4 | 2026-12-14 23:10 | Values read from an attachment say so, and are marked in the PDF |
| bf5631a | bbf6ad6 | 2026-12-14 23:14 | A PDF marks only the values read from it; tests for attachment sources |
| a1b253a | d63a989 | 2026-12-14 23:16 | A PDF mark is a soft tint around the value, not a bar across it |
| af9a37c | 8c672a4 | 2026-12-14 23:18 | README: values read from an attachment name the file |
