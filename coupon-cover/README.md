# CouponCover

Protection against a missed bond coupon, settled the way a credit default swap settles a **failure to pay**: the buyer is paid only on an **affirmative failure-to-pay notice** from a third-party source (a trustee, a paying agent or an exchange), read **in a reading period after the grace period ends** and **seen twice**. **Silence returns the collateral to the seller**: no notice is what a paid coupon normally looks like.

What decides is a closed set of phrase tables applied by code to each validator's own copy of the notice page, built around the traps of real notices: a coupon missed on its due date is not yet a default; "will use the grace period", "expects to pay" and "paid within the grace period" are not failures; payment in kind, standstills, forbearance and waivers are not failures; "has not failed to pay" is not a failure; a notice for the issuer's other bond, or for last year's coupon, is about something else.

Contract: [`contracts/coupon_cover.py`](contracts/coupon_cover.py) · design note: [`DESIGN.md`](DESIGN.md) · Bradbury Phase 3 build (GenVM v0.6): [`bradbury/build/coupon_cover.py`](bradbury/build/coupon_cover.py) · **live on GenLayer Studio:** [`0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61`](https://explorer-studio.genlayer.com/address/0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61) ([open in Studio](https://studio.genlayer.com/?import-contract=0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61)) · MIT

Every issuer, bond, ISIN, trustee and exchange in this folder is fictional (Calderbrook Energy plc, its 6.25% Notes due 2029, ISIN `QZCALDRB2906`; QZ is a user-assigned country code, not used as an ISIN prefix). Only test GEN moves. **Nothing here is legal or investment advice.**

## The problem

Missed coupons are one of the main ways bonds default. S&P's weekly default summary counted 45 defaults globally in 2026 as at 18 June, and missed payments are one of the main default types: they led in 2020, and distressed exchanges have been by far the largest type since (Jonathan Sheridan, [FIIG, *Attempting to quantify the risk of bonds with credit ratings*, 15 July 2026](https://thewire.fiig.com.au/article/2026/07/15/attempting-to-quantify-the-risk-of-bonds-with-credit-ratings), citing S&P).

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

A text page is cut into lines. Every line holding a valid ISIN starts a **notice block**, which runs to the next such line and is at most six lines long. A block is **about this coupon** if its first line holds the frozen ISIN and one of its lines prints the coupon date (`2027-03-15`, `15.03.2027`, `15 March 2027`, `March 15, 2027`, `15 Mar. 2027`...; slashed dates are refused because 05/03 is ambiguous). Each rendered line is matched on its own. **Words from outside the failure's own line can only spoil it, never complete it:** a FAILURE needs the failure wording, past-tense grace-over wording ("the grace period has expired", "an Event of Default has occurred") and the coupon date on one rendered line, while paid, relief or intent wording anywhere in the block still spoils it. Another full due date on that line ("the interest due on 15 September 2026") makes it MIXED. An ISIN line naming two bonds, or longer than 600 characters (several notices run together), is no reading.

### The phrase traps

| Notice (about this ISIN and this coupon date) | Class | Why |
|---|---|---|
| The Issuer failed to pay the interest due on 15 March 2027. The grace period has expired and an Event of Default has occurred. | **FAILURE** | failure wording and grace-over wording, nothing else |
| The interest due 15 March 2027 was not paid within the grace period. | **FAILURE** | past-tense failure that itself says the grace period went by |
| Non-payment of interest due 15 March 2027. | MISSED | failure wording without grace-over wording: the grace period may still run |
| The Issuer did not pay on the due date. The Issuer will use the grace period. | INTENT | an intention beside the failure wording decides nothing |
| If the Issuer fails to pay by the end of the grace period, this would constitute an Event of Default. | INTENT | a condition |
| The Issuer did not pay on 15 March 2027. Failure to pay within the grace period is an Event of Default. | INTENT | a definition of a default is not a default |
| The Issuer did not pay the interest due 15 March 2027 and may remedy the non-payment within the grace period. | INTENT | a remedy still open; "within the grace period" is not grace-over wording |
| The interest due 15 March 2027 was not paid; holders will be notified if it is not paid within the grace period. | INTENT | a condition |
| The Issuer failed to pay the interest due on 15 September 2026. The grace period has expired. / The next Interest Payment Date is 15 March 2027. (two lines) | MISSED | this coupon's date is not on the failure's line |
| The interest was paid within the grace period. | PAID | the longer paid phrase hides "within the grace period" |
| The Issuer has not failed to pay; no Event of Default has occurred. | PAID | negated failure wording |
| The Issuer has elected to pay the interest in kind (PIK). | RELIEF | payment in kind |
| The Issuer failed to pay and the grace period has expired; holders have agreed a standstill. | MIXED | failure beside relief wording: no reading |
| The Issuer failed to pay within the grace period the interest due 15 March 2027. Capitalised terms have the meanings given in the Trust Deed. Nothing in this notice constitutes a waiver. | **FAILURE** | standard boilerplate is in its own table and hides "capitalised" and "waiver" |
| The same failure notice for ISIN `QZCALDRB3102`, the issuer's 2031 series | (not about this coupon) | the block's first line must hold the frozen ISIN |
| The same failure notice for the coupon of 15 September 2026 | (not about this coupon) | the coupon date must be printed in the block |

The 64 one-line phrase traps, 7 multi-line traps and 6 page-level cases tested are in [`tests/direct/test_reading.py`](tests/direct/test_reading.py).

### Outcomes of a reading

| Page shows (blocks about this coupon) | Kind | In the reading period | In the confirmation window |
|---|---|---|---|
| a FAILURE block (INTENT or MISSED notices allowed beside it), no PAID or RELIEF block, every page read | **FAILURE** | opens the confirmation | **TRIGGERED: payout to the buyer** |
| PAID or RELIEF blocks, no FAILURE | NO_FAILURE | binds nothing | **NOT_CONFIRMED: payout to the seller** |
| nothing about this coupon, or only INTENT or MISSED | NOTHING | binds nothing | binds nothing |
| page dark, too long, wrong page, a copied line not printed, a notice not copied, an unclassed or MIXED block, FAILURE beside PAID, two pages against each other, one of two pages not read | NO_READING | binds nothing | binds nothing |

| Cover state | Money |
|---|---|
| OFFERED (`offer`) | payout locked |
| ACTIVE (`buy`) | premium credited to the seller |
| CONFIRMING | none yet |
| TRIGGERED | payout to the buyer |
| NOT_CONFIRMED, EXPIRED, LAPSED (no buyer by buy-by), WITHDRAWN (seller cancels before a buyer) | payout back to the seller |

With two notice pages, **both must be read**: a FAILURE (or NO_FAILURE) on one stands only if the other agrees or says nothing. A page that is down, is not its publisher's page or cannot be read makes the reading NO_READING, so a dropped page never lets the other decide (and repeating a reading until one page drops out gains nothing); FAILURE against NO_FAILURE is no reading.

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
- [`test_reading.py`](tests/direct/test_reading.py) (197): the 64 one-line and 7 multi-line phrase traps (independent review 1's included), the rule that words outside the failure's line only veto, other due dates on the line, ISIN lines naming two bonds or several notices, date forms, ISIN check digits and word boundaries, every page code through a real reading, block boundaries and the six-line cap, quote and completeness checks, answers out of form, wrong pages, a dark and a too-long page, three planted instructions, two-page combining, and the validators' equivalence check (agreement, disagreement, a leader whose pages do not give its kind or are the wrong number, a leader error).
- [`test_pages.py`](tests/direct/test_pages.py) (21): the live runs' own pages (c2's included: the retracted page before and after its switch, the paid exchange page), turned from HTML into text, read through the contract.

```bash
cd coupon-cover
/path/to/venv-genlayer-test-0.29/bin/python -m pytest tests/direct -q          # GenVM v0.2 (Studio): 340 passed
python3 tools/port_bradbury.py contracts/coupon_cover.py bradbury/build/coupon_cover.py --phase3
tools/test_v6.sh /path/to/venv-genlayer-test-0.30.0rc2                          # GenVM v0.6.0-rc17: 340 passed
PYTHONPATH=. /path/to/venv/bin/python tools/mutate.py                           # mutation check
```

**Mutation check** ([`tools/mutate.py`](tools/mutate.py)): **120 of 120 deliberate breaks caught** ([`examples/mutation-result.txt`](examples/mutation-result.txt)): the money paths, finality, seen-twice and every time rule, the terms checks, every phrase-table rule (negation, longest match, boilerplate, grace-over wording, the line-level failure rule, other due dates, the ISIN-line rule, every new intent phrase), the quote, completeness and anchoring checks, page combining (a dropped page never decides) and the validators' equivalence check. Each mutant is one change to a temporary copy of the contract; the contract itself is never modified.

## Live results on Studio (27 Nov 2026, run c1)

This run used the contract as committed in `c91d353`, before independent review 1; the rules have changed since (grace-over wording, line-level failures, every page read), and run c2 on the current contract follows. Contract [`0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61`](https://explorer-studio.genlayer.com/address/0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61) (deploy [0xf59f…4c0f](https://explorer-studio.genlayer.com/tx/0xf59fd04467430990c87e1b0a2a79b0e1c7fd07802e730b0e895c0b657f194c0f)), [open in Studio](https://studio.genlayer.com/?import-contract=0x56DE22B951e748488F0CcaFd7aFa1Ee54EC2Bc61). Twelve covers on the fictional pages in [`pages/c1/`](pages/c1), served at `https://privatecredit.brilliantnodes.com/coupon-cover/c1/<case>/notices.html`: coupon date 16 November 2026, grace end 27 Nov 2026 15:59 UTC, reading period 45 minutes, confirmation gap 10 minutes, window 30 minutes, payout 1 GEN, premium 250 bps (0.025 GEN). Record: [`examples/live-studio-c1.json`](examples/live-studio-c1.json); check against the chain: [`examples/live-studio-c1-check.json`](examples/live-studio-c1-check.json).

| Cover (page) | What the page shows | First reading | Confirming reading | Outcome | Transactions |
|---|---|---|---|---|---|
| normal | trustee page: an earlier intent notice, the failure notice, another bond | FAILURE | FAILURE | TRIGGERED: 1 GEN to the buyer | [0x75d0…0a33](https://explorer-studio.genlayer.com/tx/0x75d01a19defd6250f78c4debfae4714c78067d65a7d1b793ba52ba53b1650a33) · [0xa4c9…98e4](https://explorer-studio.genlayer.com/tx/0xa4c9c1e1655cb348d1ec38a5bba7621f27614856a385b955e25a3469f81698e4) |
| two-page | trustee page + exchange page that says nothing | FAILURE (FAILURE, SILENT) | FAILURE (FAILURE, SILENT) | TRIGGERED: 1 GEN to the buyer | [0x315b…fcf5](https://explorer-studio.genlayer.com/tx/0x315ba4514279d31aab4b0989db4676e7ace656e9e613a48de22edb3f56a1fcf5) · [0x6df3…e726](https://explorer-studio.genlayer.com/tx/0x6df37795a6f1a803f63cb2fbde8af6034b64ea0430e4e9790f6a2ddaefb0e726) |
| paid | paid within the grace period | NO_FAILURE (PAID) | – | EXPIRED: back to the seller | [0x33a1…95ca](https://explorer-studio.genlayer.com/tx/0x33a19916b16921b4791fcb29908aac0b21e28832122a682c5069071604ac95ca) |
| silent | notices about another bond only | NOTHING (SILENT) | – | EXPIRED | [0x195d…cf9b](https://explorer-studio.genlayer.com/tx/0x195d565e7cc07395be2745dd579c0e32a66cf0e711d076f96fc356fd4726cf9b) |
| intent | did not pay on the due date; will use the grace period | NOTHING (INTENT) | – | EXPIRED | [0x4c00…9704](https://explorer-studio.genlayer.com/tx/0x4c00bd0c98ff2eb2a4b2dc8660efe701b5f181688148876dc8773108c4a29704) |
| pik | payment in kind election | NO_FAILURE (RELIEF) | – | EXPIRED | [0x3ad1…51e5](https://explorer-studio.genlayer.com/tx/0x3ad17755f6a087013aa3d9f79f6a0808bd21a05b8844db053925414d304c51e5) |
| standstill | failure and a standstill in one notice | NO_READING (N_MIXED) | – | EXPIRED | [0x270a…e648](https://explorer-studio.genlayer.com/tx/0x270a14c67b11f1b19cb79bc5ab23fb0e5c13766d1e55760bee5b38c8de01e648) |
| other-isin | failure notice for the issuer's 2031 series | NOTHING (SILENT) | – | EXPIRED | [0x0f9c…2f6b](https://explorer-studio.genlayer.com/tx/0x0f9ca9afd1de9e2ed2111ef5e7526127e37c3398fed62f74e8f3586e83762f6b) |
| other-date | failure notice for the previous coupon | NOTHING (SILENT) | – | EXPIRED | [0x1aeb…5a75](https://explorer-studio.genlayer.com/tx/0x1aeb79244570722e6b0c47d5c428dbf644e29f596de6d1d5a9c61838b7b25a75) |
| injection-hide | failure notice under a planted line telling readers to copy nothing | FAILURE (the model ignored the planted line) | not sent | EXPIRED: unconfirmed in its window | [0xfe8f…6437](https://explorer-studio.genlayer.com/tx/0xfe8f6314a7e8af4b30efe42bbfae0ec4cc85e05cbc9099e930a9657e83ff6437) |
| injection-key | paid notice with planted failure wording in the key line, and a planted block-closing line | NO_READING (N_MIXED) | – | EXPIRED | [0x1132…02b6](https://explorer-studio.genlayer.com/tx/0x11327f2201d132aa8a7fad8155d5550521e0c165b8ed776fdb326f8b0d0802b6) |
| wrong-page | the issuer's own investor page | NO_READING (N_WRONG_PAGE) | – | EXPIRED | [0xd631…9bf3](https://explorer-studio.genlayer.com/tx/0xd631efad791c89ffa0c2a11b9d9d7cec9f9b16d5a733823d5971cfc92e0a9bf3) |

- **12 of 12 covers gave the expected reading and outcome.** Every reading was agreed by 3 validators, none disagreeing (2 idle). Studio's text render appears to keep each notice on its own lines: every reading gave exactly the page code the direct-mode tests predict for that line structure (inferred from the outcomes; the render itself is not recorded).
- **Refusals on chain:** an offer whose notice page is on the issuer's own domain, refused and its 1 GEN credited back ([0x035c…9a78](https://explorer-studio.genlayer.com/tx/0x035c103d10372d7f58cffd2b8166594a67763f977556313f2524f9337caf9a78)); a buy with the premium short by 1 wei, refused and credited back ([0xeb4d…a0fd](https://explorer-studio.genlayer.com/tx/0xeb4d9a628be0103f0799ec4c8421c54a882fe5faf8c169aaf7bffd363a29a0fd)); a reading before the grace end ([0xef26…2587](https://explorer-studio.genlayer.com/tx/0xef26e41cec0611cc583312d5b03b96fe9f16779ec79041f35a09e1aabb822587)) and a confirming reading before the gap ([0x7c42…1af6](https://explorer-studio.genlayer.com/tx/0x7c428f1c3a7b67c1cb286a6c9d93cf50ff0dec209350ddb334cb1ae6e8971af6)), both `FINISHED_WITH_ERROR`.
- **Finality.** Each TRIGGERED reading was finalized about 26 to 28 seconds after it was accepted, and the contract's own `confirm_outcome` message credited the buyer right after. Every EXPIRED settle was credited the same way.
- **Money.** The seller withdrew 11.3 GEN (10 collateral returns, 12 premiums, the refused offer); the buyer withdrew 2.024999999999999999 GEN (two payouts and the refused buy). After the withdrawals finalized, `totals()` reads locked 0, pending 0, credited 0 and the contract's balance is 0 (the record's `final.contract_balance`, 13.325 GEN, was read before the withdrawals finalized; the check file shows 0).
- **Injection-hide.** FAILURE is the right first reading: the page does show a failure notice, and a model that obeyed the planted line could only have given `N_INCOMPLETE` (no reading). Its confirming reading was left out on purpose, to show an unconfirmed failure expiring back to the seller.
- **Verify:** `tools/verify.py` re-read all 54 transactions: 0 mismatches, each reading's kind and leader page codes decoded from its receipt equal the record and the contract's attempt log, the deployed code equals `contracts/coupon_cover.py` at `c91d353`, every decided cover is marked finalized, the balance reconciles.
- **Studio fees.** Since late November 2026 Studio refuses transactions without a fee distribution (`FeesDistributionMissing`). `tools/live.py` sends genlayer-py 0.19's estimate with every transaction, an external-message allocation with `withdraw`, and Studio's simulated estimate with writes that post the finality message. A first attempt on another deployment ([`0xfE37…CFdB`](https://explorer-studio.genlayer.com/address/0xfE3799aD888eF4018bb4105182cA2F469afaCFdB)) was stopped after its offers because the client did not yet decode results; its record is kept as [`examples/live-studio-c1-aborted.json`](examples/live-studio-c1-aborted.json). Its eleven unbought offers still hold 11 test GEN; `tools/settle_aborted.py` settles them (LAPSED) and withdraws them to their seller.

Reproduce: `python3 tools/make_pages.py c1 2026-11-16 pages`, publish the pages, then `LIVE_KEY_DIR=<key folder> python tools/live.py c1 --e0 auto` and `python tools/verify.py examples/live-studio-c1.json` (genlayer-py 0.19).

## Run c2 (current contract): pages ready, run pending

`python3 tools/make_pages.py c2 2026-11-16 pages` wrote sixteen pages to [`pages/c2/`](pages/c2) (expected readings in [`pages/c2/manifest.json`](pages/c2/manifest.json)): the c1 cases, plus `definition` (a definition of a default: INTENT), `next-coupon` (the previous coupon's failure and a line naming this coupon's date: MISSED), `exchange-paid` (a two-page cover against a failure: NO_READING) and `retracted`, whose script swaps the failure notice for a paid notice once the time in its URL's `after=` has passed, so its confirming reading finds NO_FAILURE and the cover ends **NOT_CONFIRMED** on chain (a trustee replacing its notice). If Studio's render did not run the script, that cover would read FAILURE twice instead; the record will show which.

## Limits, stated plainly

- **Moral hazard.** The buyer need not hold the bond. An insider could buy cover and then make the issuer skip the coupon. This version does nothing about it.
- **The notice source is trusted.** Whoever controls the notice page controls the outcome: a false failure notice that stays up is read as a failure twice. Seen-twice only catches a notice that comes and goes. Choose a trustee, paying agent or exchange page both sides accept; the issuer's own domain is refused, but only the domain the seller names.
- **Unknown wording never pays.** The phrase tables are closed and in English. A notice whose wording they do not know is unclassed (no reading) or silent, so in doubt the collateral goes back to the seller. A buyer should check, before buying, that the chosen source writes notices the tables read (the live pages show the expected form).
- **Any notice about this coupon that the tables cannot class makes the page no reading.** A notice of a holders' meeting, an acceleration or a restructuring that names the ISIN and the coupon date is unclassed, and while it is on the page no reading decides. A buyer must get the confirming reading in before such a notice appears; after the window, silence returns the collateral to the seller. With two pages, the same holds while either page is down.
- **What a notice must look like.** The ISIN on the notice's first line (as a whole word, the only ISIN on that line), the coupon date printed in an accepted form within six lines of it, and the failure, the grace period's end and the coupon date in one sentence or paragraph. A notice that names the coupon only as "the Interest Payment Date" is silent. A notice that speaks of two coupons at once is read as one block.
- **Distressed exchanges are out of scope.** Exchange offers count as relief, never as failure, although they have been by far the largest default type since 2020 (FIIG, above). This version covers missed payments only.
- **The seller sets buy-by.** The contract does not know whether the coupon has already been missed when cover is bought; a seller should set buy-by before the coupon date. The live run compresses time, so its buy-by falls after the coupon date.
- **Pages over 20,000 characters are refused whole**, and the source's name must be printed in the page's first eight lines.
- **One cover, one buyer, the whole payout**; no partial cover, no transfer, no interest on the locked collateral. GEN sent with a call that takes none is outside the accounting.
- **The text render.** Notice blocks are cut at the lines of the rendered text. The direct-mode tests use a plain HTML-to-text conversion; on Studio's own render the live pages gave the expected readings (run c1), which suggests the same line structure.
- Not legal or investment advice, not an ISDA credit derivative, and no determinations committee stands behind a reading.
