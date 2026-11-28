#!/usr/bin/env python3
"""Check a CouponCover Bradbury run record against the chain, after every transaction has finalized, and
write the result next to it as <record>-check.json. Reads only. New file; the Studio records use
tools/verify.py. Pattern of launch-claim-checker/tools/verify_v2_bradbury.py (its call-data decoder is
copied below, with credit).

    cd tools/bradbury3 && npm ci && cd ../..
    python tools/verify_bradbury.py examples/live-bradbury-b1.json

1. The record's build (bradbury/build/coupon_cover_packed.py) is what tools/port_bradbury.py --pack --phase3
   makes from contracts/coupon_cover.py at the record's source commit, and has the recorded sha256; unpacked,
   it is the plain Phase 3 build bradbury/build/coupon_cover.py.
2. The deployment transaction carries that build byte for byte, made the recorded contract, and is FINALIZED.
3. Every recorded transaction is FINALIZED and has the recorded consensus result, execution result, validator
   votes, creation time, sender and contract, and calls the recorded method with the recorded arguments
   (decoded from the call data on the chain).
4. Every withdrawal carries exactly one transfer, to its own sender, of the amount the record shows.
5. Every cover is in its recorded state, credited (finalized), with the payout due to the right party; the
   contract's reading log holds exactly the readings the record shows (kind, leader page codes, mode, time).
6. totals() reads 0 locked, 0 pending, 0 credited and the contract's balance is 0.

A throwaway key is made for the reads; nothing is signed or sent. Exit code 1 on any mismatch.
"""
import atexit
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "tools" / "bradbury3"
NOTHING_STORED = ("UNDETERMINED", "LEADER_TIMEOUT", "VALIDATORS_TIMEOUT", "CANCELED")
VOTE = {0: "NOT_VOTED", 1: "FINISHED_WITH_RETURN", 2: "FINISHED_WITH_ERROR", 3: "TIMEOUT", 4: "NONDET_DISAGREE", 5: "DETERMINISTIC_VIOLATION"}
WANT = {"normal": ("TRIGGERED", "buyer"), "retracted": ("NOT_CONFIRMED", "seller"), "whether-condition": ("EXPIRED", "seller"), "cancelled": ("WITHDRAWN", "seller")}


class ReadOnly:
    """gl.mjs with a throwaway key (only to open the client)."""

    def __init__(self):
        fd, self.key = tempfile.mkstemp(suffix=".key")
        os.write(fd, ("0x" + secrets.token_hex(32)).encode())
        os.close(fd)
        atexit.register(os.remove, self.key)

    def node(self, *a):
        env = {**os.environ, "BRADBURY_KEY_FILE": self.key, "NODE_USE_ENV_PROXY": "1", "NODE_NO_WARNINGS": "1"}
        for _ in range(3):
            p = subprocess.run(["node", "gl.mjs", *a], cwd=JS, capture_output=True, text=True, timeout=300, env=env)
            lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
            if lines:
                d = json.loads(lines[-1])
                if d.get("ok"):
                    return d
        raise RuntimeError(f"{a[0]} failed: {p.stdout[-300:]} {p.stderr[-300:]}")

    def tx(self, h):
        return self.node("tx", h)["raw"]

    def view(self, addr, fn, args):
        return self.node("read", addr, fn, json.dumps(args))["result"]

    def balance(self, addr):
        return int(self.node("balance", addr)["result"])


# ---- call data (copied from launch-claim-checker/tools/verify_v2_bradbury.py)


def _rlp_first(data: bytes) -> bytes:
    """The first item of an RLP list (Bradbury wraps the call data as [call data, leader-only flag])."""
    def item(i):
        b = data[i]
        if b < 0x80:
            return i, 1
        if b < 0xB8:
            return i + 1, b - 0x80
        if b < 0xC0:
            n = b - 0xB7
            return i + 1 + n, int.from_bytes(data[i + 1: i + 1 + n], "big")
        if b < 0xF8:
            return i + 1, b - 0xC0
        n = b - 0xF7
        return i + 1 + n, int.from_bytes(data[i + 1: i + 1 + n], "big")

    start, _length = item(0)
    at, n = item(start)
    return data[at: at + n]


def _call(data: bytes):
    """Decode GenLayer call data (LEB128 numbers; the low three bits are the type). Returns (method, args)."""
    pos = 0

    def num():
        nonlocal pos
        out = shift = 0
        while True:
            b = data[pos]
            pos += 1
            out |= (b & 0x7F) << shift
            shift += 7
            if b < 0x80:
                return out

    def take(n):
        nonlocal pos
        pos += n
        return data[pos - n: pos]

    def value():
        v = num()
        kind, n = v & 7, v >> 3
        if kind == 0:
            return {0: None, 1: False, 2: True}[n] if n < 3 else "0x" + take(20).hex()
        if kind == 1:
            return n
        if kind == 2:
            return -n - 1
        if kind == 3:
            return take(n)
        if kind == 4:
            return take(n).decode("utf-8")
        if kind == 5:
            return [value() for _ in range(n)]
        if kind == 6:
            return {take(num()).decode("utf-8"): value() for _ in range(n)}
        raise ValueError("unknown call data type")

    d = value()
    return d.get("method", d.get("")), d.get("args", [])


