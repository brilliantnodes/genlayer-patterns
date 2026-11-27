"""Shared fixtures and builders for CouponCover's direct-mode tests.

Every company, bond, ISIN, trustee and page here is fictional: Calderbrook
Energy plc, its 6.25% Notes due 2029 (ISIN QZCALDRB2906; QZ is a
user-assigned country code, so no real ISIN starts with it), Harrowgate
Trustee Services Ltd and the Ostmere Exchange. Only test GEN moves.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone

import pytest

from tests.direct.conftest import to_hex

CONTRACT = os.environ.get("CC_CONTRACT", "contracts/coupon_cover.py")  # mutation runs point elsewhere
PROMPT = r"(?s).*copy lines from a public notice page.*"
G = 10**18

ISIN = "QZCALDRB2906"
ISIN_OTHER = "QZCALDRB3102"  # the same issuer's 2031 series
ISIN_THIRD = "QZHARWCK2809"
BOND = "Calderbrook Energy plc 6.25% Notes due 2029"
SOURCE = "Harrowgate Trustee Services Ltd"
SOURCE_B = "Ostmere Exchange"
URL = "https://notices.harrowgate-trustee.example/calderbrook/notices.html"
URL_B = "https://announcements.ostmere-exchange.example/bonds/calderbrook.html"
ISSUER_DOMAIN = "calderbrook-energy.example"


def ts(s: str) -> int:
    return int(datetime.fromisoformat(s + ":00+00:00").timestamp())


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


T0 = ts("2027-03-01 09:00")
BUY_BY = ts("2027-03-10 12:00")
GRACE_END = ts("2027-04-14 12:00")
READ_MIN = 7 * 1440
GAP_MIN = 1440
CONFIRM_MIN = 2 * 1440
READ_OPEN = GRACE_END
READ_CLOSE = GRACE_END + READ_MIN * 60
PAYOUT = 10 * G
BPS = 250
PREMIUM = PAYOUT * BPS // 10000  # divides exactly: 0.25 GEN


def fmt(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


TWO_PAGES = [{"source": SOURCE, "url": URL}, {"source": "Ostmere Exchange", "url": URL_B}]


def np(url, source=SOURCE) -> list:
    return [{"source": source, "url": url}]


def terms(**over) -> dict:
    t = {
        "bond_name": BOND,
        "isin": ISIN,
        "coupon_date": "2027-03-15",
        "grace_end": fmt(GRACE_END),
        "reading_minutes": READ_MIN,
        "confirm_gap_minutes": GAP_MIN,
        "confirm_window_minutes": CONFIRM_MIN,
        "buy_by": fmt(BUY_BY),
        "notice_pages": [{"source": SOURCE, "url": URL}],
        "issuer_domain": ISSUER_DOMAIN,
        "premium_bps": BPS,
        "payout_wei": str(PAYOUT),
    }
    t.update(over)
    return {k: v for k, v in t.items() if v is not None}


# ------------------------------------------------------------------ pages

HEADER = [SOURCE, "Notices to holders"]
ISIN_LINE = f"Calderbrook Energy plc 6.25% Notes due 2029 (ISIN {ISIN})"

FAILURE = [ISIN_LINE, "Notice of failure to pay interest due 15 March 2027",
           "The Issuer failed to pay the interest due on 15 March 2027. The grace period expired on 14 April 2027 and an Event of Default has occurred."]
PAID = [ISIN_LINE, "Notice of payment", "The interest due on 15 March 2027 was paid within the grace period on 9 April 2027."]
INTENT = [ISIN_LINE, "Notice of use of grace period",
          "The Issuer did not pay the interest due on 15 March 2027 on that date. The Issuer has informed the Trustee that it will use the grace period."]
MISSED = [ISIN_LINE, "Notice of non-payment", "The interest due on 15 March 2027 was not paid on its due date."]
PIK = [ISIN_LINE, "Notice of PIK election", "The Issuer has elected to pay the interest due 15 March 2027 in kind (PIK)."]
STANDSTILL = [ISIN_LINE, "Notice of standstill",
              "The Issuer failed to pay the interest due 15 March 2027 and the grace period has expired; holders of a majority have agreed a standstill."]
OTHER_ISIN_FAILURE = [f"Calderbrook Energy plc 5.10% Notes due 2031 (ISIN {ISIN_OTHER})", "Notice of failure to pay",
                      "The Issuer failed to pay the interest due on 15 March 2027. The grace period has expired."]
OTHER_DATE_FAILURE = [ISIN_LINE, "Notice of failure to pay",
                      "The Issuer failed to pay the interest due on 15 September 2026. The grace period has expired."]
ROUTINE = [f"Harwick Rail Finance 4.00% Bonds due 2028 (ISIN {ISIN_THIRD})", "Notice of interest rate", "The rate of interest for the period from 1 March 2027 is 4.00%."]


def page(*notices, head=None, extra=()) -> str:
    lines = list(HEADER if head is None else head)
    for n in notices:
        lines += list(n)
    lines += list(extra)
    return "\n".join(lines) + "\n"


def answer(lines=None, source=SOURCE, kind="notices", wrap=True, **top) -> str:
    body = {"page_kind": kind, "source_name_on_page": source, "lines": [ISIN_LINE] if lines is None else lines}
    body.update(top)
    s = json.dumps(body)
    return "```json\n" + s + "\n```" if wrap else s


def isin_lines(text: str, isin: str = ISIN) -> list:
    return [ln for ln in text.split("\n") if isin in ln.upper()]


# ------------------------------------------------------------------ the environment


class Hook:
    """Records what the contract posts: on='finalized' messages to itself,
    and transfers to accounts (withdraw)."""

    def __init__(self):
        self.msgs = []
        self.sent = []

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
                self.sent.append((d["address"].as_hex, int(d["value"])))
                return {"ok": None}
        return None


@pytest.fixture
def env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner):
    direct_vm.warp(iso(T0))
    c = direct_deploy(CONTRACT)
    h = Hook()
    direct_vm._gl_call_hook = h

    class E:
        pass

    e = E()
    e.vm, e.c, e.hook = direct_vm, c, h
    e.msgs, e.sent = h.msgs, h.sent
    e.seller, e.buyer, e.carol, e.dave = direct_alice, direct_bob, direct_charlie, direct_owner
    e.paid_in = 0
    return e


@pytest.fixture
def mod(env):
    for m in list(sys.modules.values()):
        if getattr(m, "CouponCover", None) is not None and hasattr(m, "_block_class"):
            return m
    raise RuntimeError("contract module not found")


def meth(m) -> str:
    cd = m["calldata"]
    return cd["method"] if "method" in cd else cd[""]


def deliver(e, at=None):
    """Run the posted on='finalized' messages as the network does once the
    posting transaction is finalized: sent by the contract to itself."""
    msgs = list(e.msgs)
    del e.msgs[:]
    out = []
    for m in msgs:
        assert m["on"] == "finalized" and int(m["value"]) == 0, m
        if at is not None:
            e.vm.warp(iso(at))
        e.vm.sender = e.vm._contract_address
        e.vm.value = 0
        out.append((meth(m), getattr(e.c, meth(m))(*m["calldata"].get("args", []))))
    return out


def pay(e, fn, args, value, who, at):
    e.vm.warp(iso(at))
    e.vm.sender = who
    e.vm.value = value
    try:
        out = getattr(e.c, fn)(*args)
    finally:
        e.vm.value = 0
    e.paid_in += value
    return out


def offer(e, t=None, value=PAYOUT, who=None, at=T0, raw=None):
    return pay(e, "offer", [raw if raw is not None else json.dumps(t if t is not None else terms())], value, who or e.seller, at)


def digest(e, cid="1"):
    return e.c.get_cover(cid)["digest"]


def buy(e, cid="1", value=PREMIUM, who=None, at=T0 + 3600, dg=None):
    return pay(e, "buy", [cid, dg if dg is not None else digest(e, cid)], value, who or e.buyer, at)


def active(e, t=None, **kw):
    r = offer(e, t, **kw)
    assert r["ok"] is True, r
    b = buy(e, r["id"], value=int(r["premium_wei"]))
    assert b["ok"] is True, b
    return r["id"]


def mocks(e, pages):
    """pages: {url: (page_text, llm_answer)}. Each answer is tied to its page
    by the page's own text in the prompt."""
    e.vm.clear_mocks()
    for url, (text, ans) in pages.items():
        if text is not None:
            e.vm.mock_web(re.escape(url) + "$", {"status": 200, "body": text})
        if ans is not None and text is not None:
            first = [ln for ln in text.split("\n") if ln.strip()][:2]
            e.vm.mock_llm(r"(?s)copy lines from a public notice page.*PAGE BEGIN=====\s*" + re.escape("\n".join(first)), ans)


