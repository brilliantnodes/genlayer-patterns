#!/usr/bin/env python3
"""Mutation check (pattern of report-reader/tools/mutate.py): break the
contract on purpose, one change at a time, and confirm that the direct-mode
tests catch every break.

    cd coupon-cover && PYTHONPATH=. <venv>/bin/python tools/mutate.py

Each mutant is written to a temporary file and the tests are pointed at it
with CC_CONTRACT; the contract itself is never modified.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "contracts/coupon_cover.py"
TESTS = ["tests/direct/test_coupon_cover.py", "tests/direct/test_reading.py", "tests/direct/test_pages.py"]

MUTANTS = [
    # premium, buy and offer money
    ("premium rounded down", "return _ceil_div(payout * bps, MAX_BPS)", "return payout * bps // MAX_BPS"),
    ("premium not credited to the seller", "self._credit(c.seller, value)  # the premium", "pass  # the premium"),
    ("premium credited to the buyer", "self._credit(c.seller, value)  # the premium", "self._credit(me, value)  # the premium"),
    ("buy accepted at buy_by", 'elif clock >= _times(terms)["buy_by"]:', 'elif clock > _times(terms)["buy_by"]:'),
    ("buy judged on the transaction time, not the clock", "clock = max(st[\"clock\"], now)\n        problem", "clock = now\n        problem"),
    ("the seller may buy", "elif me == c.seller:", "elif False:"),
    ("named buyer ignored", 'elif terms["buyer"] != "" and me != terms["buyer"]:', "elif False:"),
    ("digest not checked", "elif not isinstance(terms_digest, str) or terms_digest != c.digest:", "elif False:"),
    ("a larger premium accepted", 'elif value != int(st["premium"]):', 'elif value < int(st["premium"]):'),
    ("bought twice", 'if st["state"] != "OFFERED":\n            problem = "this cover is "', 'if False:\n            problem = "this cover is "'),
    ("refused value kept", '        self._credit(gl.message.sender_address.as_hex, value)\n        return {"ok": False', '        return {"ok": False'),
    ("offer value not checked", "if value != payout:", "if False:"),
    ("payout floor lowered", "MIN_PAYOUT = 10**15", "MIN_PAYOUT = 10**14"),
    ("payout with a leading zero", '(len(v.strip()) == 1 or v.strip()[0] != "0")', "True"),
    ("premium of 0 bps", 'bps = _int_in(t["premium_bps"], 1, MAX_BPS)', 'bps = _int_in(t["premium_bps"], 0, MAX_BPS)'),
    # outcomes and finality
    ("credited at the decision, before finality", "self.pending = u256(int(self.pending) + amount)\n        gl.get_contract_at",
     "self._credit(to, amount)\n        gl.get_contract_at"),
    ("collateral left locked at the decision", "        self.locked = u256(int(self.locked) - amount)\n        self.pending", "        self.pending"),
    ("confirm credits twice", 'if st["due"] is None or st["finalized"] or outcome_hash', 'if st["due"] is None or outcome_hash'),
    ("confirm ignores the hash", 'if st["due"] is None or st["finalized"] or outcome_hash != _outcome_hash(c.id, st):', 'if st["due"] is None or st["finalized"]:'),
    ("anyone confirms", 'if gl.message.sender_address != gl.message.contract_address:\n            raise gl.vm.UserError("only this contract can confirm',
     'if False:\n            raise gl.vm.UserError("only this contract can confirm'),
    ("trigger pays the seller", 'self._decide(c, st, "TRIGGERED", st["buyer"],', 'self._decide(c, st, "TRIGGERED", c.seller,'),
    ("not-confirmed pays the buyer", 'self._decide(c, st, "NOT_CONFIRMED", c.seller,', 'self._decide(c, st, "NOT_CONFIRMED", st["buyer"],'),
    ("expiry pays the buyer", 'self._decide(c, st, "EXPIRED", c.seller, payout, "no failure-to-pay notice', 'self._decide(c, st, "EXPIRED", st["buyer"], payout, "no failure-to-pay notice'),
    ("remark posts after credited", 'if st["finalized"]:\n            return {"ok": True, "id": c.id, "posted": False', 'if False:\n            return {"ok": True, "id": c.id, "posted": False'),
    ("withdraw above the credit", "if not 0 < amount <= have:", "if not 0 < amount:"),
    ("withdraw does not debit", "self.claims[k] = u256(have - amount)", "self.claims[k] = u256(have)"),
    ("anyone cancels", 'if gl.message.sender_address.as_hex.lower() != c.seller:\n            raise gl.vm.UserError("only the seller can cancel',
     'if False:\n            raise gl.vm.UserError("only the seller can cancel'),
    ("a bought cover cancelled", 'if st["state"] != "OFFERED":\n            raise gl.vm.UserError("only an offer nobody', 'if st["state"] not in ("OFFERED", "ACTIVE"):\n            raise gl.vm.UserError("only an offer nobody'),
    ("lapse before buy_by", 'if st["state"] == "OFFERED" and now >= t["buy_by"]:', 'if st["state"] == "OFFERED":'),
    ("expiry during the reading period", 'elif st["state"] == "ACTIVE" and now >= t["read_close"]:', 'elif st["state"] == "ACTIVE":'),
    ("expiry of an open confirmation", 'elif st["state"] == "CONFIRMING" and now >= self._confirm_times(terms, st)[1]:', 'elif st["state"] == "CONFIRMING":'),
    ("a final cover settles again", 'elif st["state"] in FINAL_STATES:\n            raise', 'elif False:\n            raise'),
    # seen twice and time
    ("one failure reading pays", 'if mode == "first" and r["kind"] == "FAILURE":', 'if False:'),
    ("no gap before the confirmation", 'cf = st["first"]["at"] + terms["confirm_gap_minutes"] * 60', 'cf = st["first"]["at"]'),
    ("gap measured from the grace end", 'st["first"] = {"at": now,', 'st["first"] = {"at": t["read_open"],'),
    ("confirmation a minute early", "if now < cf:", "if now < cf - 60:"),
    ("confirmation window never closes", "if now >= cc:\n                self._save", "if False:\n                self._save"),
    ("reading before the grace end", 'if now < t["read_open"]:', 'if now < t["read_open"] - 3600:'),
    ("reading after the close", 'if now >= t["read_close"]:\n                self._save', 'if False:\n                self._save'),
    ("clock runs back", 'st["clock"] = max(st["clock"], self._now())', 'st["clock"] = self._now()'),
    ("silence decides a confirmation", 'elif mode == "confirm" and r["kind"] == "NO_FAILURE":', 'elif mode == "confirm" and r["kind"] in ("NO_FAILURE", "NOTHING"):'),
    ("no reading decides a confirmation", 'elif mode == "confirm" and r["kind"] == "NO_FAILURE":', 'elif mode == "confirm" and r["kind"] in ("NO_FAILURE", "NO_READING"):'),
    ("a paid notice ends the reading period", 'elif mode == "confirm" and r["kind"] == "NO_FAILURE":', 'elif r["kind"] == "NO_FAILURE":'),
    ("attempts unbounded", 'if len(st["attempts"]) < MAX_ATTEMPTS_KEPT:', "if True:"),
    # terms
    ("buy_by may be after the grace end", "if not now < buy_by < grace_end:", "if not now < buy_by:"),
    ("grace end before the coupon date", "if grace_end < day_start:", "if False:"),
    ("grace end in the past", "if grace_end <= now:", "if False:"),
    ("no five-year limit", "if grace_end > now + MAX_AHEAD_SECONDS:", "if False:"),
    ("reading period of 29 minutes", "MIN_READING_MINUTES = 30", "MIN_READING_MINUTES = 29"),
    ("gap of 9 minutes", "MIN_GAP_MINUTES = 10", "MIN_GAP_MINUTES = 9"),
    ("confirmation window of 29 minutes", "MIN_CONFIRM_MINUTES = 30", "MIN_CONFIRM_MINUTES = 29"),
    ("ISIN check digit ignored", "return _isin_check_digit(s[:11]) == s[11]", "return True"),
    ("issuer's own domain allowed", 'if _domain(h) == _domain(out["issuer_domain"]):', "if False:"),
    ("issuer's subdomain allowed", 'if _domain(h) == _domain(out["issuer_domain"]):', 'if h == out["issuer_domain"]:'),
    ("unknown field allowed", "extra = sorted(k for k in t.keys() if k not in TERMS_KEYS)", "extra = []"),
    ("a page twice", "if len(set(urls)) != len(urls):", "if False:"),
    ("three pages", "MAX_URLS = 2", "MAX_URLS = 3"),
    ("private hosts allowed", "if _is_private_host(_host_of(url)):", "if False:"),
    ("fragment allowed", 'if "#" in url:', "if False:"),
    ("seller as named buyer", "if buyer == seller.lower():", "if False:"),
    ("digest over the raw input", "Cover(id=cid, seller=me.lower(), digest=_digest(terms)", 'Cover(id=cid, seller=me.lower(), digest=_digest({"raw": terms_json})'),
    # the phrase tables
    ("grace-over wording not required on the line", 'and ("G" in c or "X" in c) and _has_date(ln, forms)]', "and _has_date(ln, forms)]"),
    ("coupon date not required on the line", 'and ("G" in c or "X" in c) and _has_date(ln, forms)]', 'and ("G" in c or "X" in c)]'),
    ("grace-over wording from another line completes", 'and ("G" in c or "X" in c) and _has_date', 'and ("G" in cls or "X" in cls) and _has_date'),
    ("failure wording from another line completes", 'if ("F" in c or "X" in c) and ("G"', 'if ("F" in cls or "X" in cls) and ("G"'),
    ("another due date on the line ignored", "any(_other_due_date(ln, coupon_date) or _earlier_date", "any(_earlier_date"),
    ("due words narrowed", 'DUE_WORDS = ("due", "interest", "coupon", "payable")', 'DUE_WORDS = ("payable",)'),
    ("ISO dates not seen as other dates", 'if len(core) == 10 and core[4] == "-"', 'if False and len(core) == 10 and core[4] == "-"'),
    ("dotted dates not seen as other dates", 'elif core.count(".") == 2 and', "elif False and"),
    ("month-first dates not seen as other dates", "elif i + 2 < len(toks) and core in names", "elif False"),
    ("impossible dates counted", "except ValueError:\n                continue", "except ValueError:\n                pass"),
    ("an ISIN line naming two bonds allowed", "len(_isins(lines[blocks[k][0]])) > 1 or ", ""),
    ("an over-long ISIN line allowed", " or len(lines[blocks[k][0]]) > MAX_LINE_CHARS for k in relevant):", " for k in relevant):"),
    ("failure-after-grace table off", '("X", FAILURE_AFTER_GRACE_WORDS), ', ""),
    ("negated failure-after-grace kept", 'if cls in ("F", "X", "P"):', 'if cls in ("F", "P"):'),
    ("grace-over in the future tense again", '"grace period has passed", "grace period passed", ', '"grace period has passed", "grace period passed", "within the grace period", "end of the grace period", '),
    ("'is an event of default' not intent", '"be made within the grace period", "is an event of default", ', '"be made within the grace period", '),
    ("'constitutes an event of default' not intent", '"constitutes an event of default", "will be an event of default",', '"will be an event of default",'),
    ("'may remedy' not intent", '"may remedy", "may cure", ', '"may cure", '),
    ("'to cure' not intent", '"to remedy", "to cure", ', '"to remedy", '),
    ("'if it' not intent", '"if it", "if not", ', '"if not", '),
    ("'only if' not intent", '"only if", "at the end of the grace period"', '"at the end of the grace period"'),
    ("'at the end of the grace period' not intent", '"at the end of the grace period",\n', '\n'),
    ("conditional clauses ignored", 'if c & {"F", "X", "G"} and _conditional(toks):', "if False:"),
    ("conditional wording dropped instead of intent", 'c = (c - {"F", "X", "G"}) | {"I"}', 'c = c - {"F", "X", "G"}'),
    ("'whether' not a condition", 'SUBORDINATORS = ("whether", "if",', 'SUBORDINATORS = ("if",'),
    ("'once' not a condition", '"if", "once", "when",', '"if", "when",'),
    ("'unless' not a condition", '"whenever", "unless", "until",', '"whenever", "until",'),
    ("'where' not a condition", '"until", "where")', '"until")'),
    ("'in case' not a condition", 'return any(toks[i:i + 2] == ["in", "case"] for i in range(len(toks) - 1))', "return False"),
    ("'when due' read as a condition", 'NOT_CONDITIONS = (("when", "due"),)', "NOT_CONDITIONS = ()"),
    ("the line not cut into clauses", 'if ch in ".;:?!" and (i + 1 == len(ln) or ln[i + 1].isspace()) and ends:', "if False:"),
    ("a '.' before a digit cuts the clause", "or (not nxt[0].isdigit() and", "or (True and"),
    ("a '.' after an abbreviation cuts the clause", '(cur.split() or [""])[-1].strip("(") not in ABBREVIATIONS', "True"),
    ("'i.e.' not an abbreviation", '"i.e", "e.g",', '"e.g",'),
    ("'sch' not an abbreviation", '"cl", "sch", "para",', '"cl", "para",'),
    ("'when due' a fact whatever follows", "and (i + 2 == len(toks) or toks[i + 2] in AFTER_WHEN_DUE)", ""),
    ("'when due' a fact only before listed words", "(i + 2 == len(toks) or toks[i + 2] in AFTER_WHEN_DUE)", "(toks[i + 2:i + 3] and toks[i + 2] in AFTER_WHEN_DUE)"),
    ("earlier dates on the line ignored", "_other_due_date(ln, coupon_date) or _earlier_date(ln, coupon_date) for ln in hits", "_other_due_date(ln, coupon_date) for ln in hits"),
    ("earlier full dates ignored", "if any(ymd < want for _i, ymd in _full_dates(line)):\n        return True", "if False:\n        return True"),
    ("earlier month and year ignored", "if (int(yr), MONTH_NUMBER[mo]) < want[:2]:", "if False:"),
    ("'failed to remedy' not failure", '"failed to remedy", "did not remedy", ', '"did not remedy", '),
    ("intent beside failure ignored", 'if f and intent:\n        return "INTENT"', 'if False:\n        return "INTENT"'),
    ("relief beside failure ignored", "if f and (paid or relief):", "if f and paid:"),
    ("paid beside failure ignored", "if f and (paid or relief):", "if f and relief:"),
    ("negation ignored", "if toks[k] in NEGATORS:\n            return True", "if False:\n            return True"),
    ("negation look-back crosses digits", "if any(ch in DIGITS for ch in toks[k]):\n            return False", "if False:\n            return False"),
    ("negated failure counts as failure", '            if neg:\n                cls = "N"', '            if False:\n                cls = "N"'),
    ("negated 'event of default' kept", 'elif cls == "G" and _negated(toks, s, GRACE_NEGATION_WINDOW):', "elif False:"),
    ("longest match off", "if any(s2 <= s and e <= e2 and (e2 - s2) > (e - s) for s2, e2, _c in kept):", "if False:"),
    ("boilerplate table off", '("R", RELIEF_WORDS), ("B", BOILERPLATE_WORDS))', '("R", RELIEF_WORDS))'),
    ("contractions not read", '.replace("n\'t", " not")', ""),
    # the page and the model's copy
    ("a long page cut instead of refused", 'if len(text) > PAGE_CHARS:\n        return "", True', 'if False:\n        return "", True'),
    ("delimiters left in the page", 'text = text.replace(PAGE_BEGIN, " ").replace(PAGE_END, " ").replace("=====", " ")', "text = text"),
    ("source's name anywhere on the page", 'head = _name_words(" ".join(lines[:ANCHOR_LINES]))', 'head = _name_words(" ".join(lines))'),
    ("model's source name not checked", ' or f" {src} " not in f" {_name_words(ans.get(\'source_name_on_page\'))} " \\\n', ' \\\n'),
    ("page kind not checked", 'if str(ans.get("page_kind", "")).strip().lower() != "notices" or f"', 'if f"'),
    ("quote check off", 'if not hits:\n            return "N_QUOTE"', "if not hits:\n            continue"),
    ("completeness check off", "if any(k not in pointed for k in relevant):", "if False:"),
    ("short parts accepted as quotes", "len(cn) >= QUOTE_MIN and cn in ln", "cn in ln"),
    ("relevance ignores the date", " and any(_has_date(lines[i], forms) for i in range(a, b + 1))]", "]"),
    ("relevance ignores the ISIN", "if isin in _isins(lines[a]) and any(", "if any("),
    ("blocks not capped", "out.append((s, min(nxt, s + BLOCK_LINES) - 1))", "out.append((s, nxt - 1))"),
    ("blocks run past the next ISIN line", "out.append((s, min(nxt, s + BLOCK_LINES) - 1))", "out.append((s, min(len(lines), s + BLOCK_LINES) - 1))"),
    ("unclassed notice allowed", 'if "NONE" in classes:\n        return "N_UNCLASSED"', 'if False:\n        return "N_UNCLASSED"'),
    ("mixed block allowed", 'if "MIXED" in classes:\n        return "N_MIXED"', 'if False:\n        return "N_MIXED"'),
    ("failure beside a paid block", 'return "N_MIXED" if ("PAID" in classes or "RELIEF" in classes) else "FAILURE"', 'return "FAILURE"'),
    ("too many notices allowed", "if len(relevant) > MAX_COPIED:", "if False:"),
    ("isin case kept", "for ch in line.upper() + \" \":", "for ch in line + \" \":"),
    ("zero-width characters kept", 'for z in ZERO_WIDTH:\n        s = s.replace(z, "")', 'for z in ():\n        s = s.replace(z, "")'),
    ("ordinals not read", "if core.endswith(suf) and _digits(core[: -len(suf)])", "if False"),
    ("date boundaries off", "if not before.isalnum() and not after.isalnum() and ", "if "),
    # pages combined, and the validators
    ("pages against each other allowed", 'if "FAILURE" in ks and "NO_FAILURE" in ks:\n        return "NO_READING"', 'if False:\n        return "NO_READING"'),
    ("a broken page beside a failure", 'if "NO_READING" in ks or ks == []:', "if ks == []:"),
    ("a dropped page lets the other decide", 'return "NOTHING" if c in NOTHING_CODES else "NO_READING"', 'return "NOTHING" if c in NOTHING_CODES + ("N_DARK", "N_WRONG_PAGE") else "NO_READING"'),
    ("validator ignores the kind", 'return a["kind"] == b["kind"] and', "return True and"),
    ("leader's kind not recomputed", 'if r.get("kind") != want["kind"] or r.get("isin")', 'if r.get("isin")'),
    ("leader's page count not checked", 'len(codes) != len(terms["notice_pages"]) or ', ""),
]


def main() -> int:
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="cc-mutants-"))
    only = sys.argv[1:]
    caught = total = 0
    missed = []
    for i, (label, old, new) in enumerate(MUTANTS, 1):
        if only and str(i) not in only:
            continue
        n = src.count(old)
        if n != 1:
            print(f"SETUP ERROR  {i} {label}: pattern found {n} times")
            return 2
        path = tmp / f"mutant_{i:03d}.py"
        path.write_text(src.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider"],
                           cwd=ROOT, env={**env, "CC_CONTRACT": str(path)}, capture_output=True, text=True)
        ok = r.returncode != 0
        caught += ok
        total += 1
        if not ok:
            missed.append(label)
        print(f"{'caught ' if ok else 'MISSED '} {i:3d} {label}", flush=True)
    print(f"{caught} of {total} mutants caught" + (": missed " + "; ".join(missed) if missed else ""))
    return 0 if caught == total else 1


if __name__ == "__main__":
    sys.exit(main())
