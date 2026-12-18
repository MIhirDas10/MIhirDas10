"""Draw the live stats images in assets/:

  stats.svg        past-year contributions, stars, forks and a weekly activity chart
  github-stats.svg all-time commits, PRs, current and longest contribution streak
  languages.svg    share of code per language across your own repositories

Standard library only, so it runs as-is in GitHub Actions (see .github/workflows/stats.yml),
which redraws both every day. The last numbers are kept in assets/stats.json; if a GitHub request
fails, the previous value is reused instead of breaking the images.
Usage: python stats_strip.py [username]
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PROFILE_USER", "MIhirDas10")
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
CACHE = os.path.join(ASSETS, "stats.json")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

ORANGE, BG, TEXT, MUTED = "#ff6a1a", "#111111", "#f2f1ed", "#8f8b84"
NUM_FONT = "Bahnschrift, 'DIN Alternate', 'Roboto Condensed', 'Arial Narrow', sans-serif"
MONO = "ui-monospace, 'Cascadia Mono', SFMono-Regular, Menlo, Consolas, monospace"
CARD_FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"


# --------------------------------------------------------------------------- data

def get(url, api=False, data=None):
    headers = {"User-Agent": "profile-stats-strip"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers, data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def contributions():
    page = get(f"https://github.com/users/{USER}/contributions")
    flat = re.sub(r"\s+", " ", page)
    total = int(re.search(r"([\d,]+) contributions? in the last year", flat).group(1).replace(",", ""))
    counts = {}  # cell id -> count
    for cell, text in re.findall(r'<tool-tip[^>]*for="(contribution-day-component-\d+-\d+)"[^>]*>([^<]*)</tool-tip>', page):
        m = re.match(r"([\d,]+) contribution", html.unescape(text))
        counts[cell] = int(m.group(1).replace(",", "")) if m else 0
    weeks = {}
    for cell, n in counts.items():
        week = int(cell.rsplit("-", 1)[1])
        weeks[week] = weeks.get(week, 0) + n
    dates = dict((cell, day) for day, cell in re.findall(r'<td[^>]*data-date="([\d-]+)"[^>]*id="(contribution-day-component-\d+-\d+)"', page))
    days = [counts.get(cell, 0) for cell, day in sorted(dates.items(), key=lambda kv: kv[1])]
    return {"contributions": total, "weeks": [weeks[k] for k in sorted(weeks)], **streaks(days)}


def streaks(days):
    """Current and longest run of days with at least one contribution (oldest day first).

    Today only breaks the current streak once it is over, so a day without contributions yet
    still counts from yesterday.
    """
    longest = run = 0
    for n in days:
        run = run + 1 if n else 0
        longest = max(longest, run)
    tail = days[:-1] if days and not days[-1] else days
    current = 0
    for n in reversed(tail):
        if not n:
            break
        current += 1
    return {"streak": current, "longest_streak": longest}


def stars_forks():
    stars = forks = 0
    page = 1
    while True:
        repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?type=owner&per_page=100&page={page}", api=True))
        for r in repos:
            stars += r["stargazers_count"]
            forks += r["forks_count"]
        if len(repos) < 100:
            return {"stars": stars, "forks": forks}
        page += 1


def languages():
    """Bytes of code per language across your own repositories (forks and notebooks left out)."""
    total = {}
    page = 1
    while True:
        repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?type=owner&per_page=100&page={page}", api=True))
        for r in repos:
            if r["fork"]:
                continue
            for lang, size in json.loads(get(r["languages_url"], api=True)).items():
                total[lang] = total.get(lang, 0) + size
        if len(repos) < 100:
            break
        page += 1
    total.pop("Jupyter Notebook", None)
    return {"languages": total}


def search_count(kind, query):
    q = urllib.parse.quote(query)
    return json.loads(get(f"https://api.github.com/search/{kind}?q={q}&per_page=1", api=True))["total_count"]


def commits():
    """All-time commits, each counted once.

    Search lists a commit once per repository that holds it, so a commit in a repo and in its
    copy or fork would count twice. Count distinct commit ids instead (search returns up to 1000).
    """
    q = urllib.parse.quote(f"author:{USER}")
    shas, total, page = set(), None, 1
    while page <= 10:
        data = json.loads(get(f"https://api.github.com/search/commits?q={q}&per_page=100&page={page}", api=True))
        total = data["total_count"]
        shas.update(item["sha"] for item in data["items"])
        if len(data["items"]) < 100:
            break
        page += 1
    if total > 1000:  # beyond what search can list: fall back to the raw count
        return {"commits": total}
    return {"commits": len(shas)}


def pull_requests():
    return {"prs": search_count("issues", f"author:{USER} type:pr")}


def collect():
    try:
        with open(CACHE, encoding="utf-8") as fh:
            stats = json.load(fh)
    except (OSError, ValueError):
        stats = {}
    for fetch in (contributions, stars_forks, commits, pull_requests, languages):
        try:
            stats.update(fetch())
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            print(f"{fetch.__name__}: kept previous value ({err})")
    missing = [k for k in ("contributions", "weeks", "stars", "forks", "commits", "prs", "streak", "longest_streak", "languages") if k not in stats]
    if missing:
        sys.exit(f"No data yet for {missing}; run again when GitHub is reachable.")
    with open(CACHE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, indent=1)
        fh.write("\n")
    return stats


# --------------------------------------------------------------------------- strip

def icon_grid(x, y):
    cells = [(0, 0, .45), (1, 0, 1), (0, 1, 1), (1, 1, .7)]
    return "".join(f'<rect x="{x + cx * 15}" y="{y + cy * 15}" width="12" height="12" rx="2.5" fill="{ORANGE}" opacity="{o}"/>'
                   for cx, cy, o in cells)


def icon_star(x, y):
    return (f'<path transform="translate({x},{y}) scale(1.6)" fill="none" stroke="{ORANGE}" stroke-width="1.5" stroke-linejoin="round" '
            'd="M8 .9l2.2 4.5 4.9.7-3.6 3.5.9 4.9L8 12.2l-4.4 2.3.9-4.9L.9 6.1l4.9-.7z"/>')


def icon_fork(x, y):
    return (f'<g transform="translate({x},{y}) scale(1.6)" fill="none" stroke="{ORANGE}" stroke-width="1.5" stroke-linecap="round">'
            '<circle cx="4" cy="2.8" r="1.9"/><circle cx="12" cy="2.8" r="1.9"/><circle cx="8" cy="14" r="1.9"/>'
            '<path d="M4 4.7v1.6c0 1.3 1 2.2 2.2 2.2h3.6c1.2 0 2.2-.9 2.2-2.2V4.7M8 8.5v3.6"/></g>')


def stat(x, icon, value, label, colour):
    return (f'{icon}'
            f'<text x="{x + 46}" y="78" font-family="{NUM_FONT}" font-size="50" font-weight="700" fill="{colour}">{value:,}</text>'
            f'<text x="{x}" y="112" font-family="{MONO}" font-size="15" letter-spacing="1.6" fill="{MUTED}">{label}</text>')


def chart(weeks, x0, x1, top, base):
    step = (x1 - x0) / len(weeks)
    bw = step * .62
    peak = max(weeks) or 1
    bars = []
    for i, v in enumerate(weeks):
        h = 3 if v == 0 else max(6, (base - top) * v / peak)
        op = .22 if v == 0 else .55 + .45 * v / peak
        bars.append(f'<rect x="{x0 + i * step:.1f}" y="{base - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="1.5" fill="{ORANGE}" opacity="{op:.2f}"/>')
    return "".join(bars)


def strip(s):
    W, H = 1200, 150
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{s['contributions']} contributions in the last year, {s['stars']} stars, {s['forks']} forks">
<rect x="3" y="3" width="{W - 6}" height="{H - 6}" rx="14" fill="{BG}" stroke="#ffffff" stroke-width="1.5"/>
{stat(44, icon_grid(44, 40), s['contributions'], "CONTRIBUTIONS / PAST YEAR", ORANGE)}
<line x1="330" y1="34" x2="330" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
{stat(362, icon_star(362, 40), s['stars'], "STARS", TEXT)}
<line x1="486" y1="34" x2="486" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
{stat(518, icon_fork(518, 40), s['forks'], "FORKS", TEXT)}
<line x1="642" y1="34" x2="642" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
<text x="676" y="47" font-family="{MONO}" font-size="15" letter-spacing="1.6" fill="{MUTED}">WEEKLY ACTIVITY</text>
{chart(s['weeks'], 676, 1156, 60, 116)}
<line x1="676" y1="116.75" x2="1156" y2="116.75" stroke="#2a2a2a" stroke-width="1.5"/>
</svg>
"""


