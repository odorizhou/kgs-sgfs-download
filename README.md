# kgs-sgfs-download

Bulk-download SGF game records from the [KGS Archives](https://gokgs.com/archives.jsp) for specified users and time ranges.

## How KGS archives work (for implementers)

- **Entry page:** `https://gokgs.com/archives.jsp` — forms submit to `gameArchives.jsp` (GET).
- **Game list:** `https://gokgs.com/gameArchives.jsp`
  - **Parameters:** `user` (required), optional `year` and `month` (1–12) to browse that calendar month, optional `oldAccounts=y` to include expired/guest accounts, optional `tags` for tagged-game mode (see forms on archives page).
  - **Content:** HTML table rows; each game has a link to an SGF file on `files.gokgs.com`.
- **SGF files:** Hosted under `https://files.gokgs.com/games/YYYY/MM/DD/<white>-<black>.sgf` (and variants when filenames need disambiguation). These URLs can be fetched directly once discovered from the archive HTML.

Respect KGS [Terms of Service](https://www.gokgs.com/tos.jsp): use reasonable request rates, do not overload the service, and prefer downloading only what you need.

## Planned implementation

1. **Configuration:** YAML or JSON listing users and, per user, a date range (inclusive start/end) and options (e.g. include `oldAccounts`, ranked-only vs all non-review games).
2. **Iteration:** For each user, enumerate `(year, month)` pairs intersecting their date range; request `gameArchives.jsp` for each pair.
3. **Parsing:** Parse HTML (e.g. BeautifulSoup or similar): find rows with links to `files.gokgs.com/games/…`, read date/type/result columns (structure matches classic KGS archive tables).
4. **Filtering:** Keep games whose parsed date falls within that user’s requested window; optionally filter by game type (e.g. ranked only).
5. **Download:** For each SGF URL, GET with a browser-like `User-Agent`, write to a deterministic local path (e.g. `output/<user>/YYYY-MM-DD_<basename>.sgf`), skip or resume if file exists.
6. **Robustness:** Retries with backoff on transient errors; configurable delay between requests; logging of successes/failures.

## Repository

Local git is initialized in this directory; the remote is GitHub (see `git remote -v` after setup).
