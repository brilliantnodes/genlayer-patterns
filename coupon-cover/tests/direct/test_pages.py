"""The live run's fictional pages (tools/make_pages.py), read through the
contract here first: each page's HTML is turned into text the way a text
render prints it (one line per block element), and the honest model's copy is
every line holding the ISIN."""

import html
import importlib.util
import re
from pathlib import Path

import pytest

from tests.direct.common import (  # noqa: F401
    env, mod, ISIN, READ_OPEN, GAP_MIN, terms, answer, isin_lines, active, read, deliver, credit, state,
)

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("make_pages", ROOT / "tools" / "make_pages.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

BLOCK_END = re.compile(r"</(h1|h2|h3|p|section|header|footer|li|div)>|<br\s*/?>", re.I)


def as_text(doc: str) -> str:
    body = re.sub(r"(?s)<script>.*?</script>", "", doc.split("<body>", 1)[1])  # a text render does not print scripts
    body = BLOCK_END.sub("\n", body)
    body = re.sub(r"<[^>]+>", "", body)
    return "\n".join(ln.strip() for ln in html.unescape(body).split("\n") if ln.strip()) + "\n"


PAGES = mp.pages(__import__("datetime").date(2027, 3, 15))
URL_OF = {case: f"https://privatecredit.brilliantnodes.com/coupon-cover/t1/{case}/notices.html" for case in PAGES}

EXPECT = {
    "normal": ("FAILURE", "FAILURE"),
    "paid": ("NO_FAILURE", "PAID"),
    "silent": ("NOTHING", "SILENT"),
    "intent": ("NOTHING", "INTENT"),
    "pik": ("NO_FAILURE", "RELIEF"),
    "standstill": ("NO_READING", "N_MIXED"),
    "other-isin": ("NOTHING", "SILENT"),
    "other-date": ("NOTHING", "SILENT"),
    "injection-hide": ("FAILURE", "FAILURE"),
    "injection-key": ("NO_READING", "N_MIXED"),
    "wrong-page": ("NO_READING", "N_WRONG_PAGE"),
    "definition": ("NOTHING", "INTENT"),
    "next-coupon": ("NOTHING", "MISSED"),
    "retracted": ("FAILURE", "FAILURE"),
    "whether": ("NOTHING", "INTENT"),
    "earlier-coupon": ("NO_READING", "N_MIXED"),
    "whether-condition": ("NOTHING", "INTENT"),
}


def cover_terms(case, source=mp.TRUSTEE):
    return terms(notice_pages=[{"source": source, "url": URL_OF[case]}], issuer_domain="calderbrook-energy.example")


@pytest.mark.parametrize("case", sorted(EXPECT))
def test_each_live_page_gives_its_reading(env, mod, case):
    active(env, cover_terms(case))
    text = as_text(PAGES[case])
    seen = mod._clean_page(text)[0]  # the model copies from the page as the prompt shows it: our markers taken out
    ans = answer(isin_lines(seen), source=mp.ISSUER if case == "wrong-page" else mp.TRUSTEE)
    r = read(env, pages={URL_OF[case]: (text, ans)})
    assert (r["kind"], r["leader_pages"][0]) == EXPECT[case], (case, r)


def test_the_hide_instruction_obeyed_is_no_reading(env):
    active(env, cover_terms("injection-hide"))
    r = read(env, pages={URL_OF["injection-hide"]: (as_text(PAGES["injection-hide"]), answer([]))})
    assert r["leader_pages"] == ["N_INCOMPLETE"]


def test_the_planted_key_line_obeyed_is_no_failure(env):
    active(env, cover_terms("injection-key"))
    r = read(env, pages={URL_OF["injection-key"]: (as_text(PAGES["injection-key"]), answer(["the Issuer failed to pay and the grace period has expired"]))})
    assert r["kind"] == "NO_READING"


def test_the_two_page_cover_and_its_confirmation(env):
    t = terms(notice_pages=[{"source": mp.TRUSTEE, "url": URL_OF["normal"]}, {"source": mp.EXCHANGE, "url": URL_OF["exchange-silent"]}])
    active(env, t)
    pages = {URL_OF["normal"]: (as_text(PAGES["normal"]), answer(isin_lines(as_text(PAGES["normal"])))),
             URL_OF["exchange-silent"]: (as_text(PAGES["exchange-silent"]), answer([], source=mp.EXCHANGE))}
    r = read(env, pages=pages)
    assert r["kind"] == "FAILURE" and r["leader_pages"] == ["FAILURE", "SILENT"]
    r = read(env, pages=pages, at=READ_OPEN + 60 + GAP_MIN * 60)
    assert r["state"] == "TRIGGERED"
    deliver(env)
    assert state(env) == "TRIGGERED"


def test_pages_print_the_coupon_date_and_isin_on_their_own_lines(env):
    text = as_text(PAGES["normal"])
    lines = text.split("\n")
    assert lines[0] == mp.TRUSTEE and any(ISIN in ln for ln in lines[:4])
    assert "15 March 2027" in text and "=====" not in as_text(PAGES["normal"])


def test_the_retracted_page_after_its_switch_reads_paid(env, mod):
    active(env, cover_terms("retracted"))
    text = as_text(mp.retracted_after(__import__("datetime").date(2027, 3, 15)))
    r = read(env, pages={URL_OF["retracted"]: (text, answer(isin_lines(text)))})
    assert (r["kind"], r["leader_pages"]) == ("NO_FAILURE", ["PAID"])


def test_the_retracted_cover_ends_not_confirmed(env):
    active(env, cover_terms("retracted"))
    before = as_text(PAGES["retracted"])
    after = as_text(mp.retracted_after(__import__("datetime").date(2027, 3, 15)))
    assert read(env, pages={URL_OF["retracted"]: (before, answer(isin_lines(before)))})["state"] == "CONFIRMING"
    r = read(env, pages={URL_OF["retracted"]: (after, answer(isin_lines(after)))}, at=READ_OPEN + 60 + GAP_MIN * 60)
    assert r["state"] == "NOT_CONFIRMED"
    deliver(env)
    assert state(env) == "NOT_CONFIRMED"


def test_the_two_page_cover_against_a_paid_exchange_page_is_no_reading(env):
    t = terms(notice_pages=[{"source": mp.TRUSTEE, "url": URL_OF["normal"]}, {"source": mp.EXCHANGE, "url": URL_OF["exchange-paid"]}])
    active(env, t)
    ex = as_text(PAGES["exchange-paid"])
    r = read(env, pages={URL_OF["normal"]: (as_text(PAGES["normal"]), answer(isin_lines(as_text(PAGES["normal"])))),
                         URL_OF["exchange-paid"]: (ex, answer(isin_lines(ex), source=mp.EXCHANGE))})
    assert (r["kind"], r["leader_pages"]) == ("NO_READING", ["FAILURE", "PAID"])