# --------------------------------------------------------------------------- stats card

# Octicons (MIT licence, GitHub), 16 x 16
OCT_HISTORY = "M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z"
OCT_PR = "M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z"
FLAME = "M8.2.4c.3 2.6 2.1 3.8 3.5 5.4 1.2 1.4 1.8 2.9 1.8 4.4 0 2.6-2.3 4.8-5.5 4.8S2.5 12.8 2.5 10.2c0-1.9 1-3.4 2.4-4.4-.1 1.4.5 2.4 1.4 2.9C6 6.4 6.6 3.2 8.2.4zm-.7 6.1c-.5 1.4-.6 2.6-.1 3.7-1.3-.2-2-1-2.3-2-.4.6-.6 1.3-.6 2 0 1.7 1.6 3.3 4 3.3s4-1.6 4-3.3c0-1.1-.5-2.2-1.4-3.2-1.3-1.4-2.8-2.5-3.6-4.3-.2.9-.3 1.4.1 2.7.3 1.1 0 1.9-.1 1.1z"
TROPHY = "M3.2 1h9.6v1.2h2.4v1.6c0 2-1.4 3.6-3.3 3.9A4.8 4.8 0 0 1 8.8 10.4V12h2.4v1.6H12V15H4v-1.4h.8V12h2.4v-1.6A4.8 4.8 0 0 1 4.1 7.7C2.2 7.4.8 5.8.8 3.8V2.2h2.4V1zm1.5 1.5v3.8a3.3 3.3 0 0 0 6.6 0V2.5H4.7zM2.3 3.7c.1.9.6 1.6 1.4 2V3.7H2.3zm10 0v2c.8-.4 1.3-1.1 1.4-2h-1.4zM6.3 13.6h3.4V12H6.3v1.6z"


