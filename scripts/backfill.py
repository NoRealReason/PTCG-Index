"""Load history from the TCGCSV daily archives, and fill any day the daily run missed.

Month-ends from Feb 2024, plus every day from late Nov 2026 up to yesterday.
Dates already saved are never downloaded again.
"""
import datetime as dt, json, pathlib, subprocess, tempfile, time, urllib.error, urllib.request

from update import BASE, GROUPS, KINDS, get, is_sealed, load_sealed, matches, save_sealed

START, DAILY_FROM = dt.date(2024, 2, 8), dt.date(2026, 11, 25)
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "history.json"


def wanted():
    days, d = set(), START
    yesterday = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(1)
    while d <= yesterday:
        if d >= DAILY_FROM or (d + dt.timedelta(1)).month != d.month:
            days.add(d)
        d += dt.timedelta(1)
    return sorted(days)


def product_ids(sealed):
    ids = {}
    for code, gid in GROUPS.items():
        products = json.loads(get(f"tcgplayer/3/{gid}/products"))["results"]
        ids[code] = [{p["productId"] for p in products if matches(p["name"], kind)} for kind in KINDS]
        for p in products:
            if is_sealed(p):
                sealed["products"][str(p["productId"])] = [code, p["name"]]
    return ids


def read_day(day, ids, sealed):
    with tempfile.TemporaryDirectory() as tmp:
        archive = pathlib.Path(tmp) / "day.7z"
        req = urllib.request.Request(f"{BASE}archive/tcgplayer/prices-{day}.ppmd.7z",
                                     headers={"User-Agent": "PTCG-Index/1.0"})
        with urllib.request.urlopen(req, timeout=120) as res:
            archive.write_bytes(res.read())
        # extract only the Pokemon sets we track
        paths = [f"{day}/3/{gid}/prices" for gid in GROUPS.values()]
        subprocess.run(["7z", "x", "-y", f"-o{tmp}", str(archive), *paths], check=True, stdout=subprocess.DEVNULL)
        prices, everything = {}, {}
        for code, gid in GROUPS.items():
            path = pathlib.Path(tmp) / str(day) / "3" / str(gid) / "prices"
            market = {}
            if path.exists():
                for row in json.loads(path.read_text())["results"]:
                    if row.get("marketPrice") is not None:
                        market.setdefault(row["productId"], row["marketPrice"])
            for product_id, price in market.items():
                if str(product_id) in sealed["products"]:
                    everything[str(product_id)] = price
            prices[code] = []
            for group in ids[code]:
                values = [market[i] for i in group if i in market]
                prices[code].append(round(sum(values) / len(values), 2) if values else None)
        return prices, everything


def main():
    snaps = json.loads(OUT.read_text())["snapshots"] if OUT.exists() else []
    have = {s["date"] for s in snaps}
    # days the daily run already saved don't need their archive
    daily = OUT.parent / "prices.json"
    if daily.exists():
        have |= {s["date"] for s in json.loads(daily.read_text())["snapshots"]}
    sealed = load_sealed()
    missing = [d for d in wanted() if str(d) not in have or str(d) not in sealed["snapshots"]]
    if not missing:
        print("History is already complete.")
        return
    ids = product_ids(sealed)
    waits = 0
    while missing:
        day = missing[0]
        try:
            prices, everything = read_day(day, ids, sealed)
        except urllib.error.HTTPError as error:
            if error.code == 429 and waits < 8:
                # rate limited: stay quiet until the limit has passed, then carry on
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
            count = sum(v is not None for row in prices.values() for v in row)
            print(f"{day}: {count} prices", flush=True)
            if count:
                sealed["snapshots"][str(day)] = everything
                save_sealed(sealed)
                snaps[:] = [s for s in snaps if s["date"] != str(day)]
                snaps.append({"date": str(day), "p": prices})
                save(snaps)
        missing.pop(0)
        time.sleep(10)


def save(snaps):
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"snapshots": sorted(snaps, key=lambda s: s["date"])}, separators=(",", ":")))


if __name__ == "__main__":
    main()
