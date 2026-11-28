"""Dry run of tools/live_bradbury.py: the whole run b1, on a virtual clock, against a fake Bradbury that runs
the packed GenVM v0.6 build (bradbury/build/coupon_cover_packed.py) in genlayer-test's direct mode. Nothing
is sent anywhere. Run it with tools/dry_run_bradbury.sh.

The fake chain behaves as Bradbury Phase 3 did in earlier runs, as far as the run tool can see:
- a write is stamped when it is sent and decided about 20 to 45 seconds later; its receipt carries the
  consensus result, the execution result and five validator votes, and no return value;
- a transaction is FINALIZED 30 minutes after it was accepted; only then is the contract's own
  on='finalized' message (confirm_outcome) run, and a withdrawal's transfer made;
- pages are rendered when the validators run the transaction, so the retracted page's script switch is
  judged at render time (its ?after= time), not at the transaction's stamp.
Two runs: a clean one, and one where readings misbehave (no majority, a dark page) so the spares are used.
The pages are the b1 pages, turned into text as tests/direct/test_pages.py does; the model's copy is every
line holding the ISIN (the honest model)."""

import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.direct.conftest import to_hex
from tests.direct.common import answer, isin_lines

ROOT = Path(__file__).resolve().parents[2]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


lb = _load("live_bradbury", ROOT / "tools" / "live_bradbury.py")
vb = _load("verify_bradbury", ROOT / "tools" / "verify_bradbury.py")
mp = _load("make_pages", ROOT / "tools" / "make_pages.py")
tp = _load("test_pages_text", ROOT / "tests" / "direct" / "test_pages.py")
FINALITY_S = 1800
G = 10**18


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


class FakeClock:
    def __init__(self, t, chain=None):
        self.t, self.chain = float(t), chain

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)
        if self.chain:
            self.chain.tick()


