"""Kolektor danych WeatherAI.

Jedno uruchomienie = jedno odpytanie wszystkich źródeł:
  * IMGW /api/data/meteo  – opad 10-minutowy ze stacji automatycznych (zawsze),
  * IMGW /api/data/synop  – suma opadu ze stacji synoptycznych (nowy termin = nowy plik),
  * METAR (aviationweather.gov) – depesze z 14 lotnisk (dopisywane tylko nowe),
  * Open-Meteo forecast   – prognozy dla 14 lotnisk, raz na 3-godzinne okno UTC.

Tylko biblioteka standardowa Pythona. Błąd jednego źródła nie przerywa pozostałych.
Wszystkie czasy w plikach są w UTC, chyba że nazwa kolumny mówi inaczej
(IMGW meteo podaje opad_10min_data w czasie lokalnym, zapisujemy je bez zmian).
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
UA = "WeatherAI-kolektor/1.0 (projekt badawczy, dane otwarte IMGW-PIB i Open-Meteo)"

# 14 portów lotniczych z METAR; st = najbliższa stacja automatyczna IMGW z opadem 10-min
AIRPORTS = [
    ("EPWA", "Warszawa Chopina", 52.163, 20.961, "352200375"),
    ("EPPO", "Poznań-Ławica", 52.417, 16.835, "352160330"),
    ("EPWR", "Wrocław-Strachowice", 51.1032, 16.8998, "351160424"),
    ("EPKK", "Kraków-Balice", 50.078, 19.797, "350190566"),
    ("EPKT", "Katowice-Pyrzowice", 50.478, 19.085, "250190530"),
    ("EPLL", "Łódź-Lublinek", 51.724, 19.401, "351190465"),
    ("EPRZ", "Rzeszów-Jasionka", 50.112, 22.025, "350220580"),
    ("EPSC", "Szczecin-Goleniów", 53.585, 14.902, "253140060"),
    ("EPGD", "Gdańsk im. L. Wałęsy", 54.379, 18.466, "254180090"),
    ("EPZG", "Zielona Góra-Babimost", 52.137, 15.779, "252150270"),
    ("EPBY", "Bydgoszcz", 53.0962, 17.9949, "253180220"),
    ("EPMO", "Warszawa-Modlin", 52.452, 20.642, "252200080"),
    ("EPRA", "Radom", 51.39, 21.211, "251200150"),
    ("EPLB", "Lublin", 51.239, 22.714, "351220495"),
]

OM_MODELS = ["icon_seamless", "ecmwf_ifs025", "gfs_seamless", "ukmo_seamless"]
OM_VARS = [
    "precipitation", "rain", "showers", "snowfall", "precipitation_probability",
    "temperature_2m", "relative_humidity_2m", "wind_speed_10m", "pressure_msl",
    "cloud_cover", "cape",
]
OM_FORECAST_DAYS = 4  # 96 h wystarcza na wyprzedzenie 72 h; dłuższe leady daje Previous Runs API

NOW = datetime.now(timezone.utc)
STAMP = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- pomocnicze
def log(msg: str) -> None:
    print(f"[{NOW:%H:%M} UTC] {msg}", flush=True)


def get(url: str, tries: int = 3, timeout: int = 40) -> bytes:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 – każdy błąd sieci traktujemy tak samo
            last = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def write_csv_gz(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    # mtime=0 -> ten sam plik daje te same bajty (czystsza historia gita)
    with open(path, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
        gz.write(buf.getvalue().encode("utf-8"))


def day_dir(source: str, dt: datetime) -> Path:
    return DATA / source / f"{dt:%Y}" / f"{dt:%m}" / f"{dt:%d}"


# ---------------------------------------------------------------- IMGW meteo
def collect_meteo() -> None:
    recs = json.loads(get("https://danepubliczne.imgw.pl/api/data/meteo"))
    # zapisujemy tylko to, co potrzebne: opad + temperatura powietrza (kontrola śniegu w lejku)
    temp_keys = sorted({k for r in recs for k in r if k.startswith("temperatura_powietrza")})
    header = ["fetched_at", "kod_stacji", "opad_10min", "opad_10min_data", *temp_keys]
    rows = [[STAMP, r.get("kod_stacji"), r.get("opad_10min"), r.get("opad_10min_data"),
             *[r.get(k) for k in temp_keys]] for r in recs]
    path = day_dir("meteo", NOW) / f"{NOW:%H%M}.csv.gz"
    write_csv_gz(path, header, rows)
    n_p = sum(1 for r in recs if r.get("opad_10min") is not None)
    log(f"meteo: {len(recs)} stacji, {n_p} z opadem 10-min -> {path.relative_to(ROOT)}")
    update_station_list(recs)


def update_station_list(recs: list[dict]) -> None:
    """Metadane stacji w osobnym pliku, nadpisywanym tylko gdy pojawi się zmiana."""
    path = DATA / "stacje_meteo.csv"
    known: dict[str, list[str]] = {}
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.reader(f):
                if row and row[0] != "kod_stacji":
                    known[row[0]] = row
    changed = False
    for r in recs:
        code = r.get("kod_stacji")
        if not code:
            continue
        row = [code, r.get("nazwa_stacji") or "", str(r.get("lat") or ""),
               str(r.get("lon") or ""), str(r.get("wysokosc_npm") or "")]
        if known.get(code) != row:
            known[code] = row
            changed = True
    if changed:
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["kod_stacji", "nazwa_stacji", "lat", "lon", "wysokosc_npm"])
            w.writerows(sorted(known.values()))
        log(f"meteo: zaktualizowano listę stacji ({len(known)})")


# ---------------------------------------------------------------- IMGW synop
def collect_synop() -> None:
    recs = json.loads(get("https://danepubliczne.imgw.pl/api/data/synop"))
    if not recs:
        raise RuntimeError("synop: pusta odpowiedź")
    d, h = recs[0]["data_pomiaru"], int(recs[0]["godzina_pomiaru"])
    path = DATA / "synop" / d[:4] / d[5:7] / f"{d}_{h:02d}.csv.gz"
    if path.exists():
        log(f"synop: termin {d} {h:02d} UTC już zapisany")
        return
    header = ["fetched_at", *recs[0].keys()]
    write_csv_gz(path, header, [[STAMP, *r.values()] for r in recs])
    log(f"synop: {len(recs)} stacji, termin {d} {h:02d} UTC -> {path.relative_to(ROOT)}")


# ---------------------------------------------------------------- METAR
def collect_metar() -> None:
    ids = ",".join(a[0] for a in AIRPORTS)
    raw = get(f"https://aviationweather.gov/api/data/metar?ids={ids}&format=json&hours=3")
    recs = json.loads(raw) if raw.strip() else []
    new_by_day: dict[str, list[list]] = {}
    for r in recs:
        t = r.get("reportTime") or r.get("obsTime")
        if isinstance(t, (int, float)):
            t = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not t:
            continue
        t = str(t).replace(" ", "T")[:19] + "Z"  # jednolity format 2026-12-06T12:30:00Z
        new_by_day.setdefault(t[:10], []).append([r.get("icaoId"), t, r.get("rawOb", ""), STAMP])
    added = 0
    for day, rows in new_by_day.items():
        path = DATA / "metar" / day[:4] / day[5:7] / f"{day}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        seen = set()
        if path.exists():
            with open(path, encoding="utf-8", newline="") as f:
                seen = {(row[0], row[2]) for row in csv.reader(f) if row and row[0] != "icao"}
        fresh = [row for row in rows if (row[0], row[2]) not in seen]
        if not fresh:
            continue
        new_file = not path.exists()
        with open(path, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            if new_file:
                w.writerow(["icao", "report_time_utc", "raw_metar", "fetched_at"])
            w.writerows(sorted(fresh))
        added += len(fresh)
    log(f"metar: {len(recs)} depesz w odpowiedzi, {added} nowych")


# ---------------------------------------------------------------- Open-Meteo
def collect_openmeteo() -> None:
    slot = NOW.replace(hour=NOW.hour // 3 * 3, minute=0, second=0, microsecond=0)
    path = day_dir("openmeteo", slot) / f"{slot:%H}00.csv.gz"
    if path.exists():
        log(f"open-meteo: okno {slot:%H}:00 UTC już zapisane")
        return
    lats = ",".join(str(a[2]) for a in AIRPORTS)
    lons = ",".join(str(a[3]) for a in AIRPORTS)
    header = ["fetched_at", "icao", "model", "valid_time_utc", *OM_VARS]
    rows: list[list] = []
    for model in OM_MODELS:
        data = None
        for vars_ in (OM_VARS, [v for v in OM_VARS if v != "precipitation_probability"]):
            q = urllib.parse.urlencode({
                "latitude": lats, "longitude": lons, "hourly": ",".join(vars_),
                "models": model, "forecast_days": OM_FORECAST_DAYS, "timezone": "GMT",
            })
            try:
                data = json.loads(get(f"https://api.open-meteo.com/v1/forecast?{q}", tries=2))
                break
            except Exception as e:  # noqa: BLE001
                log(f"open-meteo {model}: {e} (ponawiam bez precipitation_probability)")
        if data is None:
            continue
        if isinstance(data, dict):
            data = [data]
        for ap, loc in zip(AIRPORTS, data):
            hr = loc["hourly"]
            for i, t in enumerate(hr["time"]):
                rows.append([STAMP, ap[0], model, t + ":00Z",
                             *[(hr.get(v) or [None] * (i + 1))[i] for v in OM_VARS]])
    if not rows:
        raise RuntimeError("open-meteo: żaden model nie odpowiedział")
    write_csv_gz(path, header, rows)
    log(f"open-meteo: {len(rows)} wierszy -> {path.relative_to(ROOT)}")


# ---------------------------------------------------------------- start
def main() -> int:
    failed = []
    for name, fn in [("meteo", collect_meteo), ("synop", collect_synop),
                     ("metar", collect_metar), ("open-meteo", collect_openmeteo)]:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            failed.append(name)
            log(f"BŁĄD {name}: {e}")
    if failed:
        errlog = DATA / "bledy.csv"
        errlog.parent.mkdir(parents=True, exist_ok=True)
        new = not errlog.exists()
        with open(errlog, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            if new:
                w.writerow(["fetched_at", "zrodla_z_bledem"])
            w.writerow([STAMP, " ".join(failed)])
    return 0  # nie przerywamy pętli w workflow; błędy są w data/bledy.csv


if __name__ == "__main__":
    sys.exit(main())
