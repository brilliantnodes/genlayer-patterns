# TrueUp: design (as built)

Design v2 as reviewed by independent AI review agents. §13–15 list what changed after the confirmation, code, package and final confirmation reviews, and override §2–12 where they differ (page limit 30,000 characters, up to 500 anchor lines, no refusal-word list, separate model reasons, close_final may be called again, a claim below credit credits nothing, a posted close caps the counted chain). The finding numbers in brackets refer to those reviews.


## 0. One line

An indexed payment on an official figure that is paid out as soon as the figure is published, then trued up automatically each time the publisher revises it, on a fixed calendar of settlement runs. A final run freezes the figure. **Money that has been released is never needed back.**

- Money held back at any moment ≤ tick × width of the honoured range (tick in wei per printed step, width in printed steps). Everything else is paid out. [I12]
- The model and code read the page independently. Money moves only when the two readers agree. [I7]

## 1. Why this exists
- **Official figures keep moving after they are first published.** US payrolls for the year to March 2025 had been overstated by 911,000 jobs according to the preliminary benchmark (BLS, 9 Sep 2025) and by 862,000 according to the final benchmark (BLS CES benchmark article, Feb 2026), both not seasonally adjusted. Reuters reported 2025 job growth revised from 584,000 to 181,000.
- **Markets dodge revisions.**
  - Kalshi's GDP terms use the value "as documented by the Source Agency on the Expiration Date"; revisions after expiration "will not be accounted for".
  - ISDA inflation trades reference "non-revised" CPI series.
- **Elexon already settles revisions** (Elexon, "BSC Insights"):

  | Run | When |
  |---|---|
  | SF | about 1 month |
  | R1 | about 2 months |
  | R2 | about 5 months |
  | R3 | about 7 months |
  | RF (final) | about 14 months |

  MHHS is moving RF earlier (MHHS-DEL1590, MHHS-DEL4484).
- **Payment uses (the README leads with these, not with betting)** [I12]:
  - a supplier or generator paid on metered or allocated volumes that are re-settled for months;
  - a rent or wage step-up indexed to an inflation print, with a cap and floor;
  - a revenue share or earn-out on an officially published figure.
