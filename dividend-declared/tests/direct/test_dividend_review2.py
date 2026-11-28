"""Independent review 2: another dividend's status on the line decides nothing;
real cancellations in the usual wording are read. Fictional values only."""

import pytest

from tests.direct.test_dividend import (  # noqa: F401
    env, mod, declare, read, answer, page_with, call, deliver, claim, no, due, LINE, PAGE, A1, DEPOSIT, PAY, CONFIRM_CLOSE,
)

RD = "27 November 2026"


def full(env, line):
    declare(env)
    return read(env, answer(line), page_with(line))


@pytest.mark.parametrize("line", [
    "Final dividend of 24.5p per share, record date 27 November 2026; last year's special dividend was withdrawn.",
    "Final dividend of 24.5p per share, record date 27 November 2026, unlike the interim dividend, which was cancelled.",
    "Final dividend of 24.5p per share, record date 27 November 2026, follows the interim dividend declared in June.",
    "Final dividend of 24.5p per share, record date 27 November 2026; the special dividend was declared in June.",
])
def test_another_dividends_status_decides_nothing(env, line):
    r = full(env, line)
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_STATUS")


def test_a_cancellation_in_another_clause_refuses_the_line(env):
    # final check: a cancellation in another clause may be this dividend's own ('it has since been cancelled'), so it is never ignored
    line = "The final dividend of 24.5p per share, record date 27 November 2026, will be paid as declared; the special dividend announced in June has been cancelled."
    r = full(env, line)
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_STATUS")


def test_a_declaration_in_another_clause_is_still_ignored(env):
    line = "The final dividend of 24.5p per share, record date 27 November 2026, will be paid; the interim dividend was declared in June."
    assert full(env, line)["status"] == "DECLARED"


@pytest.mark.parametrize("line", [
    "The previously declared final dividend of 24.5p per share (record date 27 November 2026) has been cancelled by the Board and will not be paid.",
    "The Board has decided to cancel the final dividend of 24.5p per share, record date 27 November 2026.",
    "The final dividend of GBP 0.245 per share (record date 27 November 2026) has been withdrawn.",
])
def test_usual_cancellation_wording_is_read(env, line):
    r = full(env, line)
    assert r["status"] == "CANCELLED" and r["decided"] == "CANCELLED"


@pytest.mark.parametrize("line,reason", [
    ("The Board has resolved not to pay the final dividend of 24.5p per share, record date 27 November 2026.", "N2_NEGATION"),
    ("The Company will no longer pay the final dividend of 24.5p per share, record date 27 November 2026.", "N2_NEGATION"),
    ("A final dividend of 24.5p per share is declared, record date 27 November 2026, excluding cancelled treasury shares.", "N2_STATUS"),
])
def test_other_wordings_stay_no_readings(env, line, reason):
    r = full(env, line)
    assert (r["kind"], r["reason"]) == ("NO_READING", reason)


def test_distance_leaves_out_brackets_and_the_amount_span(mod):
    w, skip, brackets = mod._clause_words("the final dividend of 24.5p per ordinary share (record date 27 november 2026) has been cancelled")
    assert [x for x, b in zip(w, brackets) if b] == ["record", "date", "27", "november", "2026"]
    kept = [x for x, k in zip(w, skip) if not k and not any(c.isdigit() for c in x)]
    assert kept == ["the", "final", "dividend", "has", "been", "cancelled"]
    w, skip, _b = mod._clause_words("the dividend of the company was paid")  # 'of' with no amount is kept
    assert not any(skip)


def test_a_declared_line_with_withholding_tax_wording_is_not_declared(env):
    line = "The Board has declared a final dividend of 24.5p per share, record date 27 November 2026, subject to withholding tax."
    assert full(env, line)["kind"] == "NOT_DECLARED"


def test_other_cancelled_at_the_second_reading_pays_the_holders(env):
    declare(env)
    read(env)
    line = "The final dividend of 24.5p per share, record date 27 November 2026, will be paid as declared; the special dividend announced in June has been cancelled."
    r = read(env, answer(line), page_with(line), at=PAY + 60)
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_STATUS")  # refused, so the first reading stands
    assert call(env, "settle", "1", at=CONFIRM_CLOSE)["outcome"] == "PAY_FIRST_STANDS"
    deliver(env)
    assert claim(env, "bob")["credited"] == str(due(DEPOSIT, 600))


def test_a_record_date_label_in_another_clause_decides_nothing(env):
    r = full(env, "The Board has declared a final dividend of 24.5p per share, record date; 27 November 2026.")
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_STATUS")


def test_the_full_page_limit(mod):
    assert mod.FULL_CHARS == 100000 and mod.PAGE_CHARS == 12000


def test_approved_far_from_the_dividend_counts_only_when_it_says_by_whom(mod):
    far = "The final dividend for the year ended 31 December 2025 was approved"
    assert mod._status_of(mod._norm(far + " by shareholders at the annual general meeting")) == "DECLARED"
    assert mod._status_of(mod._norm(far + " in the end")) == "N2_STATUS"
