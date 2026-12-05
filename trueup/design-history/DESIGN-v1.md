# TrueUp: design v1

5 Dec 2026. The first design, written before any code, for an independent review; superseded by DESIGN-v2.md and then DESIGN.md (as built).

## 0. One line

Pay on the first published figure, then settle the difference automatically each time the publisher revises it, on a fixed calendar of settlement runs. A final run freezes the figure. Money that has been released is never needed back.

## 1. Why this exists

- **Official figures are revised for months.** US payrolls for the year to March 2025 were revised down by 911,000 in the preliminary benchmark (9 Sep 2025), then by 862,000 in the final benchmark (11 Feb 2026) [corrected after publication: this line first gave 898,000; the like-for-like figure, not seasonally adjusted as the 911,000 is, is 862,000]; 2025 job growth went from +584,000 to +181,000. Source agencies traditionally overwrote older data; the St. Louis Fed's ALFRED has kept vintages since 2006.
- **Markets dodge revisions instead of settling them:**
  - Kalshi's GDP contracts resolve on the BEA Advance Estimate, and later revisions are not taken into account.
  - ISDA inflation trades reference the "non-revised" CPI series.
  - The choice of vintage is made up front because a smart contract cannot take money back after paying it out.
- **One industry already settles revisions properly: UK electricity (Elexon).**

  | Run | When |
  |---|---|
  | Initial settlement (SF) | about 1 month |
  | R1 | about 2 months |
  | R2 | about 5 months |
  | R3 | about 7 months |
  | Final reconciliation (RF) | about 14 months |

  The MHHS programme moves RF to 7, then 4 months. Once RF is done, the day's data is not changed except through an upheld dispute.
- **What is missing on chain:** paying early on a figure that can still change, without ever needing to claw money back. TrueUp solves this with one rule: the honoured range.

### Existing work and how this differs
| | A correction-aware fact registry (accepted on the portal) | NAV Desk (ours) | Kalshi-style first print | TrueUp |
|---|---|---|---|---|
| What it records | a revision lineage of a fact, with claims going stale | one NAV per dealing day | one figure | every vintage of one figure, with its label and release date |
| Money | none | fund orders at one NAV; one correction in a fixed window | pays once; revisions ignored | pays early, then true-ups at every run until a final run |
| Who decides "revised" | the model classifies the relation (AMENDS, CORRECTS, ...) | closed templates | n/a | code: a vintage key (label rank, release date) and the figure; the model only copies a line |
| Revisions larger than expected | n/a | the day is refunded | ignored | capped at a range the parties chose up front, with the excess published as a flag |

## 2. Terms, frozen at deploy

- **The figure**
  - Publisher name as printed; series code (e.g. `VSO-QOG`); series name; reference period as printed (e.g. `Q3 2026`).
  - The page URL (one URL whose content changes over time, like a real release page).
  - Number format: decimal separator, thousands separator or none, exactly `d` printed decimals (0 to 4), and the unit text as printed (e.g. `%`). Figures are signed integers in the smallest printed step (2.3 with d = 1 is 23).
- **The run calendar:** K runs, 2 ≤ K ≤ 8. Run k has a window [open_k, close_k] and a band b_k ≥ 0, or UNBOUNDED. Rules:
  - windows are in time order and do not overlap;
  - close_k − open_k ≥ 2 × gap + 4 minutes;
  - the last run is the final run and its band is 0;
  - bands may not increase from one run to the next (a later run never widens what an earlier run promised).
- **Trading cut-off** T_cut ≤ open_0, and T_cut ≥ deploy time + 10 minutes. It must be set before the publisher's scheduled release (stated in the README; the contract cannot know the release time).
- **Seen-twice gap** G (try contracts 2 minutes; real use 60 minutes or more).
- **Payoff kinds allowed:** LINEAR and BINARY, explained in section 3.

## 3. Positions (many per deployment, all settled by the same runs)

- `offer(side, kind, strike, tick, margin_above, margin_below, taker)` (payable). The maker deposits its own side's margin. `taker` is an optional named counterparty; empty means anyone may take. Allowed only before T_cut.
- `take(id)` (payable): the taker deposits the other side's margin exactly. Allowed before T_cut. The position becomes LIVE.
- `cancel(id)`: the maker only, while the offer is untaken. The margin is credited back. An offer still untaken at T_cut can be cancelled at any time.
- **Payoff**, as a function of the honoured figure h. "Above" gains when the figure is high. M_A and M_B are the two margins, and E is the entitlement:
  - LINEAR: V(h) = clamp(tick × (h − strike), −M_A, +M_B). E_A = M_A + V and E_B = M_B − V, so the sum is always M_A + M_B. tick is wei per printed step.
  - BINARY: Above takes M_A + M_B if h > strike; otherwise Below takes it.
  - Both payoffs are monotone in h. Monotone is the only property the money rule needs.

