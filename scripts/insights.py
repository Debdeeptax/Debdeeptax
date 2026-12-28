"""Draws the profile's activity images from live GitHub data. Standard library only."""

import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from html import escape

USER = "Debdeeptax"
COMMITS = 30
LANES = 5
# Notebooks store images inside the file, so their size says little about code.
SKIP_LANGUAGES = {"Jupyter Notebook"}

QUERY = """
query($user: String!) {
  user(login: $user) {
    contributionsCollection {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes {
        name
        languages(first: 20) { edges { size node { name } } }
        defaultBranchRef { target { ... on Commit {
          history(first: 30) { totalCount nodes { oid committedDate } }
        } } }
      }
    }
  }
}
"""

SANS = "font-family=\"-apple-system,'Segoe UI',Helvetica,Arial,sans-serif\""
MONO = "font-family=\"ui-monospace,'Cascadia Mono',Consolas,Menlo,monospace\""
THEMES = {
    "light": {
        "bg": "#ffffff", "ink": "#1d1a26", "sub": "#645e73", "edge": "#dcd8e4",
        "accent": "#6b3fd4", "new": "#1a7f37", "shades": ["#6b3fd4", "#a48be3", "#c9bcea", "#e2dcf1"],
    },
    "dark": {
        "bg": "#131019", "ink": "#f1eef7", "sub": "#a59db6", "edge": "#342e42",
        "accent": "#a98bff", "new": "#4cc46a", "shades": ["#a98bff", "#7459bd", "#51417f", "#3a3154"],
    },
}
WIDTH = 1200


def fetch(token: str) -> dict:
    body = json.dumps({"query": QUERY, "variables": {"user": USER}}).encode()
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {token}", "User-Agent": "profile-insights"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise SystemExit(f"GitHub returned an error: {result['errors'][0]['message']}")
    return result["data"]["user"]


def summarize(user: dict, today: date) -> dict:
    commits, sizes, total = [], Counter(), 0
    projects = [r for r in user["repositories"]["nodes"] if r["name"] != USER]
    for repo in projects:
        for edge in repo["languages"]["edges"]:
            if edge["node"]["name"] not in SKIP_LANGUAGES:
                sizes[edge["node"]["name"]] += edge["size"]
        if repo["defaultBranchRef"]:
            history = repo["defaultBranchRef"]["target"]["history"]
            total += history["totalCount"]
            commits += [(c["committedDate"], c["oid"], repo["name"]) for c in history["nodes"]]
    commits = sorted(commits)[-COMMITS:]

    # The busiest projects get their own lane. The rest share one.
    counts = Counter(name for _, _, name in commits)
    names = [name for name, _ in counts.most_common()]
    own = names if len(names) <= LANES + 1 else names[:LANES]
    lanes = own + (["other projects"] if len(names) > len(own) else [])

    month_ago = (today - timedelta(days=29)).isoformat()
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [day for week in weeks for day in week["contributionDays"]]
    all_bytes = sum(sizes.values()) or 1
    top = [(name, size / all_bytes) for name, size in sizes.most_common(3)]
    if len(sizes) > 3:
        top.append(("Other", 1 - sum(share for _, share in top)))
    return {
        "lanes": lanes,
        "commits": [(when, name if name in own else "other projects") for when, _, name in commits],
        "projects": len(projects),
        "total": total,
        "recent": sum(d["contributionCount"] for d in days if d["date"] >= month_ago),
        "languages": top,
    }


def text(x, y, value, size, fill, font=SANS, weight=400, anchor="start") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" {font} font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def card(height: int, label: str, theme: dict, body: list[str]) -> str:
    frame = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-label="{escape(label)}"><rect x=".5" y=".5" width="{WIDTH - 1}" height="{height - 1}" '
        f'rx="14" fill="{theme["bg"]}" stroke="{theme["edge"]}"/>'
    )
    return "\n".join([frame, *body, "</svg>\n"])


