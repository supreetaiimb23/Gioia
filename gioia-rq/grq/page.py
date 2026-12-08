"""One HTML page style for every grq report (light and dark)."""

from __future__ import annotations

import html

e = html.escape

CSS = """
:root{--brand:#B5242A;--brand-hover:#8E1A1F;--brand-pressed:#741519;--brand-subtle:#FBEAEA;--brand-subtlest:#FFF7F7;
--fg:#1F1F1F;--text-subtle:#4D4D4D;--mut:#6B6B6B;--link:#8E1A1F;--line:#E3E3E3;--line-strong:#C4C4C4;--line-bold:#8A8A8A;
--bg:#FFFFFF;--sunken:#F7F7F7;--neutral:#EFEFEF;--neutral-hover:#E4E4E4;--hover:#F5F5F5;--card:#FFFFFF;
--ok:#216E4E;--ok-bg:#DCFFF1;--warn:#7F5F01;--warn-bg:#FFF7D6;--bad:#AE2E24;--bad-bg:#FFECEB;
--info:#0055CC;--info-bg:#E9F2FF;--disc:#5E4DB2;--disc-bg:#F3F0FF;--hl:#FFF3C4;
--a:#2E6F9E;--a2:#5E4DB2;--a3:#B5242A;
--shadow:0 1px 1px rgba(30,30,30,.16),0 0 1px rgba(30,30,30,.24);
--font:"Instrument Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
--display:"Bricolage Grotesque","Instrument Sans",system-ui,-apple-system,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,monospace}
*,*::before,*::after{box-sizing:border-box}
body{margin:0;font-family:var(--font);font-size:14px;line-height:1.5;color:var(--fg);background:var(--sunken)}
h1,h2,h3,p,ul,figure{margin:0}
h1{font-family:var(--display);font-size:24px;line-height:1.25;font-weight:700;letter-spacing:-.01em}
h2{font-size:16px;line-height:1.35;font-weight:600;margin:28px 0 10px}h3{font-size:14px;font-weight:600;margin:16px 0 8px}
p+p{margin-top:6px}ul{padding-left:20px}a{color:var(--link);text-decoration:none}a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--brand);outline-offset:2px}::selection{background:var(--brand-subtle)}
pre,code{font-family:var(--mono);font-size:12px}pre{white-space:pre-wrap;margin:8px 0 0;padding:10px;background:var(--sunken);border-radius:6px}
details>summary{cursor:pointer}
.mut{color:var(--mut)}.small{font-size:13px}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
/* shell */
.topbar{position:sticky;top:0;z-index:40;height:56px;display:flex;align-items:center;gap:12px;padding:0 20px;background:var(--bg);border-bottom:3px solid var(--brand)}
.brand{display:flex;align-items:center;gap:12px;color:var(--fg);min-width:0}.brand:hover{text-decoration:none}
.mark{width:32px;height:32px;border-radius:6px;background:var(--brand);color:#fff;display:flex;align-items:center;justify-content:center;font-family:var(--display);font-weight:700;font-size:17px}
.brand img{height:38px;width:auto;display:block}
.foot{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;max-width:1180px;margin:0 auto;padding:20px 32px 32px;border-top:1px solid var(--line)}
.credit{display:flex;align-items:center;gap:14px}.credit img{height:52px;width:auto}
.credit b{display:block;font-size:13px}.credit span{display:block;font-size:12px;color:var(--mut)}
.brand-title{border-left:1px solid var(--line);padding-left:12px;min-width:0}
.brand-title b{display:block;font-family:var(--display);font-size:15px;line-height:1.15}
.brand-title span{display:block;font-size:12px;color:var(--brand);font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:320px}
.tabs-top{display:flex;gap:4px;margin-left:auto}
.tabs-top a{padding:8px 12px;border-radius:4px;color:var(--text-subtle);font-weight:500}
.tabs-top a:hover{background:var(--hover);color:var(--fg);text-decoration:none}
.tabs-top a[aria-current=page]{background:var(--brand-subtle);color:var(--brand-hover);font-weight:600}
.page{max-width:1180px;margin:0 auto;padding:24px 32px 64px}
@media(max-width:720px){.page{padding:16px}.brand-title{display:none}}
.crumbs{font-size:13px;color:var(--mut);margin-bottom:6px}.crumbs a{color:var(--mut)}
.head{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:flex-start;justify-content:space-between;margin-bottom:20px}
.sub{margin-top:4px;color:var(--text-subtle);font-size:15px;max-width:52rem}
.meta{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin-top:10px;font-size:13px;color:var(--text-subtle)}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.sec-title{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:32px 0 10px}
.sec-title h2{margin:0}
/* cards and panels */
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin:12px 0}
.card .card{background:var(--bg);margin:10px 0 0}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:12px 0;overflow:hidden}
.panel-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:12px 16px;border-bottom:1px solid var(--line);font-weight:600}
.panel-body{padding:16px}
.row{display:flex;align-items:center;gap:12px;padding:12px 16px;min-width:0}.row+.row{border-top:1px solid var(--line)}
.row .grow{flex:1 1 auto;min-width:0}
.icon{width:32px;height:32px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;flex:none;background:var(--brand-subtle);color:var(--brand);font-weight:700;font-size:12px}
.icon.obs{background:var(--disc-bg);color:var(--disc)}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.stats{display:grid;gap:12px;grid-template-columns:repeat(4,minmax(0,1fr));margin:4px 0 8px}
.stat{padding:14px 16px;border:1px solid var(--line);border-radius:10px;background:var(--card)}
.stat b{display:block;font-family:var(--display);font-size:26px;line-height:1.1;color:var(--brand)}.stat span{font-size:13px;color:var(--text-subtle)}
@media(max-width:720px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
.callout{padding:12px 16px;border-radius:6px;background:var(--sunken);margin:8px 0}
.callout.warning{background:var(--warn-bg);color:var(--warn)}.callout.info{background:var(--info-bg)}.callout.brand{background:var(--brand-subtlest);border:1px solid var(--brand-subtle)}
.callout.error{background:var(--bad-bg);color:var(--bad)}
/* lozenges and tags */
.tag,.loz{display:inline-flex;align-items:center;height:20px;padding:0 6px;border-radius:3px;font-size:11px;font-weight:700;line-height:1;
text-transform:uppercase;letter-spacing:.03em;white-space:nowrap;background:#E9E9E9;color:#3D3D3D;vertical-align:middle;border:0}
.loz.brand{background:var(--brand-subtle);color:var(--brand-hover)}.loz.ok{background:var(--ok-bg);color:var(--ok)}
.loz.warn{background:var(--warn-bg);color:var(--warn)}.loz.bad{background:var(--bad-bg);color:var(--bad)}
.loz.info{background:var(--info-bg);color:var(--info)}.loz.disc{background:var(--disc-bg);color:var(--disc)}
.chip{display:inline-flex;align-items:center;height:22px;padding:0 8px;border-radius:4px;background:var(--neutral);font-size:12px;color:var(--text-subtle)}
/* buttons and fields */
button,.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:32px;padding:0 12px;border:1px solid transparent;border-radius:4px;
background:var(--neutral);color:var(--fg);font:inherit;font-size:14px;font-weight:500;line-height:1;white-space:nowrap;cursor:pointer;transition:background-color .12s}
button:hover,.btn:hover{background:var(--neutral-hover);text-decoration:none}
button.primary,.btn.primary{background:var(--brand);color:#fff}button.primary:hover,.btn.primary:hover{background:var(--brand-hover)}
button.outline,.btn.outline{background:var(--bg);border-color:var(--line-strong)}button.outline:hover{background:var(--hover);border-color:var(--line-bold)}
button.danger{background:transparent;color:var(--bad)}button.danger:hover{background:var(--bad-bg)}
summary.btn{list-style:none;height:28px;font-size:13px;padding:0 10px}summary.btn::-webkit-details-marker{display:none}
.btn.sm,button.sm{height:28px;font-size:13px;padding:0 10px}
label{display:block;font-size:12px;font-weight:600;color:var(--text-subtle);margin:12px 0 0}
label>input,label>textarea,label>select{margin-top:4px}
input[type=text],input[type=file],textarea,select{display:block;width:100%;min-height:36px;padding:7px 10px;border:1px solid var(--line-strong);border-radius:4px;
background:var(--bg);font:inherit;font-size:14px;font-weight:400;color:var(--fg)}
input[type=file]{padding:5px}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--brand);box-shadow:0 0 0 1px var(--brand)}
input[type=checkbox]{accent-color:var(--brand)}
.form-row{display:grid;gap:0 16px;grid-template-columns:repeat(3,minmax(0,1fr))}.form-row.two{grid-template-columns:repeat(2,minmax(0,1fr))}
@media(max-width:720px){.form-row,.form-row.two{grid-template-columns:1fr}}
.form-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:16px}
.pop{margin-top:8px;padding:12px;border:1px solid var(--line);border-radius:6px;background:var(--bg);box-shadow:var(--shadow);min-width:320px}
/* steps */
.steps{display:flex;align-items:flex-start;margin:8px 0 4px}
.step{flex:1 1 0;position:relative;text-align:center;padding-top:30px;font-size:12px;font-weight:600;color:var(--mut);min-width:0}
.step::before{content:"";position:absolute;top:10px;left:0;right:0;height:3px;background:var(--line)}
.step:first-child::before{left:50%}.step:last-child::before{right:50%}
.step::after{content:"";position:absolute;top:2px;left:calc(50% - 10px);width:20px;height:20px;border-radius:50%;background:var(--bg);border:3px solid var(--line-strong)}
.step.done{color:var(--fg)}.step.done::before{background:var(--brand)}
.step.done::after{background:var(--brand) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M20 6 9 17l-5-5'/%3E%3C/svg%3E") center/11px no-repeat;border-color:var(--brand)}
.step.now{color:var(--brand-hover)}.step.now::before{background:linear-gradient(90deg,var(--brand) 50%,var(--line) 50%)}
.step.now::after{border-color:var(--brand);box-shadow:0 0 0 4px var(--brand-subtle)}
.steps.mini .step{padding-top:22px;font-size:11px}.steps.mini .step::before{top:7px}.steps.mini .step::after{top:1px;width:14px;height:14px;left:calc(50% - 7px);border-width:2px}
.steps.mini .step.done::after{background-size:8px}
/* tables, quotes, structure */
table{border-collapse:collapse;width:100%;margin:6px 0 12px;background:var(--card)}
th{text-align:left;font-size:12px;font-weight:600;color:var(--mut);padding:8px 12px;border-bottom:2px solid var(--line);vertical-align:bottom}
td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}tr:hover td{background:var(--hover)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
blockquote{margin:8px 0;padding:8px 12px;border-left:3px solid var(--line-strong);background:var(--sunken);border-radius:0 4px 4px 0;font-size:13px}
.q{font-style:normal}mark{background:var(--hl);color:inherit}
.d{color:var(--brand-hover);font-weight:600}.t{color:var(--disc)}.c{color:var(--fg)}
.lvl{border-left:4px solid var(--brand)}.lvl.theme{border-left-color:var(--disc)}
details.concept{border:1px solid var(--line);border-radius:6px;padding:8px 12px;margin:8px 0 0;background:var(--bg)}
details.concept[open]{background:var(--card)}
.id{font-family:var(--mono);font-size:11px;color:var(--mut);margin-right:4px}
nav a{margin-right:14px}
.empty{text-align:center;padding:28px 16px;color:var(--text-subtle)}
"""


def plural(word: str) -> str:
    w = word.rstrip()
    if w.endswith("y") and not w.endswith(("ay", "ey", "oy", "uy")):
        return w[:-1] + "ies"
    return w if w.endswith("s") else w + "s"


def page(title: str, body: str, extra_head: str = "", top: str = "", bottom: str = "") -> str:
    """A full HTML page; `top` is an optional app bar above the content."""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8>"
            f"<meta name=viewport content='width=device-width,initial-scale=1'><meta name=color-scheme content=light>"
            f"<title>{e(title)}</title><style>{CSS}</style>{extra_head}</head>"
            f"<body>{top}<main class=page>{body}</main>{bottom}</body></html>")


def table(head: list[str], rows: list[list], num: set[int] | None = None) -> str:
    num = num or set()
    th = "".join(f"<th{' class=num' if i in num else ''}>{e(str(h))}</th>" for i, h in enumerate(head))
    trs = "".join("<tr>" + "".join(f"<td{' class=num' if i in num else ''}>{c}</td>" for i, c in enumerate(r)) + "</tr>"
                  for r in rows)
    return f"<table><tr>{th}</tr>{trs}</table>"
