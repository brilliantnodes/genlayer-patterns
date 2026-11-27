#!/usr/bin/env python3
"""Check a CouponCover Studio live-run record against the chain, after every
transaction has finalized, and write the result next to it as
<record>-check.json (pattern of report-reader/tools/verify.py).

    python tools/verify.py examples/live-studio-<tag>.json

For every recorded transaction it re-reads the transaction from the chain and
compares its status and execution result with the record. Then it reads the
contract again: every cover's state and finality mark, and the contract's
balance, which must equal locked + pending + credited (withdrawals are paid
when their transaction finalizes, so a balance read before that can still
include them).
"""
import json
import sys
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    rows, ok = [], True
    for s in rec["steps"]:
        if not s.get("tx"):
            continue
        t = rpc("eth_getTransactionByHash", [s["tx"]])
        lr = ((t.get("consensus_data") or {}).get("leader_receipt") or [{}])
        lr = lr[0] if isinstance(lr, list) and lr else (lr or {})
        chain_exec = lr.get("execution_result")
        match = chain_exec == s.get("execution") and t.get("status") in ("ACCEPTED", "FINALIZED")
        ok &= match
        rows.append({"case": s["case"], "fn": s["fn"], "tx": s["tx"], "status": t.get("status"), "execution": chain_exec,
                     "recorded_execution": s.get("execution"), "votes": (t.get("consensus_data") or {}).get("votes") or {}, "match": match})
    addr = rec["contract"]["address"]
    totals = c.read_contract(address=addr, function_name="totals", args=[])
    bal = int(rpc("eth_getBalance", [addr, "latest"]), 16)
    out = {"record": path.name, "transactions": len(rows), "contract": addr, "totals": totals, "balance": str(bal),
           "balance_reconciles": bal == int(totals["locked"]) + int(totals["pending"]) + int(totals["credited"])}
    ok &= out["balance_reconciles"]
    covers = {}
    for case, cv in rec.get("covers", {}).items():
        g = c.read_contract(address=addr, function_name="get_cover", args=[cv["id"]])
        recorded = ((rec.get("final") or {}).get("covers") or {}).get(case, {})
        decided = g.get("state") in ("TRIGGERED", "NOT_CONFIRMED", "EXPIRED", "LAPSED", "WITHDRAWN")
        good = g.get("state") == recorded.get("state") and g.get("digest") == cv["digest"] and (not decided or g.get("finalized") is True)
        covers[case] = {"id": cv["id"], "state": g.get("state"), "recorded_state": recorded.get("state"), "finalized": g.get("finalized"),
                        "attempts": [(a["mode"], a["kind"], a["leader_pages"]) for a in g.get("attempts", [])], "due": g.get("due"), "match": good}
        ok &= good
    out["covers"] = covers
    out["accounts"] = {r: str(int(rpc("eth_getBalance", [a, "latest"]), 16)) for r, a in rec["accounts"].items()}
    out["all_match"] = ok
    out["rows"] = rows
    check = path.with_name(path.stem + "-check.json")
    check.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    bad = [r for r in rows if not r["match"]]
    if bad:
        print("MISMATCH:", json.dumps(bad, indent=1)[:2000])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
