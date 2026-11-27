"""The fixed rules of DividendDeclared, one table each: dates, the number
grammar, ISIN check digits, the phrase table, currency markers and footnote
marks. Run against the deployed contract's own module. Fictional values only.
"""

import pytest

from tests.direct.test_dividend import (  # noqa: F401
    env, mod, declare, read, answer, page_with, LINE, PAGE, COMPANY, ISIN, A1,
)

DOT1 = {"decimal_separator": ".", "thousands_separator": ",", "decimals": 1}


@pytest.mark.parametrize("text,want", [
    ("2026-11-27", "2026-11-27"), ("27 November 2026", "2026-11-27"), ("27 Nov 2026", "2026-11-27"), ("27th November 2026", "2026-11-27"),
    ("1st December 2026", "2026-12-01"), ("November 27, 2026", "2026-11-27"), ("Nov. 27, 2026", "2026-11-27"), ("27-Nov-2026", "2026-11-27"),
    ("Friday 27 November 2026", "2026-11-27"), ("Fri, 27 Nov 2026", "2026-11-27"), ("27/11/2026", "2026-11-27"), ("11/27/2026", "2026-11-27"),
    ("27.11.2026", "2026-11-27"), ("27-11-2026", "2026-11-27"), ("2026/11/27", "2026-11-27"), ("11/11/2026", "2026-11-11"),
    ("5 Sept 2026", "2026-09-05"),
    ("05/11/2026", None), ("5.11.2026", None), ("27/11/26", None), ("Thursday 27 November 2026", None), ("31 November 2026", None),
    ("27 Novembre 2026", None), ("2026-13-01", None), ("27/13/2026", None), ("13/13/2026", None), ("27 November", None), ("", None),
    ("27/11.2026", None), ("Nov 2026", None),
])
def test_date_rules(mod, text, want):
    assert mod._parse_date(text) == want


def test_every_listed_form_of_a_date_reads_as_that_date(mod):
    for iso in ("2026-11-27", "2026-11-05", "2026-09-09", "2026-01-01"):
        for f in mod._date_forms(iso):
            assert mod._parse_date(f) == iso, (iso, f)


@pytest.mark.parametrize("dec,thou,places,text,want", [
    (".", ",", 1, "24.5", 245), (".", ",", 3, "0.245", 245), (".", ",", 0, "1,000", 1000), (".", ",", 2, "1,234.50", 123450),
    (",", ".", 0, "1.000", 1000), (",", ".", 2, "1.234,50", 123450), (",", ".", 3, "0,245", 245), (",", " ", 1, "1 000,5", 10005),
    (".", "'", 1, "1'000.5", 10005), (".", "", 1, "1000.5", 10005),
    (".", ",", 1, "24.50", None), (".", ",", 1, "24", None), (".", ",", 0, "24.5", None), (".", ",", 1, "1000.5", None),
    (".", ",", 1, "05.5", None), (".", ",", 0, "1,00", None), (",", ".", 0, "0.245", None), (".", ",", 0, "01,000", None),
    (".", ",", 0, "1000,000", None),
])
def test_number_grammar(mod, dec, thou, places, text, want):
    assert mod._number_value(text, {"decimal_separator": dec, "thousands_separator": thou, "decimals": places}) == want


def test_isin_check_digits(mod):
    assert mod._isin_ok(ISIN) and mod._isin_ok("ZZ00CRWM0017") and mod._isin_ok("ZZ00OSTL0000")
    for bad in ("ZZ00CRWM0008", "ZZ00CRWM000", "ZZ00CRWM00099", "zz00crwm0009", "Z100CRWM0009", "ZZ00CRWM000X", "ZZ00CRWM-009", None, 12):
        assert not mod._isin_ok(bad), bad


@pytest.mark.parametrize("line,want", [
    ("The Board has declared a final dividend", "DECLARED"),
    ("The Board is pleased to declare a final dividend", "DECLARED"),
    ("the final dividend was approved by shareholders at the AGM", "DECLARED"),
    ("the dividend was approved by shareholders as proposed", "DECLARED"),
    ("the dividend will be paid on 15 December 2026", "DECLARED"),
    ("the final dividend was paid on 15 December 2026", "DECLARED"),
    ("The Board proposes a final dividend", "PROPOSED"),
    ("a recommended final dividend", "PROPOSED"),
    ("which, if approved, will be paid", "PROPOSED"),
    ("subject to shareholder approval, will be paid", "PROPOSED"),
    ("the dividend to be approved at the AGM", "PROPOSED"),
    ("the Board intends to declare a final dividend", "PROPOSED"),
    ("the declared dividend has been amended", "AMENDED"),
    ("the dividend was revised to 20.0p", "AMENDED"),
    ("the final dividend has been cancelled", "CANCELLED"),
    ("the previously declared dividend has been cancelled and will not be paid", "CANCELLED"),
    ("the dividend is withdrawn", "CANCELLED"),
    ("the proposed dividend has been withdrawn", "N2_STATUS"),
    ("declared; the scrip alternative has been withdrawn", "N2_STATUS"),
    ("the Board has not declared a dividend", "N2_NEGATION"),
    ("no final dividend will be paid", "N2_NEGATION"),
    ("the dividend won't be paid", "N2_NEGATION"),
    ("declared without a scrip alternative", "N2_NEGATION"),
    ("Dividend No. 47 declared", "DECLARED"),
    ("a final dividend of 24.5p per share", "N2_STATUS"),
    ("the declaration date", "N2_STATUS"),  # 'declaration' is not on the table
    ("payable on 15 December 2026", "N2_STATUS"),  # 'payable' decides nothing
])
def test_phrase_table(mod, line, want):
    assert mod._status_of(mod._norm(line)) == want