class FakeBradbury:
    def __init__(self, vm, contract, accounts, clock, module, flaky=None):
        self.vm, self.c, self.acc, self.clock, self.mod = vm, contract, accounts, clock, module
        self.addr = to_hex(vm._contract_address)
        self.txs, self.queue, self.flaky, self.calls = {}, [], dict(flaky or {}), {}
        self.balances = {a.lower(): 0 for a in accounts.values()}
        self.balances[self.addr.lower()] = 0
        self.sender_obj = {}
        self.msgs, self.sent = [], []
        vm._gl_call_hook = self._hook
        from datetime import date
        coupon = date.fromisoformat(json.loads((ROOT / "pages" / "b1" / "manifest.json").read_text())["coupon_date"])
        self.page_html = mp.pages(coupon)
        self.retracted_after = mp.retracted_after(coupon)

    # GenVM hooks: the contract's own messages and its transfers
    def _hook(self, vm, req):
        if not isinstance(req, dict):
            return None
        for k in ("PostMessage", "EmitInternalMessage"):
            if k in req:
                self.msgs.append(req[k])
                return {"ok": None}
        for k in ("EmitExternalMessage", "EthSend"):
            if k in req:
                d = req[k]
                self.sent.append((d["address"].as_hex, int(d["value"])))
                return {"ok": None}
        return None

    def fund(self, role, wei):
        self.balances[self.acc[role].lower()] += wei

    def tick(self):
        now = self.clock.t
        due = [q for q in self.queue if q[0] <= now]
        self.queue = [q for q in self.queue if q[0] > now]
        for at, kind, payload in sorted(due, key=lambda q: q[0]):
            if kind == "internal":
                cd = payload["calldata"]
                self.vm.warp(iso(int(at)))
                self.vm.sender = self.vm._contract_address
                self.vm.value = 0
                getattr(self.c, cd.get("method", cd.get("")))(*cd.get("args", []))
            else:
                to, wei = payload
                self.balances[self.addr.lower()] -= wei
                self.balances[to.lower()] = self.balances.get(to.lower(), 0) + wei

    def _mocks(self, render_at):
        self.vm.clear_mocks()
        for case in ("normal", "retracted", "whether-condition"):
            doc = self.page_html[case]
            if case == "retracted" and render_at >= self.retract_at:
                doc = self.retracted_after
            text = tp.as_text(doc)
            if self.dark:
                text = ""
            url = re.escape(f"{lb.SITE}/coupon-cover/b1/{case}/notices.html") + r"(\?after=\d+)?$"
            self.vm.mock_web(url, {"status": 200 if text else 404, "body": text})
            seen = self.mod._clean_page(text)[0] if text else ""
            first = [ln for ln in text.split("\n") if ln.strip()][:2]
            if text:
                self.vm.mock_llm(r"(?s)copy lines from a public notice page.*PAGE BEGIN=====\s*" + re.escape("\n".join(first)), answer(isin_lines(seen), source=mp.TRUSTEE))

    def _record(self, role, fn, args, value, status, execution, created, messages=()):
        h = "0x%064x" % (len(self.txs) + 1)
        self.txs[h] = {"statusName": status, "resultName": None if status == "UNDETERMINED" else "MAJORITY_AGREE", "txExecutionResultName": execution,
                       "lastRound": {"validatorVotes": [1 if execution == "FINISHED_WITH_RETURN" else 2] * 5} if execution else {"validatorVotes": [4, 4, 1, 1, 4]},
                       "createdTimestamp": str(int(created)), "sender": self.acc.get(role, role), "recipient": self.addr, "messages": list(messages),
                       "method": fn, "args": args, "value": str(value), "accepted_at": created + 30}
        return h

    def write(self, role, addr, fn, args, value=0, payees="", internal=False):
        assert addr == self.addr
        created = self.clock.t
        sender = self.acc[role]
        self.balances[sender.lower()] -= value + 3 * 10**15  # the value and a fee
        assert self.balances[sender.lower()] >= 0, f"{role} ran out of GEN"
        key = (fn, args[0] if args else "", )
        self.calls[key] = self.calls.get(key, 0) + 1
        mode = self.flaky.pop((fn, str(args[0]) if args else "", self.calls[key]), None)
        latency = 45 if fn == "read" else 25
        self.dark = mode == "dark"
        self._mocks(created + latency - 10)
        if mode == "undetermined":  # the validators did not agree: nothing is stored
            self.balances[sender.lower()] += value
            self.clock.sleep(latency)
            return {"ok": True, "hash": self._record(role, fn, args, value, "UNDETERMINED", None, created), "feeValue": "4000000000010352"}
        self.vm.warp(iso(int(created)))
        self.vm.sender = self.sender_obj[role]
        self.vm.value = value
        del self.msgs[:], self.sent[:]
        try:
            getattr(self.c, fn)(*args)
            execution = "FINISHED_WITH_RETURN"
            self.balances[self.addr.lower()] += value
        except Exception:
            execution = "FINISHED_WITH_ERROR"
            self.balances[sender.lower()] += value
        finally:
            self.vm.value = 0
        msgs = []
        for m in self.msgs:
            assert m["on"] == "finalized"
            assert internal, f"{fn} posted a message without an internal-message fee allocation"
            self.queue.append((created + 30 + FINALITY_S, "internal", m))
            msgs.append({"messageType": 1, "recipient": self.addr})
        for to, wei in self.sent:
            assert payees.lower() == to.lower(), "a transfer to someone the fee allocation does not name"
            self.queue.append((created + 30 + FINALITY_S, "external", (to, wei)))
            msgs.append({"messageType": 0, "recipient": to, "value": hex(wei)})
        h = self._record(role, fn, args, value, "ACCEPTED", execution, created, msgs)
        self.clock.sleep(latency)
        return {"ok": True, "hash": h, "raw": self.tx(h), "feeValue": "8000400000020704" if internal else "4000000000010352"}

    def deploy(self, role, path):
        h = self._record(role, "deploy", [], 0, "ACCEPTED", "FINISHED_WITH_RETURN", self.clock.t)
        self.txs[h]["txDataDecoded"] = {"contractAddress": self.addr, "code": Path(path).read_text()}
        self.clock.sleep(35)
        return {"ok": True, "hash": h, "raw": self.tx(h)}

    def tx(self, h):
        r = dict(self.txs[h])
        if r["statusName"] == "ACCEPTED" and self.clock.t >= r["accepted_at"] + FINALITY_S:
            r["statusName"] = "FINALIZED"
        return r

    def view(self, addr, fn, args):
        return json.loads(json.dumps(getattr(self.c, fn)(*args), default=str))

    def balance(self, addr):
        return self.balances.get(addr.lower(), 0)

    def fees(self):
        return {"plain": 4000000000010352, "internal": 8000400000020704, "payee": 4100400000010352}

    def gas_price(self, role, to):
        return 10**7, 21000

    def transfer(self, role, to, amount, gas_price):
        a = self.acc[role].lower()
        self.balances[a] -= amount + 21000 * gas_price
        assert self.balances[a] >= 0
        self.balances[to.lower()] = self.balances.get(to.lower(), 0) + amount
        return {"ok": True, "hash": "0x" + "ab" * 32, "receipt": {"status": "success"}}


