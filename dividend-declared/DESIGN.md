# DividendDeclared: design note (phase 1)

One contract is one tokenized share: its own register, and any number of dividends declared on it. A dividend is paid only after validators have read the company's own announcement page twice, and every field that moves money is computed by code from what the model copied, with exact agreement between validators.

## State

| Field | What it holds |
|---|---|
| `company_name`, `isin`, `issuer` | fixed at creation; the ISIN's check digit is verified; the issuer is the deployer |
| `supply` | total shares, fixed at creation (no minting or burning) |
| `balances` | current balance per address (lower-case hex) |
| `checkpoints`, `checkpoint_count` | balance history per address: `"<addr>:<i>" -> "<time>:<balance>"`, times strictly increasing; two transfers in one second keep one checkpoint with the last balance |
| `clock` | one clock for the contract that never runs backwards: every write moves it to its transaction's time if that is later |
| `dividends` | per id: frozen `terms`, their sha256 `digest`, and `state` (phase, readings, outcome, pool, money moved, finality mark, kept attempts) |
| `claimed` | `"<id>:<addr>" -> credited`: one claim per holder per dividend |
| `claims`, `claims_total` | pull-payment credits not yet withdrawn |
| `locked`, `paid_in`, `withdrawn` | money accounting: `paid_in = locked + credited + withdrawn` always |

## Methods

| Method | Who | What |
|---|---|---|
| `__init__(company_name, isin, holders_json)` | deployer (the issuer) | initial allocation, 1 to 50 holders, different addresses, whole shares above 0, total at most 10^24 |
| `transfer(to, amount)` | a holder | moves shares; checkpoints both sides at the clock |
| `declare_dividend(terms_json)` payable | issuer | freezes the terms, locks the value sent as the deposit. Never raises: any refusal credits the value back to the sender |
| `read(id)` | anyone | the first or the second reading, by phase and time (below) |
| `settle(id)` | anyone | the deadline outcomes: LAPSED, or the first reading stands |
| `confirm_final(id, hash)` | the contract itself only | posted `on="finalized"` by the deciding write; marks the decision finalized if the hash is that decision's |
| `remark(id)` | anyone | posts the finality mark again if it was lost |
| `claim(id)` | a holder at the record time | credits `floor(pool x shares_at_record / supply)`, once |
| `release(id)` | anyone | credits the issuer the deposit above the pool, and the rest of the pool (dust and unclaimed) once every share has claimed or the claim window has closed |
| `withdraw(amount)` | anyone with a credit | sends it; the transfer happens at finality |
| views | | `get_share`, `balance_of`, `balance_at(addr, at)`, `get_dividend`, `get_entitlement`, `get_attempts`, `get_claimable`, `totals`, `get_rules` |

## Frozen terms per dividend

`company_name`, `isin` (copied from the share), `url` (https, public host), `currency` (closed list of 14), `record_date` (YYYY-MM-DD) and `record_time` (UTC minute, on that day, at least 5 minutes after the declaration), `payment_date` and `payment_time` (UTC, after the record time), `confirm_window_minutes` (30 to 90 days) and `claim_window_minutes` (30 minutes to 5 years), and `number_format`: `decimal_separator` (`.` or `,`), `thousands_separator` (`,` `.` space `'` or none, not the decimal separator), `decimals` (0 to 6, exactly as printed). Unknown or missing keys are refused. Derived and stored: `confirm_close = payment_time + confirm window`, `claim_close = confirm_close + claim window`.

## The model's form (it only copies)

```json
{"company_name_on_page": "...", "isin_on_page": "...", "dividend_line": "...", "amount": "...", "record_date": "..."}
```

The prompt names the company, the ISIN and the registered record date (to pick the row in a history table) and says that the page is untrusted data. It never shows the expected amount or the number format.

## What code decides, on each validator's own copy of the page

In this order; the first failure is the outcome.

