#!/usr/bin/env python3
"""Build docs/article.html from docs/article.md. '[picture: ...]' lines become
the images listed in PICS, in order (frames of the video, in docs/img/)."""
import html
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
PICS = [("img/01-payrolls-v2.jpg", "US payrolls for the year to March 2025: overstated by 911,000 jobs in the preliminary benchmark and by 862,000 in the final one (BLS, before seasonal adjustment)."),
        ("img/02-range-v2.jpg", "Runs 0, 1 and 2 of the example: the honoured range shrinks around each new figure, and what each side can take only grows."),
        ("img/03-readers-v2.jpg", "Two readers, one page: code reads the figure line, the AI reads the whole page."),
        ("img/04-proof-v2.jpg", "The recorded runs on GenLayer Studio, checked against the chain.")]
STYLE = """:root{--ink:#1b2128;--muted:#5c6670;--line:#e2e5e8;--accent:#0f8f82;--bg:#fbfbfa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:19px/1.72 Georgia,"Iowan Old Style","Times New Roman",serif}
header,main,footer{max-width:740px;margin:0 auto;padding:0 22px}header{padding-top:56px}
h1{font:800 42px/1.15 "Inter Display",Inter,system-ui,sans-serif;margin:0 0 14px}h2{font:750 27px/1.25 "Inter Display",Inter,system-ui,sans-serif;margin:46px 0 10px}
h3{font:700 21px/1.3 Inter,system-ui,sans-serif;margin:30px 0 8px}.dek{color:var(--muted);font-style:italic;margin:0 0 26px}
figure{margin:28px -40px}figure img{width:100%;border-radius:10px;display:block}figcaption{font:14px/1.5 Inter,system-ui,sans-serif;color:var(--muted);margin:8px 40px 0}
table{border-collapse:collapse;width:100%;font:16px/1.45 Inter,system-ui,sans-serif;margin:18px 0}th,td{border-bottom:1px solid var(--line);padding:9px 8px;text-align:left}
th{font-weight:700}code{font:15px "DejaVu Sans Mono",monospace;background:#eef1f2;padding:1px 5px;border-radius:4px}a{color:var(--accent)}
footer{color:var(--muted);font:14px/1.6 Inter,system-ui,sans-serif;border-top:1px solid var(--line);margin-top:50px;padding-top:18px;padding-bottom:60px}
@media(max-width:820px){figure{margin:24px 0}figcaption{margin:8px 0 0}}"""


def main():
    md = (ROOT / "docs" / "article.md").read_text()
    lines, out, pics = md.split("\n"), [], iter(PICS)
    title = lines[0].lstrip("# ").strip()
    dek = lines[2].strip("*").strip()
    for ln in lines[3:]:
        if ln.startswith("[picture:"):
            src, cap = next(pics)
            out.append(f'<figure><img src="{src}" alt="{html.escape(cap)}"><figcaption>{html.escape(cap)}</figcaption></figure>')
        else:
            out.append(ln)
    body = markdown.markdown("\n".join(out), extensions=["tables"])
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title><meta name="description" content="{html.escape(dek)}">
<meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(dek)}">
<meta property="og:image" content="https://privatecredit.brilliantnodes.com/trueup/img/01-payrolls-v2.jpg"><style>{STYLE}</style></head>
<body><header><h1>{html.escape(title)}</h1><p class="dek">{html.escape(dek)}</p></header>
<main>{body}</main>
<footer><a href="https://brilliantnodes.com">Brilliant Nodes</a> · TrueUp is open source: <a href="https://github.com/brilliantnodes/genlayer-patterns/tree/main/trueup">github.com/brilliantnodes/genlayer-patterns/tree/main/trueup</a>. The Valdoria publisher and its figures are fictional. Test tokens only; not investment advice.</footer>
</body></html>
"""
    (ROOT / "docs" / "article.html").write_text(page)
    print("article.html", len(page))


if __name__ == "__main__":
    main()
