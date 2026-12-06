# OSRS completion ladder

% completion leaderboard (skilling EHP, collection log EHC, optional bossing EHB) for OSRS ironmen and mains, using TempleOSRS data.

- Site: `docs/` (GitHub Pages)
- Data: `update.py` pulls from the TempleOSRS API at ~1 request/second and writes `docs/data.json`
- Daily refresh: `.github/workflows/update.yml` at 04:00 UTC; it skips publishing if a pull looks incomplete
- Group ladders: `groups.py` + `.github/workflows/groups.yml` (04:15 UTC) build `docs/groups/<id>.json` for Temple's top groups by average EHP + EHB. Edit `groups.json` to change how many, the member minimum, or to always include / exclude group ids.