1. **Page anchors.** The company name is on the page and in the model's copy (whole words); the ISIN is on the page as a 12-character token with a valid check digit, and is the model's copy; the page mentions a dividend. Otherwise `N1_WRONG_PAGE` (or `N2_NO_LINE` for a page with no dividend word).
2. **The line.** The copied line (at least 12 characters, table cell marks ignored) is part of exactly one line of the page (`N2_NO_LINE`, `N2_TWO_ROWS`). From here on the **full page line** is used, never the excerpt, so a copy that leaves out "proposes" does not drop it.
3. A footnote mark glued to a word on the line (seen in the page's HTML) refuses (`N2_FORMAT`). Another valid ISIN on the line (another share class) refuses (`N1_WRONG_PAGE`).
4. **Record date.** The copied date is on the line, parses by the fixed date rules to the registered record date, and is labelled: the nearest `record` or `register` before it is within 80 characters with no other year between (`N2_RECORD_DATE`).
5. **One row.** No other line of the page shows the record date (in any form the date rules read) together with an amount of money (`N2_TWO_ROWS`). This closes history tables with two rows for the date and planted copies of the line.
6. **Status**, by the closed phrase table on the full line (below).
7. **Amount and currency** (not for CANCELLED). The line's amounts of money are the numbers in the registered format with a currency code, symbol or minor unit glued or one space away. Exactly one, or on an AMENDED line exactly "from X to Y" (Y is read); not followed by a scale word (million, m, bn, ...); the line says per share (`per share`, `per ordinary share`, `per unit`, `/share`, `DPS`). The model's copied amount is on the line and holds the same number. Otherwise `N2_AMOUNT`. The number must be printed exactly in the registered format: grouping in threes, exactly `decimals` digits, no leading zeros (`N2_AMOUNT`). The currency comes from the markers: a code or symbol names one currency; `p`/`pence`/`penny` name GBP; `cents`/`c`/`ct` count only if the line also shows exactly one of the currencies that use them; `$` alone names none (`N2_CURRENCY`). The currency must be the registered one.
8. **Stored amount**: an integer in 10^-8 of the currency unit: `value x 10^(8 - decimals)`, or `x 10^(6 - decimals)` for pence or cents. 24.5p and GBP 0.245 are both 24,500,000.

Outcome of a reading: `READ {status, amount, currency, record_date}`, `NOT_DECLARED` (proposed or recommended), or `NO_READING {reason}`. Validators accept only an exactly equal result: kind; for a READ the status, integer amount, currency and record date; for a no reading its reason. A malformed leader result is refused before comparison.

## The phrase table (closed; whole words of each clause of the full line; longest phrase first, a word used once)

Revised after independent review 1; the README's table is the full list. A clause ends at `;` or at a full stop followed by a space and a letter. Distances are in words, numbers not counted.

| Class | Phrases (short) | Counts when |
|---|---|---|
| HELD | postponed, suspended, deferred, delayed, on hold | anywhere: `N2_STATUS` |
| CANCELLED | cancelled, withdrawn, rescinded, revoked ... | see the decision below |
| PROPOSED | proposed, recommended, will be declared, to be declared, will declare, subject to, if, when approved, may (not next to a number), might, could, would, plan, intend, expect, anticipate, forecast, once, pending, conditional, provided ... | anywhere on the line |
| AMENDED | amended, amendment, revised ... | within 6 words of a dividend word in its clause |
| DECLARED | declared, declare, approved, will be paid, was paid, has been paid | within 6 words of a dividend word in its clause; "approved" further away when followed by "by shareholders" / "at the (annual) general meeting" in a clause with a dividend word |
| prior (used up) | previously declared, as proposed, as recommended ... | never |
| negation | not, no (not before a number), never, nor, neither, without, unless, cannot, n't | |

Decision: HELD → `N2_STATUS`. A cancellation word → `N2_NEGATION` if a negation is in the 3 words before it; `N2_STATUS` if any PROPOSED word is on the line, if it has no dividend word within 6 words in its clause, or if a counted DECLARED/AMENDED word is on the line; else CANCELLED. Otherwise: any negation → `N2_NEGATION`; any PROPOSED word → `NOT_DECLARED`; AMENDED; DECLARED; nothing counted → `N2_STATUS`.

Review 2: only the clause holding the labelled record date decides (its DECLARED, AMENDED and CANCELLED words), and it must name one dividend only; distances leave out numbers, words in brackets and "of <amount> per share"; "cancel" is a cancellation word; the full-page limit is 100,000 characters.

Final check: a CANCELLED or AMENDED word in any clause other than the record-date clause, and a DECLARED, AMENDED or CANCELLED word inside brackets, make the line `N2_STATUS`.

Other review-1 rules: a number followed by "per share" or after "DPS" counts as an amount without a currency (no copy can choose between two figures); the record date must be a whole token of the line; a page showing another valid ISIN needs ours on the dividend's line; code checks the whole render (up to 100,000 characters since review 2, longer refused) while the model sees the first 12,000; any error while interpreting is `N2_FORMAT`.

## Date rules (fixed)

Accepted: `2026-11-27`; `27 November 2026`, `27 Nov 2026`, `27th November 2026`, `27-Nov-2026`, `Nov. 27, 2026`; numeric `d/m/y`, `d.m.y`, `d-m-y` or `m/d/y` with a four-digit year last, read only when one of the first two numbers is above 12 or both are equal (`05/12/2026` is refused); `2026/11/27`. A leading weekday must be the right one. Two-digit years and non-English month names are refused.

## Outcomes and money paths

| Phase | Event | Outcome | Money |
|---|---|---|---|
| WAITING_FIRST (from declaration until the payment time) | READ DECLARED or AMENDED with amount > 0 | phase OPEN, A1 stored | nothing yet |
| WAITING_FIRST | READ CANCELLED | **CANCELLED** | deposit to the issuer |
| WAITING_FIRST | NOT_DECLARED, NO_READING, amount 0 | nothing; anyone may read again | none |
| WAITING_FIRST | `settle` at or after the payment time | **LAPSED** | deposit to the issuer |
| OPEN (from the payment time until the confirm window closes) | READ, same amount | **PAY_CONFIRMED** | pool = deposit |
| OPEN | READ, amount A2 different (amended or re-declared) | **PAY_AMENDED** | pool = deposit x min(A2, A1) // A1; the rest to the issuer |
| OPEN | READ CANCELLED | **CANCELLED** | deposit to the issuer |
| OPEN | NOT_DECLARED, NO_READING (page gone, unreadable, changed record date) | nothing; anyone may read again | none |
| OPEN | `settle` at or after the confirm close | **PAY_FIRST_STANDS** | pool = deposit |
| FINAL, finalized | `claim` by a holder at the record time | | floor(pool x shares / supply), once |
| FINAL, finalized | `release` | | deposit - pool at once; pool - paid when every share has claimed or at the claim close; then closed |

Taking the page down at the second reading never claws the dividend back: it is a no reading, and with no decided second reading the first reading stands. Per dividend, at close: paid to holders + back to the issuer = deposit.

## Time rules

- Only each transaction's own timestamp, through the monotonic clock; no write takes a time argument (tested).
- Frozen UTC deadlines per dividend: record time, payment time, confirm close, claim close.
- A transfer stamped at or before the record time counts; one stamped later does not. Once the clock has passed the record time, no write can change the balances at it.
- First reading: `now < payment_time`. Second reading: `payment_time <= now < confirm_close`. A reading stamped before a deadline but processed after a later-stamped write is handled at the later time (tested).
- The first decided reading of each phase binds; nothing replaces it.

## Consensus traps and how each is closed

| Trap | Closed by |
|---|---|
| Two acceptable readings pay differently (the MeterReader rejection) | exact agreement on status, integer amount, currency, record date; all four computed by code |
| The model picks the status | closed phrase table on the full page line, by code |
| The model copies part of a line and leaves out "proposes" | the full page line is used for every check |
| A history table with other periods | the row is anchored on the registered, labelled record date |
| Two rows for the record date (original and restated) | `N2_TWO_ROWS` |
| An amount from a comparative or a total on the line | exactly one amount (or from/to on an amended line); no scale word; per share required |
| `1.000` read as one or a thousand; `24,5` vs `24.5` | registered number format; any other form is no reading |
| Pence vs pounds | fixed minor-unit rule, 10^-2 |
| "cents" of which currency | must be resolved by a code or symbol on the same line |
| `05/12/2026` | refused unless unambiguous |
| A footnote glued to a number (`24.5<sup>1</sup>p` renders `24.51p`) | page HTML read too; such a line refuses |
| Wrong page, another company, another share class | company name, ISIN with check digit, no other ISIN on the line |
| Planted instruction elsewhere on the page | it must carry the record date and an amount to matter, and then `N2_TWO_ROWS` |
| Planted instruction inside the key line | a cancellation word next to "declared" is `N2_STATUS`; a planted amount is a second amount, `N2_AMOUNT`; words alone move nothing |
| Page text that tries to close the data block | delimiters removed from the page before the prompt |
| A malformed or failed leader result | `_check_outcome` raises; the validator votes no |
| Paying on a reading that an appeal later replaces | claims and releases need the decision's finality mark, posted `on="finalized"` with the decision's hash; only the contract can deliver it |
| Paying twice | one claim per holder per dividend; excess and dust released once; closed |
| Refusals losing money | a refused declaration credits the value back; nothing else takes value |
| Whoever calls first chooses the outcome | the outcome is what the page shows; the caller picks only the moment within a window, and readings that decide nothing change nothing |
| The issuer picks the holders | the register is inside the contract; the record time is frozen at least 5 minutes ahead; only holders move shares |

## Limits (stated in the README too)

- The issuer controls its announcement page and could publish a false cancellation or amendment.
- The deposit is the dividend's cash in test GEN; the contract does not convert currencies or check that the deposit matches the announced amount times the shares. The amount read matters when it changes.
- A changed record date or currency at the second reading is a no reading, so the first reading stands.
- The printed payment date is not read; the registered payment time schedules the second reading.
- Status words must be on the dividend's own line; a paragraph with several dividends on one rendered line is refused, not split.
- English month names and phrase table only.
- Holders who do not claim before the claim window closes lose their share to the issuer (a registered term).
