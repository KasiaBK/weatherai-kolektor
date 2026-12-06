"""Raport kompletności zebranych danych: python collector/check.py [liczba_dni]

Dla każdego dnia (UTC) pokazuje, ile odpytań zapisało każde źródło i ile się spodziewamy:
meteo 144 (co 10 min), synop 24 terminy, open-meteo 8 okien, METAR ok. 48 depesz na lotnisko.
"""
import csv
import gzip
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
today = datetime.now(timezone.utc).date()

print(f"{'dzień (UTC)':<12} {'meteo':>9} {'synop':>7} {'open-meteo':>11} {'METAR/lotn.':>12}  luki meteo > 20 min")
for k in range(days - 1, -1, -1):
    d = today - timedelta(days=k)
    y, m, dd = f"{d:%Y}", f"{d:%m}", f"{d:%d}"
    meteo = sorted((DATA / "meteo" / y / m / dd).glob("*.csv.gz"))
    synop = list((DATA / "synop" / y / m).glob(f"{d}_*.csv.gz"))
    om = list((DATA / "openmeteo" / y / m / dd).glob("*.csv.gz"))
    metar_file = DATA / "metar" / y / m / f"{d}.csv"
    per_ap = Counter()
    if metar_file.exists():
        with open(metar_file, encoding="utf-8") as f:
            per_ap = Counter(r["icao"] for r in csv.DictReader(f))
    mins = [int(p.name[:2]) * 60 + int(p.name[2:4]) for p in meteo]
    gaps = [f"{a // 60:02d}:{a % 60:02d}–{b // 60:02d}:{b % 60:02d}"
            for a, b in zip(mins, mins[1:]) if b - a > 20]
    ap = f"{min(per_ap.values())}–{max(per_ap.values())}" if per_ap else "0"
    print(f"{d!s:<12} {len(meteo):>5}/144 {len(synop):>4}/24 {len(om):>8}/8 {ap:>12}  {', '.join(gaps) or '—'}")

err = DATA / "bledy.csv"
if err.exists():
    rows = list(csv.reader(open(err, encoding="utf-8")))[1:]
    print(f"\nOstatnie błędy źródeł ({len(rows)} łącznie):")
    for r in rows[-5:]:
        print("  ", *r)

last = sorted((DATA / "meteo").rglob("*.csv.gz"))
if last:
    with gzip.open(last[-1], "rt", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    n = sum(1 for r in rows if r["opad_10min"] not in ("", None))
    wet = sum(1 for r in rows if r["opad_10min"] not in ("", None) and float(r["opad_10min"]) > 0)
    print(f"\nOstatni plik meteo: {last[-1].relative_to(DATA)} – {n} stacji z opadem 10-min, {wet} z opadem > 0")
