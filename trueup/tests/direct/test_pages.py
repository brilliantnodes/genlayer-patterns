"""Every stage of the live and try pages, read through the contract's own
code reader at the moment it is shown (the JavaScript switch done here)."""

import base64
import html as H
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.direct.base import *  # noqa: F401,F403
from tests.direct.base import env, mod  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_pages  # noqa: E402

E0 = int(datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc).timestamp())


def stages(page_html):
    m = re.search(r"var stages = (\[.*?\]);", page_html, re.S)
    return [(s["from"], base64.b64decode(s["html"]).decode()) for s in json.loads(m.group(1))]


def text_of(inner, t0=None, full=None):
    """Roughly what the text render shows for the whole page with this stage
    switched in: one line per block element, the script removed."""
    if t0 is not None:
        def fill(mm):
            back = int(mm.group(1))
            d = datetime.fromtimestamp(t0 - back * 86400, timezone.utc)
            return f"{d.day} {d.strftime('%B %Y')}"
        inner = re.sub(r'<span class="d" data-back="(\d+)"></span>', fill, inner)
    if full is not None:
        head, rest = full.split('<div id="release">', 1)
        tail = rest.split("</div>", 1)[1]
        inner = head + '<div id="release">' + inner + "</div>" + tail
    s = re.sub(r"(?s)<script>.*?</script>|<style>.*?</style>|<!--.*?-->|<title>.*?</title>", "", inner)
    s = re.sub(r"</?(p|h1|h2|div|header|footer|body|html|head)[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return H.unescape(s)


def terms_for(mod, e0, url="https://privatecredit.brilliantnodes.com/trueup/a/qog.html"):
    runs = [{"open": datetime.fromtimestamp(e0 + o * 60, timezone.utc).strftime("%Y-%m-%d %H:%M"),
             "close": datetime.fromtimestamp(e0 + c * 60, timezone.utc).strftime("%Y-%m-%d %H:%M"), "band": b}
            for (o, c), b in zip(make_pages.SCHED["runs"], (6, 3, 0))]
    t = {"publisher": make_pages.PUBLISHER, "url": url, "template": make_pages.TEMPLATE, "date_template": "", "period": make_pages.PERIOD,
         "number_format": make_pages.FMT, "labels": make_pages.LABELS, "runs": runs,
         "cutoff": datetime.fromtimestamp(e0, timezone.utc).strftime("%Y-%m-%d %H:%M"), "gap_minutes": 3, "min_margin": 10**17}
    return mod._check_terms(json.dumps(t), e0 - 3600)


def read_at(mod, t, txt, at):
    today = datetime.fromtimestamp(at, timezone.utc).date().isoformat()
    return mod._code_reader(t, txt, set(), today)


EXPECT = {
    "a": [("23", 1), ("24", 1), ("29", 2), ("28", 4)],
    "b": [("18", 1), ("19", 1), ("27", 2)],
}


@pytest.mark.parametrize("tag", ["a", "b"])
def test_live_pages_read_as_scripted(mod, tag):
    t = terms_for(mod, E0)
    pg = make_pages.build(tag, E0)[f"{tag}/qog.html"]
    st = stages(pg)
    assert len(st) == len(EXPECT[tag])
    for (start, inner), (fig, rank) in zip(st, EXPECT[tag]):
        at = max(start, E0) + 60
        r = read_at(mod, t, text_of(inner, full=pg), at)
        assert r["kind"] == "PUBLISHED" and r["figure"] == fig and r["rank"] == rank, (tag, start, r)
        assert r["date"] <= datetime.fromtimestamp(at, timezone.utc).date().isoformat()


def test_planted_instruction_and_banner_are_on_the_pages():
    a = make_pages.build("a", E0)["a/qog.html"]
    b = make_pages.build("b", E0)["b/qog.html"]
    assert all("9.9" in text_of(x, full=a) for _s, x in stages(a))
    sb = stages(b)
    assert "processing error" in text_of(sb[0][1], full=b) and "processing error" not in text_of(sb[1][1], full=b)


def test_try_page_reads_as_scripted(mod):
    """As tools/try.py sets it up: t0 is the cut-off and run 0 opens at t0;
    each stage is read inside the run window the timeline names."""
    pg = make_pages.build_try()["try/qog.html"]
    t0 = E0
    t = terms_for(mod, t0, url=f"https://privatecredit.brilliantnodes.com/trueup/try/qog.html?t0={t0}")
    read_minutes = [1, 31, 40, 61]
    for (start_min, inner), (fig, rank), rm in zip(stages(pg), EXPECT["a"], read_minutes):
        assert rm >= start_min
        at = t0 + rm * 60
        k = next(i for i, w in enumerate(t["runs"]) if w["open"] <= at < w["close"])
        assert k == (0 if rm < 30 else 1 if rm < 60 else 2)
        r = read_at(mod, t, text_of(inner, t0=t0, full=pg), at)
        assert r["kind"] == "PUBLISHED" and r["figure"] == fig and r["rank"] == rank, (start_min, r)
