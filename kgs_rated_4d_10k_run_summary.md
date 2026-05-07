# KGS SGF Download: 4d-10k Players (Aug 2024 - Present)

## Summary
Batch downloaded SGF game records for KGS players ranked between 4d and 10k (inclusive) from August 1, 2024 to April 29, 2026.

## Data Source
- `data/kgs_rank_distribution_2024.csv` - 2,703 total players with ranks
- `data/kgs_rank_distribution_2024_sorted.csv` - rank distribution summary

## Eligible Players
- **Total eligible**: 1,857 players ranked 4d through 10k
- **After bot filtering**: 1,848 players (9 bots removed)
- **Rank distribution**:
  - 4d: 33
  - 3d: 86
  - 2d: 101
  - 1d: 177
  - 1k: 252
  - 2k: 228
  - 3k: 219
  - 4k: 203
  - 5k: 192
  - 6k: 141
  - 7k: 78
  - 8k: 68
  - 9k: 48
  - 10k: 31

## Files Created
- `batches/test_players.txt` - 2 test players (Homeo, oktar)
- `batches/rated_users_4d_10k.txt` - all 1,857 eligible players
- `batches/test_config.yaml` - test config for 2 users
- `batches/full_rated_config.yaml` - initial (wrong date range, killed)
- `batches/full_rated_4d_10k.yaml` - initial (wrong date range, killed)
- `batches/full_rated_today.yaml` - correct full config (Aug 1 2024 - Apr 29 2026)

## Pipeline
1. Extract eligible players from CSV → `batches/rated_users_4d_10k.txt`
2. Build YAM L config: `python3 -m kgs_download.build_batch_yaml batches/rated_users_4d_10k.txt --start 2024-08-01 --end 2026-04-29 --out batches/full_rated_today.yaml --delay-seconds 0.5 --include-free --exclude-bots`
3. Run fetch: `nohup python3 -m kgs_download.cli batches/full_rated_today.yaml > logs/full_rated_today.log 2>&1 &`

## Test Results
- **Homeo** (3k): 314 SGFs from Aug-Dec 2024, 0 failures
- **oktar** (3k): 0 games in Aug-Dec 2024 (inactive during period)
- Download tool works correctly with retry logic and archive parsing

## Background Run
- **Correct config**: `batches/full_rated_today.yaml` (2024-08-01 to 2026-04-29)
- **Launched**: `nohup python3 -m kgs_download.cli batches/full_rated_today.yaml > logs/full_rated_today.log 2>&1 &`
- Previous wrong-range runs (ending 2024-12-31) were killed
- Log file: `logs/full_rated_today.log`
- Output directory: `output/` (one subdirectory per user)

## Notes
- `--include-free` flag fetches both ranked and free games
- `--exclude-bots` filters out known bot accounts (pattern matching *bot suffixes)
- Download delay: 0.5s between requests to be polite to KGS
- Existing .sgf files are skipped automatically (resume-capable)
- Total download time estimate: several hours depending on game volume
