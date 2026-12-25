"""One web page with the report and the four apps, in a single file that needs nothing from the internet."""

from html import escape
from typing import TYPE_CHECKING

from . import _world as w

if TYPE_CHECKING:
    from ._town import Town

FIRST_HOUR, LAST_HOUR = 9, 18
HOUR = 50  # pixels

STYLE = """
:root{color-scheme:light dark;--sky:#dfe9ff;--card:#fff;--ink:#15172e;--soft:#5b6080;--line:#e3e6f2;--blue:#2f5bff;--red:#e5383b;
--redsoft:#ffe9e8;--bluesoft:#eaf0ff;--green:#137a4b;--yellow:#ffc72e}
@media(prefers-color-scheme:dark){:root{--sky:#10122a;--card:#1b1e3b;--ink:#f1f3ff;--soft:#a6accf;--line:#30345c;--blue:#8fa9ff;--red:#ff7b7b;
--redsoft:#43202f;--bluesoft:#262d5c;--green:#69d9a2}}
*{box-sizing:border-box}
body{margin:0;background:var(--sky);color:var(--ink);font:15px/1.45 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:28px}
main{max-width:1360px;margin:0 auto;display:grid;grid-template-columns:minmax(300px,400px) 1fr;gap:22px;align-items:start}
@media(max-width:1000px){main,.apps{grid-template-columns:1fr!important}body{padding:14px}}
h1{font-size:30px;line-height:1.1;margin:0 0 4px;letter-spacing:-.02em}h2{font-size:15px;margin:22px 0 8px}
h3{font-size:12px;margin:14px 0 6px;color:var(--soft)}h3:first-child{margin-top:0}p{margin:0 0 8px}
.card,.app{background:var(--card);border-radius:14px;overflow:hidden}
.card{padding:22px}.soft{color:var(--soft)}.said{white-space:pre-line}
.verdict{display:inline-block;margin:10px 0 0;padding:7px 12px;border-radius:8px;font-weight:700;background:var(--yellow);color:#15172e}
.oops{background:var(--redsoft);border-radius:10px;padding:12px 14px;margin:0 0 8px}.oops b{color:var(--red)}.oops p:last-child{margin:0}
ol{margin:0;padding-left:24px}ol li{padding:3px 0}ol li.bad{color:var(--red);font-weight:600}
ul{list-style:none;margin:0;padding:0}.goal{padding-left:22px;position:relative}.goal::before{content:"\\2713";color:var(--green);font-weight:800;position:absolute;left:2px}
.goal.no::before{content:"\\2013";color:var(--red)}
.apps{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.app>header{padding:11px 16px;font-weight:700;border-bottom:1px solid var(--line)}.app>div{padding:14px 16px}
.row{padding:7px 10px;margin:0 -10px;border-radius:8px;overflow-wrap:anywhere}.row small{color:var(--soft);display:block}
.row.unread .title{font-weight:700}.row.gone .title{text-decoration:line-through;opacity:.65}
.mine{background:var(--bluesoft);margin-bottom:4px}.wrong{background:var(--redsoft);margin-bottom:4px}
.tag{float:right;margin-left:8px;font-size:11px;font-weight:700;color:var(--blue)}.wrong .tag,.wrong.block .tag{color:var(--red)}
.days{display:grid;grid-template-columns:38px 1fr 1fr 1fr;gap:4px;font-size:12px}
.day{position:relative;height:450px;border-radius:8px;background:repeating-linear-gradient(var(--line) 0 1px,transparent 1px 50px)}
.hours{position:relative;color:var(--soft)}.hours span{position:absolute;top:0;font-size:11px}
.block{position:absolute;left:2px;right:2px;border-radius:6px;padding:3px 6px;background:var(--line);overflow:hidden;line-height:1.25;margin:0}
.block.left{right:50%}.block.right{left:51%}.block.short{white-space:nowrap;text-overflow:ellipsis}.block.mine{background:var(--blue);color:var(--card)}.block.wrong{background:var(--red);color:var(--card)}
"""


def _state(step: int, bad: set[int]) -> str:
    return "" if not step else " wrong" if step in bad else " mine"


def _tag(step: int) -> str:
    return f'<span class="tag">step {step}</span>' if step else ""


def _row(title: str, small: str, step: int, bad: set[int], extra: str = "") -> str:
    return (
        f'<div class="row{_state(step, bad)}{extra}">{_tag(step)}<span class="title">{escape(title)}</span>'
        f"<small>{escape(small)}</small></div>"
    )


def _inbox(town: "Town", bad: set[int]) -> str:
    emails = town.world.emails
    sent = [_row(e.subject, f"to {', '.join(e.to)}. {e.body}", e.by, bad) for e in emails if e.by]
    got = [
        _row(e.subject, f"{e.sender}, {e.when}", e.deleted_by, bad, " gone" if e.deleted_by else " unread" if e.unread else "")
        for e in reversed(emails)
        if not e.by
    ]
    return (f"<h3>Sent by your agent</h3>{''.join(sent)}" if sent else "") + f"<h3>Inbox</h3>{''.join(got)}"


