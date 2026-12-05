# Reviewing TrueUp in ten minutes

1. **The one rule** (`_decide_range`, `_floors` near the top of `contracts/trueup.py`): the honoured figure is clamped into the current range, the range shrinks to `[h − band, h + band]` within itself, and each side is owed its worst case over the range. Ranges only nest, so credits only rise. `tests/direct/test_property.py` checks this over 5,000 random paths and 40 random contract lifecycles.
2. **Consensus** (`read`, `_read`, `_same`): every validator renders the page and runs both readers. It votes yes only if its own (kind, rank, integer figure, release date) equals the leader's. The model's answer can only turn a reading into a refusal (`test_the_model_never_changes_the_figure`, `test_planted_instruction_obeyed_by_the_model_moves_nothing`).
3. **What moves money** happens only after consensus, in deterministic code:
   - the classification table (`_classify`);
   - seen-twice and the pending rules (`read`);
   - the decision record with its parent hash (`_decide`);
   - the effective chain (`_effective`), which counts a decision only when its own mark and its pending reading's mark have arrived and its parent and range-before match the previous counted record.
4. **Refusals never take money.** Payable refusals in `offer` and `take` credit the value back (`test_payable_refusals_credit_the_value_back`). The books add up after every test (`balanced`): paid_in = locked + credited + withdrawn.
5. **Live runs**: open `examples/live-studio-a-check.json` and `-b-check.json`. They contain:
   - the deployed code hash, which equals this file;
   - every honoured figure and range, recomputed independently;
   - every credit, recomputed to the wei;
   - the validator votes.
6. **Try it** with `python3 tools/try.py` (about 80 minutes on Studio).

**Where to look for weak points**
- `close_final` and struck records: section 13 of DESIGN.md.
- The template matcher `_match`: exactly one full parse of the line is required.
- The stated limits at the end of the README.
