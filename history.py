"""Builds docs/trend.json from the daily snapshots already in git history.

For each past point (1, 7, 14, 30, 90, 180 and 365 days back; or the oldest snapshot when history is shorter)
it stores, per player, how much EHP / EHC / EHB they have gained since then: current minus past, in whole
hours. The page uses this for gain columns, the "biggest gain" sort and sparklines.
Snapshot dates come from each data.json's meta.fetched. Group files at the same commit fill in players
that are only in a group ladder. Needs the full git history (actions/checkout with fetch-depth: 0).
"""
import json, os, subprocess, datetime, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DAYS = [1, 7, 14, 30, 90, 180, 365]

def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf8", check=True).stdout

def load(read, group_files):
    d = json.loads(read("docs/data.json"))
    vals = {r[0].lower(): (r[2], r[3], r[4]) for r in d["rows"]}
    for f in group_files:
        try:
            for r in json.loads(read(f))["rows"]:
                vals.setdefault(r[0].lower(), (r[2], r[3], r[4]))
        except Exception:
            pass
    return d["meta"]["fetched"][:10], vals

def main():
    gdir = os.path.join(ROOT, "docs", "groups")
    cur_groups = [f"docs/groups/{f}" for f in os.listdir(gdir)] if os.path.isdir(gdir) else []
    cur_groups = [f for f in cur_groups if not f.endswith("index.json")]
    today, cur = load(lambda p: open(os.path.join(ROOT, p), encoding="utf8").read(), cur_groups)
    t0 = datetime.date.fromisoformat(today)

    commits = git("log", "--format=%H", "--", "docs/data.json").split()
    snaps = []  # (date, commit) newest first, unique dates, excluding today's
    for c in commits:
        try:
            meta = json.loads(git("show", f"{c}:docs/data.json"))["meta"]
        except Exception:
            continue
        d = meta["fetched"][:10]
        if d >= today or any(s[0] == d for s in snaps): continue
        snaps.append((d, c))
        if datetime.date.fromisoformat(d) < t0 - datetime.timedelta(days=DAYS[-1] + 7): break

    picks = []
    for w in DAYS:
        target = (t0 - datetime.timedelta(days=w)).isoformat()
        best = next((s for s in snaps if s[0] <= target), None) or (snaps[-1] if snaps else None)
        if best and best not in picks: picks.append(best)
    picks.sort()  # oldest first

    dates, cols = [], []
    for d, c in picks:
        files = [f for f in git("ls-tree", "--name-only", c, "docs/groups/").split() if not f.endswith("index.json")]
        _, vals = load(lambda p, c=c: git("show", f"{c}:{p}"), files)
        dates.append(d); cols.append(vals)

    players = {}
    for k, (ehp, ehc, ehb) in cur.items():
        out, any_ = [], False
        for i in range(3):
            now = (ehp, ehc, ehb)[i]
            for vals in cols:
                old = vals.get(k)
                v = None if old is None or old[i] is None or now is None else round(now - old[i])
                any_ |= v is not None
                out.append(v)
        if any_: players[k] = out
    trend = {"today": today, "dates": dates, "p": players}
    path = os.path.join(ROOT, "docs", "trend.json")
    json.dump(trend, open(path + ".tmp", "w", encoding="utf8"), separators=(",", ":"))
    os.replace(path + ".tmp", path)
    print("trend:", today, "points", dates, "players", len(players), "bytes", os.path.getsize(path))
    return 0

if __name__ == "__main__":
    sys.exit(main())