@pytest.fixture
def fake(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, tmp_path):
    start = 1796000000 - 1796000000 % 60  # any whole minute
    direct_vm.warp(iso(start))
    contract = direct_deploy(str(ROOT / "bradbury" / "build" / "coupon_cover_packed.py"))
    mod = next(m for m in list(sys.modules.values()) if getattr(m, "CouponCover", None) is not None and hasattr(m, "_clean_page"))
    accounts = {"seller": to_hex(direct_alice), "buyer": to_hex(direct_bob), "carol": to_hex(direct_charlie)}

    def make(flaky=None):
        clock = FakeClock(start)
        ch = FakeBradbury(direct_vm, contract, accounts, clock, mod, flaky)
        ch.sender_obj = {"seller": direct_alice, "buyer": direct_bob, "carol": direct_charlie}
        clock.chain = ch
        e0 = (start // 60 + 21) * 60
        ch.retract_at = e0 + lb.RETRACT_AFTER_MIN * 60
        plan = lb.budget(ch.fees())
        for r in lb.ROLES:
            ch.fund(r, plan[r]["send"])
        lines = []
        run = lb.Run(ch, clock, "b1", e0, tmp_path / "live-bradbury-b1.json", accounts, out=lines.append)
        return ch, clock, run, lines, plan

    return make


def _common_asserts(ch, run, lines):
    rec = run.rec
    assert rec["summary"]["as_expected"], (rec["summary"], "\n".join(lines[-40:]))
    assert rec["summary"]["outcomes"] == {"cancelled": "WITHDRAWN", "normal": "TRIGGERED", "retracted": "NOT_CONFIRMED", "whether-condition": "EXPIRED"}
    a = rec["after_finality"]
    assert [a["totals"]["locked"], a["totals"]["pending"], a["totals"]["credited"], a["contract_balance"]] == ["0", "0", "0", "0"]
    assert all(c["ok"] for c in rec["checks"]), [c for c in rec["checks"] if not c["ok"]]
    readings = [s for s in rec["steps"] if s["method"] == "read" and s.get("reading")]
    kinds = {(s["case"], s["reading"]["mode"], s["reading"]["kind"]) for s in readings}
    assert ("normal", "confirm", "FAILURE") in kinds and ("retracted", "confirm", "NO_FAILURE") in kinds and ("whether-condition", "first", "NOTHING") in kinds
    buyer_in = int(rec["withdrawn"]["buyer"])
    assert buyer_in == lb.PAYOUT + int(rec["covers"]["normal"]["premium_wei"]) - 1  # the payout and the refused buy
    seller_in = int(rec["withdrawn"]["seller"])
    assert seller_in == 2 * lb.PAYOUT + lb.CANARY_PAYOUT + 3 * int(rec["covers"]["normal"]["premium_wei"])
    # the verifier, against the same fake chain (the build-from-source check needs git and runs on the real record)
    out = vb.verify(json.loads(run.rec_path.read_text()), ch, root_checks=False)
    assert out["mismatches"] == [], out["mismatches"]
    assert out["code"]["deployed_code_equals_build"] and out["money"]["zero"]
    return out


def test_dry_run_clean(fake):
    ch, clock, run, lines, plan = fake()
    t0 = clock.t
    run.run()
    _common_asserts(ch, run, lines)
    assert all(s["as_expected"] for s in run.rec["steps"]), [s["label"] for s in run.rec["steps"] if not s["as_expected"]]
    assert not any("spare" in s["label"] or "remark" in s["label"] for s in run.rec["steps"])
    # every write that posted a message carried the allocation (asserted in the fake); the clean run's count
    n = sum(1 for s in run.rec["steps"] if s["tx"])
    print(f"\nclean dry run: {n} transactions, {len(run.rec['checks'])} checks, {round((clock.t - t0) / 60)} virtual minutes")
    print("\n".join(lines))
    # the GEN goes back, only the transfer's gas kept: each wallet ends at 0
    lb.return_gen(ch, run.rec_path, "0x6A77Fedbd2a48719ACeE9cCf88f2F35F841F6E9d", out=lambda s: None)
    for r in lb.ROLES:
        assert ch.balance(run.rec["accounts"][r]) == 0
    rec = json.loads(run.rec_path.read_text())
    assert len(rec["returned"]) == 3


def test_dry_run_with_spares(fake):
    ids = {"normal": "2", "retracted": "3", "whether-condition": "4"}
    flaky = {("read", ids["retracted"], 1): "undetermined",      # the first reading of retracted: no majority
             ("read", ids["normal"], 1): "dark",                  # the first reading of normal: page dark
             ("read", ids["normal"], 4): "undetermined",          # normal's first confirming reading: no majority
             ("read", ids["retracted"], 3): "dark",               # retracted's first confirming reading: dark page
             ("read", ids["whether-condition"], 1): "dark"}       # no reading, then NOTHING on the spare
    ch, clock, run, lines, plan = fake(flaky)
    run.run()
    _common_asserts(ch, run, lines)
    spares = [s["label"] for s in run.rec["steps"] if "spare" in s["label"]]
    print("\nspares used:", spares)
    assert len(spares) == 5, spares
    assert not ch.flaky, f"injected faults not reached: {ch.flaky}"
