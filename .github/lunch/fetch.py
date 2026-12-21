#!/usr/bin/env python3
"""Fetch today's and tomorrow's lunch menus; write products/lunch/{index.html, feed.xml, lunch.json}.

Standard library only. Every run tops up whatever is still missing for today and the next
weekday, so it does not matter when GitHub's scheduler actually fires: a run at 21.00 fills
the day ahead, a run at 03.00 or 13.30 fills whatever today is still missing. On a Friday
the day ahead is Monday, so the weekend's runs keep trying for it. Results already found are
kept and nothing is written if nothing changed. The day ahead stays off the page until it has
menus. Set LUNCH_DATE=YYYY-MM-DD to fetch one specific day.

Neither the page nor the feed depends on when a run happens, and for the same reason: both
carry every day that has been scraped and leave the choice of day to whoever is reading.
The page ships all five and its script opens the tab the viewer's own clock points at. The
feed ships all five as separate items, each named by its day and stamped 06.00 on that day,
so they sort a day apart and say which day they are. Releasing days one at a time was tried
and reverted: GitHub's scheduler runs 2–7 hours after its cron and collapses a morning's
crons into one run, so a feed that decides when a day may be read is only as punctual as
that, while a feed that simply holds the week is never wrong.

Hansasali publishes one picture per week, so it is stored per ISO week and shown once.
"""
import html
import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Helsinki")
OUT = Path(__file__).resolve().parents[2] / "products" / "lunch"
SITE_URL = "https://punkq.com/products/lunch/"
FEED_DAYS = 10
# Bumped whenever the page or feed markup changes: a week already fetched is otherwise never
# rewritten (nothing new to find), so the old markup would linger until the next week.
FORMAT = 8
WEEKDAYS = ["maanantai", "tiistai", "keskiviikko", "torstai", "perjantai", "lauantai", "sunnuntai"]
SHORT = ["ma", "ti", "ke", "to", "pe", "la", "su"]

RESTAURANTS = [
    {"key": "hansasali", "name": "Pegasus Hansasali", "hours": "10.30–14.30",
     "url": "https://www.pegasus-ravintolat.fi/hansasali#lounaslista", "kind": "image"},
    {"key": "linja", "name": "3. Linja", "hours": "10.30–14.00",
     "url": "https://kolmaslinja.fi/lounas-turku/", "kind": "text",
     "week_check": True, "stops": ["Lihojen alkuperämaat"]},
    {"key": "gatorade", "name": "Gatorade Center (TPS-lounas)", "hours": "11.00–14.00",
     "url": "https://gatoradecenter.fi/fi/lounas", "kind": "text", "stops": ["Hinnat"],
     # Friday has no next weekday to end it: the page's own <h3> intro ("TPS-lounas palvelee
     # jälleen…") and its paragraph followed the dishes until "Hinnat" (seen 10.12.2026).
     # Day headings there are <strong>, so the first <h1>–<h6> after them is not menu.
     "stop_at_heading": True},
    {"key": "varikko", "name": "Lounasravinteli Varikko", "hours": "10.30–14.00",
     "url": "https://www.lounasverkko.fi/lounasravintelivarikko", "kind": "text",
     # "Pidätämme…" normally closes the list. Before the Christmas break (seen 21.12.2026)
     # it was gone, and the last day ran on through the holiday greeting, address and
     # footer. The greeting lines are stops too, and "Osoite" below them is an <h*>.
     "stops": ["Pidätämme", "Lounasravinteli Varikon", "Joten toivotamme", "Tervetuloa"],
     "stop_at_heading": True},
    {"key": "herkku", "name": "Teboil Herkku", "hours": "10.00–16.00",
     "url": "https://www.tbherkku.fi/ravintola/", "kind": "text", "notes": ["Kaikkiin"]},
    {"key": "siskot", "name": "Ravintola Siskot", "hours": "10.30–15.00",
     "url": "https://www.umai.fi/siskot", "kind": "text", "stops": ["L=laktoositon"]},
]

WEEKLY = [r for r in RESTAURANTS if r["kind"] == "image"]
DAILY = [r for r in RESTAURANTS if r["kind"] != "image"]


def week_key(day):
    cal = day.isocalendar()
    return f"{cal.year}-{cal.week:02d}"