def draw_graph(data: dict, theme: dict) -> str:
    left, right, top, gap = 330, 1136, 128, 52
    lanes, commits = data["lanes"], data["commits"]
    lane_y = {name: top + i * gap for i, name in enumerate(lanes)}
    step = (right - left) / max(len(commits) - 1, 1)
    points = [(left + i * step, lane_y[name]) for i, (_, name) in enumerate(commits)]

    body = [
        text(48, 62, f"My last {len(commits)} commits", 28, theme["ink"], weight=700),
        text(1152, 60, "oldest to newest, one lane per project", 18, theme["sub"], anchor="end"),
    ]
    for name, y in lane_y.items():
        font = SANS if name == "other projects" else MONO
        body.append(text(48, y + 6, name, 18, theme["ink"], font, 600))
        body.append(f'<path d="M{left} {y}H{right}" stroke="{theme["edge"]}" stroke-width="2"/>')

    if points:
        path = f"M{points[0][0]:.1f} {points[0][1]}"
        for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
            middle = (x1 + x2) / 2
            path += f"C{middle:.1f} {y1} {middle:.1f} {y2} {x2:.1f} {y2}"
        body.append(f'<path d="{path}" fill="none" stroke="{theme["accent"]}" stroke-width="3"/>')

    bottom = top + (len(lanes) - 1) * gap + 50
    last_day, last_x = None, -1000.0
    for i, ((when, _), (x, y)) in enumerate(zip(commits, points, strict=True)):
        newest = i == len(points) - 1
        fill = theme["new"] if newest else theme["accent"]
        body.append(
            f'<circle cx="{x:.1f}" cy="{y}" r="{9 if newest else 7}" fill="{fill}" '
            f'stroke="{theme["bg"]}" stroke-width="3"/>'
        )
        day = date.fromisoformat(when[:10])
        if day != last_day and x - last_x > 75:
            same_year = day.year == int(commits[-1][0][:4])
            shown = f"{day.day} {day:%b}" if same_year else f"{day:%b %Y}"
            body.append(text(x, bottom, shown, 17, theme["sub"], anchor="middle"))
            last_x = x
        last_day = day
    label = f"Git graph of my last {len(commits)} commits across " + ", ".join(lanes)
    return card(bottom + 30, label, theme, body)


def draw_stats(data: dict, theme: dict) -> str:
    stats = [
        (data["projects"], "public projects"),
        (data["total"], "commits in them"),
        (data["recent"], "contributions in the last 30 days"),
    ]
    body = []
    for x, (value, label) in zip((48, 330, 612), stats, strict=True):
        body += [text(x, 74, value, 44, theme["ink"], weight=700), text(x, 106, label, 18, theme["sub"])]

    body.append(text(48, 170, "Languages in my code", 20, theme["ink"], weight=700))
    body.append(text(1152, 170, "by size, notebooks not counted", 17, theme["sub"], anchor="end"))
    x = 48.0
    for i, (_, share) in enumerate(data["languages"]):
        width = max(share * 1104 - 3, 2)
        body.append(
            f'<rect x="{x:.1f}" y="190" width="{width:.1f}" height="22" rx="4" fill="{theme["shades"][i]}"/>'
        )
        x += share * 1104
    x = 48
    for i, (name, share) in enumerate(data["languages"]):
        percent = "<1%" if share < 0.01 else f"{share:.0%}"
        body.append(f'<rect x="{x}" y="236" width="14" height="14" rx="3" fill="{theme["shades"][i]}"/>')
        body.append(text(x + 24, 249, f"{name} {percent}", 18, theme["ink"]))
        x += 190
    languages = ", ".join(f"{name} {share:.0%}" for name, share in data["languages"])
    label = "; ".join(f"{value} {name}" for value, name in stats) + f". Languages: {languages}"
    return card(278, label, theme, body)


def main() -> None:
    folder = sys.argv[1] if len(sys.argv) > 1 else "assets"
    data = summarize(fetch(os.environ["GITHUB_TOKEN"]), datetime.now(UTC).date())
    for mode, theme in THEMES.items():
        for name, draw in (("graph", draw_graph), ("stats", draw_stats)):
            with open(f"{folder}/{name}-{mode}.svg", "w", encoding="utf-8", newline="\n") as file:
                file.write(draw(data, theme))


if __name__ == "__main__":
    main()