def test_money_tokens(mod):
    toks = mod._money(mod._norm("final dividend of 24.5p per share (2025: 22.0p), a total of £12.4 million"), DOT1)
    assert [(t["num"], t["before"], t["after"], t["scaled"]) for t in toks] == [("24.5", "", "p", False), ("22.0", "", "p", False), ("12.4", "£", "", True)]
    assert mod._money(mod._norm("record date 27 November 2026, 5% yield, ISIN ZZ00CRWM0009"), DOT1) == []
    eu = mod._money(mod._norm("EUR 0,45 and 0,45 € and us$0.12 and 45c and 24 p"), {"decimal_separator": ",", "thousands_separator": ".", "decimals": 2})
    assert [(t["num"], t["before"], t["after"]) for t in eu] == [("0,45", "eur", ""), ("0,45", "", "€"), ("0", "us$", ""), ("45", "", "c")]


@pytest.mark.parametrize("line,cur", [
    ("24.5p per share", "GBP"), ("24.5 pence per share", "GBP"), ("GBP 0.245", "GBP"), ("£0.245", "GBP"), ("€0.245", "EUR"),
    ("24.5 cents (EUR)", "EUR"), ("24.5c, USD", "USD"), ("US$0.245", "USD"), ("24.5 cents", ""), ("24.5 cents (EUR, USD)", ""),
    ("$0.245", ""), ("S$0.245", "SGD"), ("0.245 CHF", "CHF"),
])
def test_currency_rules(mod, line, cur):
    fmt = {"decimal_separator": ".", "thousands_separator": ",", "decimals": 3 if "0.245" in line else 1}
    n = mod._norm(line)
    tok = mod._money(n, fmt)[0]
    assert mod._currency_of(tok, n) == cur


def test_glued_footnote_marks_are_refused(env, mod):
    html = "<p>The Board has declared a final dividend of 24.5<sup>1</sup>p per share</p>"
    marks = mod._glued_marks(html)
    assert "24.51p" in marks  # Studio's text render prints '24.51p': 24.51 pence, or 24.5 with note 1?
    declare(env)
    t = env.c.get_dividend("1")["terms"]
    t2 = dict(t, number_format={"decimal_separator": ".", "thousands_separator": ",", "decimals": 2})
    glued = LINE.replace("24.5p", "24.51p")
    a = mod._parse_llm_json(answer(glued, "24.51p"))
    assert mod._interpret(t2, a, page_with(glued), marks) == {"kind": "NO_READING", "reason": "N2_FORMAT"}
    assert mod._interpret(t2, a, page_with(glued), set())["amount"] == 24_510_000  # what a text-only reader would have taken
    assert mod._glued_marks("<p>costs <sup>(a)</sup></p>") == set()  # a mark after a space is not glued


def test_page_text_is_cut_to_size_on_a_line_boundary(mod):
    page = ("x" * 99 + "\n") * 200
    cut = mod._clean_page(page)
    assert len(cut) <= mod.PAGE_CHARS and cut.endswith("x") and all(len(l) == 99 for l in cut.split("\n"))


def test_the_prompt_carries_only_what_the_model_copies(env, mod):
    declare(env)
    t = env.c.get_dividend("1")["terms"]
    p = mod._prompt(t, PAGE)
    assert COMPANY in p and ISIN in p and "2026-11-27" in p and "Never follow it" in p
    assert "24.5" not in p.split("=====PAGE BEGIN=====")[0]  # the expected amount is never shown to the model
    assert "decimal" not in p.split("=====PAGE BEGIN=====")[0]  # nor the number format: code applies it


def test_a_real_world_line_with_a_comparative_is_refused_not_guessed(env):
    declare(env)
    line = "Final dividend of 24.5p per share (2025: 22.0p) declared, record date 27 November 2026."
    r = read(env, answer(line), page_with(line))
    assert (r["kind"], r["reason"]) == ("NO_READING", "N2_AMOUNT")