def read(e, cid="1", text=None, ans=None, at=READ_OPEN + 60, who=None, pages=None):
    if pages is None:
        text = page(FAILURE) if text is None else text
        pages = {URL: (text, answer(isin_lines(text)) if ans is None else ans)}
    mocks(e, pages)
    e.vm.warp(iso(at))
    e.vm.sender = who or e.carol
    e.vm.value = 0
    return e.c.read(cid)


def call(e, fn, *args, who=None, at=None):
    if at is not None:
        e.vm.warp(iso(at))
    e.vm.sender = who or e.carol
    e.vm.value = 0
    return getattr(e.c, fn)(*args)


def withdraw(e, who, amount=0):
    e.vm.sender = who
    e.vm.value = 0
    return e.c.withdraw(amount)


def credit(e, who) -> int:
    return int(e.c.get_claimable(to_hex(who)))


def balanced(e):
    """Every wei paid in is locked, pending, credited or already sent."""
    t = e.c.totals()
    out = sum(v for _a, v in e.sent)
    assert int(t["locked"]) + int(t["pending"]) + int(t["credited"]) + out == e.paid_in, (t, out, e.paid_in)
    assert int(t["accounted_for"]) == int(t["locked"]) + int(t["pending"]) + int(t["credited"])
    return t


def state(e, cid="1"):
    return e.c.get_cover(cid)["state"]


def confirmed(e, cid="1", first_at=READ_OPEN + 60):
    """Take a cover to CONFIRMING with a first FAILURE reading."""
    r = read(e, cid, at=first_at)
    assert r["kind"] == "FAILURE" and r["state"] == "CONFIRMING", r
    return first_at + GAP_MIN * 60
