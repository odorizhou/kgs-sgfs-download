from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse

from bs4 import BeautifulSoup

SGF_PATH_RE = re.compile(r"/games/(\d{4})/(\d{1,2})/(\d{1,2})/")


@dataclass(frozen=True)
class ParsedGame:
    sgf_url: str
    white: str
    black: str
    setup: str
    date_cell: str
    game_type: str
    result: str
    game_date: date | None


def _normalize_sgf_url(href: str) -> str | None:
    href = (href or "").strip()
    if not href:
        return None
    parsed = urlparse(href)
    host = (parsed.netloc or "").lower()
    if host != "files.gokgs.com":
        return None
    if "/games/" not in parsed.path:
        return None
    if href.startswith("http://"):
        return "https://" + href[len("http://") :]
    if href.startswith("https://"):
        return href
    return "https://" + href.lstrip("/")


def _date_from_sgf_url(url: str) -> date | None:
    m = SGF_PATH_RE.search(url)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def _row_game_type(cells: list) -> str:
    if len(cells) > 5:
        return cells[5].get_text(" ", strip=True)
    return ""


def _row_result(cells: list) -> str:
    if len(cells) > 6:
        return cells[6].get_text(" ", strip=True)
    return ""


def parse_game_archive_html(html: str, page_year: int, page_month: int) -> list[ParsedGame]:
    """Parse KGS ``gameArchives.jsp`` HTML for one calendar month page."""
    soup = BeautifulSoup(html, "html.parser")
    out: list[ParsedGame] = []
    seen_urls: set[str] = set()

    for a in soup.find_all("a", href=True):
        norm = _normalize_sgf_url(a["href"])
        if not norm:
            continue
        tr = a.find_parent("tr")
        if tr is None:
            continue
        cells = tr.find_all("td")
        if len(cells) < 5:
            continue

        if norm in seen_urls:
            continue
        seen_urls.add(norm)

        sgf_cell = cells[0]
        link = sgf_cell.find("a", href=True)
        if not link or _normalize_sgf_url(link.get("href", "")) != norm:
            continue

        white = cells[1].get_text(" ", strip=True) if len(cells) > 1 else ""
        black = cells[2].get_text(" ", strip=True) if len(cells) > 2 else ""
        setup = cells[3].get_text(" ", strip=True) if len(cells) > 3 else ""
        date_cell = cells[4].get_text(" ", strip=True) if len(cells) > 4 else ""
        gtype = _row_game_type(cells)

        game_date = _date_from_sgf_url(norm)
        if game_date is None:
            from dateutil import parser as date_parser
            from datetime import datetime

            try:
                default = datetime(page_year, page_month, 15)
                game_date = date_parser.parse(date_cell, default=default).date()
            except (ValueError, OverflowError, TypeError):
                game_date = None

        out.append(
            ParsedGame(
                sgf_url=norm,
                white=white,
                black=black,
                setup=setup,
                date_cell=date_cell,
                game_type=gtype,
                result=_row_result(cells),
                game_date=game_date,
            )
        )

    return out


def is_no_games_message(html: str) -> bool:
    return "no games in the archives" in html.lower()
