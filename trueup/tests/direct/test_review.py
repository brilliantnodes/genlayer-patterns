"""Regression tests for the independent code review (findings B1-B4, I1-I4
and the minor ones). Each test asserts the fixed behaviour."""

import json

import pytest

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import (G, T0, RUNS, GAP, M, URL, line, page, answer, read, deliver, decide, claim, call, pay, balanced,
                               open_position, terms, hm, iso, make_env, env, mod)  # noqa: F401

P0 = page(line("2.3", "advance estimate", "30 November 2026"))
A0 = answer("CURRENT", "2.3", "advance estimate", "30 November 2026")
P1 = page(line("2.9", "second estimate", "4 December 2026"))
A1 = answer("CURRENT", "2.9", "second estimate", "4 December 2026")
DAY = 86400


def test_b1_unbounded_bands_then_a_skipped_final_run_settle_on_silence(direct_vm, direct_deploy, direct_alice, direct_bob,
                                                                        direct_charlie, direct_owner):
    runs = [{"open": hm(o), "close": hm(c), "band": b} for (o, c, _x), b in zip(RUNS, (None, None, 0))]
    e = make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, t=terms(runs=runs))
    pid = open_position(e)
    decide(e, 0, P0, A0)
    decide(e, 1, P1, A1)
    assert call(e, "close_final", at=RUNS[2][1])["h"] == "29"
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + 120)
    assert c["final"] is True and c["range"] == ["29", "29"]
    assert (int(c["cred_up"]), int(c["cred_down"])) == (12 * G, 8 * G)
    balanced(e)


def test_b2_a_strike_cascades_to_records_built_on_it(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    held = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    decide(e, 1, P1, A1)                       # run 1 chains on run 0, whose marks are still in flight
    e.vm.warp(iso(RUNS[1][1] + 60))
    e.vm.sender = e.vm._contract_address
    assert e.c.mark("D", 0, "ab" * 32)["struck"] is True
    runs = e.c.get_runs()
    assert runs[0]["state"] == "STRUCK" and runs[1]["state"] == "STRUCK"
    # nothing counted; close_final now has no live head: VOID, margins back
    r = call(e, "close_final", at=RUNS[2][1])
    assert r["kind"] == "VOID"
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + 60)
    assert c["void"] is True and (int(c["cred_up"]), int(c["cred_down"])) == (10 * G, 10 * G)
    balanced(e)


def test_b2_backstop_after_the_grace_period(env):
    """A broken record that is not struck (its marks never arrive): after the
    grace period close_final settles on the last counted record."""
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    o = RUNS[1][0]
    read(e, 1, P1, A1, at=o + 60)
    read(e, 1, P1, A1, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()                        # run 1's marks are lost and nobody posts them again
    r = call(e, "close_final", at=RUNS[2][1])   # within the grace period: chains on run 1 (live head)
    assert r["h"] == "29"
    deliver(e)
    assert claim(e, pid, at=RUNS[2][1] + 60)["final"] is False    # run 1 never counted, so neither does this close
    with pytest.raises(Exception):
        call(e, "close_final", at=RUNS[2][1] + 120)                 # same parent: already closed
    r2 = call(e, "close_final", at=RUNS[2][1] + DAY)               # after the grace period: the last counted record
    assert r2["kind"] == "SILENCE" and r2["h"] == "23"
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + DAY + 60)
    assert c["final"] is True and c["range"] == ["23", "23"]
    assert (int(c["cred_up"]), int(c["cred_down"])) == (9 * G, 11 * G)
    balanced(e)


