#!/usr/bin/env python3
"""
Mario / Pixel Runner - animated GitHub contribution widget.

Fetches a user's contribution calendar from the GitHub GraphQL API, turns every
week into a piece of terrain (flat ground, glowing brick, pipe or floating
"?" block), simulates a parabolic running/jumping path for a pixel-art runner
and writes ONE self-contained SVG: ``dist/mario-contrib.svg``.

GitHub sanitises SVGs embedded in README files (no <script>, no external
fonts/images), so:
  * every sprite is built from <rect> pixels,
  * every animation is a CSS @keyframes rule inside the SVG's <style>.

Environment variables
---------------------
GITHUB_USERNAME   GitHub login to render (default: hoangvu-bit)
GITHUB_TOKEN      Token for the GraphQL API. Missing -> demo data.
STRICT_MODE       "1" -> fail instead of falling back to demo data (CI).
WEEKS             Number of weeks to show, 30..53 (default: 52)
OUTPUT_PATH       Output file (default: dist/mario-contrib.svg)
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import html
import math
import os
import random
import sys
from dataclasses import dataclass
from pathlib import Path

import requests

# --------------------------------------------------------------------------- #
# Configuration                                                               #
# --------------------------------------------------------------------------- #
DEFAULT_USERNAME = "hoangvu-bit"
GRAPHQL_URL = "https://api.github.com/graphql"

# Canvas
W, H = 900, 330
RADIUS = 12

# Palette (Dark Tech + neon cyan)
BG = "#0d1117"
BORDER = "#30363d"
ACCENT = "#00C6FF"
MUTED = "#8b949e"
LEVEL_COLORS = ["#161b22", "#0a3a52", "#00618f", "#0093d1", "#00C6FF"]
GROUND_COLORS = ["#0b141d", "#0c2433", "#0d2f45", "#0e3b57", "#104a6d"]

# Mini contribution grid
CELL, CELL_GAP = 10, 2
CELL_STEP = CELL + CELL_GAP
GRID_Y = 54

# Track / terrain (all heights are "pixels above the ground line")
TILE = 16
GROUND_Y = 288
GROUND_H = 28
BRICK_H = 16
PIPE_H = 30
PIPE_LIP = 1
BLOCK_SIZE = 16
BLOCK_GAP = 70                       # bottom of a "?" block above the ground

# Runner sprite: 12x16 pixel art scaled by PX
PX = 1.5
MARIO_W = 12 * PX                    # 18
MARIO_H = 16 * PX                    # 24
FOOT = MARIO_W / 2 - 2               # half-width of the "feet" collision box

# Physics (expressed in the x-domain because the runner moves at constant speed)
GRAVITY = 0.03                       # y = peak - GRAVITY * dx^2
STEP_UP_BOOST = 8                    # clearance above an obstacle we jump onto
STEP_DOWN_HOP = 4                    # small hop when leaving a platform
BONK_FOOT = BLOCK_GAP - MARIO_H      # foot height at which the head hits a block

X_START, X_END = -30, W + 30         # runner enters/leaves off-screen -> seamless loop
DURATION = 14.0                      # seconds per loop

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# --------------------------------------------------------------------------- #
# Pixel art                                                                   #
# --------------------------------------------------------------------------- #
MARIO_PALETTE = {"R": "#ff4040", "B": "#7a3e12", "S": "#ffcc9e",
                 "O": "#0a84ff", "Y": "#ffe14d"}

_MARIO_TOP = [
    "...RRRRR....",
    "..RRRRRRRRR.",
    "..BBBSSBS...",
    ".BSBSSSBSSS.",
    ".BSBBSSSBSSS",
    ".BBSSSSBBBB.",
    "...SSSSSSS..",
    "..RRORRR....",
    ".RRRORRORRR.",
    "RRRROOOORRRR",
    "SSROYOOYORSS",
    "SSSOOOOOOSSS",
]
MARIO_RUN_A = _MARIO_TOP + [      # wide stride
    "..OOOOOOOO..",
    ".OOO....OOO.",
    ".BBB....BBB.",
    "BBBB....BBBB",
]
MARIO_RUN_B = _MARIO_TOP + [      # legs passing
    "..OOOOOOOO..",
    "...OOOOOO...",
    "...BBBBBB...",
    "..BBBBBBB...",
]
MARIO_JUMP = [                    # fist up, legs tucked
    "...RRRRR..SS",
    "..RRRRRRRRSS",
    "..BBBSSBS.RR",
    ".BSBSSSBSSRR",
    ".BSBBSSSBSSR",
    ".BBSSSSBBBB.",
    "...SSSSSSSR.",
    "..RRORRRRR..",
    ".RRRORRORR..",
    "RRRROOOOR...",
    "SSROYOOYO...",
    "SSSOOOOOO...",
    "SSOOOOOOOO..",
    "..OOOOOOOOO.",
    ".BBBO...OOO.",
    "BBB....BBBB.",
]

QBLOCK = [
    ".KKKKKKKKKKKKKK.",
    "KCCCCCCCCCCCCCCK",
    "KCdCCCCCCCCCCdCK",
    "KCCCCWWWWWCCCCCK",
    "KCCCWWddddWWCCCK",
    "KCCCWWdCCCWWdCCK",
    "KCCCCddCCCWWdCCK",
    "KCCCCCCCCWWddCCK",
    "KCCCCCCCWWddCCCK",
    "KCCCCCCCWWdCCCCK",
    "KCCCCCCCCddCCCCK",
    "KCCCCCCCCCCCCCCK",
    "KCCCCCCCWWCCCCCK",
    "KCdCCCCCCddCCdCK",
    "KCCCCCCCCCCCCCCK",
    ".KKKKKKKKKKKKKK.",
]
QBLOCK_PALETTE = {"K": "#023e5e", "C": "#00b4f0", "d": "#005f8f", "W": "#f0fdff"}
USED_PALETTE = {"K": "#30363d", "C": "#1a222c", "d": "#0d1117", "W": "#1a222c"}

COIN = ["..KK..", ".KCCK.", "KCWCCK", "KCWCCK", "KCWCCK", "KCWCCK", ".KCCK.", "..KK.."]
COIN_PALETTE = {"K": "#0077b6", "C": ACCENT, "W": "#e6faff"}

CODE_GLYPH = [                    # "</>"
    "..#.....#.#..",
    ".#.....#...#.",
    "#.....#.....#",
    ".#...#.....#.",
    "..#.#.....#..",
]
CODE_PALETTE = {"#": ACCENT}


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #
def fmt(v: float, nd: int = 2) -> str:
    """Compact number formatting for SVG/CSS output."""
    if abs(v) < 0.5 * 10 ** -nd:
        return "0"
    return f"{v:.{nd}f}".rstrip("0").rstrip(".")


def pct(v: float) -> str:
    return f"{fmt(min(max(v, 0.0), 100.0), 3)}%"


def pixel_art(rows: list[str], palette: dict[str, str], x0: float, y0: float, px: float) -> str:
    """Render a char-map sprite as <rect>s, merging horizontal runs of one colour."""
    out = []
    for r, row in enumerate(rows):
        c = 0
        while c < len(row):
            ch = row[c]
            if ch == "." or ch not in palette:
                c += 1
                continue
            start = c
            while c < len(row) and row[c] == ch:
                c += 1
            out.append(
                f'<rect x="{fmt(x0 + start * px)}" y="{fmt(y0 + r * px)}" '
                f'width="{fmt((c - start) * px)}" height="{fmt(px)}" fill="{palette[ch]}"/>'
            )
    return "".join(out)


def rect(x, y, w, h, fill, extra: str = "") -> str:
    return (f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
            f'fill="{fill}"{(" " + extra) if extra else ""}/>')


# --------------------------------------------------------------------------- #
# Data model                                                                  #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Day:
    date: dt.date
    count: int
    level: int      # 0..4 (GitHub contribution level)
    weekday: int    # 0 = Sunday


@dataclass
class Contributions:
    username: str
    weeks: list[list[Day]]
    source: str     # "github" | "demo"

    @property
    def days(self) -> list[Day]:
        return [d for w in self.weeks for d in w]

    @property
    def total(self) -> int:
        return sum(d.count for d in self.days)

    @property
    def best_day(self) -> int:
        return max((d.count for d in self.days), default=0)

    @property
    def current_streak(self) -> int:
        days = sorted(self.days, key=lambda d: d.date)
        i = len(days) - 1
        if i >= 0 and days[i].count == 0:      # today not committed yet: still counts
            i -= 1
        streak = 0
        while i >= 0 and days[i].count > 0:
            streak += 1
            i -= 1
        return streak


# --------------------------------------------------------------------------- #
# Data sources                                                                #
# --------------------------------------------------------------------------- #
GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays { date contributionCount contributionLevel weekday }
        }
      }
    }
  }
}
"""
LEVEL_MAP = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
             "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


