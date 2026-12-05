#!/usr/bin/env python3
"""Check the StepUpExample live record against the chain.

    python3 tools/verify_consumer.py examples/live-studio-consumer.json

1. Every recorded transaction (deploys included) is FINALIZED with the recorded
   execution result; validator votes are counted.
2. Each deployed code is examples/consumer/step_up_example.py byte for byte and
   points at the recorded TrueUp address.
3. Each deal's payout equals step(h) at the TrueUp run's final figure, read
   from TrueUp on chain now; the rest of the cap went back to the payer.
4. Each consumer's balance is 0 once the withdrawals are finalized, and its
   totals add up. Writes <record>-check.json next to the record.
"""
import base64
import hashlib
import json
import sys
import time
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = Path(__file__).resolve().parents[1]


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    ok, rows, vf, va = True, [], 0, 0
    txs = [(f"{k}-deploy", "deploy", d["tx"], "SUCCESS") for k, d in rec["deployments"].items()] + \
          [(s["case"], s["fn"], s["tx"], s.get("execution")) for s in rec["steps"] if s.get("tx")]
    for case, fn, tx, want in txs:
        for _ in range(120):
            t = rpc("eth_getTransactionByHash", [tx])
            st = t.get("status_name") or t.get("status")
            if st == "FINALIZED":
                break
            time.sleep(15)
        lr = (t.get("consensus_data") or {}).get("leader_receipt") or [{}]
        lr = lr[0] if isinstance(lr, list) and lr else (lr or {})
        votes = (t.get("consensus_data") or {}).get("votes") or {}
        vf += sum(str(v).lower() in ("agree", "1") for v in votes.values())
        va += sum(str(v).lower() in ("disagree", "2") for v in votes.values())
        match = st == "FINALIZED" and lr.get("execution_result") == want
        ok &= match
        rows.append({"case": case, "fn": fn, "tx": tx, "status": st, "execution": lr.get("execution_result"), "votes": votes, "match": match})
    out = {"record": path.name, "transactions": len(rows), "transactions_match": all(r["match"] for r in rows), "votes_for": vf, "votes_against": va,
           "deployments": {}}
    src = (ROOT / "examples" / "consumer" / "step_up_example.py").read_bytes()
    for k, d in rec["deployments"].items():
        addr = d["address"]
        view = lambda fn, a: c.read_contract(address=addr, function_name=fn, args=a)  # noqa: E731
        code = base64.b64decode(rpc("gen_getContractCode", [addr]))
        hr = c.read_contract(address=d["trueup"], function_name="honoured_range", args=[])
        deal, tot = view("get_deal", [1]), view("totals", [])
        bal = int(rpc("eth_getBalance", [addr, "latest"]), 16)
        cap, tick, strike = int(d["cap"]), int(d["tick"]), int(d["strike"])
        h = int(hr["lo"]) if hr.get("final") and hr.get("lo") == hr.get("hi") else None
        want_r = None if h is None else max(0, min(cap, tick * (h - strike)))
        r = {"address": addr, "trueup": d["trueup"], "code_identical": code == src, "code_sha256": hashlib.sha256(code).hexdigest(),
             "source_ok": view("get_source", []).lower() == d["trueup"].lower(), "trueup_final_figure": h,
             "to_receiver": deal["to_receiver"], "expected_to_receiver": str(want_r), "to_payer": deal["to_payer"],
             "payout_ok": h is not None and int(deal["to_receiver"]) == want_r and int(deal["to_payer"]) == cap - want_r and deal["done"],
             "totals": tot, "balance": str(bal), "balance_zero": bal == 0 and tot["adds_up"] and int(tot["withdrawn"]) == cap}
        ok &= r["code_identical"] and r["source_ok"] and r["payout_ok"] and r["balance_zero"]
        out["deployments"][k] = r
    out["all_ok"] = bool(ok)
    out["rows"] = rows
    dst = path.with_name(path.stem + "-check.json")
    dst.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
