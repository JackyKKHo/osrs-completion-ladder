# OSRS completion ladder

% completion leaderboard (skilling EHP, collection log EHC, optional bossing EHB) for OSRS ironmen and mains, using TempleOSRS data.

- Site: `docs/` (GitHub Pages)
- Data: `update.py` pulls from the TempleOSRS API at ~1 request/second and writes `docs/data.json`
- Daily refresh: `.github/workflows/update.yml` at 01:17 UTC (GitHub may start it late); it skips publishing if a pull looks incomplete
- Group ladders: `groups.py` + `.github/workflows/groups.yml` (01:47 UTC) build `docs/groups/<id>.json` for Temple's top groups by average EHP + EHB. Edit `groups.json` to change how many, the member minimum, or to always include / exclude group ids.
- Gains: `history.py` reads past `data.json` snapshots from git and writes `docs/trend.json` (gains since ~1 day, 1/2/4/8/12 weeks), used for the Gain and Trend columns.