def fetch_contributions(username: str, token: str, timeout: int = 20) -> Contributions:
    """Fetch the last-year contribution calendar via the GitHub GraphQL API."""
    resp = requests.post(
        GRAPHQL_URL,
        json={"query": GRAPHQL_QUERY, "variables": {"login": username}},
        headers={"Authorization": f"bearer {token}", "User-Agent": "mario-contrib-widget"},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "unknown error") for e in payload["errors"]))
    user = (payload.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found")

    calendar = user["contributionsCollection"]["contributionCalendar"]
    weeks = [
        [
            Day(
                date=dt.date.fromisoformat(d["date"]),
                count=int(d["contributionCount"]),
                level=LEVEL_MAP.get(d["contributionLevel"], 0),
                weekday=int(d["weekday"]),
            )
            for d in week["contributionDays"]
        ]
        for week in calendar["weeks"]
    ]
    return Contributions(username, [w for w in weeks if w], "github")


def _quartile_leveler(counts: list[int]):
    """GitHub-like quartile levels for demo data."""
    nz = sorted(c for c in counts if c > 0)
    if not nz:
        return lambda c: 0
    q = [nz[min(int(len(nz) * f), len(nz) - 1)] for f in (0.25, 0.5, 0.75)]

    def level(c: int) -> int:
        if c <= 0:
            return 0
        return 1 if c <= q[0] else 2 if c <= q[1] else 3 if c <= q[2] else 4
    return level


def mock_contributions(username: str, weeks_count: int) -> Contributions:
    """Deterministic, good-looking fake data for local UI testing."""
    rng = random.Random(f"pixel-runner::{username}")
    today = dt.date.today()
    start = today - dt.timedelta(weeks=weeks_count - 1)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)      # back to Sunday
    n_days = (today - start).days + 1

    sprints: set[int] = set()        # intense coding bursts -> "?" blocks
    for _ in range(6):
        s = rng.randrange(n_days)
        sprints.update(range(s, s + rng.randint(4, 8)))
    breaks: set[int] = set()         # vacations -> flat ground
    for _ in range(3):
        s = rng.randrange(n_days)
        breaks.update(range(s, s + rng.randint(7, 13)))

    raw = []
    for i in range(n_days):
        d = start + dt.timedelta(days=i)
        wd = (d.weekday() + 1) % 7
        wave = 0.5 + 0.5 * math.sin(i / 47.0 * 2 * math.pi + 1.3)
        p = 0.22 + 0.5 * wave - (0.18 if wd in (0, 6) else 0.0)
        if i in breaks:
            c = 0
        elif i in sprints:
            c = rng.randint(9, 24)
        elif rng.random() < p:
            c = 1 + int(rng.expovariate(1 / (1.5 + 5 * wave)))
        else:
            c = 0
        raw.append((d, wd, c))

    level = _quartile_leveler([c for _, _, c in raw])
    weeks: list[list[Day]] = []
    cur: list[Day] = []
    for d, wd, c in raw:
        if wd == 0 and cur:
            weeks.append(cur)
            cur = []
        cur.append(Day(d, c, level(c), wd))
    if cur:
        weeks.append(cur)
    return Contributions(username, weeks, "demo")


