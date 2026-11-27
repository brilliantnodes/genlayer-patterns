# CouponCover

Protection against a missed bond coupon, settled the way a credit default swap settles a **failure to pay**: the buyer is paid only on an **affirmative failure-to-pay notice** from a third-party source (a trustee, a paying agent or an exchange), read **in a reading period after the grace period ends** and **seen twice**. **Silence returns the collateral to the seller**: no notice is what a paid coupon normally looks like.

What decides is a closed set of phrase tables applied by code to each validator's own copy of the notice page, built around the traps of real notices: a coupon missed on its due date is not yet a default; "will use the grace period", "expects to pay" and "paid within the grace period" are not failures; payment in kind, standstills, forbearance and waivers are not failures; "has not failed to pay" is not a failure; a notice for the issuer's other bond, or for last year's coupon, is about something else.

Contract: [`contracts/coupon_cover.py`](contracts/coupon_cover.py) · design note: [`DESIGN.md`](DESIGN.md) · Bradbury Phase 3 build (GenVM v0.6): [`bradbury/build/coupon_cover.py`](bradbury/build/coupon_cover.py) · live on Studio: *phase 2, pending* · MIT

Every issuer, bond, ISIN, trustee and exchange in this folder is fictional (Calderbrook Energy plc, its 6.25% Notes due 2029, ISIN `QZCALDRB2906`; QZ is a user-assigned country code, so no real ISIN starts with it). Only test GEN moves. **Nothing here is legal or investment advice.**

## The problem

Missed coupons are one of the main ways bonds default. S&P's weekly default summary counted 45 defaults globally in 2026 as at 18 June, and missed payments are one of the main default types: they led in 2020, and distressed exchanges have been by far the largest type since ([FIIG, *Attempting to quantify the risk of bonds with credit ratings*, 15 July 2026](https://thewire.fiig.com.au/article/2026/07/15/attempting-to-quantify-the-risk-of-bonds-with-credit-ratings), citing S&P).

Holders and lenders who want to hedge one coupon of one bond face two problems. A credit default swap is a dealer product under an ISDA master agreement, with a committee deciding whether a credit event happened. And the event itself is a reading problem: the facts sit in trustee notices and exchange announcements, written in legal English where "did not pay on the due date", "will use the grace period", "has elected to pay in kind" and "failed to pay; the grace period has expired" mean four different things.

Asking a model "was the coupon missed?" puts the money on a judgement validators cannot agree on exactly. CouponCover keeps the two jobs apart:

- **The model only copies** the lines of the notice page that carry the ISIN. It is never asked whether anything was paid.
- **Code decides**, on each validator's own copy of the page, with closed phrase tables anyone can read (`get_rules()`).
- **Validators agree exactly** on the reading's kind, the anchored ISIN and the canonical coupon date before anything is stored.

## How it works

1. **Offer.** A protection seller freezes the terms and locks the payout (test GEN): the bond's name, its ISIN (check digit verified), the coupon date, the grace period's end (UTC), a reading period after it, a confirmation gap and window, one or two third-party notice pages (each with the name its publisher prints at the top), the issuer's own web domain (a notice page on it, or on any of its subdomains, is refused), the premium in basis points of the payout and, optionally, the one address allowed to buy.
2. **Buy.** Before the buy-by time, a buyer pays exactly the premium, `ceil(payout x premium_bps / 10000)`, and pins the terms' digest. The premium is credited to the seller at once: it is earned at inception.
3. **Read.** From the grace period's end, for the reading period, anyone may call `read`. Every validator renders each notice page and its model copies the ISIN lines. Code checks the publisher's name heads the page, every copied line is printed there, and every notice about this coupon was copied; then it classes each notice block with the phrase tables.
4. **Seen twice.** A first FAILURE opens a confirmation; no money moves. From `confirm_gap` later, for `confirm_window`, a second reading decides: FAILURE again pays the buyer; an affirmative non-failure notice (paid, payment in kind, standstill, waiver...) ends the cover NOT_CONFIRMED; anything else decides nothing. The first decided pair binds.
5. **Silence.** No confirmed failure by the end of the reading period (or of an open confirmation window): `settle` returns the collateral to the seller.

### Notice blocks

