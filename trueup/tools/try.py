#!/usr/bin/env python3
"""Print the constructor argument for a fresh TrueUp walk-through on Studio.

    python3 tools/try.py [minutes_from_now]      # default 15

Deploy contracts/trueup.py on https://studio.genlayer.com with the printed
terms_json, then follow the timeline it prints. The try page
https://privatecredit.brilliantnodes.com/trueup/try/qog.html?t0=<t0> shows each
stage at a fixed minute after t0 (stage 0 from t0: 2.3 advance estimate; minute
28: a silent change to 2.4; minute 39: 2.9 second estimate; minute 58: 2.8
revised estimate). The whole walk-through takes about 80 minutes.
"""
import json
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import make_pages  # noqa: E402

lead = int(sys.argv[1]) if len(sys.argv) > 1 else 15
t0 = (int(time.time()) // 60 + lead) * 60


def hm(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M")


runs = [{"open": hm(t0 + o * 60), "close": hm(t0 + c * 60), "band": b} for (o, c), b in zip(make_pages.SCHED["runs"], (6, 3, 0))]
terms = {"publisher": make_pages.PUBLISHER, "url": f"{make_pages.SITE}/try/qog.html?t0={t0}", "template": make_pages.TEMPLATE,
         "date_template": "", "period": make_pages.PERIOD, "number_format": make_pages.FMT, "labels": make_pages.LABELS,
         "runs": runs, "cutoff": hm(t0), "gap_minutes": make_pages.SCHED["gap"], "min_margin": 10**17}
print("terms_json:")
print(json.dumps(terms))
print()
print(f"t0 = {hm(t0)} UTC. Deploy within 5 minutes: the cut-off (t0) must be at least 10 minutes after the deploy.")
for line in [
    "Before t0: offer('UP', 25, 500000000000000000, 10000000000000000000, 10000000000000000000, '') with value 10 GEN (10000000000000000000 wei); take(1) from a second account with 10 GEN.",
    f"{hm(t0 + 60)} and {hm(t0 + 300)}: read(0) twice (3 minutes apart): run 0 decides 2.3; range [1.7, 2.9].",
    "After the marks arrive (honoured_range shows last_counted_run 0): claim(1): UP 6 GEN, DOWN 8 GEN credited.",
    f"{hm(t0 + 31 * 60)}: read(1): a silent change (2.4 under the same label and date): flagged, nothing moves.",
    f"{hm(t0 + 40 * 60)} and {hm(t0 + 44 * 60)}: read(1) twice: 2.9 second estimate decides; range [2.6, 2.9]; claim(1): UP 10.5.",
    f"{hm(t0 + 61 * 60)} and {hm(t0 + 65 * 60)}: read(2) twice: 2.8 revised decides; final; claim(1): UP 11.5, DOWN 8.5.",
    "withdraw(0) from each account.",
]:
    print(" - " + line)