def normalize_weeks(weeks: list[list[Day]], n: int) -> list[list[Day]]:
    """Keep the last n weeks; pad older empty weeks for brand-new accounts."""
    weeks = [w for w in weeks if w][-n:]
    while len(weeks) < n:
        first = weeks[0][0].date if weeks else dt.date.today()
        sunday = first - dt.timedelta(days=(first.weekday() + 1) % 7 + 7)
        weeks.insert(0, [Day(sunday + dt.timedelta(days=k), 0, 0, k) for k in range(7)])
    return weeks


# --------------------------------------------------------------------------- #
# Terrain                                                                     #
# --------------------------------------------------------------------------- #
@dataclass
class Tile:
    index: int
    x: float
    total: int
    level: int      # 0 flat | 1 glow floor | 2 brick | 3 pipe | 4 "?" block
    kind: str
    height: float   # solid height above ground (0 for flat / floating blocks)

    @property
    def cx(self) -> float:
        return self.x + TILE / 2


KIND_BY_LEVEL = {0: ("flat", 0), 1: ("glow", 0), 2: ("brick", BRICK_H),
                 3: ("pipe", PIPE_H), 4: ("block", 0)}


def build_tiles(weeks: list[list[Day]], x0: float) -> list[Tile]:
    """One tile per week. Level = percentile rank of the weekly total."""
    totals = [sum(d.count for d in w) for w in weeks]
    nz = sorted(t for t in totals if t > 0)

    def level(t: int) -> int:
        if t <= 0:
            return 0
        if len(nz) == 1:
            return 4
        rank = (bisect.bisect_right(nz, t) - 1) / (len(nz) - 1)
        return 1 if rank < 0.35 else 2 if rank < 0.65 else 3 if rank < 0.86 else 4

    tiles = []
    for i, t in enumerate(totals):
        lv = level(t)
        kind, h = KIND_BY_LEVEL[lv]
        tiles.append(Tile(i, x0 + i * TILE, t, lv, kind, h))
    return tiles