## 4. Runs

### 4.1 Reading (non-deterministic, on every validator)

`read(k)`, called by anyone while open_k ≤ now ≤ close_k and run k is not decided:

1. Render the page as text, and as HTML for footnote marks. A failed or too-long render returns no reading (N_DARK or N_TOO_LONG).
2. The model receives the page and the series code. It must copy, exactly as printed, every line that contains the series code, and nothing else, as JSON. It does not interpret anything.
3. Plain Python on that validator's own render applies these rules:

   | Rule | Check | Refusal |
   |---|---|---|
   | R0 | each copied line is a line of the page (normalised whitespace) | N_NOT_ON_PAGE |
   | R1 | the publisher name is printed on the page | N_PUBLISHER |
   | R2 | exactly one copied line holds the reference period as printed | N_MISSING / N_AMBIGUOUS |
   | R3 | refusal words on that line: negation, conditional and modal words, "unofficial", "projected", "forecast", "nowcast", "illustrative", "example" | N_REFUSED |
   | R4 | exactly one template matches (see the list after this table); the line is closed, so outside the template only the series' own words and the marks ( ) : , ; - are allowed | N_TEMPLATE |
   | R5 | numbers in the registered format with exactly d decimals; minus signs `-` or `−`; a number with a glued footnote mark refuses | N_FORMAT / N_FOOTNOTE |
   | R6 | the release date is a real calendar date, at or before the reading's own date, and after the previous decided vintage's date | N_DATE |

   R4 templates:
   - PUBLISHED: `<period>: <NUM> <unit> (<label>, released <date>)`, optionally followed by `; previously <NUM> <unit>`. The label comes from a closed table:

     | Rank | Labels |
     |---|---|
     | 1 | advance, flash, first, preliminary, initial estimate |
     | 2 | second estimate |
     | 3 | third estimate |
     | 4 | revised, revised estimate, annual revision |
     | 5 | final |

   - NOT_YET: `<period>: not yet published` or `to be released <date>`.
   - DELAYED: `<period>: publication (postponed|delayed|suspended)`.

4. **Result tuple:**
   - decided: (PUBLISHED, label_rank, label_text, figure, release_date, previously or None);
   - otherwise: (NOT_YET | DELAYED | NONE, reason).

### 4.2 Consensus
- A PUBLISHED result counts only if the validator's own tuple is exactly equal on every field.
- For any other kind, the kinds must be equal; the reason may differ, because none of them moves anything.
- If the leader says NONE and the validator sees PUBLISHED, the kinds differ, so the validator disagrees.

### 4.3 After consensus (deterministic, the same on every node)
- **Seen twice.** The first PUBLISHED tuple in a window becomes PENDING (tuple, time). A later reading at least G later with an identical tuple decides the run. A different PUBLISHED tuple replaces the pending one. NOT_YET, DELAYED or NONE leave the pending tuple as it is.
- **Vintage key.** The key is (label_rank, release_date).
  - Against the last decided vintage, the new key must have a release date that is strictly later and a label rank at least as high.
  - The same key with a different figure is a **silent change**. Same key, same figure is an unchanged re-print.
  - A silent change or a backward key does not decide the run. It is counted and published in `flags()`, and the window stays open for a labelled reading.
- **Honoured figure and honoured range.** The range [lo, hi] starts as (−∞, +∞). When run k decides with raw figure f:
  - h_k = clamp(f, lo, hi). If f was outside the range, the excess is recorded as out-of-band and flagged publicly.
  - lo := max(lo, h_k − b_k) and hi := min(hi, h_k + b_k). An UNBOUNDED band leaves both as they are.
- **Finality mark.** Each decision posts a mark to the contract itself with `emit(on="finalized")`. A run's new range counts for payouts only once its mark has arrived and every earlier decided run is marked. `remark(k)` posts a lost mark again.
- **Windows that pass.** A window that closes undecided is skipped: the range is unchanged. `close_final()` after the final window:
  - if the final run did not decide but some run did, the range collapses to [h_last, h_last] ("the last honoured figure stands on silence");
  - if no run ever decided, the deployment is VOID and every LIVE position returns both margins.

## 5. Money

