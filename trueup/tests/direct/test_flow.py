"""The worked example end to end, and the core run rules."""

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import (G, T0, RUNS, GAP, M, line, page, answer, read, deliver, decide, claim, call, pay, balanced,
                               open_position, env, mod)  # noqa: F401

P0 = page(line("2.3", "advance estimate", "30 November 2026"))
A0 = answer("CURRENT", "2.3", "advance estimate", "30 November 2026")
P1 = page(line("2.9", "second estimate", "4 December 2026"))
A1 = answer("CURRENT", "2.9", "second estimate", "4 December 2026")
P2 = page(line("2.8", "revised estimate", "7 December 2026"))
A2 = answer("CURRENT", "2.8", "revised estimate", "7 December 2026")


def floors(e, pid):
    p = e.c.get_position(pid)
    return int(p["floor_up"]), int(p["floor_down"])


def test_worked_example(env):
    e = env
    pid = open_position(e)
    assert floors(e, pid) == (0, 0)
    decide(e, 0, P0, A0)
    r = claim(e, pid, at=RUNS[0][0] + 10 * M)
    assert (int(r["credited_up"]), int(r["credited_down"])) == (6 * G, 8 * G)
    assert r["range"] == ["17", "29"]
    decide(e, 1, P1, A1)
    r = claim(e, pid, at=RUNS[1][0] + 10 * M)
    assert (int(r["cred_up"]), int(r["cred_down"])) == (int(10.5 * G), 8 * G)
    assert r["range"] == ["26", "29"]
    decide(e, 2, P2, A2)
    r = claim(e, pid, at=RUNS[2][0] + 10 * M)
    assert (int(r["cred_up"]), int(r["cred_down"])) == (int(11.5 * G), int(8.5 * G))
    assert r["final"] is True and r["range"] == ["28", "28"]
    balanced(e)
    assert e.c.honoured_range() == {"lo": "28", "hi": "28", "final": True, "void": False, "last_counted_run": 2}
    v = e.c.get_vintages()
    assert [x["raw"] for x in v] == ["23", "29", "28"] and [x["honoured"] for x in v] == ["23", "29", "28"]
    # withdraw everything
    w = call(e, "withdraw", 0, who="alice")
    assert int(w["amount"]) == int(11.5 * G)
    w = call(e, "withdraw", 0, who="bob")
    assert int(w["amount"]) == int(8.5 * G)
    t = balanced(e)
    assert int(t["locked"]) == 0 and int(t["credited"]) == 0


def test_nothing_counts_before_the_marks(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    assert read(e, 0, P0, A0, at=o + 60 + GAP * M)["outcome"] == "DECIDED"
    r = claim(e, pid, at=o + 10 * M)
    assert r["credited_up"] == "0" and r["credited_down"] == "0" and r["range"] is None
    assert e.c.live_range() == {"lo": "17", "hi": "29"}
    # only the decision mark: the pending mark is still missing
    deliver(e, only=lambda name, args: args[0] == "D")
    assert claim(e, pid, at=o + 11 * M)["range"] is None
    deliver(e)
    assert claim(e, pid, at=o + 12 * M)["range"] == ["17", "29"]


def test_seen_twice_needs_the_gap(env):
    e = env
    o = RUNS[0][0]
    assert read(e, 0, P0, A0, at=o + 60)["outcome"] == "PENDING"
    assert read(e, 0, P0, A0, at=o + 60 + GAP * M - 1)["outcome"] == "PENDING"
    assert read(e, 0, P0, A0, at=o + 60 + GAP * M)["outcome"] == "DECIDED"


def test_silent_change_is_flagged_and_moves_nothing(env):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    o = RUNS[1][0]
    silent = page(line("2.4", "advance estimate", "30 November 2026"))
    r = read(e, 1, silent, answer("CURRENT", "2.4", "advance estimate", "30 November 2026"), at=o + 60)
    assert r["class"] == "SILENT_CHANGE" and r["outcome"] == "FLAGGED"
    r = read(e, 1, silent, answer("CURRENT", "2.4", "advance estimate", "30 November 2026"), at=o + 5 * M)
    assert r["outcome"] == "FLAGGED"
    fl = e.c.get_flags(1)
    assert len(fl) == 1 and fl[0]["kind"] == "SILENT_CHANGE" and fl[0]["count"] == 2
    decide(e, 1, P1, A1, start=o + 6 * M)
    assert claim(e, pid, at=o + 20 * M)["range"] == ["26", "29"]


def test_out_of_band_is_capped(env):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    big = page(line("3.4", "second estimate", "4 December 2026"))
    r = decide(e, 1, big, answer("CURRENT", "3.4", "second estimate", "4 December 2026"))
    assert r["honoured"] == "29" and r["range"] == ["26", "29"]
    fl = e.c.get_flags(1)
    assert fl[0]["kind"] == "OUT_OF_BAND" and "excess 5" in fl[0]["note"]
    balanced(e)


def test_skipped_final_run_settles_on_the_last_honoured_figure(env):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    decide(e, 1, P1, A1)
    r = call(e, "close_final", at=RUNS[2][1])
    assert r["kind"] == "SILENCE" and r["h"] == "29"
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + 60)
    assert c["final"] is True and (int(c["cred_up"]), int(c["cred_down"])) == (12 * G, 8 * G)
    balanced(e)


def test_never_published_is_void(env):
    e = env
    pid = open_position(e, m_up=3 * G, m_down=7 * G)
    r = call(e, "close_final", at=RUNS[2][1])
    assert r["kind"] == "VOID"
    assert claim(e, pid, at=RUNS[2][1] + 30)["void"] is False  # not before the mark
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + 60)
    assert c["void"] is True and (int(c["cred_up"]), int(c["cred_down"])) == (3 * G, 7 * G)
    balanced(e)


def test_silence_settles_on_the_honoured_figure_not_the_raw_one(env):
    e = env
    pid = open_position(e)
    decide(e, 0, P0, A0)
    big = page(line("3.4", "second estimate", "4 December 2026"))
    decide(e, 1, big, answer("CURRENT", "3.4", "second estimate", "4 December 2026"))
    r = call(e, "close_final", at=RUNS[2][1])
    assert r["h"] == "29"
    deliver(e)
    c = claim(e, pid, at=RUNS[2][1] + 60)
    assert c["range"] == ["29", "29"] and (int(c["cred_up"]), int(c["cred_down"])) == (12 * G, 8 * G)
