# CouponCover: design note (phase 1)

Protection against a missed bond coupon, settled the way a credit default swap settles a *failure to pay*: the buyer is paid only on an affirmative failure-to-pay notice from a third-party source, read in a reading period after the grace period ends and seen twice; silence returns the collateral to the seller.

Contract: [`contracts/coupon_cover.py`](contracts/coupon_cover.py) (GenVM v0.2, Studio). Bradbury Phase 3 build (GenVM v0.6): [`bradbury/build/coupon_cover.py`](bradbury/build/coupon_cover.py), made by `tools/port_bradbury.py --phase3`.

## State

| Field | What it holds |
|---|---|
| `covers[id]` | `Cover(id, seller, digest, terms_json, state_json)`; terms frozen at the offer |
| `claims[address]` | credited wei, taken with `withdraw` |
| `by_address[address]` | the covers an address sold or bought |
| `locked` | collateral of covers not decided yet |
| `pending` | collateral of decided covers, waiting for the deciding transaction to be finalized |
| `credited` | premiums, refunds and outcomes credited and not yet withdrawn |
| `count`, `readings` | counters |

A cover's `state_json`: `state`, `clock` (never runs back), `created`, `buyer`, `bought_at`, `premium`, `first` (the first FAILURE reading: time, caller, attempt), `decided` (time, caller, why), `due` (to, amount), `finalized`, `attempts` (at most 20 kept: time, caller, mode, kind, the leader's page codes), `attempt_count`.

