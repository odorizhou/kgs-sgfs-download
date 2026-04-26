import logging
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import httpx

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

USERS = [
    {"name": "Alex1", "start": date(2024, 8, 1), "end": date(2024, 12, 31)},
    {"name": "Bobo111", "start": date(2024, 8, 1), "end": date(2024, 12, 31)},
]

def _iter_months(start, end):
    y, m = start.year, start.month
    end_key = (end.year, end.month)
    while (y, m) <= end_key:
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1

def build_url(user, year, month):
    q = {"user": user, "year": str(year), "month": str(month)}
    return f"https://gokgs.com/gameArchives.jsp?{urlencode(q)}"

def fetch_with_retry(url, max_retries=3):
    headers = {"User-Agent": "KGS-Scraper/1.0", "Accept-Language": "en-US"}
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.get(url, headers=headers)
                r.raise_for_status()
                return r.text
        except Exception as e:
            last_err = e
            wait = min(2.0 ** attempt, 30.0)
            logger.warning("Request failed (attempt %s): %s — retry in %.1fs", attempt, e, wait)
            time.sleep(wait)
    assert last_err is not None
    raise last_err

# Updated parser
from bs4 import BeautifulSoup

def parse_game_archive_html(html, year, month):
    soup = BeautifulSoup(html, "html.parser")
    games = []
    # Table class changed to 'grid'
    table = soup.find("table", class_="grid")
    if not table:
        return games
    # Find all rows (skip header - first row has <th>)
    rows = table.find_all("tr")
    if not rows:
        return games
    # Skip header row (starts with <th>)
    data_rows = [r for r in rows if not r.find("th")]
    if not data_rows:
        return games
    for row in rows:
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        # First cell contains the Yes/No link
        link = cells[0].find("a")
        if not link or link.get("href", "").startswith("#"):
            continue
        game_url = link.get("href")
        if not game_url or not game_url.startswith("https://files.gokgs.com"):
            continue
        # Type is in the 6th cell (index 5)
        game_type = cells[5].get_text(strip=True) if len(cells) > 5 else ""
        games.append({"sgf_url": game_url, "game_type": game_type})
    return games

def main():
    delay = 0.5
    
    for user in USERS:
        logger.info("\n=== %s ===", user["name"])
        total = 0
        
        for year, month in _iter_months(user["start"], user["end"]):
            url = build_url(user["name"], year, month)
            logger.info("Fetching %s", url)
            
            try:
                html = fetch_with_retry(url)
            except Exception as e:
                logger.error("Failed: %s", e)
                continue
            
            # Check for no games message
            soup = BeautifulSoup(html, "html.parser")
            title = soup.find("h2")
            if not title:
                continue
            text = title.get_text()
            if "No games" in text.lower() or "yet" in text.lower():
                logger.info("  No games for %04d-%02d", year, month)
                continue
            
            games = parse_game_archive_html(html, year, month)
            month_games = len(games)
            total += month_games
            logger.info("  %04d-%02d: %d games", year, month, month_games)
        
        logger.info("Total: %d games", total)

if __name__ == "__main__":
    main()
