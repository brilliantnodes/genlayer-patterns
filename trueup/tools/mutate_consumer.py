#!/usr/bin/env python3
"""Mutation check for StepUpExample (examples/consumer): break the consumer on
purpose, one change at a time, and confirm that tests/direct/test_step_up.py
catches every break. Each mutant goes to a temporary file (SU_CONTRACT).

    cd trueup && PYTHONPATH=. python3 tools/mutate_consumer.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "examples/consumer/step_up_example.py"
TESTS = ["tests/direct/test_step_up.py"]

MUTANTS = [
    ("step not floored at 0", "return max(0, min(cap, tick * (h - strike)))", "return min(cap, tick * (h - strike))"),
    ("step not capped", "return max(0, min(cap, tick * (h - strike)))", "return max(0, tick * (h - strike))"),
    ("pays at hi, not lo", "            lo = int(hr[\"lo\"])\n", "            lo = int(hr[\"hi\"])\n"),
    ("credits can fall", "            if owed > paid_r:\n", "            if owed != paid_r:\n"),
    ("settles before final", "            if hr.get(\"final\") and hr.get(\"hi\") == hr.get(\"lo\"):", "            if hr.get(\"hi\") == hr.get(\"lo\"):"),
    ("void ignored", "        if hr.get(\"void\"):", "        if False:"),
    ("void returns too much", "            self._credit(d[\"payer\"], cap - paid_r)", "            self._credit(d[\"payer\"], cap)"),
    ("rest not returned to payer", "                self._credit(d[\"payer\"], rest)\n", "                pass\n"),
    ("pays before the first counted run", "        elif hr.get(\"lo\") is not None:", "        elif True:"),
    ("done deal released again", "        if d[\"done\"]:\n            return", "        if False:\n            return"),
    ("zero cap accepted", "        if not 0 < cap <= MAX_WEI:", "        if not 0 <= cap <= MAX_WEI:"),
    ("zero tick accepted", "        _whole(tick, 1, MAX_WEI, \"tick\")", "        _whole(tick, 0, MAX_WEI, \"tick\")"),
    ("payer can be receiver", "        if r == me:\n", "        if False:\n"),
    ("withdraw sends nothing", "        _Wallet(Address(me)).emit_transfer(value=u256(amount))", "        pass"),
    ("locked not reduced on credit", "            self.locked = u256(int(self.locked) - amount)\n", "            pass\n"),
    ("rest computed from the final step", "                rest = cap - int(d[\"to_receiver\"])", "                rest = cap - owed"),
]

# Equivalent: "withdraw without balance" (have <= 0 -> have < 0): with nothing
# credited, amount 0 becomes 0 and the range check refuses it anyway.


def main() -> int:
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="su-mutants-"))
    caught = total = 0
    for i, (label, old, new) in enumerate(MUTANTS, 1):
        n = src.count(old)
        if n != 1:
            print(f"SETUP ERROR  {label}: pattern found {n} times")
            return 2
        path = tmp / f"mutant_{i:03d}.py"
        path.write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider"],
                           cwd=ROOT, env={**env, "SU_CONTRACT": str(path)}, capture_output=True, text=True)
        ok = r.returncode != 0
        caught += ok
        total += 1
        print(f"{'caught ' if ok else 'MISSED '} {i:3d} {label}", flush=True)
    print(f"{caught} of {total} mutants caught")
    return 0 if caught == total else 1


if __name__ == "__main__":
    sys.exit(main())
