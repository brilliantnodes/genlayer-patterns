#!/usr/bin/env python3
"""Run DividendDeclared live on GenLayer Studio and record every transaction.

    python3 tools/live.py <tag> <E0_unix> [--contract 0x..] [--resume] [--cases a,b,c]

Needs genlayer-py 0.19 or later (Studio's fee distribution). --resume goes on from
an existing record after the declarations, with the same accounts.

The pages must already be live at
  https://privatecredit.brilliantnodes.com/dividend-declared/<tag>/<slug>.html
(made by tools/make_pages.py <tag> <E0>; same tag and E0). E0 must be at least
10 minutes in the future when the script starts: deploying and 15 declarations
come first (each record time, E0 + 32, must be 5 minutes after its declaration).
Each step records sent_at (when it was sent) and at (when its receipt came back).

Timeline (minutes after E0; tools/make_pages.py SCHED):
  before E0  deploy (Bob 700 shares, Carol 300); Alice, the issuer, declares
             13 dividends with test GEN deposits; a declaration by Bob and one
             with a wrong record date are refused and their deposits credited
             back
  E0         Bob transfers 100 shares to Carol (before the record time: counts)
  E0 + 1     the first reading of all 13; a second reading sent too early
             (refused)
  E0 + 31    the proposed dividend read again, now approved: payment opens
  E0 + 33    Bob transfers 200 more to Carol (after the record time 32: does
             not count)
  E0 + 46    the second readings (payment time 45): confirmed, amended,
             cancelled, page gone, history table, approved; the refusal
             dividends settle as LAPSED
             once each decision is finalized and marked: claims and releases
  E0 + 76    settle: the page-gone dividend's first reading stands (confirm
             window closed at 75); claims and releases
  end        withdrawals; totals reconciled against the contract's balance

Three throwaway Studio accounts funded from Studio's faucet; their keys are
kept in LIVE_KEY_DIR (default /home/claude/ic-keys-dividend), never printed.
Fictional company and pages; only test GEN moves.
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
SITE = os.environ.get("DD_SITE", make_pages.SITE)
args = sys.argv[1:]
TAG, E0 = args[0], int(args[1])


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


REC_PATH = ROOT / "examples" / f"live-studio-{TAG}.json"
REC = {"net": "studio", "tag": TAG, "e0": E0, "site": SITE, "contract": {}, "accounts": {}, "dividends": {}, "steps": [], "finality": {}}
T = make_pages.times(E0)
SLUGS = ["confirmed", "amended", "cancelled", "gone", "history", "proposed", "not-cancelled", "will-be-declared", "wrong-page", "two-rows", "planted-line", "planted-key",
         "planted-marker", "comparative", "cents"]
SECOND = ["confirmed", "amended", "cancelled", "gone", "history", "proposed", "not-cancelled"]
EXPECT = {s: e for s, (_b, e) in make_pages.build(E0)["pages"].items()}
SLUGS.insert(SLUGS.index("not-cancelled") + 1, "other-cancelled")
SLUGS[SLUGS.index("other-cancelled") + 1:SLUGS.index("other-cancelled") + 1] = ["since-cancelled", "bracketed-withdrawn"]
SECOND.append("other-cancelled")
if "--cases" in args:  # a shorter run on some of the pages, e.g. --cases confirmed,cancelled,history
    _only = opt("--cases").split(",")
    SLUGS[:] = [x for x in SLUGS if x in _only]
    SECOND[:] = [x for x in SECOND if x in _only]
DEPOSITS = {"confirmed": 10 * G + 7, "amended": 10 * G, "cancelled": 5 * G, "gone": 5 * G, "history": 5 * G, "proposed": 5 * G, "not-cancelled": 5 * G, "other-cancelled": 5 * G}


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
    d = Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-dividend"))
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    f = d / f"studio-{REC_PATH.stem}.json"
    keys = json.loads(f.read_text()) if f.exists() else {}
    keys[role] = a.key.hex() if hasattr(a.key, "hex") else str(a.key)
    f.write_text(json.dumps(keys))
    os.chmod(f, 0o600)


def resume_accounts():
    """--resume: the same throwaway accounts, from LIVE_KEY_DIR."""
    keys = json.loads((Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-dividend")) / f"studio-{REC_PATH.stem}.json").read_text())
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
    log(f"{case}: {fn}{tuple(fargs) if fn != 'declare_dividend' else ''} from {role}" + (f" value {value}" if value else ""))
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


def terms(slug):
    fmt = {"decimal_separator": ".", "thousands_separator": ",", "decimals": 1}
    return {"url": f"{SITE}/{TAG}/{slug}.html", "currency": "GBP", "record_date": make_pages.stamp(T["record"])[:10],
            "record_time": make_pages.stamp(T["record"]), "payment_date": make_pages.stamp(T["payment"])[:10],
            "payment_time": make_pages.stamp(T["payment"]), "confirm_window_minutes": make_pages.SCHED["confirm_window"],
            "claim_window_minutes": make_pages.SCHED["claim_window"], "number_format": fmt}


def dividend(addr, did):
    return view(addr, "get_dividend", [did])


def wait_marked(addr, did, t0, limit=1800):
    """Poll until the dividend's decision is marked finalized (its own
    on='finalized' message has run). Returns seconds since t0."""
    while time.time() - t0 < limit:
        try:
            if dividend(addr, did)["state"]["finalized"] is True:
                return round(time.time() - t0)
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError(f"dividend {did} never marked finalized")


def pay_out(addr, ids, decided):
    """For each decided dividend: wait for its finality mark, then the holders
    claim (paying outcomes) and anyone releases the issuer's part."""
    for slug in decided:
        did = ids[slug]
        d = dividend(addr, did)
        if d["state"]["phase"] != "FINAL":
            continue
        tx, t0 = REC["dividends"][slug].get("decided_tx"), REC["dividends"][slug].get("decided_t0", time.time())
        if tx:
            try:
                REC["finality"][f"{slug}_decision_finalized_after_s"] = wait_final(tx)
            except Exception as e:
                log(f"  {slug}: {e}")
        try:
            REC["finality"][f"{slug}_marked_after_s"] = wait_marked(addr, did, t0, 900)
        except RuntimeError:
            step(f"{slug}: remark (the finality mark had not run after 15 minutes)", "carol", addr, "remark", [did], expect="posted", simulate=True)
            REC["finality"][f"{slug}_marked_after_remark_s"] = wait_marked(addr, did, time.time())
        save()
        out = d["state"]["outcome"]
        if out.startswith("PAY_"):
            for role in ("bob", "carol"):
                step(f"{slug}: {role} claims ({out})", role, addr, "claim", [did], expect="credited pool x shares at the record time / 1000")
        step(f"{slug}: release the issuer's part ({out})", "carol", addr, "release", [did], expect="excess and dust to the issuer")


