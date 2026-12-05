"""Shared fixtures and helpers for the TrueUp direct-mode tests.

Every publisher, series, page and figure here is fictional (the Valdoria
Statistics Office). Only test GEN moves. Pages and the model are mocked.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone

import pytest

CONTRACT = os.environ.get("TU_CONTRACT", "contracts/trueup.py")  # mutation runs point elsewhere
PROMPT = r"(?s).*statistics publisher.*"
G = 10**18
URL = "https://stats.valdoria.example/releases/qog.html"
PUBLISHER = "Valdoria Statistics Office"
TEMPLATE = "VSO-QOG output growth, {period}: {num}% ({label}, released {date})"
PERIOD = "Q3 2026"
LABELS = [{"text": "advance estimate", "rank": 1}, {"text": "second estimate", "rank": 2}, {"text": "third estimate", "rank": 3},
          {"text": "revised estimate", "rank": 4}, {"text": "final estimate", "rank": 5}]
FMT = {"decimal_separator": ".", "thousands_separator": ",", "decimals": 1, "plus_sign": False}


def ts(s: str) -> int:
    return int(datetime.fromisoformat(s + ":00+00:00").timestamp())


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def hm(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


T0 = ts("2026-12-07 09:00")  # cut-off and run 0 opens
M = 60
# run k: [open, close), band (tenths of a point)
RUNS = [(T0, T0 + 30 * M, 6), (T0 + 40 * M, T0 + 70 * M, 3), (T0 + 80 * M, T0 + 110 * M, 0)]
GAP = 3
MIN_MARGIN = G


def terms(**over) -> dict:
    t = {"publisher": PUBLISHER, "url": URL, "template": TEMPLATE, "date_template": "", "period": PERIOD,
         "number_format": dict(FMT), "labels": [dict(x) for x in LABELS],
         "runs": [{"open": hm(o), "close": hm(c), "band": b} for o, c, b in RUNS],
         "cutoff": hm(T0), "gap_minutes": GAP, "min_margin": MIN_MARGIN}
    t.update(over)
    return t


def line(fig: str, label: str = "advance estimate", date: str = "30 November 2026", period: str = PERIOD) -> str:
    return f"VSO-QOG output growth, {period}: {fig}% ({label}, released {date})"


def page(*lines_, extra: str = "", head: str = PUBLISHER) -> str:
    body = "\n".join(lines_)
    return f"""{head}
