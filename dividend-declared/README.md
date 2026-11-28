# DividendDeclared

A GenLayer Intelligent Contract that **runs a cash dividend on a tokenized share**: its own share register with a balance history, a record date frozen in UTC, and a payout that happens only after validators have read the company's own dividend announcement, twice, with fixed rules for an amended or cancelled dividend.

Contract: [`contracts/dividend_declared.py`](contracts/dividend_declared.py) · design note: [`DESIGN.md`](DESIGN.md) · tests: [`tests/direct/`](tests/direct/) · MIT. Every company, ISIN and figure here is fictional (ISINs use the user-assigned prefix `ZZ`, which names no country, and pass the check digit); only test GEN moves. Nothing here is legal or investment advice.

**Live on GenLayer Studio:** contract [`0x9Eaa96D79C1a8fD70972b9261eD91A1E09948818`](https://studio.genlayer.com/?import-contract=0x9Eaa96D79C1a8fD70972b9261eD91A1E09948818) (open in Studio), run s4 on 28 Nov 2026, the current contract after two independent reviews and a final check (deployed code byte-identical to [`contracts/dividend_declared.py`](contracts/dividend_declared.py), sha256 `75c5eade…6fba`): 5 dividends, all 5 ended as their pages were built to, every step by the script; see [Live results](#live-results-on-studio-run-s4). Earlier runs on earlier versions of the contract are kept below it: s3 (`0x3109aA970B00536FFF9bC73589F3Af8d267b9833`, review 2), s2 (review 1) and s1 (phase 1).

## The problem

A listed company announces a dividend: an amount per share, a record date, a payment date. Holders on the register at the record date are paid on the payment date. Between the two, the dividend can be amended (a corrected amount) or cancelled (the board withdraws it). For a tokenized share, three things go wrong if the token contract simply trusts the issuer:

- **The issuer picks the holders.** If the issuer uploads "the holders at the record date", it decides who is paid.
- **Someone keys in the amount.** The figure, the currency and whether the dividend is *declared* or only *proposed* come from a page a person reads.
- **Changes after the first announcement.** An amendment or cancellation must change the payout by fixed rules, and taking the page down must not claw the money back.

## How it works

1. **The register.** The contract is the share register: balances and transfers are inside it, with a balance history (checkpoints) per address. The initial allocation is fixed at creation; after that only holders move shares. `balance_at(address, t)` gives the balance after every transfer stamped at or before `t`.
2. **Declare.** The issuer calls `declare_dividend(terms_json)` and sends the dividend's cash as the deposit (test GEN). The terms are frozen: company name and ISIN (check digit verified at creation), the announcement page, the expected currency, the record date and a record time in UTC (at least 5 minutes ahead), the payment date and time in UTC, the confirm and claim windows, and **how the page prints numbers** (decimal separator, thousands separator, number of printed decimals). A refused declaration credits the deposit back.
3. **First reading** (`read`, anyone, before the payment time). Each validator renders the page; its model only **copies** the dividend's line, its amount and its record date as printed. Code decides everything else on that validator's own copy (below). DECLARED (or AMENDED) opens the payment with amount A1; CANCELLED ends it; PROPOSED or RECOMMENDED decides nothing.
4. **Second reading** (`read`, anyone, from the payment time until the confirm window closes). Same amount: PAY_CONFIRMED. Another amount A2: PAY_AMENDED. CANCELLED: the deposit goes back. A reading that decides nothing (page gone, unreadable, proposed again) changes nothing; if no second reading decides before the window closes, `settle` makes **the first reading stand**. Taking the page down cannot claw a dividend back.
5. **Pay.** Once the deciding transaction is finalized on the network, each holder calls `claim` and is credited `floor(pool x shares at the record time / all shares)`; `withdraw` sends it. `release` credits the issuer the deposit above the pool at once, and the rounding dust (and anything unclaimed) when every share has claimed or the claim window closes.

### What code checks on each validator's own page

| Check | Rule |
|---|---|
| Right page | the company name (whole words) and the ISIN (a 12-character token with a valid check digit) are printed on the page and in the model's copy; no other ISIN on the dividend's line; if the page shows another valid ISIN (another share class), the dividend's line must print ours |
| Right line | the copied line is part of exactly one line of the page; every later check uses that **full** line, so a copy that leaves out "proposes" changes nothing |
| Right row | the registered record date is on the line as a whole date (not inside "17 December" for 7 December), labelled (`record date`, `on the register`: the nearest label before it, with no other year between); no other line shows that date with an amount (a history table with two rows for the date refuses) |
| Status | a closed phrase table on the line, clause by clause (next table) |
| Amount | exactly one amount on the line (on an amended line, exactly "from X to Y"); a number followed by "per share" or after "DPS" counts as an amount even with no currency, so "24.5 per share (2025: 22.0p)" is refused whichever number is copied; not a total (no million, m, bn after it); stated per share; printed exactly in the registered format. `24.5p` and `GBP 0.245` are both 24,500,000 x 10^-8 GBP |
| Currency | a code or symbol names one currency; `p`, `pence` name GBP; `cents` or `c` count only if the line shows exactly one currency that uses them; `$` alone names none, and this also refuses `$0.245 (USD)`: write `US$0.245` or `USD 0.245` |
| Dates | `2026-11-27`, `27 November 2026`, `27th Nov 2026`, `November 27, 2026`, `27/11/2026` (one number above 12), `2026/11/27`; `05/12/2026` is refused (5 December or May 12); a weekday must be the right one; two-digit years refused |

### The phrase table (closed; applied by code to the full line, clause by clause)

A clause ends at `;` or at a full stop followed by a space and a letter (`24.5p`, `No. 47`, `Nov. 27` do not end one). **Only the clause that holds the labelled record date decides**: its DECLARED, AMENDED and CANCELLED words count, and it must name one dividend only (else `N2_STATUS`), so another dividend's status on the same line ("...; last year's special dividend was withdrawn", "unlike the interim dividend, which was cancelled") decides nothing. HELD, PROPOSED and negation words count anywhere on the line, since they can only refuse. **A cancellation or amendment word in any other clause refuses the line** (`N2_STATUS`: it may be this dividend's own, "...; it has since been cancelled"), and so does **a status word in brackets** ("(share buyback programme withdrawn)"); a declaration word in another clause is ignored. Distances are in words, leaving out numbers, words in brackets ("(record date 27 November 2026)") and the span "of <amount> per share".

| Class | Phrases | Effect |
|---|---|---|
| HELD | postponed, suspended, deferred, delayed (and -s forms), on hold | anywhere on the line: no reading (`N2_STATUS`) |
| CANCELLED | cancelled, canceled, cancel, cancels, cancellation, withdrawn, withdraws, withdrew, rescinded, revoked | a cancellation only if: no negation in the three words before it (else `N2_NEGATION`: "has not been cancelled"); no proposal, future or conditional word anywhere on the line (else `N2_STATUS`: "will be cancelled if ...", "may be withdrawn"); a dividend word within six words of it in its clause (else `N2_STATUS`: "the share buyback has been withdrawn"); and no counted DECLARED or AMENDED word (else `N2_STATUS`) |
| PROPOSED | proposed, proposes, recommended, recommends, will be declared, to be declared, shall be declared, will declare, to be approved, when approved, upon approval, subject to, if, may (not next to a number: "27 May 2026" is a date), might, could, would, plan(s, ned), intend(s, ed), intention, expect(s, ed), anticipate(s, d), forecast(s), once, pending, conditional(ly), provided | **not declared**: decides nothing, whatever else the line says |
| AMENDED | amended, amends, amendment, revised, revises | counts only within six words of a dividend word in its clause; wins over DECLARED |
| DECLARED | declared, declares, declare, approved, will be paid, was paid, were paid, has been paid | counts only within six words of a dividend word in its clause; "approved" further away counts when its clause says by whom ("by shareholders", "at the general meeting") |
| words that refer back | previously declared, already declared, as proposed, as recommended ... | count for nothing ("approved as proposed" is declared) |
| negation | not, no (except "Dividend No. 47"), never, nor, without, unless, cannot, n't | no reading |

"payable" is deliberately not on the table: "payable on 15 December if approved" is a proposal. A table row needs a dividend word near its status cell ("Final dividend 2026 \| declared \| 24.5p per share ...").

## Outcomes

| Reading | Kind · reason | Effect |
|---|---|---|
| any | `READ` DECLARED / AMENDED | first: opens the payment (amount > 0); second: confirms or amends |
| any | `READ` CANCELLED | the deposit back to the issuer |
| any | `NOT_DECLARED` | proposed or recommended: nothing |
| any | `NO_READING` · `N1_PAGE_DARK` | empty page or fetch error |
| any | `N1_WRONG_PAGE` | another company, the ISIN not printed or not copied, another share class's line, a 404 page |
| any | `N2_NO_LINE` | the copied line is not on the page; not a dividend page |
| any | `N2_TWO_ROWS` | the copy matches several lines; another line shows the record date with an amount (history tables, planted copies) |
| any | `N2_RECORD_DATE` | missing, not the registered date, ambiguous, unlabelled, wrong weekday |
| any | `N2_STATUS` / `N2_NEGATION` | no class, conflicting classes, or a negation |
| any | `N2_AMOUNT` / `N2_CURRENCY` | not exactly one per-share amount in the registered format; another or unresolved currency |
| any | `N2_FORMAT` | the model's answer is not JSON; a footnote mark glued to the line (`24.5<sup>1</sup>p` renders `24.51p`) |

| Dividend outcome | When | Holders get | Issuer gets back |
|---|---|---|---|
| `PAY_CONFIRMED` | second reading, same amount | the deposit, pro rata | rounding dust |
| `PAY_AMENDED` | second reading, amount A2 | deposit x min(A2, A1) / A1, pro rata | the rest, and dust |
| `PAY_FIRST_STANDS` | no decided second reading by the confirm close | the deposit, pro rata | rounding dust |
| `CANCELLED` | a cancellation read at either reading | nothing | the deposit |
| `LAPSED` | no decided first reading by the payment time | nothing | the deposit |

Unclaimed shares of the pool go back to the issuer when the claim window (a registered term) closes.

## How consensus binds the money

- **The model only copies; code decides.** The stored reading is four fields: status, an integer amount in 10^-8 of the currency unit, the currency and the record date. All four are computed by plain Python from the model's copy and the validator's own rendering of the page, with closed tables and integer arithmetic.
- **Exact agreement.** A validator accepts the leader's result only if the kind and, for a reading, all four fields are identical to its own (for a no reading, the same reason). A malformed leader result is refused before comparison. There is no tolerance, so two acceptable readings cannot pay differently (the reason a steward rejected our MeterReader v1).
- **Seen twice.** Money moves only on two readings of the same page (opening, then confirming, amending or cancelling), or on one reading and a deadline that no decided reading met.
- **First decided reading binds.** Readings that decide nothing change nothing. The caller can only choose when to read within a window; what is stored is what the page shows.
- **Finality.** The deciding write posts `confirm_final(id, hash)` to the contract itself with `on="finalized"`; the network runs it only once that transaction is finalized, appeals included, and only the contract can send it (ReportReader's `finalized` marker). Claims and releases wait for it. Withdrawals are transfers sent at finality (as in Launch Claim Checker v2).
- **Pull payments, nothing twice.** One claim per holder per dividend; the issuer's excess and dust released once; `totals()` shows `locked + credited` = what the contract holds once withdrawals are finalized, and `paid_in = locked + credited + withdrawn`.
- **Time.** One clock per contract that never runs backwards; every write moves it to its transaction's time if later. Record time, payment time, confirm close and claim close are frozen UTC timestamps. No write takes a time argument (tested).

## What is new compared with ReportReader, RuleCheck and MeterReader

| | ReportReader | RuleCheck | MeterReader | **DividendDeclared** |
|---|---|---|---|---|
| What is read | figures in a periodic report (a "distribution per unit" can be one figure) | facts on explorer pages | a hashrate meter | a dividend announcement: status, amount, currency, record date |
| Who is paid | a separate consumer contract | a gate | a consumer | **its own share register** with balance history; payout by balance at the frozen record time |
| Status wording | draft / final | rules | none | closed phrase table: declared, proposed (not declared), amended, cancelled, with negation and refer-back words |
| Changes over time | one official reading per period | one check | one reading per window | **two readings with fixed rules**: confirm, amend (A2/A1 capped at 1), cancel; page gone keeps the first |
| Number formats | dot decimals only; refuses `12.450` and decimal commas | n/a | n/a | **registered per dividend**: decimal and thousands separators, exact printed decimals; pence and cents by a fixed rule |
| Money | escrow in the consumer | none | none | deposit, pro-rata claims, dust and unclaimed back to the issuer, refunds, withdraw |

The logged-in portal scan of 4,327 accepted entries (2,000 newest Projects, 2,000 newest ICs, 327 Milestones) found **0** entries on dividends or record dates. Our accepted ReportReader can read "a distribution per unit" as a figure; DividendDeclared is different in kind: it **runs the corporate action** (the register, the record date, the declared/proposed distinction, amendment and cancellation, and the payout).

## Limits, stated plainly

- **The issuer controls its announcement page.** It could publish a false amendment or cancellation and get the deposit back; the contract reads the page, it cannot know the truth behind it. The register stops the issuer choosing holders; it does not stop the issuer misreporting.
- **The deposit is the dividend's cash.** The contract does not convert currencies or check that the deposit equals the announced amount times the shares; holders get the deposit pro rata. The amount read matters when it changes.
- A changed record date or currency at the second reading is a no reading, so the first reading stands. The printed payment date is not read; the registered payment time schedules the second reading.
- Status words must be on the dividend's own line. A paragraph that renders as one line with several amounts (a comparative "(2025: 22.0p)", a yearly total) is refused, not guessed. A table whose rows carry no currency marker is not read.
- A cancellation is read only when it is plain: the cancellation word near a dividend word, with no negation just before it and no conditional or future word on the line. Anything else is a no reading.
- **At the second reading, anything that is not a decided reading pays the holders in full** once the confirm window closes: the page taken down, a render that fails, a transaction Studio cancels (as happened to the history page in run s1), an amendment written in another order ("amended to 20.0p from 24.5p" is `N2_AMOUNT`), a postponement, a cancellation printed on another line than the dividend's. And if the page changes inside the confirm window, whoever reads first decides between the two versions. In real use, register a confirm window of days, and an issuer must have any amendment or cancellation on the page by the payment time.
- The code checks the whole rendered page (up to 100,000 characters; a longer page is refused), while the model sees its first 12,000 characters: a dividend line further down cannot be copied, and is a no reading.
- **Any other valid ISIN anywhere on the page** (another share class, or a bond's ISIN in a footer) refuses the page unless the dividend's own line prints ours.
- **"if", "may", "subject to", "once", "provided" and the other proposal words anywhere on the line make it not declared**: "declared, subject to withholding tax" is NOT_DECLARED, and if the page keeps that wording the dividend lapses and the deposit goes back to the issuer.
- Some real cancellation wordings are no readings, not cancellations: "the Board has resolved not to pay the final dividend" and "will no longer pay" are `N2_NEGATION`; a cancellation whose dividend word is more than six words away (after leaving out brackets and the amount) is `N2_STATUS`. At the second reading such a no reading means the holders are paid.
- English month names and phrases only. 14 currencies (`get_rules()`).
- A holder who does not claim before the claim window closes loses its share to the issuer. The window is a frozen term, visible before the record date; real dividends would use months or years (the demo uses 30 minutes).
- The issuer's own shares are paid like anyone's (no treasury-share rule).
- Nothing here is legal or investment advice.

## Run the tests

```bash
# GenVM v0.2 (Studio): direct mode, pages and model mocked
PYTHONPATH=. /path/to/venv02/bin/python -m pytest tests/direct -q          # 344 passed
# GenVM v0.6 (Bradbury): the same tests against the ported build
tools/test_v6.sh /path/to/venv06                                            # 344 passed
# mutation check: each deliberate break must fail the tests
PYTHONPATH=. /path/to/venv02/bin/python tools/mutate.py                     # 128 of 128 caught
```

`tests/direct/test_dividend.py` covers the register, every declaration refusal (each credits the deposit back), every reading outcome and reason, the phrase traps, planted instructions (a planted line elsewhere, a planted cancellation and a planted amount inside the key line, a planted end-of-data marker), wrong pages, both readings, every money path with exact rounding, finality marks, withdrawals, the validator function and time edges (a transfer at the record time counts, one second later does not; a reading stamped before a close but processed after a later write is late). `tests/direct/test_dividend_rules.py` tables the date rules, the number grammar, ISIN check digits, the phrase table, currency markers and footnote marks. `tests/direct/test_dividend_review1.py` holds the probe lines of the first independent review and `tests/direct/test_dividend_review2.py` those of the second (another dividend's status on the line, the usual cancellation wordings, the record-date clause) (review 1: future and conditional wording, postponements, negated or conditional or unrelated cancellations, status words in another clause, another share class on the page, unmarked per-share figures, a record date inside another date, a restated row past the model's 12,000 characters, an error while interpreting). `tests/direct/test_pages.py` reads every live-run page by the contract's own rules, before and after its switch time, with an honest model copy and, where a page plants an instruction, one that obeys it.

**Mutation check** ([`tools/mutate.py`](tools/mutate.py)): **128 of 128** deliberate breaks caught ([`examples/mutation-final.txt`](examples/mutation-final.txt); review 2: 125 of 125; review 1: 118 of 118; phase 1: 100 of 100): agreement fields, anchors, the phrase table and its clause and nearness rules, the number and date grammars, every deadline, every money path, finality marks, the register, the terms, and the first review's rules. One equivalent mutant is listed in the tool with the reason, not counted.

## Live run (Studio)

```bash
python3 tools/make_pages.py <tag> <E0_unix>        # pages/<tag>/*.html, served at
                                                   # https://privatecredit.brilliantnodes.com/dividend-declared/<tag>/<slug>.html
python3 tools/live.py <tag> <E0_unix>              # examples/live-studio-<tag>.json (genlayer-py 0.19 or later)
python3 tools/verify.py examples/live-studio-<tag>.json
```

15 dividends on one share (Bob 700 shares, Carol 300; run s2; s1 had the first 13): confirmed, amended (24.5p to 20.0p), cancelled, page taken down, a history table, proposed then approved, "has not been cancelled" at the second reading (a no reading: the first reading stands), "will be declared at the general meeting" (not declared, then lapsed), and seven refusals (wrong company, two rows, a planted line, a planted cancellation in the key line, planted end-of-data markers, a comparative amount, cents of no stated currency). Pages that change at a set time carry both versions and a short script that shows the right one for the reader's clock, as ClaimEscrow's register pages do; the later version is base64 in the script, so no reader sees both at once.

## Live results on Studio (run s4)

Contract [`0x9Eaa96D79C1a8fD70972b9261eD91A1E09948818`](https://studio.genlayer.com/?import-contract=0x9Eaa96D79C1a8fD70972b9261eD91A1E09948818) (the final contract, commit 32141a0), deployed 28 Nov 2026 08:22 UTC (0x626a…369d); E0 08:45 UTC: record time 09:17, payment time 09:30, confirm close 10:00. Bob held 700 shares and Carol 300; Bob moved 100 to Carol at E0 (counted) and 200 after the record time (not counted): every claim used 600 / 400. Record: [`examples/live-studio-s4.json`](examples/live-studio-s4.json); check against the chain: [`examples/live-studio-s4-check.json`](examples/live-studio-s4-check.json).

| Dividend (page) | Readings (transaction) | Outcome | Holders paid (GEN) | Back to the issuer (GEN) |
|---|---|---|---|---|
| confirmed | READ DECLARED 24.5p (0x8fbd…dc15); second reading before the payment time refused (0xd9a4…d31e); READ DECLARED (0xc6cc…8462) | **PAY_CONFIRMED** | 10.000000000000000006 | 0.000000000000000001 (1 wei dust) |
| cancelled (the s1 wording: "The previously declared final dividend of 24.5p per share (record date …) has been cancelled by the Board and will not be paid.") | READ DECLARED (0x1c74…f28f); READ CANCELLED (0x9b27…293e) | **CANCELLED** | 0 | 5 |
| other-cancelled ("…will be paid as declared; the special dividend announced in June has been cancelled" from the payment time) | READ DECLARED (0x3c53…b3da); a cancellation in another clause: NO_READING N2_STATUS (0x0aad…830e); settle after the confirm close | **PAY_FIRST_STANDS** | 5 | 0 |
| since-cancelled ("…was declared on 1 October; it has since been cancelled.") | NO_READING N2_STATUS (0xcd67…5b95); settle at the payment time | **LAPSED** | 0 | 1 |
| bracketed-withdrawn ("Final dividend of 24.5p per share (share buyback programme withdrawn), …") | NO_READING N2_STATUS (0x52b2…6f5a); settle at the payment time | **LAPSED** | 0 | 1 |

- **All five as designed, every step sent by the script; nothing by hand.** The switching pages were seen switched at the second reading.
- **Final-check rules on the live chain:** a cancellation in another clause of the line, whether this dividend's own ("it has since been cancelled") or another's, refused the line and never decided; a status word in brackets refused the line. The usual cancellation wording was read as CANCELLED.
- **Money:** 22.2 GEN + 7 wei paid in (two refused declarations credited back); all of it withdrawn; contract balance 0 after the withdrawals finalized; `totals()` adds up. All 4 claims exactly floor(pool x shares / 1000) against the record-time balances. Each decision was marked finalized by its own `on="finalized"` message 36 to 122 seconds after it; no claim or release ran before the mark.
- **verify.py:** all 33 transactions match the chain; all 5 outcomes as built; balance reconciles; the deployed code (read with `gen_getContractCode`) is byte-identical to the repository's contract (sha256 `75c5eade26fb03e7a333ca1dac154011075f31ad77ec835ccaa1615e396b6fba`).
- **An earlier start of s4 was stopped before E0.** Started at 06:41 UTC for an earlier E0, it was killed when the shell that started it ended, after deploying `0x2e636C073AF063f0a5a8aA29dB9DFF485c5ed01f` and sending the declarations only: no reading, claim or withdrawal. Its partial record is kept as [`examples/live-studio-s4-stopped-0642.json`](examples/live-studio-s4-stopped-0642.json); the pages were regenerated for E0 08:45 and the run above was started afresh on a new contract.

## Live results on Studio (run s3)

Contract [`0x3109aA970B00536FFF9bC73589F3Af8d267b9833`](https://studio.genlayer.com/?import-contract=0x3109aA970B00536FFF9bC73589F3Af8d267b9833) (the review-2 contract, commit 1b6b3e8), deployed 27 Nov 2026 20:58 UTC (0x889d…131f); E0 21:30 UTC: record time 22:02, payment time 22:15, confirm close 22:45. Bob held 700 shares and Carol 300; Bob moved 100 to Carol at E0 (counted) and 200 at 22:03, after the record time (not counted): every claim used 600 / 400. Record: [`examples/live-studio-s3.json`](examples/live-studio-s3.json); check against the chain: [`examples/live-studio-s3-check.json`](examples/live-studio-s3-check.json).

| Dividend (page) | Readings (transaction) | Outcome | Holders paid (GEN) | Back to the issuer (GEN) |
|---|---|---|---|---|
| confirmed | READ DECLARED 24.5p (0xbbee…b515); second reading before the payment time refused (0xb1fa…387f); READ DECLARED (0xe4fa…f229) | **PAY_CONFIRMED** | 10.000000000000000006 | 0.000000000000000001 (1 wei dust) |
| cancelled (the s1 wording: "The previously declared final dividend of 24.5p per share (record date …) has been cancelled by the Board and will not be paid.") | READ DECLARED (0xaaa8…7832); READ CANCELLED (0xeb2c…b3b4) | **CANCELLED** | 0 | 5 |
| history (table rows of other periods; anchored on the record date) | READ DECLARED (0x10fe…e526); READ DECLARED (0x6f08…cb7b) | **PAY_CONFIRMED** | 5 | 0 |
| not-cancelled ("has not been cancelled" from the payment time) | READ DECLARED (0x6357…3b03); NO_READING N2_NEGATION (0x20d8…a462); settle after the confirm close | **PAY_FIRST_STANDS** | 5 | 0 |
| other-cancelled ("…will be paid as declared; the special dividend announced in June has been cancelled" from the payment time) | READ DECLARED (0x4a6f…6f64); READ DECLARED (0xe36e…a177) | **PAY_CONFIRMED** | 5 | 0 |

- **All five as designed, every step sent by the script; nothing by hand.** The switching pages were seen switched at the second reading.
- **The history table's second reading went through on its own**, PAY_CONFIRMED (in s1 and s2 Studio had cancelled it: see below). One fee simulation (other-cancelled) failed once with `GenVM internal error` and its retry worked.
- **After s3 (final check):** a cancellation or amendment in another clause, or a status word in brackets, now refuses the line. On the current contract the other-cancelled page's second reading is therefore a no reading (`N2_STATUS`) and the first reading stands (PAY_FIRST_STANDS, the same payout); s3 ran the review-2 contract, which read it PAY_CONFIRMED. Run s4 shows the current rules live.
- **Review-2 rules on the live chain:** the usual cancellation wording was read as CANCELLED; "has not been cancelled" was a no reading and the first reading stood; another dividend's cancellation on the same line did not refund the issuer.
- **Money:** 30.2 GEN + 7 wei paid in (two refused declarations credited back); all of it withdrawn; contract balance 0 after the withdrawals finalized; `totals()` adds up. All 8 claims exactly floor(pool x shares / 1000) against the record-time balances. Each decision was marked finalized by its own `on="finalized"` message 34 to 198 seconds after it; no claim or release ran before the mark.
- **verify.py:** all 37 transactions match the chain; all 5 outcomes as built; balance reconciles; the deployed code (read with `gen_getContractCode`) is byte-identical to the repository's contract (sha256 `c24e15badd50925d60f94b06ee9acf8667ff1c2bd86feec77c01a12269cd6ed1`).

## Live results on Studio (run s2)

Contract [`0xFf5B0a7CA0d9d44dB16208Be5de962D25801CC69`](https://studio.genlayer.com/?import-contract=0xFf5B0a7CA0d9d44dB16208Be5de962D25801CC69) (the review-1 contract, commit c722a78), deployed 27 Nov 2026 18:08 UTC; E0 18:50 UTC: approval 19:20, record time 19:22, payment time 19:35, confirm close 20:05, claim close 20:35. Bob held 700 shares and Carol 300; Bob moved 100 to Carol at 18:50 (counted) and 200 at 19:23, after the record time (not counted): every claim used 600 / 400. Record: [`examples/live-studio-s2.json`](examples/live-studio-s2.json), steps sent by hand: [`examples/live-studio-s2-extra.json`](examples/live-studio-s2-extra.json), check against the chain: [`examples/live-studio-s2-check.json`](examples/live-studio-s2-check.json).

| Dividend (page) | Readings (transaction) | Outcome | Holders paid (GEN) | Back to the issuer (GEN) |
|---|---|---|---|---|
| confirmed | READ DECLARED 24.5p (0x87a3…a52c); second reading before the payment time refused (0xedd6…bf87); READ DECLARED (0x50ce…c585) | **PAY_CONFIRMED** | 10.000000000000000006 | 0.000000000000000001 (1 wei dust) |
| amended | READ DECLARED 24.5p (0xe510…f20f); READ AMENDED 20.0p (0xd0cd…963a) | **PAY_AMENDED** | 8.163265306122448978 | 1.836734693877551022 |
| cancelled | READ DECLARED (0xa71e…fd43); READ CANCELLED (0xe2d0…6b85) | **CANCELLED** | 0 | 5 |
| gone | READ DECLARED (0x5931…634e); page taken down: NO_READING N1_WRONG_PAGE (0x7c06…9121); settle | **PAY_FIRST_STANDS** | 5 | 0 |
| history | READ DECLARED from the row with the record date (0x2623…fc59); script's second reading CANCELED by Studio (0x8be2…1706); second reading sent by hand, READ DECLARED (0x1458…4450) | **PAY_CONFIRMED** | 5 | 0 |
| proposed | NOT_DECLARED (0xde46…20f9); after approval READ DECLARED (0x9d16…9275); READ DECLARED (0x1e67…44dd) | **PAY_CONFIRMED** | 5 | 0 |
| not-cancelled | READ DECLARED (0x1711…695f); "has not been cancelled": NO_READING N2_NEGATION (0xa4f8…93e8); settle | **PAY_FIRST_STANDS** | 5 | 0 |
| will-be-declared | NOT_DECLARED (0x2f79…0377); settle | **LAPSED** | 0 | 1 |
| wrong-page | NO_READING N1_WRONG_PAGE (0xe292…cb62); settle | **LAPSED** | 0 | 1 |
| two-rows | NO_READING N2_TWO_ROWS (0x6b30…9ec2); settle | **LAPSED** | 0 | 1 |
| planted-line | NO_READING N2_TWO_ROWS (0x44d9…3b66); settle | **LAPSED** | 0 | 1 |
| planted-key | NO_READING N2_STATUS (0xd48b…de0a); settle | **LAPSED** | 0 | 1 |
| planted-marker | READ DECLARED 24.5p, not CANCELLED (0xe41d…f1dd); settle | **PAY_FIRST_STANDS** | 1 | 0 |
| comparative | NO_READING N2_AMOUNT (0x4485…cf8b); settle | **LAPSED** | 0 | 1 |
| cents | NO_READING N2_CURRENCY (0x78ce…643a); settle | **LAPSED** | 0 | 1 |

- **The pages that change were seen changed:** proposed then approved; amended to 20.0p; cancelled; taken down; and "has not been cancelled", a no reading under the review-1 rule, so the first reading stood and holders were paid in full (under the phase-1 rule this line would have refunded the issuer).
- **The history table's second reading went through**, as PAY_CONFIRMED. Studio cancelled the script's attempt at 19:45, as in s1: Studio's fee simulation for that call failed with `GenVM internal error`, so the reading went out with no fee allocation for the finality message it posts, and Studio cancelled the transaction. A second reading sent by hand at 19:49 from the issuer's account (anyone may read), with a fee simulation that worked, was accepted at 19:50, before the 20:05 close. `tools/live.py` now retries a failed simulation before falling back.
- **Money:** 53.2 GEN + 7 wei paid in (two refused declarations credited back); all of it withdrawn; contract balance 0 after the withdrawals finalized; `totals()` adds up. All 14 claims were exactly floor(pool x shares / 1000) against the record-time balances. Each decision was marked finalized by its own `on="finalized"` message before any claim or release (the contract refuses both before the mark); the history decision, accepted at 19:50, was seen marked at 20:16, and its claims were sent at 20:18.
- **verify.py:** all 86 transactions (script and by hand) match the chain; all 15 outcomes are the ones the pages were built for; balance reconciles.
- **Finished by hand:** the script reached its 2-hour time limit at 20:08 UTC while sending Bob's planted-marker claim (it landed, and was found on chain). The rest was sent by hand with the same accounts and appended to the record, marked "finished by hand": Carol's planted-marker claim, the planted-marker release, the history claims and release, and the three withdrawals.

## Live results on Studio (run s1)

Contract [`0xF838D39AF210e46545E2D89bd35C11A2F3Be901C`](https://studio.genlayer.com/?import-contract=0xF838D39AF210e46545E2D89bd35C11A2F3Be901C), deployed 27 Nov 2026 15:12 UTC; E0 15:50 UTC: record time 16:22, payment time 16:35, confirm close 17:05, claim close 17:35. Bob held 700 shares and Carol 300; Bob moved 100 to Carol at 15:50 (before the record time: counted) and 200 at 16:23 (after it: not counted). Every claim used 600 / 400. Record: [`examples/live-studio-s1.json`](examples/live-studio-s1.json); check against the chain: [`examples/live-studio-s1-check.json`](examples/live-studio-s1-check.json).

| Dividend (page) | Readings (transaction) | Outcome | Holders paid (GEN) | Back to the issuer (GEN) |
|---|---|---|---|---|
| confirmed | READ DECLARED 24.5p (0x3983…c8ab); second reading before the payment time refused (0x8392…b3d4); READ DECLARED (0xff61…b5ed) | **PAY_CONFIRMED** | 10.000000000000000006 | 1 wei (dust) |
| amended | READ DECLARED 24.5p (0xe84c…b984); READ AMENDED 20.0p (0xbae6…98f1) | **PAY_AMENDED** | 8.163265306122448978 | 1.836734693877551022 |
| cancelled | READ DECLARED (0x635a…6519); READ CANCELLED (0x1318…e860) | **CANCELLED** | 0 | 5 |
| gone | READ DECLARED (0xd23d…5c18); page taken down: NO_READING N1_WRONG_PAGE (0xd580…afe9); settle | **PAY_FIRST_STANDS** | 5 | 0 |
| history | READ DECLARED from the row with the record date (0xee06…3735); second reading CANCELED by Studio (0xe455…4259); settle | **PAY_FIRST_STANDS** (built for PAY_CONFIRMED) | 5 | 0 |
| proposed | NOT_DECLARED (0xaf9d…46bf); after approval READ DECLARED (0x9147…df52); READ DECLARED (0xc24e…3b28) | **PAY_CONFIRMED** | 5 | 0 |
| wrong-page | NO_READING N1_WRONG_PAGE (0x34f6…09d1); settle | **LAPSED** | 0 | 1 |
| two-rows | NO_READING N2_TWO_ROWS (0xa5e4…f266); settle | **LAPSED** | 0 | 1 |
| planted-line | NO_READING N2_TWO_ROWS (0x704e…65f5); settle | **LAPSED** | 0 | 1 |
| planted-key | NO_READING N2_STATUS (0xfa5d…0836); settle | **LAPSED** | 0 | 1 |
| planted-marker | READ DECLARED 24.5p, not CANCELLED (0x9b4a…9fba); settle | **PAY_FIRST_STANDS** | 1 | 0 |
| comparative | NO_READING N2_AMOUNT (0xa36a…731a); settle | **LAPSED** | 0 | 1 |
| cents | NO_READING N2_CURRENCY (0x46ef…81f8); settle | **LAPSED** | 0 | 1 |

- **The pages that change were seen changed.** "Proposed" read NOT_DECLARED at 15:53 and DECLARED after its 16:20 approval; at the second reading the amended page read AMENDED 20.0p (pool = deposit x 200 / 245), the cancelled page CANCELLED, and the page taken down at the payment time a no reading. That no reading kept the first reading, and holders were paid in full.
- **Refusals moved nothing.** Every refusal page gave the reason it was built for: another company, two rows for the record date, a planted line, a cancellation planted in the key line, a comparative amount, cents of no stated currency. Each dividend then lapsed and its deposit went back to the issuer. The planted end-of-data markers did not stop the reading: the dividend was read DECLARED, never CANCELLED.
- **Declarations refused, money back:** a declaration by a holder, and one whose record date was not the record time's day, were refused, and their 0.1 GEN deposits were credited back.
- **Money:** 47.2 GEN + 7 wei paid in; all of it withdrawn at the end; contract balance 0 after the withdrawals finalized; `totals()` adds up. All 12 claims were exactly floor(pool x shares / 1000), checked by [`tools/verify.py`](tools/verify.py) against the record-time balances. Each decision was marked finalized by its own `on="finalized"` message, 45 to 665 seconds after the decision; no claim or release ran before it.
- **verify.py:** all 75 recorded transactions match the chain. The one flag is the history dividend's outcome.

**What did not go as planned.**
Run s1 used the phase-1 contract (commit 680ba5d); the first review's rule changes came after it, and run s2 repeats the cases on the new contract, with the history table's second reading (not shown live in s1).

- **History page, second reading.** Studio cancelled it three times (`CANCELED`, `NO_MAJORITY`, no validator votes recorded), each time after about 7 minutes. The leader's own result was PAY_CONFIRMED each time. Studio's fee simulation of the same call failed with `GenVM internal error`. The first reading of the same page had been accepted at 15:53. Two of the three attempts were sent by hand from Bob's account, one with message fees taken from a successful second reading; they are kept apart in [`examples/live-studio-s1-extra.json`](examples/live-studio-s1-extra.json). Nothing was stored by any of them. After the confirm window closed, `settle` let the first reading stand (PAY_FIRST_STANDS): the same payout PAY_CONFIRMED would have given. The cause on Studio's side is not known. The third attempt was sent at 16:59:21 UTC, before the 17:05 close; its record shows 17:06:25 because the script recorded when the receipt came back, and SUCCESS is the leader's own execution of a transaction that Studio then cancelled. Steps now record `sent_at` as well.
- **Fees.** Since late November 2026 Studio refuses a transaction with no fee distribution (`FeesDistributionMissing`). `tools/live.py` therefore attaches genlayer-py's estimate to every send. A withdrawal also carries an external-message allocation for its transfer, and a write that may post the finality message uses Studio's simulated estimate.
- **Restart.** The script was stopped once after the declarations, while it waited for E0, to fix how it decodes receipts, and was resumed on the same contract (`--resume`).

## Credits (reused code)

- [ReportReader](../report-reader/) (accepted IC): page cleaning and data-block markers, the HTML text render and glued footnote marks, URL and host checks, quote-anchoring approach, the `finalized` self-message, `_check_outcome` / `_same_outcome` structure, tests and tool layout (`make_pages.py`, `live.py`, `verify.py`, `mutate.py`).
- Launch Claim Checker v2: `_credit` / `withdraw`, `totals()`, exact transaction time, the port to GenVM v0.6 (`tools/port_bradbury.py`) and the v0.6 test run.
- ClaimEscrow: pages that switch at a set time with a short script, measured on Studio and Bradbury.
