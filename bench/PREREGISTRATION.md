# Pre-registration

Written before any test mail of the desk it covers was sent to the model, committed and tagged before the
test runs. A change of method after the test results is reported as a new, post-hoc version.

## Desk v1: the pilot (single-order mails, small customers)

Desk v1 (seed 7): 120 customers with about 90 past orders each, 10,688 orders over 18 months (1.12M tokens),
40 dev mails, one order each. Only the dev split was run. On it, retrieval that fits a 128k model held every
customer's whole history and matched the whole desk: habit fields right, mail only 29.9%, BM25 92.1%, keyed
92.3%, whole desk 90.7% (whole minus keyed -1.7 points, 95% interval -4.4 to +0.5). That result is why desk v2
exists. Desk v1's test split stays unread.

## Desk v2: the test

- Model `subq-savant-1.4`, effort low, history as CSV, one request per mail, the same instructions, schema
  (a list of orders) and checks in every arm. Only the history Savant is shown differs.
- Desk v2 (seed 11): a year of orders of about 300 customers with a real desk's skew (the top 10 send about a
  third of the orders, each with more history than 128k holds), lanes with their own habits, shared
  distribution centres, look-alike sites; about a quarter of the mails list several loads (mostly one customer
  over several lanes, some a warehouse's list for several principals). Dev 30 mails, test 80 mails (60 drawn
  in proportion to the desk's volume, 20 boosters for the hard tags).
- Arms:
  - `mail`: the mail and the directories, no history;
  - `bm25`: the sender's newest orders and the best word matches, filled to 120k tokens;
  - `keyed`: each load's lane, customer and site rows from a first mail-only reading, then word matches,
    filled to 120k tokens (the best retrieval we fitted in a 128k model);
  - `full`: the whole desk;
  - `full_focus`: the whole desk, then the 250 past orders most like the mail just before it.
- The product's method P is `full_focus` if it scored at least as well as `full` on desk v1 dev habit
  accuracy, else `full`. (Rule written before the v1 `full_focus` result was read.) Applied 12 Dec, 17:10:
  on all 40 v1 dev mails `full_focus` 92.6%, `full` 90.7%, so P is `full_focus`. (One mail had failed on the
  concurrent-token limit and was read again from the same commit, its prompt cache key equal to the run's.)
- Amendment, 12 Dec, dev only, before any test call: on desk v2 dev the unlabelled pointer lost to `bm25`
  (84.2% vs 88.6%): one mail took a look-alike customer's code while quoting the right company, others kept
  an older habit. The pointer now names the directory record the sender's address matches and lists that
  customer's newest orders first, newest first, then the other rows. With it, the prompt keeps principles
  only: the date, reference and customer meanings moved from the system prompt to their field types and the
  customer field (prompt version 4, every arm). Desk v2 dev is run again on version 4, every arm; the test
  split uses prompt version 4.
- Amendment, 12 Dec, before any test call: one reading may answer at most 40,000 output tokens (it was
  48,000), for every arm. From about 17:15 that day SubQ gave no answer to a whole-desk request capped at
  48,000 (three of three, over 15 minutes each) or 44,000 (one of one, 7 minutes), while the same dev-001
  request capped at 16,000, 32,000 or 40,000 answered in two to four minutes, 40,000 also with 13,000 more
  input tokens than the request that hung. The longest single answer on the dev splits was 27,761 tokens, so
  the cap binds on no answer seen. The mail arm's version-4 dev run had already run at 48,000; its longest
  answer was 22,357 tokens over two attempts.
- Amendment, 12 Dec, 20:30, dev only, before any test call: on desk v2 dev at version 4, habit fields right:
  mail 33.2%, `bm25` 81.8% (two of its 30 answers broke: thirteen copies of one order, one order for a
  seven-load mail), `keyed` 90.1%, P 90.1% (P minus `keyed` +0.0 points, -2.4 to +2.2). P lost on big
  customers (82.4% against 89.8%, 11 orders): where the sender is not the customer, Savant cited a big
  customer's oldest orders, the first of its rows it met, for a habit that had changed since. Version 5
  prints the history grouped by customer with each customer's newest orders first, and its heading says so,
  in every arm. Dev is run again on version 5, every arm. Rule, written before the version-5 results: the
  test uses version 5 if P's dev habit accuracy on it is at least 90.1%, else version 4. Applied 12 Dec,
  21:30: on version 5 dev P 90.8% (orders ready 21 of 57, against 17), so the test uses version 5. The same
  run's other arms, read before the test: `bm25` 91.3%, mail 26.7%; `keyed` was still running. The checks
  also changed before the test, not the request: a quote Savant read from a PDF the code cannot search is now
  an info note rather than a warning; no score reads flags.
- Unit of analysis: the mail. Intervals: paired bootstrap over mails, 2000 draws, seed 11; Wilson for rates;
  exact McNemar for orders ready. True and predicted orders of a mail are paired by the values that tell
  loads apart; a missed order scores every field empty, an extra order is counted apart.

- Post-hoc, 13 Dec, 00:30, after reading the test results and before any version-6 call: version 6 makes
  three changes, each from errors read on the test: the customer and invoice party fields list the
  customer codes in the schema, so a site code cannot land there (on one mail P wrote the loading site's
  code as the customer on all seven orders); the answer states how many loads the mail asks for before
  its orders, and an answer whose orders disagree with that count is read once more (P answered one order
  for a six-load mail); the goods field's meaning says a general word in the mail names the kind of goods,
  not the desk's name for them (most of P's 40 wrong goods names). Version 6 is run on dev, then on the
  same test mails, and reported as post-hoc beside the pre-registered result, never in its place.

- Post-hoc, 13 Dec, 10:20, after reading the version-6 test answers and before any version-7 call: version 7
  changes one sentence, the goods field's meaning: the desk's name for the goods is the one this customer's
  past orders on the same lane write, the newest name when it changed (of version 6's ten wrong or empty goods
  names on the test so far, the lane's own orders give the right name for eight and the newest name for one
  more). It is first run on the eight mails where version 6 missed a goods name
  (test-004, 007, 012, 026, 027; dev-002, 015, 024), an exploratory check chosen by those errors and never
  reported as accuracy; only a run on all 80 test mails would be, as post-hoc beside version 6.

- Post-hoc, 13 Dec, 11:49, before any keyed version-6 call (its mail reading had started minutes before):
  version 6's three fixes are run for the keyed arm too, on the same 80 test mails, so the whole desk and the
  128k search are compared with the same fixes. Reported beside the pre-registered result, never in its place.
- Exploratory, 13 Dec, 11:49, before its first call: "What changed" (never pre-registered) found 23 of 119
  planted changes with the whole desk and 81 with 128k pieces. The groups arm keeps the whole history in
  context and asks each field about one of four runs of customers (about 4,900 orders each): 28 requests.

- Exploratory, 13 Dec, 12:03, before its first call: the groups arm was stopped before any answer, because a
  contiguous run of customers needs only its own quarter of the history (chunking in disguise). The rows arm
  replaces it: every 4th customer, so the rows each question needs are spread over the whole history, and one
  row per customer, its values over time written before its changes: 28 requests over the same cached desk.

- Post-hoc, 13 Dec, 12:35, after the eight-mail check (goods right on 26 of 32 orders against version 6's 20; all
  fields 85.6% against 80.6%) and before the first call of the full run: version 7 is run on all 80 test mails
  (the five test mails of that check are kept, not read again) and reported as post-hoc beside version 6.
- Exploratory, 13 Dec, 12:35: the rows arm was stopped after 6 of its 28 answers: equipment wrote sets of values,
  not their order in time, and found no change on one group and one row of 75 on another; goods found 0, 10, 7
  and 0. A one-request pilot then asked for each customer's five newest and five oldest equipment values over
  the same cached desk: it filled 75 of 75 rows, but read the wrong values for both planted switches and found
  no change. What changed stays as measured: the whole desk 23 of 119, the 128k pieces 81, search 7.
- Post-hoc, 13 Dec, 14:00, after scoring keyed search with version 6 (95.9% of the fields the mail leaves out, the
  best run so far) and before any version-8 call: version 8 is version 7's prompt with one change to when an
  answer is asked again: an answer that counts 0 loads is asked once more (on test-035 the whole desk declined to
  book and answered one empty order with 0 loads). On the same 80 test mails: the mail arm, keyed search and BM25
  with version 8; the mail arm and keyed search at high effort; and a new arm, the whole desk with keyed search's
  250 first rows as its pointer (full_keyed). The best of every order-entry run on the test is picked by one rule,
  set now: the highest accuracy on the fields the mail leaves out; within one point, more orders ready, then the
  lower cost per order. Picked after reading the test, the pick is post-hoc, and the README says so.
- Exploratory, 13 Dec, 14:20, before its first call: What changed gets a check arm. The 128k pieces' finds (105, of
  which 81 match a planted change) go to the whole history field by field, over the same cached desk, and the
  whole history keeps only what it finds lasting: 7 requests. Scored as the other arms; it can raise precision,
  never the recall of the pieces it checks.
