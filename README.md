# kgs-sgfs-download

Bulk-download SGF game records from the [KGS Archives](https://gokgs.com/archives.jsp) for specified users and time ranges.

## How KGS archives work (for implementers)

- **Entry page:** `https://gokgs.com/archives.jsp` — forms submit to `gameArchives.jsp` (GET).
- **Game list:** `https://gokgs.com/gameArchives.jsp`
  - **Parameters:** `user` (required), optional `year` and `month` (1–12) to browse that calendar month, optional `oldAccounts=y` to include expired/guest accounts, optional `tags` for tagged-game mode (see forms on archives page).
  - **Content:** HTML table rows; each game has a link to an SGF file on `files.gokgs.com`.
- **SGF files:** Hosted under `https://files.gokgs.com/games/YYYY/MM/DD/<white>-<black>.sgf` (and variants when filenames need disambiguation). These URLs can be fetched directly once discovered from the archive HTML.

Respect KGS [Terms of Service](https://www.gokgs.com/tos.jsp): use reasonable request rates, do not overload the service, and prefer downloading only what you need.

## Usage

```bash
pip install -e .
cp config.example.yaml myconfig.yaml
# Edit myconfig.yaml: users, date ranges, output_dir, optional old_accounts / ranked_only
python -m kgs_download myconfig.yaml
# or: kgs-download myconfig.yaml
```

- **`old_accounts: true`** maps to `oldAccounts=y` on KGS; use it if the account is expired or games do not appear otherwise.
- **`ranked_only: true`** keeps only rows whose type column is `Ranked` (same idea as the classic PHP scraper).
- SGFs are saved under `output_dir/<user>/YYYY-MM-DD_<original-filename>.sgf`. Existing non-empty files are skipped.

Options: `-v` / `--verbose` (more logging, including HTTP details).

## Harvesting usernames (KGS JSON client)

The archive downloader only needs HTTP, but **discovering who is online** requires the same JSON protocol client as Shin KGS / Kgs-bot (`kgs_client.py`).

1. Clone or point to Kgs-bot and put its `src` on `PYTHONPATH`, or set **`KGS_BOT_SRC_PATH`** in `.env` to that directory (the harvester also tries `/workspace/Kgs-bot/src` and `../Kgs-bot/src` relative to the repo).
2. Edit **`.env`** in the project root (or copy from **`.env.example`**) and set **`KGS_USERNAME`** and **`KGS_PASSWORD`** (a dedicated account is recommended). `kgs-harvest-users` loads `.env` automatically (`.env` in the current working directory first, otherwise the repo’s `.env` next to `kgs_download`). Use **`--env-file /path/to/.env`** to point elsewhere. Variables already set in your shell are not overwritten by `.env`.
3. Run for example:

```bash
# edit .env with your credentials
export PYTHONPATH=/path/to/Kgs-bot/src
pip install -e .
kgs-harvest-users --output harvested_users.txt --duration-hours 24
# short test:
# kgs-harvest-users -o out.txt --duration-minutes 2 -v
```

4. Turn the list into a batch config (shared date range for every name):

```bash
kgs-users-to-yaml harvested_users.txt --start 2024-08-01 --end 2024-12-31 -o batch.yaml
kgs-download batch.yaml
```

Usernames are merged into the output file (one per line, `#` comments allowed). The harvester joins global active/challenge lists and rooms **13** (English Game Room) and **354** (Computer Go Room) by default; override with repeated `--room`.

## Implementation notes

1. **Configuration:** YAML listing users and, per user, inclusive `start` / `end` dates and options (`old_accounts`, `ranked_only`).
2. **Iteration:** For each user, enumerate `(year, month)` pairs intersecting their date range; request `gameArchives.jsp` for each pair.
3. **Parsing:** BeautifulSoup: rows with links to `files.gokgs.com/games/…`; game date is taken from the URL path when present.
4. **Filtering:** Games must fall within the user’s date range; optional ranked-only filter.
5. **Download:** `httpx` with retries, delay between archive fetches and between SGF downloads, resume by skipping existing files.

## Rank survey (archive only, no SGF download)

Histogram of **ranks shown on KGS** for each user in a batch YAML: walks `gameArchives.jsp` from newest month backward until it finds games, then reads the **White** / **Black** cells (same table as the downloader). Does **not** fetch `files.gokgs.com` SGFs.

```bash
kgs-archive-rank-survey batch_top100_non9d_aug2024_today.yaml
python -m kgs_download.rank_survey myconfig.yaml --limit 20
# Large harvest batches: cap archive depth and tighten delay (still polite to KGS)
python -m kgs_download.rank_survey batch_harvest_ranked_20240801_20260411.yaml \
  --delay 0.25 --max-months 8 -q --progress-every 200 \
  --markdown harvest_rank_report.md
```

`--markdown out.md` writes the histogram plus a full **user → rank** table (and an **unresolved** table with reasons).

Uses `delay_seconds`, `user_agent`, and retries from the YAML (override delay with `--delay`). Keep request volume reasonable for KGS.

## Repository

Local git is initialized in this directory; the remote is GitHub (see `git remote -v` after setup).
