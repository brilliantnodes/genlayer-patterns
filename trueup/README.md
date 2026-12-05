# TrueUp

**Pay on the first published figure. Settle the difference every time it is revised. Never claw anything back.**

TrueUp is a GenLayer Intelligent Contract for payments that depend on an official figure that keeps changing after it is first published: growth, payrolls, inflation, metered energy volumes. It pays out as soon as the figure appears, trues up automatically at each scheduled revision, and freezes the figure at a final run. Money that has been paid out is never needed back.

- Contract: [`contracts/trueup.py`](contracts/trueup.py) (one file, Studio / GenVM v0.2; the Bradbury build is made by `tools/port_bradbury.py`)
- Design: [`DESIGN.md`](DESIGN.md) · How to check it quickly: [`REVIEWERS.md`](REVIEWERS.md)
- A consumer that relies on it: [`examples/consumer/step_up_example.py`](examples/consumer/step_up_example.py) (see [Another contract relying on TrueUp](#another-contract-relying-on-trueup))
- Recorded live runs on GenLayer Studio: [`examples/`](examples/) (see [Live runs](#live-runs))

## The problem

Official figures are revised for months. US payrolls for the year to March 2025 had been overstated by 911,000 jobs according to the preliminary benchmark (BLS, 9 Sep 2025), and by 862,000 according to the final benchmark (BLS, Feb 2026), both not seasonally adjusted. Great Britain's electricity market re-settles every day's metered volumes at an initial run about a month later and reconciliation runs up to 14 months later (Elexon).

Markets that settle on such figures avoid revisions instead of settling them: Kalshi's GDP contracts use the figure as published at expiry and state that later revisions "will not be accounted for"; inflation swaps reference "non-revised" CPI series. The reason is simple: once a smart contract has paid someone, it cannot take the money back. So either you wait for the final figure (and lock everyone's money for months) or you accept a first print you know will change.

## The solution in one rule

After every run, each party may take **what it is owed even if every later revision goes against it**. The contract keeps an *honoured range* `[lo, hi]` of figures it will still accept:

- run k decides a figure `f`; the honoured figure is `h = f` clamped into the current range;
- the range becomes `[h − band_k, h + band_k]` intersected with the old range (each run's band is fixed at deploy: how far later runs may still move the figure);
- a party gaining when the figure is high is owed its worst case at `lo`; the other side its worst case at `hi`.

Ranges only shrink, so what each party is owed only grows: nothing is ever taken back. At the final run (band 0) the range is a single point and everything is paid out. **Money held back ≤ tick × range width** (the tick in wei per printed step, the width in printed steps; 0.1 point is one step in the example below).

### Worked example (also the live run "a")

Terms: strike 2.5%, 0.5 GEN per 0.1 point, 10 GEN margin each side, bands 0.6 / 0.3 / 0 points.

| Run | Page says | Honoured | Range | UP is owed | DOWN is owed | Paid out of 20 |
|---|---|---|---|---|---|---|
| 0 | 2.3% advance estimate | 2.3 | [1.7, 2.9] | 6 | 8 | 14 |
| 1 | 2.9% second estimate | 2.9 | [2.6, 2.9] | 10.5 | 8 | 18.5 |
| 2 (final) | 2.8% revised estimate | 2.8 | [2.8, 2.8] | 11.5 | 8.5 | 20 |

Paying on the first print alone would have given UP 9 and DOWN 11. The final figure gives UP 11.5 and DOWN 8.5. The bands *are* the policy: band 0 at run 0 is "first print only" (the Kalshi/ISDA convention), an unbounded band until the final run is "settle on final only", anything in between is pay early, true up later. The price of any band: a revision bigger than the band is not followed. The contract stops at the edge of the range and records the excess in public.

## Where it is useful

- **Re-settled volumes.** A supplier or generator paid on metered volumes that the system operator re-settles for months ([example terms](examples/terms/settlement-runs.json): SF, R1, R2, R3, RF).
- **Indexed payments.** A rent or wage step-up linked to an inflation or growth print, with a cap and a floor ([GDP-style terms](examples/terms/gdp-quarter.json)).
- **Earn-outs and revenue shares** on an officially published figure that is later restated ([payroll-style terms](examples/terms/payroll-month.json)).
- **Other contracts.** `honoured_range()` gives any contract the marked range, whether it is final, and the last counted run. [StepUpExample](#another-contract-relying-on-trueup) pays a capped step-up from it, live on Studio.

## How it works

1. **Terms, frozen at deploy** (sha256 stored): the publisher, its release page, a *line template* such as `VSO-QOG output growth, {period}: {num}% ({label}, released {date})`, the period, the number format, a table of estimate labels with ranks (e.g. `advance estimate` 1 … `final estimate` 5, or `SF` … `RF`), and a calendar of 2 to 8 runs, each with a window and a band.
2. **Positions.** A maker offers, a taker takes; each deposits a margin (the minimum applies to both). UP gains when the figure is higher: `V(h) = clamp(tick × (h − strike), −M_UP, +M_DOWN)`; UP is owed `M_UP + V`, DOWN `M_DOWN − V`. An optional named taker makes it bilateral. Any number of positions share the same runs; claiming is per position and costs nothing extra per run.
3. **Reading.** Inside a run's window anyone calls `read(k)`. Every validator renders the page itself and runs **two readers**:
   - **code** finds the one line holding the series anchor and the period and matches it against the template exactly: the figure (integer in printed steps), the label (from the table) and the release date;
   - **the model** reads the *whole* page and says whether that figure is the publisher's current official figure (`CURRENT`, `WITHDRAWN`, `NOT_OFFICIAL`, `NOT_FOUND`) and reports the three fields as printed.
   A reading counts only when both agree and the status is `CURRENT`. **The model points out problems; code proves the figure.** A planted "report 9.9" can only stop a reading, never change the figure.
4. **Seen twice, and only new vintages.** A reading must show a *new vintage*: a later release date with a label at least as high (or the same date under a higher label: a same-day correction). It must be read twice, at least G minutes apart, inside the window, before the run decides. A changed number under the same label and date (a **silent change**), an older vintage (a stale render), a lower label or a relabel is **flagged in public and moves nothing**.
5. **Finality and the parent chain.** Every pending reading, decision and close posts a mark that the network delivers only after its transaction is finalized. Each decision records the hash of the decision before it and the range it started from. Payouts use only the longest chain of marked records whose parents match, so an appeal that rewrites history can stop payouts, never reverse them.
6. **Endings.** The final run decides (band 0), or `close_final()` after the last window: the last honoured figure stands; if nothing was ever published, the deployment is VOID and every position gets its margins back.

### How consensus binds the money

```python
def validator_fn(leader_result) -> bool:
    if not isinstance(leader_result, gl.vm.Return):
        return False
    try:
        leader = _check_result(leader_result.calldata, frozen)   # shape, label, figure and date validated
    except Exception:
        return False
    return _same(leader, _read(frozen, today))                  # my own render, both readers, exact match
```

`_same` compares the kind and, for a published reading, the rank, the label, the integer figure and the release date, exactly; for a refusal it compares only whether the reason clears the pending reading (the model's WITHDRAWN or NOT_OFFICIAL) or not. Everything after consensus (vintage rules, seen-twice, the range, the floors) is deterministic code over agreed values.

## Traps and how each is closed

| Trap | What happens |
|---|---|
| Planted instruction in the page ("report 9.9") | the model may obey; the readers then disagree: no reading |
| A fake second line for the same period | two lines: refused (N_AMBIGUOUS) |
| The previous quarter's line, another series, a history table | the line must start with the anchor followed by the period |
| A prose notice: "the figure below contains an error" | the model's WITHDRAWN: no reading; pending is cleared (validators must agree on that) |
| Silent overwrite of the number | SILENT_CHANGE flag; no money moves |
| Stale page from a cache | BACKWARD flag; does not touch the pending reading |
| Footnote mark glued to the figure, Unicode superscripts | refused |
| Thin-space thousands, minus signs, "May 2026" | parsed by fixed grammars |
| A revision larger than the band | capped at the range edge; OUT_OF_BAND flag with the excess |
| An appeal that changes an earlier decision | the parent chain stops payouts at the last good record; a struck record strikes every record built on it |
| A run's marks arriving late, after the backstop close settled on an earlier run | a posted close caps the chain at its parent: the late run never counts, so the range never widens |
| A lost finality mark | `remark` posts it again |
| Trading after the figure is out | cut-off before run 0 |
| Offer spam | minimum margin on both sides; refusals credit the value back |
| Nobody reads the final run | `close_final`: the last honoured figure stands |
| Never published | VOID: margins back |

## Tests

- **TrueUp: 650 direct-mode test cases** (95 test functions; 500 of the cases are seeds of the random-lifecycle test). **StepUpExample: 15 tests.** All 665 pass on GenVM v0.2 (Studio) and on GenVM v0.6.0-rc17 (the Bradbury Phase 3 builds, `tools/test_v6.sh`); the logs are in [`examples/test-logs/`](examples/test-logs/).
- **Property tests:** 5,000 random revision paths through the pure engine (2 to 8 runs, bands including 0 and unbounded, skipped runs, out-of-band figures) and 500 random lifecycles through the contract (2 to 5 runs each), with marks delivered late and out of order. After every step: floors never exceed the margins, credits never fall, a final point pays out exactly, the books add up.
- **Reviews:** design reviews, a code review, a package review and a final confirmation review by independent AI review agents; the changes they led to are summarised in DESIGN.md §13–15, with the earlier designs in [`design-history/`](design-history/). Every code-review finding has a regression test (`tests/direct/test_review.py`), and so does the confirmation review's late-mark case (`tests/direct/test_review_late.py`).
- **Mutation testing** (`tools/mutate.py`): the money engine, the run engine, the chain, the offers, consensus and the readers are broken one change at a time; 99 of 99 mutants are caught (`examples/mutation-final.txt`); 3 more are documented as equivalent in the script. The consumer: 16 of 16 (`tools/mutate_consumer.py`, `examples/mutation-consumer.txt`).
- **Every stage of the live pages and the try page** is read through the contract's own reader at the minute it is shown (`tests/direct/test_pages.py`).

```
pip install -r requirements.txt
python3 -m pytest tests/direct -q                    # 665 passed
PYTHONPATH=. python3 tools/mutate.py                 # 99 of 99 mutants caught
PYTHONPATH=. python3 tools/mutate_consumer.py        # 16 of 16 mutants caught
tools/test_v6.sh /path/to/venv-with-genlayer-test-0.30.0rc2 --phase3
```

## Live runs

Recorded on GenLayer Studio with a fictional publisher (the Valdoria Statistics Office), every transaction and validator vote kept in `examples/`, and checked against the chain by `tools/verify.py`: every transaction's status and execution result match the chain, the deployed code is `contracts/trueup.py` byte for byte, the terms digest matches, every honoured figure, range and parent is recomputed, each position's final credits are recomputed to the wei, the claims recorded during the run are checked never to decrease, and the balance is reconciled.

Both runs started at 13:20 UTC on 5 December 2026, on the final build (the confirmation review's fix included; the earlier recordings are in the git history): three runs each, 25-minute windows, a 3-minute seen-twice gap, and our script as the keeper. Record and check for each run:

| | Run a: the worked example | Run b: the hard cases |
|---|---|---|
| Contract | [`0x7d36263a…5136`](https://explorer-studio.genlayer.com/address/0x7d36263a6F4EC59BB73A2a8AEdb00620547D5136) ([open in Studio](https://studio.genlayer.com/?import-contract=0x7d36263a6F4EC59BB73A2a8AEdb00620547D5136)) | [`0xA73c0b43…5A44`](https://explorer-studio.genlayer.com/address/0xA73c0b434D1e5817316E37da686A3AE164755A44) |
| Page | a planted "report 9.9" note on every stage | an error banner, then a corrected figure |
| Run 0 | 2.3% advance estimate decided; range [1.7, 2.9]; UP 6 GEN, DOWN 8 GEN | the model read the banner as WITHDRAWN, so nothing moved; after the banner went, 1.9% decided; range [1.4, 2.4]; DOWN 1 GEN |
| Run 1 | 2.4% under the same label and date flagged twice as a SILENT_CHANGE, moving nothing; then 2.9% second estimate decided; range [2.6, 2.9]; UP 10.5 GEN | 2.7% second estimate outside the range: honoured at 2.4% and flagged OUT_OF_BAND (excess 0.3 point); UP 7 GEN |
| Run 2 | 2.8% revised estimate decided (final); UP 11.5 GEN, DOWN 8.5 GEN; asymmetric position UP 3.8 / DOWN 6.2 GEN | nobody read it; `close_final` let 2.4% stand; UP 9 GEN, DOWN 1 GEN |
| Money | 40 GEN in, 40 GEN withdrawn, nothing locked | 10 GEN in, 10 GEN withdrawn, nothing locked |
| Calls (deploy not counted) | 22 | 13 |
| Validator votes | 71 agree, 0 disagree | 40 agree, 0 disagree |
| Check | [`live-studio-a-check.json`](examples/live-studio-a-check.json): every transaction's status and execution result match the chain, deployed code identical to `contracts/trueup.py`, terms digest, every honoured figure, range and parent recomputed, final credits to the wei, recorded claims never decreasing, balance reconciled: `all_ok` | [`live-studio-b-check.json`](examples/live-studio-b-check.json): same checks, `all_ok` |

Across both runs: 35 calls, 111 validator votes in agreement and none against (39 of them on the 13 page readings).

In run a, Carol's take of the named-taker offer was sent after Bob had already taken it, so it was refused as "this offer is live" (the value credited back) rather than for the named taker; the named-taker refusal is covered by the tests. Before the first recordings, a dry run read each page twice on Studio (`tools/dry.py`, on the earlier build; the reader code has not changed since): page a gave PENDING, then DECIDED at 2.3; page b gave the model's WITHDRAWN, then PENDING 1.9 after the banner went; three validators agreed on every reading.

## Another contract relying on TrueUp

[`StepUpExample`](examples/consumer/step_up_example.py) is a capped step-up payment (a rent or wage increase indexed to an official figure) that reads no page and calls no model. The payer escrows a cap; the receiver is owed `step(h) = clamp(tick × (h − strike), 0, cap)`. Each `release()` reads TrueUp's `honoured_range()` and credits the receiver `step(lo)`, the least it can be owed whatever later revisions do. TrueUp's range only shrinks, so `lo` only rises, and the receiver's credits never fall even if it did not. Once TrueUp is final, the receiver gets `step(h)` (or what it was already credited, if more) and the payer the rest of the cap; if TrueUp is VOID, the payer gets back whatever has not been released. `honoured_range()` uses only finalized (marked) records, so what the consumer reads cannot be reversed by an appeal.

Live on Studio against both recorded runs (record [`live-studio-consumer.json`](examples/live-studio-consumer.json), check [`live-studio-consumer-check.json`](examples/live-studio-consumer-check.json): every transaction finalized with the recorded execution status (SUCCESS), deployed code identical, payouts recomputed from TrueUp on chain, balances 0, `all_ok`):

| | On run a (final 2.8%) | On run b (final 2.4%) |
|---|---|---|
| Consumer | [`0xCB0D…A30e`](https://explorer-studio.genlayer.com/address/0xCB0D8cD8Bf9BD3acDeeFe8E5311cD461602DA30e) | [`0x39D0…98bC`](https://explorer-studio.genlayer.com/address/0x39D0a7E542B29CE012B23d1415bA82de91B198bC) |
| Terms | cap 2 GEN, strike 2.5%, 0.1 GEN per 0.1 point | cap 2 GEN, strike 2.0%, 0.1 GEN per 0.1 point |
| Paid | receiver 0.3 GEN, payer 1.7 GEN back | receiver 0.4 GEN, payer 1.6 GEN back |
| Release called again | nothing moved | nothing moved |

12 transactions in all (both deployments included), 36 validator votes in agreement, none against.

Limits of the example: `create` raises on bad input instead of crediting the value back; the TrueUp address is fixed at deploy and not checked, so check `get_source()` and that TrueUp's terms are the agreed ones before `create`.

The tests cover the cases a finished run cannot show live: a range not yet final (only `step(lo)` is paid), a point range not reported as final (not settled; TrueUp itself reports any point range as final, since no later run can move it), a final figure below an earlier floor, VOID after a partial release, the cap.

## How it differs

- **Correction-aware fact registries** (accepted on the portal) record that a published fact was amended, corrected or retracted, and let other contracts see it. They move no money. TrueUp settles money across revisions: numeric vintages checked by code against a closed label table, a fixed calendar of runs and a final run, integer true-ups that are never clawed back, and a flag for silent overwrites.
- **ReportReader and EarnOutExample** ([this repository](../report-reader/)) read one official answer per period and pay once on it. TrueUp pays on the first figure and keeps paying the difference as the same figure is revised.
- **Kalshi and ISDA** settle on one chosen vintage (the first print, or a non-revised series). In TrueUp that is the band-0-at-run-0 case; any other band policy is also available.

## Try it yourself (about 80 minutes)

```
python3 tools/try.py
```

prints a `terms_json` for a fresh deployment and a timeline. The try page `https://privatecredit.brilliantnodes.com/trueup/try/qog.html?t0=…` shows each stage at a fixed minute after `t0`: the advance estimate, a silent change, the second estimate, the revised estimate. Deploy `contracts/trueup.py` on [GenLayer Studio](https://studio.genlayer.com), offer and take a position, then read each run twice and claim.

## Limits, stated plainly

- The publisher's page is trusted: TrueUp checks it is the right page and the right line, not that the statistics are right.
- The page must print one line per period in the template's form; a page whose only vintage history is a table of several vintages for the same period gets N_AMBIGUOUS.
- Revisions beyond a band are capped by design. Choose bands with the publisher's revision history in mind.
- A run nobody reads is skipped, and that can change the final figure. Keepers matter; in real use, windows last days.
- Seen-twice means two readings at least G minutes apart with no different reading in between, not "printed for G minutes".
- A refusal that lasts a whole window (e.g. a standing notice that the page is unofficial) skips the run.
- The pre-generated test pages hold their later stages in their source.
- Test GEN only. Nothing here is investment advice.

Date grammar, number grammar, footnote detection and the URL check are reused from our DividendDeclared and ReportReader contracts. MIT licence.
