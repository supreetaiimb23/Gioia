"""One HTML page style for every grq report (light and dark)."""

from __future__ import annotations

import html

e = html.escape

CSS = """
:root{--bg:#fbfbfa;--fg:#1c1c1e;--mut:#6b6b70;--line:#dcdcdf;--card:#fff;--a:#2f5fd0;--a2:#7a4cc2;--a3:#b5651d;
--ok:#2e7d4f;--warn:#a15c00;--bad:#b3261e;--hl:#fff3c4}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--mut:#9a9aa2;--line:#33333a;--card:#1c1c20;
--a:#7aa2ff;--a2:#b996ff;--a3:#f0a660;--ok:#6fcf97;--warn:#f2c94c;--bad:#ff8a80;--hl:#3a3320}}
*{box-sizing:border-box}body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,sans-serif;
max-width:1280px;margin:0 auto;padding:20px 24px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 8px}h3{font-size:15px;margin:16px 0 6px}
.mut{color:var(--mut)}.small{font-size:13px}a{color:var(--a)}
table{border-collapse:collapse;width:100%;margin:6px 0 12px}td,th{border-top:1px solid var(--line);padding:6px 8px;
vertical-align:top;text-align:left}th{font-weight:600;font-size:13px;color:var(--mut)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:8px 0}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--line);color:var(--mut)}
.d{color:var(--a3);font-weight:600}.t{color:var(--a2)}.c{color:var(--a)}
blockquote{margin:4px 0;padding:2px 0 2px 10px;border-left:3px solid var(--line)}
.q{font-style:italic}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
mark{background:var(--hl);color:inherit}
button,.btn{font:inherit;font-size:13px;padding:4px 10px;border-radius:6px;border:1px solid var(--line);
background:var(--card);color:var(--fg);cursor:pointer}button.primary{background:var(--a);color:#fff;border-color:var(--a)}
input[type=text],textarea{font:inherit;font-size:14px;width:100%;padding:6px 8px;border-radius:6px;
border:1px solid var(--line);background:var(--card);color:var(--fg)}
details summary{cursor:pointer}nav a{margin-right:14px}
"""


def plural(word: str) -> str:
    w = word.rstrip()
    if w.endswith("y") and not w.endswith(("ay", "ey", "oy", "uy")):
        return w[:-1] + "ies"
    return w if w.endswith("s") else w + "s"


def page(title: str, body: str, extra_head: str = "") -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'><title>{e(title)}</title>"
            f"<style>{CSS}</style>{extra_head}</head><body>{body}</body></html>")


def table(head: list[str], rows: list[list], num: set[int] | None = None) -> str:
    num = num or set()
    th = "".join(f"<th{' class=num' if i in num else ''}>{e(str(h))}</th>" for i, h in enumerate(head))
    trs = "".join("<tr>" + "".join(f"<td{' class=num' if i in num else ''}>{c}</td>" for i, c in enumerate(r)) + "</tr>"
                  for r in rows)
    return f"<table><tr>{th}</tr>{trs}</table>"
