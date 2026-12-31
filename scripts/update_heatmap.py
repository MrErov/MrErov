#!/usr/bin/env python3
"""Generate Dark & Light Audit Dossier contribution heatmap SVGs from live GitHub data."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.request
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "MrErov")
REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "assets" / "readme"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

THEMES = {
    "dark": {
        "bg": "#171512",
        "border": "#363128",
        "rule": "#e6dcc8",
        "rule_soft": "#342f26",
        "ink": "#f2ebdc",
        "muted": "#9c917c",
        "signal": "#d95338",
        "pass": "#52c480",
        "levels": ["#24201a", "#52271e", "#873624", "#bd442b", "#f06748"],
    },
    "light": {
        "bg": "#f2ebdc",
        "border": "#c7bba2",
        "rule": "#1c1b18",
        "rule_soft": "#cfc3aa",
        "ink": "#1c1b18",
        "muted": "#655c4b",
        "signal": "#a8321e",
        "pass": "#22543f",
        "levels": ["#e2d7bf", "#dfb1a4", "#cf7c68", "#b4462f", "#8b2817"],
    },
}

SERIF = "Georgia, 'Times New Roman', serif"
MONO = "ui-monospace, 'Cascadia Mono', 'SFMono-Regular', Menlo, Consolas, monospace"


def fetch_via_graphql(username: str, token: str) -> tuple[int, list[list[tuple[str, int, int]]]]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "MrErov-Heatmap-Generator",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = []
    for w in cal["weeks"]:
        days = [
            (d["date"], int(d["contributionCount"]), LEVEL_MAP.get(d["contributionLevel"], 0))
            for d in w["contributionDays"]
        ]
        weeks.append(days)
    return int(cal["totalContributions"]), weeks


def fetch_via_public_html(username: str) -> tuple[int, list[list[tuple[str, int, int]]]]:
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    total_match = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html)
    total = int(total_match.group(1).replace(",", "")) if total_match else 0

    cells = re.findall(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="([0-4])"', html
    )
    if not cells:
        cells = re.findall(
            r'data-level="([0-4])"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', html
        )
        cells = [(d, lvl) for lvl, d in cells]

    day_map: dict[str, int] = {}
    for date_str, lvl_str in cells:
        day_map[date_str] = int(lvl_str)

    sorted_dates = sorted(day_map.keys())
    weeks: list[list[tuple[str, int, int]]] = []
    current_week: list[tuple[str, int, int]] = []
    for d_str in sorted_dates:
        d_obj = dt.date.fromisoformat(d_str)
        # GitHub weeks start on Sunday (weekday() == 6)
        if d_obj.weekday() == 6 and current_week:
            weeks.append(current_week)
            current_week = []
        lvl = day_map[d_str]
        current_week.append((d_str, 1 if lvl > 0 else 0, lvl))
    if current_week:
        weeks.append(current_week)

    return total, weeks


def compute_streaks(weeks: list[list[tuple[str, int, int]]]) -> tuple[int, int]:
    all_days = [day for w in weeks for day in w]
    all_days.sort(key=lambda x: x[0])

    longest = 0
    run = 0
    for _, count, level in all_days:
        if count > 0 or level > 0:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0

    # Current streak: walk backwards from the last day (allow today to still be 0)
    current = 0
    idx = len(all_days) - 1
    if idx >= 0 and all_days[idx][1] == 0 and all_days[idx][2] == 0:
        idx -= 1
    while idx >= 0 and (all_days[idx][1] > 0 or all_days[idx][2] > 0):
        current += 1
        idx -= 1

    return current, longest


def render_heatmap_svg(
    mode: str,
    t: dict,
    total: int,
    current_streak: int,
    longest_streak: int,
    weeks: list[list[tuple[str, int, int]]],
) -> str:
    recent_weeks = weeks[-26:]
    cell = 22
    gap = 5
    step = cell + gap
    origin_x = 48
    origin_y = 84

    rects = []
    month_labels = []
    last_month = ""
    for col_idx, week in enumerate(recent_weeks):
        x = origin_x + col_idx * step
        if week:
            m_name = dt.date.fromisoformat(week[0][0]).strftime("%b").upper()
            if m_name != last_month and col_idx <= 24:
                month_labels.append(
                    f'    <text x="{x}" y="286" font-family="{MONO}" font-size="12" font-weight="700" fill="{t["muted"]}" letter-spacing="0.8">{m_name}</text>'
                )
                last_month = m_name
        for day_str, _, level in week:
            d_obj = dt.date.fromisoformat(day_str)
            # Sunday=0 .. Saturday=6
            row_idx = (d_obj.weekday() + 1) % 7
            y = origin_y + row_idx * step
            fill = t["levels"][max(0, min(4, level))]
            rects.append(
                f'    <rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="{fill}"/>'
            )

    legend_rects = []
    for i, color in enumerate(t["levels"]):
        lx = 1018 + i * 16
        legend_rects.append(f'    <rect x="{lx}" y="30" width="12" height="12" rx="2" fill="{color}"/>')

    rects_str = "\n".join(rects)
    months_str = "\n".join(month_labels)
    legend_str = "\n".join(legend_rects)

    return f"""<svg xmlns="http://www.w3.org/2000/svg"
     width="1200" height="308" viewBox="0 0 1200 308"
     role="img" aria-labelledby="hm-title hm-desc">
  <title id="hm-title">Contribution Ledger — Last 26 Weeks</title>
  <desc id="hm-desc">Live GitHub contribution heatmap for {USERNAME}: {current_streak} day current streak, {longest_streak} day longest streak, and {total:,} contributions in the last year.</desc>

  <rect x="1" y="1" width="1198" height="306" rx="6" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1.5"/>

  <!-- Header -->
  <text x="48" y="42" font-family="{MONO}" font-size="16" font-weight="700" fill="{t['muted']}" letter-spacing="1.6">CONTRIBUTION LEDGER · LAST 26 WEEKS</text>
  <text x="1008" y="41" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="700" fill="{t['muted']}" letter-spacing="0.8">LESS</text>
{legend_str}
  <text x="1152" y="41" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="700" fill="{t['muted']}" letter-spacing="0.8">MORE</text>
  <line x1="48" y1="58" x2="1152" y2="58" stroke="{t['rule']}" stroke-width="2"/>

  <!-- Heatmap matrix -->
  <g id="heatmap-grid">
{rects_str}
  </g>
  <g id="month-labels">
{months_str}
  </g>

  <!-- Vertical divider -->
  <line x1="784" y1="78" x2="784" y2="284" stroke="{t['border']}" stroke-width="1.2"/>

  <!-- Right metrics column -->
  <g id="streak-metrics" transform="translate(818, 82)">
    <text x="0" y="16" font-family="{MONO}" font-size="13" font-weight="700" fill="{t['muted']}" letter-spacing="1.2">CURRENT STREAK</text>
    <text x="0" y="54" font-family="{SERIF}" font-size="36" font-weight="700" fill="{t['signal']}" letter-spacing="-0.6">{current_streak} days</text>
    <line x1="0" y1="70" x2="334" y2="70" stroke="{t['rule_soft']}" stroke-width="1"/>

    <text x="0" y="96" font-family="{MONO}" font-size="13" font-weight="700" fill="{t['muted']}" letter-spacing="1.2">LONGEST STREAK</text>
    <text x="0" y="134" font-family="{SERIF}" font-size="36" font-weight="700" fill="{t['ink']}" letter-spacing="-0.6">{longest_streak} days</text>
    <line x1="0" y1="150" x2="334" y2="150" stroke="{t['rule_soft']}" stroke-width="1"/>

    <text x="0" y="176" font-family="{MONO}" font-size="13" font-weight="700" fill="{t['muted']}" letter-spacing="1.2">CONTRIBUTIONS (12 MO)</text>
    <text x="0" y="214" font-family="{SERIF}" font-size="36" font-weight="700" fill="{t['pass']}" letter-spacing="-0.6">{total:,}</text>
  </g>
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        total, weeks = fetch_via_graphql(USERNAME, token)
    else:
        total, weeks = fetch_via_public_html(USERNAME)

    current_streak, longest_streak = compute_streaks(weeks)
    for mode, t in THEMES.items():
        svg = render_heatmap_svg(mode, t, total, current_streak, longest_streak, weeks)
        (OUT_DIR / f"heatmap-{mode}.svg").write_text(svg, encoding="utf-8")

    print(
        f"Updated heatmap SVGs for {USERNAME}: total={total}, current={current_streak}d, longest={longest_streak}d"
    )


if __name__ == "__main__":
    main()
