#!/usr/bin/env python3
"""Release the collateral left in the stopped first attempt of run c1
(contract 0xfE37...CFdB: eleven offers, never bought). Anyone may settle an
unbought offer after buy-by (LAPSED); the collateral is credited to its seller
once the settle is finalized, and the seller then withdraws it.

    LIVE_KEY_DIR=/home/claude/ic-keys-coupon <venv with genlayer-py 0.19>/bin/python tools/settle_aborted.py

The seller's throwaway key is read from LIVE_KEY_DIR (never printed). The
transactions are added to examples/live-studio-c1-aborted.json under
"cleanup". Same fee handling as tools/live.py.
"""
import base64
import json
import os
import time
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.abi import calldata
from genlayer_py.chains import studionet
from genlayer_py.transactions.fees import MessageType, encode_external_message_fee_params

ROOT = Path(__file__).resolve().parents[1]
REC_PATH = ROOT / "examples" / "live-studio-c1-aborted.json"
KEY_FILE = Path(os.environ.get("LIVE_KEY_DIR", "/home/claude/ic-keys-coupon")) / "studio-live-studio-c1-aborted.json"


def wait(c, h, want=("ACCEPTED", "FINALIZED", "UNDETERMINED", "CANCELED", "LEADER_TIMEOUT", "VALIDATORS_TIMEOUT"), seconds=900):
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            t = c.provider.make_request(method="eth_getTransactionByHash", params=[h])["result"] or {}
            if (t.get("status_name") or t.get("status")) in want:
                return t
        except Exception:
            pass
        time.sleep(4)
    raise RuntimeError(f"no receipt for {h}")


def result(t):
    lr = (t.get("consensus_data") or {}).get("leader_receipt")
    lr = (lr[0] if isinstance(lr, list) and lr else lr) or {}
    res = lr.get("result")
    try:
        raw = base64.b64decode(res)
        res = calldata.decode(raw[1:]) if raw[:1] == b"\x00" else raw[1:].decode("utf-8", "replace")
    except Exception:
        pass
    return {"status": t.get("status_name") or t.get("status"), "execution": lr.get("execution_result"), "result": res}


def main():
    rec = json.loads(REC_PATH.read_text())
    addr = rec["contract"]["address"]
    a = create_account(json.loads(KEY_FILE.read_text())["seller"])
    assert a.address.lower() == rec["accounts"]["seller"].lower(), "the key file does not hold this record's seller"
    c = create_client(chain=studionet, account=a)
    out = rec.setdefault("cleanup", [])
    for cid in [str(i) for i in range(1, int(c.read_contract(address=addr, function_name="get_count", args=[])) + 1)]:
        st = c.read_contract(address=addr, function_name="get_cover", args=[cid])["state"]
        if st != "OFFERED":
            continue
        e = c.estimate_transaction_fees_for_write(address=addr, function_name="settle", account=a, args=[cid], value=0)
        h = c.write_contract(address=addr, function_name="settle", args=[cid], value=0, fees={k: e[k] for k in ("distribution", "feeValue", "messageAllocations") if e.get(k) is not None})
        out.append({"fn": "settle", "args": [cid], "tx": h, **{k: v for k, v in result(wait(c, h)).items()}})
        print(cid, out[-1]["status"], out[-1]["execution"], flush=True)
        REC_PATH.write_text(json.dumps(rec, indent=1, default=str))
    t0 = time.time()
    while time.time() - t0 < 1800 and int(c.read_contract(address=addr, function_name="totals", args=[])["pending"]) > 0:
        time.sleep(10)
    have = int(c.read_contract(address=addr, function_name="get_claimable", args=[a.address]))
    if have > 0:
        alloc = [{"messageType": MessageType.External, "onAcceptance": False, "recipient": a.address, "budget": 100000 * 10**9,
                  "feeParams": encode_external_message_fee_params({"gasLimit": 100000, "maxGasPrice": 10**9})}]
        e = c.estimate_transaction_fees({"messageAllocations": alloc})
        h = c.write_contract(address=addr, function_name="withdraw", args=[0], value=0,
                             fees={k: e[k] for k in ("distribution", "feeValue", "messageAllocations") if e.get(k) is not None})
        out.append({"fn": "withdraw", "args": [0], "tx": h, **result(wait(c, h))})
        print("withdraw", out[-1]["status"], out[-1]["result"], flush=True)
    rec["cleanup_totals"] = c.read_contract(address=addr, function_name="totals", args=[])
    REC_PATH.write_text(json.dumps(rec, indent=1, default=str))
    print(json.dumps(rec["cleanup_totals"]))


if __name__ == "__main__":
    main()