Quarterly output growth
Series VSO-QOG, seasonally adjusted, quarter on quarter
{body}
{extra}
Contact: press office
"""


def answer(status="CURRENT", figure="2.3", label="advance estimate", released="30 November 2026", wrap=True, raw=None) -> str:
    if raw is not None:
        return raw
    s = json.dumps({"status": status, "figure": figure, "label": label, "released": released})
    return "```json\n" + s + "\n```" if wrap else s


def to_hex(addr) -> str:
    return addr.as_hex.lower() if hasattr(addr, "as_hex") else "0x" + bytes(addr).hex()


class Hooks:
    """Collects what the contract posts: messages to itself (finality marks)
    and transfers (withdrawals)."""

    def __init__(self):
        self.msgs, self.sent = [], []

    def __call__(self, vm, req):
        if not isinstance(req, dict):
            return None
        for k in ("PostMessage", "EmitInternalMessage"):  # GenVM v0.2, v0.6
            if k in req:
                self.msgs.append(req[k])
                return {"ok": None}
        for k in ("EmitExternalMessage", "EthSend"):
            if k in req:
                d = req[k]
                self.sent.append((d["address"].as_hex.lower(), int(d["value"])))
                return {"ok": None}
        return None


class Env:
    pass


def make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, t=None, at=None):
    direct_vm.warp(iso(at if at is not None else T0 - 3600))
    direct_vm.sender = direct_alice
    c = direct_deploy(CONTRACT, json.dumps(t if t is not None else terms()))
    hooks = Hooks()
    direct_vm._gl_call_hook = hooks
    e = Env()
    e.vm, e.c, e.hooks, e.deploy = direct_vm, c, hooks, direct_deploy
    e.alice, e.bob, e.charlie, e.dave = direct_alice, direct_bob, direct_charlie, direct_owner
    e.hex = {"alice": to_hex(direct_alice), "bob": to_hex(direct_bob), "charlie": to_hex(direct_charlie), "dave": to_hex(direct_owner)}
    e.who = {"alice": direct_alice, "bob": direct_bob, "charlie": direct_charlie, "dave": direct_owner}
    e.paid_in = 0
    return e


@pytest.fixture
def env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner):
    return make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner)


@pytest.fixture
def mod(env):
    for m in list(sys.modules.values()):
        if getattr(m, "TrueUp", None) is not None and hasattr(m, "_floors"):
            return m
    raise RuntimeError("contract module not found")


def pay(e, who, fn, *args, value=0, at=None):
    if at is not None:
        e.vm.warp(iso(at))
    e.vm.sender = e.who[who]
    e.vm.value = value
    out = getattr(e.c, fn)(*args)
    e.vm.value = 0
    e.paid_in += value
    return out


def call(e, fn, *args, at=None, who="charlie"):
    if at is not None:
        e.vm.warp(iso(at))
    e.vm.sender = e.who[who]
    e.vm.value = 0
    return getattr(e.c, fn)(*args)


def read(e, k, pg, llm=None, at=None, who="charlie"):
    e.vm.clear_mocks()
    if at is not None:
        e.vm.warp(iso(at))
    e.vm.sender = e.who[who]
    e.vm.value = 0
    if pg is not None:
        e.vm.mock_web(re.escape(URL) + "$", {"status": 200, "body": pg})
    e.vm.mock_llm(PROMPT, llm if llm is not None else answer())
    return e.c.read(k)


def deliver(e, at=None, only=None):
    """Run the posted on='finalized' messages as the network does once each
    posting transaction is finalized: sent by the contract to itself."""
    msgs, e.hooks.msgs[:] = list(e.hooks.msgs), []
    out, keep = [], []
    for m in msgs:
        assert m["on"] == "finalized" and int(m["value"]) == 0, m
        cd = m["calldata"]
        name = cd["method"] if "method" in cd else cd[""]
        args = cd.get("args", [])
        if only is not None and not only(name, args):
            keep.append(m)
            continue
        if at is not None:
            e.vm.warp(iso(at))
        e.vm.sender = e.vm._contract_address
        out.append((name, args, getattr(e.c, name)(*args)))
    e.hooks.msgs.extend(keep)
    return out


def balanced(e):
    t = e.c.totals()
    sent = sum(v for _a, v in e.hooks.sent)
    assert int(t["paid_in"]) == e.paid_in
    assert int(t["locked"]) + int(t["credited"]) + sent == e.paid_in
    assert int(t["withdrawn"]) == sent and t["adds_up"] is True
    return t


def open_position(e, side="UP", strike=25, tick=G // 2, m_up=10 * G, m_down=10 * G, maker="alice", taker="bob", named="", at=None):
    at = at if at is not None else T0 - 1800
    own = m_up if side == "UP" else m_down
    r = pay(e, maker, "offer", side, strike, tick, m_up, m_down, named, value=own, at=at)
    assert r["ok"], r
    other = m_down if side == "UP" else m_up
    r2 = pay(e, taker, "take", r["id"], value=other, at=at + 60)
    assert r2["ok"], r2
    return r["id"]


def decide(e, k, pg, llm=None, start=None):
    """Read run k twice, GAP minutes apart, and deliver the marks."""
    o = RUNS[k][0] if start is None else start
    r1 = read(e, k, pg, llm, at=o + 60)
    assert r1["outcome"] == "PENDING", r1
    r2 = read(e, k, pg, llm, at=o + 60 + GAP * 60)
    assert r2["outcome"] == "DECIDED", r2
    deliver(e)
    return r2


def claim(e, pid, at=None):
    return call(e, "claim", pid, at=at)
