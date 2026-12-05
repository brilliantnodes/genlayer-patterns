"""Terms, offers, run rules, marks and the parent chain."""

import json

import pytest

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import (G, T0, RUNS, GAP, M, URL, line, page, answer, read, deliver, decide, claim, call, pay, balanced,
                               open_position, terms, hm, iso, make_env, env, mod)  # noqa: F401

P0 = page(line("2.3", "advance estimate", "30 November 2026"))
A0 = answer("CURRENT", "2.3", "advance estimate", "30 November 2026")
P1 = page(line("2.9", "second estimate", "4 December 2026"))
A1 = answer("CURRENT", "2.9", "second estimate", "4 December 2026")


def cl(mod, *a):
    return mod._classify(*a)


# ------------------------------------------------------------ the terms


def bad_terms(mod, **over):
    with pytest.raises(ValueError) as ei:
        mod._check_terms(json.dumps(terms(**over)), T0 - 3600)
    return str(ei.value)


def test_good_terms(mod):
    t = mod._check_terms(json.dumps(terms()), T0 - 3600)
    assert len(t["runs"]) == 3 and t["runs"][2]["band"] == 0 and t["min_margin"] == str(G)


@pytest.mark.parametrize("over,needle", [
    ({"url": "http://stats.valdoria.example/x"}, "https"),
    ({"url": "https://192.168.1.5/x"}, "public"),
    ({"template": "VSO {period}: {num}% ({label}, released {date})"}, "anchor"),
    ({"template": "VSO-QOG output growth: {num}% {period} ({label}, released {date})"}, "followed directly by {period}"),
    ({"template": "VSO-QOG output growth, {period}: {num}%"}, "{label}"),
    ({"template": "VSO-QOG output growth, {period}: {num}{label} released {date}"}, "separated"),
    ({"template": "VSO-QOG output growth, {period}: 1{num}% ({label}, released {date})"}, "before {num}"),
    ({"template": "VSO-QOG output growth, {period}: {num}5% ({label}, released {date})"}, "after {num}"),
    ({"template": "VSO-QOG output growth, {period}: {num}% ({label}, {when}, released {date})"}, "unknown placeholder"),
    ({"template": "VSO-QOG output growth, {period}: {num}% ({label})", "date_template": ""}, "date_template"),
    ({"date_template": "Release date: {date}"}, "must be empty"),
    ({"labels": []}, "labels"),
    ({"labels": [{"text": "advance estimate", "rank": 1}, {"text": "Advance Estimate", "rank": 2}]}, "different"),
    ({"labels": [{"text": "advance estimate", "rank": 0}]}, "rank"),
    ({"number_format": {"decimal_separator": ".", "thousands_separator": ".", "decimals": 1, "plus_sign": False}}, "not the same"),
    ({"number_format": {"decimal_separator": ".", "thousands_separator": ",", "decimals": 5, "plus_sign": False}}, "decimals"),
    ({"gap_minutes": 1}, "gap_minutes"),
    ({"min_margin": 0}, "min_margin"),
    ({"cutoff": hm(T0 - 3600 + 300)}, "cutoff"),
    ({"cutoff": hm(T0 + 60)}, "cutoff"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": 0}]}, "runs"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 18 * M), "band": 3}, {"open": hm(T0 + 40 * M), "close": hm(T0 + 70 * M), "band": 0}]},
     "window"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": 3}, {"open": hm(T0 + 20 * M), "close": hm(T0 + 70 * M), "band": 0}]},
     "opens before"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": 3}, {"open": hm(T0 + 40 * M), "close": hm(T0 + 70 * M), "band": 5},
               {"open": hm(T0 + 80 * M), "close": hm(T0 + 110 * M), "band": 0}]}, "increase"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": 3}, {"open": hm(T0 + 40 * M), "close": hm(T0 + 70 * M), "band": None},
               {"open": hm(T0 + 80 * M), "close": hm(T0 + 110 * M), "band": 0}]}, "increase"),
    ({"runs": [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": 3}, {"open": hm(T0 + 40 * M), "close": hm(T0 + 70 * M), "band": 1}]},
     "final run"),
])
def test_bad_terms(mod, over, needle):
    assert needle in bad_terms(mod, **over)


def test_unbounded_bands_before_the_final_run(mod):
    runs = [{"open": hm(T0), "close": hm(T0 + 30 * M), "band": None}, {"open": hm(T0 + 40 * M), "close": hm(T0 + 70 * M), "band": None},
            {"open": hm(T0 + 80 * M), "close": hm(T0 + 110 * M), "band": 0}]
    assert mod._check_terms(json.dumps(terms(runs=runs)), T0 - 3600)["runs"][0]["band"] is None