def next_weekday(day):
    """The next day that serves lunch — from Friday (or the weekend) that is Monday."""
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def week_days(day):
    """Mon–Fri of that day's week."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=i) for i in range(5)]


def has_lists(results):
    """True if some restaurant has an actual menu that day.

    A hand-written closure note ({"lines": [...], "closed": true}) is shown on the card but
    is not a menu: a day holding nothing else must stay out of the feed and keep its tab
    marked empty, or a holiday would be mailed as a "menu" of one "Ei lounasta" line.
    """
    return any(r.get("lines") and not r.get("closed") for r in results.values())


def fetch(url):
    # Plain browser headers. The old "punkq-lunch/1.0" name got 403 from gatoradecenter.fi
    # on GitHub's servers from 4.11.2026 (fine from a home connection) — see TODO.md.
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fi-FI,fi;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


class TextLines(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th",
             "section", "article", "ul", "ol", "table", "span"}
    SKIP = {"script", "style", "noscript", "svg"}
    HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0
        # text of every <h1>\u2013<h6>, so a menu can be ended at the page's next real heading
        self.heads, self.head = [], None

    def handle_starttag(self, tag, attrs):
        self.skip += tag in self.SKIP
        if tag in self.HEAD:
            self.head = []
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        if tag in self.HEAD and self.head is not None:
            self.heads.append(clean("".join(self.head)))
            self.head = None
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
            if self.head is not None:
                self.head.append(data)


def clean(text):
    return re.sub(r"\s+", " ", re.sub("[\u200b\u200d]", "", text)).strip()


def page_lines(page):
    """The page's text lines, and the set of those that are <h1>\u2013<h6> headings."""
    parser = TextLines()
    parser.feed(page)
    lines = (clean(l) for l in "".join(parser.parts).split("\n"))
    return [l for l in lines if l], {h for h in parser.heads if h}


# colon only: "16.10." is a date, "18:30" is a kick-off time
CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")


HEADING_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\b")


def headings(lines):
    """Every weekday heading on the page as (line index, weekday, (day, month) or None).

    Fixture lines are dropped here, not later: Gatorade lists home games the same way a
    menu heading looks, "Perjantai 16.10. 18:30", and only the clock tells them apart.
    """
    out = []
    for i, line in enumerate(lines):
        low = line.lower()
        wd = next((w for w, name in enumerate(WEEKDAYS) if low.startswith(name)), None)
        if wd is None or CLOCK.search(line):
            continue
        m = HEADING_DATE.search(line)
        out.append((i, wd, (int(m.group(1)), int(m.group(2))) if m else None))
    return out


def off_by(day, dm):
    """Days between `day` and the (day, month) written in a heading, or None if unreadable.

    Both years around are tried, so a 2.1. heading read on 30.12. is one day out rather
    than a year, and an impossible date like 31.11. is simply not a date.
    """
    diffs = []
    for year in (day.year - 1, day.year, day.year + 1):
        try:
            diffs.append(abs((date(year, dm[1], dm[0]) - day).days))
        except ValueError:
            pass
    return min(diffs) if diffs else None


def this_week(heads, day):
    """True if some other heading carries the date its weekday has in `day`'s week.

    That is the proof the page really is this week's list, which is what makes it safe to
    believe a weekday name over the date printed beside it.
    """
    monday = day - timedelta(days=day.weekday())
    return any(wd != day.weekday() and dm is not None
               and dm == ((monday + timedelta(days=wd)).day, (monday + timedelta(days=wd)).month)
               for _, wd, dm in heads)


def heading_for(heads, day, r):
    """The heading line that starts `day`'s menu, or None.

    The date decides when it is right. When it is not, the weekday name can still be
    trusted, but only under conditions that leave no other day it could mean: the chef
    mistypes the date now and then — "Torstai 12.11." followed by "Perjantai 12.11." —
    and a whole day of menus should not be lost to a typo. So the weekday may stand in
    for the date only when the rest of the page is demonstrably this week's list, that
    weekday occurs exactly once on it, and the date written is a near miss rather than
    another week's. Anything else keeps the old answer: nothing, and retry tomorrow.
    """
    same = [h for h in heads if h[1] == day.weekday()]
    want = (day.day, day.month)
    for h in same:
        if h[2] == want:
            return h, False
    if r.get("week_check"):
        # 3. Linja dates nothing: the page states its week number, checked by the caller
        for h in same:
            if h[2] is None:
                return h, False
    if len(same) == 1 and same[0][2] is not None and this_week(heads, day):
        slip = off_by(day, same[0][2])
        if slip is not None and slip <= 3:
            return same[0], True
    return None, False


