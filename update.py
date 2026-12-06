"""Daily refresh for the OSRS completion ladder.

Pulls player pools (clog ladder top 1,000, total-XP top 1,000, top 10 per boss) for irons and mains
from the TempleOSRS API, fetches each player's EHP/EHB and gilded EHC, and writes docs/data.json (served by GitHub Pages; run daily by .github/workflows/update.yml).
Runs at ~1 request/second to stay under Temple's Cloudflare rate limit (~2.5-3h total).
Exit code 0 = new data.json written; 2 = pull looked incomplete, old data kept.
"""
import json, os, re, sys, time, datetime, urllib.request, urllib.parse, urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
WORK, SITE = os.path.join(ROOT, "work"), os.path.join(ROOT, "docs")
FALLBACK_BOSSES = ['33', '34', '37', '38', '39', '40', '41', '42', '43', '44', '46', '47', '48', '50', '51', '52', '54', '55', '56', '57', '58', '61', '62', '63', '64', '65', '66', '67', '68', '69', '70', '71', '72', '75', '76', '77', '78', '82', '85', '88', '89', '93', '94', '95', '96', '97', '98', '100', '101', '102', '103', '104', '106', '107', '109', '110', '111', '112', '115', '116', '117', '118', '120', '121', '122', '123', '124']
B = "https://templeosrs.com/api/"
UA = {"User-Agent": "Mozilla/5.0 (osrs-completion-ladder; daily)"}
delay = 1.0
SKILLS = ["Attack", "Defence", "Strength", "Hitpoints", "Ranged", "Prayer", "Magic", "Cooking", "Woodcutting", "Fletching",
          "Fishing", "Firemaking", "Crafting", "Smithing", "Mining", "Herblore", "Agility", "Thieving", "Slayer", "Farming",
          "Runecraft", "Hunter", "Construction", "Sailing"]  # bit i of the 200m mask = SKILLS[i]
SECTIONS = ["bosses", "raids", "clues_gilded", "minigames", "other"]  # Temple category_hours: time_to_finish_<section>

def m200(d):
    return sum(1 << i for i, k in enumerate(SKILLS) if (d.get(k) or 0) >= 200_000_000)

CLOG_PAGES, XP_PAGES = 5, 5  # 200 players per page: top 1,000 of the clog ladder and of total XP

MODES = {  # per-ladder constants (hours) measured from Temple on 2026-12-03
    "im":   {"ladder": "im",   "hs": 1, "gms": (1, 3), "ehp": "Im_ehp", "ehb": "Im_ehb", "ehc": "ehc_gilded_im",
             "meta": {"ehpMax": 20607.15, "ehcMax": 21442.1, "ehc3aMax": 62363.4, "label": "IM"}},
    "main": {"ladder": "main", "hs": 0, "gms": (0,),   "ehp": "Ehp",    "ehb": "Ehb",    "ehc": "ehc_gilded",
             "meta": {"ehpMax": 12402.16, "ehcMax": 18131.7, "ehc3aMax": 57787.8, "label": "main"}},
}

def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)

def get(url, raw=False):
    global delay
    for k in range(6):
        time.sleep(delay)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                body = r.read().decode("utf8")
                return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                delay = min(delay * 1.3, 5)
                log("429, sleeping 60s; delay now", round(delay, 2))
                time.sleep(60)
            else:
                log("HTTP", e.code, url); return None
        except Exception as e:
            log("error", type(e).__name__, url); time.sleep(5)
    log("FAIL", url); return None

def boss_indexes():
    path = os.path.join(WORK, "skill_data.js")
    js = get("https://templeosrs.com/js/skill_data.js", raw=True)
    if js and '"type": "boss"' in js:
        os.makedirs(WORK, exist_ok=True)
        open(path, "w", encoding="utf8").write(js)
    elif os.path.exists(path):
        js = open(path, encoding="utf8").read()
    else:
        return FALLBACK_BOSSES
    out = []
    for o in re.findall(r"\{[^{}]*\}", js):
        i = re.search(r'"index": "?(\d+)', o)
        if '"type": "boss"' in o and i and int(i.group(1)) < 200:
            out.append(i.group(1))
    return out

