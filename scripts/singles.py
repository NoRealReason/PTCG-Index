"""Save TCGplayer market prices of each set's single cards to data/singles/<SET>.json.

Today's prices come from TCGCSV; days not saved yet come from its daily archives, once each.
"""
import datetime as dt, json, pathlib, subprocess, tempfile, time, urllib.error, urllib.request

from backfill import wanted
from update import BASE, GROUPS, get

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "singles"
TRACK = 3.0  # cards worth at least this much are kept; cheaper ones are mostly noise
PREFER = ["Holofoil", "Normal", "Reverse Holofoil"]  # same printing every day
RELEASED = {k: dt.date.fromisoformat(v) for k, v in dict(
    SVI="2023-03-31", PAL="2023-06-09", OBF="2023-08-11", MEW="2023-09-22", PAR="2023-11-03",
    PAF="2024-01-26", TEF="2024-03-22", TWM="2024-05-24", SFA="2024-08-02", SCR="2024-09-13",
    SSP="2024-11-08", PRE="2025-01-17", JTG="2025-03-28", DRI="2025-05-30", BLK="2025-07-18",
    WHT="2025-07-18", MEG="2025-09-26", PFL="2025-11-14", ASC="2026-01-30", POR="2026-03-27",
    CRI="2026-05-22", PBL="2026-07-17", DLR="2026-11-06", **{"30C": "2026-09-16"}).items()}


def market(rows):
    """One market price per product."""
    rank = lambda r: PREFER.index(r.get("subTypeName")) if r.get("subTypeName") in PREFER else len(PREFER)
    best = {}
    for row in sorted((r for r in rows if r.get("marketPrice") is not None), key=rank):
        best.setdefault(str(row["productId"]), row["marketPrice"])
    return best


def load(code):
    """{"dates": set of saved days, "cards": {id: {"info": [...], "p": {day: price}}}}"""
    path = OUT / f"{code}.json"
    if not path.exists():
        return {"dates": set(), "cards": {}}
    raw = json.loads(path.read_text())
    cards = {i: {"info": c[:4], "p": {d: v for d, v in zip(raw["dates"], c[4]) if v is not None}}
             for i, c in raw["cards"].items()}
    return {"dates": set(raw["dates"]), "cards": cards}


def save(code, data):
    OUT.mkdir(parents=True, exist_ok=True)
    dates = sorted(data["dates"])
    cards = {i: [*c["info"], [c["p"].get(d) for d in dates]] for i, c in data["cards"].items()}
    (OUT / f"{code}.json").write_text(json.dumps({"dates": dates, "cards": cards}, separators=(",", ":"), sort_keys=True))


def record(data, day, prices):
    data["dates"].add(day)
    for i, card in data["cards"].items():
        if i in prices:
            card["p"][day] = prices[i]


def today(sets):
    day = get("last-updated.txt").strip()[:10]
    for code, gid in GROUPS.items():
        try:
            products = json.loads(get(f"tcgplayer/3/{gid}/products"))["results"]
            prices = market(json.loads(get(f"tcgplayer/3/{gid}/prices"))["results"])
        except Exception as error:
            print(f"{code}: skipped today ({error})")
            continue
        data = sets[code]
        for p in products:
            extra = {f["name"]: f["value"] for f in p.get("extendedData", [])}
            i = str(p["productId"])
            if ("Number" in extra or "Rarity" in extra) and "code card" not in p["name"].lower() \
                    and (i in data["cards"] or prices.get(i, 0) >= TRACK):
                card = data["cards"].setdefault(i, {"p": {}})
                card["info"] = [p["name"], extra.get("Number", ""), extra.get("Rarity", ""), p.get("imageUrl", "")]
        if data["cards"] and day >= str(RELEASED[code]):
            record(data, day, prices)
            save(code, data)
        print(f"{code}: {len(data['cards'])} cards tracked")


def read_archive(day):
    """Prices on one day, by set."""
    with tempfile.TemporaryDirectory() as tmp:
        archive = pathlib.Path(tmp) / "day.7z"
        req = urllib.request.Request(f"{BASE}archive/tcgplayer/prices-{day}.ppmd.7z",
                                     headers={"User-Agent": "PTCG-Index/1.0"})
        with urllib.request.urlopen(req, timeout=120) as res:
            archive.write_bytes(res.read())
        paths = [f"{day}/3/{gid}/prices" for gid in GROUPS.values()]
        subprocess.run(["7z", "x", "-y", f"-o{tmp}", str(archive), *paths], check=True, stdout=subprocess.DEVNULL)
        out = {}
        for code, gid in GROUPS.items():
            path = pathlib.Path(tmp) / str(day) / "3" / str(gid) / "prices"
            out[code] = market(json.loads(path.read_text())["results"]) if path.exists() else {}
        return out


def history(sets):
    lacks = lambda d: [c for c in GROUPS if sets[c]["cards"] and RELEASED[c] <= d and str(d) not in sets[c]["dates"]]
    missing = [d for d in wanted() if lacks(d)]
    print(f"{len(missing)} days of card history to load", flush=True)
    waits = 0
    while missing:
        day = missing[0]
        try:
            prices = read_archive(day)
        except urllib.error.HTTPError as error:
            if error.code == 429 and waits < 8:
                waits += 1
                print(f"{day}: rate limited, waiting 11 minutes", flush=True)
                time.sleep(660)
                continue
            if error.code == 429:
                print("Still rate limited; the next run will pick up from here.")
                break
            if error.code == 403:
                print(f"The price archive is not being served ({error}); leaving history as it is.")
                break
            print(f"{day}: skipped ({error})")
        except Exception as error:
            print(f"{day}: skipped ({error})")
        else:
            for code in lacks(day):
                record(sets[code], str(day), prices[code])
                save(code, sets[code])
            print(f"{day}: loaded", flush=True)
        missing.pop(0)
        time.sleep(10)


def main():
    sets = {code: load(code) for code in GROUPS}
    today(sets)
    history(sets)


if __name__ == "__main__":
    main()
