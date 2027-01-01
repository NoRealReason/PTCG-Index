"""Sealed prices for sets released before Scarlet & Violet, saved to data/older.json (Research tab only).

Today's prices come from TCGCSV; days not saved yet come from its daily archives, once each.
"""
import json, pathlib, re, subprocess, tempfile, time, urllib.error, urllib.request

from backfill import wanted
from update import BASE, get, is_sealed

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "older.json"
SKIP = re.compile(r"international|half booster box", re.I)

# block -> "set name=year-month of US release", oldest first
BLOCKS = {
    "Base": "Base Set=1999-01,Jungle=1999-06,Fossil=1999-10,Base Set 2=2000-02,Team Rocket=2000-04",
    "Gym": "Gym Heroes=2000-08,Gym Challenge=2000-10",
    "Neo": "Neo Genesis=2000-12,Neo Discovery=2001-06,Neo Revelation=2001-09,Neo Destiny=2002-02",
    "e-Card": "Legendary Collection=2002-05,Expedition=2002-09,Aquapolis=2003-01,Skyridge=2003-05",
    "EX": "Ruby and Sapphire=2003-07,Sandstorm=2003-09,Dragon=2003-11,Team Magma vs Team Aqua=2004-03,"
          "Hidden Legends=2004-06,FireRed and LeafGreen=2004-09,Team Rocket Returns=2004-11,Deoxys=2005-02,"
          "Emerald=2005-05,Unseen Forces=2005-08,Delta Species=2005-10,Legend Maker=2006-02,Holon Phantoms=2006-05,"
          "Crystal Guardians=2006-08,Dragon Frontiers=2006-11,Power Keepers=2007-02",
    "Diamond & Pearl": "Diamond and Pearl=2007-05,Mysterious Treasures=2007-08,Secret Wonders=2007-11,"
                       "Great Encounters=2008-02,Majestic Dawn=2008-05,Legends Awakened=2008-08,Stormfront=2008-11",
    "Platinum": "Platinum=2009-02,Rising Rivals=2009-05,Supreme Victors=2009-08,Arceus=2009-11",
    "HeartGold & SoulSilver": "HeartGold SoulSilver=2010-02,Unleashed=2010-05,Undaunted=2010-08,"
                              "Triumphant=2010-11,Call of Legends=2011-02",
    "Black & White": "Black and White=2011-04,Emerging Powers=2011-08,Noble Victories=2011-11,Next Destinies=2012-02,"
                     "Dark Explorers=2012-05,Dragons Exalted=2012-08,Boundaries Crossed=2012-11,Plasma Storm=2013-02,"
                     "Plasma Freeze=2013-05,Plasma Blast=2013-08,Legendary Treasures=2013-11",
    "XY": "XY Base Set=2014-02,Flashfire=2014-05,Furious Fists=2014-08,Phantom Forces=2014-11,Primal Clash=2015-02,"
          "Roaring Skies=2015-05,Ancient Origins=2015-08,BREAKthrough=2015-11,BREAKpoint=2016-02,Generations=2016-02,"
          "Fates Collide=2016-05,Steam Siege=2016-08,Evolutions=2016-11",
    "Sun & Moon": "SM Base Set=2017-02,Guardians Rising=2017-05,Burning Shadows=2017-08,Shining Legends=2017-10,"
                  "Crimson Invasion=2017-11,Ultra Prism=2018-02,Forbidden Light=2018-05,Celestial Storm=2018-08,"
                  "Dragon Majesty=2018-09,Lost Thunder=2018-11,Team Up=2019-02,Unbroken Bonds=2019-05,"
                  "Unified Minds=2019-08,Hidden Fates=2019-08,Cosmic Eclipse=2019-11",
    "Sword & Shield": "Sword and Shield=2020-02,Rebel Clash=2020-05,Darkness Ablaze=2020-08,Champion's Path=2020-09,"
                      "Vivid Voltage=2020-11,Shining Fates=2021-02,Battle Styles=2021-03,Chilling Reign=2021-06,"
                      "Evolving Skies=2021-08,Celebrations=2021-10,Fusion Strike=2021-11,Brilliant Stars=2022-02,"
                      "Astral Radiance=2022-05,Pokemon GO=2022-07,Lost Origin=2022-09,Silver Tempest=2022-11,Crown Zenith=2023-01",
}