- Exploratory, 13 Dec, 19:45: the full_keyed run was stopped after 40 of its 80 test mails, on Ron's call, to free
  the account. On its first 39 mails it trailed keyed search by 2.2 points on the fields the mail leaves out
  [-5.6, +0.4] and had 38 orders ready against 53 (McNemar p 0.0015); it is reported as stopped, with those
  numbers, and takes no part in the pick. The check arm starts now instead of after it.
- Exploratory, 13 Dec, 20:00, before any call on it: the mailbox test (desk v2n, built by `bench/notices.py`). The
  contest asks whether a project depends on one large request "in a way a short-context model with retrieval
  couldn't match"; on every order-entry and What changed run so far, a 128k request did as well or better, because
  one order needs only its mail and the customer's past orders. Desk v2n adds what the desk was sent besides orders:
  5,266 mails (about 1.2M tokens), among them 15 notices from sites, customers and the desk's own team (a dock that
  takes mega trailers only, an invoice address, a product's new name, a branch taking over a country's customers,
  two new key accounts), one notice postponed by a later mail and three that start after the test's dates. The test
  truth changes where a notice in force on the order's day changes a field (66 fields), and 26 fields a notice
  concerns stay as they were; these 92 are scored as notice fields. Designed after reading every test result, on
  the same 80 test mails, so it is reported as an exploratory test of this one claim, never as accuracy in general.
  Two arms, prompt version 9 (one paragraph on the mailbox, and a source "notice"), keyed on the version-8 mail
  reading: keyed_search, a 128k request holding the keyed past orders and the 35k tokens of mail a BM25 search
  finds for the mail and its keys' names, streets and cities; and keyed_mailbox, the same past orders and the whole
  mailbox in one request. Primary: notice-field accuracy, keyed_mailbox minus keyed_search, paired bootstrap over
  mails. Guard: accuracy on the fields the mail leaves out drops by no more than 1 point. Dev mails first, as a check
  that the arms run, never scored for the claim.
