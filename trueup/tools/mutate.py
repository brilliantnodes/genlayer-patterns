#!/usr/bin/env python3
"""Mutation check: break the contract on purpose, one change at a time, and
confirm that the direct-mode tests catch every break.

    cd trueup && PYTHONPATH=. python3 tools/mutate.py [label-substring | 1-50]

Each mutant is written to a temporary file and the tests are pointed at it with
TU_CONTRACT; the contract itself is never modified. Pattern of ReportReader's
tools/mutate.py.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "contracts/trueup.py"
TESTS = ["tests/direct"]

MUTANTS = [
    # the money engine
    ("value not capped below", "return _clamp(int(p[\"tick\"]) * (h - int(p[\"strike\"])), -int(p[\"m_up\"]), int(p[\"m_down\"]))",
     "return min(int(p[\"tick\"]) * (h - int(p[\"strike\"])), int(p[\"m_down\"]))"),
    ("value not capped above", "return _clamp(int(p[\"tick\"]) * (h - int(p[\"strike\"])), -int(p[\"m_up\"]), int(p[\"m_down\"]))",
     "return max(int(p[\"tick\"]) * (h - int(p[\"strike\"])), -int(p[\"m_up\"]))"),
    ("floors at the wrong ends", "return int(p[\"m_up\"]) + _value(p, lo), int(p[\"m_down\"]) - _value(p, hi)",
     "return int(p[\"m_up\"]) + _value(p, hi), int(p[\"m_down\"]) - _value(p, lo)"),
    ("unbounded range pays out", "    if rng is None:\n        return 0, 0\n    lo, hi = rng", "    if rng is None:\n        return int(p[\"m_up\"]), 0\n    lo, hi = rng"),
    ("clamp wrong", "return lo if x < lo else hi if x > hi else x", "return lo if x < lo else x"),
    # the range engine
    ("figure not clamped into the range", "        h = _clamp(f, rng[0], rng[1])\n", "        h = f\n"),
    ("range not intersected low", "lo, hi = max(lo, rng[0]), min(hi, rng[1])", "lo, hi = lo, min(hi, rng[1])"),
    ("range not intersected high", "lo, hi = max(lo, rng[0]), min(hi, rng[1])", "lo, hi = max(lo, rng[0]), hi"),
    ("band ignored", "    lo, hi = h - band, h + band\n", "    lo, hi = h - band - 1, h + band\n"),
    ("unbounded band narrows", "        return h, excess, (None if rng is None else (rng[0], rng[1]))", "        return h, excess, (h, h)"),
    ("excess not recorded", "        excess = f - h\n", "        excess = 0\n"),
    # the classification table
    ("later date, lower rank accepted", "return \"CANDIDATE\" if rank >= lrank else \"RANK_BACK\"", "return \"CANDIDATE\""),
    ("silent change accepted", "return \"REPRINT\" if figure == lfig else \"SILENT_CHANGE\"", "return \"REPRINT\" if figure == lfig else \"CANDIDATE\""),
    ("same-day correction refused", "        if rank > lrank:\n            return \"CANDIDATE\"", "        if rank > lrank:\n            return \"RELABEL\""),
    ("relabel accepted", "        if rank < lrank:\n            return \"RELABEL\"", "        if rank < lrank:\n            return \"CANDIDATE\""),
    ("backward accepted", "    return \"BACKWARD\"\n\n\ndef _h(", "    return \"CANDIDATE\"\n\n\ndef _h("),
    ("reprint treated as new", "return \"REPRINT\" if figure == lfig", "return \"CANDIDATE\" if figure == lfig"),
    # seen twice and pending
    ("seen once decides", "if same and now - p[\"at\"] >= t[\"gap_minutes\"] * 60:", "if same:"),
    ("gap off by one", "if same and now - p[\"at\"] >= t[\"gap_minutes\"] * 60:", "if same and now - p[\"at\"] > t[\"gap_minutes\"] * 60 - 2:"),
    ("stale render replaces pending", "(date < r[\"pending\"][\"date\"] or (date == r[\"pending\"][\"date\"] and rank < r[\"pending\"][\"rank\"])):",
     "False:"),
    # windows
    ("read before the window", "        if now < w[\"open\"]:\n", "        if now < w[\"open\"] - 60:\n"),
    ("read at the close", "        if now >= w[\"close\"]:\n            raise gl.vm.UserError(f\"run {k} closed", "        if now > w[\"close\"]:\n            raise gl.vm.UserError(f\"run {k} closed"),
    ("decided run read again", "        if r[\"decision\"] is not None and not r[\"decision\"].get(\"struck\"):\n            raise gl.vm.UserError(f\"run {k} is decided\")",
     "        if False:\n            raise gl.vm.UserError(f\"run {k} is decided\")"),
    # the parent chain and marks
    ("unmarked decision counts", "ok = dec.get(\"marked\") is True and ", "ok = "),
    ("parent not checked", "                and dec[\"parent\"] == prev and _rng_of(dec[\"before\"]) == rng", "                and _rng_of(dec[\"before\"]) == rng"),
    ("range before not checked", "                and dec[\"parent\"] == prev and _rng_of(dec[\"before\"]) == rng", "                and dec[\"parent\"] == prev"),
    ("record hash not rechecked", "dec.get(\"hash\") == _decision_hash(dec) and ", ""),
    ("mark accepted from anyone", "        if gl.message.sender_address != gl.message.contract_address:\n            raise gl.vm.UserError(\"only this contract posts marks",
     "        if False:\n            raise gl.vm.UserError(\"only this contract posts marks"),
    ("wrong decision mark accepted", "            ok = d is not None and d[\"hash\"] == h == _decision_hash(d)", "            ok = d is not None"),
    ("mismatch does not strike", "                    d[\"struck\"] = True", "                    pass"),
    ("last decided ignores struck", "            if d is not None and not d.get(\"struck\"):\n                return d", "            if d is not None:\n                return d"),
    ("parent not stored", "\"parent\": GENESIS if last is None else last[\"hash\"], \"pending\": r[\"pending\"][\"hash\"], \"at\": now}",
     "\"parent\": GENESIS, \"pending\": r[\"pending\"][\"hash\"], \"at\": now}"),
    # close_final
    ("close before the final window ends", "        if now < t[\"runs\"][-1][\"close\"]:", "        if now < t[\"runs\"][-1][\"close\"] - 60:"),
    ("silence settles on the wrong figure", "\"h\": None if last is None else last[\"h\"],", "\"h\": None if last is None else last[\"figure\"],"),
    # money paths
    ("void pays the wrong margins", "            fu, fd = int(p[\"m_up\"]), int(p[\"m_down\"])\n        else:\n            fu, fd = _floors(p, eff[\"range\"])\n        du, dd",
     "            fu, fd = int(p[\"m_down\"]), int(p[\"m_up\"])\n        else:\n            fu, fd = _floors(p, eff[\"range\"])\n        du, dd"),
    ("locked not reduced", "        self.locked = u256(int(self.locked) - du - dd)", "        self.locked = u256(int(self.locked) - du)"),
    ("credit to the wrong side", "            self._credit(p[\"up\"], du)", "            self._credit(p[\"down\"], du)"),
    ("withdraw keeps the credit", "        self.claims[k] = u256(have - amount)", "        self.claims[k] = u256(have)"),
    # offers
    ("offer after the cut-off", "        if now >= t[\"cutoff\"]:\n            return self._refuse(f\"trading closed at {_fmt(t['cutoff'])} UTC\", value, me)\n        if side",
     "        if False:\n            return self._refuse(f\"trading closed at {_fmt(t['cutoff'])} UTC\", value, me)\n        if side"),
    ("take after the cut-off", "        if now >= t[\"cutoff\"]:\n            return self._refuse(f\"trading closed at {_fmt(t['cutoff'])} UTC\", value, me)\n        if p[\"state\"]",
     "        if False:\n            return self._refuse(f\"trading closed at {_fmt(t['cutoff'])} UTC\", value, me)\n        if p[\"state\"]"),
    ("minimum margin on one side only", "(m_down, mm, MAX_WEI, \"m_down\")", "(m_down, 0, MAX_WEI, \"m_down\")"),
    ("wrong maker value accepted", "        if value != own:\n            return self._refuse", "        if value < own:\n            return self._refuse"),
    ("wrong taker value accepted", "        if value != need:\n            return self._refuse", "        if value < need:\n            return self._refuse"),
    ("named taker ignored", "        if p[\"named\"] and me != p[\"named\"]:", "        if False:"),
    ("maker takes its own offer", "        if me == p[\"maker\"]:\n            return self._refuse", "        if False:\n            return self._refuse"),
    ("taken offer taken again", "        if p[\"state\"] != \"OFFERED\":\n            return self._refuse", "        if p[\"state\"] == \"CANCELLED\":\n            return self._refuse"),
    ("refusal keeps the value", "        self._credit(me, value)\n        return {\"ok\": False", "        return {\"ok\": False"),
    ("cancel by anyone", "        if p[\"maker\"] != me:\n            raise gl.vm.UserError(\"only the maker can cancel\")", "        if False:\n            raise gl.vm.UserError(\"only the maker can cancel\")"),
    ("cancel a live position", "        if p[\"state\"] != \"OFFERED\":\n            raise gl.vm.UserError(\"only an untaken offer", "        if p[\"state\"] == \"CANCELLED\":\n            raise gl.vm.UserError(\"only an untaken offer"),
    # consensus
    ("kind not compared", "    if a[\"kind\"] != b[\"kind\"]:\n        return False\n    if a[\"kind\"] == \"NONE\":", "    if a[\"kind\"] == \"NONE\":"),
    ("leader figure form not checked", "fig != str(int(fig)) or ", ""),
    # readers
    ("model figure not compared", "    if str(fig) != code[\"figure\"] or rank != code[\"rank\"] or date != code[\"date\"]:",
     "    if rank != code[\"rank\"] or date != code[\"date\"]:"),
    ("model date not compared", "    if str(fig) != code[\"figure\"] or rank != code[\"rank\"] or date != code[\"date\"]:",
     "    if str(fig) != code[\"figure\"] or rank != code[\"rank\"]:"),
    ("model label not compared", "    if str(fig) != code[\"figure\"] or rank != code[\"rank\"] or date != code[\"date\"]:",
     "    if str(fig) != code[\"figure\"] or date != code[\"date\"]:"),
    ("two lines allowed", "    if len(cand) > 1:\n        return _no(\"N_AMBIGUOUS\")", "    if False:\n        return _no(\"N_AMBIGUOUS\")"),
    ("publisher not checked", "    if not any(pub in ln for ln in lines[:PUBLISHER_LINES]):", "    if False:"),
    ("footnotes ignored", "    if any(_has_token(line, m) for m in marks):", "    if False:"),
    ("future date allowed", "    if datetime.fromisoformat(date + \"T00:00:00+00:00\").toordinal() > nxt:", "    if False:"),
    ("decimals not enforced", "if (places == 0 and sep) or (places > 0 and (not sep or len(frac) != places))", "if (places == 0 and sep)"),
    ("minus ignored", "        sign, s = -1, s[1:]", "        sign, s = 1, s[1:]"),
    ("plus always allowed", "        if not fmt[\"plus_sign\"]:\n            return None", "        if False:\n            return None"),
    ("date line count not checked", "        if len(found) != 1:\n            return _no(\"N_DATE_LINE\")", "        if not found:\n            return _no(\"N_DATE_LINE\")"),
    ("weekday not checked", "    if weekday >= 0 and day.weekday() != weekday:\n        return None", "    if False:\n        return None"),
    ("too-long page read", "        if len(raw) > FULL_CHARS:", "        if False:"),
    # terms
    ("bands may increase", "        if prev_band is not None and (b is None or b > prev_band):", "        if False:"),
    ("final band not zero", "    if rr[-1][\"band\"] != 0:", "    if False:"),
    ("short windows allowed", "        if c - o < (3 * g + 10) * 60 or", "        if c - o < 0 or"),
    ("overlapping runs allowed", "        if prev_close is not None and o < prev_close:", "        if False:"),
    ("cut-off after run 0", "    if not now + MIN_CUTOFF_LEAD <= cut <= rr[0][\"open\"]:", "    if not now + MIN_CUTOFF_LEAD <= cut:"),
    ("period not right after the anchor", "    if not tpl[len(head):].startswith(\"{period}\") or ", "    if "),
    # replaced patterns (after the code review)
    ("pending compared without the figure", "p[\"label\"] == res[\"label\"] and p[\"figure\"] == str(fig) and p[\"date\"] == date", "p[\"label\"] == res[\"label\"] and p[\"date\"] == date"),
    ("pending compared without the date", "p[\"label\"] == res[\"label\"] and p[\"figure\"] == str(fig) and p[\"date\"] == date", "p[\"label\"] == res[\"label\"] and p[\"figure\"] == str(fig)"),
    ("withdrawn keeps pending", "        elif res[\"reason\"] in CLEARS_PENDING and r[\"pending\"] is not None:", "        elif False:"),
    ("pending mark not needed", "and pending_marked \\\n", "\\\n"),
    ("struck record counts", "            if dec is None or dec.get(\"struck\") or broken:", "            if dec is None or broken:"),
    ("unmarked final counts", "            if fr.get(\"marked\") is True and fr.get(\"hash\") == _final_hash(fr) and fr[\"parent\"] in chain:", "            if fr[\"parent\"] in chain:"),
    ("final on a parent outside the chain", "and fr[\"parent\"] in chain:", "and True:"),
    ("silence with another figure", " and chain[fr[\"parent\"]][2] == int(fr[\"h\"]):", ":"),
    ("closed twice", "        if self.final and json.loads(self.final)[\"parent\"] == (GENESIS if last is None else last[\"hash\"]):\n            raise", "        if False:\n            raise"),
    ("backstop before the grace period", "and now >= t[\"runs\"][-1][\"close\"] + GRACE:", "and True:"),
    ("negative difference credited", "        if du < 0 or dd < 0 or max(fu, int(p[\"cred_up\"])) + max(fd, int(p[\"cred_down\"])) > int(p[\"m_up\"]) + int(p[\"m_down\"]):", "        if False:"),
    ("strike does not cascade", "            if dj is not None and not dj.get(\"struck\") and dj[\"parent\"] in dead_set:", "            if False:"),
    ("repeated bad mark strikes again", " or h in r.get(\"bad_marks\", []):", ":"),
    ("current pending mark not kept", "                p[\"marked\"] = True  # no cap", "                pass  # no cap"),
    ("figure not compared", "and a[\"figure\"] == b[\"figure\"] and a[\"date\"] == b[\"date\"]", "and a[\"date\"] == b[\"date\"]"),
    ("rank not compared", "return a[\"rank\"] == b[\"rank\"] and a[\"label\"] == b[\"label\"]", "return a[\"label\"] == b[\"label\"]"),
    ("date not compared", "and a[\"figure\"] == b[\"figure\"] and a[\"date\"] == b[\"date\"]", "and a[\"figure\"] == b[\"figure\"]"),
    ("label not compared", " and a[\"label\"] == b[\"label\"] and", " and"),
    ("none reasons not compared", "        return (a[\"reason\"] in CLEARS_PENDING) == (b[\"reason\"] in CLEARS_PENDING)", "        return True"),
    ("leader label not checked", "    if type(rank) is not int or not any(x[\"text\"] == lab and x[\"rank\"] == rank for x in t[\"labels\"]):", "    if type(rank) is not int:"),
    ("leader rank type not checked", "    if type(rank) is not int or not any(", "    if not any("),
    ("withdrawn read as current", "    if ans[\"status\"] == \"WITHDRAWN\":\n        return _no(\"N_MODEL_WITHDRAWN\")", "    if False:\n        return _no(\"N_MODEL_WITHDRAWN\")"),
    ("not official read as current", "    if ans[\"status\"] == \"NOT_OFFICIAL\":\n        return _no(\"N_MODEL_NOT_OFFICIAL\")", "    if False:\n        return _no(\"N_MODEL_NOT_OFFICIAL\")"),
    ("digit before num allowed", "            if before[-1:] in DIGITS + \"+-\" + seps and before != \"\":", "            if False:"),
    ("separator after num allowed", "            if after[:1] != \"\" and (after[:1] in DIGITS + seps or", "            if after[:1] != \"\" and (after[:1] in DIGITS or"),
    ("publisher may be invisible", "    if len(_norm(out[\"publisher\"])) < 3:", "    if False:"),
    ("long page shown in part", "        if len(raw) > FULL_CHARS:", "        if len(raw) > FULL_CHARS * 3:"),
    # the posted close caps the chain (confirmation review, finding 1)
    ("a posted close does not cap the chain", "            if prev == cap:\n                broken = True", "            if False:\n                broken = True"),
    ("a posted VOID does not cap the chain", "        prev, rng, last, broken = GENESIS, None, -1, cap == GENESIS", "        prev, rng, last, broken = GENESIS, None, -1, False"),
]

# Equivalent, not counted: once a record fails, the next record's parent can only
# match the failed record's hash, so the parent check alone already stops the
# chain; the "broken" flag is kept as a second guard (it also keeps close_final's
# record from counting after a break, which its own parent check also ensures).
# Equivalent in practice: a second full parse of one line needs a label that
# contains the template's own following text plus a second valid field after it;
# with exact field grammars and fixed literals no such table passed our attempts.
# The "exactly one parse" rule is kept as a guard.
# Also equivalent: "withdraw more than credited" (u256 refuses the negative balance
# and the write fails anyway).
EQUIVALENT = [
    ("ambiguous template match allowed", "    if len(ms) != 1:\n", "    if len(ms) == 0:\n"),
    ("withdraw more than credited", "        if not 0 < amount <= have:", "        if not 0 < amount:"),
    ("chain continues after a break", "            if not ok:\n                broken = True\n                continue", "            if not ok:\n                continue"),
]


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else ""  # a label substring, or a range like 1-50
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="tu-mutants-"))
    caught = total = 0
    for i, (label, old, new) in enumerate(MUTANTS, 1):
        if only and "-" in only and only.replace("-", "").isdigit():
            lo, hi = (int(x) for x in only.split("-"))
            if not lo <= i <= hi:
                continue
        elif only and only not in label:
            continue
        n = src.count(old)
        if n != 1:
            print(f"SETUP ERROR  {label}: pattern found {n} times")
            return 2
        path = tmp / f"mutant_{i:03d}.py"
        path.write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider"],
                           cwd=ROOT, env={**env, "TU_CONTRACT": str(path)}, capture_output=True, text=True)
        ok = r.returncode != 0
        caught += ok
        total += 1
        print(f"{'caught ' if ok else 'MISSED '} {i:3d} {label}", flush=True)
    print(f"{caught} of {total} mutants caught")
    return 0 if caught == total else 1


if __name__ == "__main__":
    sys.exit(main())
