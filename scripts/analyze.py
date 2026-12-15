"""
Quick analysis of the scraped CSV files - generates summary charts.

    python scripts/analyze.py   # reads data/parquet/player_stats/, writes docs/img/*.png

For every (league, season) pair the newest snapshot is used.
"""

import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "parquet" / "player_stats"
IMG_DIR = ROOT / "docs" / "img"

# 2026-12-15/premier_league_2026_2027_1756.parquet
FILE_RE = re.compile(r"^(?P<league>.+)_(?P<y1>\d{4})_(?P<y2>\d{4})_(?P<time>\d{4})\.parquet$")

LEAGUE_COUNTRY = {
    "Premier League": "England", "La Liga": "Spain", "Bundesliga": "Germany",
    "Serie A": "Italy", "Ligue 1": "France", "Liga Portugal": "Portugal",
}

# Chart styling (validated palette; light surface works on GitHub light & dark)
SURFACE, INK, INK_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BLUE, ORANGE = "#2a78d6", "#eb6834"


def load_latest() -> pd.DataFrame:
    """Read the newest snapshot for every league/season into one DataFrame."""
    newest: dict[tuple[str, str], tuple[str, Path]] = {}
    for path in DATA_DIR.glob("*/*.parquet"):
        m = FILE_RE.match(path.name)
        if not m:
            continue
        key = (m["league"], m["y1"])
        stamp = f"{path.parent.name}_{m['time']}"   # day folder + time
        if key not in newest or stamp > newest[key][0]:
            newest[key] = (stamp, path)

    if not newest:
        sys.exit(f"No Parquet files found in {DATA_DIR} - run `stats` first.")

    frames = [pd.read_parquet(path) for _, path in newest.values()]
    return pd.concat(frames, ignore_index=True)


def style(ax, title: str, subtitle: str) -> None:
    fig = ax.figure
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK_2, length=0)
    ax.set_title(f"{title}\n", loc="left", fontsize=14, fontweight="bold", color=INK)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=10, color=INK_2)


def top_contributors(df: pd.DataFrame, season: str) -> Path:
    s = df[df["season"] == season].copy()
    s["g_a"] = s["goals"] + s["assists"]
    top = s.nlargest(15, "g_a").iloc[::-1]   # reversed: biggest bar on top

    fig, ax = plt.subplots(figsize=(10, 6.5))
    labels = [f"{r.name}  ·  {r.club}" for r in top.itertuples()]
    ax.barh(labels, top["goals"], color=BLUE, height=0.62, label="Goals")
    ax.barh(labels, top["assists"], left=top["goals"], color=ORANGE, height=0.62,
            label="Assists", edgecolor=SURFACE, linewidth=2)
    for y, (total, league) in enumerate(zip(top["g_a"], top["league"])):
        ax.text(total + 0.6, y, f"{total}   {league}", va="center", fontsize=9, color=INK_2)

    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xlim(0, top["g_a"].max() * 1.3)
    ax.tick_params(axis="y", labelcolor=INK, labelsize=9.5)
    style(ax, f"Top 15 goal contributors {season}",
          "Goals + assists in all competitions · 6 European leagues")
    ax.legend(loc="lower right", frameon=False, labelcolor=INK_2)

    out = IMG_DIR / "top_contributors.png"
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return out


def foreign_minutes(df: pd.DataFrame, seasons: list[str]) -> Path:
    """Share of minutes played by players without the league country's nationality."""
    d = df[df["season"].isin(seasons)].copy()
    d["domestic"] = [
        LEAGUE_COUNTRY[lg] in str(nat).split(", ")
        for lg, nat in zip(d["league"], d["nationality"])
    ]
    share = (
        d.assign(foreign_min=d["minutes_played"].where(~d["domestic"], 0))
         .groupby(["league", "season"])[["foreign_min", "minutes_played"]].sum()
    )
    share = (share["foreign_min"] / share["minutes_played"] * 100).unstack("season")
    share = share.sort_values(seasons[-1])

    fig, ax = plt.subplots(figsize=(10, 5))
    y = range(len(share))
    h = 0.36
    colors = [BLUE, ORANGE]
    for i, season in enumerate(seasons):
        pos = [v - (i - 0.5) * (h + 0.04) for v in y]
        ax.barh(pos, share[season], height=h, color=colors[i], label=season)
        for p, v in zip(pos, share[season]):
            ax.text(v + 0.8, p, f"{v:.0f}%", va="center", fontsize=9, color=INK_2)

    ax.set_yticks(list(y), share.index, color=INK)
    ax.set_xlim(0, 100)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    style(ax, "Share of minutes played by foreign players",
          "Player counts as domestic if any of their nationalities matches the league's country")
    ax.legend(loc="lower right", frameon=False, labelcolor=INK_2)

    out = IMG_DIR / "foreign_minutes.png"
    fig.tight_layout()
    fig.savefig(out, dpi=150, facecolor=SURFACE)
    plt.close(fig)
    return out


def main() -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    df = load_latest()
    seasons = sorted(df["season"].unique())
    print(f"Loaded {len(df):,} player rows: {', '.join(seasons)}")

    print("Saved", top_contributors(df, seasons[-1]))
    if len(seasons) >= 2:
        print("Saved", foreign_minutes(df, [seasons[0], seasons[-1]]))


if __name__ == "__main__":
    main()