- **Portal scan** (5 Dec 2026, 02:10 Dubai, all 2,520 accepted Intelligent Contracts in the portal's own listing): no hits for true-up, settlement run, reconciliation run or re-settle; none settles money on revisions. The nearest are correction-aware fact registries, which move no money (README, "How it differs"). [I12]

## 2. Terms, frozen at deploy (sha256 of the canonical terms is stored and checked by verify.py) [nit]

- **Publisher** as printed. The page must print it in its first 12 lines (R1). [nit]
- **Page URL**: one URL whose content changes over time.
- **Line template**, a placeholder grammar parsed by hand-written code (no regex) [I7]:
  - Literal text plus the placeholders `{period}` `{num}` `{label}` and optionally `{date}`.
  - The leading literal is the anchor, at least 8 characters.
  - Example: `VSO-QOG output growth, {period}: {num}% ({label}, released {date})`.
- **Date template**: used only when `{date}` is not in the line template. It is one more template that must match exactly one page line holding `{date}`, e.g. `Release date: {date}`.
- **Reference period** as printed (e.g. `Q3 2026`). It is substituted for `{period}`.
- **Number format** [I10]:
  - decimal separator `.` or `,`;
  - thousands separator: none, `,`, `.`, space, thin space or narrow no-break space;
  - exactly d decimals, 0 to 4;
  - sign rule: `-` and `−` allowed; `+` allowed or refused (a term).
  - Figures are signed integers in printed steps, stored as strings. [I11]
- **Label table** [I8]: 1 to 12 full strings with ranks 1 to 9; equal ranks allowed.
  - The default demo table is: advance estimate 1, second estimate 2, third estimate 3, revised estimate 4, final estimate 5.
  - Several vintages may share a rank. For example, repeated "revised estimate" vintages are fine as long as each has a later release date.
- **Run calendar** [I6, nit]: K runs, 2 ≤ K ≤ 8.
  - Run k has a half-open window [open_k, close_k) and an integer band b_k ≥ 0, or None (unbounded).
  - Windows are strictly ordered and do not overlap.
  - close_k − open_k ≥ 3G + 10 minutes.
  - Bands never increase (None counts as infinite).
  - The last band is 0.
- **Cut-off** T_cut ≤ open_0, and deploy + 10 min ≤ T_cut. Set it before the scheduled release.
- **Seen-twice gap** G ≥ 2 minutes (recorded runs use 3; real use an hour or more).
- **Minimum margin** m_min > 0, so offer spam costs money. [I11]
- **Deploy-time checks:**
  - every template, label, publisher and period string contains no refusal word and no digit outside its placeholders (digits are allowed in the period, e.g. 2026);
  - the calendar rules;
  - the label table has no duplicate strings and no string contained in another;
  - otherwise the deploy raises. [I9]

## 3. Positions (any number per deployment; all settled by the same runs)

- **Sides.** UP gains when the figure is higher; DOWN gains when it is lower. Docs explain the sides as payer and receiver in the payment examples. [I12]
- **Payoff.** One payoff: capped linear. Any monotone payoff would work with the same money rule; the docs say so, and the code has one. [cut]
  - V(h) = clamp(tick × (h − strike), −M_UP, +M_DOWN), with tick > 0 in wei per printed step. [I11]
  - E_UP = M_UP + V and E_DOWN = M_DOWN − V, so they always sum to M_UP + M_DOWN.
- **Calls:**
  - `offer(side, strike, tick, m_up, m_down, taker)` (payable). The maker deposits its own side's margin, which must be at least m_min. `taker` is an optional named counterparty (bilateral use).
  - `take(id)` (payable): the taker deposits exactly the other margin.
  - `cancel(id)`: the maker only, while untaken.
- **Payable refusals never raise** [I11]. These cases return ok: false with a reason and credit the full value back:
  - offer at or after T_cut;
  - a wrong value;
  - a margin below m_min;
  - taking a cancelled, taken or unknown offer;
  - a taker who is not the named taker;
  - taking one's own offer;
  - taking at or after T_cut.

## 4. Runs

### 4.1 The reader: stateless, run on every validator from its own render [B1, B2]
The reading's date is the transaction's UTC date, passed in. A node's local clock is never used. [B1]

1. **Render the page**, as text and as HTML (for footnote marks glued to numbers). A failed render returns N_DARK; over 60,000 characters returns N_TOO_LONG.
2. **Normalise** for matching [I10]:
   - NFKC;
   - NBSP, U+2009 and U+202F become a space;
   - zero-width and direction-override characters are removed;
   - U+2212 becomes `-`;
   - runs of whitespace collapse.
   - The en dash is left as is. A template may not contain one.
   Fields are always parsed from the page's own characters, using the number format.
3. **Code reader**:
   - The anchor lines are the page lines that contain the anchor. More than 20 returns N_TOO_MANY. Among them, the period lines are those that contain the period. Exactly one is required (N_MISSING / N_AMBIGUOUS).
   - That line must match the line template exactly, from start to end, after normalisation (N_TEMPLATE):
     - `{num}` follows the number grammar (N_FORMAT; a glued footnote mark gives N_FOOTNOTE);
     - `{label}` is the longest full match in the table (N_LABEL);
     - `{date}` follows the date grammar: `D Month YYYY`, `Month D, YYYY` with an optional weekday, or `YYYY-MM-DD` (N_DATE).
   - The date must be a real date no later than the reading's date + 1 day (N_DATE).
   - The date template, when used, must match exactly one page line.
   - Refusal words anywhere on the matched line give N_REFUSED. The list: not, no, never, unless, if, would, could, should, may (except as the month), might, projected, forecast, nowcast, unofficial, illustrative, example, withdrawn, erroneous, error. [I9]
4. **Model reader** (the page-level check; this is the model's job) [I7]:
   - The model receives the publisher, the series anchor, the period and the page text. It returns JSON: `{"status": CURRENT|WITHDRAWN|NOT_OFFICIAL|NOT_FOUND, "figure": "<as printed>", "label": "<as printed>", "released": "<as printed>"}`.
   - CURRENT means the page presents this figure as the publisher's current official figure for that period. The model must read the whole page, including banners and notes, so a prose notice ("the Q3 figure in the table contains an error", "test page", "archived copy", "embargoed") makes it WITHDRAWN or NOT_OFFICIAL.
   - Code parses the model's fields with the same grammars:
     - a status other than CURRENT gives N_MODEL_STATUS;
     - an unparsable answer gives N_MODEL_FORMAT;
     - a figure, label rank or date different from the code reader gives N_READERS_DISAGREE.
   - **The model can cause a refusal, never a different figure.** Tests use a stub model that obeys planted instructions to prove it.
5. **Result**: (PUBLISHED, rank, figure, release_date) or (NONE, reason). [I1]

### 4.2 Consensus [I1]
- **Each validator** runs both readers on its own render.
- **When the leader's result is PUBLISHED:** a validator votes yes only if its own tuple is exactly equal.
- **When the leader's result is NONE:** a validator votes yes only if its own kind is NONE. The reason may differ, and NONE changes nothing.
- A malformed leader result gets a no vote.
- **Stored reason:** the leader's reason is stored and shown as "the leader's reason".

### 4.3 After consensus: deterministic run engine [B1, I2, I3]
Compare against the last decided vintage (raw figure, rank, release date):

| Release date vs last decided | Rank | Figure | Classification |
|---|---|---|---|
| no previous vintage, or later | ≥ last rank | any | CANDIDATE |
| later | < last rank | any | flag RANK_BACK |
| same | same | same | REPRINT (no-op) |
| same | same | different | flag SILENT_CHANGE |
| same | different | any | flag RELABEL |
| earlier | any | any | flag BACKWARD |

- Flags are de-duplicated by (kind, key, figure), with first-seen time and a reading count. Lists are capped at 50 per run.
- **Only a CANDIDATE touches the pending slot of run k.** The pending slot belongs to run k and dies at close_k. [I3]
  - With no pending reading, the candidate becomes PENDING (tuple, time).
  - With an identical pending tuple and time − pending time ≥ G, the run **decides**.
  - With a different candidate, the pending reading is replaced and flag CHANGED_WHILE_PENDING is recorded.
  - NONE and flags leave the pending slot as it is.
- Seen-twice means "two readings at least G apart with no different candidate read in between". It does not mean "printed for G minutes". [I3]
- **Deciding run k with raw figure f:**
  - range_before is None (unbounded) or (lo, hi). [nit]
  - h = f if unbounded, else clamp(f, lo, hi). An excess gives flag OUT_OF_BAND with the excess.
  - range_after is (h − b_k, h + b_k) intersected with range_before; it stays None if b_k is None and range_before is None.
- **Skipped runs.** A window that closes undecided is skipped. "A run nobody reads counts as if that vintage was never published." [I5]
  - The README guides callers: one scheduled release per window, and windows of days in real use.
  - Our demos run a public keeper.
- **`close_final()`** [I4]: anyone may call it after the final window if the final run is undecided; it can be called again only if its parent was struck or, after the grace period, to settle on the last counted record (§13–15).
  - If some run decided, the range becomes (h_last, h_last): the last honoured figure stands on silence. With "unbounded until final" this means a skipped final run settles on the last decided vintage, possibly the first print. Stated.
  - If no run decided, the state becomes VOID.

### 4.4 Appeal safety: marks and the parent chain [B3, I4]
- **Records.** Every pending reading, every decision and close_final writes a record and posts a mark to the contract itself with `emit(on="finalized")`. A decision record holds k, the tuple, h, the excess, range_before, range_after, `parent` and `pending` and is hashed:
  - `parent` is the hash of the previous decided record, or GENESIS;
  - `pending` is the hash of the pending record it confirms.
- **Mark arrival.** `mark(kind, k, hash)` accepts only the contract itself as sender. It sets `marked` only if the hash equals the stored record's current hash; otherwise it records flag MARK_MISMATCH. `remark(kind, k)` posts a lost mark again.
- **Effective range** (what money uses) = range_after of the last record in the longest prefix of decided runs where each record:
  1. is marked;
  2. has its pending record marked;
  3. has a parent equal to the hash of the previous record in the prefix.
  - close_final extends the prefix only when it is marked and its parent matches.
  - VOID counts only when marked.
  - Once a close is posted, nothing after its parent counts (§15).
- **Claims never credit a negative difference.** If a floor is ever below what was already credited, nothing is credited and flag FLOOR_BELOW_CREDIT is recorded. This should be unreachable; `test_i3_settle_never_credits_beyond_the_margins` forces it by calling `_settle` with a range outside the credited one. (A late-mark path after a grace-period close reached it in the build before §15; that path is closed.)

## 5. Money
- **Floors** for the effective range:
  - None gives floor_UP = floor_DOWN = 0 (the clamp gives M_UP − M_UP = 0).
  - (lo, hi) gives floor_UP = E_UP(lo) and floor_DOWN = E_DOWN(hi).
- **`claim(id)`** credits each party floor − credited (never negative). Under VOID, each party is credited its own margin. Positions are handled lazily: no loop over positions. [I4]
- **`withdraw(amount)`** sends the credits as a transfer at finality.
- **Invariants**, asserted after every step in the property tests and reported by `totals()`:

  | | Invariant |
  |---|---|
  | I1 | floor_UP + floor_DOWN ≤ M_UP + M_DOWN |
  | I2 | credits never fall |
  | I3 | at a final point, floor_UP + floor_DOWN = M_UP + M_DOWN exactly (no dust) |
  | I4 | balance ≥ uncredited live margins + untaken offers + unwithdrawn credits |
  | I5 | h lies inside range_before |

- **Policies are bands:**
  - b_0 = 0 is first print only (the Kalshi and ISDA convention);
  - None until the final run is "final only";
  - anything in between is pay early, true up later.

### 5.1 Worked example (generated from the grammar in a test) [B4]
- **Terms:**
  - template `VSO-QOG output growth, {period}: {num}% ({label}, released {date})`;
  - d = 1, strike 2.5, tick 0.5 GEN per 0.1 point, margins 10 GEN each;
  - bands 6, 3, 0 (in tenths).
- **Lines:**
  - run 0: `VSO-QOG output growth, Q3 2026: 2.3% (advance estimate, released 30 October 2026)`;
  - run 1: `VSO-QOG output growth, Q3 2026: 2.9% (second estimate, released 26 November 2026)`;
  - run 2: `VSO-QOG output growth, Q3 2026: 2.8% (revised estimate, released 23 December 2026)`.

| Run | Honoured | Range | UP floor | DOWN floor | Paid out of 20 |
|---|---|---|---|---|---|
| 0 | 2.3 | [1.7, 2.9] | 6 | 8 | 14 |
| 1 | 2.9 | [2.6, 2.9] | 10.5 | 8 | 18.5 |
| 2 (final) | 2.8 | [2.8, 2.8] | 11.5 | 8.5 | 20 |

Paying on the first print only would give UP 9 and DOWN 11. The final figure gives UP 11.5 and DOWN 8.5.

## 6. Views (all capped) [nit, I12]
- `terms()` with the digest.
- `runs()`: each run's pending, decision, records, hashes and mark states.
- `vintages()`: at most one decided vintage per run.
- `flags(k)`.
- `honoured_range()`: the effective (marked) range, final yes/no, and the last counted run. Other contracts read this.
- `live_range()`: unmarked, for display.
- `position(id)`, `positions(from, n ≤ 50)`, `totals()`.

## 7. Stated limits
- The publisher's page is trusted.
- One series and period per deployment.
- Revisions beyond the band are capped.
- A run nobody reads is skipped, and that changes the final figure. Keepers matter.
- Seen-twice is not "printed for G minutes".
- Positions are not transferable.
- Test GEN only; not investment advice.
- Protocol appeals are not exercised live, and Bradbury is not used. The parent chain makes payouts safe whatever an appeal does.

## 8. Traps and how each is closed (README table) [I12]
| Trap | Closed by |
|---|---|
| a planted instruction | it can cause only a refusal |
| a fake second line for the period | N_AMBIGUOUS |
| a silent overwrite | flagged; no money moves |
| a prose error notice | the model gives WITHDRAWN |
| the wrong period or the previous quarter's line | template and period |
| a footnoted figure | N_FOOTNOTE |
| a thin-space number | parsed from the page's own characters |
| "May 2026" | month exception |
| a revision larger than expected | capped and flagged |
| a stale render | BACKWARD flag, which does not touch pending |
| an appeal that rewrites history | parent chain |
| trading after publication | cut-off |
| offer spam | minimum margin |
| a lost mark | remark |
| nobody reads the final run | close_final |
| never published | VOID |

## 9. Build order and tests [cut 7]
1. **Pure-Python money engine**, with property tests: thousands of random revision paths, bands (0, None, mixed), random skips, out-of-band figures, replaced parents and marks out of order. I1–I5 are asserted after every step; the seed is fixed.
2. **Run engine** with the classification table, pending lifetime, marks and the parent chain.
3. **Readers**: template compiler, number and date grammars, normalisation, the model check with stub models (obedient to injection, wrong status, garbage).
4. **Offers and payable refusals.**
5. **Contract tests** in direct mode on GenVM v0.2, plus test_v6.sh on v0.6.
6. **Mutation testing** of the money engine, run engine, chain, offers, consensus and readers: 99 of 99 caught, 3 more documented as equivalent (`tools/mutate.py`). [cut 5]
7. **Live runs**, recorded on Saturday 5 December 2026 (final recordings from 13:20 UTC, on the build with §15).
- **Config examples:** `examples/terms/` holds a payroll month and a quarterly GDP figure, with templates matched against real line formats and real calendars, each validated by a unit test. [I7]

## 10. Live runs (Studio; G = 3; windows 25 minutes; our tool is the keeper and retries failed fee simulations) [I6, cut 4]
- **A, the worked example** (a planted instruction in a page note on every stage):
  - run 0 decides 2.3;
  - run 1 first shows a silent change (2.4, same key), which is flagged and moves nothing, then the labelled 2.9 decides;
  - the final run decides 2.8;
  - two positions: one with a named taker, one with asymmetric margins.
- **B, the hard cases:**
  - run 0: a prose banner says the table figure is in error, so the model returns WITHDRAWN and nothing moves; the banner is removed and run 0 decides;
  - run 1: an out-of-band figure is capped and flagged;
  - the final run is not read, so close_final settles on the last honoured figure.
- **C (void):** unit test only.
- **Checks:** every transaction and vote is recorded; verify.py checks every transaction's status and execution result against the chain, the code hash and the terms digest, re-derives every honoured figure, range and parent, recomputes each position's final credits to the wei and checks that recorded claims never decreased.

## 11. Reviewer path [I12]
- The Valdoria page takes `?t0=` in its URL. A JavaScript switch shows each stage at a fixed minute after t0, the pattern already used in CouponCover and DividendDeclared.
- `tools/try.py` prints the constructor arguments for a fresh walk-through starting 15 minutes from now (the cut-off must be at least 10 minutes after the deploy). A reviewer deploys on Studio and calls read and claim. The walk-through takes about 80 minutes.

## 12. Evidence and documents
- Folder `trueup/` on its own branch of brilliantnodes/genlayer-patterns, with the evidence pinned to a commit.
- README: payment uses first; "how consensus binds the money", with the validator_fn snippet; "the model points out problems, code proves the figure"; the traps table; the consumer; "How it differs".
- DESIGN.md, REVIEWERS.md, the recorded runs and checks.
- Studio import link and Explorer link of deployment A.
- Medium article and video.

## 13. Changes after the confirmation review (as built)
- **Period lines.** The template must start with the series anchor followed directly by `{period}`. A line counts only if it holds anchor + period + the text after the period as one string. So "July 2026" lines in a monthly history, or a date that mentions the period, never collide. The anchor-line cap is 500, because the model no longer copies lines.
- **No word bans.** The line-level refusal-word check and the deploy-time bans on refusal words and digits are removed. The exact template already closes the line, and prose elsewhere on the page is the model's job. Labels and literals may hold digits (`SF`, `R1` … `RF`, `(2015=100)`, `D7G7`). The characters next to `{num}` may not be digits.
- **Labels.** Labels only need to differ. The rule that one label may not contain another is replaced by "exactly one full parse of the line".
- **Normalisation.** An explicit map (no NFKC): space-like characters become a space; invisible and direction characters are removed; dash and minus glyphs become `-`; Unicode superscripts become a space, so `2.3¹%` never reads as 2.31; matching ignores case.
- **Stale renders.** A candidate older than the pending reading (an earlier date, or the same date with a lower rank) is flagged BACKWARD and leaves the pending reading alone.
- **Same-day corrections.** The same release date under a strictly higher rank is a CANDIDATE; a lower rank is a RELABEL flag.
- **The page withdraws a figure.** An agreed reading whose leader reason is the model's WITHDRAWN or NOT_OFFICIAL clears the pending reading, so seen-twice starts again.
- **Marks by hash.** Pending marks are kept as a set of hashes, so a slow mark never stalls a replaced or decided pending reading. A decision mark arriving with another hash **strikes** the record. Struck records are skipped, the run can decide again inside its window, later decisions chain from the last good record, and close_final can be called again if its parent was struck.
- **The chain also checks ranges.** Each counted record's range_before must equal the previous counted range.
- **Claims.** A claim never credits a negative difference, side by side. The position is not frozen; a floor below credit is flagged and nothing is credited (since §15, reached only by the test that forces it).
- **Model prompt.** It tells the model not to judge whether the publisher is genuine or an estimate preliminary, and to answer WITHDRAWN or NOT_OFFICIAL only if the page itself says so. The model's fields are compared as values, not strings.
- **Wording.** "Held back ≤ tick × range width". "The model can cause a refusal per reading, never a different figure; a refusal lasting a whole window skips the run."
- **Dates on the live pages** are relative to the run's own day, never later than the day a stage is read. Every stage is tested through the reader.

## 14. Changes after the independent code review (as built)
- **A skipped final run under unbounded bands settles.** A marked SILENCE record counts whenever its parent is a counted record, even when the counted range is unbounded (B1).
- **Strikes cascade.** When a decision is struck, every later decision built on it is struck too: none of them ever counted (B2).
- **Grace-period backstop.** After the final window plus GRACE (one day), if the live head never counted, close_final settles on the last counted record, or VOID if none counted. A final record counts when its parent is any record of the counted chain (B2).
- **The current pending reading's mark is kept on the reading itself, with no cap**, so pending replacements can never make a decision uncountable (B3).
- **Pages.** They carry no visible wording the model's prompt treats as "this figure is not official". The prompt says WITHDRAWN and NOT_OFFICIAL are about this figure only, and that general notes about the publisher or the site are to be ignored. A Studio dry run reads the real pages before the recorded runs (B4).
- **A NONE reason that clears the pending reading must be agreed.** Validators match on whether the reason is the model's WITHDRAWN or NOT_OFFICIAL (I1).
- **The model sees the whole page code reads.** Pages over 30,000 characters are refused whole (I2).
- **Claims.** A claim that would leave either side below its credit, or the two sides above the margins, credits nothing (I3).
- **A repeated mismatching mark is remembered** and never strikes an honest re-decision (I4).
- **Minor fixes:**
  - the label is part of what validators agree on and of the pending hash (equal-rank labels);
  - WITHDRAWN and NOT_OFFICIAL have separate reasons;
  - a model answer of NOT_FOUND, when code found the line, counts as a disagreement;
  - the separators next to {num} are refused;
  - the publisher must have visible characters;
  - the template matcher has a step cap;
  - views show STRUCK runs and `pending_marked`;
  - remark refuses a struck decision;
  - get_positions and get_flags check their bounds;
  - the leader's rank must be an int;
  - close_final after an earlier band 0 has fixed the figure is a no-op.
- **Dashes.** Dash and minus glyphs map to `-` (so an en dash used as a minus reads as a minus). Section 4.1's "the en dash is left as is" is replaced by this.
- **The live script** stops on any off-script outcome instead of retrying it, posts lost marks again after 12 minutes, and never lets a wait for marks block the next window.
- **Tests:**
  - 647 cases in all at that point (92 test functions, 500 of the cases seeds of the random-lifecycle test), on GenVM v0.2 and v0.6 (650 after §15);
  - every finding above has a regression test in tests/direct/test_review.py.

## 15. After the package review (as built)
- **A posted close caps the counted chain** (final confirmation review, finding 1). In the earlier build, a decided run whose marks arrived after a grace-period `close_final` (settled on an earlier record) but before the close's own mark could count for a while: the range narrowed to that run's range, then moved to the earlier figure when the close counted, so `lo` fell once and a position credited at the narrower range kept part of its margins locked. Now `_effective` stops counting after the posted close's parent (and counts nothing after a posted VOID), so the range never widens whatever order the marks arrive in. Three regression tests (`tests/direct/test_review_late.py`) pass now; the two in which the late marks arrive before the close's own mark fail on the earlier build; two new mutants (99 in all) are caught. Both live runs and the consumer runs were recorded again on this build.
- **A consumer.** `examples/consumer/step_up_example.py` (StepUpExample) pays a capped step-up from `honoured_range()`: `step(lo)` before the final run, `step(h)` (or what the receiver was already credited, if more) and the rest of the cap to the payer at the final run, and the unreleased rest of the cap to the payer on VOID. It reads no page and calls no model. 15 tests on v0.2 and v0.6, 16 of 16 mutants caught, live on Studio against both recorded runs (`examples/live-studio-consumer*.json`, `all_ok`). Adding the consumer changed nothing in TrueUp.
- **Wording.** The texts say what was checked: final credits recomputed to the wei and recorded claims never decreasing (not every credit); 95 test functions plus 500 random lifecycles (not "650 tests"); a planted line can block a reading but never change the figure; TrueUp works like Great Britain's settlement runs. The price of a band is stated: a revision bigger than the band is not followed, and the excess is recorded.
- **The payroll figures** are like for like: 911,000 (preliminary benchmark) and 862,000 (final benchmark), both not seasonally adjusted.
- **Test logs** for both runtimes are in `examples/test-logs/`.
