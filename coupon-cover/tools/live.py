#!/usr/bin/env python3
"""Run CouponCover live on GenLayer Studio and record every transaction
(pattern of report-reader/tools/live.py, Studio backend).

    LIVE_KEY_DIR=/home/claude/ic-keys-coupon <venv with genlayer-py 0.19>/bin/python tools/live.py <tag> [--e0 <unix>|auto] [--lead <minutes>] [--contract 0x..]

The pages must already be live at
  https://privatecredit.brilliantnodes.com/coupon-cover/<tag>/<case>/notices.html
(tools/make_pages.py <tag> <coupon_date> pages, then published by the main
session). The coupon date is read from pages/<tag>/manifest.json.

E0 is the grace period's end (a whole minute, UTC); 'auto' takes the next
whole minute 40 minutes from now, which leaves time for the offers and buys.
Every cover: payout 1 GEN, premium 250 bps (0.025 GEN), buy by E0 - 1 min,
reading period 45 min, confirmation gap 10 min, confirmation window 30 min.

Timeline:
  before E0    deploy; one offer per case (16 covers in run c2: two with two
               pages, one whose page switches to a paid notice at E0 + 6 min);
               an offer whose notice page is on the issuer's own domain
               (refused, value credited back); the buyer buys each cover,
               after one buy with the wrong premium (refused, credited back);
               a reading before the grace end (refused)
  E0           first reading of 'normal'; its confirming reading at once
               (refused: the gap); first readings of every other cover
  first + 10m  confirming readings of 'normal' and of the two-page cover:
               TRIGGERED; of 'retracted' (after its switch): NOT_CONFIRMED;
               wait until the network has finalized each and the contract has
               credited it (its own on='finalized' message)
  E0 + 45m     settle every cover still ACTIVE: EXPIRED, collateral to the
               seller; a cover still CONFIRMING is settled after its window
  end          wait for every credit; withdraw for all three accounts;
               totals and the contract balance recorded

Three throwaway Studio accounts funded from Studio's faucet; their keys are
kept in LIVE_KEY_DIR (never printed, never committed). Fictional pages only;
only test GEN moves.
"""
import base64
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet
from genlayer_py.abi import calldata
from genlayer_py.transactions.fees import MessageType, encode_external_message_fee_params

ROOT = Path(__file__).resolve().parents[1]
G = 10**18
SITE = os.environ.get("CC_SITE", "https://privatecredit.brilliantnodes.com")
PAYOUT = G
BPS = 250
READ_MIN, GAP_MIN, CONFIRM_MIN = 45, 10, 30
args = sys.argv[1:]
TAG = args[0]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