def today_text(page, day, r):
    """Lines between today's weekday heading and the next weekday heading (or a stop marker)."""
    lines, page_heads = page_lines(page)
    if r.get("week_check"):
        weeks = [int(m.group(1)) for l in lines if (m := re.match(r"vko\s*(\d+)$", l, re.I))]
        if day.isocalendar().week not in weeks:
            return None
    heads = headings(lines)
    head, typo = heading_for(heads, day, r)
    if head is None:
        return None
    i, _, dm = head
    if typo:
        print(f"{r['key']}: {WEEKDAYS[day.weekday()]} {day.day}.{day.month}. is headed "
              f"{dm[0]}.{dm[1]}. on the page — taking the weekday", file=sys.stderr)
    line = lines[i]
    # keep extra words in the heading, e.g. "PERJANTAI – STEAK FRIDAY"
    extra = re.sub(r"^\w+\s*|\d{1,2}\.\d{1,2}\.?(\d{4})?|[*–-]", " ", line).strip()
    found = [extra.title()] if extra else []
    for nxt in lines[i + 1:]:
        low = nxt.lower()
        if any(low.startswith(w) for w in WEEKDAYS) or any(nxt.startswith(s) for s in r.get("stops", [])):
            break
        if r.get("stop_at_heading") and nxt in page_heads:
            break
        found.append(nxt.lstrip("•· ").strip())
    return structure([l for l in found if l], r.get("notes", [])) or None


PRICE = re.compile(r"\d+,\d{2}\s*€$")


def structure(lines, notes):
    """Group dishes under price headings ("Noutopöytä 13,80€") and join continuation lines.

    Returns a list of plain strings and {"title", "items"} groups. A line starting in lowercase
    continues the previous line; a line starting with a note prefix ends the current group.
    """
    out = []
    for line in lines:
        if out and line[:1].islower():
            prev = out[-1]
            if isinstance(prev, str):
                out[-1] = f"{prev} {line}"
            elif prev["items"]:
                prev["items"][-1] += f" {line}"
            else:
                prev["title"] += f" {line}"
        elif PRICE.search(line):
            out.append({"title": line, "items": []})
        elif out and isinstance(out[-1], dict) and not any(line.startswith(n) for n in notes):
            out[-1]["items"].append(line)
        else:
            out.append(line)
    return out


def lines_html(lines):
    items = []
    for line in lines:
        if isinstance(line, str):
            items.append(f"<li>{html.escape(line)}</li>")
        else:
            sub = "".join(f"<li>{html.escape(i)}</li>" for i in line["items"])
            items.append(f"<li><strong>{html.escape(line['title'])}</strong>{f'<ul>{sub}</ul>' if sub else ''}</li>")
    return "<ul>" + "".join(items) + "</ul>"


# "vko 41", "vko41", "vk_41", "viikko 41" — and the number may sit anywhere in the name,
# not only at its end. Weeks 40–47 were all "Hansa ig vko NN.png"; week 48 arrived as
# "vko 48 Hansa ig.png" (23.11.2026), the same picture with the words reordered, and a
# pattern that demanded the number directly before the extension simply never saw it.
#
# What must still be rejected is Webflow's downscaled copies of the same upload, which is
# the only reason the old pattern was that strict: the CMS serves "…vko 44-p-500.png" and
# "-p-800" alongside the original, and accepting one would put a thumbnail on the page. So
# instead of fixing the number's position, anything may follow it except a "-p-<digits>"
# size suffix. The CMS's duplicate-name suffix — "vko 44(1).png", appended when the chef
# uploads over a name that already exists (seen 26.10.2026, it blanked the whole week) —
# needs no special case any more; it is simply text after the number.
#
# (?!\d) keeps a three-digit number from being read as its first two digits, now that the
# number no longer has to be the last thing in the name.
WEEK_IMAGE = re.compile(
    r'https://[^"\s]+?(?:viikko|vko|vk)(?:%20|[\s_-])*(\d{1,2})(?!\d)'
    r'(?:(?!-p-\d)[^"\s])*?'
    r'\.(?:png|jpe?g|webp)', re.I)


