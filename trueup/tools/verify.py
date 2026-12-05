#!/usr/bin/env python3
"""Check a Studio live-run record of TrueUp against the chain, after every
transaction has finalized, and write the result as <record>-check.json.

    python3 tools/verify.py examples/live-studio-<tag>.json

1. Every recorded transaction is read again from the chain: status and
   execution result must match the record (an accepted one may have finalized
   since). Validator votes are copied in.
2. The deployed code is contracts/trueup.py byte for byte, and the stored
   terms digest is the sha256 of the canonical terms.
3. The run engine, recomputed here independently from the decided vintages:
   each honoured figure is the raw figure clamped into the range before it;
   each range after is [h - band, h + band] inside the range before; each
   record's parent is the hash of the decision before it; every decision is
   marked; the final record (if any) settles on the last honoured figure.
4. The money, recomputed here: every position's credits equal its floors at
   the final range (both margins add up exactly); claims recorded during the
   run never decreased; the contract's balance equals locked + credited and
   paid_in equals locked + credited + withdrawn.
5. The script's expectations (flags, outcomes) are met.
"""
import base64
import hashlib
import json
import sys
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = Path(__file__).resolve().parents[1]
GENESIS = "0" * 64
DECISION_FIELDS = ("k", "rank", "label", "figure", "date", "h", "excess", "before", "after", "parent", "pending", "at")
FINAL_FIELDS = ("kind", "h", "parent", "at")
EXPECT = {
    "a": {"honoured": ["23", "29", "28"], "final_range": ["28", "28"], "flags": {1: ["SILENT_CHANGE"]}, "final_record": None},
    "b": {"honoured": ["19", "24"], "final_range": ["24", "24"], "flags": {1: ["OUT_OF_BAND"]}, "final_record": "SILENCE"},
}