# --------------------------------------------------------------------------- #
# Physics: runner trajectory                                                  #
# --------------------------------------------------------------------------- #
class RunnerPhysics:
    """
    The runner moves right at constant speed, so its height is a function of x.

    height(x) = max( surface(x),  max_k  peak_k - GRAVITY * (x - x_k)^2 )

    * surface(x): highest solid under the runner's feet box (it walks on pipes).
    * every upward step spawns a "hill" peaking just above the new platform,
    * every downward step spawns a small hop,
    * every "?" block spawns a hill whose apex puts the head exactly on the
      block's bottom edge -> the head-bonk happens at a known x / time.

    The upper envelope of equal-curvature parabolas is a ballistic path, it can
    never sink into terrain, and take-off/landing points fall out naturally.
    """

    def __init__(self, tiles: list[Tile]):
        self.tiles = tiles
        self.obstacles = []
        for t in tiles:
            if t.height > 0:
                lip = PIPE_LIP if t.kind == "pipe" else 0
                self.obstacles.append((t.x - lip - FOOT, t.x + TILE + lip + FOOT, t.height))
        self.blocks = [t for t in tiles if t.kind == "block"]
        self.hills = self._build_hills()

    def surface(self, x: float) -> float:
        return max((h for a, b, h in self.obstacles if a < x < b), default=0.0)

    def _build_hills(self) -> list[tuple[float, float]]:
        hills = []
        prev = self.surface(X_START)
        for x in range(X_START + 1, X_END + 1):
            cur = self.surface(x)
            if cur > prev:
                hills.append((float(x), cur + STEP_UP_BOOST))
            elif cur < prev:
                hills.append((float(x - 1), prev + STEP_DOWN_HOP))
            prev = cur
        hills += [(t.cx, float(BONK_FOOT)) for t in self.blocks]
        return hills

    def height(self, x: float) -> float:
        best = self.surface(x)
        for hx, peak in self.hills:
            v = peak - GRAVITY * (x - hx) ** 2
            if v > best:
                best = v
        return best

    def airborne(self, x: float) -> bool:
        return self.height(x) - self.surface(x) > 0.3

    @staticmethod
    def progress(x: float) -> float:
        """Animation progress (0..100 %) at which the runner's centre is at x."""
        return (x - X_START) / (X_END - X_START) * 100.0

    def samples(self) -> list[float]:
        pts = set(float(x) for x in range(X_START, X_END + 1, 2))
        pts.update(hx for hx, _ in self.hills if X_START <= hx <= X_END)
        return sorted(pts)

    def validate(self) -> list[str]:
        issues = []
        for t in self.blocks:
            y = self.height(t.cx)
            if abs(y - BONK_FOOT) > 0.05:
                issues.append(f"block week#{t.index}: apex {y:.2f} != {BONK_FOOT}")
        reach = TILE / 2 + MARIO_W / 2 - 2
        for x in range(X_START, X_END + 1):
            head = self.height(x) + MARIO_H
            for t in self.blocks:
                if abs(x - t.cx) < reach and head > BLOCK_GAP + 0.05:
                    issues.append(f"head clips block week#{t.index} at x={x}")
        return issues


# --------------------------------------------------------------------------- #
# SVG rendering                                                               #
# --------------------------------------------------------------------------- #
def svg_defs() -> str:
    return f"""<defs>
<clipPath id="frame"><rect width="{W}" height="{H}" rx="{RADIUS}"/></clipPath>
<radialGradient id="halo"><stop offset="0" stop-color="{ACCENT}" stop-opacity=".55"/><stop offset="1" stop-color="{ACCENT}" stop-opacity="0"/></radialGradient>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d1117"/><stop offset=".72" stop-color="#0d1117"/><stop offset="1" stop-color="#06263a"/></linearGradient>
<linearGradient id="lineGlow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ACCENT}" stop-opacity="0"/><stop offset=".5" stop-color="{ACCENT}" stop-opacity=".45"/><stop offset="1" stop-color="{ACCENT}" stop-opacity="0"/></linearGradient>
<linearGradient id="pipeBody" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#004a6e"/><stop offset=".35" stop-color="#00C6FF"/><stop offset=".55" stop-color="#0098cf"/><stop offset="1" stop-color="#003550"/></linearGradient>
<linearGradient id="pipeLip" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#005b85"/><stop offset=".3" stop-color="#5fe0ff"/><stop offset=".6" stop-color="#00aee6"/><stop offset="1" stop-color="#004266"/></linearGradient>
<pattern id="bricks" width="16" height="14" patternUnits="userSpaceOnUse" x="0" y="{GROUND_Y}"><path d="M0 .5H16M0 7.5H16M8 0V7M.5 7V14" stroke="#000" stroke-opacity=".4" fill="none"/></pattern>
<g id="qblock" shape-rendering="crispEdges">{pixel_art(QBLOCK, QBLOCK_PALETTE, 0, 0, 1)}</g>
<g id="qused" shape-rendering="crispEdges">{pixel_art(QBLOCK, USED_PALETTE, 0, 0, 1)}</g>
<g id="coin" shape-rendering="crispEdges">{pixel_art(COIN, COIN_PALETTE, 0, 0, 2)}</g>
<g id="code" shape-rendering="crispEdges">{pixel_art(CODE_GLYPH, CODE_PALETTE, 0, 0, 1.5)}</g>
</defs>"""


