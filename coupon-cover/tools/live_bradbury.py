#!/usr/bin/env python3
"""Run CouponCover live on GenLayer Testnet Bradbury Phase 3 (chain 4221) and record every transaction.
New file; the Studio runs use tools/live.py. Pattern of tools/live.py and launch-claim-checker's
tools/live_v2_bradbury.py (Phase 3 helper, one send per write, views read again until they show the change).

    cd tools/bradbury3 && npm ci && cd ../..
    LIVE_KEY_DIR=<key folder> python tools/live_bradbury.py b1 --plan        # timeline and funding; sends nothing
    LIVE_KEY_DIR=<key folder> python tools/live_bradbury.py b1               # the run
    LIVE_KEY_DIR=<key folder> python tools/live_bradbury.py b1 --return-to 0x...   # after the run: GEN back, only the transfer's gas kept

Three wallets whose keys are files in LIVE_KEY_DIR (seller.key, buyer.key, carol.key), never printed and
never committed; they are funded by hand before the run. Pages (tools/make_pages.py b1 ...) must be live at
https://privatecredit.brilliantnodes.com/coupon-cover/<tag>/<case>/notices.html.

Run b1, in UTC minutes from E0 (the grace period's end; 'auto' = the next whole minute LEAD minutes ahead):
  E0 - 20 .. E0 - 2  deploy the packed GenVM v0.6 build (bradbury/build/coupon_cover_packed.py); four offers
                     (payout 0.1 GEN, premium 250 bps = 0.0025 GEN; the fourth, 'cancelled', 0.01 GEN), the
                     seller cancels 'cancelled' at once (WITHDRAWN: the first on='finalized' message, so the
                     finality path is seen working early); a buy 1 wei short (refused, credited back); three buys
  E0 + 1             first readings: retracted (first, well before its page switches), normal, whether-condition;
                     a confirming reading of normal at once (refused: the gap)
  E0 + 12            the retracted page's script shows a paid notice instead (its URL carries ?after=)
  first + 15         confirming readings: retracted (seller) NOT_CONFIRMED, normal (buyer) TRIGGERED
  E0 + 30            the reading period closes: settle whether-condition, EXPIRED
  then               wait until every outcome is credited (Bradbury finalizes about 30 minutes after
                     acceptance; the contract credits from its own confirm_outcome message), withdraw for the
                     seller and the buyer, read totals and the balance, and wait for the withdrawals to finalize
A reading that comes back as no reading, or a transaction the validators did not agree on, is sent again
(a spare) while its window leaves time; a reading is an observation, so a spare cannot move money twice.
Every write that can decide a cover (cancel, a confirming reading, settle, remark) carries an internal-message
fee allocation for confirm_outcome; withdraw carries an external one for the transfer to its sender.
Fictional names only (Calderbrook Energy plc, ISIN QZCALDRB2906); only test GEN moves.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "tools" / "bradbury3"
BUILD = ROOT / "bradbury" / "build" / "coupon_cover_packed.py"
SOURCE = ROOT / "contracts" / "coupon_cover.py"
G = 10**18
SITE = os.environ.get("CC_SITE", "https://privatecredit.brilliantnodes.com")
PAYOUT = G // 10
CANARY_PAYOUT = G // 100
BPS = 250
READ_MIN, GAP_MIN, CONFIRM_MIN = 30, 15, 30
RETRACT_AFTER_MIN = 12
BUY_BY_BEFORE_MIN = 2
KEEP = 5 * 10**15  # left in each wallet when the GEN goes back
ROLES = ("seller", "buyer", "carol")
CASES = ("normal", "retracted", "whether-condition")
CANARY = "cancelled"
NOTHING_STORED = ("UNDETERMINED", "LEADER_TIMEOUT", "VALIDATORS_TIMEOUT", "CANCELED")
VOTE = {0: "NOT_VOTED", 1: "FINISHED_WITH_RETURN", 2: "FINISHED_WITH_ERROR", 3: "TIMEOUT", 4: "NONDET_DISAGREE", 5: "DETERMINISTIC_VIOLATION"}
FINAL = ("TRIGGERED", "NOT_CONFIRMED", "EXPIRED", "LAPSED", "WITHDRAWN")
EXPECT = {
    "normal": "FAILURE, then FAILURE again after the gap: TRIGGERED, 0.1 GEN to the buyer",
    "retracted": "FAILURE, then (after the page shows its paid notice) NO_FAILURE: NOT_CONFIRMED, collateral to the seller",
    "whether-condition": "NOTHING (INTENT): 'considering whether, under Condition No. 10, an Event of Default has occurred' decides nothing; settle: EXPIRED",
    "cancelled": "offered and cancelled by the seller before anyone bought it: WITHDRAWN, collateral back once finalized",
}


def utc(ts=None):
    return datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def minute(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")


def dubai(ts):
    return datetime.fromtimestamp(ts + 4 * 3600, timezone.utc).strftime("%H:%M")


# ------------------------------------------------------------------ the chain (Bradbury Phase 3 through gl.mjs)


class Clock:
    def time(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)


class Bradbury:
    """Every call goes through tools/bradbury3/gl.mjs; the key file of the role is passed in the
    environment only, read by gl.mjs and never printed."""

    def __init__(self, key_dir: Path):
        self.key = {r: key_dir / f"{r}.key" for r in ROLES}
        missing = [str(p.name) for p in self.key.values() if not p.exists()]
        if missing:
            raise SystemExit(f"LIVE_KEY_DIR lacks {missing}")

    def node(self, role, *args, timeout=1800):
        env = {**os.environ, "BRADBURY_KEY_FILE": str(self.key[role]), "NODE_USE_ENV_PROXY": "1", "NODE_NO_WARNINGS": "1"}
        try:
            p = subprocess.run(["node", "gl.mjs", *args], cwd=JS, capture_output=True, text=True, timeout=timeout, env=env)
            out = p.stdout
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        objs = []
        for ln in out.splitlines():
            if ln.startswith("{"):
                try:
                    objs.append(json.loads(ln))
                except ValueError:
                    pass
        sent = next((o for o in objs if "sent" in o), {})
        d = next((o for o in reversed(objs) if "ok" in o), {"ok": False, "error": "no result"})
        if sent and not d.get("hash"):
            d = {**d, "hash": sent["sent"]}
        if sent.get("feeValue") and not d.get("feeValue"):
            d["feeValue"] = sent["feeValue"]
        return d

    def address(self, role):
        d = self.node(role, "whoami", timeout=120)
        return d["address"]

    def deploy(self, role, path):
        return self.node(role, "deploy", str(path), "[]")

    def write(self, role, addr, fn, args, value=0, payees="", internal=False):
        return self.node(role, "write", addr, fn, json.dumps(args), str(value), payees, "internal" if internal else "")

    def view(self, addr, fn, args):
        last = None
        for _ in range(4):  # a view has no side effect: a retry is safe
            d = self.node("carol", "read", addr, fn, json.dumps(args), timeout=300)
            if d.get("ok"):
                return d["result"]
            last = d.get("error")
            time.sleep(10)
        raise RuntimeError(f"view {fn} failed: {last}")

    def tx(self, h):
        for _ in range(4):
            d = self.node("carol", "tx", h, timeout=300)
            if d.get("ok"):
                return d.get("raw") or {}
            time.sleep(10)
        return {}

    def balance(self, addr):
        for _ in range(4):
            d = self.node("carol", "balance", addr, timeout=120)
            if d.get("ok"):
                return int(d["result"])
            time.sleep(10)
        raise RuntimeError("balance read failed")

    def fees(self):
        d = self.node("carol", "fees", "internal", "0x" + "11" * 20, timeout=180)
        return {"plain": int(d["plain_feeValue"]), "internal": int(d["with_internal_feeValue"]), "payee": int(d["with_one_payee_feeValue"])}

    def gas_price(self, role, to):
        d = self.node(role, "gasprice", to, timeout=120)
        return int(d["result"]), int(d["transfer_gas"])

    def transfer(self, role, to, amount, gas_price):
        return self.node(role, "transfer", to, str(amount), str(gas_price), timeout=600)


# ------------------------------------------------------------------ the run


class Run:
    def __init__(self, chain, clock, tag, e0, rec_path, accounts, resume=False, coupon=None, out=print):
        self.chain, self.clock, self.tag, self.e0, self.rec_path, self.out = chain, clock, tag, e0, Path(rec_path), out
        self.retract_at = e0 + RETRACT_AFTER_MIN * 60
        manifest = ROOT / "pages" / tag / "manifest.json"
        self.coupon = coupon or json.loads(manifest.read_text())["coupon_date"]
        if resume and self.rec_path.exists():
            self.rec = json.loads(self.rec_path.read_text())
            assert self.rec["accounts"] == accounts, "the record was made with other wallets"
            self.e0, self.retract_at = self.rec["e0"], self.rec["retract_at"]
        else:
            self.rec = {"net": "testnet-bradbury-phase-3", "chain_id": 4221, "tag": tag, "coupon_date": self.coupon, "e0": e0, "e0_utc": minute(e0),
                        "retract_at": self.retract_at, "retract_at_utc": minute(self.retract_at), "site": SITE,
                        "build": str(BUILD.relative_to(ROOT)), "build_sha256": hashlib.sha256(BUILD.read_bytes()).hexdigest(),
                        "source": str(SOURCE.relative_to(ROOT)), "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                        "source_commit": _git_head(), "payout_wei": str(PAYOUT), "premium_bps": BPS,
                        "minutes": {"reading": READ_MIN, "confirm_gap": GAP_MIN, "confirm_window": CONFIRM_MIN, "retract_after_e0": RETRACT_AFTER_MIN},
                        "contract": {}, "accounts": accounts, "terms": {}, "covers": {}, "steps": [], "checks": [], "finality": {}}
        self.done = {s["label"]: s for s in self.rec["steps"]}
        self.addr = self.rec["contract"].get("address")

    # -- bookkeeping

    def log(self, msg):
        self.out(f"{utc(self.clock.time())} {msg}")

    def save(self):
        self.rec_path.parent.mkdir(parents=True, exist_ok=True)
        self.rec_path.write_text(json.dumps(self.rec, indent=1, default=str) + "\n")

    def until(self, ts):
        while self.clock.time() < ts:
            self.clock.sleep(min(15, max(0.5, ts - self.clock.time())))

    def view(self, fn, args=None):
        return self.chain.view(self.addr, fn, args or [])

    def cover(self, case):
        return self.view("get_cover", [self.rec["covers"][case]["id"]])

    def claimable(self, role):
        return int(self.view("get_claimable", [self.rec["accounts"][role]]))

    def settled_view(self, fn, want, tries=7):
        """A view read right after a transaction can still show the state before it: read again, up to a minute."""
        got = None
        for _ in range(tries):
            got = fn()
            if want(got):
                return got, True
            self.clock.sleep(10)
        return got, False

    def check(self, label, got, want, ok=None):
        ok = (got == want) if ok is None else ok
        self.rec["checks"].append({"label": label, "value": got, "want": want, "ok": ok, "at": int(self.clock.time())})
        self.save()
        self.log(f"   check {'ok' if ok else 'FAILED'}: {label}: {json.dumps(got, default=str)[:200]}")
        return ok

    # -- one transaction

    def decided(self, raw):
        st = str(raw.get("statusName", ""))
        return st in NOTHING_STORED or (st in ("ACCEPTED", "FINALIZED") and raw.get("resultName") not in (None, "", "IDLE"))

    def wait(self, h, final=False, minutes=40):
        raw = {}
        end = self.clock.time() + minutes * 60
        while self.clock.time() < end:
            raw = self.chain.tx(h)
            if (str(raw.get("statusName")) == "FINALIZED") if final else self.decided(raw):
                return raw
            self.clock.sleep(10)
        return raw

    def step(self, label, case, role, fn, args, value=0, payees="", internal=False, expect_error=False):
        """One send only: once the node has given a hash, a failure only means waiting longer for that
        transaction. A send the node refused (no hash: nothing reached the chain) is recorded and may be sent
        again by the caller under a new label."""
        if label in self.done:
            return self.done[label]
        acc = self.rec["accounts"]
        for _ in range(40):  # the fee deposit is paid up front: wait for earlier refunds if the wallet is low
            if self.chain.balance(acc[role]) >= value + 12 * 10**15:
                break
            self.log(f"   {role} is low on GEN; waiting for refunds")
            self.clock.sleep(15)
        t0 = self.clock.time()
        self.log(f"[{case}] {fn} {json.dumps(args)[:90]} from {role}" + (f" value {value}" if value else "") + (" (+internal message fee)" if internal else ""))
        d = self.chain.write(role, self.addr, fn, args, value, payees, internal) if fn != "deploy" else self.chain.deploy(role, BUILD)
        h = d.get("hash")
        raw = d.get("raw") or {}
        if h and not self.decided(raw):
            raw = self.wait(h)
        if h and str(raw.get("statusName")) in ("LEADER_TIMEOUT", "VALIDATORS_TIMEOUT"):
            raw = self.wait(h, final=True)
        st = str(raw.get("statusName", ""))
        result = st if st in NOTHING_STORED else (raw.get("resultName") or (None if h else "NOT_SENT"))
        execution = raw.get("txExecutionResultName")
        votes = [VOTE.get(v, str(v)) for v in (raw.get("lastRound") or {}).get("validatorVotes") or []]
        want_exec = "FINISHED_WITH_ERROR" if expect_error else "FINISHED_WITH_RETURN"
        row = {"n": len(self.rec["steps"]) + 1, "label": label, "case": case, "who": role, "from": acc[role], "method": fn, "args": args,
               "value": str(value), "tx": h, "internal_message_fee": internal, "fee_deposit_wei": str(d.get("feeValue") or ""),
               "expected": f"agreed, {want_exec}", "result": result, "execution": execution,
               "validators": {"of": len(votes), "same_as_the_result": sum(1 for v in votes if v == execution), "votes": votes},
               "created": raw.get("createdTimestamp"), "sent_at": utc(t0), "seconds": int(self.clock.time() - t0),
               "as_expected": result == "MAJORITY_AGREE" and execution == want_exec}
        if not h:
            row["error"] = str(d.get("error"))[:400]
        self.rec["steps"].append(row)
        self.done[label] = row
        self.save()
        self.log(f"   {row['n']:2d} {'ok' if row['as_expected'] else 'NOT AS EXPECTED'}: {result} {execution} "
                 f"{row['validators']['same_as_the_result']} of {row['validators']['of']} validators {h} ({row['seconds']} s)")
        return row

    def note(self, row, **kv):
        row.update(kv)
        self.save()

    # -- the run

    def terms(self, case):
        page = "normal" if case == CANARY else case
        u = f"{SITE}/coupon-cover/{self.tag}/{page}/notices.html"
        if case == "retracted":
            u += f"?after={self.retract_at}"
        return {"bond_name": "Calderbrook Energy plc 6.25% Notes due 2029", "isin": "QZCALDRB2906", "coupon_date": self.coupon,
                "grace_end": minute(self.e0), "reading_minutes": READ_MIN, "confirm_gap_minutes": GAP_MIN, "confirm_window_minutes": CONFIRM_MIN,
                "buy_by": minute(self.e0 - BUY_BY_BEFORE_MIN * 60), "notice_pages": [{"source": "Harrowgate Trustee Services Ltd", "url": u}],
                "issuer_domain": "calderbrook-energy.example", "premium_bps": BPS, "payout_wei": str(CANARY_PAYOUT if case == CANARY else PAYOUT)}

    def setup(self):
        if not self.addr:
            row = self.step("deploy the packed build", "deploy", "seller", "deploy", [])
            raw = self.chain.tx(row["tx"]) if row["tx"] else {}
            dec = raw.get("txDataDecoded") or {}
            self.addr = dec.get("contractAddress") or raw.get("recipient")
            if not (row["as_expected"] and self.addr):
                self.save()
                raise SystemExit("deploy did not go through; see the record")
            self.rec["contract"] = {"address": self.addr, "deploy_tx": row["tx"]}
            self.save()
            self.log(f"CouponCover deployed at {self.addr}")
        rules = self.view("get_rules")
        self.check("contract rules: minute limits", rules.get("minutes"), {"reading": [30, 129600], "confirm_gap": [10, 43200], "confirm_window": [30, 43200]})
        for case in (CANARY,) + CASES:
            if case in self.rec["covers"]:
                continue
            t = self.terms(case)
            self.rec["terms"][case] = t
            before = int(self.view("get_count"))
            row = self.step(f"offer {case}", case, "seller", "offer", [json.dumps(t)], value=int(t["payout_wei"]))
            n, ok = self.settled_view(lambda: int(self.view("get_count")), lambda n: n > before)
            if not (row["as_expected"] and ok):
                raise SystemExit(f"offer {case} did not register; see the record")
            cid = str(n)
            cv = self.view("get_cover", [cid])
            ok = cv["state"] == "OFFERED" and cv["terms"]["notice_pages"] == t["notice_pages"] and cv["seller"] == self.rec["accounts"]["seller"].lower()
            self.check(f"offer {case}: cover {cid} OFFERED with these terms", [cv["state"], cv["terms"]["notice_pages"][0]["url"]], ["OFFERED", t["notice_pages"][0]["url"]], ok)
            self.rec["covers"][case] = {"id": cid, "digest": cv["digest"], "premium_wei": cv["premium"], "payout_wei": t["payout_wei"], "expect": EXPECT[case]}
            self.save()
            if case == CANARY:
                self.cancel_canary()
        self.buys()

    def cancel_canary(self):
        cid = self.rec["covers"][CANARY]["id"]
        row = self.step(f"cancel {CANARY}", CANARY, "seller", "cancel", [cid], internal=True)
        cv, ok = self.settled_view(lambda: self.view("get_cover", [cid]), lambda c: c["state"] == "WITHDRAWN")
        self.check(f"{CANARY}: WITHDRAWN, payout pending until the cancel is finalized", [cv["state"], cv["finalized"]], ["WITHDRAWN", False])
        self.rec["covers"][CANARY]["decided_by"] = row["tx"]
        self.rec["covers"][CANARY]["decided_at"] = int(self.clock.time())
        self.save()

    def buys(self):
        cv = self.rec["covers"]["normal"]
        before = self.claimable("buyer")
        row = self.step("buy refused: 1 wei short (credited back)", "normal", "buyer", "buy", [cv["id"], cv["digest"]], value=int(cv["premium_wei"]) - 1)
        if "credited_back" not in row:
            got, ok = self.settled_view(lambda: self.claimable("buyer") - before, lambda x: x == int(cv["premium_wei"]) - 1)
            self.note(row, credited_back=str(got), as_expected=row["as_expected"] and ok)
            self.check("buy 1 wei short: refused, the value credited back to the buyer", str(got), str(int(cv["premium_wei"]) - 1))
        for case in CASES:
            c = self.rec["covers"][case]
            self.step(f"buy {case}", case, "buyer", "buy", [c["id"], c["digest"]], value=int(c["premium_wei"]))
            got, ok = self.settled_view(lambda: self.view("get_cover", [c["id"]])["state"], lambda s: s == "ACTIVE")
            self.check(f"buy {case}: ACTIVE", got, "ACTIVE")
        if self.clock.time() > self.e0 - BUY_BY_BEFORE_MIN * 60:
            self.log("WARNING: the setup ran past buy_by")

    def last_attempt(self, case, n_before):
        """The reading this transaction added to the cover's log (Bradbury receipts carry no return value)."""
        cv, ok = self.settled_view(lambda: self.cover(case), lambda c: int(c["attempt_count"]) > n_before)
        att = cv["attempts"][-1] if ok and cv["attempts"] else None
        return cv, att

    def reading(self, label, case, role, internal=False, expect_error=False):
        n_before = int(self.cover(case)["attempt_count"])
        row = self.step(label, case, role, "read", [self.rec["covers"][case]["id"]], internal=internal, expect_error=expect_error)
        if expect_error or row["execution"] != "FINISHED_WITH_RETURN":
            return row, self.cover(case)
        cv, att = self.last_attempt(case, n_before)
        self.note(row, reading={"kind": att["kind"], "leader_pages": att["leader_pages"], "mode": att["mode"], "at": att["at"]} if att else None,
                  state_after=cv["state"])
        self.log(f"   reading: {row.get('reading')} -> {cv['state']}")
        return row, cv

    def first_readings(self):
        self.until(self.e0 + 40)
        plan = {"retracted": self.retract_at - 240, "normal": self.e0 + READ_MIN * 60 - 300, "whether-condition": self.e0 + READ_MIN * 60 - 300}
        for case in ("retracted", "normal", "whether-condition"):
            want = "CONFIRMING" if case != "whether-condition" else "ACTIVE"
            for k in range(3):
                label = f"first reading: {case}" + (f" (spare {k})" if k else "")
                row, cv = self.reading(label, case, "carol")
                kind = (row.get("reading") or {}).get("kind")
                good = cv["state"] == want and (case != "whether-condition" or kind == "NOTHING")
                if good or self.clock.time() > plan[case] or cv["state"] in FINAL or (case == "whether-condition" and cv["state"] != "ACTIVE"):
                    break
                self.log(f"   {case}: {cv['state']} / {kind}, not yet as expected: a spare reading")
                self.clock.sleep(30)
            if case == "normal" and cv["state"] == "CONFIRMING":
                self.reading("confirming reading at once (refused: the gap)", "normal", "carol", expect_error=True)
        if self.clock.time() > self.retract_at - 60:
            self.log("WARNING: readings ran close to the retracted page's switch")

    def confirmations(self):
        who = {"normal": "buyer", "retracted": "seller"}
        want = {"normal": "TRIGGERED", "retracted": "NOT_CONFIRMED"}
        due, tries = {}, {}
        for case in ("retracted", "normal"):
            cv = self.cover(case)
            if cv["state"] != "CONFIRMING":
                self.log(f"   {case} is {cv['state']}, not CONFIRMING: no confirming reading")
                continue
            start = cv["first"]["at"] + GAP_MIN * 60
            if case == "retracted":
                start = max(start, self.retract_at + 240)
            due[case], tries[case] = start + 30, 0
            self.rec["covers"][case]["confirm_window"] = [cv["confirm_from"], cv["confirm_until"]]
        while due:
            case = min(due, key=due.get)
            self.until(due[case])
            label = f"confirming reading: {case}" + (f" (spare {tries[case]})" if tries[case] else "")
            row, cv = self.reading(label, case, who[case], internal=True)
            tries[case] += 1
            if cv["state"] == want[case] or cv["state"] in FINAL:
                self.rec["covers"][case]["decided_by"] = row["tx"]
                self.rec["covers"][case]["decided_at"] = int(self.clock.time())
                self.save()
                self.check(f"{case}: {want[case]}", cv["state"], want[case])
                del due[case]
                continue
            close = datetime.strptime(cv["confirm_until"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
            if tries[case] >= 4 or self.clock.time() > close - 240:
                self.log(f"   {case}: no deciding confirmation in its window; it is settled after the window")
                del due[case]
            else:
                due[case] = self.clock.time() + 60

    def settles(self):
        self.until(self.e0 + READ_MIN * 60 + 30)
        for case in CASES:
            cv = self.cover(case)
            if cv["state"] in FINAL:
                continue
            if cv["state"] == "CONFIRMING":
                close = datetime.strptime(cv["confirm_until"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
                self.until(close + 30)
            row = self.step(f"settle {case}", case, "carol", "settle", [self.rec["covers"][case]["id"]], internal=True)
            cv, _ok = self.settled_view(lambda: self.cover(case), lambda c: c["state"] in FINAL)
            self.rec["covers"][case]["decided_by"] = row["tx"]
            self.rec["covers"][case]["decided_at"] = int(self.clock.time())
            self.save()
            self.check(f"settle {case}: EXPIRED", cv["state"], "EXPIRED")

    def credits(self):
        """Wait until every decided cover is credited by the contract's own confirm_outcome message."""
        pending = [c for c in (CANARY,) + CASES if self.rec["covers"][c].get("decided_by")]
        t_start = self.clock.time()
        remarked = set()
        while pending and self.clock.time() - t_start < 110 * 60:
            for case in list(pending):
                cv = self.cover(case)
                fin = self.rec["finality"].setdefault(case, {})
                h = self.rec["covers"][case]["decided_by"]
                if "tx_finalized_at" not in fin:
                    raw = self.chain.tx(h)
                    if str(raw.get("statusName")) == "FINALIZED":
                        fin["tx_finalized_at"] = int(self.clock.time())
                        fin["messages"] = raw.get("messages")
                        self.save()
                        self.log(f"   {case}: deciding transaction FINALIZED")
                if cv.get("finalized") is True:
                    # seen by polling every 30 s from the end of the settles: for a cover decided earlier (the
                    # cancelled one) this is an upper bound, not the time the credit arrived
                    fin["credit_seen_at"] = int(self.clock.time())
                    fin["credit_seen_after_decision_s"] = fin["credit_seen_at"] - self.rec["covers"][case].get("decided_at", fin["credit_seen_at"])
                    self.save()
                    self.check(f"{case}: credited on finality ({cv['state']}, {cv['due']['amount']} wei to {cv['due']['to']})", cv["finalized"], True)
                    pending.remove(case)
                elif "tx_finalized_at" in fin and self.clock.time() - fin["tx_finalized_at"] > 15 * 60 and case not in remarked:
                    # finalized a quarter of an hour ago and still not credited: post the finality message again
                    remarked.add(case)
                    self.step(f"remark {case} (credit not seen 15 minutes after finalization)", case, "carol", "remark",
                              [self.rec["covers"][case]["id"]], internal=True)
            if pending:
                self.clock.sleep(30)
        if pending:
            self.log(f"WARNING: not credited yet: {pending}")
        return not pending

    def withdrawals(self):
        acc = self.rec["accounts"]
        for role in ROLES:
            have = self.claimable(role)
            if have <= 0:
                continue
            self.rec.setdefault("withdrawn", {})[role] = str(have)
            self.step(f"withdraw {role}", "withdraw", role, "withdraw", [0], payees=acc[role])
            got, _ok = self.settled_view(lambda role=role: self.claimable(role), lambda x: x == 0)
            self.check(f"withdraw {role}: nothing left credited", got, 0)

    def final(self, wait_minutes=75):
        final = {"covers": {c: self.cover(c) for c in self.rec["covers"]}, "totals": self.view("totals"), "contract_balance": str(self.chain.balance(self.addr)),
                 "claimable": {r: self.claimable(r) for r in ROLES}, "read_at": utc(self.clock.time())}
        self.rec["final"] = final
        self.save()
        # on Bradbury Phase 3 a withdrawal's transfer is made when the withdrawal is finalized
        ws = [s for s in self.rec["steps"] if s["method"] == "withdraw" and s["tx"]]
        end = self.clock.time() + wait_minutes * 60
        while self.clock.time() < end and not all(str(self.chain.tx(s["tx"]).get("statusName")) == "FINALIZED" for s in ws):
            self.clock.sleep(60)
        t = self.view("totals")
        bal = self.chain.balance(self.addr)
        self.rec["after_finality"] = {"totals": t, "contract_balance": str(bal), "read_at": utc(self.clock.time()),
                                      "withdrawals_finalized": all(str(self.chain.tx(s["tx"]).get("statusName")) == "FINALIZED" for s in ws),
                                      "wallets": {r: str(self.chain.balance(a)) for r, a in self.rec["accounts"].items()}}
        self.save()
        self.check("after the withdrawals finalized: totals 0 / 0 / 0 and the contract balance 0",
                   [t["locked"], t["pending"], t["credited"], str(bal)], ["0", "0", "0", "0"])
        outcome = {c: final["covers"][c]["state"] for c in self.rec["covers"]}
        want = {"normal": "TRIGGERED", "retracted": "NOT_CONFIRMED", "whether-condition": "EXPIRED", CANARY: "WITHDRAWN"}
        self.rec["summary"] = {"outcomes": outcome, "as_expected": outcome == want, "transactions": sum(1 for s in self.rec["steps"] if s["tx"]),
                               "steps_as_expected": sum(1 for s in self.rec["steps"] if s["as_expected"]), "steps": len(self.rec["steps"]),
                               "checks_ok": sum(1 for c in self.rec["checks"] if c["ok"]), "checks": len(self.rec["checks"])}
        self.save()
        self.log(json.dumps(self.rec["summary"]))

    def run(self):
        self.log(f"tag {self.tag}, coupon {self.coupon}, grace end E0 {minute(self.e0)} UTC ({dubai(self.e0)} Dubai), retracted page switches {minute(self.retract_at)} UTC")
        self.setup()
        self.first_readings()
        self.confirmations()
        self.settles()
        self.credits()
        self.withdrawals()
        self.final()
        self.log(f"record written to {self.rec_path}")


def _git_head():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except Exception:
        return ""


# ------------------------------------------------------------------ plan, funding and the return of GEN


def budget(fees):
    """Worst case per wallet: every spare used and no fee deposit refunded during the run."""
    env = 10**15  # the EVM envelope's gas (0.01 gwei gas price: a deploy is about 0.0002 GEN), rounded up per transaction
    p, i, w = fees["plain"] + env, fees["internal"] + env, fees["payee"] + env
    prem = math.ceil(PAYOUT * BPS / 10000)
    plan = {
        "seller": {"value": 3 * PAYOUT + CANARY_PAYOUT, "fees": 5 * p + 4 * i + w,
                   "what": "deploy, 4 offers (3 x 0.1 + 0.01 GEN locked), cancel, confirming reading of retracted + 2 spares, withdraw"},
        "buyer": {"value": 4 * prem - 1, "fees": 4 * p + 3 * i + w, "what": "a refused buy and 3 buys (0.0025 GEN each), confirming reading of normal + 2 spares, withdraw"},
        "carol": {"value": 0, "fees": 7 * p + 3 * i, "what": "3 first readings + 3 spares, the refused early confirmation, settle, 2 spare remarks"},
    }
    for v in plan.values():
        need = v["value"] + v["fees"] + KEEP
        v["need"] = need
        v["send"] = math.ceil(need * 1.3 / 10**16) * 10**16  # +30%, rounded up to 0.01 GEN
    return plan


def show_plan(chain, accounts, e0, out=print):
    fees = chain.fees()
    plan = budget(fees)
    out(f"fee deposits now (GEN): plain {fees['plain'] / G}, with the internal message {fees['internal'] / G}, withdraw {fees['payee'] / G}")
    for r in ROLES:
        b = chain.balance(accounts[r])
        out(f"{r:6s} {accounts[r]}  balance {b / G} GEN; send {plan[r]['send'] / G} GEN (need {plan[r]['need'] / G:.4f}: {plan[r]['what']})")
    rows = [("start: deploy, offers, cancel, buys", e0 - 20 * 60), ("E0: grace end; first readings from", e0 + 60),
            ("retracted page switches", e0 + RETRACT_AFTER_MIN * 60), ("confirming readings from", e0 + (GAP_MIN + 1) * 60),
            ("reading period closes; settle", e0 + READ_MIN * 60), ("last credit on finality (about)", e0 + (READ_MIN + 32) * 60),
            ("withdrawals finalized (about)", e0 + (READ_MIN + 70) * 60)]
    for what, t in rows:
        out(f"  {minute(t)} UTC  {dubai(t)} Dubai  {what}")
    return plan


def return_gen(chain, rec_path, to, out=print):
    """Send each wallet's GEN back, keeping only the gas of this transfer (21000 gas at the current price,
    fixed in the transaction, so the wallet ends at 0)."""
    rec = json.loads(Path(rec_path).read_text())
    ret = rec.setdefault("returned", [])
    for role in ROLES:
        a = rec["accounts"][role]
        bal = chain.balance(a)
        price, gas = chain.gas_price(role, to)
        if gas != 21000:
            raise SystemExit(f"a plain transfer is estimated at {gas} gas, not 21000: stopped, nothing sent")
        amount = bal - gas * price
        if amount <= 0:
            out(f"{role}: {bal} wei, nothing to return")
            continue
        d = chain.transfer(role, to, amount, price)
        chain_after = chain.balance(a)
        row = {"role": role, "from": a, "to": to, "wei": str(amount), "gas": gas, "gas_price_wei": str(price), "tx": d.get("hash"), "ok": bool(d.get("ok")),
               "receipt": d.get("receipt"), "balance_before": str(bal), "balance_after": str(chain_after), "at": utc()}
        ret.append(row)
        Path(rec_path).write_text(json.dumps(rec, indent=1, default=str) + "\n")
        out(json.dumps(row))


def main():
    args = sys.argv[1:]
    tag = args[0]

    def opt(name, default=""):
        return args[args.index(name) + 1] if name in args else default

    key_dir = os.environ.get("LIVE_KEY_DIR")
    if not key_dir:
        raise SystemExit("set LIVE_KEY_DIR to the folder holding seller.key, buyer.key and carol.key")
    chain = Bradbury(Path(key_dir))
    accounts = {r: chain.address(r) for r in ROLES}
    rec_path = ROOT / "examples" / f"live-bradbury-{tag}.json"
    if "--return-to" in args:
        return return_gen(chain, rec_path, opt("--return-to"))
    lead = int(opt("--lead", "20"))
    e0 = opt("--e0", "auto")
    e0 = (int(time.time()) // 60 + lead + 1) * 60 if e0 == "auto" else int(e0)
    assert e0 % 60 == 0, "E0 must be a whole minute"
    if "--plan" in args:
        show_plan(chain, accounts, e0)
        return
    plan = budget(chain.fees())
    short = {r: (chain.balance(accounts[r]), plan[r]["need"]) for r in ROLES if chain.balance(accounts[r]) < plan[r]["need"]}
    if short:
        raise SystemExit(f"not funded enough (balance, need) in wei: {short}")
    Run(chain, Clock(), tag, e0, rec_path, accounts, resume="--resume" in args).run()


if __name__ == "__main__":
    main()