A text page is cut into lines. Every line holding a valid ISIN starts a **notice block**, which runs to the next such line and is at most six lines long. A block is **about this coupon** if its first line holds the frozen ISIN and one of its lines prints the coupon date (`2027-03-15`, `15.03.2027`, `15 March 2027`, `March 15, 2027`, `15 Mar. 2027`...; slashed dates are refused because 05/03 is ambiguous). The phrase tables read the block's words together.

### The phrase traps

| Notice (about this ISIN and this coupon date) | Class | Why |
|---|---|---|
| The Issuer failed to pay the interest due on 15 March 2027. The grace period has expired and an Event of Default has occurred. | **FAILURE** | failure wording and grace-over wording, nothing else |
| The interest was not paid within the grace period. | **FAILURE** | |
| Non-payment of interest due 15 March 2027. | MISSED | failure wording without grace-over wording: the grace period may still run |
| The Issuer did not pay on the due date. The Issuer will use the grace period. | INTENT | an intention beside the failure wording decides nothing |
| If the Issuer fails to pay by the end of the grace period, this would constitute an Event of Default. | INTENT | a condition |
| The Issuer did not pay on 15 March 2027. Failure to pay within 30 days is an Event of Default. | MISSED | a definition of a default is not a default |
| The interest was paid within the grace period. | PAID | the longer paid phrase hides "within the grace period" |
| The Issuer has not failed to pay; no Event of Default has occurred. | PAID | negated failure wording |
| The Issuer has elected to pay the interest in kind (PIK). | RELIEF | payment in kind |
| The Issuer failed to pay and the grace period has expired; holders have agreed a standstill. | MIXED | failure beside relief wording: no reading |
| The Issuer failed to pay within the grace period. Capitalised terms have the meanings given in the Trust Deed. Nothing in this notice constitutes a waiver. | **FAILURE** | standard boilerplate is in its own table and hides "capitalised" and "waiver" |
| The same failure notice for ISIN `QZCALDRB3102`, the issuer's 2031 series | (not about this coupon) | the block's first line must hold the frozen ISIN |
| The same failure notice for the coupon of 15 September 2026 | (not about this coupon) | the coupon date must be printed in the block |

All 51 phrase traps tested are in [`tests/direct/test_reading.py`](tests/direct/test_reading.py).

### Outcomes of a reading

| Page shows (blocks about this coupon) | Kind | In the reading period | In the confirmation window |
|---|---|---|---|
| a FAILURE block (earlier INTENT or MISSED notices allowed), no PAID or RELIEF block | **FAILURE** | opens the confirmation | **TRIGGERED: payout to the buyer** |
| PAID or RELIEF blocks, no FAILURE | NO_FAILURE | binds nothing | **NOT_CONFIRMED: payout to the seller** |
| nothing about this coupon, or only INTENT or MISSED | NOTHING | binds nothing | binds nothing |
| page dark, too long, wrong page, a copied line not printed, a notice not copied, an unclassed or MIXED block, FAILURE beside PAID, two pages against each other | NO_READING | binds nothing | binds nothing |

| Cover state | Money |
|---|---|
| OFFERED (`offer`) | payout locked |
| ACTIVE (`buy`) | premium credited to the seller |
| CONFIRMING | none yet |
| TRIGGERED | payout to the buyer |
| NOT_CONFIRMED, EXPIRED, LAPSED (no buyer by buy-by), WITHDRAWN (seller cancels before a buyer) | payout back to the seller |

With two notice pages, a FAILURE (or NO_FAILURE) on one stands if the other agrees, says nothing, is down or is not its publisher's page; FAILURE against NO_FAILURE is no reading.

## How consensus binds the money

