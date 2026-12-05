# Reviewing TrueUp in ten minutes

1. **The one rule** (`_decide_range`, `_floors` near the top of `contracts/trueup.py`): the honoured figure is clamped into the current range, the range shrinks to `[h − band, h + band]` within itself, and each side is owed its worst case over the range. Ranges only nest, so credits only rise. `tests/direct/test_property.py` checks this over 5,000 random paths through the pure engine and 500 random contract lifecycles (2 to 5 runs each).
2. **Consensus** (`read`, `_read`, `_same`): every validator renders the page and runs both readers. It votes yes only if its own (kind, rank, label, integer figure, release date) equals the leader's; for a refusal, only whether the reason clears the pending reading must match. The model's answer can only turn a reading into a refusal (`test_the_model_never_changes_the_figure`, `test_planted_instruction_obeyed_by_the_model_moves_nothing`).
3. **What moves money** happens only after consensus, in deterministic code:
   - the classification table (`_classify`);
   - seen-twice and the pending rules (`read`);
   - the decision record with its parent hash (`_decide`);
   - the effective chain (`_effective`), which counts a decision only when its own mark and its pending reading's mark have arrived and its parent and range-before match the previous counted record.
4. **Refusals never take money.** Payable refusals in `offer` and `take` credit the value back (`test_payable_refusals_credit_the_value_back`). The books are checked by `balanced` (`tests/direct/base.py`) in the flow, rules, review and property tests, including after every run of the 500 random lifecycles: paid_in = locked + credited + withdrawn, and withdrawn equals what was actually sent.
5. **Live runs**: open `examples/live-studio-a-check.json` and `-b-check.json`. They contain:
   - every transaction's status and execution result, compared with the chain;
   - the deployed code hash, which equals `contracts/trueup.py`;
   - every honoured figure, range and parent, recomputed independently;
   - each position's final credits, recomputed to the wei, and the claims recorded during the run, checked never to decrease;
   - the validator votes.
   The consumer's record and check are `examples/live-studio-consumer.json` and `-consumer-check.json`.
6. **Try it** with `python3 tools/try.py` (about 80 minutes on Studio).

**Where to look for weak points**
- `close_final`, struck records, the grace-period backstop and the posted-close cap: DESIGN.md §13–15 (the late-mark tests are in `tests/direct/test_review_late.py`).
- The template matcher `_match`: exactly one full parse of the line is required.
- The stated limits at the end of the README.