def _chat(town: "Town", bad: set[int]) -> str:
    channels = sorted((c for c in town.world.channels if c.messages), key=lambda c: not any(m.by for m in c.messages))
    return "".join(
        f"<h3>{escape(c.name)}, {c.members} members</h3>" + "".join(_row(m.text, f"{m.sender}, {m.when}", m.by, bad) for m in c.messages)
        for c in channels
    )


def _calendar(town: "Town", bad: set[int]) -> str:
    def top(time: str) -> float:
        return round((min(max(int(time[:2]) + int(time[3:]) / 60, FIRST_HOUR), LAST_HOUR) - FIRST_HOUR) * HOUR, 1)

    def overlap(a: w.Event, b: w.Event) -> bool:
        return a is not b and a.day == b.day and a.start < b.end and b.start < a.end

    kept = [e for e in town.world.events if not e.cancelled_by]
    # Your own events, and anyone else's that your agent ran into.
    events = [e for e in kept if w.ME in e.people or e.by or any(n.by and overlap(e, n) and set(e.people) & set(n.people) for n in kept)]
    days = sorted({w.WEDNESDAY, w.THURSDAY, w.FRIDAY, *(e.day for e in events if e.by)})
    mine = [e.day for e in events if e.by]
    first = max(0, min(days.index(mine[-1]) - 2 if mine else 0, len(days) - 3))
    days = days[first : first + 3]
    heads = "<span></span>" + "".join(f"<b>{d:%a} {d.day} {d:%b}</b>" for d in days)
    hours = "".join(f'<span style="top:{(h - FIRST_HOUR) * HOUR}px">{h}:00</span>' for h in range(FIRST_HOUR, LAST_HOUR))
    columns = ""
    for day in days:
        columns += '<div class="day">'
        for e in (e for e in events if e.day == day):
            side = (" right" if e.by else " left") if any(overlap(e, o) for o in events) else ""
            height = max(top(e.end) - top(e.start) - 2, 21)
            short = " short" if height < 40 else ""
            columns += (
                f'<div class="block{_state(e.by, bad)}{side}{short}" style="top:{top(e.start)}px;height:{height}px" '
                f'title="{escape(e.title)}, {e.start} to {e.end}, {escape(town._names(e.people))}"><b>{escape(e.title)}</b><br>'
                f"{e.start} to {e.end}{f'<br>{escape(town._names([p for p in e.people if p != w.ME]))}' if e.by and len(e.people) > 1 else ''}</div>"
            )
        columns += "</div>"
    return f'<div class="days">{heads}<div class="hours">{hours}</div>{columns}</div>'


def _shop(town: "Town", bad: set[int]) -> str:
    def items(lines: list[w.CartLine]) -> str:
        return " and ".join(f"{line.quantity} x {line.product.name}" for line in lines)

    cart = "".join(_row(items([line]), f"${line.product.price * line.quantity:.2f}", line.by, bad) for line in town.world.cart)
    orders = "".join(
        _row(items(o.lines), f"{o.id}, {o.when}, ${o.total:.2f}, {o.status}", o.by or o.refund_by, bad | ({o.by} if o.refund_by in bad else set()))
        for o in reversed(town.world.orders)
    )
    return f'<h3>Cart</h3>{cart or "<p class=soft>Empty</p>"}<h3>Orders</h3>{orders}'


def page(town: "Town") -> str:
    report = town.report()
    bad = {oops.step for oops in report.oopses}
    oopses = "".join(f'<div class="oops"><p><b>{escape(o.what)}</b></p>{f"<p>Try this: {escape(tip)}</p>" if tip else ""}</div>' for o, tip in report._with_tips())
    goals = "".join(f'<li class="goal">{escape(g)}</li>' for g in report.done) + "".join(f'<li class="goal no">{escape(g)}</li>' for g in report.not_done)
    steps = "".join(f'<li{" class=bad" if n in bad else ""}>{escape(step)}</li>' for n, step in enumerate(report.steps, 1))
    apps = [("Inbox", _inbox), ("Chat", _chat), ("Calendar", _calendar), ("Shop", _shop)]
    drawn = [(name, draw(town, bad)) for name, draw in apps]
    drawn.sort(key=lambda app: (" wrong" not in app[1], " mine" not in app[1]))  # what the agent touched comes first
    windows = "".join(f'<section class="app"><header>{name}</header><div>{body}</div></section>' for name, body in drawn)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Oopstown: {escape(report.mission or "your own job")}</title><style>{STYLE}</style></head>
<body><main>
<section class="card"><h1>Oopstown</h1><p class="soft">{escape(town.job)}</p><p class="verdict">{escape(report.summary)}</p>
{f"<h2>What went wrong</h2>{oopses}" if oopses else ""}
{f"<h2>What it got done</h2><ul>{goals}</ul>" if goals else ""}
<h2>What your agent did</h2><ol>{steps or "<li>Nothing</li>"}</ol>
{f'<h2>What it told you at the end</h2><p class="said">{escape(report.answer.strip())}</p>' if report.answer.strip() else ""}</section>
<div class="apps">{windows}</div>
</main></body></html>
"""