MANIFEST = json.loads((ROOT / "pages" / TAG / "manifest.json").read_text())
COUPON = MANIFEST["coupon_date"]
E0 = opt("--e0", "auto")
LEAD = int(opt("--lead", "40"))  # minutes before the grace end for the offers and buys (auto)
E0 = (int(time.time()) // 60 + LEAD + 1) * 60 if E0 == "auto" else int(E0)
assert E0 % 60 == 0, "E0 must be a whole minute"
REC_PATH = ROOT / "examples" / f"live-studio-{TAG}.json"
REC = {"net": "studio", "tag": TAG, "coupon_date": COUPON, "e0": E0, "site": SITE, "contract": {}, "accounts": {}, "covers": {}, "steps": []}
KEY_DIR = Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-coupon"))
ACCTS = {}


def utc(ts=None):
    return datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def minute(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")


def log(msg):
    print(f"{utc()} {msg}", flush=True)


def save():
    REC_PATH.parent.mkdir(parents=True, exist_ok=True)
    REC_PATH.write_text(json.dumps(REC, indent=1, default=str))


def until(ts):
    while time.time() < ts:
        time.sleep(min(5, max(0.5, ts - time.time())))


def url(case):
    return f"{SITE}/coupon-cover/{TAG}/{case}/notices.html"


# ------------------------------------------------------------------ Studio


def _keep_key(role, a):
    """Keep the throwaway key outside the repo, so a run cut short can be
    finished by hand (withdrawals need the parties' own keys). Never printed."""
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    f = KEY_DIR / f"studio-{REC_PATH.stem}.json"
    keys = json.loads(f.read_text()) if f.exists() else {}
    keys[role] = a.key.hex() if hasattr(a.key, "hex") else str(a.key)
    f.write_text(json.dumps(keys))
    os.chmod(f, 0o600)


def make_accounts():
    for role in ("seller", "buyer", "carol"):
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


# Since late November 2026 Studio's consensus contract refuses a transaction with no fee distribution
# ("FeesDistributionMissing"), as Bradbury does (same handling as dividend-declared/tools/live.py, genlayer-py
# 0.19): every send carries genlayer-py's estimate; withdraw also carries an external-message allocation for the
# transfer to the caller; a write that may post the finality message (a confirming reading, settle) uses Studio's
# simulated estimate, which includes the allocation for the messages it observes. Unused budget is refunded.
PAYOUT_GAS, PAYOUT_GAS_PRICE = 100000, 10**9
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
        try:
            e = c.estimate_transaction_fees_for_write(address=addr, function_name=fn, account=a, args=fargs, value=value)
        except Exception as ex:
            log(f"  simulated fee estimate failed ({str(ex)[:120]}); plain estimate")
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


def deploy(role, path):
    c, a = ACCTS[role]
    tx = c.deploy_contract(code=Path(path).read_text(), args=[], fees=_fees(c, a))
    r = _wait(c, tx)
    return tx, (r.get("data") or {}).get("contract_address") or r.get("to_address") or r.get("recipient")


def send(role, addr, fn, fargs, value=0, simulate=False):
    """One send only: a retry after the node got it would be a second transaction."""
    c, a = ACCTS[role]
    tx = c.write_contract(address=addr, function_name=fn, args=fargs, value=value, fees=_fees(c, a, addr, fn, fargs, value, simulate))
    return tx, _result(_wait(c, tx))


def view(addr, fn, fargs):
    c, _a = ACCTS["carol"]
    for i in range(8):  # a view has no side effect, so a retry after a gateway error is safe
        try:
            return c.read_contract(address=addr, function_name=fn, args=fargs)
        except Exception:
            if i == 7:
                raise
            time.sleep(10)


def wait_final(tx):
    c, _a = ACCTS["carol"]
    t0 = time.time()
    _wait(c, tx, want=("FINALIZED",), seconds=1800)
    return round(time.time() - t0)


def balance(addr):
    c, _a = ACCTS["carol"]
    for i in range(8):
        try:
            return int(c.provider.make_request(method="eth_getBalance", params=[addr, "latest"])["result"], 16)
        except Exception:
            if i == 7:
                raise
            time.sleep(10)


def step(case, role, addr, fn, fargs, value=0, expect=None, simulate=False):
    log(f"{case}: {fn}{tuple(a if len(str(a)) < 80 else str(a)[:77] + '...' for a in fargs)} from {role}" + (f" value {value}" if value else ""))
    try:
        tx, r = send(role, addr, fn, fargs, value, simulate)
    except Exception as e:
        tx, r = None, {"status": "SEND_FAILED", "error": str(e)[:300]}
    entry = {"case": case, "at": utc(), "from": REC["accounts"][role], "fn": fn, "args": fargs, "value": str(value), "tx": tx, **{k: v for k, v in r.items() if k != "votes"}}
    if r.get("votes"):
        entry["votes"] = r["votes"]
    if expect is not None:
        entry["expect"] = expect
    REC["steps"].append(entry)
    save()
    log(f"  -> {r.get('status')} / {r.get('execution')} / {json.dumps(r.get('result'), default=str)[:300]}")
    return tx, r


# ------------------------------------------------------------------ the run

ALL_CASES = ["normal", "retracted", "two-page", "two-page-disagree", "paid", "silent", "intent", "pik", "standstill", "other-isin", "other-date",
             "definition", "next-coupon", "whether", "whether-condition", "earlier-coupon", "injection-hide", "injection-key", "wrong-page"]
NEEDS = {"two-page": ("normal", "exchange-silent"), "two-page-disagree": ("normal", "exchange-paid")}
PUBLISHED = {p["case"] for p in MANIFEST["pages"]}
CASES = [c for c in ALL_CASES if all(n in PUBLISHED for n in NEEDS.get(c, (c,)))]  # the cases this tag's pages allow
CONFIRM = ("normal", "retracted", "two-page")  # covers that get a confirming reading
RETRACT_AT = E0 + 6 * 60  # the retracted page shows its paid notice from this time (its URL carries ?after=)
PUBLISHER = {"wrong-page": "Harrowgate Trustee Services Ltd"}  # the trustee is named; the page is the issuer's own


def cover_terms(case, issuer_domain="calderbrook-energy.example"):
    if case in ("two-page", "two-page-disagree"):
        second = "exchange-silent" if case == "two-page" else "exchange-paid"
        pages = [{"source": "Harrowgate Trustee Services Ltd", "url": url("normal")}, {"source": "Ostmere Exchange", "url": url(second)}]
    elif case == "retracted":
        pages = [{"source": "Harrowgate Trustee Services Ltd", "url": url("retracted") + f"?after={RETRACT_AT}"}]
    else:
        pages = [{"source": PUBLISHER.get(case, "Harrowgate Trustee Services Ltd"), "url": url(case)}]
    return {
        "bond_name": "Calderbrook Energy plc 6.25% Notes due 2029", "isin": "QZCALDRB2906", "coupon_date": COUPON,
        "grace_end": minute(E0), "reading_minutes": READ_MIN, "confirm_gap_minutes": GAP_MIN, "confirm_window_minutes": CONFIRM_MIN,
        "buy_by": minute(E0 - 60), "notice_pages": pages, "issuer_domain": issuer_domain, "premium_bps": BPS, "payout_wei": str(PAYOUT),
    }


EXPECT = {c["case"]: c["expect"] for c in MANIFEST["pages"]}
EXPECT["two-page"] = "FAILURE + SILENT = FAILURE, then FAILURE again: TRIGGERED"
EXPECT["two-page-disagree"] = "FAILURE + PAID: NO_READING; settle: EXPIRED"
EXPECT["retracted"] = "FAILURE, then (after the page shows its paid notice) NO_FAILURE: NOT_CONFIRMED, collateral to the seller"


def cover_state(addr, cid):
    return view(addr, "get_cover", [cid])


def wait_credited(addr, cid, t0):
    while time.time() - t0 < 1800:
        try:
            if cover_state(addr, cid).get("finalized") is True:
                return round(time.time() - t0)
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError(f"cover {cid} never credited")


def main():
    log(f"tag {TAG}, coupon date {COUPON}, grace end E0 = {minute(E0)} UTC")
    make_accounts()
    save()
    addr = opt("--contract")
    if not addr:
        code_path = ROOT / "contracts" / "coupon_cover.py"
        tx, addr = deploy("seller", code_path)
        REC["contract"] = {"address": addr, "deploy_tx": tx, "code_sha256": hashlib.sha256(code_path.read_bytes()).hexdigest()}
        log(f"contract deployed at {addr} ({tx})")
    else:
        REC["contract"] = {"address": addr}
    save()

    ids = {}
    for case in CASES:
        _tx, r = step(f"offer {case}", "seller", addr, "offer", [json.dumps(cover_terms(case))], value=PAYOUT, expect="ok, payout locked")
        res = r.get("result") or {}
        if isinstance(res, dict) and res.get("ok"):
            ids[case] = res["id"]
            REC["covers"][case] = {"id": res["id"], "digest": res["digest"], "premium_wei": res["premium_wei"], "expect": EXPECT.get(case, "")}
    t = cover_terms("normal", issuer_domain="brilliantnodes.com")
    step("offer refused: notice page on the issuer's own domain (value credited back)", "seller", addr, "offer", [json.dumps(t)], value=PAYOUT,
         expect="ok false, third party")
    save()
    for case in CASES:
        if case not in ids:
            continue
        cv = REC["covers"][case]
        if case == "normal":
            step("buy refused: wrong premium (credited back)", "buyer", addr, "buy", [cv["id"], cv["digest"]], value=int(cv["premium_wei"]) - 1,
                 expect="ok false, the premium is exactly")
        step(f"buy {case}", "buyer", addr, "buy", [cv["id"], cv["digest"]], value=int(cv["premium_wei"]), expect="ACTIVE, premium credited to the seller")
    if time.time() > E0 - 60:
        log("WARNING: setup ran past buy_by; some buys may have been refused")
    step("read before the grace end (refused)", "carol", addr, "read", [ids["normal"]], expect="error: reading period opens at E0")

    until(E0 + 20)
    step("first reading: normal", "carol", addr, "read", [ids["normal"]], expect=EXPECT["normal"])
    step("confirming reading at once (refused: the gap)", "carol", addr, "read", [ids["normal"]], expect="error: confirming reading may be sent from")
    if time.time() > RETRACT_AT - 30:
        log("WARNING: the retracted page may already show its paid notice")
    for case in CASES[1:]:
        if case in ids:
            step(f"first reading: {case}", "carol", addr, "read", [ids[case]], expect=EXPECT.get(case, ""))

    for case in CONFIRM:
        if case not in ids:
            continue
        cv = cover_state(addr, ids[case])
        if cv["state"] != "CONFIRMING":
            log(f"  {case} is {cv['state']}, not CONFIRMING: no confirming reading")
            continue
        until(cv["first"]["at"] + GAP_MIN * 60 + 20)
        until(max(cv["first"]["at"] + GAP_MIN * 60, RETRACT_AT if case == "retracted" else 0) + 20)
        tx, r = step(f"confirming reading: {case}", "buyer" if case != "retracted" else "seller", addr, "read", [ids[case]],
                     expect="NO_FAILURE: NOT_CONFIRMED" if case == "retracted" else "FAILURE again: TRIGGERED", simulate=True)
        t0 = time.time()
        if tx:
            REC.setdefault("finality", {})[f"{case}_finalized_after_s"] = wait_final(tx)
        REC.setdefault("finality", {})[f"{case}_credited_after_s"] = wait_credited(addr, ids[case], t0)
        save()

    until(E0 + READ_MIN * 60 + 20)
    for case in CASES:
        if case not in ids:
            continue
        cv = cover_state(addr, ids[case])
        if cv["state"] == "ACTIVE":
            step(f"settle {case} (no confirmed failure in the reading period)", "carol", addr, "settle", [ids[case]], expect="EXPIRED, collateral to the seller", simulate=True)
        elif cv["state"] == "CONFIRMING":
            ends = datetime.strptime(cv["confirm_until"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
            until(ends + 20)
            step(f"settle {case} (failure reading not confirmed in its window)", "carol", addr, "settle", [ids[case]], expect="EXPIRED, collateral to the seller", simulate=True)
    t0 = time.time()
    for case in CASES:
        if case in ids and cover_state(addr, ids[case])["state"] in ("EXPIRED", "TRIGGERED", "NOT_CONFIRMED"):
            REC.setdefault("finality", {})[f"{case}_credited_after_s"] = wait_credited(addr, ids[case], t0)
    save()

    acc = REC["accounts"]
    for role in ("seller", "buyer", "carol"):
        if int(view(addr, "get_claimable", [acc[role]])) > 0:
            step(f"withdraw ({role})", role, addr, "withdraw", [0])
    final = {"covers": {}, "totals": view(addr, "totals", []), "contract_balance": str(balance(addr))}
    for case, cid in ids.items():
        final["covers"][case] = cover_state(addr, cid)
    final["claimable"] = {r: view(addr, "get_claimable", [a]) for r, a in acc.items()}
    REC["final"] = final
    save()
    t = final["totals"]
    log(f"contract balance {final['contract_balance']} vs locked {t['locked']} + pending {t['pending']} + credited {t['credited']}")
    log(f"record written to {REC_PATH}")


if __name__ == "__main__":
    main()