def test_b3_many_pending_replacements_never_block_the_decision(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    pb = page(line("2.4", "advance estimate", "30 November 2026"))
    ab = answer("CURRENT", "2.4", "advance estimate", "30 November 2026")
    t = o + 30
    for i in range(205):
        read(e, 0, P0 if i % 2 == 0 else pb, A0 if i % 2 == 0 else ab, at=t + i * 5)
    deliver(e)
    last = t + 204 * 5
    r = read(e, 0, P0, A0, at=last + GAP * M)
    assert r["outcome"] == "DECIDED"
    deliver(e)
    assert e.c.get_runs()[0]["pending_marked"] is True
    assert claim(e, pid, at=RUNS[0][1] + 60)["range"] == ["17", "29"]


def test_b4_pages_carry_no_words_the_prompt_treats_as_not_official():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import make_pages
    for tag in ("a", "b"):
        html = make_pages.build(tag, T0)[f"{tag}/qog.html"]
        import re as _re
        visible = _re.sub(r"<!--.*?-->|<[^>]+>", " ", html.split("<script>")[0]).lower()
        words = set(_re.findall(r"[a-z]+", visible))
        for word in ("test", "tests", "example", "forecast", "projection", "embargoed", "unofficial"):
            assert word not in words, (tag, word)
        assert "not official" not in visible


def test_i1_a_none_reason_that_clears_pending_must_be_agreed(mod):
    a = {"kind": "NONE", "reason": "N_MODEL_WITHDRAWN"}
    assert mod._same(a, {"kind": "NONE", "reason": "N_MODEL_NOT_OFFICIAL"})
    assert not mod._same(a, {"kind": "NONE", "reason": "N_DARK"})
    assert mod._same({"kind": "NONE", "reason": "N_DARK"}, {"kind": "NONE", "reason": "N_READERS_DISAGREE"})


def test_i2_long_pages_are_refused_whole(env):
    e = env
    pg = page(line("2.3"), extra="x" * 31000)
    assert read(e, 0, pg, at=RUNS[0][0] + 60)["reason"] == "N_TOO_LONG"


def test_i3_settle_never_credits_beyond_the_margins(mod, env):
    e = env
    p = {"state": "LIVE", "tick": str(G // 2), "strike": "25", "m_up": str(10 * G), "m_down": str(10 * G), "cred_up": str(6 * G),
         "cred_down": str(8 * G), "up": e.hex["alice"], "down": e.hex["bob"]}
    before = e.c.totals()
    du, dd = e.c._settle(p, {"void": False, "range": (30, 40), "final": False, "last_counted": 1}, T0)
    assert (du, dd) == (0, 0) and p["below"] is True
    assert e.c.totals()["credited"] == before["credited"]


def test_i4_a_repeated_bad_mark_does_not_strike_the_new_decision(env):
    e = env
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()
    e.vm.sender = e.vm._contract_address
    e.c.mark("D", 0, "ab" * 32)
    r = read(e, 0, P0, A0, at=o + 10 * M)
    assert r["outcome"] == "DECIDED"
    e.vm.sender = e.vm._contract_address
    assert e.c.mark("D", 0, "ab" * 32)["ok"] is False
    assert e.c.get_runs()[0]["state"] == "DECIDED"


def test_remark_final_and_struck(env):
    e = env
    decide(e, 0, P0, A0)
    call(e, "close_final", at=RUNS[2][1])
    e.hooks.msgs.clear()
    assert call(e, "remark", "F", 0)["posted"] is True
    deliver(e)
    assert call(e, "remark", "F", 0)["posted"] is False


def test_remark_refuses_a_struck_decision(env):
    e = env
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()
    e.vm.sender = e.vm._contract_address
    e.c.mark("D", 0, "ab" * 32)
    with pytest.raises(Exception):
        call(e, "remark", "D", 0)


def test_views_bounds(env):
    e = env
    for _ in range(3):
        pay(e, "alice", "offer", "UP", 25, G, G, G, "", value=G, at=T0 - 1800)
    assert len(e.c.get_positions(0, 2)) == 2 and len(e.c.get_positions(1, 2)) == 2 and len(e.c.get_positions(-5, 50)) == 3
    with pytest.raises(Exception):
        e.c.get_flags(99)
    with pytest.raises(Exception):
        e.c.get_flags(-1)


def test_bool_rank_rejected(mod):
    t = mod._check_terms(json.dumps(terms()), T0 - 3600)
    with pytest.raises(Exception):
        mod._check_result({"kind": "PUBLISHED", "rank": True, "label": "advance estimate", "figure": "23", "date": "2026-11-30"}, t)


@pytest.mark.parametrize("tpl", ["VSO-QOG output growth, {period}: 1,{num}% ({label}, released {date})",
                                 "VSO-QOG output growth, {period}: {num},5% ({label}, released {date})",
                                 "VSO-QOG output growth, {period}: {num}.% ({label}, released {date})"])
def test_separators_next_to_num_refused(mod, tpl):
    with pytest.raises(ValueError):
        mod._check_terms(json.dumps(terms(template=tpl)), T0 - 3600)


def test_invisible_publisher_refused(mod):
    with pytest.raises(ValueError):
        mod._check_terms(json.dumps(terms(publisher="​​​x")), T0 - 3600)


def test_label_is_part_of_the_agreement(mod):
    a = {"kind": "PUBLISHED", "rank": 4, "label": "revised estimate", "figure": "23", "date": "2026-11-30"}
    assert not mod._same(a, dict(a, label="annual revision"))


def test_a_close_with_a_figure_other_than_its_parent_never_counts(env, mod):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    call(e, "close_final", at=RUNS[2][1])
    deliver(e)
    fr = json.loads(e.c.final)
    fr["h"] = "25"                                  # not run 0's honoured figure
    fr["hash"] = mod._final_hash(fr)
    e.c.final = json.dumps(fr, sort_keys=True)
    c = claim(e, pid, at=RUNS[2][1] + 60)
    assert c["final"] is False and c["range"] == ["17", "29"]