- **Only the kind moves money, and code computes it.** The leader's result is `{kind, isin, coupon_date, pages}`. Each validator checks the leader's page codes give the leader's kind under the combining rule, reads the pages itself, and accepts only if the **kind, the anchored ISIN and the canonical coupon date** are exactly its own. Two validator-acceptable readings can never pay differently: there is one kind per accepted reading, and each kind has one money effect per state. The leader's per-page codes are kept in the attempt log for the record only.
- **The model's copy cannot move money by itself.** A copied line must be printed on the validator's own copy; every notice about this coupon must have been copied; the class comes from the page's words, not the model's. A planted instruction can at most make a reading decide nothing: one that tells the model to copy nothing gives `N_INCOMPLETE`; one inside the key line is read by code with the rest of the line and clashes (`N_MIXED`); one that tries to close the data block finds our markers removed from the page.
- **Whoever calls first cannot choose the outcome.** In the reading period only FAILURE binds, and only to open the confirmation; anyone can read again. The confirmation needs a second FAILURE at least `confirm_gap` later. Silence or a dark page at confirmation decides nothing (a flaky render cannot end the cover); only an affirmative non-failure notice ends it early.
- **Two readings decide.** TRIGGERED needs FAILURE twice. NOT_CONFIRMED needs a FAILURE and then, in the confirmation window, an affirmative paid or relief notice for this ISIN and coupon date with no failure notice beside it: a change in what the source publishes, not a render glitch (a dark or cut page is no reading). EXPIRED needs no reading at all: silence is the paid case.
- **Time is the transaction's.** Every write moves the cover's clock to its timestamp if later; it never runs back. Every rule compares that clock with UTC minutes frozen at the offer.
- **Finality.** An outcome moves the payout from `locked` to `pending` and the contract posts `confirm_outcome(cover, hash)` to itself with `on='finalized'` (ReportReader's pattern). The network runs it only after the deciding transaction is finalized, appeals included; it credits the payout once, and only if the hash matches the stored outcome. Premiums and refused payments are credited at once (deterministic transactions). `withdraw` pays credits (checker v2's pattern).
- **Accounting.** `totals()`: `locked + pending + credited` is every wei paid in through `offer` and `buy` and not withdrawn, and equals the contract's balance once withdrawals are finalized. `offer` and `buy` never raise: a refusal credits the value back.

## What is new compared with ReportReader, RuleCheck and MeterReader

| | ReportReader | RuleCheck | MeterReader | CouponCover |
|---|---|---|---|---|
| Reads | figures in a company's periodic report | a few facts on 1 to 3 pages | one window of a per-interval statistics table | a third-party notice page, for one ISIN and one coupon date |
| The model | copies figures as printed | picks one listed answer per fact | copies rows | copies the lines that carry the ISIN |
| Code decides | exact integer figures (scale, sign, rounding) | the verdict, from an ordered rule table | integer slot values and the outcome kind | the notice's class, from closed phrase tables with negation, longest-match and boilerplate rules |
| Silence | NOT_PUBLISHED binds nothing; no reading by the close is MISSING | not applicable | NOT_LISTED | the normal case of a paid coupon: the collateral goes back to the seller |
| Readings | one official reading per period | one check | one official reading per window | a failure must be seen twice, a fixed gap apart; the first decided pair binds |
| Money | none in the reader (a consumer example pays) | none in the checker (a consumer gate) | none in the reader (a consumer example settles) | in the contract: premium at inception, collateral, payout, all pull payments credited on finality |
| Identifier anchoring | the issuer's name on the page | page labels | the worker or meter name | the publisher's name heading the page, and the ISIN (check digit verified) as a whole word at the head of each notice block |

Reused, with credit: ReportReader (`genlayer-patterns/report-reader`): URL and host checks, page cleaning and delimiters, the `on='finalized'` finality marker, the live-run and verify tools' structure and the test layout; launch-claim-checker v2: payable methods that never raise, `_credit`/`withdraw`, the monotonic clock, `totals()`, the timestamp parser, `tools/port_bradbury.py` (copied) and the v0.6 test script's pattern; ReportReader's `tools/mutate.py` pattern.

## Tests

Direct mode, web pages and the model mocked:

