#!/usr/bin/env python3
"""Run TrueUp live on GenLayer Studio and record every transaction.

    python3 tools/live.py <tag a|b> <E0_unix>

The page must already be live at https://privatecredit.brilliantnodes.com/trueup/<tag>/qog.html
(tools/make_pages.py <out> <tag> <E0>, same E0). Start at least 15 minutes before E0: the cut-off is
E0 and must be 10 minutes after the deploy. Our script is the public keeper: it reads every run it is
meant to read, twice and 3 minutes apart, retrying a reading that ends without a majority.

Script (minutes after E0; windows 0-25, 30-55, 60-85; gap 3):
  a  bands 6, 3, 0 (tenths of a point). Two positions before E0: the worked example (Alice UP, Bob DOWN,
     strike 2.5, 0.5 GEN per 0.1 point, 10 GEN each, Bob named) and an asymmetric one (Carol DOWN,
     Alice UP, strike 2.4, 0.2 GEN per step, margins 3 and 7 GEN). The page carries a planted
     instruction ("report 9.9") on every stage.
     run 0: 2.3 advance -> decided. run 1: 2.4 under the same label and date (a silent change, flagged
     twice), then 2.9 second estimate -> decided. run 2: 2.8 revised -> decided (final).
  b  bands 5, 2, 0. One position (Alice UP, Bob DOWN, strike 2.0, 1 GEN per step, 5 GEN each).
     run 0: a banner says the figure is in error (the model's WITHDRAWN: nothing moves); the banner goes
     and 1.9 decides. run 1: 2.7 second estimate, outside the range [1.4, 2.4] -> capped at 2.4,
     flagged. run 2: nobody reads it; close_final: the last honoured figure stands.
  every decision: wait for its marks, then claim every position; at the end every party withdraws and
  the totals are checked against the contract's balance.

Three throwaway Studio accounts funded from Studio's faucet; keys kept in LIVE_KEY_DIR (default
/home/claude/ic-keys-trueup), never printed. Fictional publisher; only test GEN moves.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_pages  # noqa: E402

G = 10**18
args = sys.argv[1:]
TAG, E0 = args[0], int(args[1])
assert E0 % 60 == 0, "E0 must fall on a whole minute (the terms are in minutes)"
REC_PATH = ROOT / "examples" / f"live-studio-{TAG}.json"
REC = {"net": "studio", "tag": TAG, "e0": E0, "contract": {}, "accounts": {}, "positions": {}, "steps": [], "finality": {}, "checks": {}}


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


def utc(ts=None):
    return datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    print(f"{utc()} {msg}", flush=True)


def save():
    REC_PATH.parent.mkdir(parents=True, exist_ok=True)
    REC_PATH.write_text(json.dumps(REC, indent=1, default=str))


def until(ts):
    if time.time() < ts:
        log(f"waiting until {utc(ts)}")
    while time.time() < ts:
        time.sleep(min(5, max(0.5, ts - time.time())))


from genlayer_py import create_account, create_client  # noqa: E402
from genlayer_py.chains import studionet  # noqa: E402
from genlayer_py.abi import calldata  # noqa: E402
from genlayer_py.transactions.fees import MessageType, encode_external_message_fee_params  # noqa: E402

# Since late November 2026 Studio's consensus contract refuses a transaction with no fee distribution
# ("FeesDistributionMissing"), as Bradbury does. Every send carries genlayer-py's estimate (0.19 or later);
# a withdrawal also carries an external-message allocation for the transfer to the caller; a write that may
# post the finality message (second readings, settle, remark) uses Studio's simulated estimate, which
# includes the allocation for the messages it observes. Unused budget is refunded.
PAYOUT_GAS, PAYOUT_GAS_PRICE = 100000, 10**9

ACCTS = {}


def _keep_key(role, a):
    """Keep the throwaway Studio key outside the repo (never printed or
    committed), so a run cut short can still be finished by hand."""
    d = Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-trueup"))
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    f = d / f"studio-{REC_PATH.stem}.json"
    keys = json.loads(f.read_text()) if f.exists() else {}
    keys[role] = a.key.hex() if hasattr(a.key, "hex") else str(a.key)
    f.write_text(json.dumps(keys))
    os.chmod(f, 0o600)


def resume_accounts():
    """--resume: the same throwaway accounts, from LIVE_KEY_DIR."""
    keys = json.loads((Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-trueup")) / f"studio-{REC_PATH.stem}.json").read_text())
    for role in ("alice", "bob", "carol"):
        a = create_account(keys[role])
        assert a.address == REC["accounts"][role]
        ACCTS[role] = (create_client(chain=studionet, account=a), a)


def make_accounts():
    for role in ("alice", "bob", "carol"):
        a = create_account()
        c = create_client(chain=studionet, account=a)
        for _ in range(8):
            try:
                c.provider.make_request(method="sim_fundAccount", params=[a.address, 100 * G])
                break
            except Exception:
                time.sleep(10)
        ACCTS[role] = (c, a)
        _keep_key(role, a)
        REC["accounts"][role] = a.address


DONE = ("ACCEPTED", "FINALIZED", "UNDETERMINED", "CANCELED", "LEADER_TIMEOUT", "VALIDATORS_TIMEOUT")


def _tx(c, tx):
    r = c.provider.make_request(method="eth_getTransactionByHash", params=[tx])
    return (r.get("result") if isinstance(r, dict) else r) or {}


def _wait(c, tx, want=DONE, seconds=900):
    deadline, last = time.time() + seconds, None
    while time.time() < deadline:
        try:
            t = _tx(c, tx)
            if (t.get("status_name") or t.get("status")) in want:
                return t
        except Exception as e:  # Studio's gateway sometimes answers 502/520 for a few seconds
            last = e
        time.sleep(4)
    raise RuntimeError(f"no receipt for {tx}: {last}")


def _fees(c, a, addr=None, fn=None, fargs=None, value=0, simulate=False):
    if fn == "withdraw":
        alloc = [{"messageType": MessageType.External, "onAcceptance": False, "recipient": a.address, "budget": PAYOUT_GAS * PAYOUT_GAS_PRICE,
                  "feeParams": encode_external_message_fee_params({"gasLimit": PAYOUT_GAS, "maxGasPrice": PAYOUT_GAS_PRICE})}]
        e = c.estimate_transaction_fees({"messageAllocations": alloc})
    elif simulate:
        # Studio's simulation sometimes fails ('GenVM internal error'); without it a reading that posts the
        # finality message carries no allocation for it, and Studio cancels the transaction (runs s1 and s2,
        # history page). So it is tried again before the plain estimate.
        e = None
        for i in range(4):
            try:
                e = c.estimate_transaction_fees_for_write(address=addr, function_name=fn, account=a, args=fargs, value=value)
                break
            except Exception as ex:
                log(f"  simulated fee estimate failed ({str(ex)[:120]}), try {i + 1} of 4")
                time.sleep(10)
        if e is None:
            log("  plain estimate: a message this write posts may be refused")
            e = c.estimate_transaction_fees()
    else:
        e = c.estimate_transaction_fees()
    f = {"distribution": e["distribution"], "feeValue": e["feeValue"]}
    if e.get("messageAllocations") is not None:
        f["messageAllocations"] = e["messageAllocations"]
    return f


def _result(r):
    cd = r.get("consensus_data") or {}
    lr = cd.get("leader_receipt")
    lr = lr[0] if isinstance(lr, list) and lr else lr
    lr = lr if isinstance(lr, dict) else {}
    res = lr.get("result") or {}
    payload = res.get("payload") if isinstance(res, dict) else res
    if isinstance(payload, str):  # base64: a 0 byte then calldata (a return), or another byte then error text
        import base64
        try:
            raw = base64.b64decode(payload)
            payload = calldata.decode(raw[1:]) if raw[:1] == b"\x00" else raw[1:].decode("utf-8", "replace")
        except Exception:
            pass
    if isinstance(payload, dict) and "readable" in payload:
        try:
            payload = json.loads(payload["readable"])
        except Exception:
            payload = payload["readable"]
    return {"status": r.get("status_name") or r.get("status"), "execution": lr.get("execution_result"), "result": payload, "votes": cd.get("votes") or {}}


def deploy(role, path, cargs):
    c, a = ACCTS[role]
    tx = c.deploy_contract(code=Path(path).read_text(), args=cargs, fees=_fees(c, a))
    r = _wait(c, tx)
    return tx, (r.get("data") or {}).get("contract_address") or r.get("to_address") or r.get("recipient")


def _limited(e) -> bool:
    m = str(e).lower()
    return "429" in m or "rate limit" in m or "too many requests" in m


def _backoff(call, what):
    """Retry only when Studio refused the request for its rate limit: a refused request was not taken."""
    for i in range(8):
        try:
            return call()
        except Exception as e:
            if not _limited(e) or i == 7:
                raise
            log(f"  rate limited on {what}; waiting {15 * (i + 1)} s")
            time.sleep(15 * (i + 1))


def send(role, addr, fn, fargs, value=0, simulate=False):
    """One send only: a retry after the node got it would be a second transaction (rate-limit refusals excepted)."""
    c, a = ACCTS[role]
    fees = _backoff(lambda: _fees(c, a, addr, fn, fargs, value, simulate), "fee estimate")
    tx = _backoff(lambda: c.write_contract(address=addr, function_name=fn, args=fargs, value=value, fees=fees), fn)
    return tx, _result(_wait(c, tx))


def view(addr, fn, fargs):
    c, a = ACCTS["carol"]
    for i in range(8):  # a view has no side effect, so retrying after a gateway error is safe
        try:
            return c.read_contract(address=addr, function_name=fn, args=fargs)
        except Exception:
            if i == 7:
                raise
            time.sleep(10)


def wait_final(tx):
    c, a = ACCTS["carol"]
    t0 = time.time()
    _wait(c, tx, want=("FINALIZED",), seconds=1800)
    return round(time.time() - t0)


def balance(addr):
    c, a = ACCTS["carol"]
    for i in range(8):
        try:
            return int(c.provider.make_request(method="eth_getBalance", params=[addr, "latest"])["result"], 16)
        except Exception:
            if i == 7:
                raise
            time.sleep(10)


def step(case, role, addr, fn, fargs, value=0, expect=None, simulate=False):
    sent_at = utc()  # when the transaction was sent; "at" below is when its receipt came back (a reading's time is its sending)
    log(f"{case}: {fn}{tuple(fargs) } from {role}" + (f" value {value}" if value else ""))
    try:
        tx, r = send(role, addr, fn, fargs, value, simulate)
    except Exception as e:
        tx, r = None, {"status": "SEND_FAILED", "error": str(e)[:300]}
    entry = {"case": case, "sent_at": sent_at, "at": utc(), "from": REC["accounts"][role], "fn": fn, "args": fargs, "value": str(value), "tx": tx,
             **{k: v for k, v in r.items() if k != "votes"}}
    if r.get("votes"):
        entry["votes"] = r["votes"]
    if expect is not None:
        entry["expect"] = expect
    REC["steps"].append(entry)
    save()
    log(f"  -> {r.get('status')} / {r.get('execution')} / {json.dumps(r.get('result'), default=str)[:300]}")
    return tx, r




def hm(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")


BANDS = {"a": [6, 3, 0], "b": [5, 2, 0]}


def terms():
    runs = [{"open": hm(E0 + o * 60), "close": hm(E0 + c * 60), "band": b} for (o, c), b in zip(make_pages.SCHED["runs"], BANDS[TAG])]
    return {"publisher": make_pages.PUBLISHER, "url": f"{make_pages.SITE}/{TAG}/qog.html", "template": make_pages.TEMPLATE,
            "date_template": "", "period": make_pages.PERIOD, "number_format": make_pages.FMT, "labels": make_pages.LABELS,
            "runs": runs, "cutoff": hm(E0), "gap_minutes": make_pages.SCHED["gap"], "min_margin": G // 10}


def at(minute):
    return E0 + minute * 60


RETRY_REASONS = ("N_DARK", "N_READERS_DISAGREE", "N_MODEL_FORMAT", "N_TOO_LONG")  # a render or a model hiccup


def reading(addr, k, case, want, deadline_min, want_reason=None):
    """Send read(k) until the outcome is one of `want` (and, if given, the
    reason is want_reason). A transaction without a majority, or a refusal from
    a render or model hiccup, is sent again. Any other outcome stops the script:
    the run is off its script and is recorded as it stands."""
    while time.time() < at(deadline_min):
        tx, r = step(case, "carol", addr, "read", [k], simulate=True)
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        out, why = res.get("outcome"), res.get("reason", "")
        if r.get("status") in ("ACCEPTED", "FINALIZED") and r.get("execution") == "SUCCESS":
            if out in want and (want_reason is None or why == want_reason):
                return res
            if not (out == "NOTHING" and why in RETRY_REASONS):
                save()
                raise SystemExit(f"{case}: off script: {out} {why}")
            log(f"  {case}: {out} {why}; reading again")
        else:
            log(f"  {case}: transaction {r.get('status')} / {r.get('execution')}; reading again")
        time.sleep(20)
    save()
    raise SystemExit(f"{case}: no {want} before minute {deadline_min}")


def seen_twice(addr, k, case, first_min, deadline_min):
    until(at(first_min))
    r = reading(addr, k, case + " first", ("PENDING", "DECIDED"), deadline_min)
    while r.get("outcome") != "DECIDED":
        until(time.time() + make_pages.SCHED["gap"] * 60 + 20)
        r = reading(addr, k, case + " confirm", ("PENDING", "DECIDED"), deadline_min)
    return r


def marked(addr, k):
    runs = view(addr, "get_runs", [])
    d = runs[k]["decision"]
    return bool(d and d.get("marked") and runs[k]["pending_marked"] and view(addr, "honoured_range", [])["last_counted_run"] >= k)


def marks_in(addr, k, until_ts):
    """Wait for run k's marks until until_ts (the next reading). After 12
    minutes a lost mark is posted again. Returns seconds waited, or None."""
    t0, reposted = time.time(), False
    while time.time() < until_ts:
        try:
            if marked(addr, k):
                return round(time.time() - t0)
        except Exception:
            pass
        if not reposted and time.time() - t0 > 720:
            runs = view(addr, "get_runs", [])
            if not runs[k]["pending_marked"]:
                step(f"remark P {k}", "carol", addr, "remark", ["P", k], simulate=True)
            if not (runs[k]["decision"] or {}).get("marked"):
                step(f"remark D {k}", "carol", addr, "remark", ["D", k], simulate=True)
            reposted = True
        time.sleep(6)
    return None


def final_marked(addr, limit=1800):
    t0, reposted = time.time(), False
    while time.time() - t0 < limit:
        try:
            if view(addr, "honoured_range", [])["final"]:
                return round(time.time() - t0)
        except Exception:
            pass
        if not reposted and time.time() - t0 > 720:
            step("remark F", "carol", addr, "remark", ["F", 0], simulate=True)
            reposted = True
        time.sleep(6)
    raise RuntimeError("the final range never counted")


def claim_all(addr, case):
    for pid in REC["positions"]:
        step(case, "carol", addr, "claim", [int(pid)])


def ok_id(tx_r):
    _tx, r = tx_r
    res = r.get("result")
    if not (isinstance(res, dict) and res.get("ok")):
        save()
        raise SystemExit(f"refused or failed: {r}")
    return res["id"]


def pay_after(addr, k, case, until_ts):
    REC["finality"][f"run{k}_marks_s"] = marks_in(addr, k, until_ts)
    if REC["finality"][f"run{k}_marks_s"] is not None:
        claim_all(addr, case)
        return True
    return False


def main():
    make_accounts()
    save()
    tx, addr = deploy("alice", ROOT / "contracts" / "trueup.py", [json.dumps(terms())])
    REC["contract"] = {"address": addr, "deploy_tx": tx, "terms": terms()}
    log(f"deployed {addr}")
    save()
    h = {k: v for k, v in REC["accounts"].items()}
    if TAG == "a":
        p1 = ok_id(step("offer worked example", "alice", addr, "offer", ["UP", 25, G // 2, 10 * G, 10 * G, h["bob"]], value=10 * G))
        ok_id(step("take worked example", "bob", addr, "take", [p1], value=10 * G))
        _t, r = step("refused: Carol is not the named taker", "carol", addr, "take", [p1], value=10 * G, expect="refused, credited back")
        assert r["result"]["ok"] is False, r
        p2 = ok_id(step("offer asymmetric", "carol", addr, "offer", ["DOWN", 24, G // 5, 3 * G, 7 * G, ""], value=7 * G))
        ok_id(step("take asymmetric", "alice", addr, "take", [p2], value=3 * G))
        REC["positions"] = {str(p1): "worked example", str(p2): "asymmetric"}
    else:
        p1 = ok_id(step("offer", "alice", addr, "offer", ["UP", 20, G, 5 * G, 5 * G, ""], value=5 * G))
        ok_id(step("take", "bob", addr, "take", [p1], value=5 * G))
        REC["positions"] = {str(p1): "b"}
    save()
    if time.time() > E0:
        raise SystemExit("E0 passed before trading finished: start earlier")

    late = []  # runs whose claims wait for marks that arrive after the next reading
    if TAG == "a":
        seen_twice(addr, 0, "run 0", 1, 24)
        if not pay_after(addr, 0, "claims after run 0", at(31)):
            late.append(0)
        until(at(31))
        reading(addr, 1, "run 1 silent change", ("FLAGGED",), 38)
        until(at(34))
        reading(addr, 1, "run 1 silent change again", ("FLAGGED",), 38)
        seen_twice(addr, 1, "run 1", 40, 54)
        if not pay_after(addr, 1, "claims after run 1", at(61)):
            late.append(1)
        seen_twice(addr, 2, "run 2 (final)", 61, 84)
        REC["finality"]["run2_marks_s"] = marks_in(addr, 2, at(84) + 1800)
        claim_all(addr, "final claims")
    else:
        until(at(1))
        reading(addr, 0, "run 0 with the error banner", ("NOTHING", "PENDING_CLEARED"), 6, want_reason="N_MODEL_WITHDRAWN")
        seen_twice(addr, 0, "run 0", 8, 24)
        if not pay_after(addr, 0, "claims after run 0", at(31)):
            late.append(0)
        seen_twice(addr, 1, "run 1 (out of band)", 31, 54)
        if not pay_after(addr, 1, "claims after run 1", at(85) + 30):
            late.append(1)
        until(at(85) + 30)
        step("close_final: nobody read run 2", "carol", addr, "close_final", [], simulate=True)
        REC["finality"]["final_mark_s"] = final_marked(addr)
        claim_all(addr, "final claims")
    REC["late_claims_for_runs"] = late
    for role in ("alice", "bob", "carol"):
        if int(view(addr, "get_claimable", [REC["accounts"][role]])) > 0:
            step(f"withdraw {role}", role, addr, "withdraw", [0])
    REC["final"] = {"runs": view(addr, "get_runs", []), "vintages": view(addr, "get_vintages", []),
                    "honoured_range": view(addr, "honoured_range", []), "totals": view(addr, "totals", []),
                    "positions": [view(addr, "get_position", [int(p)]) for p in REC["positions"]],
                    "flags": [view(addr, "get_flags", [k]) for k in range(3)], "final_record": view(addr, "get_final", []),
                    "balance": str(balance(addr))}
    save()
    log("done: " + json.dumps(REC["final"]["totals"]))


if __name__ == "__main__":
    main()
