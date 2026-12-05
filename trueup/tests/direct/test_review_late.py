"""Regression tests for the confirmation review's finding 1: a decided run
whose marks arrive late, after close_final has settled on an earlier record
(the grace-period backstop), must not widen the honoured range. A posted
close settles on its parent; nothing after the parent counts."""

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import (G, RUNS, GAP, line, page, answer, read, deliver, decide, claim, call, balanced,
                               open_position, env, mod)  # noqa: F401

P0 = page(line("2.3", "advance estimate", "30 November 2026"))
A0 = answer("CURRENT", "2.3", "advance estimate", "30 November 2026")
P1 = page(line("2.9", "second estimate", "4 December 2026"))
A1 = answer("CURRENT", "2.9", "second estimate", "4 December 2026")
DAY = 86400


def _late_run_1(e):
    """Run 0 decides and counts; run 1 decides 2.9 but its marks are held back."""
    pid = open_position(e)
    decide(e, 0, P0, A0)
    o = RUNS[1][0]
    read(e, 1, P1, A1, at=o + 60)
    assert read(e, 1, P1, A1, at=o + 60 + GAP * 60)["outcome"] == "DECIDED"
    held = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    c = claim(e, pid, at=RUNS[1][1] + 60)
    assert c["range"] == ["17", "29"] and (int(c["cred_up"]), int(c["cred_down"])) == (6 * G, 8 * G)
    r = call(e, "close_final", at=RUNS[2][1] + DAY)        # after the grace period: settles on run 0
    assert r["kind"] == "SILENCE" and r["h"] == "23"
    f = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    return pid, held, f


def _final_paid(e, pid, at):
    c = claim(e, pid, at=at)
    assert c["final"] is True and c["range"] == ["23", "23"]
    assert (int(c["cred_up"]), int(c["cred_down"])) == (9 * G, 11 * G)
    p = e.c.get_position(pid)
    assert not p.get("below")
    t = balanced(e)
    assert int(t["locked"]) == 0


def test_late_marks_after_a_grace_close_never_widen_the_range(env):
    e = env
    pid, held, f = _late_run_1(e)
    e.hooks.msgs.extend(held)
    deliver(e, at=RUNS[2][1] + DAY + 30)                   # run 1's marks arrive before the close's
    hr = e.c.honoured_range()
    assert (hr["lo"], hr["hi"], hr["final"]) == ("17", "29", False)   # not [26, 29]: the close capped the chain
    c = claim(e, pid, at=RUNS[2][1] + DAY + 40)
    assert (int(c["cred_up"]), int(c["cred_down"])) == (6 * G, 8 * G)
    e.hooks.msgs.extend(f)
    deliver(e, at=RUNS[2][1] + DAY + 50)
    _final_paid(e, pid, RUNS[2][1] + DAY + 60)


def test_late_marks_after_the_close_counted_change_nothing(env):
    e = env
    pid, held, f = _late_run_1(e)
    e.hooks.msgs.extend(f)
    deliver(e, at=RUNS[2][1] + DAY + 30)                   # the close counts first
    _final_paid(e, pid, RUNS[2][1] + DAY + 40)
    e.hooks.msgs.extend(held)
    deliver(e, at=RUNS[2][1] + DAY + 50)                   # then run 1's marks: nothing changes
    hr = e.c.honoured_range()
    assert (hr["lo"], hr["hi"], hr["final"]) == ("23", "23", True)
    _final_paid(e, pid, RUNS[2][1] + DAY + 60)


def test_late_marks_after_a_grace_void_count_nothing(env):
    e = env
    pid = open_position(e)
    o = RUNS[0][0]
    read(e, 0, P0, A0, at=o + 60)
    assert read(e, 0, P0, A0, at=o + 60 + GAP * 60)["outcome"] == "DECIDED"
    held = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    r = call(e, "close_final", at=RUNS[2][1] + DAY)        # nothing counted: VOID
    assert r["kind"] == "VOID"
    f = list(e.hooks.msgs)
    e.hooks.msgs.clear()
    e.hooks.msgs.extend(held)
    deliver(e, at=RUNS[2][1] + DAY + 30)                   # run 0's marks arrive late: still nothing counts
    hr = e.c.honoured_range()
    assert (hr["lo"], hr["hi"], hr["void"]) == (None, None, False)
    e.hooks.msgs.extend(f)
    deliver(e, at=RUNS[2][1] + DAY + 50)
    c = claim(e, pid, at=RUNS[2][1] + DAY + 60)
    assert c["void"] is True and (int(c["cred_up"]), int(c["cred_down"])) == (10 * G, 10 * G)
    assert int(balanced(e)["locked"]) == 0
