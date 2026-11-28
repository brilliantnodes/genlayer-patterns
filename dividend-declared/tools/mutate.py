#!/usr/bin/env python3
"""Mutation check: break the contract on purpose, one change at a time, and
confirm that the direct-mode tests catch every break.

    cd dividend-declared && PYTHONPATH=. /path/to/venv/bin/python tools/mutate.py [label-substring]

Each mutant is written to a temporary file and the tests are pointed at it with
DD_CONTRACT; the contract itself is never modified. Pattern of ReportReader's
tools/mutate.py.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "contracts/dividend_declared.py"
TESTS = ["tests/direct/test_dividend.py", "tests/direct/test_dividend_rules.py", "tests/direct/test_dividend_review1.py", "tests/direct/test_dividend_review2.py", "tests/direct/test_dividend_final.py", "tests/direct/test_pages.py"]

MUTANTS = [
    # what validators must agree on
    ("amount not compared", 'for k in ("status", "amount", "currency", "record_date"))', 'for k in ("status", "currency", "record_date"))'),
    ("status not compared", 'for k in ("status", "amount", "currency", "record_date"))', 'for k in ("amount", "currency", "record_date"))'),
    ("no-reading reason not compared", 'return a.get("reason", "") == b.get("reason", "")', "return True"),
    ("kind not compared", 'if a["kind"] != b["kind"]:\n        return False', 'if False:\n        return False'),
    ("failed leader accepted", "if not isinstance(leader_result, gl.vm.Return):\n                return False", "if not isinstance(leader_result, gl.vm.Return):\n                return True"),
    ("leader amount of any type", 'isinstance(a, bool) or not isinstance(a, int) or not 0 <= a <= MAX_AMOUNT', "False"),
    ("leader cancellation with an amount", '(r["status"] == "CANCELLED" and a != 0) or ', ""),
    ("leader currency not checked", 'r.get("currency") != t["currency"] or ', ""),
    ("leader record date not checked", ' or r.get("record_date") != t["record_date"]:\n        raise ValueError("bad reading")', ':\n        raise ValueError("bad reading")'),
    ("leader status not checked", 'if r.get("status") not in STATUSES or isinstance(a, bool)', "if isinstance(a, bool)"),
    # anchoring: the right page and the right line
    ("company not on the page", "if f\" {name} \" not in f\" {_name_words(page)} \" or ", "if "),
    ("model's company copy ignored", " or f\" {name} \" not in f\" {_name_words(ans.get('company_name_on_page'))} \":", ":"),
    ("ISIN not on the page", " or isin not in _isin_tokens(str(page).upper()):", ":"),
    ("model's ISIN copy ignored", "if copied_isin != isin or ", "if "),
    ("another class's ISIN on the line", "if any(x != isin for x in on_line):", "if False:"),
    ("cell marks not ignored", "if _flat(copy) in _flat(ln)]", "if copy in ln]"),
    ("excerpt on several lines", "if len(hits) > 1:\n        return _no(\"N2_TWO_ROWS\")", "if False:\n        return _no(\"N2_TWO_ROWS\")"),
    ("not a dividend page", "if not any(x in DIVIDEND_WORDS for x in _words(page)):", "if False:"),
    ("glued footnote marks ignored", 'if marks and any(tok in marks for tok in line.split(" ")):', "if False:"),
    ("record date not compared", ' or _parse_date(rd) != t["record_date"] or ', " or "),
    ("record date not labelled", " or not _labelled(dline, rd):", ":"),
    ("two rows allowed", "if any(k != hits[0] and _shows_date(ln, forms) and _money(ln, fmt) for k, ln in enumerate(lines)):", "if False:"),
    ("label with another year between", "if len(seg) <= LABEL_CHARS and not has_year:", "if len(seg) <= LABEL_CHARS:"),
    # the phrase table
    ("proposed read as declared", 'if st == "PROPOSED":\n        return {"kind": "NOT_DECLARED"}', 'if st == "PROPOSED":\n        st = "DECLARED"'),
    ("cancellation with other classes", ' or found & {"DECLARED", "AMENDED"}:', ":"),
    ("negation ignored", 'if neg_line:\n        return "N2_NEGATION"', 'if False:\n        return "N2_NEGATION"'),
    ("prior qualifiers ignored", 'phrases = [(p, "PRIOR") for p in PRIOR] + [', "phrases = ["),
    ("'No. 47' read as a negation", ' and not (x == "no" and k + 1 < len(w) and all(c in DIGITS for c in w[k + 1]))', ""),
    ("contractions ignored", 'or (x == "t" and k > 0 and w[k - 1].endswith("n")):', "or False:"),
    ("amended loses to declared", 'if "AMENDED" in found:\n        return "AMENDED"', 'if False:\n        return "AMENDED"'),
    ("proposal words dropped", '("intends",), ("intend",),', '("intendz",), ("intend",),'),
    ("'when approved' not a proposal", '("when", "approved"), ', ""),
    # review 1: status rules
    ("postponed decides", 'if "HELD" in found or refuse:', "if refuse:"),
    ("negated cancellation cancels", 'if any(c["neg"] for c in cancels):\n            return "N2_NEGATION"', 'if False:\n            return "N2_NEGATION"'),
    ("conditional cancellation cancels", 'if "PROPOSED" in found or not all(c["near"] for c in cancels)', 'if not all(c["near"] for c in cancels)'),
    ("cancellation of something else cancels", 'if "PROPOSED" in found or not all(c["near"] for c in cancels) or ', 'if "PROPOSED" in found or '),
    ("declared far from the dividend counts", "if decides and (near or (p == (\"approved\",) and divs and any(", "if decides and (True or (p == (\"approved\",) and divs and any("),
    ("'approved by shareholders' not accepted far away", 'if decides and (near or (p == ("approved",) and divs and any(tuple(w[k + 1:k + 1 + len(by)]) == by for by in APPROVED_BY))):', "if decides and near:"),
    ("near means anywhere", "NEAR_WORDS = 6  #", "NEAR_WORDS = 60  #"),
    ("negation far before a cancellation counts", "NEG_BEFORE = 3  #", "NEG_BEFORE = 30  #"),
    ("clauses not split", "    clauses = _clauses(line)\n", "    clauses = [line]\n"),
    ("'May' always a proposal word", '                if p == ("may",) and ((k > 0', '                if False and ((k > 0'),
    ("'will be declared' read as declared", '("will", "be", "declared"), ', ""),
    ("bare 'if' not a condition", '("subject", "to"), ("if",),', '("subject", "to"),'),
    # final check: changes in other clauses and status words in brackets refuse
    ("a cancellation in another clause ignored", "                if cls in (\"CANCELLED\", \"AMENDED\") and not decides:\n                    refuse = True", "                if False:\n                    refuse = True"),
    ("a status word in brackets decides", "                if cls in (\"CANCELLED\", \"AMENDED\", \"DECLARED\") and decides and any(brackets[k:k + len(p)]):\n                    refuse = True",
     "                if False:\n                    refuse = True"),
    ("refusal flag not used", 'if "HELD" in found or refuse:', 'if "HELD" in found:'),
    # review 2: the record-date clause decides; distances
    ("every clause decides", "        deciding = hold[0]\n", "        deciding = None\n"),
    ("two dividends in the deciding clause", "if deciding is not None and ci == deciding and len(divs) > 1:", "if False:"),
    ("record date in no single clause allowed", '        if not hold:\n            return "N2_STATUS"\n        deciding = hold[0]', "        deciding = hold[0] if hold else None"),
    ("brackets counted in distances", "            skip.append(start_depth > 0)", "            skip.append(False)"),
    ("amount span counted in distances", "            for q in range(k, end):\n                skip[q] = True", "            pass"),
    ("'cancel' not a cancellation word", '("cancel",), ', ""),
    ("full-page limit raised", "FULL_CHARS = 100000  #", "FULL_CHARS = 400000  #"),
    # review 1: amounts, record date, share class, full page
    ("unmarked per-share figure not an amount", '            if not (rest.startswith(("per share", "per ordinary share", "/share", "a share")) or s[:i].rstrip(" ").endswith("dps")):\n                continue',
     '            continue'),
    ("record date found inside another date", '        if not (_boundary_before(line, i) and _boundary_after(line, i + len(date_text))):\n            i = line.find(date_text, i + 1)\n            continue',
     '        if False:\n            i = line.find(date_text, i + 1)\n            continue'),
    ("another class on the page, our ISIN not needed on the line", "    if isin not in on_line and any(x != isin for x in _isin_tokens(str(page).upper())):", "    if False:"),
    ("code checks only what the model saw", "        return _interpret(t, ans, page, marks)", "        return _interpret(t, ans, _clean_page(page, PAGE_CHARS), marks)"),
    ("an over-long page read in part", "        if len(raw) > FULL_CHARS:\n            return \"\", set(), True", "        if False:\n            return \"\", set(), True"),
    ("an error while interpreting fails the transaction", "        return _interpret(t, ans, page, marks)\n    except Exception:\n        return _no(\"N2_FORMAT\")",
     "    except ValueError:\n        return _no(\"N2_FORMAT\")\n    return _interpret(t, ans, page, marks)"),
    # amounts and currency
    ("several amounts allowed", "if len(toks) == 1:\n        tok = toks[0]", "if len(toks) >= 1:\n        tok = toks[0]"),
    ("two amounts without from/to", 'elif st == "AMENDED" and len(toks) == 2 and _from_to(line, toks):', "elif len(toks) == 2:"),
    ("amended line pays the old amount", "        tok = toks[1]", "        tok = toks[0]"),
    ("a total read as per share", 'if tok["scaled"] or not _per_share(line):', "if not _per_share(line):"),
    ("per share not required", 'if tok["scaled"] or not _per_share(line):', 'if tok["scaled"]:'),
    ("model's amount copy ignored", 'if amount_copy == "" or amount_copy not in line or len(nums) != 1 or amount_copy[nums[0][0]:nums[0][1]] != tok["num"]:', "if False:"),
    ("currency not checked", 'if _currency_of(tok, line) != t["currency"]:', "if False:"),
    ("pence read as pounds", '(2 if _is_minor(tok) else 0)', "0"),
    ("shared cents guessed", 'return next(iter(on)) if len(on) == 1 else ""', "return cands[0]"),
    ("any number of decimals", "(places > 0 and (not sep or len(frac) != places))", "(places > 0 and not sep)"),
    ("ungrouped thousands allowed", "if len(groups) == 1 and thou and len(whole) > 3:", "if False:"),
    ("leading zeros allowed", 'if len(whole) > 1 and whole[0] == "0" and len(groups) == 1:', "if False:"),
    ("thousands groups of any size", 'any(len(g) != 3 for g in groups[1:])', "False"),
    ("a zero amount opens the payment", 'elif which == "first" and r["amount"] > 0:', 'elif which == "first":'),
    # dates
    ("ambiguous numeric date guessed", "            else:\n                return None  # 05/11/2026", "            else:\n                d, m = a, b  # 05/11/2026"),
    ("weekday not checked", "if weekday >= 0 and day.weekday() != weekday:", "if False:"),
    ("two-digit years", "return int(w) if len(w) == 4 and all(c in DIGITS for c in w) else 0", "return int(w) if len(w) in (2, 4) and all(c in DIGITS for c in w) else 0"),
    # time
    ("clock runs backwards", "now = max(int(self.clock), _to_micros(gl.message_raw[\"datetime\"]) // 10**6)", "now = _to_micros(gl.message_raw[\"datetime\"]) // 10**6"),
    ("first reading after the payment time", 'if s["phase"] == "WAITING_FIRST" and now >= t["payment_time"]:\n            raise', 'if False:\n            raise'),
    ("second reading before the payment time", 'if s["phase"] == "OPEN" and now < t["payment_time"]:', "if False:"),
    ("second reading after the confirm window", 'if s["phase"] == "OPEN" and now >= t["confirm_close"]:\n            raise', 'if False:\n            raise'),
    ("first reading stands early", 'elif s["phase"] == "OPEN" and now >= t["confirm_close"]:', 'elif s["phase"] == "OPEN":'),
    ("lapses early", 'if s["phase"] == "WAITING_FIRST" and now >= t["payment_time"]:\n            self._decide', 'if s["phase"] == "WAITING_FIRST":\n            self._decide'),
    ("record time with no lead", "if rec < now + MIN_RECORD_LEAD:", "if rec < now:"),
    ("payment at the record time", "if pay <= rec:", "if pay < rec:"),
    ("record date not the record time's day", ' or t["record_date"] != _day_of(rec):', ":"),
    ("confirm window of 29 minutes", "MIN_WINDOW_MINUTES = 30", "MIN_WINDOW_MINUTES = 29"),
    ("record balance includes later transfers", "if int(t) <= ts:", "if int(t) < ts + 2:"),
    ("record balance misses transfers at the record time", "if int(t) <= ts:", "if int(t) < ts:"),
    ("claims use today's balance", 'shares = self._balance_at(me, t["record_time"])', "shares = int(self.balances.get(me) or 0)"),
    # money
    ("amended amount not capped", "dep * min(a2, a1) // a1", "dep * a2 // a1"),
    ("amended pays the whole deposit", 'self._decide(div_id, d, "PAY_AMENDED", dep * min(a2, a1) // a1, now)', 'self._decide(div_id, d, "PAY_AMENDED", dep, now)'),
    ("cancelled at the second reading pays", 'if r["status"] == "CANCELLED":\n                s[which] = rec', 'if r["status"] == "CANCELLED" and which == "first":\n                s[which] = rec'),
    ("claim rounds up", 'due = s["pool"] * shares // int(self.supply)\n        if s["paid"]', 'due = -(-s["pool"] * shares // int(self.supply))\n        if s["paid"]'),
    ("claim before finality", 'if not s["finalized"]:\n            raise gl.vm.UserError("not yet: the deciding transaction is not finalized on the network (see remark)")\n        if s["closed"] or',
     'if False:\n            raise gl.vm.UserError("not yet: the deciding transaction is not finalized on the network (see remark)")\n        if s["closed"] or'),
    ("release before finality", 'if not s["finalized"]:\n            raise gl.vm.UserError("not yet: the deciding transaction is not finalized on the network (see remark)")\n        back, did',
     'if False:\n            raise gl.vm.UserError("not yet: the deciding transaction is not finalized on the network (see remark)")\n        back, did'),
    ("claim twice", "if key in self.claimed:", "if False:"),
    ("claim after the claim window", 'if s["closed"] or now >= t["claim_close"]:', 'if s["closed"]:'),
    ("claim on a cancelled dividend", 'if s["phase"] != "FINAL" or not s["outcome"].startswith("PAY_"):', 'if s["phase"] != "FINAL":'),
    ("excess released twice", 'if not s["excess_released"]:', "if True:"),
    ("dust released before every share claimed", 's["claimed_shares"] == int(self.supply)', 's["claimed_shares"] > 0'),
    ("unclaimed never returns", ' or now >= t["claim_close"]):\n            back += s["pool"] - s["paid"]', '):\n            back += s["pool"] - s["paid"]'),
    ("cancelled deposit waits for the claim window", 'if not s["closed"] and (s["pool"] == 0 or ', 'if not s["closed"] and ('),
    ("released dividend stays open", '            s["closed"] = did = True', '            did = True'),
    ("refused declaration keeps the money", "            self._credit(gl.message.sender_address.as_hex, value)\n            return {\"ok\": False", "            return {\"ok\": False"),
    ("anyone declares", "if not problem and gl.message.sender_address.as_hex.lower() != self.issuer:", "if False:"),
    ("zero deposit", "if not problem and value <= 0:", "if not problem and value < 0:"),
    ("withdraw above the credit", "if not 0 < amount <= have:\n            raise gl.vm.UserError(f\"amount must be 1 to {have} wei", "if not 0 < amount:\n            raise gl.vm.UserError(f\"amount must be 1 to {have} wei"),
    ("withdraw does not debit", "self.claims[k] = u256(have - amount)", "self.claims[k] = u256(have)"),
    ("withdrawn not counted", "self.withdrawn = u256(int(self.withdrawn) + amount)", "pass"),
    # finality marks
    ("anyone confirms finality", "if gl.message.sender_address != gl.message.contract_address:", "if False:"),
    ("any decision hash confirms", ' and _decision_hash(div_id, s) == decision_hash', ""),
    ("no finality message", "        gl.get_contract_at(gl.message.contract_address).emit(on=\"finalized\").confirm_final(div_id, h)", "        pass"),
    ("remark posts nothing", '        gl.get_contract_at(gl.message.contract_address).emit(on="finalized").confirm_final(div_id, _decision_hash(div_id, s))\n        return {"ok": True, "id": div_id, "posted": True}',
     '        return {"ok": True, "id": div_id, "posted": True}'),
    # the register
    ("transfer above the balance", 'if not 0 < amount <= have:\n            raise gl.vm.UserError(f"amount must be 1 to {have} shares")', 'if not 0 < amount:\n            raise gl.vm.UserError(f"amount must be 1 to {have} shares")'),
    ("transfer to oneself", "if k_to == me or ", "if "),
    ("duplicate initial holders", " or k in seen or ", " or "),
    ("supply above the cap", "if total > MAX_SUPPLY:", "if False:"),
    # the terms
    ("ISIN check digit not checked", "return str((10 - total % 10) % 10) == s[11]", "return True"),
    ("Luhn on the wrong digits", "        if i % 2 == 0:\n            v *= 2", "        if i % 2 == 1:\n            v *= 2"),
    ("http allowed", 'if not url.startswith("https://"):', 'if not url.startswith(("https://", "http://")):'),
    ("private hosts allowed", "if _is_private_host(_host_of(url)):", "if False:"),
    ("unknown terms keys allowed", "if extra or missing:", "if missing:"),
    ("decimal and thousands separators the same", ' or f["thousands_separator"] == f["decimal_separator"]:', ":"),
    ("seven decimals", "MAX_DECIMALS = 6", "MAX_DECIMALS = 7"),
    # reading plumbing
    ("page delimiters kept", 'text = text.replace(PAGE_BEGIN, " ").replace(PAGE_END, " ").replace("=====", " ")', "text = text"),
    ("dark page sent to the model", 'if page.strip() == "":\n        return _no("N1_PAGE_DARK")', 'if False:\n        return _no("N1_PAGE_DARK")'),
    ("attempts kept without limit", 'if len(s["attempts"]) < MAX_ATTEMPTS_KEPT:', "if True:"),
]


# Equivalent mutant, not counted: removing "rd not in line" from the record date
# check changes nothing, because _labelled() also requires the copied date on the
# line (it searches for it there); the explicit check is kept for clarity.
# Likewise, _has_token(dline, rd) in _interpret is backed by the token check inside _labelled (and the
# other way round), so removing either one alone changes nothing; the _labelled one is counted above,
# tested directly.
EQUIVALENT = [
    ("record date not on the line", 'if rd == "" or not _has_token(dline, rd) or ', 'if rd == "" or '),
]


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else ""  # a label substring, or a range like 1-50
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="dd-mutants-"))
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
                           cwd=ROOT, env={**env, "DD_CONTRACT": str(path)}, capture_output=True, text=True)
        ok = r.returncode != 0
        caught += ok
        total += 1
        print(f"{'caught ' if ok else 'MISSED '} {i:3d} {label}", flush=True)
    print(f"{caught} of {total} mutants caught")
    return 0 if caught == total else 1


if __name__ == "__main__":
    sys.exit(main())
