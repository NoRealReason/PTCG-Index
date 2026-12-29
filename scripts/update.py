"""Save today's TCGplayer market prices (via tcgcsv.com) to data/prices.json."""
import json, pathlib, re, sys, time, urllib.error, urllib.request

BASE = "https://tcgcsv.com/"
GROUPS = dict(SVI=22873, PAL=23120, OBF=23228, MEW=23237, PAR=23286, PAF=23353, TEF=23381,
              TWM=23473, SFA=23529, SCR=23537, SSP=23651, PRE=23821, JTG=24073, DRI=24269,
              BLK=24325, WHT=24326, MEG=24380, PFL=24448, ASC=24541, POR=24587, CRI=24655,
              PBL=24688, DLR=24831)
GROUPS["30C"] = 24722
KINDS = ["Booster Box", "Elite Trainer Box", "Booster Bundle"]
ROOT = pathlib.Path(__file__).resolve().parent.parent
SEALED = ROOT / "data" / "sealed.json"
# left out of the whole-set index: multiples of another product, and code cards
NOT_SEALED = re.compile(r"\bcase\b|\bcarton\b|collection set \[|display|set of|\[set|code card|sam.s club|costco|fun pack", re.I)
SKIP = re.compile(r"case|pokemon center|pokémon center|enhanced|half|display|code card|exclusive|set of|costco|2-pack", re.I)


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "PTCG-Index/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                body = res.read().decode()
            time.sleep(0.2)
            return body
        except OSError as error:
            if attempt == 3:
                raise
            # one failed request shouldn't lose the whole day
            wait = 660 if getattr(error, "code", None) == 429 else 15 * (attempt + 1)
            print(f"{path}: {error}; retrying in {wait}s", flush=True)
            time.sleep(wait)


def matches(name, kind):
    """The plain product, allowing a variant tag such as [Koraidon]."""
    return not SKIP.search(name) and bool(re.search(kind + r"(\s*[\[\(].*[\]\)]|\s+-\s+.*)?$", name, re.I))


def is_product(product):
    """Anything you can own sealed, cases and displays included (cards carry a number and rarity)."""
    fields = {f["name"] for f in product.get("extendedData", [])}
    return not fields & {"Number", "Rarity"} and not re.search("code card|fun pack", product["name"], re.I)


def is_sealed(product):
    """The products that count toward a set's index."""
    return is_product(product) and not NOT_SEALED.search(product["name"])


def load_sealed():
    return json.loads(SEALED.read_text()) if SEALED.exists() else {"products": {}, "snapshots": {}}


def save_sealed(data):
    SEALED.parent.mkdir(exist_ok=True)
    SEALED.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True))


def check_complete(sealed, today, date):
    """Refuse a day that is missing a whole set, or much of what the day before had."""
    earlier = [d for d in sealed["snapshots"] if d < date]
    if not earlier:
        return
    before = sealed["snapshots"][max(earlier)]
    code = lambda i: sealed["products"][i][0]
    lost = {code(i) for i in before} - {code(i) for i in today}
    if lost or len(today) < 0.9 * len(before):
        sys.exit(f"Incomplete data ({len(today)} of {len(before)} products, missing sets: {sorted(lost)}).")


def main():
    sealed, today = load_sealed(), {}
    date = get("last-updated.txt").strip()[:10]
    prices = {}
    for code, gid in GROUPS.items():
        products = json.loads(get(f"tcgplayer/3/{gid}/products"))["results"]
        market = {}
        for row in json.loads(get(f"tcgplayer/3/{gid}/prices"))["results"]:
            if row.get("marketPrice") is not None:
                market.setdefault(row["productId"], row["marketPrice"])
        for p in products:
            if is_product(p) and p["productId"] in market:
                sealed["products"][str(p["productId"])] = [code, p["name"]]
                today[str(p["productId"])] = market[p["productId"]]
                print(f"sealed {code}  {p['name']}: ${market[p['productId']]}")
        prices[code] = []
        for kind in KINDS:
            found = [p for p in products if matches(p["name"], kind) and p["productId"] in market]
            for p in found:
                print(f"{code}  {p['name']}: ${market[p['productId']]}")
            # several versions of one product (two ETB designs) are averaged
            values = [market[p["productId"]] for p in found]
            prices[code].append(round(sum(values) / len(values), 2) if values else None)

    count = sum(v is not None for row in prices.values() for v in row)
    print(f"{count} prices for {date}")
    if count < 40:
        sys.exit("Too few prices found; keeping the old file.")

    check_complete(sealed, today, date)
    sealed["snapshots"][date] = today
    save_sealed(sealed)
    out = ROOT / "data" / "prices.json"
    snaps = json.loads(out.read_text())["snapshots"] if out.exists() else []
    snaps = [s for s in snaps if s["date"] != date] + [{"date": date, "p": prices}]
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"snapshots": sorted(snaps, key=lambda s: s["date"])}, separators=(",", ":")))


if __name__ == "__main__":
    main()