def svg_stars(username: str, gx0: float, gw: float) -> str:
    rng = random.Random(f"stars::{username}")
    out, tries = [], 0
    while len(out) < 70 and tries < 2000:
        tries += 1
        x, y = rng.uniform(8, W - 8), rng.uniform(40, 235)
        if gx0 - 6 < x < gx0 + gw + 6 and GRID_Y - 14 < y < GRID_Y + 7 * CELL_STEP + 4:
            continue
        size = rng.choice([1, 1, 1.5, 2])
        color = rng.choice(["#c9d1d9", "#c9d1d9", ACCENT, "#7ee3ff"])
        cls = rng.choice(["s1", "s2", "s3"])
        out.append(rect(x, y, size, size, color,
                        f'class="{cls}" style="animation-delay:-{rng.uniform(0, 4):.2f}s"'))
    return "<g>" + "".join(out) + "</g>"


def svg_skyline(username: str) -> str:
    """Dark pixel city on the horizon with faint neon windows."""
    rng = random.Random(f"skyline::{username}")
    out, x = [], 0
    while x < W:
        bw, bh = rng.randint(18, 44), rng.randint(12, 58)
        top = GROUND_Y - bh
        out.append(rect(x, top, bw, bh, "#0c151f"))
        if rng.random() < 0.3:
            out.append(rect(x + bw // 2, top - 6, 1, 6, "#1b2a38"))
        for wy in range(top + 5, GROUND_Y - 4, 6):
            for wx in range(x + 3, x + bw - 3, 5):
                if rng.random() < 0.12:
                    out.append(rect(wx, wy, 2, 2, ACCENT, f'opacity="{rng.uniform(.12, .4):.2f}"'))
        x += bw + rng.randint(0, 6)
    return "<g>" + "".join(out) + "</g>"


def svg_header(data: Contributions) -> str:
    user = html.escape(data.username)
    total = f"{data.total:,}"
    plain = f"> USER: {data.username} // COMMITS: {total}"
    text_w = len(plain) * 7.8
    left = (
        f'<text class="t" x="20" y="30" font-size="13" textLength="{fmt(text_w)}" '
        f'lengthAdjust="spacingAndGlyphs" fill="{MUTED}">'
        f'<tspan fill="{ACCENT}">&gt;</tspan> USER: <tspan fill="#e6edf3">{user}</tspan>'
        f' // COMMITS: <tspan fill="{ACCENT}" font-weight="bold">{total}</tspan></text>'
        + rect(20 + text_w + 4, 19, 8, 14, ACCENT, 'class="cursor"')
    )
    right_txt = f"WORLD {dt.date.today().year} | BEST {data.best_day}/day | STREAK {data.current_streak}d"
    right = (f'<text class="t" x="{W - 20}" y="30" font-size="11" text-anchor="end" '
             f'fill="{MUTED}">{html.escape(right_txt)}</text>')
    if data.source == "demo":
        right += (f'<text class="t" x="{W - 20}" y="44" font-size="9" text-anchor="end" '
                  f'fill="#d29922">DEMO DATA | set GITHUB_TOKEN</text>')
    return left + right


def svg_grid(weeks: list[list[Day]], gx0: float) -> str:
    out = []
    last_label_col = -10
    prev_month = None
    for ci, week in enumerate(weeks):
        month = week[0].date.month
        if month != prev_month and ci - last_label_col >= 3 and ci < len(weeks) - 1:
            out.append(f'<text class="t" x="{fmt(gx0 + ci * CELL_STEP)}" y="{GRID_Y - 5}" '
                       f'font-size="8" fill="#6e7681">{MONTHS[month - 1]}</text>')
            last_label_col = ci
        prev_month = month
        for d in week:
            out.append(rect(gx0 + ci * CELL_STEP, GRID_Y + d.weekday * CELL_STEP, CELL, CELL,
                            LEVEL_COLORS[d.level], 'rx="2"'))
    # today's cell gets a pulsing neon outline
    last = weeks[-1][-1]
    out.append(f'<rect class="today" x="{fmt(gx0 + (len(weeks) - 1) * CELL_STEP - .5)}" '
               f'y="{fmt(GRID_Y + last.weekday * CELL_STEP - .5)}" width="{CELL + 1}" '
               f'height="{CELL + 1}" rx="2" fill="none" stroke="{ACCENT}"/>')
    # scanner bar synced with the runner (see CSS @keyframes scan)
    out.append(f'<g class="scan"><rect x="{fmt(gx0 - 1)}" y="{GRID_Y - 2}" width="{CELL + 2}" '
               f'height="{7 * CELL_STEP}" rx="2" fill="{ACCENT}" fill-opacity=".16" '
               f'stroke="{ACCENT}" stroke-opacity=".8"/></g>')
    return "<g>" + "".join(out) + "</g>"


def svg_ground(tiles: list[Tile]) -> str:
    out = [rect(0, GROUND_Y, W, GROUND_H, GROUND_COLORS[0])]
    for t in tiles:
        if t.level:
            out.append(rect(t.x, GROUND_Y, TILE, GROUND_H, GROUND_COLORS[t.level]))
    out.append(rect(0, GROUND_Y, W, GROUND_H, "url(#bricks)"))
    out.append(rect(0, GROUND_Y - 5, W, 10, "url(#lineGlow)"))
    out.append(rect(0, GROUND_Y - .5, W, 1.5, ACCENT, 'opacity=".35"'))
    for t in tiles:                                  # lit floor segments = active weeks
        if t.level:
            op = (0.45, 0.7, 0.85, 1.0)[t.level - 1]
            out.append(rect(t.x + .5, GROUND_Y - .5, TILE - 1, 1.5, ACCENT, f'opacity="{op}"'))
    return "<g>" + "".join(out) + "</g>"


def svg_obstacles(tiles: list[Tile]) -> str:
    out = []
    for t in tiles:
        x = t.x
        if t.kind == "brick":
            top = GROUND_Y - BRICK_H
            out.append(rect(x - 8, top - 8, TILE + 16, BRICK_H + 8, "url(#halo)", 'opacity=".35"'))
            out.append(rect(x, top, TILE, BRICK_H, "#0b5c85"))
            out.append(f'<path d="M{fmt(x)} {fmt(top + 8)}h16M{fmt(x + 8)} {fmt(top)}v8'
                       f'M{fmt(x + 4)} {fmt(top + 8)}v8M{fmt(x + 12)} {fmt(top + 8)}v8" '
                       f'stroke="{ACCENT}" stroke-opacity=".6" fill="none"/>')
            out.append(rect(x + .5, top + .5, TILE - 1, BRICK_H - 1, "none",
                            f'stroke="{ACCENT}" stroke-opacity=".9"'))
            out.append(rect(x + 1, top + 1, 6, 1, "#bff3ff", 'opacity=".7"'))
        elif t.kind == "pipe":
            top = GROUND_Y - PIPE_H
            out.append(rect(x - 10, top - 10, TILE + 20, PIPE_H + 10, "url(#halo)", 'opacity=".45"'))
            out.append(rect(x + 2, top + 7, TILE - 4, PIPE_H - 7, "url(#pipeBody)"))
            out.append(rect(x + 4, top + 8, 1.5, PIPE_H - 8, "#e0fbff", 'opacity=".55"'))
            out.append(rect(x - PIPE_LIP, top, TILE + 2 * PIPE_LIP, 7, "url(#pipeLip)",
                            'stroke="#00324d" stroke-width=".6"'))
            out.append(rect(x + 1, top + 1, 1.5, 5, "#e0fbff", 'opacity=".7"'))
    return '<g shape-rendering="crispEdges">' + "".join(out) + "</g>"


def svg_blocks(phys: RunnerPhysics) -> tuple[str, str, list[str]]:
    """Returns (pops_svg, blocks_svg, css_rules)."""
    pops, blocks, css = [], [], []
    top = GROUND_Y - BLOCK_GAP - BLOCK_SIZE
    for i, t in enumerate(phys.blocks):
        p = phys.progress(t.cx)
        a = lambda d: pct(min(p + d, 99.9))  # noqa: E731

        # --- block: idle halo + body + "used" overlay, bumping on hit ---------
        blocks.append(
            f'<g class="bump{i}">'
            + rect(t.x - 12, top - 12, BLOCK_SIZE + 24, BLOCK_SIZE + 24, "url(#halo)",
                   f'class="pulse" style="animation-delay:-{(i * 0.37) % 1.6:.2f}s"')
            + f'<use href="#qblock" x="{fmt(t.x)}" y="{fmt(top)}"/>'
            + f'<use class="used{i}" href="#qused" x="{fmt(t.x)}" y="{fmt(top)}"/>'
            + "</g>"
        )

        # --- pop: coin or </> glyph + "+N" weekly commits -------------------
        if i % 2 == 0:
            sprite, gw, gh = "coin", len(COIN[0]) * 2, len(COIN) * 2
        else:
            sprite, gw, gh = "code", len(CODE_GLYPH[0]) * 1.5, len(CODE_GLYPH) * 1.5
        glyph = f'<use href="#{sprite}" x="{fmt(t.cx - gw / 2)}" y="{fmt(top + 4 - gh)}"/>'
        pops.append(
            f'<g class="pop{i}">'
            f'<circle cx="{fmt(t.cx)}" cy="{fmt(top + 4 - gh / 2)}" r="14" fill="url(#halo)"/>'
            f'{glyph}'
            f'<text class="t" x="{fmt(t.cx)}" y="{fmt(top + 1 - gh)}" font-size="9" '
            f'text-anchor="middle" fill="#9be9ff">+{t.total}</text></g>'
        )

        # --- keyframes synced with the runner's bonk time -------------------
        css.append(
            f".bump{i}{{animation:bump{i} {DURATION}s linear infinite}}"
            f"@keyframes bump{i}{{0%,{pct(p)}{{transform:translateY(0)}}"
            f"{a(0.7)}{{transform:translateY(-7px)}}{a(1.6)},100%{{transform:translateY(0)}}}}"
            f".used{i}{{opacity:0;animation:used{i} {DURATION}s linear infinite}}"
            f"@keyframes used{i}{{0%,{a(0.8)}{{opacity:0}}{a(0.9)},99.6%{{opacity:1}}100%{{opacity:0}}}}"
            f".pop{i}{{opacity:0;animation:pop{i} {DURATION}s linear infinite}}"
            f"@keyframes pop{i}{{0%,{pct(p)}{{opacity:0;transform:translateY(0)}}"
            f"{a(0.25)}{{opacity:1;transform:translateY(-6px)}}"
            f"{a(3)}{{opacity:1;transform:translateY(-26px)}}"
            f"{a(5)},100%{{opacity:0;transform:translateY(-30px)}}}}"
        )
    return "".join(pops), "".join(blocks), css


def svg_mario(phys: RunnerPhysics) -> tuple[str, list[str]]:
    samples = phys.samples()

    # 1) position: Python-sampled ballistic trajectory -> CSS keyframes
    move = "".join(
        f"{pct(phys.progress(x))}{{transform:translate({fmt(x)}px,{fmt(-phys.height(x))}px)}}"
        for x in samples
    )

    # 2) pose: switch run <-> jump sprite exactly when airborne state changes
    run_kf, jump_kf, prev = [], [], None
    for x in samples:
        air = phys.airborne(x)
        if air != prev:
            run_kf.append(f"{pct(phys.progress(x))}{{opacity:{0 if air else 1}}}")
            jump_kf.append(f"{pct(phys.progress(x))}{{opacity:{1 if air else 0}}}")
            prev = air
    run_kf.append(f"100%{{opacity:{0 if prev else 1}}}")
    jump_kf.append(f"100%{{opacity:{1 if prev else 0}}}")

    css = [
        f".mario{{animation:mario-move {DURATION}s linear infinite}}",
        f"@keyframes mario-move{{{move}}}",
        f".pose-run{{animation:pose-run {DURATION}s step-end infinite}}",
        f"@keyframes pose-run{{{''.join(run_kf)}}}",
        f".pose-jump{{opacity:0;animation:pose-jump {DURATION}s step-end infinite}}",
        f"@keyframes pose-jump{{{''.join(jump_kf)}}}",
        ".leg-a{animation:leg-a .28s steps(1,end) infinite}",
        ".leg-b{animation:leg-b .28s steps(1,end) infinite}",
        "@keyframes leg-a{0%{opacity:1}50%{opacity:0}100%{opacity:0}}",
        "@keyframes leg-b{0%{opacity:0}50%{opacity:1}100%{opacity:1}}",
    ]

    ox, oy = -MARIO_W / 2, GROUND_Y - MARIO_H
    svg = (
        f'<g class="mario"><g transform="translate({fmt(ox)} {fmt(oy)})" '
        f'shape-rendering="crispEdges">'
        f'<ellipse cx="{fmt(MARIO_W / 2)}" cy="{fmt(MARIO_H + 1)}" rx="9" ry="2" '
        f'fill="{ACCENT}" opacity=".18"/>'
        f'<g class="pose-run"><g class="leg-a">{pixel_art(MARIO_RUN_A, MARIO_PALETTE, 0, 0, PX)}</g>'
        f'<g class="leg-b">{pixel_art(MARIO_RUN_B, MARIO_PALETTE, 0, 0, PX)}</g></g>'
        f'<g class="pose-jump">{pixel_art(MARIO_JUMP, MARIO_PALETTE, 0, 0, PX)}</g>'
        f"</g></g>"
    )
    return svg, css


def scan_css(phys: RunnerPhysics, tiles: list[Tile]) -> str:
    p0, p1 = phys.progress(tiles[0].cx), phys.progress(tiles[-1].cx)
    dx = fmt((len(tiles) - 1) * CELL_STEP)
    return (
        f".scan{{opacity:0;animation:scan {DURATION}s linear infinite}}"
        f"@keyframes scan{{0%,{pct(p0 - 0.01)}{{opacity:0;transform:translateX(0)}}"
        f"{pct(p0)}{{opacity:1;transform:translateX(0)}}"
        f"{pct(p1)}{{opacity:1;transform:translateX({dx}px)}}"
        f"{pct(p1 + 0.01)},100%{{opacity:0;transform:translateX({dx}px)}}}}"
    )


BASE_CSS = f"""
.t{{font-family:ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace}}
.cursor{{animation:blink 1s steps(1,end) infinite}}
@keyframes blink{{0%{{opacity:1}}50%{{opacity:0}}100%{{opacity:0}}}}
.s1{{animation:twinkle 2.4s ease-in-out infinite}}
.s2{{animation:twinkle 3.3s ease-in-out infinite}}
.s3{{animation:twinkle 4.6s ease-in-out infinite}}
@keyframes twinkle{{0%,100%{{opacity:.15}}50%{{opacity:1}}}}
.pulse{{animation:pulse 1.6s ease-in-out infinite}}
@keyframes pulse{{0%,100%{{opacity:.3}}50%{{opacity:.85}}}}
.today{{animation:today 1.2s ease-in-out infinite}}
@keyframes today{{0%,100%{{stroke-opacity:.2}}50%{{stroke-opacity:1}}}}
"""


def render_svg(data: Contributions, weeks_count: int) -> str:
    weeks = normalize_weeks(data.weeks, weeks_count)
    data = Contributions(data.username, weeks, data.source)

    track_x0 = (W - len(weeks) * TILE) / 2
    tiles = build_tiles(weeks, track_x0)
    phys = RunnerPhysics(tiles)
    for issue in phys.validate():
        print(f"[physics warning] {issue}", file=sys.stderr)

    gw = len(weeks) * CELL_STEP - CELL_GAP
    gx0 = (W - gw) / 2

    pops, blocks, block_css = svg_blocks(phys)
    mario, mario_css = svg_mario(phys)
    css = BASE_CSS + scan_css(phys, tiles) + "".join(block_css) + "".join(mario_css)

    title = f"{data.username}'s contributions as a pixel runner level"
    desc = (f"{data.total} contributions in the last {len(weeks)} weeks. "
            f"Each week is terrain: pipes, bricks and glowing ? blocks.")
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="title desc">',
        f'<title id="title">{html.escape(title)}</title><desc id="desc">{html.escape(desc)}</desc>',
        f"<style>{css}</style>",
        svg_defs(),
        '<g clip-path="url(#frame)">',
        rect(0, 0, W, H, "url(#sky)"),
        svg_stars(data.username, gx0, gw),
        svg_header(data),
        svg_grid(weeks, gx0),
        svg_skyline(data.username),
        svg_ground(tiles),
        svg_obstacles(tiles),
        pops,
        blocks,
        mario,
        "</g>",
        f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="{RADIUS}" fill="none" stroke="{BORDER}"/>',
        "</svg>\n",
    ])