- [`test_coupon_cover.py`](tests/direct/test_coupon_cover.py) (122): every offer refusal (69 cases, each credited back and reconciled), premium rounding, every buy refusal, cancel and lapse, the full lifecycle (normal failure pair, paid, silence, readings that bind nothing, NOT_CONFIRMED, unconfirmed expiry, a confirmation past the reading period), every time edge (exact opening and closing seconds, the gap's first second), the clock never running back, finality (only the contract confirms, a wrong hash credits nothing, no double credit, `remark`), withdraw, views, and random lifecycles that always reconcile.
- [`test_reading.py`](tests/direct/test_reading.py) (162): the 51 phrase traps, date forms, ISIN check digits and word boundaries, every page code through a real reading, block boundaries and the six-line cap, quote and completeness checks, answers out of form, wrong pages, a dark and a too-long page, three planted instructions, two-page combining, and the validators' equivalence check (agreement, disagreement, a leader whose pages do not give its kind or are the wrong number, a leader error).
- [`test_pages.py`](tests/direct/test_pages.py) (15): the live run's own pages, turned from HTML into text, read through the contract.

```bash
cd coupon-cover
/path/to/venv-genlayer-test-0.29/bin/python -m pytest tests/direct -q          # GenVM v0.2 (Studio): 299 passed
python3 tools/port_bradbury.py contracts/coupon_cover.py bradbury/build/coupon_cover.py --phase3
tools/test_v6.sh /path/to/venv-genlayer-test-0.30.0rc2                          # GenVM v0.6.0-rc17: 299 passed
PYTHONPATH=. /path/to/venv/bin/python tools/mutate.py                           # mutation check
```

**Mutation check** ([`tools/mutate.py`](tools/mutate.py)): **98 of 98 deliberate breaks caught** ([`examples/mutation-result.txt`](examples/mutation-result.txt)): the money paths, finality, seen-twice and every time rule, the terms checks, every phrase-table rule (negation, longest match, boilerplate, grace-over wording), the quote, completeness and anchoring checks, page combining and the validators' equivalence check. Each mutant is one change to a temporary copy of the contract; the contract itself is never modified.

## Live run on Studio (phase 2)

`tools/make_pages.py c1 2026-11-16 pages` wrote twelve fictional pages to [`pages/c1/`](pages/c1) (list and expected readings in [`pages/c1/manifest.json`](pages/c1/manifest.json)), to be served at `https://privatecredit.brilliantnodes.com/coupon-cover/c1/<case>/notices.html`. Once they are live, `LIVE_KEY_DIR=<key folder> python tools/live.py c1 --e0 auto` (a client with genlayer-py 0.16.3) deploys the contract and runs twelve covers (the normal case, a two-page cover, each kind of reading, two planted-instruction pages and a wrong page) plus a refused offer, a refused buy, a reading before the grace end and a confirmation before the gap; `tools/verify.py examples/live-studio-c1.json` checks the record against the chain. Results: pending.

## Limits, stated plainly

- **Moral hazard.** The buyer need not hold the bond. An insider could buy cover and then make the issuer skip the coupon. This version does nothing about it.
- **The notice source is trusted.** Whoever controls the notice page controls the outcome: a false failure notice that stays up is read as a failure twice. Seen-twice only catches a notice that comes and goes. Choose a trustee, paying agent or exchange page both sides accept; the issuer's own domain is refused, but only the domain the seller names.
- **Unknown wording never pays.** The phrase tables are closed and in English. A notice whose wording they do not know is unclassed (no reading) or silent, so in doubt the collateral goes back to the seller. A buyer should check, before buying, that the chosen source writes notices the tables read (the live pages show the expected form).
- **What a notice must look like.** The ISIN on the notice's first line (as a whole word), and the coupon date printed in an accepted form within six lines of it. A notice that names the coupon only as "the Interest Payment Date" is silent. A notice that speaks of two coupons at once is read as one block.
- **Distressed exchanges are out of scope.** Exchange offers count as relief, never as failure, although they have been by far the largest default type since 2020 (FIIG, above). This version covers missed payments only.
- **The seller sets buy-by.** The contract does not know whether the coupon has already been missed when cover is bought; a seller should set buy-by before the coupon date. The live run compresses time, so its buy-by falls after the coupon date.
- **Pages over 20,000 characters are refused whole**, and the source's name must be printed in the page's first eight lines.
- **One cover, one buyer, the whole payout**; no partial cover, no transfer, no interest on the locked collateral. GEN sent with a call that takes none is outside the accounting.
- **The text render.** Notice blocks are cut at the lines of the rendered text. The direct-mode tests use a plain HTML-to-text conversion; Studio's own render is checked in the live run.
- Not legal or investment advice, not an ISDA credit derivative, and no determinations committee stands behind a reading.
