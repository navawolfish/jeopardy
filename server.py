#!/usr/bin/env python3
"""
Jeopardy game server with room lobby and buzzer support.

Usage:
    python3 server.py [port]
    python3 server.py          # defaults to port 8000

Pages:
    /              -> Host board (index.html)
    /player        -> Player buzzer (player.html)

API:
    GET  /api/game_ids           -> game_ids.json
    GET  /api/game/<id>          -> scrape game from j-archive
    POST /api/create_room        -> create a room, returns {"code": "ABCD"}
    POST /api/join/<code>        -> join room (body: {"name": "..."}), returns {"id": "..."}
    GET  /api/room/<code>        -> room state (players list, started flag)
    POST /api/start/<code>       -> host starts the game
    POST /api/buzz/<code>        -> player buzzes (body: {"id": "..."}), returns {"ok": true}
    GET  /api/buzzes/<code>      -> get buzzes since last clear, returns {"buzzes": [...]}
    POST /api/clear_buzzes/<code> -> host clears buzzes
"""

import sys
import os
import json
import re
import time
import random
import string
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup

BASE = "https://j-archive.com"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# In-memory room storage
rooms = {}


def generate_code():
    """Generate a 4-character uppercase room code."""
    while True:
        code = "".join(random.choices(string.ascii_uppercase, k=4))
        if code not in rooms:
            return code


# ── j-archive scraping ──

def fetch_page(url):
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def clean_text(el):
    """Extract text preserving spaces between tags and converting <br> to spaces."""
    for br in el.find_all("br"):
        br.replace_with(" ")
    text = el.get_text(separator=" ")
    return re.sub(r"\s+", " ", text).strip()


def clean_html_string(html_str):
    """Clean an HTML fragment string (e.g. from an onmouseover attribute)."""
    text = re.sub(r"<br\s*/?>", " ", html_str, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_correct_response(cell):
    mouseover_el = cell.find(attrs={"onmouseover": True})
    if mouseover_el:
        attr = mouseover_el["onmouseover"]
        m = re.search(r'correct_response[^>]*>(.*?)</em>', attr, re.IGNORECASE)
        if m:
            return clean_html_string(m.group(1))
    em = cell.select_one("em.correct_response")
    if em:
        return clean_text(em)
    return None


def parse_round(round_table, multiplier):
    if round_table is None:
        return []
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
                container = clue_el.parent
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


def scrape_game(game_id):
    url = f"{BASE}/showgame.php?game_id={game_id}"
    html = fetch_page(url)
    soup = BeautifulSoup(html, "html.parser")
    j_round = soup.find(id="jeopardy_round")
    j_cats = parse_round(j_round, 1)
    dj_round = soup.find(id="double_jeopardy_round")
    dj_cats = parse_round(dj_round, 2)
    fj = parse_final_jeopardy(soup)
    return {
        "game_id": int(game_id),
        "single_jeopardy": j_cats,
        "double_jeopardy": dj_cats,
        "final_jeopardy": fj,
    }


# ── HTTP Handler ──

class JeopardyHandler(SimpleHTTPRequestHandler):

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw)

    def json_response(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.serve_file("index.html", "text/html")

        elif path == "/player" or path == "/player.html":
            self.serve_file("player.html", "text/html")

        elif path == "/api/game_ids":
            self.serve_file("game_ids.json", "application/json")

        elif path.startswith("/api/game/"):
            game_id = path.split("/api/game/")[-1]
            if not game_id.isdigit():
                self.send_error(400, "Invalid game_id")
                return
            try:
                print(f"Scraping game {game_id} from j-archive...")
                data = scrape_game(game_id)
                self.json_response(data)
            except Exception as e:
                self.send_error(500, f"Error scraping game: {e}")

        elif path.startswith("/api/room/"):
            code = path.split("/api/room/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            room = rooms[code]
            self.json_response({
                "code": code,
                "players": room["players"],
                "started": room["started"],
            })

        elif path.startswith("/api/buzzes/"):
            code = path.split("/api/buzzes/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            self.json_response({"buzzes": rooms[code]["buzzes"]})

        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/create_room":
            code = generate_code()
            rooms[code] = {
                "players": [],
                "started": False,
                "buzzes": [],
            }
            print(f"Room {code} created.")
            self.json_response({"code": code})

        elif path.startswith("/api/join/"):
            code = path.split("/api/join/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            if rooms[code]["started"]:
                self.json_response({"error": "Game already started"}, 400)
                return
            body = self.read_body()
            name = body.get("name", "").strip()
            if not name:
                self.json_response({"error": "Name required"}, 400)
                return
            player_id = f"p{len(rooms[code]['players']) + 1}_{int(time.time() * 1000) % 100000}"
            rooms[code]["players"].append({"id": player_id, "name": name})
            print(f"  {name} joined room {code} (id={player_id})")
            self.json_response({"id": player_id, "name": name})

        elif path.startswith("/api/start/"):
            code = path.split("/api/start/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            rooms[code]["started"] = True
            print(f"Room {code} game started.")
            self.json_response({"ok": True})

        elif path.startswith("/api/buzz/"):
            code = path.split("/api/buzz/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            body = self.read_body()
            player_id = body.get("id", "")
            # Find player name
            player_name = None
            for p in rooms[code]["players"]:
                if p["id"] == player_id:
                    player_name = p["name"]
                    break
            if not player_name:
                self.json_response({"error": "Player not in room"}, 400)
                return
            rooms[code]["buzzes"].append({
                "id": player_id,
                "name": player_name,
                "time": time.time(),
            })
            print(f"  BUZZ: {player_name} in room {code}")
            self.json_response({"ok": True})

        elif path.startswith("/api/clear_buzzes/"):
            code = path.split("/api/clear_buzzes/")[-1].upper()
            if code not in rooms:
                self.json_response({"error": "Room not found"}, 404)
                return
            rooms[code]["buzzes"] = []
            self.json_response({"ok": True})

        else:
            self.send_error(404, "Not found")

    def serve_file(self, filepath, content_type):
        full_path = os.path.join(SCRIPT_DIR, filepath)
        if not os.path.exists(full_path):
            self.send_error(404, f"{filepath} not found")
            return
        with open(full_path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        print(f"[server] {args[0]}")


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    server = HTTPServer(("", port), JeopardyHandler)
    print(f"Jeopardy server running at http://localhost:{port}")
    print(f"  Host board:    http://localhost:{port}/")
    print(f"  Player buzzer: http://localhost:{port}/player")
    print("Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