def decoded_call(raw):
    if raw.get("txCalldata"):
        try:
            return _call(_rlp_first(bytes.fromhex(str(raw["txCalldata"])[2:])))
        except Exception:
            return (None, None)
    if "method" in raw:  # the dry run's fake chain records the call itself
        return raw["method"], raw["args"]
    return (None, None)


def _int(v):
    return int(str(v), 0) if isinstance(v, str) else int(v or 0)


def build_checks(rec, bad):
    build = (ROOT / rec["build"]).read_bytes()
    if hashlib.sha256(build).hexdigest() != rec["build_sha256"]:
        bad.append("the build does not have the sha256 recorded for the run")
    rev = rec.get("source_commit")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "coupon_cover.py"
        if rev:
            src.write_bytes(subprocess.run(["git", "show", f"{rev}:coupon-cover/contracts/coupon_cover.py"], cwd=ROOT, capture_output=True, check=True).stdout)
        else:
            src.write_bytes((ROOT / rec["source"]).read_bytes())
        if hashlib.sha256(src.read_bytes()).hexdigest() != rec["source_sha256"]:
            bad.append(f"contracts/coupon_cover.py at {rev} does not have the recorded sha256")
        out = Path(tmp) / "build.py"
        subprocess.run([sys.executable, str(ROOT / "tools" / "port_bradbury.py"), str(src), str(out), "--pack", "--phase3"], check=True, capture_output=True)
        if out.read_bytes() != build:
            bad.append(f"{rec['build']} is not what port_bradbury.py --pack --phase3 makes from the source at {rev}")
    blob = re.search(r"b85decode\('([^']*)'\)", build.decode()).group(1)
    unpacked = build.decode().split("\n", 1)[0] + "\n" + zlib.decompress(base64.b85decode(blob)).decode()
    plain = (ROOT / "bradbury" / "build" / "coupon_cover.py").read_text()
    if unpacked != plain:
        bad.append("the packed build, unpacked, is not bradbury/build/coupon_cover.py")
    return {"build_sha256": hashlib.sha256(build).hexdigest(), "build_bytes": len(build), "source_sha256": rec["source_sha256"], "source_commit": rev,
            "unpacked_equals_plain_build": unpacked == plain, "plain_build_sha256": hashlib.sha256(plain.encode()).hexdigest()}