def key(name):
    """TCGplayer prefixes some set names with a series code, e.g. 'SWSH07: Evolving Skies'."""
    name = re.sub(r"^\s*(swsh|sm|xy|bw|dp|hgss|ex)\d*\s*(:|\s-\s)\s*|^\s*ex\s+", "", name, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", re.sub(r"&|\band\b", "", name.lower()))


def find_groups():
    groups = json.loads(get("tcgplayer/3/groups"))["results"]
    by = {}
    for g in groups:
        by.setdefault(key(g["name"]), g["groupId"])
    # the first set of a series is often called "<series> Base Set"
    other = {"XY Base Set": ["XY"], "SM Base Set": ["Sun and Moon"], "Sword and Shield": ["Sword and Shield Base Set"],
             "HeartGold SoulSilver": ["HeartGold and SoulSilver Base Set"], "Black and White": ["Black and White Base Set"],
             "Diamond and Pearl": ["Diamond and Pearl Base Set"]}
    sets, missing = {}, []
    for block, text in BLOCKS.items():
        for item in text.split(","):
            name, date = item.split("=")
            gid = next((by[key(n)] for n in [name, *other.get(name, [])] if key(n) in by), None)
            if gid is None:
                missing.append(name)
            else:
                sets[str(gid)] = {"n": name.replace(" and ", " & "), "era": block, "d": date}
    if missing:
        print("No TCGplayer group found for:", ", ".join(missing))
        print("Groups:", " | ".join(sorted(g["name"] for g in groups)))
    return sets


def market(rows):
    best = {}
    for row in rows:
        if row.get("marketPrice") is not None:
            best.setdefault(str(row["productId"]), row["marketPrice"])
    return best


def load():
    raw = json.loads(OUT.read_text()) if OUT.exists() else {"dates": [], "sets": {}}
    for s in raw["sets"].values():
        s["p"] = {i: [n, {d: v for d, v in zip(raw["dates"], prices) if v is not None}] for i, (n, prices) in s["p"].items()}
    return set(raw["dates"]), raw["sets"]


def save(dates, sets):
    days = sorted(dates)
    out = {g: {**s, "p": {i: [n, [p.get(d) for d in days]] for i, (n, p) in s["p"].items()}} for g, s in sets.items()}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"dates": days, "sets": out}, separators=(",", ":"), sort_keys=True))


def record(sets, day, prices):
    for gid, s in sets.items():
        for i, (_, history) in s["p"].items():
            if i in prices.get(gid, {}):
                history[day] = prices[gid][i]


def read_archive(day, gids):
    with tempfile.TemporaryDirectory() as tmp:
        archive = pathlib.Path(tmp) / "day.7z"
        req = urllib.request.Request(f"{BASE}archive/tcgplayer/prices-{day}.ppmd.7z",
                                     headers={"User-Agent": "PTCG-Index/1.0"})
        with urllib.request.urlopen(req, timeout=120) as res:
            archive.write_bytes(res.read())
        paths = [f"{day}/3/{gid}/prices" for gid in gids]
        subprocess.run(["7z", "x", "-y", f"-o{tmp}", str(archive), *paths], check=True, stdout=subprocess.DEVNULL)
        out = {}
        for gid in gids:
            path = pathlib.Path(tmp) / str(day) / "3" / gid / "prices"
            out[gid] = market(json.loads(path.read_text())["results"]) if path.exists() else {}
        return out


def main():
    dates, saved = load()
    found = find_groups()
    sets = {gid: {**info, "p": saved.get(gid, {}).get("p", {})} for gid, info in found.items()}
    added = {gid for gid in sets if gid not in saved}
    today = get("last-updated.txt").strip()[:10]
    prices = {}
    for gid, s in sets.items():
        try:
            products = json.loads(get(f"tcgplayer/3/{gid}/products"))["results"]
            prices[gid] = market(json.loads(get(f"tcgplayer/3/{gid}/prices"))["results"])
        except Exception as error:
            print(f"{s['n']}: skipped today ({error})")
            continue
        for p in products:
            i = str(p["productId"])
            if is_sealed(p) and not SKIP.search(p["name"]) and i in prices[gid]:
                s["p"].setdefault(i, [p["name"], {}])[0] = p["name"]
        print(f"{s['n']}: {len(s['p'])} sealed products")
    record(sets, today, prices)
    dates.add(today)
    # a set seen for the first time needs every past day read again
    missing = [d for d in wanted() if str(d) not in dates or (added and saved)]
    print(f"{len(missing)} days of older history to load", flush=True)
    waits = 0
    while missing:
        day = missing[0]
        try:
            old = read_archive(day, list(sets))
        except urllib.error.HTTPError as error:
            if error.code == 429 and waits < 8:
                waits += 1
                print(f"{day}: rate limited, waiting 11 minutes", flush=True)
                time.sleep(660)
                continue
            if error.code == 429:
                print("Still rate limited; the next run will pick up from here.")
                break
            print(f"{day}: skipped ({error})")
        except Exception as error:
            print(f"{day}: skipped ({error})")
        else:
            record(sets, str(day), old)
            dates.add(str(day))
            save(dates, sets)
            print(f"{day}: loaded", flush=True)
        missing.pop(0)
        time.sleep(5)
    save(dates, sets)


if __name__ == "__main__":
    main()
