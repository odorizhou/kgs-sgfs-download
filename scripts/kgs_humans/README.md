# KGS human complement acquisition

Rank-balanced seed building, capped archive fetch, and opponent expansion for
human (non-bot) KGS games.

```bash
# From repo root (needs sibling humanSL-training for rank resolution):
python scripts/kgs_humans/build_seeds.py --out ./seeds.json
python scripts/kgs_humans/fetch_capped.py --seeds ./seeds.json --output-dir ./sgfs
python scripts/kgs_humans/expand_opponents.py --seeds ./seeds.json --sgf-root ./sgfs --out ./seeds_expanded.json
```

Bot gating uses `kgs_download.bot_filter` (fleet names, jbxkata/gomancer, GTP Engine
comments). Fetch learns additional GTP names into `learned_gtp_bots.json`.

Set `HUMANSL_TRAINING_ROOT` or `--humansl-root` if humanSL-training is not a sibling of this repo.
