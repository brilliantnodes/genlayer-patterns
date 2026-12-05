#!/usr/bin/env python3
"""Run StepUpExample live on GenLayer Studio against the two recorded TrueUp
runs, and record every transaction.

    python3 tools/live_consumer.py

For each finished TrueUp run (a: final 2.8; b: final 2.4 after close_final) one
consumer is deployed pointing at that run's address. Alice escrows a 2 GEN cap
for Bob (0.1 GEN per 0.1 point above the strike: 2.5 on run a, 2.0 on run b);
Carol calls release, which reads TrueUp's honoured_range() and pays from it;
release is called a second time (nothing more moves); Bob and Alice withdraw.
The consumer reads no page and calls no model.

Three throwaway Studio accounts funded from Studio's faucet; keys kept in
LIVE_KEY_DIR (default /home/claude/ic-keys-trueup), never printed. Only test GEN moves.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.argv = [sys.argv[0], "consumer", "0"]  # live.py reads a tag and E0; only its helpers are used here
import live  # noqa: E402

G = 10**18
SOURCES = {
    "a": {"trueup": "0x80210A752B24c301DCCCFB7968916aF73eeBFEDe", "strike": 25},
    "b": {"trueup": "0xa4cE853C9196C64490C0D6440b1eeae8d8e42E71", "strike": 20},
}
CAP, TICK = 2 * G, G // 10

live.REC_PATH = ROOT / "examples" / "live-studio-consumer.json"
live.REC.clear()
live.REC.update({"net": "studio", "tag": "consumer", "contract": {}, "accounts": {}, "steps": [], "deployments": {}})
REC = live.REC


def main():
    live.make_accounts()
    code = ROOT / "examples" / "consumer" / "step_up_example.py"
    for tag, src in SOURCES.items():
        hr = live.view(src["trueup"], "honoured_range", [])
        live.log(f"run {tag}: TrueUp {src['trueup']} honoured_range {json.dumps(hr)}")
        tx, addr = live.deploy("alice", code, [src["trueup"]])
        live.log(f"run {tag}: StepUpExample deployed at {addr} (tx {tx})")
        REC["deployments"][tag] = {"address": addr, "tx": tx, "trueup": src["trueup"], "strike": src["strike"], "cap": str(CAP), "tick": str(TICK),
                                   "honoured_range_before": hr}
        live.save()
        live.step(f"{tag}-create", "alice", addr, "create", [REC["accounts"]["bob"], src["strike"], TICK], value=CAP)
        live.step(f"{tag}-release", "carol", addr, "release", [1])
        live.step(f"{tag}-release-again", "carol", addr, "release", [1])
        deal = live.view(addr, "get_deal", [1])
        REC["deployments"][tag]["deal"] = deal
        live.log(f"run {tag}: deal {json.dumps(deal)}")
        for who in ("bob", "alice"):
            if int(live.view(addr, "get_claimable", [REC["accounts"][who]])) > 0:
                live.step(f"{tag}-withdraw-{who}", who, addr, "withdraw", [0])
        t = live.view(addr, "totals", [])
        REC["deployments"][tag]["totals"] = t
        REC["deployments"][tag]["balance"] = str(live.balance(addr))
        live.log(f"run {tag}: totals {json.dumps(t)} balance {REC['deployments'][tag]['balance']}")
        live.save()
    live.log("done")


if __name__ == "__main__":
    main()