def card(s):
    W, H = 420, 165
    def days(n):
        return f"{n:,} day" if n == 1 else f"{n:,} days"
    rows = [(OCT_HISTORY, "Total Commits:", f"{s['commits']:,}"),
            (OCT_PR, "Total PRs:", f"{s['prs']:,}"),
            (FLAME, "Current Streak:", days(s["streak"])),
            (TROPHY, "Longest Streak (past year):", days(s["longest_streak"]))]
    body = "".join(
        f'<g transform="translate(25,{55 + i * 24})">'
        f'<path fill="{ORANGE}" fill-rule="evenodd" d="{icon}"/>'
        f'<text x="25" y="12.5" class="t">{label}</text>'
        f'<text x="219" y="12.5" class="t">{value}</text></g>'
        for i, (icon, label, value) in enumerate(rows))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub stats: {s['commits']} commits, {s['prs']} pull requests, current streak {s['streak']} days, longest streak {s['longest_streak']} days">
<style>
  .h {{ font: 600 18px {CARD_FONT}; fill: {ORANGE}; }}
  .t {{ font: 700 14px {CARD_FONT}; fill: #e6e3de; }}
</style>
<rect x="0.75" y="0.75" width="{W - 1.5}" height="{H - 1.5}" rx="9.5" fill="{BG}" stroke="#ffffff" stroke-width="1.5"/>
<text x="25" y="35" class="h">GitHub Stats</text>
{body}
</svg>
"""


LANG_COLOURS = {  # GitHub's own language colours
    "JavaScript": "#f1e05a", "C": "#555555", "Python": "#3572A5", "C++": "#f34b7d", "PHP": "#4F5D95",
    "CSS": "#663399", "HTML": "#e34c26", "TypeScript": "#3178c6", "Yacc": "#4B6C4B", "Java": "#b07219",
    "Shell": "#89e051", "Lex": "#DBCA00", "GLSL": "#5686a5", "SCSS": "#c6538c", "Dart": "#00B4AB",
}


def lang_card(s):
    W, H, BAR = 420, 165, 370
    total = sum(s["languages"].values()) or 1
    top = sorted(s["languages"].items(), key=lambda kv: -kv[1])[:6]
    segs, x = [], 0.0
    for name, size in top:
        w = BAR * size / total
        segs.append(f'<rect mask="url(#bar)" x="{x:.2f}" y="0" width="{w:.2f}" height="8" fill="{LANG_COLOURS.get(name, MUTED)}"/>')
        x += w
    if x < BAR - .5:  # everything outside the top six
        segs.append(f'<rect mask="url(#bar)" x="{x:.2f}" y="0" width="{BAR - x:.2f}" height="8" fill="#3a3a3a"/>')
    items = "".join(
        f'<g transform="translate({150 * (i // 3)},{25 + 25 * (i % 3)})">'
        f'<circle cx="5" cy="6" r="5" fill="{LANG_COLOURS.get(name, MUTED)}"/>'
        f'<text x="15" y="10" class="l">{html.escape(name)} {100 * size / total:.2f}%</text></g>'
        for i, (name, size) in enumerate(top))
    label = ", ".join(f"{name} {100 * size / total:.1f}%" for name, size in top)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Most used languages: {label}">
<style>
  .h {{ font: 600 18px {CARD_FONT}; fill: {ORANGE}; }}
  .l {{ font: 400 11px {CARD_FONT}; fill: #e6e3de; }}
</style>
<rect x="0.75" y="0.75" width="{W - 1.5}" height="{H - 1.5}" rx="9.5" fill="{BG}" stroke="#ffffff" stroke-width="1.5"/>
<text x="25" y="35" class="h">Languages</text>
<svg x="25" y="55" width="{BAR}" height="110" overflow="visible">
  <mask id="bar"><rect x="0" y="0" width="{BAR}" height="8" fill="#fff" rx="5"/></mask>
  {"".join(segs)}
  {items}
</svg>
</svg>
"""


def main():
    s = collect()
    for name, svg in (("stats.svg", strip(s)), ("github-stats.svg", card(s)), ("languages.svg", lang_card(s))):
        with open(os.path.join(ASSETS, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(svg)
    print(f"{s['contributions']} contributions, {s['stars']} stars, {s['forks']} forks, "
          f"{s['commits']} commits, {s['prs']} PRs, streak {s['streak']} (longest {s['longest_streak']}), "
          f"{len(s['languages'])} languages")


if __name__ == "__main__":
    main()
