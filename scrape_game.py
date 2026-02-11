#!/usr/bin/env python3
"""
Scrape a single Jeopardy! game from j-archive.com and output a JSON file.

Usage:
    python3 scrape_game.py <game_id> [output_file]

Examples:
    python3 scrape_game.py 7800
    python3 scrape_game.py 7800 game_7800.json

Output format:
{
  "game_id": 7800,
  "single_jeopardy": [ ... categories ... ],
  "double_jeopardy": [ ... categories ... ],
  "final_jeopardy": { ... category ... }
}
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


def clean_text(el):
    """
    Extract text from a BeautifulSoup element, preserving spaces between
    inline tags and converting <br> to spaces. Collapses all runs of
    whitespace into single spaces.
    """
    # Insert a space before <br> tags so they don't merge adjacent words
    for br in el.find_all("br"):
        br.replace_with(" ")
    text = el.get_text(separator=" ")
    # Collapse whitespace runs (newlines, tabs, multiple spaces)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_html_string(html_str):
    """
    Clean an HTML fragment string (e.g. from an onmouseover attribute).
    Converts tags to spaces and collapses whitespace.
    """
    # Replace <br>, <br/>, <br /> with a space
    text = re.sub(r"<br\s*/?>", " ", html_str, flags=re.IGNORECASE)
    # Strip remaining HTML tags, replacing each with a space to avoid merging
    text = re.sub(r"<[^>]+>", " ", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_correct_response(cell):
    """
    Pull the correct response from a clue cell.

    j-archive stores correct responses inside an onmouseover attribute
    on a <div> within the clue, as:
        <em class="correct_response">answer text</em>
    """
    mouseover_el = cell.find(attrs={"onmouseover": True})
    if mouseover_el:
        attr = mouseover_el["onmouseover"]
        m = re.search(r'correct_response[^>]*>(.*?)</em>', attr, re.IGNORECASE)
        if m:
            return clean_html_string(m.group(1))

    # Fallback: look for em.correct_response directly in DOM
    em = cell.select_one("em.correct_response")
    if em:
        return clean_text(em)

    return None


def parse_round(round_table, multiplier):
    """
    Parse a Jeopardy or Double Jeopardy round table.

    multiplier=1 for Jeopardy (values 200-1000)
    multiplier=2 for Double Jeopardy (values 400-2000)

    Returns a list of category dicts.
    """
    if round_table is None:
        return []

    # Get category names
    cat_elements = round_table.select(".category_name")
    categories = [{"name": clean_text(el), "clues": []} for el in cat_elements]

    if not categories:
        return []

    base_values = [200, 400, 600, 800, 1000]
    prefix = "J" if multiplier == 1 else "DJ"

    for row in range(1, 6):
        for col in range(1, len(categories) + 1):
            clue_id = f"clue_{prefix}_{col}_{row}"
            clue_el = round_table.find(id=clue_id)

            value = base_values[row - 1] * multiplier

            if clue_el:
                clue_text = clean_text(clue_el)

                # Walk up to find the containing td for the onmouseover
                container = clue_el.parent
                # Sometimes we need to go up further to find the onmouseover div
                # Check a few levels and also check the clue_el itself
                correct = extract_correct_response(clue_el)
                if not correct:
                    correct = extract_correct_response(container)
                if not correct and container.parent:
                    correct = extract_correct_response(container.parent)

                question = f"What is {correct}?" if correct else "Unknown"

                categories[col - 1]["clues"].append({
                    "value": value,
                    "answer": clue_text if clue_text else "[Unrevealed]",
                    "question": question,
                })
            else:
                categories[col - 1]["clues"].append({
                    "value": value,
                    "answer": "[Unrevealed]",
                    "question": "Unknown",
                })

    return categories


def parse_final_jeopardy(soup):
    """Parse the Final Jeopardy round."""
    fj_table = soup.select_one("table.final_round")
    if not fj_table:
        return None

    cat_el = fj_table.select_one(".category_name")
    clue_el = fj_table.find(id="clue_FJ")



    category_name = clean_text(cat_el) if cat_el else "Final Jeopardy!"
    clue_text = clean_text(clue_el) if clue_el else ""

    correct = extract_correct_response(fj_table)
    question = f"What is {correct}?" if correct else "Unknown"

    return {
        "name": category_name,
        "clues": [{
            "value": "Final Jeopardy",
            "answer": clue_text if clue_text else "[Unrevealed]",
            "question": question,
        }],
    }


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scrape_game.py <game_id> [output_file]")
        print("Example: python3 scrape_game.py 7800 jeopardy.json")
        sys.exit(1)

    game_id = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else "jeopardy.json"

    url = f"{BASE}/showgame.php?game_id={game_id}"
    print(f"Fetching game {game_id} from {url}...")
    html = fetch(url)

    soup = BeautifulSoup(html, "html.parser")

    # Jeopardy round
    j_round = soup.find(id="jeopardy_round")
    j_cats = parse_round(j_round, 1)
    if j_cats:
        clue_count = sum(len(c["clues"]) for c in j_cats)
        print(f"  Jeopardy Round: {len(j_cats)} categories, {clue_count} clues")

    # Double Jeopardy round
    dj_round = soup.find(id="double_jeopardy_round")
    dj_cats = parse_round(dj_round, 2)
    if dj_cats:
        clue_count = sum(len(c["clues"]) for c in dj_cats)
        print(f"  Double Jeopardy Round: {len(dj_cats)} categories, {clue_count} clues")

    # Final Jeopardy
    fj = parse_final_jeopardy(soup)
    if fj:
        print(f"  Final Jeopardy: {fj['name']}")

    output = {
        "game_id": int(game_id),
        "single_jeopardy": j_cats,
        "double_jeopardy": dj_cats,
        "final_jeopardy": fj,
    }

    with open(output_file, "w") as f:
        json.dump(output, f, indent=2)

    total = len(j_cats) + len(dj_cats) + (1 if fj else 0)
    print(f"\nWrote {total} categories to {output_file}")


if __name__ == "__main__":
    main()