def h(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def floors(p, rng):
    if rng is None:
        return 0, 0
    def v(x):
        return clamp(int(p["tick"]) * (x - int(p["strike"])), -int(p["m_up"]), int(p["m_down"]))
    return int(p["m_up"]) + v(rng[0]), int(p["m_down"]) - v(rng[1])


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    tag = rec["tag"].rstrip("0123456789") if rec["tag"][-1].isdigit() else rec["tag"]
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    addr = rec["contract"]["address"]
    view = lambda fn, a: c.read_contract(address=addr, function_name=fn, args=a)  # noqa: E731
    ok, rows, notes = True, [], []

    # 1. transactions
    votes_for = votes_against = 0
    for s in rec["steps"]:
        if not s.get("tx"):
            continue
        t = rpc("eth_getTransactionByHash", [s["tx"]])
        lr = ((t.get("consensus_data") or {}).get("leader_receipt") or [{}])
        lr = lr[0] if isinstance(lr, list) and lr else (lr or {})
        st = t.get("status_name") or t.get("status")
        match = lr.get("execution_result") == s.get("execution") and (st == s.get("status") or (s.get("status") == "ACCEPTED" and st == "FINALIZED"))
        votes = (t.get("consensus_data") or {}).get("votes") or {}
        for v in votes.values():
            if str(v).lower() in ("agree", "1"):
                votes_for += 1
            elif str(v).lower() in ("disagree", "2"):
                votes_against += 1
        ok &= match
        rows.append({"case": s["case"], "fn": s["fn"], "tx": s["tx"], "status": st, "recorded_status": s.get("status"),
                     "execution": lr.get("execution_result"), "votes": votes, "match": match})
    out = {"record": path.name, "contract": addr, "transactions": len(rows), "transactions_match": all(r["match"] for r in rows),
           "votes_for": votes_for, "votes_against": votes_against}

    # 2. code and terms
    code = base64.b64decode(rpc("gen_getContractCode", [addr]))
    src = (ROOT / "contracts" / "trueup.py").read_bytes()
    out["code"] = {"deployed_sha256": hashlib.sha256(code).hexdigest(), "repo_sha256": hashlib.sha256(src).hexdigest(), "identical": code == src}
    ok &= out["code"]["identical"]
    g = view("get_terms", [])
    canon = json.dumps(g["terms"], sort_keys=True, separators=(",", ":"))
    out["terms_digest_ok"] = hashlib.sha256(canon.encode()).hexdigest() == g["digest"]
    ok &= out["terms_digest_ok"]

    # 3. the run engine, recomputed
    t = g["terms"]
    runs = view("get_runs", [])
    prev, rng, chain_ok, honoured = GENESIS, None, True, []
    for k, r in enumerate(runs):
        d = r["decision"]
        if d is None:
            continue
        band = t["runs"][k]["band"]
        f = int(d["figure"])
        hh = f if rng is None else clamp(f, rng[0], rng[1])
        if band is None:
            after = rng
        else:
            lo, hi = hh - band, hh + band
            after = (lo, hi) if rng is None else (max(lo, rng[0]), min(hi, rng[1]))
        good = (int(d["h"]) == hh and int(d["excess"]) == f - hh and d["parent"] == prev and d.get("marked") is True
                and (d["before"] == (None if rng is None else [str(rng[0]), str(rng[1])]))
                and d["after"] == (None if after is None else [str(after[0]), str(after[1])])
                and d["hash"] == h({x: d[x] for x in DECISION_FIELDS}) and r["pending_marked"] is True)
        chain_ok &= good
        notes.append({"run": k, "raw": d["figure"], "honoured": d["h"], "range_after": d["after"], "parent_ok": d["parent"] == prev, "ok": good})
        prev, rng = d["hash"], after
        honoured.append(d["h"])
    fr = view("get_final", [])
    if fr:
        good = fr["parent"] == prev and fr.get("marked") is True and fr["hash"] == h({x: fr[x] for x in FINAL_FIELDS})
        if fr["kind"] == "SILENCE":
            good &= fr["h"] == honoured[-1]
            rng = (int(fr["h"]), int(fr["h"]))
        chain_ok &= good
        notes.append({"final": fr["kind"], "h": fr["h"], "ok": good})
    out["runs"] = notes
    out["chain_ok"] = chain_ok
    ok &= chain_ok
    hr = view("honoured_range", [])
    out["honoured_range"] = hr
    ok &= hr["final"] is True and [hr["lo"], hr["hi"]] == [str(rng[0]), str(rng[1])]

    # 4. money
    pos = []
    for pid in rec["positions"]:
        p = view("get_position", [int(pid)])
        fu, fd = floors(p, rng)
        good = int(p["cred_up"]) == fu and int(p["cred_down"]) == fd and fu + fd == int(p["m_up"]) + int(p["m_down"])
        seen_u = seen_d = 0
        for s in rec["steps"]:
            res = s.get("result")
            if s.get("fn") == "claim" and isinstance(res, dict) and res.get("id") == int(pid):
                good &= int(res["cred_up"]) >= seen_u and int(res["cred_down"]) >= seen_d
                seen_u, seen_d = int(res["cred_up"]), int(res["cred_down"])
        pos.append({"id": pid, "what": rec["positions"][pid], "cred_up": p["cred_up"], "cred_down": p["cred_down"],
                    "expected": [str(fu), str(fd)], "ok": good})
        ok &= good
    out["positions"] = pos
    totals = view("totals", [])
    bal = int(rpc("eth_getBalance", [addr, "latest"]), 16)
    out.update(totals=totals, balance=str(bal), balance_reconciles=bal == int(totals["locked"]) + int(totals["credited"]))
    ok &= out["balance_reconciles"] and totals["adds_up"] is True

    # 5. the script's expectations
    exp = EXPECT.get(tag)
    if exp:
        flags = {k: [f["kind"] for f in view("get_flags", [k])] for k in range(len(runs))}
        good = honoured == exp["honoured"] and [hr["lo"], hr["hi"]] == exp["final_range"]
        for k, kinds in exp["flags"].items():
            good &= all(x in flags[k] for x in kinds)
        good &= (fr.get("kind") if fr else None) == exp["final_record"]
        out["expectations"] = {"honoured": honoured, "flags": flags, "ok": good}
        ok &= good
    out["all_ok"] = ok
    out["rows"] = rows
    path.with_name(path.stem + "-check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