def verify(rec, chain, root_checks=True):
    bad, rows = [], []
    addr = rec["contract"]["address"]
    acc = {r: a.lower() for r, a in rec["accounts"].items()}
    code = build_checks(rec, bad) if root_checks else {}

    raw = chain.tx(rec["contract"]["deploy_tx"])
    dec = raw.get("txDataDecoded") or {}
    deployed = (dec.get("code") or "").encode()
    build = (ROOT / rec["build"]).read_bytes()
    dep = {"label": "deploy", "tx": rec["contract"]["deploy_tx"], "status": str(raw.get("statusName")), "execution": raw.get("txExecutionResultName"),
           "deployed_code_sha256": hashlib.sha256(deployed).hexdigest(), "deployed_code_equals_build": deployed == build,
           "contract": dec.get("contractAddress") or raw.get("recipient")}
    dep["match"] = dep["status"] == "FINALIZED" and dep["execution"] == "FINISHED_WITH_RETURN" and deployed == build and str(dep["contract"]).lower() == addr.lower()
    if not dep["match"]:
        bad.append(f"deploy: {dep}")
    rows.append(dep)

    withdrawn = rec.get("withdrawn", {})
    for s in rec["steps"]:
        if s["method"] == "deploy" or not s["tx"]:
            if not s["tx"]:
                bad.append(f"step {s['n']} ({s['label']}): never reached the chain")
            continue
        raw = chain.tx(s["tx"])
        st = str(raw.get("statusName", ""))
        result = st if st in NOTHING_STORED else raw.get("resultName")
        votes = [VOTE.get(v, str(v)) for v in (raw.get("lastRound") or {}).get("validatorVotes") or []]
        call = decoded_call(raw)
        row = {"n": s["n"], "label": s["label"], "tx": s["tx"], "status": st, "result": result, "execution": raw.get("txExecutionResultName"), "votes": votes,
               "call_matches": call == (s["method"], s["args"])}
        problems = []
        if st != "FINALIZED" and st not in NOTHING_STORED:
            problems.append(f"status {st}, not FINALIZED")
        same = result == s["result"] or (s["result"] == "UNDETERMINED" and result in ("UNDETERMINED", "MAJORITY_DISAGREE", "NO_MAJORITY"))
        if not same or raw.get("txExecutionResultName") != s["execution"]:
            problems.append(f"chain {result}/{raw.get('txExecutionResultName')}, record {s['result']}/{s['execution']}")
        if votes != s["validators"]["votes"]:
            problems.append(f"votes {votes}, recorded {s['validators']['votes']}")
        if str(raw.get("createdTimestamp")) != str(s["created"]):
            problems.append(f"created {raw.get('createdTimestamp')}, recorded {s['created']}")
        if str(raw.get("sender", "")).lower() != s["from"].lower():
            problems.append(f"sender {raw.get('sender')}, recorded {s['from']}")
        if str(raw.get("recipient", "")).lower() != addr.lower():
            problems.append(f"sent to {raw.get('recipient')}, not the contract")
        if call != (s["method"], s["args"]):
            problems.append(f"the chain has {call}, the record {s['method']}{s['args']}")
        if not s["as_expected"]:
            # a step that did not go as planned stands only as a spare: the record shows the same call sent again
            later = [x for x in rec["steps"] if x["n"] > s["n"] and x["method"] == s["method"] and x["args"] == s["args"] and x["as_expected"]]
            if later and s["method"] == "read":
                row["note"] = f"decided nothing ({s['result']}/{s['execution']}); sent again as step {later[0]['n']}"
            else:
                problems.append("the record itself says not as expected")
        if s["method"] == "withdraw" and s["execution"] == "FINISHED_WITH_RETURN":
            msgs = [m for m in raw.get("messages") or [] if _int(m.get("value")) > 0 or m.get("messageType") in (0, "External")]
            row["transfers"] = [{"to": str(m.get("recipient")).lower(), "wei": str(_int(m.get("value")))} for m in msgs]
            if row["transfers"] != [{"to": s["from"].lower(), "wei": withdrawn.get(s["who"])}]:
                problems.append(f"withdrawal transfers {row['transfers']}, want one of {withdrawn.get(s['who'])} to {s['from']}")
        row["match"] = not problems
        if problems:
            bad.append(f"step {s['n']} ({s['label']}): " + "; ".join(problems))
        rows.append(row)

    covers = {}
    for case, c in rec["covers"].items():
        cv = chain.view(addr, "get_cover", [c["id"]])
        state, who = WANT[case]
        rd = [s["reading"] for s in rec["steps"] if s["method"] == "read" and s.get("reading") and s["args"] == [c["id"]]]
        log = [{k: a[k] for k in ("kind", "leader_pages", "mode", "at")} for a in cv["attempts"]]
        got = {"state": cv["state"], "finalized": cv["finalized"], "due_to": (cv["due"] or {}).get("to"), "due_wei": (cv["due"] or {}).get("amount"),
               "readings_on_chain": log}
        ok = (cv["state"] == state and cv["finalized"] is True and got["due_to"] == acc[who] and got["due_wei"] == c["payout_wei"]
              and log == rd and int(cv["attempt_count"]) == len(rd) and cv["digest"] == c["digest"])
        covers[case] = {**got, "want": {"state": state, "due_to": who, "due_wei": c["payout_wei"]}, "readings_in_record": rd, "match": ok}
        if not ok:
            bad.append(f"cover {case}: {got}, want {state} credited to the {who}, readings {rd}")

    t = chain.view(addr, "totals", [])
    bal = chain.balance(addr)
    money = {"totals": t, "balance": str(bal), "zero": [t["locked"], t["pending"], t["credited"], str(bal)] == ["0", "0", "0", "0"],
             "reconciles": bal == int(t["locked"]) + int(t["pending"]) + int(t["credited"])}
    if not money["zero"]:
        bad.append(f"totals {t} and balance {bal}: not all 0")
    out = {"record": rec.get("_name", ""), "net": rec["net"], "contract": addr, "code": {**code, **{k: dep[k] for k in ("deployed_code_sha256", "deployed_code_equals_build")}},
           "transactions": len(rows), "all_finalized_and_match": not bad, "mismatches": bad, "covers": covers, "money": money, "rows": rows}
    return out


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    rec["_name"] = path.name
    out = verify(rec, ReadOnly())
    check = path.with_name(path.stem + "-check.json")
    check.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "covers")}, indent=1, default=str))
    for case, c in out["covers"].items():
        print(f"  {case}: {c['state']} credited={c['finalized']} {c['due_wei']} wei to {c['due_to']}; readings {[r['kind'] for r in c['readings_on_chain']]} {'ok' if c['match'] else 'MISMATCH'}")
    return 1 if out["mismatches"] else 0


if __name__ == "__main__":
    sys.exit(main())