Terms (canonical, hashed with sha256 into the digest the buyer pins): `bond_name`, `isin` (check digit verified), `coupon_date` (YYYY-MM-DD), `grace_end` and `buy_by` (UTC, to the minute), `reading_minutes` (30 min to 90 days), `confirm_gap_minutes` (10 min to 30 days), `confirm_window_minutes` (30 min to 30 days), `notice_pages` (1 or 2 of `{source, url}`: the publisher's name as printed at the top of the page, and its https URL on a public host name), `issuer_domain` (no notice page may be on it or under it), `premium_bps` (1 to 10000), `payout_wei` (10^15 to 10^30), optional `buyer`.

## Methods

| Method | Who | GEN | What it does |
|---|---|---|---|
| `offer(terms_json)` | seller | exactly `payout_wei` | validates and freezes the terms, locks the payout. Never raises: a refusal credits the value back |
| `buy(cover_id, terms_digest)` | anyone but the seller (or only the named buyer) | exactly the premium | before `buy_by`; the premium is credited to the seller at once. Never raises: a refusal credits the value back |
| `cancel(cover_id)` | seller | none | an offer nobody bought: WITHDRAWN, collateral back to the seller (on finality) |
| `read(cover_id)` | anyone | none | the reading (below) |
| `settle(cover_id)` | anyone | none | LAPSED (no buyer by `buy_by`), EXPIRED (no confirmed failure by the end of the reading period or of an open confirmation window) |
| `confirm_outcome(cover_id, hash)` | the contract itself | none | posted with `on='finalized'` by the deciding transaction; credits the due amount once |
| `remark(cover_id)` | anyone | none | posts the finality message again if it was lost |
| `withdraw(amount)` | anyone with a credit | none | pays the credit (0 = all) |
| views | | | `get_cover`, `get_covers`, `get_count`, `get_by_address`, `get_claimable`, `totals`, `get_rules` |

Premium = ceil(payout x premium_bps / 10000), so it is never below the quoted rate.

## The model's form

The model sees the bond's name, the ISIN, the expected publisher and the page between two markers (our markers are removed from the page text first, so a page cannot close the data block). It fills in only:

```json
{"page_kind": "notices" | "other", "source_name_on_page": "...", "lines": ["every line that contains the ISIN, copied whole"]}
```

It is never asked whether the coupon was paid.

## What code decides, on each validator's own copy

1. Page empty or not rendered: `N_DARK`. Longer than 20,000 characters: `N_TOO_LONG` (what was cut off could hold a notice). Model answer not JSON or out of form: `N_FORMAT`.
2. **Source anchor.** The publisher's name must be printed in the page's first 8 lines, the model must say `notices`, and its `source_name_on_page` must contain the name: else `N_WRONG_PAGE`.
3. **Notice blocks.** Lines are cut at newlines (normalised: lower case, invisible characters removed, white space collapsed). Every line holding a valid ISIN (12 characters, check digit verified, standing as a whole word) starts a block, which runs to the next such line and is at most 6 lines long. A block is **about this coupon** if its first line holds the frozen ISIN and one of its lines prints the coupon date in an accepted form (`2027-03-15`, `15.03.2027`, `15.3.2027`, `15 March 2027`, `March 15, 2027`, `15 Mar 2027`, `Mar. 15 2027`, ordinals and commas read away; slashed dates refused because 05/03 is ambiguous).
4. **Quote check.** Every copied line must be printed on this validator's copy (whole, or a part of at least 20 characters): else `N_QUOTE`. Copied lines without the ISIN point at nothing.
5. **Completeness.** Every block about this coupon must contain a copied line: else `N_INCOMPLETE` (a model that a planted instruction made skip a notice decides nothing). More than 8 such blocks: `N_TOO_MANY`. None: `SILENT`.
6. **Phrase tables** (closed, in `get_rules`), matched on whole words; punctuation is a space and `n't` reads as ` not`; a match lying inside a longer match of any table is dropped.
   - F, failure: `failed to pay`, `failure to pay`, `did not pay`, `was not paid`, `has not been paid`, `remains unpaid`, `non payment`, `payment default`, `default in payment`, `missed the coupon`, `no payment has been made`, `was not made`, `has not received`, `without payment`, ...
   - G, grace over, past tense only: `grace period has expired / ended / elapsed / lapsed / passed` (and the forms without `has`), `event of default has occurred / occurred / is continuing`, `declared an event of default`. Not `within the grace period`, `end of the grace period` or `constitutes an event of default`: those also describe a grace period still running or define a default (independent review 1).
   - X, failure after grace (counts as F and G at once): `was / were / has not been paid within the grace period`, `was not made within the grace period`, `failed to pay / did not pay within the grace period`, `failed to pay by / before the end of the grace period`, ... (never `failure to pay within`, which is how a definition reads).
   - P, paid: `has been paid`, `was paid`, `paid in full`, `paid within the grace period`, `payment was made`, `payment has been received`, `received in full`, ...
   - I, intent and conditions: `will use the grace period`, `elected to use the grace period`, `will pay`, `will be paid`, `payment will be made`, `expects to pay`, `expected to be paid`, `not yet`, `has until`, `if the issuer`, `unless payment`, `would / may / could constitute`, `potential event of default`, `payment is permitted`, `may still`, `be paid within the grace period`, `is an event of default`, `constitutes an event of default`, `will be an event of default`, `may remedy`, `may cure`, `to remedy`, `to cure`, `if it`, `if not`, `only if`, `at / before / by the end of the grace period`, ... (F also holds `failed to remedy`, `failed to cure`, which hide `to remedy`, `to cure`)
   - R, relief: `payment in kind`, `paid in kind`, `pik`, `capitalised interest`, `added to the principal`, `standstill`, `forbearance`, `waiver`, `waived`, `deferred`, `deferral`, `exchange offer`, ...
   - B, boilerplate that must not count (it hides the shorter matches inside it): `capitalised terms`, `unless otherwise defined`, `constitutes a waiver`, `no waiver`, `without prejudice`, `further announcement will be made`, ...
   - Negation: F, X or P with `no`, `not`, `never`, `neither`, `nor`, `without`, `none` or `nothing` among the two words before it (stopping at a word with a digit, so `ISIN No. QZ...` is not a negation): negated F counts as paid wording ("has not failed to pay"); negated P is dropped. G with a negator right before it is dropped ("no Event of Default has occurred").
7. **Block class.** Each rendered line of the block is matched on its own, clause by clause (cut at `.` `;` `:` `?` `!` before a space or the line's end): F, X or G wording in a clause that holds `whether`, `if`, `once`, `when`, `whenever`, `unless`, `until`, `where` or `in case` (not `when due` as a fact: at the clause's end or before `the`, `on`, `in`, `and`, `or`, `under`, `to`, `by`, `of`, `its`, `with`) counts as I (independent review 2). A `.` does not cut before a digit or after an abbreviation (`no`, `sch`, `i.e`, `e.g`, `ltd`, `see`, ...). Words anywhere in the block may only spoil a failure, never complete it:

| Words found | Class |
|---|---|
| F (or X) anywhere, with P, negated F or R anywhere in the block | MIXED |
| F anywhere, with I anywhere in the block | INTENT (an intention or condition beside the failure: decides nothing) |
| F (or X), G (or X) and the coupon date **on one rendered line**, nothing that spoils | FAILURE, unless that line also prints another full date within three words after `due`, `interest`, `coupon` or `payable`, or any full date or month and year earlier than the coupon (MIXED) |
| F, but no line with F, G and the coupon date together | MISSED (missed on the due date, or the line does not say which coupon or that the grace period is over: decides nothing) |
| R (no F) | RELIEF |
| P or negated F (no F, no R) | PAID |
| I only | INTENT |
| none of the tables | NONE |

8. **Page code** over the blocks about this coupon: a block whose ISIN line names two ISINs, or is longer than 600 characters (several notices run together on one rendered line): `N_UNCLASSED`; any NONE: `N_UNCLASSED`; any MIXED: `N_MIXED`; any FAILURE: `FAILURE`, unless a PAID or RELIEF block is also there (`N_MIXED`); INTENT or MISSED blocks do not spoil a failure notice. Otherwise PAID, RELIEF, INTENT or MISSED (first found in that order).
9. **Pages combined** (one or two pages). **Every page must be read.** Kind of each page code: FAILURE; NO_FAILURE (PAID, RELIEF); NOTHING (SILENT, INTENT, MISSED); NO_READING (every `N_` code, including a page that is down or not its publisher's). Any NO_READING page, or FAILURE against NO_FAILURE: **NO_READING**. Else FAILURE if any page is FAILURE, NO_FAILURE if any is NO_FAILURE (the other page must agree or say nothing), NOTHING if every page says nothing. So a dropped page can never let the other page decide, and repeating a reading until one page drops out gains nothing.

The reading's result: `kind`, `isin` and `coupon_date` (the frozen ones when kind is FAILURE or NO_FAILURE, else empty), and the per-page codes.

## Agreement between validators

`validator_fn` checks the leader's result (its page codes must give its kind under rule 9; the ISIN and date must be the frozen ones exactly when the kind needs them; anything malformed is rejected), reads the pages itself, and accepts only if **kind, anchored ISIN and canonical coupon date** are exactly equal. Nothing that moves money is chosen by the model: the kind is computed by code from what the page prints. The model's answer can only make a page unreadable (`N_WRONG_PAGE`, `N_FORMAT`, `N_QUOTE`, `N_INCOMPLETE`), and since rule 9 needs every page read, that makes the whole reading NO_READING; it can never let another page decide. The per-page codes are the leader's, stored in the attempt log for the record only.

## Outcomes and money paths

| State | How it is reached | Money |
|---|---|---|
| OFFERED | `offer` | payout locked |
| WITHDRAWN | seller `cancel` before anyone buys | payout to the seller (once finalized) |
| LAPSED | `settle` at or after `buy_by` with no buyer | payout to the seller (once finalized) |
| ACTIVE | `buy` | premium credited to the seller at once |
| CONFIRMING | first FAILURE reading in the reading period | none yet |
| TRIGGERED | FAILURE again in the confirmation window | payout to the buyer (once finalized) |
| NOT_CONFIRMED | NO_FAILURE in the confirmation window | payout to the seller (once finalized) |
| EXPIRED | `settle` after the reading period (ACTIVE) or after the confirmation window (CONFIRMING) | payout to the seller (once finalized) |

Readings in the reading period that are not FAILURE (NO_FAILURE, NOTHING, NO_READING) bind nothing: anyone may read again. In the confirmation window NOTHING and NO_READING bind nothing; FAILURE and NO_FAILURE decide, and the first decided pair binds.

Every outcome moves the payout from `locked` to `pending` and posts `confirm_outcome(cover_id, hash)` to the contract itself with `on='finalized'` (ReportReader's pattern); the network runs it only after the deciding transaction is finalized, appeals included, and it credits the due amount only if the hash matches the stored outcome and it has not been credited. Premiums and refused payments are credited at once (deterministic transactions, checker v2's pattern). `withdraw` debits the credit and sends it. `totals()`: locked + pending + credited = every wei paid in through `offer` and `buy` and not withdrawn = the contract's balance once withdrawals are finalized.

## Time rules

Every write moves the cover's clock to the transaction's timestamp if that is later; every rule compares the clock (never the node's local time, never calendar logic beyond the frozen UTC minutes) with times frozen at the offer:

- buy: clock < `buy_by`;
- first reading: `grace_end` <= clock < `grace_end + reading_minutes`;
- confirming reading: `first + gap` <= clock < `first + gap + window` (it may run past the reading period);
- settle: LAPSED from `buy_by`; EXPIRED from the reading period's end (ACTIVE) or the window's end (CONFIRMING).

A reading sent after its window returns CLOSED and moves the clock, so a reading stamped earlier but processed later is handled at the later time: once a write stamped after a close has been processed, nothing can land before that close.

## Consensus traps and how each is closed

| Trap | Closed by |
|---|---|
| Two acceptable readings that pay differently (MeterReader v1's rejection) | the money depends only on the kind; validators must agree on it exactly; it is computed by code from the page, not chosen by the model |
| The model invents a notice | quote check on each validator's own copy (`N_QUOTE`) |
| The model leaves out a notice (a "paid" notice beside a failure) | completeness check: every block about this coupon must have been copied (`N_INCOMPLETE`) |
| A notice for another bond of the same issuer | the block's first line must hold the frozen ISIN, check digit verified, as a whole word |
| A failure notice for another coupon date | the coupon date must be printed in the block in an accepted form |
| A notice about two coupons | both dates in one block: the block's words are read together, so paid and failure wording clash (`N_MIXED`) |
| A missed due date, grace period still running | failure wording needs past-tense grace-over wording and the coupon date on its own line (else MISSED, decides nothing); `within the grace period`, `end of the grace period` are not grace-over wording |
| A definition of a default ("failure to pay within the grace period is an Event of Default") or a remedy still open ("may remedy", "if it is not paid", "only if") | INTENT table |
| Words from outside the notice (another coupon's failure plus a line naming this coupon's date; an event of default under another facility; a footer) | they can only spoil: FAILURE needs failure, grace-over and the coupon date on one line; another due date on that line is MIXED |
| A question or condition on the failure's own line ("the Trustee is assessing whether an Event of Default has occurred", "once the grace period has expired", "where ... has not been paid within the grace period") | clause rule: its failure and grace-over wording counts as intent |
| An earlier coupon's failure on the same line as this coupon's date ("failed to pay on 15 September 2026 ...; the next coupon falls on 15 March 2027") | an earlier full date, or month and year, on the failure's line is MIXED |
| Several notices run together on one rendered line | an ISIN line with two ISINs or over 600 characters is `N_UNCLASSED` |
| "will use the grace period", "expects to pay", future tense, conditions | INTENT table: beside failure wording, the block decides nothing |
| "paid within the grace period" | longest match: the paid phrase hides the grace-over phrase inside it |
| PIK, standstill, forbearance, waiver, deferral, exchange | RELIEF table: never a failure; beside failure wording, MIXED |
| Negations ("has not failed to pay", "no Event of Default has occurred") | negation rule; a negated failure counts as paid wording |
| Standard notice boilerplate ("Capitalised terms", "constitutes a waiver", "a further announcement will be made") | BOILERPLATE table hides the shorter matches inside it |
| Planted instruction telling the model to copy nothing | completeness check (`N_INCOMPLETE`): never a decision against the page |
| Planted instruction inside the key line | code reads the whole line, planted words included: paid and failure wording clash (`N_MIXED`) |
| Planted text that tries to close the data block | our markers (and any `=====`) are removed from the page before the prompt is built |
| Wrong page (the issuer's own site, an error page, another publisher) | source anchor in the first 8 lines and the model's `page_kind`, `N_WRONG_PAGE`; a notice URL on the issuer's domain is refused at the offer |
| A long page whose end was cut | refused whole (`N_TOO_LONG`), never read in part |
| One page shows failure, the other says paid | NO_READING |
| One of two pages drops out (down, wrong page, unreadable) | the whole reading is NO_READING: the other page never decides alone |
| A flaky render that drops the notice at confirmation | silence and no reading decide nothing at confirmation; only an affirmative non-failure notice ends the cover early |
| Whoever calls first chooses the outcome | in the reading period only FAILURE binds, and it only opens the confirmation; anyone can read again; the confirmation needs a second reading at least `gap` later |
| A transaction stamped earlier, processed later | the cover's clock never runs back |
| An appeal replaces the deciding execution | credit only through `confirm_outcome` on finality, with the outcome's hash |
| Paying twice | `due` is set once per cover; `confirm_outcome` credits once (`finalized`); `withdraw` debits first |
| A refused payment loses money | `offer` and `buy` never raise; a refusal credits the value back |