- **Floors.** For a range [lo, hi], each party's floor is its entitlement at the worst end of the range for it: Above's floor is E_A(lo), Below's floor is E_B(hi). An infinite end gives the minimum entitlement, which is 0 for both payoff kinds.
- `claim(id)`: credits each party floor − already credited, using the latest fully marked range. `withdraw(amount)` sends credits as a transfer at finality.
- **Invariants.** Each is checked after every money step in the tests and checked by `totals()`:
  - I1: floor_A + floor_B ≤ M_A + M_B, because lo ≤ hi and the payoff is monotone.
  - I2: credits never fall. Ranges only nest (lo never decreases, hi never increases), so floors never fall. No clawback can ever be needed.
  - I3: at the final run, lo = hi = h, so floor_A + floor_B = M_A + M_B exactly. Integer arithmetic leaves no dust.
  - I4: the contract balance ≥ the sum of uncredited margins + credits not yet withdrawn.
  - I5: h_k always lies inside the range that held before run k decided; out-of-band figures are capped at its edge.
- **Policies are just bands:**
  - band 0 at run 0 is "first print only" (the Kalshi and ISDA convention);
  - UNBOUNDED until the final run is "settle on final only";
  - anything in between is "pay early, true-up later".

### 5.1 Worked example (the README and the video)
LINEAR, strike 2.5%, tick 0.5 GEN per 0.1 point, margins 10 GEN each.

| Run (band) | Page says | Honoured | Range | Above floor | Below floor | Released of 20 |
|---|---|---|---|---|---|---|
| 0 (0.6) | 2.3% first estimate | 2.3 | [1.7, 2.9] | 6 | 8 | 14 |
| 1 (0.3) | 2.9% second estimate | 2.9 | [2.6, 2.9] | 10.5 | 8 | 18.5 |
| 2 (0) final | 2.8% revised | 2.8 | [2.8, 2.8] | 11.5 | 8.5 | 20 |

Settling on the first print alone would have paid Below 11 and Above 9, but the final figure entitles Above to 11.5.

## 6. Views
- `terms()`, `runs()`: each run's state, pending tuple, decided tuple and range snapshot.
- `vintages()`: the on-chain vintage ledger, with raw figure, honoured figure, out-of-band excess, label, release date, decision time and mark state.
- `flags()`: silent changes, backward keys, out-of-band excess, skipped windows.
- `honoured_range()`: lo, hi, final yes/no, latest marked run. Other contracts can read it.
- `position(id)`, `positions(from, n)`, `totals()`.

## 7. Stated limits
- The publisher's page is trusted; the contract checks it is the right page, not that the statistics are right.
- English templates only. One series and one period per deployment.
- Revisions beyond the band are capped by design.
- A wrong figure that stays printed for G minutes is honoured within the band; seen-twice reduces this risk but does not remove it.
- Positions cannot be transferred.
- Test GEN only; not investment advice.
- Protocol appeals are not exercised on Studio. Bradbury is a stretch goal.

## 8. Tests (direct mode, GenVM v0.2, plus the v0.6 run through tools/test_v6.sh)
- Every reading rule R0 to R6, with planted instructions in other lines and on the line itself.
- Footnote marks, minus-sign variants, thousands separators, wrong period, previous-period lines, "previously" handling.
- Calendar validation at deploy, with every boundary.
- Seen-twice timing at exactly G and G − 1; vintage key cases; silent change; backward key.
- Out-of-band capping; bands of 0 and UNBOUNDED; void; final by silence; marks out of order and lost.
- Both payoff kinds, asymmetric margins, the named taker, cancel and cut-off boundaries.
- **Property tests:** random revision paths, bands and positions, with I1 to I5 asserted after every step, using a fixed seed and thousands of paths.
- **Mutation testing** on the money and rule code, target 100% killed or documented equivalent.

## 9. Live runs (Studio), recorded and checked against the chain
Fictional publisher "Valdoria Statistics Office", served from our GitHub Pages.
- **A, the worked example:**
  - run 0 decides 2.3;
  - run 1 first shows a silent change (2.4, same key), which is flagged and moves nothing, then the labelled 2.9 decides;
  - the final run decides 2.8;
  - positions: one LINEAR and one BINARY.
- **B, out-of-band and late first print:** run 0 page says "not yet published", so it is skipped; run 1 decides; run 2 shows a figure outside the range, which is capped and flagged; the final run decides.
- **C, void:** never published, so every margin is returned.
- **Every scenario:** a planted instruction on the page. Every transaction and validator vote recorded; `verify.py` re-derives every credit to the wei and checks the deployed code hash.

## 10. Evidence and documents
- Folder `trueup/` in brilliantnodes/genlayer-patterns on its own branch, with the evidence pinned to a commit.
- README with "how consensus binds the money", DESIGN.md, REVIEWERS.md and the recorded runs.
- Studio import link and Explorer link of the A deployment.
- Medium article and video: "When the number changes after you've been paid".
