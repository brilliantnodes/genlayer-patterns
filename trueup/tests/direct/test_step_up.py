"""Direct-mode tests for StepUpExample (examples/consumer). The direct VM
cannot run cross-contract calls, so a fake TrueUp answers honoured_range();
the live run on Studio uses the real deployment of run a."""

import os
import sys

import pytest

from tests.direct.base import G, T0, Hooks, iso, to_hex

SU = os.environ.get("SU_CONTRACT", "examples/consumer/step_up_example.py")
SOURCE = "0x2222222222222222222222222222222222222222"


class FakeTrueUp:
    def __init__(self):
        self.hr = {"lo": None, "hi": None, "final": False, "void": False, "last_counted_run": -1}

    def set(self, lo=None, hi=None, final=False, void=False):
        self.hr = {"lo": None if lo is None else str(lo), "hi": None if hi is None else str(hi), "final": final, "void": void,
                   "last_counted_run": 0}

    def view(self, state=None):
        outer = self

        class V:
            def honoured_range(self):
                return dict(outer.hr)

        return V()


@pytest.fixture
def env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, monkeypatch):
    direct_vm.warp(iso(T0))
    c = direct_deploy(SU, SOURCE)
    hooks = Hooks()
    direct_vm._gl_call_hook = hooks
    fake = FakeTrueUp()
    mod = next(m for m in list(sys.modules.values()) if getattr(m, "StepUpExample", None) is not None and hasattr(m, "_step"))
    if hasattr(getattr(mod.gl, "contract", None), "get_at"):
        monkeypatch.setattr(mod.gl.contract, "get_at", lambda addr: fake)
    else:
        monkeypatch.setattr(mod.gl, "get_contract_at", lambda addr: fake)

    class E:
        pass

    e = E()
    e.vm, e.c, e.alice, e.bob, e.charlie, e.fake, e.hooks, e.mod = direct_vm, c, direct_alice, direct_bob, direct_charlie, fake, hooks, mod
    return e


def create(e, cap=2 * G, strike=25, tick=G // 10, receiver=None, who=None):
    e.vm.sender = who or e.alice
    e.vm.value = cap
    try:
        return e.c.create(to_hex(receiver or e.bob), strike, tick)
    finally:
        e.vm.value = 0


def release(e, did=1):
    e.vm.sender = e.charlie
    return e.c.release(did)


def claim(e, who):
    return int(e.c.get_claimable(to_hex(who)))


def adds_up(e):
    t = e.c.totals()
    assert t["adds_up"] is True, t
    return t


def test_nothing_before_the_first_counted_run(env):
    assert create(env)["id"] == 1
    r = release(env)
    assert r["to_receiver"] == "0" and r["done"] is False
    adds_up(env)


def test_worst_case_before_final_then_settled(env):
    create(env)
    env.fake.set(17, 29)
    assert release(env)["to_receiver"] == "0"            # step(1.7) = 0
    env.fake.set(26, 29)
    assert release(env)["to_receiver"] == str(G // 10)    # step(2.6) = 0.1 GEN
    env.fake.set(28, 28, final=True)
    r = release(env)
    assert r["done"] is True and r["to_receiver"] == str(3 * G // 10) and r["to_payer"] == str(2 * G - 3 * G // 10)
    assert claim(env, env.bob) == 3 * G // 10 and claim(env, env.alice) == 2 * G - 3 * G // 10
    assert int(adds_up(env)["locked"]) == 0
    assert release(env)["done"] is True                   # idempotent once done


def test_credits_never_fall(env):
    create(env)
    env.fake.set(28, 29)
    assert release(env)["to_receiver"] == str(3 * G // 10)
    env.fake.set(27, 29)                                  # cannot happen with TrueUp; the consumer still never takes back
    assert release(env)["to_receiver"] == str(3 * G // 10)
    adds_up(env)


def test_cap(env):
    create(env, cap=G)
    env.fake.set(60, 60, final=True)
    r = release(env)
    assert r["to_receiver"] == str(G) and r["to_payer"] == "0"


def test_void_returns_the_cap(env):
    create(env)
    env.fake.set(void=True, final=True)
    r = release(env)
    assert r["done"] and r["to_payer"] == str(2 * G) and claim(env, env.alice) == 2 * G


def test_withdraw(env):
    create(env)
    env.fake.set(28, 28, final=True)
    release(env)
    env.vm.sender = env.bob
    assert env.c.withdraw(0)["amount"] == str(3 * G // 10)
    assert env.hooks.sent == [(to_hex(env.bob), 3 * G // 10)]
    with pytest.raises(Exception):
        env.c.withdraw(0)
    adds_up(env)


@pytest.mark.parametrize("kw", [dict(cap=0), dict(tick=0), dict(strike=10**16)])
def test_bad_create(env, kw):
    with pytest.raises(Exception):
        create(env, **kw)


def test_receiver_must_differ(env):
    with pytest.raises(Exception):
        create(env, receiver=env.alice)


def test_unknown_deal(env):
    with pytest.raises(Exception):
        release(env, 9)


def test_step_rule(env):
    step = env.mod._step
    assert step(10, 25, 100, 20) == 0      # below the strike: nothing, never negative
    assert step(10, 25, 100, 28) == 30
    assert step(10, 25, 100, 99) == 100    # capped


def test_point_range_is_not_final(env):
    create(env)
    env.fake.set(24, 24)                   # a range can shrink to a point before the final run
    r = release(env)
    assert r["done"] is False and r["to_payer"] == "0" and claim(env, env.alice) == 0
    env.fake.set(24, 24, final=True)
    assert release(env)["done"] is True


def test_void_after_a_partial_release(env):
    create(env)
    env.fake.set(26, 29)
    release(env)
    env.fake.set(void=True, final=True)
    r = release(env)
    assert r["to_payer"] == str(2 * G - G // 10)
    assert claim(env, env.alice) == 2 * G - G // 10 and claim(env, env.bob) == G // 10
    assert int(adds_up(env)["locked"]) == 0


def test_final_below_an_earlier_floor(env):
    """Cannot happen with TrueUp (its range never widens); the consumer still
    keeps what it credited and returns exactly the rest of the cap."""
    create(env)
    env.fake.set(26, 29)
    assert release(env)["to_receiver"] == str(G // 10)
    env.fake.set(23, 23, final=True)
    r = release(env)
    assert r["done"] is True and r["to_receiver"] == str(G // 10) and r["to_payer"] == str(2 * G - G // 10)
    assert int(adds_up(env)["locked"]) == 0
