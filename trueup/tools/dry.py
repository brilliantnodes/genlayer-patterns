#!/usr/bin/env python3
"""Dry run before the recorded runs: deploy against the dry copy of page a or b
and send single readings, to see how Studio's validators and models treat the
real page (the planted note, the banner, the footer).

    python3 tools/dry.py <a|b> <E0_unix>
"""
import json
import sys
import time
from pathlib import Path

TAG, E0 = sys.argv[1], int(sys.argv[2])
sys.argv = ["live.py", TAG, str(E0)]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import live  # noqa: E402

live.REC_PATH = live.ROOT / "examples" / f"dry-studio-{TAG}.json"
live.REC["tag"] = "dry-" + TAG
_orig = live.terms


def terms():
    t = _orig()
    t["url"] = t["url"].replace("/trueup/", "/trueup/dry/")
    return t


live.terms = terms
live.make_accounts()
tx, addr = live.deploy("alice", live.ROOT / "contracts" / "trueup.py", [json.dumps(terms())])
live.REC["contract"] = {"address": addr, "deploy_tx": tx, "terms": terms()}
live.log(f"deployed {addr}")
live.save()
plan = {"a": [1, 5], "b": [1, 9]}[TAG]
for m in plan:
    live.until(E0 + m * 60)
    tx, r = live.step(f"dry read at minute {m}", "carol", addr, "read", [0], simulate=True)
    live.log(json.dumps({"status": r.get("status"), "execution": r.get("execution"), "result": r.get("result"), "votes": r.get("votes")},
                        default=str)[:900])
live.save()