def today_image(page, day):
    """Weekly menu image, only if its 'vko NN' matches the current ISO week.

    A mismatching number is never accepted: showing last week's food as this week's is
    worse than showing nothing and retrying until the new picture appears.
    """
    for m in WEEK_IMAGE.finditer(page):
        if int(m.group(1)) == day.isocalendar().week:
            return m.group(0)
    return None


FAILED = {}  # key -> the error, for the summary and for --strict


def fetch_page(r):
    """The restaurant's page, or None. One broken site must never break the run."""
    try:
        return fetch(r["url"])
    except Exception as e:
        print(f"{r['key']}: {e}", file=sys.stderr)
        FAILED[r["key"]] = e
        return None


def found(result):
    return bool(result.get("lines") or result.get("image"))


def long_date(day):
    """Spelled out — "maanantai 12.10.2026" — because a feed item is read on its own."""
    return f"{WEEKDAYS[day.weekday()]} {day.day}.{day.month}.{day.year}"


def menus_html(day, results, images):
    """Feed-item markup for one day: that day's lists, then the week's picture.

    Same order as the page — the tall picture goes last so the mail opens on the menus.
    The day is named first: a late run tops up several days at once, so items arrive in
    batches, and in a reader or a mail the body is all the viewer has to go by.
    """
    parts = [f'<p><strong>Lounaslista {long_date(day)}</strong>'
             f' · viikko {day.isocalendar().week}</p>']
    for r in DAILY:
        res = results.get(r["key"], {})
        parts.append(f'<h3><a href="{html.escape(r["url"])}">{html.escape(r["name"])}</a></h3>')
        parts.append(lines_html(res["lines"]) if res.get("lines")
                     else f'<p>Ei löytynyt vielä. <a href="{html.escape(r["url"])}">Katso ravintolan sivu</a></p>')
    img = images.get(week_key(day))
    for r in WEEKLY:
        parts.append(f'<h3><a href="{html.escape(r["url"])}">{html.escape(r["name"])} – koko viikon lista</a></h3>')
        parts.append(f'<p><img src="{html.escape(img)}" alt="{html.escape(r["name"])} viikon lounaslista" style="max-width:100%"></p>'
                     if img else f'<p>Ei löytynyt vielä. <a href="{html.escape(r["url"])}">Katso ravintolan sivu</a></p>')
    return "\n".join(parts)


def card(r, body, extra="", cls="", closed=False):
    # no opening hours above a closure note: "Lounas 11.00–14.00 / Ei lounasta" contradicts itself
    hours = "" if closed else f"""
                <p class="lunch-hours">Lounas {r["hours"]}{extra}</p>"""
    return f"""            <section class="legal-section lunch-card{cls}">
                <h3><a href="{html.escape(r["url"])}">{html.escape(r["name"])}</a></h3>{hours}
                {body}
            </section>"""


def missing_note(r):
    return (f'<p class="lunch-note">Päivän listaa ei löytynyt. '
            f'<a href="{html.escape(r["url"])}">Katso ravintolan sivu</a></p>')


def week_cards(days, images):
    """The weekly picture, rendered once per distinct ISO week on the page."""
    out = []
    for wk in dict.fromkeys(week_key(d) for d in days):
        num = wk.split("-")[1].lstrip("0")
        img = images.get(wk)
        for r in WEEKLY:
            body = (f'<a href="{html.escape(img)}"><img src="{html.escape(img)}" '
                    f'alt="{html.escape(r["name"])} viikon lounaslista" loading="lazy"></a>'
                    if img else
                    f'<p class="lunch-note">Viikon {num} lista ei ole vielä julkaistu. '
                    f'<a href="{html.escape(r["url"])}">Katso ravintolan sivu</a></p>')
            out.append(card(r, body, f' · koko viikon lista (vko {num})', " lunch-week-card"))
    return out