- Exploratory, 13 Dec, 20:07, after one dev answer of keyed_search (never scored, deleted) and before any test call:
  that answer took 184k tokens where 128k was meant, because Savant counts mail text at about 1.45 characters a
  token, as it counts the history. The design is fixed now: the mailbox has 3,066 mails (about 1.9M tokens, same
  notices, same truth); both arms list the same 150 sites (the keyed past orders' and the keys' sites, then the
  mail's best word matches) and the same keyed past orders (about 15,000 characters, near 95 rows), and differ only
  in the mailbox: keyed_search fills the rest of a 178,000-character request (about 123k tokens) with the mails the
  search ranks highest, keyed_mailbox holds all 3,066.
- Exploratory, 13 Dec, 20:18, after two dev size checks (dev-007 read by both arms, dev-021 by keyed_search; never
  scored, deleted) and before any test call: mail text counts about 3.6 characters a token, not 1.45, so the first
  design left the 128k arm at 54k tokens. Final: the mailbox has 6,066 mails (about 1.5M tokens; same notices, same
  truth, more routine mail); keyed_search holds 385,000 characters of searched mail (dev-007 took 106k tokens at
  330,000), keyed_mailbox all of it (dev-007: 1,517,988 tokens in one request). Both: 80 test mails, effort low,
  keyed on the version-8 mail reading (v2-mail-test-csv-low-r1-p8).
- Operational, 13 Dec, 20:53: keyed_mailbox ran two 1.5M-token requests at once and took 24 minutes for its first
  answer (test-001, kept) and over 30 for its second; it was restarted one request at a time, unchanged otherwise.
- Correction, 13 Dec, 20:57: the 20:00 note counts 15 notices; the mailbox holds 14 mails that matter (13 notices
  and the postponement), as `data/desk-v2n/manifest.json` says. Nothing else changes.
- Operational, 13 Dec, 21:23: the machine ran low on memory and both arms were stopped at 21:11 (keyed_search 38 of
  80 mails, keyed_mailbox 6); both resumed unchanged, keeping the saved answers.
- Change, 13 Dec, 22:36, on Ron's call, for time (the free API ends at about 09:00): keyed_mailbox stops reading the
  test mails no notice concerns and reads only the 30 that carry notice fields (89 fields), 9 of them already read.
  The primary measure is unchanged, since every notice field is on those 30 mails; the guard (fields the mail
  leaves out) is compared on the mails both arms read. Its answers on 16 other mails, already saved, are kept
  and count in the guard. keyed_search still reads all 80.
- Exploratory, 13 Dec, 22:48, after reading keyed_search on desk v2n (82 of 83 notice fields right) and keyed_mailbox
  on 26 mails (43 of 45), before any call on the new data: the search put nearly every notice in every 128k request
  (the United Kingdom memo and the key-account memo in all 30 notice mails), because the routine mail came from a few
  templates and the notices were the only mails with unusual words. That says the mock mailbox was too uniform, not
  that a search finds notices in a real one. Desk v2r (`bench/realmail.py`) keeps desk v2n's tables, truth, 14
  notices and 52 look-alikes and replaces the routine mail with about 4,000 mails a model writes (Savant, effort
  low, one batch of ten checked by eye first) from the desk's recent orders, each in its sender's language and
  manner, a third of them news that changes no order (new contacts, phone numbers, holiday hours, surcharges,
  booking portals, roadworks, safety rules), 40% about the notices' own sites and customers, then dressed with the
  signature, footer and quoted mail desk v2n's routine mail had. Same two arms, same budgets, on the 30 test mails
  that carry notice fields; primary and guard as before. Both tests are reported.
- Pre-registered, 14 Dec, 00:52, before any call on desk v2r, code at commit c37d1bb (runs from a frozen
  worktree at that commit): **the notices test.** It replaces the plan of the 22:48 note. Ron's design call of 13 Dec:
  reading the whole mailbox for every order is wasteful. Instead Savant reads the desk's whole mailbox once and
  writes down its notices (each with the orders it covers, the field, the value it replaces, the new value, its
  days, its state, its mail and words); code keeps the notices that pass their checks (mail found, words in that
  mail, codes in their directory, value allowed, days readable) and are in force (not postponed or withdrawn, not
  ended before the mail); each order is then a 128k read with the customer's keyed past orders (the habit) plus
  those notices (prompt version 10, `qperator/engine/rulebook.py`). Ron named them notices, 14 Dec.
  - **Data:** desk v2r (3,804 mails: 3,738 written, the 14 notices and 52 look-alikes kept; 4,117,501 characters;
    `bench/realmail.py`, the routine mail written by
    Savant with a legal footer and a quoted earlier mail added by code, no second signature), the 30 test mails
    that carry notice fields (89 fields), their truth unchanged from desk v2n.
  - **Notice builds (one each), scored against the 14 notices in `latent/notices.json`:** whole read at low effort
    (the mailbox and the directories, one request); whole read at high effort; whole read with every past order
    too (exploratory); chunked (the mailbox cut into parts of 330,000 characters, each read alone, then one merge
    request with the directories narrowed to the 300 sites the parts' notices name best). A notice is right when a
    checked notice in force has its field, a code and its value and starts on its day (a postponed one: when no
    checked notice in force stands for it); false notices are checked notices in force that match none.
  - **Arms (per order, 2 workers each, same layout: 150 sites, about 70 keyed past orders):** `keyed_nomail`
    (no mail, the floor), `keyed_search` (the mails a word search finds, about 107k tokens of mail),
    `keyed_rules_chunked` (the chunked build's notices in force), `keyed_rules_whole` (the whole read's notices in
    force, low effort). All keyed on the version-8 mail reading (`v2-mail-test-csv-low-r1-p8`).
  - **Primary:** notice-field accuracy, `keyed_rules_whole` minus `keyed_rules_chunked` and minus `keyed_search`,
    paired bootstrap on the 30 mails. **Guard:** habit accuracy may not drop by more than 1 point against
    `keyed_search`.
  - **Reported whatever the outcome:** every arm's notice fields (changed and kept), habit accuracy and orders
    ready; every build's notices right and found, false notices and cost; a tie is reported as a tie.
  - **Order of runs:** the whole read (low) beside the chunked build; then the four arms in parallel, with the
    high-effort build beside them; then the build with past orders, alone. If time remains before 08:30, a
    second run (r2) of the three main arms.
- Post-hoc fix, 14 Dec, 01:20, code at commit 099864f, after reading the first whole build (01:17) and before any
  other call: the whole read (low, 1,316,763 tokens, 24 minutes, $0.14) wrote 32 notices and found all 14 in
  substance (the postponement and the 2027 days included), but every one failed the checks, so no arm would have
  seen any: it named each mail in its own words instead of copying the heading, reworded or translated its quotes,
  wrote equipment as constants (MEGA_TRAILERS_ONLY) and the countries as "GB customers". The checks were right to
  refuse them as written. The fix, the same for every build: each mailbox mail shows a short id that a notice
  cites; a notice's mail is the one it cites, else the oldest mail that holds its words; a quote not found word for
  word is a note, not a refusal (the mail, codes, value and days are still checked); the question spells out the
  forms (an allowed value or a directory code, a country's two-letter code, one notice per customer, site or
  product). Prompt version 11 (the mailbox block now prints the id, which the search arm's mails show too). The
  first chunked build was stopped mid-way (its parts had the same fault). Both builds and every arm run again from
  a worktree frozen at 099864f, in the order and with the measures pre-registered at 00:52; the first build's
  answer is kept in `runs/rulebook-v2r-whole-low-v1/`.
- Operational, 14 Dec, 01:45: the high-effort build runs after the four arms instead of beside them, and the arms
  keep to 8 requests, so two of SubQ's 10 slots stay free for two other sessions sharing the account (they saw
  their requests hang). Nothing else changes.
- Deviation, 14 Dec, 01:52, after reading the chunked build's result (0 notices): its 13 parts wrote 43 candidate
  notices (names, not codes, as they were given no directory), and its one merge call returned none ("I can only keep
  notices that map to a field value or directory code"). A rival lost to one bad call is no fair comparison, so the
  merge is run again from the stored parts, four times: twice as registered (the 300 sites one search over all the
  candidates finds), twice with each candidate's names looked up on their own (8 sites each). Both can only help the
  rival. The registered single build stays the primary result and is reported as it is; the chunked arm runs on the
  best of the four merges, said so.
- Deviation, 14 Dec, about 02:05, after reading the first merge retry: the merge text told the merge to cite "the id
  in brackets before its heading above", and the merge is shown no mailbox (the clause came with the 01:20 fix and
  belongs to the whole read and the parts). Two merges with that text returned no notices. The clause is corrected
  for the merge alone ("the mail and the quote are each notice's own, kept as given"); the whole read and the parts
  are unchanged. The four retries run with it; the first returned 13 of 14 right. Committed in 046d150.
- The linked-mails test (desk v2x), pre-registered 14 Dec, 02:17, code at commit 046d150, before any call on desk v2x.
  - Why: on desk v2r finding notices is a tie (the whole read 12 of 14, the chunked rival 13 of 14 once its merge
    text was fixed), because each notice there sits in one mail. This asks whether that holds when a notice needs
    two mails weeks apart.
  - Data: desk v2x is desk v2r with 21 mails in 10 chains making 13 notices, written by hand before any call
    (`bench/linked.py`, in English, German, Dutch, French and Italian): a site named in its later mail only by the
    nickname an earlier mail gave it (3), a restriction that starts "once the new building is open" with the day in
    an earlier mail (2), a letter withdrawn by its date while another of the same week stands (2 notices), a customer
    that later writes under the new name an earlier mail announced (2), a project's customer list with its start
    day in a later mail (4 notices). Each chain's mails fall in different parts of the chunked read. Each mail has a
    signature and often a legal footer, never the other mail of its chain quoted.
  - Methods, the same code: the whole read, low effort, one request with the mailbox and the directories; the
    chunked rival, low effort, 13 parts of 330k characters read on their own, then one merge with every customer
    and the 300 sites one search over the candidates finds, with the merge text as corrected above.
  - Primary measure: linked notices right, of 13 (in force from the right day, on the right codes, with the right
    value; the withdrawn one right when nothing in force covers it). Secondary: the 14 single notices on desk v2x;
    the extra notices, counted and then read: real look-alikes, notices that change nothing, wrong ones.
  - Runs: one build of each (r1), then a second (r2) of each if time allows before 08:30; every build is reported.
    A merge or a whole read that returns no notices at all is asked again once, and both are reported.
  - Hypothesis: the whole read gets more linked notices right than the chunked rival. A gap of 3 or more of 13 in
    every run counts as a clear result; a gap of 2 or less, or runs that disagree, is reported as a tie or a lean.
  - Not run on desk v2x: the per-order arms.
- Change, 14 Dec, 03:00 (Ron): the build with every past order (3.8M tokens) is dropped: SubQ answered one order
  read in 20 to 30 minutes and not everything fit before 09:00. The high-effort build runs after the arms.
- Change, 14 Dec, about 03:10 (Ron), before either arm had read any of the other 50 test mails: the 128k search arm
  and the whole-notices arm grow to all 80 test mails, so the habit guard covers orders no notice touches. The
  no-mail and chunked arms stay at the 30 notice mails.
- Retries, 14 Dec, about 10:30 (Ron, at list price): the high-effort build and the chunked rival's second linked
  merge returned no notices and are asked again once, as registered; both answers are reported.

## Hypotheses (desk v2 test)

- **H1 (primary).** Habit-field accuracy is higher for P than for `keyed`: the 95% interval of the paired
  difference lies above 0.
- **H2 (primary).** More orders are ready as they are (no edit on any field but the two times) for P than for
  `keyed`, by the same interval rule on the per-mail share; McNemar's p reported beside it.
- **Guard G.** P makes no more wrong fills (WRONG plus SPURIOUS per 100 orders) than `keyed` by more than 2 at
  the interval's upper bound; if it does, the README says so beside H1.
- **H3 (secondary).** On orders tagged `big_customer`, P beats `keyed` on habit accuracy.
- **H4 (secondary).** On mails tagged `multi_load`, P beats `keyed` on habit accuracy, and gets the number of
  orders right on at least as many mails.
- **H5 (secondary).** P is at least as accurate as `bm25` on habit fields (interval lower bound above -1).

Every other split is exploratory and labelled so.

## Reported, whatever the outcome

Mandatory fields first (right / wrong / empty per field), habit and stated accuracy, orders ready / 1-2 edits
/ 3+ edits, missed and extra orders, mails with the right number of orders, wrong fills per 100, invented
dates per 100, per challenge tag, the checks' flags, latency p50 / p95, prompt / cached / output / reasoning
tokens, cost per mail and per order at list price ($0.10 per M input, $0.01 per M cached, $0.50 per M
output; runs made while the API was free were not billed).

## README sentences, written before the results

- H1 holds: "On 80 held-out mails of a desk shaped like a real one, Savant reading the whole desk filled the
  fields the mail leaves out right A% of the time, against B% for the best retrieval we fitted in 128k tokens
  with the same model and prompt (+D points, 95% interval [lo, hi])."
- H1 fails: "On a desk shaped like a real one, a well-keyed retrieval under 128k matched the whole desk
  (D points, [lo, hi])", followed only by the pre-registered slices (H3, H4) where they hold.

## Outcome (13 Dec, from `results/hypotheses.json`)

The test was read once, at tag `v2-test-freeze`, with the method and hypotheses above. P is the whole desk
with its pointer; 95% intervals are the paired bootstrap above.

- **H1 fails:** -3.4 points [-11.0, +1.7]. The README carries the sentence written for this case.
- **H2 fails:** -2.8 points [-11.4, +6.0]; 66 against 68 orders ready, McNemar p 0.87.
- **Guard G is not met:** +1.3 wrong fills per 100 orders [-17.9, +20.5]; the README says so beside H1.
- **H3 fails:** -11.7 points [-40.2, +6.2] on big customers.
- **H4 fails:** -4.8 points [-17.0, +4.0] on mails with several loads; the number of orders right on 19 of
  20 mails for both.
- **H5 fails:** +0.5 points [-9.2, +9.6] against keyword search.

Not pre-registered, reported apart:

- **Version 6 (post-hoc, amendment above):** on the 80 test mails the whole desk scored 89.6% (88.9% before) with 52.6 wrong fills per 100 orders (73.7 before), and keyed search 95.9% with 48.0. Keyed search stayed ahead.
- **What changed** was designed after the test: one request per watched field over the whole history,
  scored against the 119 habit changes the generator planted when it made desk v2. Its instructions were
  tried on one customer's change before the run, then every arm was run once and scored once:
  the whole year in one request per field found 23 of 119 changes at 100% precision; 128k pieces of it found 81 at 77%; keyword search 7. The pieces won.

## Outcome of the notices tests (14 Dec, `results/notices.json`, `results/runs/v2r-*`, `results/compare/v2r-*`)

Every build and arm above was run once, from worktrees frozen at the commits named, and scored once. A build
with no notices still scores 1, because a postponed or withdrawn notice counts as right when nothing covers it.

Finding the notices:

| Build | Desk v2r, notices in one mail (14) | Desk v2x, notices that need two mails (13) |
|---|---|---|
| Whole read, low effort | 12 | 10 and 11 (a third run collapsed, asked again) |
| Whole read, high effort | no notice; asked again, refused after 28 min by SubQ's limit of 5M input tokens in flight (429), not asked a third time | not run |
| 128k parts, merge as registered | 0 (the merge text asked for ids it was not shown) | |
| 128k parts, merge text fixed | 13 and 9 | 2 and 5 (one merge returned nothing, asked again) |
| 128k parts, each name looked up on its own | 14 and 14 | not run |

- Notices in one mail: a tie, the rival ahead once its merge looks each name up.
- Notices that need two mails (the hypothesis of the linked test): the whole read ahead by 8 and 6 of 13, 3 or
  more in every run as registered, so a clear result. The 128k parts saw "Halle Nord" or "Arvenne Steel" but
  not the earlier mail that says what they are, and an earlier mail alone looked like nothing to write down.

Reading orders (each arm keys the customer's past orders the same way; only the notice evidence differs):

- On the 30 notice mails (92 orders), notice fields right: no mail 25.8%, 128k search 70.8%, 128k-part notices
  85.4%, whole-read notices 87.6%. The primary measure, whole minus parts +2.2 points [-11.4, +18.4] and whole
  minus search +16.9 [-2.2, +41.0], shows no difference beyond the noise of 30 mails.
- Habit fields (the guard): whole-read notices 94.8%, no mail 93.0%, parts 88.2%, search 77.0%; whole minus no
  mail +1.9 [+0.7, +3.0], so notices cost the habit nothing. The search and parts arms left 10 and 4 orders out.
- Orders ready: 52, 46, 43 and 16 of 92. On all 80 test mails, whole-read notices 97 of 152 against 79 for the
  search (McNemar p 0.006), habit +13.4 [+2.9, +25.3], at $0.0081 a mail against $0.0185.

## The doubled mailbox (desk v2xx), registered 15 Dec 2026 before any call

Ron asked whether the whole read holds on a mailbox twice the size. Registered before the mail is written and
before the build is asked:

- **Desk v2xx** (`bench/doubled.py`): desk v2x's 3,825 mails unchanged, with the same 27 notices (14 in one mail, 13
  that need two), look-alikes, tables and truth, plus about 3,850 more routine mails written by the same writer as
  desk v2r's (`bench/realmail.py`, seed 43, 385 batches of 10), merged by date. About 7,600 mails, about 2.7M tokens.
  The new mail changes no order; it is twice as much mail around the same notices.
- **One build:** the whole read, low effort, the engine and prompt of the v2x runs (`bench.rulebook --method whole
  --effort low`), from a worktree frozen at the commit that adds this section. Scored once with `bench.rulebook
  --score` against the 27 notices: right of 27, of the 13 linked, of the 14 single, extra rules, tokens, seconds,
  cost. A build that returns nothing is asked again once, as on v2x, and both are recorded.
- **Expectation:** on v2x the whole read got 18 and 22 of 27 (linked 10 and 11 of 13). It is expected to stay within
  4 of that range on twice the mail (at least 14 of 27, linked at least 7 of 13). Whatever it gives is reported.
- **Not run:** the 128k parts on v2xx (time); per-order reading on v2xx. Budget: under $3 at list price, inside the
  $15 cap.
- **Amendment, 15 Dec, before any build is asked** (Ron: on a time limit, write some, test some): the whole read is
  asked at three sizes as the batches arrive, each built by `DOUBLED_UPTO`: the first 130 batches (about 5,100
  mails), the first 260 (about 6,400) and all 385 (about 7,650). Each is asked once (again once if it returns
  nothing) and scored once. The expectation above is for the full size; the two smaller ones are reported as the
  curve between v2x and v2xx.

### Outcome of the doubled mailbox (15 Dec, `results/notices.json`, `results/rulebooks/v2xx-130-whole-low.json`)

One round only (Ron, on a time limit): the first size was asked and the writing stopped after it, at 196 batches.
Batch 116 was still being retried when the first 130 were in, so that desk is batches 0 to 130 without 116 (130
batches, 1,224 mails written).

- **Desk v2xx-130:** 5,049 mails, 1,758,117 tokens in one request, 340 s, about $0.19 at list price.
- **Right: 25 of 27**, all **13 of 13** notices that need two mails, 12 of 14 in one mail (missed: the Dutch office
  move, the Rijmans dock rule of 2027). The registered expectation (at least 14 of 27, linked at least 7) was for
  the full size, which was not built; at this size the result is above both v2x runs (18 and 22).
- 14 extra rules, all from the look-alike mails already in desk v2x (as on v2x: 13 and 11); none from the new mail.
- The sizes of 260 and 385 batches were not asked.
