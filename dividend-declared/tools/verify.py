#!/usr/bin/env python3
"""Check a Studio live-run record of DividendDeclared against the chain, after
every transaction has finalized, and write the result next to it as
<record>-check.json.

    python3 tools/verify.py examples/live-studio-<tag>.json

For every recorded transaction it re-reads the transaction from the chain and
compares its status and execution result with the record. Then it reads the
contract again:
- each dividend's outcome is the one its page was built to give (the
  'outcome' column below), and is marked finalized;
- every claim the record shows credited floor(pool x shares at the record
  time / supply), and the shares are the record-time balances;
- per dividend, what holders were paid plus what went back to the issuer
  equals the deposit;
- the contract's balance equals locked + credited, and paid_in equals locked +
  credited + withdrawn.
"""
import json
import sys
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

# The outcome each page is built to give (tools/make_pages.py). planted-marker may also be a no reading,
# which ends LAPSED; either way never CANCELLED.
OUTCOME = {"confirmed": ("PAY_CONFIRMED",), "amended": ("PAY_AMENDED",), "cancelled": ("CANCELLED",), "gone": ("PAY_FIRST_STANDS",),
           "history": ("PAY_CONFIRMED",), "proposed": ("PAY_CONFIRMED",),
           "not-cancelled": ("PAY_FIRST_STANDS",), "other-cancelled": ("PAY_FIRST_STANDS",), "since-cancelled": ("LAPSED",), "bracketed-withdrawn": ("LAPSED",), "will-be-declared": ("LAPSED",), "wrong-page": ("LAPSED",), "two-rows": ("LAPSED",),
           "planted-line": ("LAPSED",), "planted-key": ("LAPSED",), "planted-marker": ("PAY_FIRST_STANDS", "LAPSED"), "comparative": ("LAPSED",),
           "cents": ("LAPSED",)}


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    extra = path.with_name(path.stem + "-extra.json")  # steps sent by hand, outside the script (README explains each)
    if extra.exists():
        rec["steps"] = rec["steps"] + json.loads(extra.read_text()).get("steps", [])
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    view = lambda fn, a: c.read_contract(address=rec["contract"]["address"], function_name=fn, args=a)  # noqa: E731
    rows, ok = [], True
    for s in rec["steps"]:
        if not s.get("tx"):
            continue
        t = rpc("eth_getTransactionByHash", [s["tx"]])
        lr = ((t.get("consensus_data") or {}).get("leader_receipt") or [{}])
        lr = lr[0] if isinstance(lr, list) and lr else (lr or {})
        chain_exec = lr.get("execution_result")
        st = t.get("status_name") or t.get("status")
        recorded = s.get("status")
        # the chain must show what the record shows: an accepted transaction may have finalized since; one that
        # Studio cancelled (no majority) must still be cancelled and changed nothing
        match = chain_exec == s.get("execution") and (st == recorded or (recorded == "ACCEPTED" and st == "FINALIZED"))
        ok &= match
        rows.append({"case": s["case"], "fn": s["fn"], "tx": s["tx"], "status": st, "recorded_status": recorded, "execution": chain_exec,
                     "recorded_execution": s.get("execution"), "votes": (t.get("consensus_data") or {}).get("votes") or {}, "match": match})
    out = {"record": path.name, "transactions": len(rows), "all_match": ok, "rows": rows}
    share = view("get_share", [])
    supply = int(share["supply"])
    divs = {}
    for slug, d in rec["dividends"].items():
        g = view("get_dividend", [d["id"]])
        s, t = g["state"], g["terms"]
        good = s["outcome"] in OUTCOME.get(slug, ()) and s["finalized"] is True and s["closed"] is True
        good &= int(s["paid"]) + int(s["issuer_back"]) == int(s["deposit"])
        divs[slug] = {"id": d["id"], "outcome": s["outcome"], "pool": s["pool"], "paid": s["paid"], "issuer_back": s["issuer_back"],
                      "deposit": s["deposit"], "finalized": s["finalized"], "closed": s["closed"], "expected": list(OUTCOME.get(slug, ())), "ok": good}
        ok &= good
    claims = []
    for s in rec["steps"]:
        r = s.get("result")
        if s.get("fn") == "claim" and isinstance(r, dict) and r.get("ok"):
            g = view("get_dividend", [r["id"]])
            shares = int(view("balance_at", [s["from"], g["terms"]["record_time"]]))
            want = int(g["state"]["pool"]) * shares // supply
            good = int(r["credited"]) == want and int(r["shares"]) == shares
            claims.append({"id": r["id"], "holder": s["from"], "shares": r["shares"], "credited": r["credited"], "expected": str(want), "ok": good})
            ok &= good
    # the deployed code is the contract in this repository, byte for byte
    import base64
    import hashlib
    code = base64.b64decode(rpc("gen_getContractCode", [rec["contract"]["address"]]))
    src = (Path(__file__).resolve().parents[1] / "contracts" / "dividend_declared.py").read_bytes()
    out["code"] = {"deployed_sha256": hashlib.sha256(code).hexdigest(), "repo_sha256": hashlib.sha256(src).hexdigest(), "identical": code == src}
    ok &= out["code"]["identical"]
    totals = view("totals", [])
    bal = int(rpc("eth_getBalance", [rec["contract"]["address"], "latest"]), 16)
    out.update(dividends=divs, claims=claims, totals=totals, balance=str(bal),
               balance_reconciles=bal == int(totals["locked"]) + int(totals["credited"]), adds_up=totals["adds_up"] is True)
    ok &= out["balance_reconciles"] and out["adds_up"]
    out["all_match"] = ok
    check = path.with_name(path.stem + "-check.json")
    check.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    bad = [r for r in rows if not r["match"]]
    if bad:
        print("MISMATCH:", json.dumps(bad, indent=1)[:2000])


if __name__ == "__main__":
    main()
