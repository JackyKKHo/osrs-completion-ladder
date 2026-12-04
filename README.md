# OSRS completion ladder

% completion leaderboard (skilling EHP, collection log EHC, optional bossing EHB) for OSRS ironmen and mains, using TempleOSRS data.

- Site: `docs/` (GitHub Pages)
- Data: `update.py` pulls from the TempleOSRS API at ~1 request/second and writes `docs/data.json`
- Daily refresh: `.github/workflows/update.yml` at 04:00 UTC; it skips publishing if a pull looks incomplete