# --------------------------------------------------------------------------- #
# CLI                                                                         #
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the Mario contribution SVG.")
    parser.add_argument("--user", default=os.getenv("GITHUB_USERNAME", "").strip() or DEFAULT_USERNAME)
    parser.add_argument("--out", default=os.getenv("OUTPUT_PATH", "dist/mario-contrib.svg"))
    parser.add_argument("--weeks", type=int, default=int(os.getenv("WEEKS", "52")))
    parser.add_argument("--demo", action="store_true", help="force demo data (no API call)")
    parser.add_argument("--strict", action="store_true",
                        default=os.getenv("STRICT_MODE", "0") == "1",
                        help="fail instead of falling back to demo data")
    args = parser.parse_args(argv)

    weeks_count = min(max(args.weeks, 30), 53)
    token = os.getenv("GITHUB_TOKEN", "").strip()
    data: Contributions | None = None

    if not args.demo:
        if token:
            try:
                data = fetch_contributions(args.user, token)
                print(f"Fetched {data.total} contributions for '{args.user}' from GitHub.")
            except (requests.RequestException, RuntimeError, KeyError, ValueError) as exc:
                if args.strict:
                    print(f"ERROR: GitHub API failed: {exc}", file=sys.stderr)
                    return 1
                print(f"WARNING: GitHub API failed ({exc}); using demo data.", file=sys.stderr)
        elif args.strict:
            print("ERROR: GITHUB_TOKEN is not set (strict mode).", file=sys.stderr)
            return 1
        else:
            print("No GITHUB_TOKEN found -> rendering demo data.")

    if data is None:
        data = mock_contributions(args.user, weeks_count)

    svg = render_svg(data, weeks_count)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"Wrote {out} ({len(svg) / 1024:.1f} KB, source={data.source}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
