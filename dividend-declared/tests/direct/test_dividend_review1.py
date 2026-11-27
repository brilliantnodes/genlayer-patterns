"""Independent review 1: every probe line the reviewer reported, as a test.
Fictional company, ISINs and figures only.
"""

import pytest

from tests.direct.test_dividend import (  # noqa: F401
    env, mod, declare, read, answer, page_with, call, deliver, claim, state, terms, due, no,
    LINE, PAGE, COMPANY, ISIN, OTHER_CLASS, A1, DEPOSIT, PAY, CONFIRM_CLOSE, HISTORY, HIST_LINE,
)

REC = "record date 27 November 2026"


def st(mod, line):
    return mod._status_of(mod._norm(line))


# 1. future and conditional wording is not a declaration
@pytest.mark.parametrize("line", [
    "A final dividend of 24.5p per share will be declared at the AGM",
    "A final dividend of 24.5p per share is to be declared at the general meeting",
    "A final dividend of 24.5p per share shall be declared at the meeting",
    "The Board will declare a final dividend of 24.5p per share",
    "A final dividend of 24.5p per share may be declared",
    "The Board might declare a final dividend of 24.5p per share",
    "The Board could declare a final dividend of 24.5p per share",
    "The Board would declare a final dividend of 24.5p per share",
    "The Board plans to declare a final dividend of 24.5p per share",
    "The Board plan is to declare a final dividend",
    "A planned final dividend of 24.5p per share was declared",
    "It is intended that the final dividend of 24.5p per share will be paid",
    "It is the Board's intention to declare a final dividend",
    "An anticipated final dividend of 24.5p per share will be paid",
    "The Board anticipates that the final dividend will be paid",
    "We expect the final dividend to be declared",
    "The forecast final dividend of 24.5p per share will be paid",
    "A final dividend of 24.5p per share, payable once approved",
    "A final dividend of 24.5p per share, pending approval, will be paid",
    "A final dividend of 24.5p per share is declared, conditional on completion of the sale",
    "The final dividend is conditionally declared",
    "A final dividend of 24.5p per share is declared, provided that the resolution passes",
    "The final dividend will be paid when approved",
    "The final dividend will be paid upon approval",
    "A final dividend of 24.5p per share is declared, subject to the passing of resolution 3",
    "The final dividend of 24.5p per share is declared if the merger completes",
])
def test_future_and_conditional_wording_is_not_declared(mod, line):
    assert st(mod, line) == "PROPOSED"


@pytest.mark.parametrize("line", [
    "The final dividend of 24.5p per share was declared but has been postponed",
    "The declared final dividend has been suspended",
    "Payment of the declared final dividend is deferred",
    "The declared final dividend is delayed",
    "The declared final dividend is on hold",
])
def test_postponed_suspended_deferred_decide_nothing(mod, line):
    assert st(mod, line) == "N2_STATUS"


@pytest.mark.parametrize("line", ["The final dividend was declared, record date 27 May 2026", "The final dividend was declared, record date May 27, 2026"])
def test_may_next_to_a_number_is_the_month(mod, line):
    assert st(mod, line) == "DECLARED"


def test_will_be_declared_reads_not_declared_then_lapses(env):
    declare(env)
    line = f"A final dividend of 24.5p per share will be declared at the general meeting and paid to shareholders on the register on 27 November 2026."
    assert read(env, answer(line), page_with(line))["kind"] == "NOT_DECLARED"
    assert call(env, "settle", "1", at=PAY)["outcome"] == "LAPSED"


# 2. a cancellation word counts only for a plain cancellation of the dividend
@pytest.mark.parametrize("line,want", [
    ("The final dividend has not been cancelled", "N2_NEGATION"),
    ("The final dividend has not been withdrawn", "N2_NEGATION"),
    ("There is no cancellation of the final dividend", "N2_NEGATION"),
    ("The final dividend will be cancelled if the merger completes", "N2_STATUS"),
    ("The final dividend may be withdrawn", "N2_STATUS"),
    ("Final dividend of 24.5p per share; the share buyback programme has been withdrawn", "N2_STATUS"),
    ("The Board has withdrawn the share buyback programme, record date 27 November 2026", "N2_STATUS"),
    ("A final dividend of 24.5p per share is declared, excluding cancelled treasury shares", "N2_STATUS"),
    ("Final dividend of 24.5p per share declared; last year's special dividend was withdrawn", "N2_STATUS"),
    ("The final dividend has been cancelled and will not be paid", "CANCELLED"),
    ("The final dividend has been withdrawn by the Board", "CANCELLED"),
])
def test_cancellation_rules(mod, line, want):
    assert st(mod, line) == want


def test_not_cancelled_at_the_second_reading_pays_the_holders(env):
    declare(env)
    read(env)
    line = f"The final dividend of 24.5p per share has not been cancelled and will be paid to shareholders on the register on 27 November 2026."
    r = read(env, answer(line), page_with(line), at=PAY + 60)
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_NEGATION")
    assert call(env, "settle", "1", at=CONFIRM_CLOSE)["outcome"] == "PAY_FIRST_STANDS"
    deliver(env)
    assert claim(env, "bob")["credited"] == str(due(DEPOSIT, 600))


