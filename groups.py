"""Per-group ladders for the top TempleOSRS groups.

Reads groups.json, ranks Temple's group list (groups/view_groups.php) by average EHP + average EHB,
keeps the top N with at least min_members members (plus any ids in "include", minus "exclude"),
and writes docs/groups/<id>.json for each plus docs/groups/index.json.
Players already in docs/data.json reuse that day's EHP/EHB; everyone else costs one player_stats call.
Runs at ~1 request/second via update.get (Temple rate-limits above that).
"""
import json, os, re, sys, datetime, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # works under python -I too
from update import get, log, B, m200

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(ROOT, "docs")
GD = os.path.join(DOCS, "groups")
ROW = re.compile(r'href="overview\.php\?id=(\d+)">([^<]*)</a></td><td class="group-table-xp"[^>]*>[\d,]*</td>'
                 r'<td class="group-table-ehp[^>]*>([\d,.]*)</td><td class="group-table-ehb[^>]*>([\d,.]*)</td>'
                 r'<td class="group-table-members"[^>]*>(\d+)</td><td[^>]*>.*?title="([^"]*)"')

def num(x):
    return float(x.replace(",", "") or 0)

def group_list():
    html = get("https://templeosrs.com/groups/view_groups.php", raw=True) or ""
    out = {}
    for gid, name, ehp, ehb, mem, kind in ROW.findall(html):
        out[int(gid)] = {"id": int(gid), "name": name.strip(), "avgEhp": round(num(ehp)), "avgEhb": round(num(ehb)),
                         "members": int(mem), "type": kind}
    return out