def main():
    if E0 % 60:
        sys.exit("E0 must be a whole minute")
    if time.time() > E0 - 10 * 60 and not opt("--contract") and "--resume" not in args:
        sys.exit("E0 must be at least 10 minutes ahead (deploy and 15 declarations come first)")
    global REC
    resume = "--resume" in args
    if resume:
        # the declarations were sent by an earlier start of this script (stopped while waiting for E0); go on from there
        REC = json.loads(REC_PATH.read_text())
        REC.setdefault("notes", []).append(f"resumed at {utc()} after the declarations")
        resume_accounts()
        addr = REC["contract"]["address"]
        ids = {slug: d["id"] for slug, d in REC["dividends"].items()}
    else:
        make_accounts()
        save()
        addr, ids = declare_all()
    run(addr, ids)


def declare_all():
    holders = [{"address": REC["accounts"]["bob"], "shares": 700}, {"address": REC["accounts"]["carol"], "shares": 300}]
    addr = opt("--contract")
    if not addr:
        tx, addr = deploy("alice", ROOT / "contracts" / "dividend_declared.py", [make_pages.COMPANY, make_pages.ISIN, json.dumps(holders)])
        REC["contract"] = {"address": addr, "deploy_tx": tx, "holders": holders}
        log(f"deployed at {addr} ({tx})")
    else:
        REC["contract"] = {"address": addr}
    save()

    ids = {}
    for slug in SLUGS:
        v = DEPOSITS.get(slug, G)
        tx, r = step(f"declare {slug}", "alice", addr, "declare_dividend", [json.dumps(terms(slug))], value=v, expect="ok, deposit locked")
        res = r.get("result") if isinstance(r.get("result"), dict) else {}
        did = res.get("id") or str(view(addr, "get_share", [])["dividends"])
        ids[slug] = did
        REC["dividends"][slug] = {"id": did, "url": terms(slug)["url"], "deposit": str(v), "declare_tx": tx, "expect": EXPECT[slug]}
        save()
    step("declaration by a holder (refused, value credited back)", "bob", addr, "declare_dividend", [json.dumps(terms("confirmed"))], value=G // 10,
         expect="ok False: only the issuer")
    bad = dict(terms("confirmed"), record_date=make_pages.stamp(T["record"] + 86400)[:10])
    step("declaration with a wrong record date (refused, value credited back)", "alice", addr, "declare_dividend", [json.dumps(bad)], value=G // 10,
         expect="ok False: record_date must be the UTC day of record_time")
    return addr, ids


