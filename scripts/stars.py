import json
from urllib.request import Request, urlopen
from datetime import date
from collections import Counter
from pathlib import Path


def fetch(endpoint, media="application/vnd.github+json"):
    url = f"https://api.github.com/{endpoint}?per_page=100"
    items = []
    while url:
        with urlopen(Request(url, headers={"Accept": media}), timeout=30) as response:
            items.extend(json.load(response))
            links = response.headers.get("Link", "").split(",")
            url = next((link.split(">")[0].strip("< ") for link in links
                        if 'rel="next"' in link), None)
    return items


def history():
    repos = [r for r in fetch("orgs/AkdenizOS/repos") if not r["private"]]
    days = []
    for repo in repos:
        if repo["stargazers_count"]:
            stars = fetch(f"repos/{repo['full_name']}/stargazers",
                          "application/vnd.github.star+json")
            days.extend(s["starred_at"][:10] for s in stars)
    if len(days) != sum(r["stargazers_count"] for r in repos):
        raise ValueError("Star count mismatch")
    return len(repos), sorted(days)


def chart(repos, days, dark=False):
    months = Counter(int(d[:4]) * 12 + int(d[5:7]) - 1 for d in days)
    today = date.today()
    end = today.year * 12 + today.month - 1
    start = min(min(months, default=end), end - 6)
    step = ((len(days) + 39) // 40 or 1) * 10
    paper = "#10232d" if dark else "#f4f1eb"
    ink = "#f4f1eb" if dark else "#23363e"
    muted = "#b2c6cc" if dark else "#55636b"
    grid = "#304954" if dark else "#d3dddf"
    color = "#58c9d8" if dark else "#08738b"
    gold = "#f3bf64" if dark else "#bb812a"
    svg = [f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 360" width="960" height="360">
<title>AkdenizOS · {repos} public repositories · {len(days)} stars</title>
<rect width="960" height="360" rx="12" fill="{paper}"/>
<g transform="translate(32 25) scale(.84)" color="{ink}"><g id="akdenizos-mark" fill="currentColor"><path d="M25 20C22 27 19 36 19 44Q22 46 26 44C24 36 25 28 28 20Z"/><path d="M26 21C19 10 10 10 3 16C12 13 20 17 26 23Z"/><path d="M26 21C30 10 38 10 45 15C37 14 31 18 26 23Z"/><path d="M26 21C16 17 8 23 6 31C12 26 18 23 26 23Z"/><path d="M26 21C36 17 42 23 42 32C37 26 32 23 26 23Z"/><path d="M26 22C23 16 23 8 29 3C30 10 29 17 26 22Z"/></g></g>
<g font-family="Manrope, Arial, sans-serif" fill="{muted}" font-size="15">
<g font-family="Lora, Georgia, serif" fill="{ink}">
<text x="82" y="55" font-size="29" font-weight="bold">AkdenizOS</text>
<text x="480" y="56" text-anchor="middle" font-size="34">Star History</text>
<text x="920" y="56" text-anchor="end" font-size="38">{len(days)}</text>
</g>
<path transform="translate({890 - 23 * len(str(len(days)))} 41)" fill="{gold}" d="M0 -17 5 -6 17 -5 8 4 10 16 0 10 -10 16 -8 4 -17 -5 -5 -6Z"/>
<text x="920" y="80" text-anchor="end">{repos} public repositories</text>"""]
    left, bottom, height = 68, 304, 184
    for i in range(5):
        y = bottom - i * height / 4
        svg.append(f'<path d="M68 {y}H906" stroke="{grid}" stroke-dasharray="4 5"/>')
        svg.append(f'<text x="{left-15}" y="{y+5}" text-anchor="end">{step*i}</text>')
    labels = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    ticks = {round(i * (end - start) / 6) for i in range(7)}
    total = 0
    points = []
    for i, month in enumerate(range(start, end + 1)):
        total += months[month]
        x = round(left + (906 - left) * i / (end - start), 1)
        y = round(bottom - height * total / (4 * step), 1)
        points.append(f"{x},{y}")
        if i in ticks:
            label = f"{labels[month%12]} {month//12}"
            svg.append(f'<text x="{x}" y="{bottom + 32}" text-anchor="middle">{label}</text>')
    line = "M" + " L".join(points)
    svg.append(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>')
    svg.append(f'<circle cx="906" cy="{y}" r="7" fill="{color}" stroke="{paper}" stroke-width="2"/>')
    svg.append("</g></svg>\n")
    return "\n".join(svg)


if __name__ == "__main__":
    data = history()
    Path("profile/stars.svg").write_text(chart(*data))
    Path("profile/stars-dark.svg").write_text(chart(*data, dark=True))
