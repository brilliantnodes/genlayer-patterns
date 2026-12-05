"""Property tests: random revision paths, bands, skips, positions and mark
orders. After every step: I1 floors never exceed the margins; I2 credits
never fall; I3 a final point pays out exactly; I4 the books add up; I5 the
honoured figure lies inside the range before it. Fixed seeds."""

import json
import random

import pytest

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import (G, T0, GAP, M, line, page, answer, read, deliver, claim, call, pay, balanced, terms, hm, iso,
                               make_env, env, mod)  # noqa: F401

LABELS = ["advance estimate", "second estimate", "third estimate", "revised estimate", "final estimate"]


def rand_bands(rnd, k):
    """Non-increasing bands, None (unbounded) allowed first, last band 0."""
    out, cur = [], None if rnd.random() < 0.3 else rnd.randint(0, 40)
    for i in range(k - 1):
        out.append(cur)
        if cur is None:
            cur = None if rnd.random() < 0.4 else rnd.randint(0, 40)
        else:
            cur = rnd.randint(0, cur)
    out.append(0)
    return out


def rand_position(rnd):
    return {"strike": str(rnd.randint(-30, 60)), "tick": str(rnd.randint(1, 10**6)), "m_up": str(rnd.randint(1, 10**8)),
            "m_down": str(rnd.randint(1, 10**8))}


def test_pure_engine_invariants(mod):
    rnd = random.Random(20261205)
    for _path in range(5000):
        k = rnd.randint(2, 8)
        bands = rand_bands(rnd, k)
        ps = [rand_position(rnd) for _ in range(rnd.randint(1, 4))]
        cred = [(0, 0) for _ in ps]
        rng, last_h = None, None
        for i in range(k):
            if rnd.random() < 0.25 and i < k - 1:
                continue   # a skipped run
            f = rnd.randint(-50, 80)
            h, excess, after = mod._decide_range(rng, f, bands[i])
            assert h + excess == f
            if rng is not None:
                assert rng[0] <= h <= rng[1]                      # I5
                if after is not None:
                    assert rng[0] <= after[0] <= after[1] <= rng[1]   # ranges only nest
            if after is not None:
                assert after[0] <= h <= after[1]
            rng, last_h = after, h
            for j, p in enumerate(ps):
                fu, fd = mod._floors(p, rng)
                tot = int(p["m_up"]) + int(p["m_down"])
                assert 0 <= fu and 0 <= fd and fu + fd <= tot                   # I1
                assert fu >= cred[j][0] and fd >= cred[j][1]                    # I2
                cred[j] = (fu, fd)
                if rng is not None and rng[0] == rng[1]:
                    assert fu + fd == tot                                       # I3
        if last_h is not None:
            final = (last_h, last_h) if rng is None or rng[0] != rng[1] else rng
            for j, p in enumerate(ps):
                fu, fd = mod._floors(p, final)
                assert fu + fd == int(p["m_up"]) + int(p["m_down"]) and fu >= cred[j][0] and fd >= cred[j][1]


def test_value_is_monotone_and_capped(mod):
    rnd = random.Random(7)
    for _ in range(2000):
        p = rand_position(rnd)
        a, b = sorted((rnd.randint(-10**6, 10**6), rnd.randint(-10**6, 10**6)))
        va, vb = mod._value(p, a), mod._value(p, b)
        assert va <= vb and -int(p["m_up"]) <= va and vb <= int(p["m_down"])


# ------------------------------------------------------------ the whole contract, random lifecycles


def lifecycle(e, rnd):
    t = json.loads(e.c.get_terms()["terms"]) if isinstance(e.c.get_terms()["terms"], str) else e.c.get_terms()["terms"]
    runs = t["runs"]
    pids = []
    names = ["alice", "bob", "charlie", "dave"]
    for _ in range(rnd.randint(1, 4)):
        maker, taker = rnd.sample(names, 2)
        side = rnd.choice(["UP", "DOWN"])
        mu, md = rnd.randint(1, 20) * G, rnd.randint(1, 20) * G
        tick, strike = rnd.randint(1, 10**17), rnd.randint(-10, 60)
        r = pay(e, maker, "offer", side, strike, tick, mu, md, "", value=mu if side == "UP" else md, at=T0 - 1800)
        assert r["ok"]
        if rnd.random() < 0.85:
            assert pay(e, taker, "take", r["id"], value=md if side == "UP" else mu, at=T0 - 1700)["ok"]
            pids.append(r["id"])
    seen = {}
    rank, date_n, fig = 0, 0, rnd.randint(-20, 60)
    held = []
    for k, w in enumerate(runs):
        o = w["open"]
        if rnd.random() < 0.2:
            continue   # nobody reads this run
        rank = min(4, rank + rnd.randint(0, 1))
        date_n += 1
        fig = fig + rnd.randint(-15, 15)
        d = f"{date_n} December 2026"
        txt = ("-" if fig < 0 else "") + f"{abs(fig) // 10}.{abs(fig) % 10}"
        pg = page(line(txt, LABELS[rank], d))
        an = answer("CURRENT", txt, LABELS[rank], d)
        read(e, k, pg, an, at=o + 60)
        r = read(e, k, pg, an, at=o + 60 + GAP * M)
        assert r["outcome"] == "DECIDED", r
        # marks: delivered now, later, or in another order
        if rnd.random() < 0.5:
            held.extend(e.hooks.msgs)
            e.hooks.msgs.clear()
        else:
            if held and rnd.random() < 0.5:
                e.hooks.msgs[:0] = held
                held = []
            rnd.shuffle(e.hooks.msgs)
            deliver(e)
        for pid in pids:
            if rnd.random() < 0.6:
                claim(e, pid, at=o + 10 * M)
                check(e, pid, seen)
        balanced(e)
    end = runs[-1]["close"]
    if e.c.get_runs()[-1]["decision"] is None:
        call(e, "close_final", at=end)
    e.hooks.msgs.extend(held)
    rnd.shuffle(e.hooks.msgs)
    deliver(e)
    hr = e.c.honoured_range()
    assert hr["final"] is True
    for pid in pids:
        claim(e, pid, at=end + 60)
        check(e, pid, seen)
        p = e.c.get_position(pid)
        assert int(p["cred_up"]) + int(p["cred_down"]) == int(p["m_up"]) + int(p["m_down"])
    for who in ("alice", "bob", "charlie", "dave"):
        if int(e.c.get_claimable(e.hex[who])) > 0:
            call(e, "withdraw", 0, who=who)
    t = balanced(e)
    open_offers = [x for x in e.c.get_positions(1, 50) if x["state"] == "OFFERED"]
    assert int(t["locked"]) == sum(int(x["m_up"] if x["side"] == "UP" else x["m_down"]) for x in open_offers)


def check(e, pid, seen):
    p = e.c.get_position(pid)
    cu, cd = int(p["cred_up"]), int(p["cred_down"])
    pu, pd = seen.get(pid, (0, 0))
    assert cu >= pu and cd >= pd                                              # I2
    assert cu + cd <= int(p["m_up"]) + int(p["m_down"])                       # I1
    assert p.get("below") is False
    seen[pid] = (cu, cd)


@pytest.mark.parametrize("seed", range(500))
def test_random_lifecycles(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, seed):
    rnd = random.Random(1000 + seed)
    k = rnd.randint(2, 5)
    bands = rand_bands(rnd, k)
    runs = [{"open": hm(T0 + i * 40 * M), "close": hm(T0 + i * 40 * M + 30 * M), "band": bands[i]} for i in range(k)]
    e = make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, t=terms(runs=runs))
    lifecycle(e, rnd)