def test_deploy_raises_on_bad_terms(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner):
    with pytest.raises(Exception):
        make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, t=terms(gap_minutes=0))


def test_digest_is_stored(env, mod):
    g = env.c.get_terms()
    assert len(g["digest"]) == 64


# ------------------------------------------------------------ offers


def test_payable_refusals_credit_the_value_back(env):
    e = env
    at = T0 - 1800
    cases = [
        (("UP", 25, G, 10 * G, 10 * G, ""), 9 * G, "exactly"),
        (("SIDEWAYS", 25, G, 10 * G, 10 * G, ""), 10 * G, "side"),
        (("UP", 25, 0, 10 * G, 10 * G, ""), 10 * G, "tick"),
        (("UP", 25, G, 10 * G, G - 1, ""), 10 * G, "m_down"),   # min margin applies to both sides
        (("UP", 25, G, 10 * G, 0, ""), 10 * G, "m_down"),
        (("UP", 10**16, G, 10 * G, 10 * G, ""), 10 * G, "strike"),
        (("UP", 25, G, 10 * G, 10 * G, "0x123"), 10 * G, "taker"),
        (("UP", 25, G, 10 * G, 10 * G, e.hex["alice"]), 10 * G, "named taker"),
    ]
    for args, value, needle in cases:
        r = pay(e, "alice", "offer", *args, value=value, at=at)
        assert r["ok"] is False and needle in r["reason"] and int(r["credited_back"]) == value, (args, r)
    late = pay(e, "alice", "offer", "UP", 25, G, 10 * G, 10 * G, "", value=10 * G, at=T0)
    assert late["ok"] is False and "closed" in late["reason"]
    assert int(e.c.get_claimable(e.hex["alice"])) == sum(v for _a, v, _n in cases) + 10 * G
    balanced(e)


def test_take_refusals(env):
    e = env
    at = T0 - 1800
    r = pay(e, "alice", "offer", "UP", 25, G, 10 * G, 4 * G, e.hex["bob"], value=10 * G, at=at)
    pid = r["id"]
    assert pay(e, "charlie", "take", pid, value=4 * G, at=at + 1)["reason"] == "this offer is for a named taker"
    assert "exactly" in pay(e, "bob", "take", pid, value=10 * G, at=at + 2)["reason"]
    assert "own offer" in pay(e, "alice", "take", pid, value=4 * G, at=at + 3)["reason"]
    assert pay(e, "bob", "take", 99, value=4 * G, at=at + 4)["reason"] == "no such offer"
    assert pay(e, "bob", "take", pid, value=4 * G, at=at + 5)["ok"] is True
    assert "live" in pay(e, "dave", "take", pid, value=4 * G, at=at + 6)["reason"]
    r2 = pay(e, "alice", "offer", "DOWN", 25, G, 3 * G, 5 * G, "", value=5 * G, at=at + 7)
    assert "closed" in pay(e, "bob", "take", r2["id"], value=3 * G, at=T0)["reason"]
    p = e.c.get_position(pid)
    assert p["up"] == e.hex["alice"] and p["down"] == e.hex["bob"] and p["state"] == "LIVE"
    balanced(e)


def test_cancel(env):
    e = env
    r = pay(e, "alice", "offer", "DOWN", 25, G, 3 * G, 5 * G, "", value=5 * G, at=T0 - 1800)
    with pytest.raises(Exception):
        call(e, "cancel", r["id"], who="bob")
    c = call(e, "cancel", r["id"], who="alice")
    assert int(c["credited"]) == 5 * G
    with pytest.raises(Exception):
        call(e, "cancel", r["id"], who="alice")
    assert pay(e, "bob", "take", r["id"], value=3 * G, at=T0 - 1000)["ok"] is False
    balanced(e)


def test_cancel_after_the_cutoff_is_allowed(env):
    e = env
    r = pay(e, "alice", "offer", "UP", 25, G, 3 * G, 5 * G, "", value=3 * G, at=T0 - 1800)
    assert call(e, "cancel", r["id"], who="alice", at=T0 + 5000)["ok"]


def test_claim_needs_a_live_position(env):
    e = env
    r = pay(e, "alice", "offer", "UP", 25, G, 3 * G, 5 * G, "", value=3 * G, at=T0 - 1800)
    with pytest.raises(Exception):
        claim(e, r["id"])
    with pytest.raises(Exception):
        claim(e, 42)


# ------------------------------------------------------------ the classification table