def run(addr, ids):
    until(E0)
    step("Bob transfers 100 shares to Carol (before the record time)", "bob", addr, "transfer", [REC["accounts"]["carol"], 100], expect="counts")
    until(E0 + 60)
    for slug in SLUGS:
        step(f"{slug}: first reading", "carol", addr, "read", [ids[slug]], expect=REC["dividends"][slug]["expect"])
    step("confirmed: second reading before the payment time (refused)", "carol", addr, "read", [ids["confirmed"]], expect="error: opens at the payment time")

    if "proposed" in ids:
        until(T["approve"] + 60)
        step("proposed: read again after approval", "carol", addr, "read", [ids["proposed"]], expect="READ DECLARED: OPEN")
    until(T["record"] + 60)
    step("Bob transfers 200 shares to Carol (after the record time)", "bob", addr, "transfer", [REC["accounts"]["carol"], 200], expect="does not count")

    until(T["payment"] + 60)
    decided = []
    for slug in SECOND:
        tx, r = step(f"{slug}: second reading", "carol", addr, "read", [ids[slug]], expect=REC["dividends"][slug]["expect"], simulate=True)
        if dividend(addr, ids[slug])["state"]["phase"] == "FINAL":  # the contract's own state, not the receipt
            REC["dividends"][slug].update(decided_tx=tx, decided_t0=time.time())
            decided.append(slug)
    for slug in SLUGS:
        if slug in SECOND:
            continue
        st = dividend(addr, ids[slug])["state"]["phase"]
        if st == "WAITING_FIRST":
            tx, r = step(f"{slug}: settle (no decided first reading before the payment time)", "carol", addr, "settle", [ids[slug]], expect="LAPSED",
                         simulate=True)
            REC["dividends"][slug].update(decided_tx=tx, decided_t0=time.time())
            decided.append(slug)
    save()
    pay_out(addr, ids, decided)

    until(T["confirm_close"] + 60)
    late = []
    for slug in SLUGS:
        st = dividend(addr, ids[slug])["state"]
        if st["phase"] == "OPEN":
            tx, r = step(f"{slug}: settle (no decided second reading before the confirm window closed)", "carol", addr, "settle", [ids[slug]],
                         expect="PAY_FIRST_STANDS", simulate=True)
            REC["dividends"][slug].update(decided_tx=tx, decided_t0=time.time())
            late.append(slug)
    pay_out(addr, ids, late)

    for role in ("bob", "carol", "alice"):
        if int(view(addr, "get_claimable", [REC["accounts"][role]])) > 0:
            step(f"withdraw ({role})", role, addr, "withdraw", [0], expect="transfer at finality")

    c0 = ACCTS["carol"][0]
    for s_ in REC["steps"]:  # receipts read before the result decoding was fixed: decode them again from the chain
        if s_.get("tx") and s_.get("result") is None:
            try:
                s_["result"] = _result(_tx(c0, s_["tx"]))["result"]
            except Exception:
                pass
    final = {"share": view(addr, "get_share", []), "totals": view(addr, "totals", []), "balance": str(balance(addr)), "dividends": {}, "claimable": {},
             "balances_at_record": {}}
    for slug, did in ids.items():
        final["dividends"][slug] = dividend(addr, did)
        final["dividends"][slug]["attempts_kept"] = view(addr, "get_attempts", [did])["kept"]
    for role, a in REC["accounts"].items():
        final["claimable"][role] = view(addr, "get_claimable", [a])
        final["balances_at_record"][role] = view(addr, "balance_at", [a, T["record"]])
    REC["final"] = final
    save()
    t = final["totals"]
    log(f"contract balance {final['balance']} vs locked {t['locked']} + credited {t['credited']} (withdrawals pay at finality)")
    log(f"record written to {REC_PATH}")


if __name__ == "__main__":
    main()