def pull(mode, bosses):
    c = MODES[mode]
    pool = {}
    def add(name):
        if name: pool.setdefault(name.lower(), name)
    for pg in range(1, 1 + CLOG_PAGES):
        for r in get(B + f"collection-log/ladders/hours.php?gamemode={c['ladder']}&count=200&page={pg}") or []:
            add(r["player"])
    for pg in range(1, 1 + XP_PAGES):
        d = get(B + f"skill_hiscores.php?skill=Overall&gamemode={c['hs']}&count=200&page={pg}")
        for p in (d or {}).get("data", {}).get("players", {}).values(): add(p["username"])
    for i in bosses:
        d = get(B + f"skill_hiscores.php?skill={i}&type=boss&gamemode={c['hs']}&count=10")
        for p in (d or {}).get("data", {}).get("players", {}).values(): add(p["username"])
    log(mode, "pool", len(pool))
    rows = []
    for n, name in enumerate(pool.values()):
        q = urllib.parse.quote(name)
        st = get(B + f"player_stats.php?player={q}&bosses=1")
        if not st or "data" not in st: continue
        d, info = st["data"], st["data"].get("info", {})
        if info.get("Game mode") not in c["gms"] or info.get("Disqualified") or info.get("Banned"): continue
        if d.get(c["ehp"]) is None: continue
        ehc = items = sec = None
        cl = get(B + f"collection-log/player_collection_log.php?player={q}&categories=zulrah&categoryhours=1")
        if cl and "data" in cl:
            ehc, items = cl["data"].get(c["ehc"]), cl["data"].get("total_collections_finished")
            ch = cl["data"].get("category_hours") or {}
            if all(f"time_to_finish_{k}" in ch for k in SECTIONS):
                sec = [round(ch[f"time_to_finish_{k}"]) for k in SECTIONS]
        rows.append([info.get("player_name_with_capitalization") or name, info.get("Game mode"),
                     round(d[c["ehp"]] or 0, 1), None if ehc is None else round(ehc, 1),
                     round(d.get(c["ehb"]) or 0, 1), items, 0, m200(d), sec])
        if n % 100 == 0: log(mode, n, "/", len(pool))
    return rows

def main():
    out = os.path.join(SITE, "data.json")
    old = json.load(open(out, encoding="utf8")) if os.path.exists(out) else {"rows": []}
    old_n = {m: sum(1 for r in old["rows"] if (r[1] == 0) == (m == "main")) for m in MODES}
    bosses = boss_indexes()
    meta = {"fetched": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
            "modes": {}, "poolNote": {"clog": 200 * CLOG_PAGES, "xp": 200 * XP_PAGES}}
    rows = []
    for m in MODES:
        r = pull(m, bosses)
        if len(r) < 0.8 * old_n[m]:
            log(f"ABORT: {m} pulled {len(r)} rows vs {old_n[m]} last time; keeping old data")
            return 2
        secs = [x[8] for x in r if x[8]]
        meta["modes"][m] = dict(MODES[m]["meta"], ehbLeader=round(max([x[4] for x in r] or [1]), 1),
                                secMax=[max(v[i] for v in secs) for i in range(len(SECTIONS))] if secs else None)
        rows += r
    tmp = out + ".tmp"
    json.dump({"meta": meta, "rows": rows}, open(tmp, "w", encoding="utf8"), separators=(",", ":"))
    os.replace(tmp, out)
    log("wrote", out, {m: sum(1 for x in rows if (x[1] == 0) == (m == "main")) for m in MODES}, meta["fetched"])
    return 0

if __name__ == "__main__":
    sys.exit(main())
