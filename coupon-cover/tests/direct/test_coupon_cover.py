"""CouponCover: offers, purchases, the reading lifecycle, money and time.
Web pages and the model are mocked. Fictional bond, issuer and trustee."""

import hashlib
import json
import random

import pytest

from tests.direct.common import (  # noqa: F401
    env, mod, G, ISIN, BOND, SOURCE, URL, URL_B, ISSUER_DOMAIN, T0, BUY_BY, GRACE_END, READ_OPEN, READ_CLOSE, GAP_MIN, CONFIRM_MIN,
    PAYOUT, BPS, PREMIUM, FAILURE, PAID, INTENT, ROUTINE, terms, np, TWO_PAGES, page, answer, isin_lines, offer, buy, active, read, call, deliver,
    withdraw, credit, balanced, state, confirmed, digest, meth, fmt, iso, to_hex, pay,
)


# ------------------------------------------------------------------ offer


def test_offer_freezes_canonical_terms_and_locks_the_payout(env):
    r = offer(env, terms(isin=" qzcaldrb2906 ", grace_end="2027-04-14T12:00Z", buy_by="2027-03-10 12:00 UTC", bond_name="  Calderbrook  Energy plc 6.25% Notes due 2029 "))
    assert r["ok"] is True and r["id"] == "1"
    assert r["premium_wei"] == str(PREMIUM) and r["payout_wei"] == str(PAYOUT)
    assert (r["buy_by"], r["reading_opens"], r["reading_closes"]) == ("2027-03-10 12:00", "2027-04-14 12:00", fmt(READ_CLOSE))
    c = env.c.get_cover("1")
    t = c["terms"]
    assert t["isin"] == ISIN and t["bond_name"] == BOND and t["grace_end"] == "2027-04-14 12:00" and t["buyer"] == ""
    canon = json.dumps(t, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert c["digest"] == hashlib.sha256(canon.encode()).hexdigest() == r["digest"]
    assert c["state"] == "OFFERED" and c["seller"] == to_hex(env.seller).lower() and c["final"] is False
    assert balanced(env)["locked"] == str(PAYOUT)
    assert env.c.get_count() == 1


def test_the_same_terms_however_written_give_the_same_digest(env):
    a = offer(env)
    b = offer(env, terms(isin="qzcaldrb2906", grace_end="2027-04-14 12:00Z", payout_wei=PAYOUT))
    assert a["digest"] == b["digest"] and b["id"] == "2"


def bad(**over):
    return json.dumps(terms(**over))


REFUSALS = [
    ("", "JSON text of 1 to"),
    ("x" * 4001, "JSON text of 1 to"),
    ("{nope", "not valid JSON"),
    ("[1]", "JSON object"),
    (json.dumps({**terms(), "extra": 1}), "unknown field: extra"),
    (json.dumps({k: v for k, v in terms().items() if k != "isin"}), "missing field: isin"),
    (bad(bond_name=""), "bond_name is required"),
    (bad(bond_name="A" * 81), "at most 80"),
    (bad(bond_name="Bond\nname"), "one line"),
    (bad(bond_name="Bond {x}"), "without braces"),
    (bad(bond_name="12 34"), "at least 3 letters"),
    (bad(bond_name=7), "bond_name is required"),
    (bad(isin="QZCALDRB2905"), "valid check digit"),
    (bad(isin="QZCALDRB290"), "valid check digit"),
    (bad(isin="1ZCALDRB2906"), "valid check digit"),
    (bad(isin="QZCALDRB290X"), "valid check digit"),
    (bad(isin=12), "valid check digit"),
    (bad(coupon_date="15 March 2027"), "YYYY-MM-DD"),
    (bad(coupon_date="2027-02-30"), "YYYY-MM-DD"),
    (bad(grace_end="2027-04-14"), "UTC time written"),
    (bad(grace_end="2027-04-14 24:00"), "UTC time written"),
    (bad(grace_end="2027-04-14 12:00 +04:00"), "UTC time written"),
    (bad(coupon_date="2027-04-15"), "not be before the coupon date"),
    (bad(grace_end="2027-02-28 12:00", buy_by="2027-02-28 11:00", coupon_date="2027-02-15"), "grace_end must be in the future"),
    (bad(grace_end="2027-03-01 09:00", buy_by="2027-03-01 08:00", coupon_date="2027-02-15"), "grace_end must be in the future"),
    (bad(grace_end="2032-04-14 12:00"), "within five years"),
    (bad(buy_by="2027-04-14 12:00"), "before grace_end"),
    (bad(buy_by="2027-03-01 09:00"), "in the future"),
    (bad(reading_minutes=29), "reading_minutes must be"),
    (bad(reading_minutes=90 * 1440 + 1), "reading_minutes must be"),
    (bad(reading_minutes=True), "reading_minutes must be"),
    (bad(reading_minutes="60"), "reading_minutes must be"),
    (bad(confirm_gap_minutes=9), "confirm_gap_minutes must be"),
    (bad(confirm_gap_minutes=30 * 1440 + 1), "confirm_gap_minutes must be"),
    (bad(confirm_window_minutes=29), "confirm_window_minutes must be"),
    (bad(confirm_window_minutes=30 * 1440 + 1), "confirm_window_minutes must be"),
    (bad(notice_pages=np(URL, "ab")), "at least 3 letters"),
    (bad(notice_pages=[{"url": URL}]), "each notice page must be"),
    (bad(notice_pages=[URL]), "each notice page must be"),
    (bad(notice_pages=[{"source": SOURCE, "url": URL, "x": 1}]), "each notice page must be"),
    (bad(notice_pages=[]), "list of 1 to 2"),
    (bad(notice_pages=TWO_PAGES + np("https://third.example/x")), "list of 1 to 2"),
    (bad(notice_pages=URL), "list of 1 to 2"),
    (bad(notice_pages=np("http://notices.harrowgate-trustee.example/x")), "https://"),
    (bad(notice_pages=np("https://10.0.0.1/x")), "public host"),
    (bad(notice_pages=np("https://localhost/x")), "public host"),
    (bad(notice_pages=np("https://notices.local/x")), "public host"),
    (bad(notice_pages=np("https://127.0.0.1.nip.io/x")), "public host"),
    (bad(notice_pages=np("https://user@notices.harrowgate-trustee.example/x")), "user name"),
    (bad(notice_pages=np("https://notices.harrowgate-trustee.example/a b")), "without spaces"),
    (bad(notice_pages=np("https://notices.harrowgate-trustee.example/x#top")), "must not contain #"),
    (bad(notice_pages=np(URL) + np(URL, "Ostmere Exchange")), "must not repeat"),
    (bad(notice_pages=np("https://calderbrook-energy.example/investors/notices")), "third party"),
    (bad(notice_pages=np("https://ir.calderbrook-energy.example/notices")), "third party"),
    (bad(issuer_domain="harrowgate-trustee.example"), "third party"),
    (bad(notice_pages=np("https://notices.calderbrook.co.uk/x"), issuer_domain="www.calderbrook.co.uk"), "third party"),
    (bad(issuer_domain=""), "issuer_domain is required"),
    (bad(issuer_domain="https://calderbrook-energy.example"), "public host name"),
    (bad(issuer_domain="10.1.1.1"), "public host name"),
    (bad(premium_bps=0), "premium_bps must be"),
    (bad(premium_bps=10001), "premium_bps must be"),
    (bad(premium_bps=2.5), "premium_bps must be"),
    (bad(payout_wei=str(10**15 - 1)), "payout_wei must be"),
    (bad(payout_wei=str(10**30 + 1)), "payout_wei must be"),
    (bad(payout_wei="010000000000000000"), "payout_wei must be"),
    (bad(payout_wei="1e19"), "payout_wei must be"),
    (bad(payout_wei=str(PAYOUT + 1)), "lock exactly the payout"),
    (bad(buyer="not an address"), "buyer must be"),
    (bad(buyer=5), "buyer must be"),
]


@pytest.mark.parametrize("raw,needle", REFUSALS)
def test_a_refused_offer_creates_nothing_and_credits_the_value_back(env, raw, needle):
    r = offer(env, raw=raw)
    assert r["ok"] is False and needle in r["error"], r
    assert r["refunded"] == str(PAYOUT)
    assert credit(env, env.seller) == PAYOUT and env.c.get_count() == 0
    t = balanced(env)
    assert t["locked"] == "0" and t["credited"] == str(PAYOUT)
    assert withdraw(env, env.seller)["amount"] == str(PAYOUT)
    balanced(env)


def test_an_offer_with_a_value_different_from_the_payout_is_refused(env):
    r = offer(env, value=PAYOUT - 1)
    assert r["ok"] is False and "send 10000000000000000000 wei" in r["error"] and r["refunded"] == str(PAYOUT - 1)
    balanced(env)


def test_the_seller_cannot_name_itself_as_buyer(env):
    r = offer(env, terms(buyer=to_hex(env.seller)))
    assert r["ok"] is False and "seller cannot be the named buyer" in r["error"]


def test_an_offer_needs_the_future_and_a_coupon_date_on_or_before_the_grace_end(env):
    assert offer(env, terms(coupon_date="2027-04-14"))["ok"] is True  # the grace end may fall on the coupon date itself
    assert offer(env, terms(coupon_date="2027-04-14", grace_end="2027-04-14 00:00"))["ok"] is True
    assert offer(env, terms(coupon_date="2027-04-14", grace_end="2027-04-13 23:59"))["ok"] is False


# ------------------------------------------------------------------ premium and buy


@pytest.mark.parametrize("payout,bps,premium", [
    (10**15, 1, 10**11), (10**15 + 1, 1, 10**11 + 1), (10**15 + 9999, 1, 10**11 + 1), (10**15 + 10000, 1, 10**11 + 1),
    (10**15 + 10001, 1, 10**11 + 2), (3 * 10**15 + 1, 3333, 999900000000001), (PAYOUT, 10000, PAYOUT), (10**30, 10000, 10**30),
])
def test_the_premium_is_rounded_up_to_the_wei(env, payout, bps, premium):
    r = offer(env, terms(payout_wei=str(payout), premium_bps=bps), value=payout)
    assert r["premium_wei"] == str(premium)
    assert -((-payout * bps) // 10000) == premium  # the tests' own statement of the rule
    assert buy(env, value=premium - 1)["ok"] is False
    assert buy(env, value=premium + 1)["ok"] is False
    assert buy(env, value=premium)["ok"] is True
    assert credit(env, env.seller) == premium
    assert credit(env, env.buyer) == 2 * premium
    balanced(env)


def test_buy_credits_the_premium_to_the_seller_at_once(env):
    offer(env)
    r = buy(env)
    assert r == {"ok": True, "id": "1", "state": "ACTIVE", "premium_credited_to_seller": str(PREMIUM), "buy_by": fmt(BUY_BY),
                 "reading_opens": fmt(READ_OPEN), "reading_closes": fmt(READ_CLOSE)}
    c = env.c.get_cover("1")
    assert c["state"] == "ACTIVE" and c["buyer"] == to_hex(env.buyer).lower() and c["bought_at"] == T0 + 3600
    assert credit(env, env.seller) == PREMIUM
    t = balanced(env)
    assert t["locked"] == str(PAYOUT) and t["credited"] == str(PREMIUM)
    assert withdraw(env, env.seller)["amount"] == str(PREMIUM)
    assert env.sent == [(to_hex(env.seller), PREMIUM)]
    balanced(env)


@pytest.mark.parametrize("case,needle", [
    ("no such cover", "no such cover"),
    ("wrong digest", "terms_digest does not match"),
    ("seller buys", "the seller cannot buy"),
    ("short value", "the premium is exactly"),
    ("zero value", "the premium is exactly"),
    ("at buy_by", "the time to buy this cover has passed"),
    ("bought twice", "is ACTIVE, not OFFERED"),
    ("not the named buyer", "only the named buyer"),
    ("cancelled", "is WITHDRAWN, not OFFERED"),
    ("digest not text", "terms_digest does not match"),
])
def test_refused_buys_credit_the_value_back(env, case, needle):
    t = terms(buyer=to_hex(env.dave)) if case == "not the named buyer" else terms()
    offer(env, t)
    kw = {}
    if case == "no such cover":
        kw = {"cid": "9", "dg": "00"}
    elif case == "wrong digest":
        kw = {"dg": "00" * 32}
    elif case == "seller buys":
        kw = {"who": env.seller}
    elif case == "short value":
        kw = {"value": PREMIUM - 1}
    elif case == "zero value":
        kw = {"value": 0}
    elif case == "at buy_by":
        kw = {"at": BUY_BY}
    elif case == "bought twice":
        buy(env)
        kw = {"who": env.carol}
    elif case == "cancelled":
        call(env, "cancel", "1", who=env.seller)
        kw = {}
    elif case == "digest not text":
        kw = {"dg": 5}
    before = credit(env, kw.get("who", env.buyer))
    r = buy(env, **kw)
    assert r["ok"] is False and needle in r["error"], r
    assert credit(env, kw.get("who", env.buyer)) == before + kw.get("value", PREMIUM)
    balanced(env)


def test_the_named_buyer_can_buy_and_a_minute_before_buy_by_is_in_time(env):
    offer(env, terms(buyer=to_hex(env.dave)))
    assert buy(env, who=env.dave, at=BUY_BY - 1)["ok"] is True


def test_a_buy_stamped_before_the_offer_is_handled_at_the_offers_time(env):
    offer(env, at=T0 + 600)
    assert buy(env, at=T0 + 5)["ok"] is True
    c = env.c.get_cover("1")
    assert c["bought_at"] == T0 + 600 and c["clock"] == T0 + 600  # the clock never runs back


def test_buy_with_arguments_of_the_wrong_kind_never_loses_money(env):
    offer(env)
    r = pay(env, "buy", [None, None], PREMIUM, env.buyer, T0 + 60)
    assert r["ok"] is False and r["refunded"] == str(PREMIUM)
    balanced(env)


# ------------------------------------------------------------------ cancel and lapse


def test_the_seller_cancels_an_unbought_offer_and_is_credited_once_finalized(env):
    offer(env)
    with pytest.raises(Exception, match="only the seller"):
        call(env, "cancel", "1", who=env.buyer)
    r = call(env, "cancel", "1", who=env.seller, at=T0 + 60)
    assert r["state"] == "WITHDRAWN"
    t = balanced(env)
    assert t["locked"] == "0" and t["pending"] == str(PAYOUT) and credit(env, env.seller) == 0
    with pytest.raises(Exception, match="nothing to withdraw"):
        withdraw(env, env.seller)
    assert [meth(m) for m in env.msgs] == ["confirm_outcome"]
    out = deliver(env)
    assert out[0][1]["ok"] is True and out[0][1]["credited"] == str(PAYOUT)
    assert credit(env, env.seller) == PAYOUT and balanced(env)["pending"] == "0"
    with pytest.raises(Exception, match="only an offer nobody has bought"):
        call(env, "cancel", "1", who=env.seller)


def test_a_bought_cover_cannot_be_cancelled(env):
    active(env)
    with pytest.raises(Exception, match="only an offer nobody has bought"):
        call(env, "cancel", "1", who=env.seller)


def test_an_offer_nobody_bought_lapses_back_to_the_seller(env):
    offer(env)
    with pytest.raises(Exception, match="too early: this cover can be settled from 2027-03-10 12:00"):
        call(env, "settle", "1", at=BUY_BY - 1)
    r = call(env, "settle", "1", at=BUY_BY)
    assert r["state"] == "LAPSED"
    deliver(env)
    assert credit(env, env.seller) == PAYOUT
    assert buy(env, at=BUY_BY - 10)["ok"] is False  # the clock has passed buy_by: an earlier-stamped buy is too late
    with pytest.raises(Exception, match="already LAPSED"):
        call(env, "settle", "1")
    balanced(env)


# ------------------------------------------------------------------ the reading lifecycle


def test_the_normal_case_failure_seen_twice_pays_the_buyer(env):
    active(env)
    r = read(env, at=READ_OPEN)  # the reading period opens exactly at the grace end
    assert r["kind"] == "FAILURE" and r["state"] == "CONFIRMING" and r["mode"] == "first"
    assert r["isin"] == ISIN and r["coupon_date"] == "2027-03-15" and r["leader_pages"] == ["FAILURE"]
    cf = READ_OPEN + GAP_MIN * 60
    assert (r["confirm_from"], r["confirm_until"]) == (fmt(cf), fmt(cf + CONFIRM_MIN * 60))
    assert env.msgs == []  # no money moves on the first reading
    with pytest.raises(Exception, match="confirming reading may be sent from"):
        read(env, at=cf - 1)
    r2 = read(env, at=cf, who=env.seller)
    assert r2["kind"] == "FAILURE" and r2["state"] == "TRIGGERED" and r2["mode"] == "confirm"
    t = balanced(env)
    assert t["locked"] == "0" and t["pending"] == str(PAYOUT) and credit(env, env.buyer) == 0
    out = deliver(env, at=cf + 60)
    assert out == [("confirm_outcome", {"ok": True, "id": "1", "state": "TRIGGERED", "credited": str(PAYOUT), "to": to_hex(env.buyer).lower()})]
    assert credit(env, env.buyer) == PAYOUT and credit(env, env.seller) == PREMIUM
    c = env.c.get_cover("1")
    assert c["final"] is True and c["finalized"] is True and c["decided"]["why"] == "failure-to-pay notice seen twice"
    assert [a["mode"] for a in c["attempts"]] == ["first", "confirm"] and c["first"]["at"] == READ_OPEN
    withdraw(env, env.buyer)
    withdraw(env, env.seller)
    t = balanced(env)
    assert t["accounted_for"] == "0"
    assert sorted(v for _a, v in env.sent) == sorted([PAYOUT, PREMIUM])
    with pytest.raises(Exception, match="nothing to read: this cover is TRIGGERED"):
        read(env, at=cf + 120)
    with pytest.raises(Exception, match="already TRIGGERED"):
        call(env, "settle", "1", at=cf + 10**7)


def test_a_paid_coupon_expires_back_to_the_seller(env):
    active(env)
    r = read(env, text=page(PAID))
    assert r["kind"] == "NO_FAILURE" and r["state"] == "ACTIVE" and r["note"] == "this reading binds nothing"
    with pytest.raises(Exception, match="too early: this cover can be settled from " + fmt(READ_CLOSE)):
        call(env, "settle", "1", at=READ_CLOSE - 1)
    s = call(env, "settle", "1", at=READ_CLOSE)
    assert s["state"] == "EXPIRED"
    deliver(env)
    assert credit(env, env.seller) == PAYOUT + PREMIUM and credit(env, env.buyer) == 0
    balanced(env)


def test_silence_expires_back_to_the_seller(env):
    active(env)
    assert read(env, text=page(ROUTINE), ans=answer([]))["kind"] == "NOTHING"
    call(env, "settle", "1", at=READ_CLOSE + 5)
    deliver(env)
    assert credit(env, env.seller) == PAYOUT + PREMIUM


def test_readings_that_bind_nothing_leave_the_period_open_for_a_later_failure(env):
    active(env)
    assert read(env, text=page(INTENT), who=env.seller)["kind"] == "NOTHING"
    assert read(env, text="", at=READ_OPEN + 120)["kind"] == "NO_READING"
    assert read(env, text=page(PAID), at=READ_OPEN + 180, who=env.seller)["kind"] == "NO_FAILURE"
    assert state(env) == "ACTIVE" and env.msgs == []
    r = read(env, at=READ_CLOSE - 1, who=env.buyer)  # the last second of the reading period
    assert r["state"] == "CONFIRMING"
    assert env.c.get_cover("1")["attempt_count"] == 4


def test_a_non_failure_notice_at_confirmation_ends_the_cover_not_confirmed(env):
    active(env)
    cf = confirmed(env)
    r = read(env, text=page(PAID), at=cf)
    assert r["kind"] == "NO_FAILURE" and r["state"] == "NOT_CONFIRMED"
    deliver(env)
    assert credit(env, env.seller) == PAYOUT + PREMIUM and credit(env, env.buyer) == 0
    with pytest.raises(Exception, match="nothing to read: this cover is NOT_CONFIRMED"):
        read(env, at=cf + 60)
    balanced(env)


@pytest.mark.parametrize("text,kind", [(page(ROUTINE), "NOTHING"), (page(INTENT), "NOTHING"), ("", "NO_READING"), ("Maintenance", "NO_READING")])
def test_at_confirmation_silence_or_no_reading_decides_nothing(env, text, kind):
    active(env)
    cf = confirmed(env)
    ans = answer(isin_lines(text)) if text else None
    r = read(env, text=text, ans=ans, at=cf)
    assert r["kind"] == kind and r["state"] == "CONFIRMING" and env.msgs == []
    r = read(env, at=cf + 3600)  # the notice is back: still within the window
    assert r["state"] == "TRIGGERED"


def test_an_unconfirmed_failure_expires_at_the_end_of_the_window(env):
    active(env)
    cf = confirmed(env)
    cc = cf + CONFIRM_MIN * 60
    with pytest.raises(Exception, match="too early: this cover can be settled from " + fmt(cc)):
        call(env, "settle", "1", at=cc - 1)
    r = read(env, at=cc)
    assert r["kind"] == "CLOSED" and "confirmation window closed" in r["note"]
    s = call(env, "settle", "1", at=cc)
    assert s["state"] == "EXPIRED"
    deliver(env)
    assert credit(env, env.seller) == PAYOUT + PREMIUM
    assert env.c.get_cover("1")["decided"]["why"] == "the failure reading was not confirmed in the confirmation window"


def test_a_confirmation_may_run_past_the_reading_period(env):
    active(env)
    first = READ_CLOSE - 60
    cf = confirmed(env, first_at=first)
    assert cf > READ_CLOSE
    assert read(env, at=cf + 10)["state"] == "TRIGGERED"


def test_reading_windows_and_wrong_states(env):
    offer(env)
    with pytest.raises(Exception, match="nothing to read: this cover is OFFERED"):
        read(env)
    buy(env)
    with pytest.raises(Exception, match="the reading period opens at 2027-04-14 12:00 UTC"):
        read(env, at=READ_OPEN - 1)
    r = read(env, at=READ_CLOSE)
    assert r["kind"] == "CLOSED" and env.c.get_cover("1")["attempt_count"] == 0
    with pytest.raises(Exception, match="no such cover"):
        read(env, cid="7")


def test_the_clock_never_runs_back(env):
    active(env)
    assert read(env, at=READ_CLOSE + 10)["kind"] == "CLOSED"  # moves the clock past the close
    r = read(env, at=READ_OPEN + 60)  # stamped earlier, processed later: handled at the clock
    assert r["kind"] == "CLOSED" and state(env) == "ACTIVE"
    assert call(env, "settle", "1", at=READ_OPEN + 70)["state"] == "EXPIRED"


def test_a_settle_processed_first_wins_over_an_earlier_stamped_failure(env):
    active(env)
    call(env, "settle", "1", at=READ_CLOSE)
    with pytest.raises(Exception, match="nothing to read: this cover is EXPIRED"):
        read(env, at=READ_CLOSE - 100)


def test_a_settle_sent_too_early_moves_no_clock(env):
    active(env)
    with pytest.raises(Exception, match="too early"):
        call(env, "settle", "1", at=READ_CLOSE - 1)
    assert read(env, at=READ_OPEN + 10)["state"] == "CONFIRMING"


def test_the_seller_reading_first_cannot_choose_the_outcome(env):
    active(env)
    for i, who in enumerate((env.seller, env.seller, env.seller)):
        assert read(env, text=page(ROUTINE), ans=answer([]), at=READ_OPEN + 10 * i, who=who)["kind"] == "NOTHING"
    assert state(env) == "ACTIVE"
    assert read(env, at=READ_OPEN + 100, who=env.buyer)["state"] == "CONFIRMING"
    with pytest.raises(Exception, match="confirming reading may be sent"):
        read(env, at=READ_OPEN + 200, who=env.seller)


def test_attempts_are_counted_and_at_most_twenty_kept(env):
    active(env)
    for i in range(23):
        read(env, text=page(ROUTINE), ans=answer([]), at=READ_OPEN + i)
    c = env.c.get_cover("1")
    assert c["attempt_count"] == 23 and len(c["attempts"]) == 20 and env.c.totals()["readings"] == 23


# ------------------------------------------------------------------ finality and withdraw


def test_only_the_contract_itself_can_confirm_an_outcome(env):
    active(env)
    cf = confirmed(env)
    read(env, at=cf)
    for who in (env.seller, env.buyer, env.carol):
        with pytest.raises(Exception, match="only this contract"):
            call(env, "confirm_outcome", "1", "00" * 32, who=who)
    assert credit(env, env.buyer) == 0


def test_a_wrong_hash_credits_nothing_and_a_second_delivery_pays_nothing_twice(env):
    active(env)
    cf = confirmed(env)
    read(env, at=cf)
    m = env.msgs[0]
    env.vm.sender = env.vm._contract_address
    assert env.c.confirm_outcome("1", "00" * 32)["ok"] is False  # an execution an appeal replaced
    assert credit(env, env.buyer) == 0
    assert env.c.confirm_outcome(*m["calldata"]["args"])["ok"] is True
    assert env.c.confirm_outcome(*m["calldata"]["args"])["ok"] is False
    assert credit(env, env.buyer) == PAYOUT
    balanced(env)


def test_remark_posts_the_finality_message_again_until_credited(env):
    active(env)
    with pytest.raises(Exception, match="not decided yet"):
        call(env, "remark", "1")
    cf = confirmed(env)
    read(env, at=cf)
    del env.msgs[:]  # the first message was lost
    r = call(env, "remark", "1", at=cf + 50)
    assert r["posted"] is True and [meth(m) for m in env.msgs] == ["confirm_outcome"]
    deliver(env)
    assert credit(env, env.buyer) == PAYOUT
    assert call(env, "remark", "1")["posted"] is False and env.msgs == []


def test_withdraw_rules(env):
    offer(env)
    buy(env)
    with pytest.raises(Exception, match="nothing to withdraw"):
        withdraw(env, env.buyer)
    with pytest.raises(Exception, match="amount must be 1 to"):
        withdraw(env, env.seller, PREMIUM + 1)
    with pytest.raises(Exception, match="whole number"):
        withdraw(env, env.seller, "5")
    assert withdraw(env, env.seller, 7) == {"ok": True, "amount": "7", "left": str(PREMIUM - 7)}
    assert withdraw(env, env.seller, 0)["amount"] == str(PREMIUM - 7)
    with pytest.raises(Exception, match="nothing to withdraw"):
        withdraw(env, env.seller)
    assert env.sent == [(to_hex(env.seller), 7), (to_hex(env.seller), PREMIUM - 7)]
    balanced(env)


# ------------------------------------------------------------------ views


def test_views(env, mod):
    active(env)
    offer(env, terms(bond_name="Calderbrook Energy plc 5.10% Notes due 2031", isin="QZCALDRB3102"))
    rows = env.c.get_covers(1, 10)
    assert [(r["id"], r["isin"], r["state"]) for r in rows] == [("1", ISIN, "ACTIVE"), ("2", "QZCALDRB3102", "OFFERED")]
    assert env.c.get_covers(2, 1)[0]["id"] == "2" and env.c.get_covers(5, 3) == []
    assert env.c.get_by_address(to_hex(env.seller)) == ["1", "2"] and env.c.get_by_address(to_hex(env.buyer)) == ["1"]
    assert env.c.get_by_address("nonsense") == [] and env.c.get_claimable("nonsense") == "0"
    rules = env.c.get_rules()
    assert rules["failure_words"] == list(mod.FAILURE_WORDS) and rules["agreement"].startswith("exact")
    assert set(rules) >= {"grace_over_words", "paid_words", "intent_words", "relief_words", "boilerplate_words", "date_forms", "block"}


# ------------------------------------------------------------------ money under many orders


def test_random_lifecycles_always_reconcile(env):
    rnd = random.Random(48)
    pages = [page(FAILURE), page(PAID), page(INTENT), page(ROUTINE), ""]
    for k in range(8):
        payout = rnd.choice([10**15, 10**15 + 7, 3 * G + 1, PAYOUT])
        bps = rnd.choice([1, 77, 250, 10000])
        r = offer(env, terms(payout_wei=str(payout), premium_bps=bps), value=payout, at=T0 + k)
        cid = r["id"]
        if rnd.random() < 0.2:
            call(env, "cancel", cid, who=env.seller, at=T0 + k + 1)
            deliver(env)
            continue
        if rnd.random() < 0.15:
            call(env, "settle", cid, at=BUY_BY + k)
            deliver(env)
            continue
        buy(env, cid, value=int(r["premium_wei"]), who=rnd.choice([env.buyer, env.carol, env.dave]), at=T0 + 100 + k)
        balanced(env)
        at = READ_OPEN + 60
        for _ in range(rnd.randint(1, 4)):
            st = state(env, cid)
            if st not in ("ACTIVE", "CONFIRMING"):
                break
            if st == "CONFIRMING":
                at = max(at, env.c.get_cover(cid)["first"]["at"] + GAP_MIN * 60 + rnd.randint(0, 600))
            text = rnd.choice(pages)
            read(env, cid, text=text, ans=answer(isin_lines(text)) if text else None, at=at)
            at += 60
            balanced(env)
        if state(env, cid) in ("ACTIVE", "CONFIRMING"):
            call(env, "settle", cid, at=READ_CLOSE + 4 * 1440 * 60)
        deliver(env)
        balanced(env)
    for who in (env.seller, env.buyer, env.carol, env.dave):
        if credit(env, who):
            withdraw(env, who)
    t = balanced(env)
    assert t["locked"] == "0" and t["pending"] == "0" and t["credited"] == "0"
