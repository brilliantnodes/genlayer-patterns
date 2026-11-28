#!/usr/bin/env python3
"""Per-validator outcome of every reading in a CouponCover Bradbury record. Reads only.

    python tools/validator_votes_bradbury.py examples/live-bradbury-b1.json [--write]

For each `read` transaction it reads, from the chain (gl.mjs tx: lastRound) and from the explorer's API
(scan.bradbury.genlayer.com/api/v1/transactions/<hash>: enrichment_data.rounds, every round including
rotations), each validator's address, role (leader or not), vote and result hash. With --write the table is
stored in the record under "validator_votes" (after the run, never while it writes the record).

What the chain shows, and what it does not: each validator's vote is FINISHED_WITH_RETURN (its own reading
gave the leader's kind, ISIN and coupon date), NONDET_DISAGREE (it did not), TIMEOUT or NOT_VOTED. Neither the
chain nor the explorer stores a disagreeing validator's own reading or the reason it disagreed, so a page
that did not load, a copy refused by the contract's checks (no reading) and a different decided kind all
show as the same NONDET_DISAGREE. The table says so in each row instead of guessing.
"""
import json
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import verify_bradbury as vb  # noqa: E402

EXPLORER = "https://scan.bradbury.genlayer.com"


def explorer(h):
    for _ in range(3):
        try:
            with urllib.request.urlopen(f"{EXPLORER}/api/v1/transactions/{h}", timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception:
            time.sleep(5)
    return {}


def table(rec, chain):
    rows = []
    for s in rec["steps"]:
        if s["method"] != "read" or not s["tx"]:
            continue
        raw = chain.tx(s["tx"])
        lr = raw.get("lastRound") or {}
        names = lr.get("validatorVotesName") or [vb.VOTE.get(v, str(v)) for v in lr.get("validatorVotes") or []]
        vals = lr.get("roundValidators") or []
        leader = str(raw.get("lastLeader") or "").lower()
        ex = explorer(s["tx"])
        rounds = (ex.get("enrichment_data") or {}).get("rounds") or []
        validators = [{"address": a, "leader": a.lower() == leader, "vote": n, "result_hash": (lr.get("validatorResultHash") or [None] * len(vals))[i]}
                      for i, (a, n) in enumerate(zip(vals, names))]
        # agreeing: the same execution result as the transaction's (a refused call agrees on FINISHED_WITH_ERROR)
        for v in validators:
            v["class"] = ("agree" if v["vote"] == s["execution"] else "disagree (NONDET_DISAGREE)" if v["vote"] == "NONDET_DISAGREE"
                          else "timeout (did not finish)" if v["vote"] == "TIMEOUT" else "idle (did not vote)" if v["vote"] == "NOT_VOTED" else "other: " + v["vote"])
        disagree = [v for v in validators if v["class"] != "agree"]
        rows.append({"n": s["n"], "label": s["label"], "case": s["case"], "tx": s["tx"], "result": s["result"], "execution": s["execution"],
                     "leader_reading": s.get("reading"), "rounds_on_explorer": len(rounds), "explorer_rounds": rounds,
                     "validators": validators, "agreeing": len(validators) - len(disagree), "disagreeing": len(disagree),
                     "disagreement_reason": "none" if not disagree else "; ".join(sorted({
                         "NONDET_DISAGREE: its own reading did not give the leader's kind, ISIN and date; whether it was no reading (page not "
                         "loaded, copy refused) or a different decided kind is not recorded on chain or on the explorer"
                         if v["vote"] == "NONDET_DISAGREE" else "TIMEOUT: the validator did not finish in time (no result)" if v["vote"] == "TIMEOUT"
                         else v["class"] for v in disagree})),
                     "disagreeing_result_hashes": sorted({v["result_hash"] for v in disagree})})
    # a result hash shared by every disagreeing vote, across different covers and kinds, carries no information about them
    hashes = Counter(h for r in rows for h in r["disagreeing_result_hashes"])
    agreeing = {v["result_hash"] for r in rows for v in r["validators"] if v["class"] == "agree"}
    summary = {"readings": len(rows), "with_disagreement": sum(1 for r in rows if r["disagreeing"]),
               "votes": dict(Counter(v["vote"] for r in rows for v in r["validators"])),
               "classes": dict(Counter(v["class"] for r in rows for v in r["validators"])),
               "disagreeing_result_hashes": dict(hashes), "distinct_agreeing_result_hashes": len(agreeing),
               "any_validator_shown_with_a_different_decided_kind": "unknown: not recorded on chain"}
    return rows, summary


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    rows, summary = table(rec, vb.ReadOnly())
    print("| step | reading | tx | leader's kind | votes (leader first) | agree | disagreeing result hash |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        vs = sorted(r["validators"], key=lambda v: not v["leader"])
        votes = ", ".join(("L:" if v["leader"] else "") + v["class"].split(" ")[0] for v in vs)
        kind = (r["leader_reading"] or {}).get("kind", "-")
        print(f"| {r['n']} | {r['label']} | {r['tx']} | {kind} | {votes} | {r['agreeing']} of {len(r['validators'])} | {', '.join(h[:10] for h in r['disagreeing_result_hashes']) or '-'} |")
    print(json.dumps(summary, indent=1))
    if "--write" in sys.argv:
        rec["validator_votes"] = {"note": __doc__.split("What the chain shows, and what it does not: ", 1)[1].strip(), "summary": summary, "readings": rows}
        path.write_text(json.dumps(rec, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