def day_tabs(days, results_by_day, active):
    buttons = []
    for d in days:
        has = has_lists(results_by_day.get(d.isoformat(), {}))
        buttons.append(
            f'<button type="button" class="lunch-tab" data-date="{d.isoformat()}"'
            f'{" aria-current=\"true\"" if d == active else ""}'
            f'{"" if has else " data-empty=\"true\""}>'
            f'<span class="lunch-tab-day">{SHORT[d.weekday()]}</span>'
            f'<span class="lunch-tab-date">{d.day}.{d.month}.</span></button>')
    return ('        <nav class="lunch-tabs" aria-label="Viikonpäivä">\n'
            f'            {"".join(buttons)}\n        </nav>')


def day_sections(days, results_by_day, active):
    out = []
    for d in days:
        results = results_by_day.get(d.isoformat(), {})
        cards = []
        for r in DAILY:
            res = results.get(r["key"], {})
            cards.append(card(r, lines_html(res["lines"]) if res.get("lines") else missing_note(r),
                              closed=bool(res.get("closed"))))
        # id = the date: a feed item links to .../lunch/#2026-10-19 and opens on that day
        out.append(f"""        <section class="lunch-day" id="{d.isoformat()}" data-date="{d.isoformat()}"{"" if d == active else " hidden"}>
            <h2 class="lunch-day-title">{WEEKDAYS[d.weekday()].capitalize()} {d.day}.{d.month}.</h2>
{chr(10).join(cards)}
        </section>""")
    return out


