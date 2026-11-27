"""Kept exactly as run, paths included (it does not read LIVE_KEY_DIR, unlike the other tools).

The side script used once in run c2 (see README, run c2): it sent the confirming
readings of the retracted and two-page covers with the run's own keys (never printed)
while Studio was stalled, so they were stamped inside their windows. Kept as run."""
import json, sys, time
from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet
rec = json.load(open("/home/claude/gp-coupon/coupon-cover/examples/live-studio-c2.json"))
keys = json.load(open("/home/claude/ic-keys-coupon/studio-live-studio-c2.json"))
A = rec["contract"]["address"]
out = {}
for case, role in (("retracted", "seller"), ("two-page", "buyer")):
    a = create_account(keys[role]); c = create_client(chain=studionet, account=a)
    cid = rec["covers"][case]["id"]
    st = c.read_contract(address=A, function_name="get_cover", args=[cid])["state"]
    if st != "CONFIRMING":
        print(case, st); continue
    try:
        e = c.estimate_transaction_fees_for_write(address=A, function_name="read", account=a, args=[cid], value=0)
    except Exception as ex:
        print("simulated estimate failed", str(ex)[:100]); e = c.estimate_transaction_fees()
    f = {k: e[k] for k in ("distribution", "feeValue", "messageAllocations") if e.get(k) is not None}
    h = c.write_contract(address=A, function_name="read", args=[cid], value=0, fees=f)
    out[case] = {"tx": h, "from": a.address, "sent_utc": time.strftime("%H:%M:%S", time.gmtime())}
    print(case, h, out[case]["sent_utc"], flush=True)
json.dump(out, open("/tmp/ccscratch/side_confirm.json", "w"))
