# Jeopardy!

A multiplayer Jeopardy game that scrapes real questions from [j-archive.com](https://j-archive.com/) and serves them on a local game board with mobile buzzer support.

## Requirements

- Python 3
- `requests` and `beautifulsoup4` (`pip install requests beautifulsoup4`)

## Setup

### 1. Scrape game IDs

```bash
python3 scrape_game_ids.py          # all seasons
python3 scrape_game_ids.py 40       # just season 40
```

This creates `game_ids.json`, which the server uses to pick random games.

### 2. Start the server

```bash
python3 server.py
```

Server runs at `http://localhost:8000`.

## How to play

1. Open `http://localhost:8000` on the host machine (TV/laptop) — a room code appears
2. Players open `http://<your-local-ip>:8000/player` on their phones
3. Players enter the room code + their name to join
4. Host clicks **Start Game** — a random game is scraped from j-archive and the board loads
5. Host clicks a dollar value to reveal a clue (read aloud via text-to-speech)
6. Players tap the **BUZZ** button on their phone — the host screen flashes who buzzed first
7. Host reveals the answer, then awards or deducts points

Find your local IP with:
```bash
ipconfig getifaddr en0    # macOS
hostname -I               # Linux
```

## Standalone scraper

You can also scrape individual games to JSON without running the server:

```bash
python3 scrape_game.py 7800                # outputs jeopardy.json
python3 scrape_game.py 7800 game.json      # custom output file
```

## Files

| File | Description |
|---|---|
| `server.py` | HTTP server with game scraping, room lobby, and buzzer API |
| `index.html` | Host board — lobby, game board, clue overlay, score tracking |
| `player.html` | Mobile buzzer page — join room + buzz button |
| `scrape_game_ids.py` | Scrape game IDs from j-archive by season |
| `scrape_game.py` | Scrape a single game to JSON |
| `jeopardy.json` | Sample hand-written questions |