def page_html(days, updated, results_by_day, images):
    today = datetime.now(TZ).date()
    # the tab open on arrival: today when the shown week contains it, else the first day
    # that actually has menus, else Monday
    active = next((d for d in days if d == today),
                  next((d for d in days if has_lists(results_by_day.get(d.isoformat(), {}))), days[0]))
    cards = (day_tabs(days, results_by_day, active)
             + "\n" + "\n".join(day_sections(days, results_by_day, active))
             # the week picture is not per day, so it sits below the tabs rather than in them
             + "\n" + "\n".join(week_cards(days, images)))
    # the whole week, not the open tab: the page is built ahead of time and the viewer's
    # clock (or a click) picks the tab, so a day in the headline goes stale on screen
    first, last = days[0], days[-1]
    span = (f"{first.day}.–{last.day}.{last.month}." if first.month == last.month
            else f"{first.day}.{first.month}.–{last.day}.{last.month}.")
    title = f"Lounas viikko {first.isocalendar().week}"
    return f"""<!DOCTYPE html>
<html lang="fi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="robots" content="noindex">
    <link rel="stylesheet" href="../../style.css">
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;600;700&display=swap">
    <link rel="icon" href="../../favicon.ico" type="image/x-icon">
    <link rel="alternate" type="application/rss+xml" title="Lounas" href="feed.xml">
    <title>{title} | punkQ</title>
    <style>
        .lunch-card {{ margin-bottom: 20px; padding: 24px; }}
        .lunch-card h3 {{ margin-top: 0; }}
        .lunch-card h3 a {{ color: var(--text); text-decoration: none; }}
        .lunch-card ul {{ margin-bottom: 0; }}
        .lunch-card li {{ margin-bottom: 4px; }}
        .lunch-card li strong {{ color: var(--text); font-weight: 600; }}
        .lunch-card ul ul {{ margin: 4px 0 8px; }}
        .lunch-card img {{ width: 100%; border-radius: 12px; margin-top: 8px; }}
        .lunch-hours, .lunch-note {{ font-size: 14px; }}
        .lunch-day {{ margin-top: 24px; }}
        .lunch-day-title {{ margin-bottom: 12px; }}
        .lunch-week {{ color: var(--glow); font-size: 15px; font-weight: 400; }}
        .lunch-day-when {{ color: var(--glow); font-size: 14px; letter-spacing: .08em;
            text-transform: uppercase; display: block; }}
        .lunch-day[hidden], .lunch-week-card[hidden] {{ display: none; }}
        .lunch-tabs {{ display: flex; gap: 8px; margin-top: 24px; }}
        .lunch-tab {{ flex: 1; display: flex; flex-direction: column; gap: 2px; padding: 10px 4px;
            border: 1px solid rgba(255,255,255,.14); border-radius: 12px; background: transparent;
            color: var(--text); font: inherit; cursor: pointer; opacity: .62; }}
        .lunch-tab:hover {{ opacity: .9; }}
        .lunch-tab[aria-current="true"] {{ opacity: 1; border-color: var(--glow);
            box-shadow: 0 0 0 1px var(--glow) inset; }}
        .lunch-tab[data-empty] .lunch-tab-day {{ text-decoration: line-through; }}
        .lunch-tab-day {{ font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }}
        .lunch-tab-date {{ font-size: 12px; opacity: .75; }}
        .lunch-week-card {{ margin-top: 28px; }}
        @media (max-width: 600px) {{ .legal-page {{ padding: 48px 16px; }} .lunch-card {{ padding: 18px; }} }}
    </style>
</head>
<body>
    <main class="legal-page">
        <div class="legal-header">
            <a class="back-link" href="/products/">← Products</a>
            <h1>{title}</h1>
            <p>{span} · Päivitetty {updated} · <a href="feed.xml" style="color:var(--glow)">RSS</a></p>
        </div>
{cards}
    </main>
    <script>
        // The page is built ahead of the day it is read, so the viewer's own clock decides
        // which tab opens; the week's days are all present, only one panel is shown.
        (function () {{
            var p = function (n) {{ return String(n).padStart(2, "0"); }};
            var now = new Date();
            var iso = function (d) {{
                return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
            }};
            var today = iso(now);
            // from date parts, not +24h: the DST night in October is 25 hours long
            var tomorrow = iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1));
            var tabs = [].slice.call(document.querySelectorAll(".lunch-tab"));
            var panels = [].slice.call(document.querySelectorAll(".lunch-day"));

            function show(date) {{
                tabs.forEach(function (t) {{
                    if (t.dataset.date === date) {{ t.setAttribute("aria-current", "true"); }}
                    else {{ t.removeAttribute("aria-current"); }}
                }});
                panels.forEach(function (sec) {{ sec.hidden = sec.dataset.date !== date; }});
            }}

            function hashDate() {{
                var h = location.hash.replace("#", "");
                return tabs.some(function (t) {{ return t.dataset.date === h; }}) ? h : "";
            }}

            // a feed item links to #<date>, so that day wins; otherwise the page is built
            // ahead of time and the viewer's own clock picks the open tab
            var fallback = tabs.filter(function (t) {{ return t.dataset.date === today; }})[0]
                || tabs.filter(function (t) {{ return !t.hasAttribute("data-empty"); }})[0]
                || tabs[0];
            var pick = hashDate() || (fallback ? fallback.dataset.date : "");
            if (pick) show(pick);
            // the panel was hidden while the browser handled the anchor, so scroll it in now
            if (hashDate()) {{
                var target = document.getElementById(hashDate());
                if (target) target.scrollIntoView();
            }}
            window.addEventListener("hashchange", function () {{
                var d = hashDate();
                if (d) show(d);
            }});
            tabs.forEach(function (t) {{
                t.addEventListener("click", function () {{ show(t.dataset.date); }});
            }});

            panels.forEach(function (sec) {{
                var when = sec.dataset.date === today ? "Tänään"
                    : sec.dataset.date === tomorrow ? "Huomenna" : "";
                if (!when) return;
                var title = sec.querySelector(".lunch-day-title");
                var tag = document.createElement("span");
                tag.className = "lunch-day-when";
                tag.textContent = when;
                title.insertBefore(tag, title.firstChild);
            }});
        }})();
    </script>
</body>
</html>
"""


def pub_date(day, seen=None):
    """06.00 Helsinki on the lunch day itself.

    The feed carries whatever has been scraped, so it cannot also decide when a day is read:
    runs land 2–7 hours after their cron, and several crons in a morning collapse into one
    run, so any attempt to release a day at a chosen hour just made the delivery as erratic
    as the scheduler. Stamping each item with its own day instead leaves that to the reader —
    the same bargain the page makes, where all five days ship and the browser's own clock
    picks the one on screen. The stamps are a day apart, so ordering is unambiguous.

    ZoneInfo gives +0300 or +0200 as the date falls either side of the October change, so it
    is 06.00 local all year. 'seen' is a stamp from an earlier version of this script: a day
    already delivered under it keeps it, rather than being mailed a second time.
    """
    return format_datetime(datetime.fromisoformat(seen) if seen
                           else datetime(day.year, day.month, day.day, 6, 0, tzinfo=TZ))


