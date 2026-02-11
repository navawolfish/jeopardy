#!/usr/bin/env python3
"""
Scrape game IDs from j-archive.com.

Usage:
    python3 scrape_game_ids.py                  # all seasons
    python3 scrape_game_ids.py 40               # single season
    python3 scrape_game_ids.py 38 39 40         # multiple seasons

Outputs: game_ids.json
"""

import sys
import json
import re
import requests
from bs4 import BeautifulSoup

BASE = "https://j-archive.com"


def fetch(url):
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def get_season_ids():
    """Return a list of all season identifiers from the master list."""
    html = fetch(f"{BASE}/listseasons.php")
    soup = BeautifulSoup(html, "html.parser")
    seasons = []
    for link in soup.select('a[href*="showseason.php?season="]'):
        m = re.search(r"season=([^&\"]+)", link["href"])
        if m:
            seasons.append(m.group(1))
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for s in seasons:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    return unique


def get_game_ids_for_season(season_id):
    """Return a list of game dicts for one season."""
    html = fetch(f"{BASE}/showseason.php?season={season_id}")
    soup = BeautifulSoup(html, "html.parser")
    games = []
    for link in soup.select('a[href*="showgame.php?game_id="]'):
        m = re.search(r"game_id=(\d+)", link["href"])
        if m:
            games.append({
                "game_id": int(m.group(1)),
                "label": link.get_text(strip=True),
                "season": season_id,
            })
    return games


def main():
    args = sys.argv[1:]

    if args:
        seasons = args
        print(f"Scraping game IDs for season(s): {', '.join(seasons)}")
    else:
        print("Fetching season list from j-archive.com...")
        seasons = get_season_ids()
        print(f"Found {len(seasons)} seasons.")

    all_games = []
    for season in seasons:
        print(f"  Scraping season {season}...")
        try:
            games = get_game_ids_for_season(season)
            print(f"    Found {len(games)} games.")
            all_games.extend(games)
        except Exception as e:
            print(f"    Error scraping season {season}: {e}")

    output_path = "game_ids.json"
    with open(output_path, "w") as f:
        json.dump(all_games, f, indent=2)

    print(f"\nWrote {len(all_games)} game IDs to {output_path}")


if __name__ == "__main__":
    main()