def test_classification_table(mod):
    last = (2, 29, "2026-12-04")
    assert cl(mod, None, 1, 23, "2026-11-30") == "CANDIDATE"
    assert cl(mod, last, 2, 30, "2026-12-05") == "CANDIDATE"
    assert cl(mod, last, 4, 30, "2026-12-05") == "CANDIDATE"
    assert cl(mod, last, 1, 30, "2026-12-05") == "RANK_BACK"
    assert cl(mod, last, 2, 29, "2026-12-04") == "REPRINT"
    assert cl(mod, last, 2, 30, "2026-12-04") == "SILENT_CHANGE"
    assert cl(mod, last, 3, 30, "2026-12-04") == "CANDIDATE"   # a same-day correction under a higher label
    assert cl(mod, last, 1, 29, "2026-12-04") == "RELABEL"
    assert cl(mod, last, 3, 30, "2026-12-03") == "BACKWARD"


# ------------------------------------------------------------ windows and pending


def test_read_outside_its_window(env):
    e = env
    with pytest.raises(Exception):
        read(e, 0, P0, A0, at=RUNS[0][0] - 1)
    with pytest.raises(Exception):
        read(e, 3, P0, A0, at=RUNS[0][0] + 60)
    decide(e, 0, P0, A0)
    with pytest.raises(Exception):
        read(e, 0, P0, A0, at=RUNS[0][0] + 20 * M)
    with pytest.raises(Exception):
        read(e, 1, P0, A0, at=RUNS[1][1])


def test_pending_dies_with_its_window(env):
    e = env
    assert read(e, 0, P0, A0, at=RUNS[0][1] - 60)["outcome"] == "PENDING"
    # run 1: the same vintage must be seen twice again inside run 1's window
    assert read(e, 1, P0, A0, at=RUNS[1][0] + 60)["outcome"] == "PENDING"


def test_stale_render_does_not_replace_a_newer_pending(env):
    e = env
    decide(e, 0, P0, A0)
    o = RUNS[1][0]
    v2 = page(line("2.9", "third estimate", "6 December 2026"))
    a2 = answer("CURRENT", "2.9", "third estimate", "6 December 2026")
    assert read(e, 1, v2, a2, at=o + 60)["outcome"] == "PENDING"
    r = read(e, 1, P1, A1, at=o + 120)   # 4 December: older than the pending reading, still newer than run 0
    assert r["outcome"] == "FLAGGED" and e.c.get_flags(1)[0]["kind"] == "BACKWARD"
    assert read(e, 1, v2, a2, at=o + 60 + GAP * M)["outcome"] == "DECIDED"


def test_changed_while_pending_restarts_seen_twice(env):
    e = env
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    p2 = page(line("2.4", "advance estimate", "1 December 2026"))
    a2 = answer("CURRENT", "2.4", "advance estimate", "1 December 2026")
    assert read(e, 0, p2, a2, at=o + 120)["outcome"] == "PENDING"
    assert e.c.get_flags(0)[0]["kind"] == "CHANGED_WHILE_PENDING"
    assert read(e, 0, p2, a2, at=o + 120 + GAP * M - 1)["outcome"] == "PENDING"
    assert read(e, 0, p2, a2, at=o + 120 + GAP * M)["outcome"] == "DECIDED"


def test_withdrawn_clears_pending(env):
    e = env
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    banner = page(line("2.3"), extra="Notice: the figure above is in error.")
    assert read(e, 0, banner, answer("WITHDRAWN"), at=o + 120)["outcome"] == "PENDING_CLEARED"
    assert read(e, 0, P0, A0, at=o + 10 * M)["outcome"] == "PENDING"   # starts again
    assert read(e, 0, P0, A0, at=o + 10 * M + GAP * M)["outcome"] == "DECIDED"


def test_other_refusals_keep_pending(env):
    e = env
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    assert read(e, 0, "", A0, at=o + 120)["reason"] in ("N_DARK",)
    assert read(e, 0, P0, A0, at=o + 60 + GAP * M)["outcome"] == "DECIDED"


def test_reprint_is_a_no_op(env):
    e = env
    decide(e, 0, P0, A0)
    r = read(e, 1, P0, A0, at=RUNS[1][0] + 60)
    assert r["class"] == "REPRINT" and r["outcome"] == "NOTHING"
    assert e.c.get_flags(1) == []


def test_same_day_correction_settles(env):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    corr = page(line("2.5", "second estimate", "30 November 2026"))
    decide(e, 1, corr, answer("CURRENT", "2.5", "second estimate", "30 November 2026"))
    assert claim(e, pid, at=RUNS[1][1])["range"] == ["22", "28"]


# ------------------------------------------------------------ marks and the parent chain


