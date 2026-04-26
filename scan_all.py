import logging
import time
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from bs4 import BeautifulSoup
import httpx

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

# Read users from file
USERS_FILE = Path(sys.argv[1])
OUTPUT_FILE = Path(sys.argv[2])
DELAY = 0.8  # Be polite to KGS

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
    headers = {"User-Agent": "KGS-Stats-Scraper/1.0", "Accept-Language": "en-US"}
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
            if attempt < 3:  # Don't spam logs on retry
                pass
    assert last_err is not None
    raise last_err

def parse_game_archive_html(html):
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="grid")
    if not table:
        return []
    rows = [r for r in table.find_all("tr") if not r.find("th")]
    if not rows:
        return []
    games = []
    for row in rows:
        cells = row.find_all("td")
        if len(cells) < 1:
            continue
        link = cells[0].find("a")
        if not link or link.get("href", "").startswith("#"):
            continue
        game_url = link.get("href")
        if not game_url or not game_url.startswith("https://files.gokgs.com"):
            continue
        games.append({"sgf_url": game_url})
    return games

def is_no_games(html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("h2")
    if not title:
        return True
    text = title.get_text()
    return "No games" in text.lower() or "yet" in text.lower()

def main():
    with open(USERS_FILE, "r") as f:
        users = [line.strip() for line in f if line.strip()]
    
    # Write header
    header = "# KGS Game Counts\n\n"
    header += "*Scan range: Aug 2024 — Dec 2024*\n\n"
    header += "| Username | Aug | Sep | Oct | Nov | Dec | **Total** |\n"
    header += "|----------|-----|-----|-----|-----|-----|------------|\n"
    
    # Process users
    for i, user in enumerate(users, 1):
        if i % 100 == 0:
            logger.info("Progress: %d/%d (%.1f%%)", i, len(users), 100.0*i/len(users))
        
        total = 0
        months = {"Aug": 0, "Sep": 0, "Oct": 0, "Nov": 0, "Dec": 0}
        
        for year, month_num in _iter_months(date(2024, 8, 1), date(2024, 12, 31)):
            month_name = "Aug" if month_num == 8 else "Sep" if month_num == 9 else "Oct" if month_num == 10 else "Nov" if month_num == 11 else "Dec"
            url = build_url(user, year, month_num)
            
            try:
                html = fetch_with_retry(url)
            except Exception as e:
                continue
            
            if is_no_games(html):
                continue
            
            games = parse_game_archive_html(html)
            count = len(games)
            if count > 0:
                months[month_name] = count
                total += count
        
        # Write row
        row = f"| {user} | {months['Aug']} | {months['Sep']} | {months['Oct']} | {months['Nov']} | {months['Dec']} | **{total}** |\n"
        
        with open(OUTPUT_FILE, "a") as f:
            f.write(row)
        
        # Small delay to be polite
        time.sleep(DELAY)
    
    with open(OUTPUT_FILE, "a") as f:
        f.write(f"\n**Total processed:** {len(users)} users\n")
    
    print(f"\nCompleted! Results saved to {OUTPUT_FILE}")

import sys
if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python scan_all.py <input_file> <output_file>")
        sys.exit(1)
    main()
