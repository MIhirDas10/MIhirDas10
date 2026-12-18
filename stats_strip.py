"""Draw assets/stats.svg: past-year contributions, stars, forks and a weekly activity chart.

Standard library only, so it runs as-is in GitHub Actions (see .github/workflows/stats.yml).
Usage: python stats_strip.py [username]
"""
import html
import json
import os
import re
import sys
import urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("PROFILE_USER", "MIhirDas10")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "stats.svg")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

ORANGE, BG, TEXT, MUTED = "#ff6a1a", "#111111", "#f2f1ed", "#8f8b84"
NUM_FONT = "Bahnschrift, 'DIN Alternate', 'Roboto Condensed', 'Arial Narrow', sans-serif"
MONO = "ui-monospace, 'Cascadia Mono', SFMono-Regular, Menlo, Consolas, monospace"


def get(url, api=False):
    headers = {"User-Agent": "profile-stats-strip"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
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
    return total, [weeks[k] for k in sorted(weeks)]


def previous():
    """Numbers from the last drawn strip, used if the API is unavailable."""
    try:
        with open(OUT, encoding="utf-8") as fh:
            m = re.search(r'(\d+) stars, (\d+) forks', fh.read())
        return int(m.group(1)), int(m.group(2))
    except (OSError, AttributeError):
        return None


def stars_forks():
    if "STATS_STARS" in os.environ:  # manual override for a local run
        return int(os.environ["STATS_STARS"]), int(os.environ.get("STATS_FORKS", 0))
    try:
        return fetch_stars_forks()
    except OSError as err:
        old = previous()
        if old is None:
            raise
        print(f"GitHub API unavailable ({err}); keeping {old[0]} stars, {old[1]} forks")
        return old


def fetch_stars_forks():
    stars = forks = 0
    page = 1
    while True:
        repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?type=owner&per_page=100&page={page}", api=True))
        for r in repos:
            stars += r["stargazers_count"]
            forks += r["forks_count"]
        if len(repos) < 100:
            return stars, forks
        page += 1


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
    n = len(weeks)
    step = (x1 - x0) / n
    bw = step * .62
    peak = max(weeks) or 1
    bars = []
    for i, v in enumerate(weeks):
        h = 3 if v == 0 else max(6, (base - top) * v / peak)
        op = .22 if v == 0 else .55 + .45 * v / peak
        bars.append(f'<rect x="{x0 + i * step:.1f}" y="{base - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="1.5" fill="{ORANGE}" opacity="{op:.2f}"/>')
    return "".join(bars)


def main():
    total, weeks = contributions()
    stars, forks = stars_forks()
    W, H = 1200, 150
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{total} contributions in the last year, {stars} stars, {forks} forks">
<rect x="3" y="3" width="{W - 6}" height="{H - 6}" rx="14" fill="{BG}" stroke="{ORANGE}" stroke-width="1.5"/>
{stat(44, icon_grid(44, 40), total, "CONTRIBUTIONS / PAST YEAR", ORANGE)}
<line x1="330" y1="34" x2="330" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
{stat(362, icon_star(362, 40), stars, "STARS", TEXT)}
<line x1="486" y1="34" x2="486" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
{stat(518, icon_fork(518, 40), forks, "FORKS", TEXT)}
<line x1="642" y1="34" x2="642" y2="116" stroke="#2a2a2a" stroke-width="1.5"/>
<text x="676" y="47" font-family="{MONO}" font-size="15" letter-spacing="1.6" fill="{MUTED}">WEEKLY ACTIVITY</text>
{chart(weeks, 676, 1156, 60, 116)}
<line x1="676" y1="116.75" x2="1156" y2="116.75" stroke="#2a2a2a" stroke-width="1.5"/>
</svg>
"""
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(svg)
    print(f"{total} contributions, {stars} stars, {forks} forks, {len(weeks)} weeks -> {OUT}")


if __name__ == "__main__":
    main()