def summarize(rows, modes):
    """Completion summary for a group, scored like the page's default: equal weight skilling + clog."""
    sc = []
    for name, gm, ehp, ehc, ehb, items, dq in rows:
        m = modes["main" if gm == 0 else "im"]
        sk = min((ehp or 0) / m["ehpMax"], 1); cl = min((ehc or 0) / m["ehcMax"], 1)
        sc.append((name, sk, cl, (sk + cl) / 2))
    if not sc: return {}
    ov = sorted(x[3] for x in sc); n = len(ov)
    med = ov[n // 2] if n % 2 else (ov[n // 2 - 1] + ov[n // 2]) / 2
    top = max(sc, key=lambda x: x[3])
    return {"medOv": round(med, 4), "avgSk": round(sum(x[1] for x in sc) / n, 4), "avgCl": round(sum(x[2] for x in sc) / n, 4),
            "both50": sum(1 for x in sc if x[1] >= .5 and x[2] >= .5), "top": top[0], "topOv": round(top[3], 4)}

def write_members(ids):
    """docs/groups/members.json: lower-case player name -> ids of the listed groups they are in."""
    mem = {}
    for gid in ids:
        for r in json.load(open(os.path.join(GD, f"{gid}.json"), encoding="utf8"))["rows"]:
            mem.setdefault(r[0].lower(), []).append(gid)
    json.dump(mem, open(os.path.join(GD, "members.json"), "w", encoding="utf8"), separators=(",", ":"))

def reindex():
    """Recompute index.json summaries from the group files already on disk (no network)."""
    idx_path = os.path.join(GD, "index.json")
    ix = json.load(open(idx_path, encoding="utf8"))
    for g in ix["groups"]:
        d = json.load(open(os.path.join(GD, f"{g['id']}.json"), encoding="utf8"))
        g.update(summarize(d["rows"], d["meta"]["modes"]))
    json.dump(ix, open(idx_path, "w", encoding="utf8"), separators=(",", ":"))
    write_members([g["id"] for g in ix["groups"]])
    log("reindexed", len(ix["groups"]), "groups")
    return 0

def main():
    if "--index-only" in sys.argv: return reindex()
    cfg = json.load(open(os.path.join(ROOT, "groups.json"), encoding="utf8"))
    limit = int(os.environ.get("GROUPS_LIMIT") or cfg["top"])
    os.makedirs(GD, exist_ok=True)
    idx_path = os.path.join(GD, "index.json")
    old = json.load(open(idx_path, encoding="utf8")) if os.path.exists(idx_path) else {"groups": []}
    base = json.load(open(os.path.join(DOCS, "data.json"), encoding="utf8"))

    listed = group_list()
    if len(listed) < 20:
        log("group list looks broken (", len(listed), "rows ); reusing yesterday's selection")
        listed = {g["id"]: g for g in old["groups"]}
        ranked = [g for g in old["groups"]]
    else:
        ranked = sorted((g for g in listed.values() if g["members"] >= cfg["min_members"] and g["id"] not in cfg["exclude"]),
                        key=lambda g: -(g["avgEhp"] + g["avgEhb"]))[:limit]
    chosen = [g["id"] for g in ranked] + [i for i in cfg["include"] if i not in {g["id"] for g in ranked}]
    log("groups:", chosen)

    pool = {r[0].lower(): r for r in base["rows"]}
    cache = {}

    def stats(name):
        k = name.lower()
        if k in cache: return cache[k]
        if k in pool:
            r = pool[k]; cache[k] = (r[1], r[2], r[4], r[0], r[7] if len(r) > 7 else None, r[8] if len(r) > 8 else None); return cache[k]
        st = get(B + f"player_stats.php?player={urllib.parse.quote(name)}&bosses=1")
        res = None
        if st and "data" in st:
            d, info = st["data"], st["data"].get("info", {})
            gm = info.get("Game mode")
            ek, bk = ("Ehp", "Ehb") if gm == 0 else ("Im_ehp", "Im_ehb")
            if gm is not None and not info.get("Banned") and d.get(ek) is not None:
                res = (gm, round(d[ek] or 0, 1), round(d.get(bk) or 0, 1), info.get("player_name_with_capitalization") or name, m200(d), None)
        cache[k] = res
        return res

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    index = []
    for rank, gid in enumerate(chosen, 1):
        gi = get(B + f"group_info.php?id={gid}")
        info = (gi or {}).get("data", {}).get("info", {})
        members = (gi or {}).get("data", {}).get("members") or []
        if not members:
            log("skip group", gid, "(no member list)")
            prev = next((g for g in old["groups"] if g["id"] == gid), None)
            if prev and os.path.exists(os.path.join(GD, f"{gid}.json")): index.append(prev)
            continue
        cl = get(B + f"collection-log/group_collection_log.php?group={gid}")
        clm = {m["player"].lower(): m for m in (cl or {}).get("data", {}).get("members", [])}
        rows = []
        for name in members:
            s = stats(name)
            if not s: continue
            gm, ehp, ehb, cap, mask, sec = s
            c = clm.get(name.lower())
            ehc = items = None
            if c:
                ehc = c.get("ehc_gilded" if gm == 0 else "im_ehc_gilded")
                items = c.get("total_collections_finished")
            rows.append([cap, gm, ehp, None if ehc is None else round(ehc, 1), ehb, items, 0, mask, sec])
        meta_g = dict(listed.get(gid, {}), id=gid, name=info.get("name") or listed.get(gid, {}).get("name", f"Group {gid}"),
                      members=len(members), tracked=len(rows), rank=rank if gid in [g["id"] for g in ranked] else None)
        out = {"meta": {"fetched": now, "modes": base["meta"]["modes"], "group": meta_g}, "rows": rows}
        tmp = os.path.join(GD, f"{gid}.json.tmp")
        json.dump(out, open(tmp, "w", encoding="utf8"), separators=(",", ":"))
        os.replace(tmp, os.path.join(GD, f"{gid}.json"))
        meta_g.update(summarize(rows, base["meta"]["modes"]))
        index.append(meta_g)
        log(f"group {gid} {meta_g['name']}: {len(rows)}/{len(members)} members tracked")

    if len(index) < max(1, len(chosen) // 2):
        log("ABORT: only", len(index), "of", len(chosen), "groups built; keeping old index")
        return 2
    keep = {f"{g['id']}.json" for g in index} | {"index.json", "members.json"}
    for f in os.listdir(GD):
        if f.endswith(".json") and f not in keep: os.remove(os.path.join(GD, f))
    json.dump({"fetched": now, "rule": cfg["rank_by"], "minMembers": cfg["min_members"], "groups": index},
              open(idx_path, "w", encoding="utf8"), separators=(",", ":"))
    write_members([g["id"] for g in index])
    log("wrote", len(index), "groups;", sum(1 for v in cache.values() if v), "players looked up or reused")
    return 0

if __name__ == "__main__":
    sys.exit(main())