def feed_xml(items, seen):
    entries = []
    for it in items:
        pub = pub_date(date.fromisoformat(it["date"]), seen.get(it["date"]))
        entries.append(f"""  <item>
    <title>{html.escape(it["title"])}</title>
    <link>{SITE_URL}#{it["date"]}</link>
    <guid isPermaLink="false">lounas-{it["date"]}</guid>
    <pubDate>{pub}</pubDate>
    <description><![CDATA[{it["html"].replace("]]>", "]]&gt;")}]]></description>
  </item>""")
    built = format_datetime(datetime.now(TZ).replace(microsecond=0))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>Lounaslista</title>
  <link>{SITE_URL}</link>
  <!-- where the feed itself lives: a reader handed a copy can still find the original -->
  <atom:link href="{SITE_URL}feed.xml" rel="self" type="application/rss+xml"/>
  <description>Päivän lounaslistat lähiravintoloista</description>
  <language>fi</language>
  <lastBuildDate>{built}</lastBuildDate>
{chr(10).join(entries)}
</channel>
</rss>
"""

USAGE = """Usage: fetch.py [--only KEY[,KEY...]] [--strict] [--list]

  --only   fetch just these restaurants (e.g. --only gatorade). Days already
           held for the others are kept and still rendered, so the page and
           feed stay complete; only the fetching is narrowed.
  --strict exit 1 if any restaurant could not be fetched. For manual runs —
           the scheduled run leaves this off on purpose, so a known block
           does not paint every run red.
  --list   print the restaurant keys and exit.