# 3. a status word in another clause, or far from the dividend, does not decide
@pytest.mark.parametrize("line,want", [
    ("Final dividend of 24.5p per share; the accounts were approved by the Board", "N2_STATUS"),
    ("Final dividend of 24.5p per share. The accounts were approved by shareholders", "N2_STATUS"),
    ("A final dividend of 24.5p per share for the financial year that ended on the last day of the period under review was declared", "N2_STATUS"),
    ("The final dividend of 24.5p per share was approved by shareholders at the annual general meeting", "DECLARED"),
    ("The final dividend of 24.5p per share and the accounts were approved at the general meeting", "DECLARED"),
    ("Final dividend 2026 | declared | 24.5p per share", "DECLARED"),
])
def test_status_words_must_be_near_the_dividend(mod, line, want):
    assert st(mod, line) == want


def test_a_full_stop_in_a_number_or_abbreviation_does_not_end_the_clause(mod):
    assert mod._clauses("dividend no. 47 of 24.5p; nov. 27") == ["dividend no. 47 of 24.5p", " nov. 27"]
    assert st(mod, "Dividend No. 47 of 24.5p per share declared") == "DECLARED"


# 4. a page that also shows another share class
def test_another_class_on_the_page_needs_our_isin_on_the_line(env):
    declare(env)
    b_line = "The Board has declared a final dividend on the B shares of 24.5p per share, record date 27 November 2026."
    page = PAGE.replace(LINE, b_line) + f"B shares: ISIN {OTHER_CLASS}\n"
    no(env, answer(b_line), page, "N1_WRONG_PAGE")
    ours = f"The Board has declared a final dividend on the A shares ({ISIN}) of 24.5p per share, record date 27 November 2026."
    page2 = PAGE.replace(LINE, ours) + f"B shares: ISIN {OTHER_CLASS}\n"
    assert read(env, answer(ours), page2)["status"] == "DECLARED"


# 5. a number stated per share counts as an amount even with no currency
def test_an_unmarked_per_share_figure_counts_so_no_copy_chooses(env):
    declare(env)
    line = "The Board has declared a final dividend of 24.5 per share (2025: 22.0p), record date 27 November 2026."
    no(env, answer(line, "24.5"), page_with(line), "N2_AMOUNT")
    no(env, answer(line, "22.0p"), page_with(line), "N2_AMOUNT")
    alone = "The Board has declared a final dividend of 24.5 per share, record date 27 November 2026."
    no(env, answer(alone, "24.5"), page_with(alone), "N2_CURRENCY")


def test_dps_counts_as_an_amount(mod):
    toks = mod._money(mod._norm("final dividend dps 24.5 and 24.5p per share"), {"decimal_separator": ".", "thousands_separator": ",", "decimals": 1})
    assert len(toks) == 2


# 6. the record date is a whole token
def test_a_record_date_inside_another_date_is_refused(env):
    declare(env, terms(record_date="2026-12-07", record_time="2026-12-07 17:00"))
    line = "The Board has declared a final dividend of 24.5p per share, record date 17 December 2026."
    no(env, answer(line, record_date="7 December 2026"), page_with(line), "N2_RECORD_DATE")
    ok = line.replace("17 December", "7 December")
    assert read(env, answer(ok, record_date="7 December 2026"), page_with(ok))["kind"] == "READ"


def test_labelled_needs_a_whole_date(mod):
    assert mod._labelled("record date 7 november 2026", "7 november 2026")
    assert not mod._labelled("record date 17 november 2026", "7 november 2026")
    assert not mod._labelled("record date 127 november 2026", "27 november 2026")


# 7. code checks the whole page, not only what the model sees
def test_a_restated_row_past_the_model_cut_still_refuses(env, mod):
    declare(env)
    filler = "".join(f"Note {i}: general information about the company and its tea estates.\n" for i in range(250))
    assert len(PAGE + filler) > mod.PAGE_CHARS
    restated = "Final dividend 2026 (restated) | declared | 20.0p per share | record date 27 November 2026\n"
    no(env, answer(), PAGE + filler + restated, "N2_TWO_ROWS")
    assert read(env, answer(), PAGE + filler)["status"] == "DECLARED"


def test_a_page_longer_than_the_full_limit_is_refused(env, mod):
    declare(env)
    big = PAGE + ("x" * 99 + "\n") * (mod.FULL_CHARS // 100 + 10)
    no(env, answer(), big, "N2_FORMAT")


# 9. anything unexpected while interpreting is a no reading, never a failed transaction
def test_an_error_while_interpreting_is_a_no_reading(env, mod, monkeypatch):
    declare(env)

    def boom(*a, **k):
        raise KeyError("unexpected")

    monkeypatch.setattr(mod, "_interpret", boom)
    no(env, answer(), PAGE, "N2_FORMAT")


def test_a_line_naming_our_isin_and_another_class_is_refused(env):
    declare(env)
    both = f"The Board has declared a final dividend on the A shares ({ISIN}) and the B shares ({OTHER_CLASS}) of 24.5p per share, record date 27 November 2026."
    no(env, answer(both), page_with(both), "N1_WRONG_PAGE")


def test_a_negation_well_before_the_cancellation_word_does_not_block_it(mod):
    assert st(mod, "No change to the record date or the timetable: the final dividend has been cancelled") == "CANCELLED"
    assert st(mod, "The final dividend has not been cancelled") == "N2_NEGATION"
