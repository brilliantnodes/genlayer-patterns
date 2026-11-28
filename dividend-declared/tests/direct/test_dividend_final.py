"""Final check: a change in another clause and a status word in brackets
refuse the line. Fictional values only."""

import pytest

from tests.direct.test_dividend import env, mod, declare, read, answer, page_with  # noqa: F401


@pytest.mark.parametrize("line", [
    "The final dividend of 24.5p per share, record date 27 November 2026, was declared on 1 October; it has since been cancelled.",
    "The final dividend of 24.5p per share, record date 27 November 2026, was declared on 1 October. It has since been cancelled by the Board.",
    "The final dividend of 24.5p per share, record date 27 November 2026, was declared on 1 October; it has since been withdrawn.",
    "The final dividend of 24.5p per share, record date 27 November 2026, was declared on 1 October; it has since been amended.",
    "Final dividend of 24.5p per share (share buyback programme withdrawn), payable on 15 December 2026, record date 27 November 2026.",
    "Final dividend of 24.5p per share (scrip alternative withdrawn), payable on 15 December 2026, record date 27 November 2026.",
    "Final dividend of 24.5p per share (declared), record date 27 November 2026.",
    "Final dividend of 24.5p per share (amended), record date 27 November 2026, will be paid.",
])
def test_refused(env, line):
    declare(env)
    r = read(env, answer(line), page_with(line))
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_STATUS")