Env: LUNCH_DATE=YYYY-MM-DD renders the week containing that date.
"""


def parse_args(argv):
    """--only/--strict/--list, hand-rolled: the script is stdlib-only by design."""
    only, strict = None, False
    rest = list(argv)
    while rest:
        a = rest.pop(0)
        if a in ("-h", "--help"):
            print(USAGE)
            raise SystemExit(0)
        elif a == "--list":
            for r in RESTAURANTS:
                print(f"{r['key']:<10} {r['name']}")
            raise SystemExit(0)
        elif a == "--strict":
            strict = True
        elif a == "--only":
            if not rest:
                raise SystemExit("--only needs a value, e.g. --only gatorade")
            only = rest.pop(0)
        elif a.startswith("--only="):
            only = a.split("=", 1)[1]
        else:
            raise SystemExit(f"Unknown argument {a!r}\n\n{USAGE}")
    keys = None
    if only is not None:
        keys = [k.strip() for k in only.split(",") if k.strip()]
        known = {r["key"] for r in RESTAURANTS}
        bad = [k for k in keys if k not in known]
        if bad:
            raise SystemExit(
                f"Unknown restaurant key(s): {', '.join(bad)}\n"
                f"Known keys: {', '.join(sorted(known))}")
    return keys, strict


def report(wanted, strict):
    """What could not be fetched. Printed last so it is the thing left on screen."""
    if not FAILED:
        return 0
    print()
    print(f"{len(FAILED)} of {len(wanted)} site(s) could not be fetched:")
    for key, err in FAILED.items():
        name = next((r["name"] for r in RESTAURANTS if r["key"] == key), key)
        print(f"  {key:<10} {name}: {err}")
        if "403" in str(err):
            print("             403 = refused. gatoradecenter.fi has blocked GitHub's")
            print("             runners since 4.11.2026; it answers a home connection.")
            print("             See .github/lunch/TODO.md. Do not route around it.")
    print()
    print("Whatever was already held is still rendered — the page and feed are")
    print("never left half-written by a failed fetch.")
    return 1 if strict else 0


def main(keys=None, strict=False):
    wanted = [r for r in RESTAURANTS if keys is None or r["key"] in keys]
    now = datetime.now(TZ)
    if os.environ.get("LUNCH_DATE"):
        shown = week_days(date.fromisoformat(os.environ["LUNCH_DATE"]))
    else:
        # on a weekend the week worth showing is the one starting Monday
        today = now.date()
        shown = week_days(today if today.weekday() < 5 else next_weekday(today))
    # next week costs no extra requests — the same page is parsed for both — and means
    # Monday is already in hand by the time it becomes the shown week
    targets = shown + week_days(shown[0] + timedelta(days=7))

    state_file = OUT / "lunch.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    # anything older than the shown week is dropped; the days within it are kept, since the
    # tabs cover Mon–Fri including the ones already gone
    results_by_day = {k: v for k, v in state.get("days", {}).items() if k >= shown[0].isoformat()}
    images = dict(state.get("images", {}))

    new = 0
    for d in targets:
        results_by_day.setdefault(d.isoformat(), {})
    for r in [x for x in DAILY if keys is None or x["key"] in keys]:
        missing = [d for d in targets if not found(results_by_day[d.isoformat()].get(r["key"], {}))]
        if not missing:
            continue
        page = fetch_page(r)  # once per restaurant: every weekday is on the same page
        if page is None:
            continue
        for d in missing:
            lines = today_text(page, d, r)
            got = {"lines": lines} if lines else {}
            new += found(got)
            results_by_day[d.isoformat()][r["key"]] = got
        hits = [str(d.day) for d in missing if found(results_by_day[d.isoformat()][r["key"]])]
        print(f"{r['key']}: +{len(hits)} of {len(missing)} missing days{' (' + ', '.join(hits) + '.)' if hits else ''}")

    for wk in dict.fromkeys(week_key(d) for d in targets):
        if images.get(wk):
            continue
        d = next(x for x in targets if week_key(x) == wk)
        for r in [x for x in WEEKLY if keys is None or x["key"] in keys]:
            page = fetch_page(r)
            img = today_image(page, d) if page else None
            if img:
                images[wk] = img
                new += 1
            print(f"{wk} {r['key']}: {'found' if img else 'missing'}")

    rendered = [d.isoformat() for d in shown]
    if not new and state.get("rendered") == rendered and state.get("format") == FORMAT:
        print("Nothing new, no changes written.")
        return report(wanted, strict)

    updated = f"{now.day}.{now.month}. klo {now:%H.%M}"  # %-d is glibc-only, breaks on Windows
    target_isos = [d.isoformat() for d in targets]
    # Stamps from the versions that pinned pubDate to the run: a day already delivered under
    # one keeps it, so moving to a 06.00 stamp does not mail this week over again. No new
    # entries are added, so the map empties as those days leave the feed.
    seen = {f["date"]: (f["seen"] if f.get("seen") else parsedate_to_datetime(f["pub"]).isoformat())
            for f in state.get("feed", []) if f.get("seen") or f.get("pub")}
    seen.update(state.get("seen", {}))

    feed = [{"date": f["date"], "title": f["title"], "html": f["html"]}
            for f in state.get("feed", []) if f["date"] not in target_isos]
    for d in targets:
        iso = d.isoformat()
        # every day that has menus, as far ahead as the scrape got: the feed is a copy of
        # what is known, and which day to read is the reader's business, not the scheduler's
        if not has_lists(results_by_day[iso]):
            continue
        feed.append({"date": iso,
                     # the full date in the title too: a reader may group items by their own
                     # fetch time, and then "ma 12.10." is the only thing naming the day
                     "title": f"Lounas {SHORT[d.weekday()]} {d.day}.{d.month}.{d.year}",
                     "html": menus_html(d, results_by_day[iso], images)})
    feed = sorted(feed, key=lambda f: f["date"], reverse=True)[:FEED_DAYS]
    seen = {k: v for k, v in seen.items() if k in {f["date"] for f in feed}}
    images = {k: v for k, v in images.items() if k in {week_key(d) for d in targets}}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(page_html(shown, updated, results_by_day, images), encoding="utf-8")
    (OUT / "feed.xml").write_text(feed_xml(feed, seen), encoding="utf-8")
    state_file.write_text(json.dumps(
        {"updated": updated, "format": FORMAT, "rendered": rendered, "seen": seen,
         "images": images, "days": results_by_day, "feed": feed},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    got = sum(found(v) for d in rendered for v in results_by_day[d].values())
    print(f"Wrote {OUT} (week {week_key(shown[0])}: {got}/{len(DAILY) * len(shown)} lists, "
          f"{len(images)} week image(s))")
    return report(wanted, strict)


if __name__ == "__main__":
    sys.exit(main(*parse_args(sys.argv[1:])))