def test_marks_only_from_the_contract(env):
    e = env
    with pytest.raises(Exception):
        call(e, "mark", "D", 0, "00" * 32, who="alice")


def test_lost_marks_are_posted_again(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()   # both marks lost
    assert claim(e, pid, at=o + 10 * M)["range"] is None
    assert call(e, "remark", "D", 0)["posted"] is True
    assert call(e, "remark", "P", 0)["posted"] is True
    deliver(e)
    assert call(e, "remark", "D", 0)["posted"] is False
    assert call(e, "remark", "P", 0)["posted"] is False
    assert claim(e, pid, at=o + 12 * M)["range"] == ["17", "29"]


def test_marks_out_of_order(env):
    e = env
    pid = open_position(e)
    o0 = RUNS[0][0]
    read(e, 0, P0, A0, at=o0 + 60)
    read(e, 0, P0, A0, at=o0 + 60 + GAP * M)
    held = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    o1 = RUNS[1][0]
    read(e, 1, P1, A1, at=o1 + 60)
    read(e, 1, P1, A1, at=o1 + 60 + GAP * M)
    deliver(e)   # run 1's marks first
    assert claim(e, pid, at=o1 + 10 * M)["range"] is None   # run 0 not marked: nothing counts
    e.hooks.msgs.extend(held)
    deliver(e)
    assert claim(e, pid, at=o1 + 11 * M)["range"] == ["26", "29"]
    balanced(e)


def test_mismatched_mark_strikes_the_record_and_the_run_can_decide_again(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()
    call(e, "remark", "P", 0)
    deliver(e)
    e.vm.sender = e.vm._contract_address
    r = e.c.mark("D", 0, "ab" * 32)   # the finalized execution posted another record
    assert r["ok"] is False
    assert e.c.get_runs()[0]["decision"]["struck"] is True
    assert e.c.get_flags(0)[-1]["kind"] == "MARK_MISMATCH"
    assert claim(e, pid, at=o + 8 * M)["range"] is None
    # the run is readable again inside its window
    r2 = read(e, 0, P0, A0, at=o + 9 * M)   # the marked pending reading still stands: decides at once
    assert r2["outcome"] == "DECIDED"
    deliver(e)
    assert claim(e, pid, at=o + 20 * M)["range"] == ["17", "29"]


def test_tampered_record_never_counts(env, mod):
    """A decision whose stored record no longer hashes to its mark stops the
    chain: nothing after it counts, nothing is clawed back."""
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    claim(e, pid, at=RUNS[0][1])
    decide(e, 1, P1, A1)
    # rewrite run 0's stored range behind the contract's back
    r0 = json.loads(e.c.runs["0"]) if hasattr(e.c, "runs") else None
    if r0 is None:
        pytest.skip("storage not reachable in this runner")
    r0["decision"]["after"] = ["0", "40"]
    e.c.runs["0"] = json.dumps(r0, sort_keys=True)
    c = claim(e, pid, at=RUNS[1][1])
    assert c["range"] is None and c["credited_up"] == "0" and c["credited_down"] == "0"
    p = e.c.get_position(pid)
    assert p["cred_up"] == str(6 * G) and p["cred_down"] == str(8 * G)   # credits never fall


def test_close_final_rules(env):
    e = env
    decide(e, 0, P0, A0)
    with pytest.raises(Exception):
        call(e, "close_final", at=RUNS[2][1] - 1)
    call(e, "close_final", at=RUNS[2][1])
    with pytest.raises(Exception):
        call(e, "close_final", at=RUNS[2][1] + 5)
    deliver(e)
    assert e.c.honoured_range()["final"] is True


def test_close_final_refused_when_the_final_run_decided(env):
    e = env
    decide(e, 0, P0, A0)
    p2 = page(line("2.8", "revised estimate", "7 December 2026"))
    decide(e, 2, p2, answer("CURRENT", "2.8", "revised estimate", "7 December 2026"))
    with pytest.raises(Exception):
        call(e, "close_final", at=RUNS[2][1])


def test_withdraw_rules(env):
    e = env
    with pytest.raises(Exception):
        call(e, "withdraw", 0, who="alice")
    pay(e, "alice", "offer", "UP", 25, G, 10 * G, 10 * G, "", value=3, at=T0 - 1800)   # refused, 3 wei credited
    with pytest.raises(Exception):
        call(e, "withdraw", 4, who="alice")
    assert call(e, "withdraw", 1, who="alice")["left"] == "2"
    assert call(e, "withdraw", 0, who="alice")["amount"] == "2"
    assert e.hooks.sent == [(e.hex["alice"], 1), (e.hex["alice"], 2)]
    balanced(e)


# ------------------------------------------------------------ cases added from the mutation run


def test_unbounded_bands_hold_everything_until_the_final_run(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie,
                                                             direct_owner):
    runs = [{"open": hm(o), "close": hm(c), "band": b} for (o, c, _x), b in zip(RUNS, (None, None, 0))]
    e = make_env(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie, direct_owner, t=terms(runs=runs))
    pid = open_position(e)
    decide(e, 0, P0, A0)
    c = claim(e, pid, at=RUNS[0][1])
    assert c["range"] is None and c["credited_up"] == "0" and c["credited_down"] == "0"
    decide(e, 1, P1, A1)
    assert claim(e, pid, at=RUNS[1][1])["range"] is None
    p2 = page(line("2.8", "revised estimate", "7 December 2026"))
    decide(e, 2, p2, answer("CURRENT", "2.8", "revised estimate", "7 December 2026"))
    c = claim(e, pid, at=RUNS[2][1])
    assert c["range"] == ["28", "28"] and (int(c["cred_up"]), int(c["cred_down"])) == (int(11.5 * G), int(8.5 * G))
    balanced(e)


@pytest.mark.parametrize("fig,date", [("2.4", "30 November 2026"), ("2.3", "1 December 2026")])
def test_pending_is_compared_on_every_field(env, fig, date):
    e = env
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    p2 = page(line(fig, "advance estimate", date))
    a2 = answer("CURRENT", fig, "advance estimate", date)
    r = read(e, 0, p2, a2, at=o + 60 + GAP * M)
    assert r["outcome"] == "PENDING"
    assert e.c.get_flags(0)[0]["kind"] == "CHANGED_WHILE_PENDING"


def test_the_decision_mark_is_needed(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    deliver(e, only=lambda name, args: args[0] == "P")
    assert claim(e, pid, at=o + 11 * M)["range"] is None
    deliver(e)
    assert claim(e, pid, at=o + 12 * M)["range"] == ["17", "29"]


def test_a_broken_parent_stops_the_chain(env, mod):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    decide(e, 1, P1, A1)
    r1 = json.loads(e.c.runs["1"])
    r1["decision"]["parent"] = "cd" * 32
    r1["decision"]["hash"] = mod._decision_hash(r1["decision"])   # self-consistent, but not chained to run 0
    e.c.runs["1"] = json.dumps(r1, sort_keys=True)
    c = claim(e, pid, at=RUNS[1][1])
    assert c["range"] == ["17", "29"]   # run 0 counts, run 1 does not


def test_a_rewritten_range_before_stops_the_chain(env, mod):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    decide(e, 1, P1, A1)
    r1 = json.loads(e.c.runs["1"])
    r1["decision"]["before"] = ["0", "60"]
    r1["decision"]["hash"] = mod._decision_hash(r1["decision"])
    e.c.runs["1"] = json.dumps(r1, sort_keys=True)
    assert claim(e, pid, at=RUNS[1][1])["range"] == ["17", "29"]


def test_after_a_struck_run_later_runs_chain_from_the_last_good_record(env):
    """Run 0 is struck after its window closed and never decides again; run 1
    then takes GENESIS as its parent and counts on its own."""
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    read(e, 0, P0, A0, at=o + 60 + GAP * M)
    e.hooks.msgs.clear()
    e.vm.warp(iso(RUNS[0][1] + 60))
    e.vm.sender = e.vm._contract_address
    e.c.mark("D", 0, "ab" * 32)
    decide(e, 1, P1, A1)
    d1 = e.c.get_runs()[1]["decision"]
    assert d1["parent"] == "0" * 64 and d1["before"] is None
    c = claim(e, pid, at=RUNS[1][1])
    assert c["range"] == ["26", "32"]
    balanced(e)


def test_overpaying_a_margin_is_refused(env):
    e = env
    r = pay(e, "alice", "offer", "UP", 25, G, 10 * G, 10 * G, "", value=11 * G, at=T0 - 1800)
    assert r["ok"] is False and int(r["credited_back"]) == 11 * G
    pid = pay(e, "alice", "offer", "UP", 25, G, 10 * G, 4 * G, "", value=10 * G, at=T0 - 1800)["id"]
    r2 = pay(e, "bob", "take", pid, value=5 * G, at=T0 - 1700)
    assert r2["ok"] is False and int(r2["credited_back"]) == 5 * G
    balanced(e)


def test_a_live_position_cannot_be_cancelled(env):
    e = env
    pid = open_position(e)
    with pytest.raises(Exception):
        call(e, "cancel", pid, who="alice")
