# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
StepUpExample: a capped step-up payment (a rent or wage increase indexed to an
official figure) that relies on a TrueUp deployment and reads no page and
calls no model itself.

  - The payer escrows a cap and names the receiver, the strike and the tick:
    the receiver is owed step(h) = clamp(tick x (h - strike), 0, cap) at the
    figure h, in the TrueUp deployment's printed steps.
  - release() reads TrueUp's honoured_range() (the marked range money may use)
    and credits the receiver step(lo): the least it can be owed whatever later
    revisions do. Because TrueUp's range only shrinks, lo only rises and so do
    the receiver's credits: nothing is ever taken back.
  - Once TrueUp says the figure is final, release() credits the receiver
    step(h) and the payer the rest of the cap. If TrueUp is VOID, the payer
    gets the cap back.
  - Pull payments: withdraw() sends credits when its transaction is finalized.

Fictional parties; test GEN only; not investment advice.
"""

import json
from genlayer import *

MAX_WEI = 10**30
MAX_ABS = 10**15


@gl.evm.contract_interface
class _Wallet:
    class View:
        pass

    class Write:
        pass


def _step(tick: int, strike: int, cap: int, h: int) -> int:
    return max(0, min(cap, tick * (h - strike)))


def _whole(v, lo: int, hi: int, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise gl.vm.UserError(f"{what} must be a whole number from {lo} to {hi}")
    return v


class StepUpExample(gl.Contract):
    source: str  # the TrueUp deployment
    deals: TreeMap[str, str]
    deal_count: u256
    claims: TreeMap[str, u256]
    paid_in: u256
    locked: u256
    claims_total: u256
    withdrawn: u256

    def __init__(self, trueup_address: str):
        self.source = Address(trueup_address).as_hex.lower()
        self.deal_count = u256(0)
        self.paid_in = u256(0)
        self.locked = u256(0)
        self.claims_total = u256(0)
        self.withdrawn = u256(0)

    def _credit(self, to: str, amount: int) -> None:
        if amount > 0:
            self.claims[to] = u256(int(self.claims.get(to) or 0) + amount)
            self.claims_total = u256(int(self.claims_total) + amount)
            self.locked = u256(int(self.locked) - amount)

    @gl.public.write.payable
    def create(self, receiver: str, strike: int, tick: int) -> dict:
        """The value sent is the cap. Strike in the TrueUp deployment's printed
        steps; tick in wei per printed step."""
        me = gl.message.sender_address.as_hex.lower()
        cap = int(gl.message.value)
        _whole(strike, -MAX_ABS, MAX_ABS, "strike")
        _whole(tick, 1, MAX_WEI, "tick")
        if not 0 < cap <= MAX_WEI:
            raise gl.vm.UserError("send the cap as the value (above 0)")
        r = Address(receiver).as_hex.lower()
        if r == me:
            raise gl.vm.UserError("the receiver must differ from the payer")
        i = int(self.deal_count) + 1
        self.deal_count = u256(i)
        self.deals[str(i)] = json.dumps({"id": i, "payer": me, "receiver": r, "strike": str(strike), "tick": str(tick), "cap": str(cap),
                                         "to_receiver": "0", "to_payer": "0", "done": False}, sort_keys=True)
        self.paid_in = u256(int(self.paid_in) + cap)
        self.locked = u256(int(self.locked) + cap)
        return {"ok": True, "id": i}

    @gl.public.write
    def release(self, deal_id: int) -> dict:
        """Credit what TrueUp's marked range guarantees; settle in full once final."""
        s = self.deals.get(str(deal_id))
        if not s:
            raise gl.vm.UserError("no such deal")
        d = json.loads(s)
        if d["done"]:
            return {"ok": True, "id": deal_id, "done": True, "to_receiver": d["to_receiver"], "to_payer": d["to_payer"]}
        hr = gl.get_contract_at(Address(self.source)).view().honoured_range()
        tick, strike, cap = int(d["tick"]), int(d["strike"]), int(d["cap"])
        paid_r = int(d["to_receiver"])
        if hr.get("void"):
            self._credit(d["payer"], cap - paid_r)
            d["to_payer"], d["done"] = str(cap - paid_r), True
        elif hr.get("lo") is not None:
            lo = int(hr["lo"])
            owed = _step(tick, strike, cap, lo)
            if owed > paid_r:
                self._credit(d["receiver"], owed - paid_r)
                d["to_receiver"] = str(owed)
            if hr.get("final") and hr.get("hi") == hr.get("lo"):
                rest = cap - int(d["to_receiver"])
                self._credit(d["payer"], rest)
                d["to_payer"], d["done"] = str(rest), True
        self.deals[str(deal_id)] = json.dumps(d, sort_keys=True)
        return {"ok": True, "id": deal_id, "range": [hr.get("lo"), hr.get("hi")], "final": bool(hr.get("final")), "void": bool(hr.get("void")),
                "to_receiver": d["to_receiver"], "to_payer": d["to_payer"], "done": d["done"]}

    @gl.public.write
    def withdraw(self, amount: int = 0) -> dict:
        me = gl.message.sender_address.as_hex
        k = me.lower()
        have = int(self.claims.get(k) or 0)
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise gl.vm.UserError("amount must be a whole number")
        if have <= 0:
            raise gl.vm.UserError("nothing to withdraw for this address")
        if amount == 0:
            amount = have
        if not 0 < amount <= have:
            raise gl.vm.UserError(f"amount must be 1 to {have} wei (0 for everything)")
        self.claims[k] = u256(have - amount)
        self.claims_total = u256(int(self.claims_total) - amount)
        self.withdrawn = u256(int(self.withdrawn) + amount)
        _Wallet(Address(me)).emit_transfer(value=u256(amount))
        return {"ok": True, "amount": str(amount)}

    @gl.public.view
    def get_deal(self, deal_id: int) -> dict:
        s = self.deals.get(str(deal_id))
        if not s:
            raise gl.vm.UserError("no such deal")
        return json.loads(s)

    @gl.public.view
    def get_claimable(self, address: str) -> str:
        return str(int(self.claims.get(Address(address).as_hex.lower()) or 0))

    @gl.public.view
    def get_source(self) -> str:
        return self.source

    @gl.public.view
    def totals(self) -> dict:
        pi, lk, ct, wd = int(self.paid_in), int(self.locked), int(self.claims_total), int(self.withdrawn)
        return {"paid_in": str(pi), "locked": str(lk), "credited": str(ct), "withdrawn": str(wd), "adds_up": pi == lk + ct + wd}
