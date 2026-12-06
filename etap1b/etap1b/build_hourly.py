"""Etap 1b WeatherAI: zbiór godzinowy natężenia opadu, wyprzedzenie 24 h.

Kroki:
  1. Stacje: wszystkie stacje SYNOP (kod 35xxxxxxx) z data/stacje_meteo.csv; kolumna `lotnisko`
     dla stacji najbliższej danemu portowi (w promieniu MAX_KM, jak w Etapie 1a).
  2. Obserwacje: datastore IMGW, telemetria meteo, miesięczne archiwa Meteo_RRRR-MM.zip
     (B00608S opad 10 min, B00606S opad 1 h, B00300S temperatura). Natężenie godzinowe = suma
     sześciu wartości 10-minutowych w godzinie; dodatkowo szczyt 10-minutowy w mm/h.
  3. Strefa czasowa telemetrii: wykrywana automatycznie – przesunięcie (0, -1, -2 h), przy którym
     sumy 6 h z telemetrii najlepiej zgadzają się z WO6G z archiwum SYNOP (Etap 1a).
  4. Prognozy: Open-Meteo Previous Runs, godzinowe, previous_day0..2. Pliki z Etapu 1a są
     wykorzystywane ponownie; brakujące stacje pobierane dla MODELS_NEW (ICON, ECMWF).
  5. Zbiór history/zbior_1h_lead24.csv.gz + raport history/raport_etap1b.md.

Tylko biblioteka standardowa. Uruchamiane przez .github/workflows/etap1b.yml (trwa 1,5–3 h).
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import math
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "history"
RAW_FC = OUT / "prognozy_previous_runs"
UA = "WeatherAI-etap1b/1.0 (projekt badawczy, dane otwarte IMGW-PIB i Open-Meteo)"
DS = "https://danepubliczne.imgw.pl/datastore/getfiledown/Arch/Telemetria/Meteo"
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"

START = date(2024, 1, 1)
MAX_KM = 40.0
PARAMS = {"B00608S": "rr10", "B00606S": "rr1h", "B00300S": "t2m"}
MODELS_NEW = {"icon": ["icon_seamless"], "ecmwf": ["ecmwf_ifs025", "ecmwf_ifs"]}
ALL_MODELS = ["icon", "ecmwf", "gfs", "ukmo"]
PAUSE_S = int(os.environ.get("PAUSE_S", "45"))  # Open-Meteo: długie zakresy liczą się jako wiele wywołań
MAX10 = 30.0  # mm / 10 min – powyżej uznajemy za błąd telemetrii
THRESHOLDS = [0.1, 1.0, 5.0]  # mm/h
LEAD = 1  # previous_day1 ≈ wyprzedzenie 24 h

AIRPORTS = [
    ("EPWA", 52.163, 20.961), ("EPPO", 52.417, 16.835), ("EPWR", 51.1032, 16.8998),
    ("EPKK", 50.078, 19.797), ("EPKT", 50.478, 19.085), ("EPLL", 51.724, 19.401),
    ("EPRZ", 50.112, 22.025), ("EPSC", 53.585, 14.902), ("EPGD", 54.379, 18.466),
    ("EPZG", 52.137, 15.779), ("EPBY", 53.0962, 17.9949), ("EPMO", 52.452, 20.642),
    ("EPRA", 51.39, 21.211), ("EPLB", 51.239, 22.714),
]


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def get(url: str, tries: int = 5, timeout: int = 300) -> bytes | None:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            body = e.read()[:300].decode("utf-8", "replace")
            if e.code == 400:
                raise RuntimeError(f"400: {body}") from e
            wait = 90 if e.code == 429 else 15 * (i + 1)
            log(f"  HTTP {e.code}, czekam {wait} s ({body[:120]})")
            time.sleep(wait)
        except Exception as e:  # noqa: BLE001
            log(f"  błąd sieci: {e}; ponawiam")
            time.sleep(15 * (i + 1))
    raise RuntimeError(f"nie udało się pobrać {url}")


def km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def num(s: str | None) -> float | None:
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%MZ")


# ------------------------------------------------------------------ 1. stacje
def load_stations() -> dict[str, dict]:
    st: dict[str, dict] = {}
    with open(ROOT / "data" / "stacje_meteo.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["kod_stacji"].startswith("35") and r["lat"] and r["lon"]:
                st[r["kod_stacji"]] = {"name": r["nazwa_stacji"], "lat": float(r["lat"]),
                                       "lon": float(r["lon"]), "airports": []}
    for icao, lat, lon in AIRPORTS:
        code = min(st, key=lambda c: km(lat, lon, st[c]["lat"], st[c]["lon"]))
        d = km(lat, lon, st[code]["lat"], st[code]["lon"])
        if d <= MAX_KM:
            st[code]["airports"].append((icao, round(d, 1)))
    log(f"stacje SYNOP: {len(st)}, z lotniskiem: {sum(1 for s in st.values() if s['airports'])}")
    return st


# ------------------------------------------------------------------ 2. telemetria
def parse_ts(s: str) -> datetime | None:
    s = s.strip().strip('"')
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    return None


def months(until: date):
    y, m = START.year, START.month
    while (y, m) <= (until.year, until.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def hour_end(ts: datetime) -> datetime:
    """Stempel t dotyczy (t-10 min, t]; godzina kończąca się o H obejmuje stemple H-50 min … H:00."""
    base = ts.replace(minute=0, second=0)
    return base if ts.minute == 0 and ts.second == 0 else base + timedelta(hours=1)


def fetch_telemetry(codes: set[str]) -> tuple[dict, dict, dict, list[str]]:
    """Agreguje już przy czytaniu (oszczędność pamięci), w surowym czasie archiwum:
    rr10[(kod, koniec_godziny)] = [suma, liczba, maks], rr1h[(kod, ts)] = v, t2m[(kod, koniec_godziny)] = [suma, liczba]."""
    rr10: dict = defaultdict(lambda: [0.0, 0, 0.0])
    rr1h: dict = {}
    t2m: dict = defaultdict(lambda: [0.0, 0])
    notes: list[str] = []
    today = datetime.now(timezone.utc).date()
    first_listing_logged = False
    for y, m in months(today):
        blob = None
        for ext in (".zip", ".ZIP"):
            b = get(f"{DS}/{y}/Meteo_{y}-{m:02d}{ext}")
            if b and len(b) > 1000:
                blob = b
                break
        if not blob:
            notes.append(f"{y}-{m:02d}: brak archiwum")
            log(f"telemetria {y}-{m:02d}: brak archiwum")
            continue
        with tempfile.TemporaryFile() as tmp:
            tmp.write(blob)
            del blob
            tmp.seek(0)
            with zipfile.ZipFile(tmp) as z:
                names = z.namelist()
                if not first_listing_logged:
                    log(f"  zawartość archiwum (przykład): {names[:15]}")
                    first_listing_logged = True
                n_rows = 0
                for name in names:
                    base = name.rsplit("/", 1)[-1].upper()
                    pcode = next((p for p in PARAMS if p in base), None)
                    if not pcode:
                        continue
                    kind = PARAMS[pcode]
                    with z.open(name) as fh:
                        for line in io.TextIOWrapper(fh, encoding="cp1250", errors="replace"):
                            parts = line.split(";")
                            if len(parts) < 4:
                                continue
                            code = parts[0].strip().strip('"')
                            if code not in codes:
                                continue
                            ts = parse_ts(parts[2])
                            v = num(parts[3])
                            if ts is None or v is None:
                                continue
                            if kind == "rr10":
                                if 0 <= v <= MAX10:
                                    a = rr10[(code, hour_end(ts))]
                                    a[0] += v
                                    a[1] += 1
                                    a[2] = max(a[2], v)
                            elif kind == "rr1h":
                                rr1h[(code, ts)] = v
                            else:
                                a = t2m[(code, hour_end(ts))]
                                a[0] += v
                                a[1] += 1
                            n_rows += 1
        log(f"telemetria {y}-{m:02d}: {n_rows} wartości dla stacji SYNOP")
        if n_rows == 0:
            notes.append(f"{y}-{m:02d}: archiwum bez danych dla stacji SYNOP")
    return rr10, rr1h, t2m, notes


def hourly_from_10min(rr10: dict, offset_h: int) -> dict:
    """(kod, koniec_godziny_UTC) -> [suma, liczba_wartości, maks_10min] po przesunięciu o offset_h."""
    d = timedelta(hours=offset_h)
    return {(code, fmt(end + d)): a for (code, end), a in rr10.items()}


def detect_offset(rr10: dict) -> tuple[int, list[str]]:
    """Porównanie sum 6 h z telemetrii z WO6G (archiwum SYNOP z Etapu 1a)."""
    path = OUT / "obserwacje_synop_6h.csv.gz"
    lines = []
    if not path.exists():
        return 0, ["brak history/obserwacje_synop_6h.csv.gz – przyjęto czas UTC bez weryfikacji"]
    wo6g = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = num(r["obs_mm"])
            if v is not None:
                wo6g[(r["kod_stacji"], r["valid_time_utc"])] = v
    best = (float("inf"), 0)
    for off in (0, -1, -2):
        hourly = hourly_from_10min(rr10, off)
        errs = []
        for (code, t), obs in wo6g.items():
            end = datetime.strptime(t, "%Y-%m-%dT%H:%MZ")
            hs = [hourly.get((code, fmt(end - timedelta(hours=k)))) for k in range(6)]
            if all(h and h[1] == 6 for h in hs):
                errs.append(abs(sum(h[0] for h in hs) - obs))
        mae = sum(errs) / len(errs) if errs else float("inf")
        lines.append(f"przesunięcie {off:+d} h: MAE sum 6 h względem WO6G = {mae:.3f} mm (N = {len(errs)})")
        log(lines[-1])
        if mae < best[0]:
            best = (mae, off)
    return best[1], lines


# ------------------------------------------------------------------ 3. prognozy
def load_forecasts(stations: dict, end: date) -> dict:
    """model -> kod -> {czas: p_day1}; ponownie używa plików z Etapu 1a, brakujące pobiera."""
    RAW_FC.mkdir(parents=True, exist_ok=True)
    fc: dict = defaultdict(dict)
    for p in RAW_FC.glob("*.csv.gz"):
        model, code = p.name[:-7].split("_", 1)
        if code not in stations:
            continue
        with gzip.open(p, "rt", encoding="utf-8") as f:
            rd = csv.DictReader(f)
            col = f"p_day{LEAD}"
            fc[model][code] = {r["valid_time_utc"]: num(r.get(col)) for r in rd}
    log("prognozy z plików: " + ", ".join(f"{m} {len(fc[m])}" for m in ALL_MODELS if m in fc))
    hourly_vars = ["precipitation", "precipitation_previous_day1", "precipitation_previous_day2"]
    todo = [(m, c) for m in MODELS_NEW for c in sorted(stations) if c not in fc.get(m, {})]
    log(f"do pobrania: {len(todo)} zapytań (pauza {PAUSE_S} s)")
    ok_id: dict = {}
    for k, (mname, code) in enumerate(todo, 1):
        st = stations[code]
        for mid in ([ok_id[mname]] if mname in ok_id else MODELS_NEW[mname]):
            q = urllib.parse.urlencode({
                "latitude": st["lat"], "longitude": st["lon"], "hourly": ",".join(hourly_vars),
                "models": mid, "start_date": START.isoformat(), "end_date": end.isoformat(),
                "timezone": "GMT",
            })
            try:
                blob = get(f"{PREV}?{q}")
            except RuntimeError as e:
                log(f"  {mname}/{mid} {st['name']}: {e}")
                time.sleep(PAUSE_S)
                continue
            time.sleep(PAUSE_S)
            if not blob:
                continue
            hr = json.loads(blob)["hourly"]
            ok_id[mname] = mid
            rows = []
            for i, t in enumerate(hr["time"]):
                rows.append([t + "Z"] + [hr.get(v, [None] * len(hr["time"]))[i] for v in hourly_vars])
            with open(RAW_FC / f"{mname}_{code}.csv.gz", "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
                buf = io.StringIO()
                w = csv.writer(buf, lineterminator="\n")
                w.writerow(["valid_time_utc", "p_day0", "p_day1", "p_day2"])
                w.writerows(rows)
                gz.write(buf.getvalue().encode())
            fc[mname][code] = {r[0]: r[2] for r in rows}
            log(f"  [{k}/{len(todo)}] {mname} ({mid}) {st['name']}: {len(rows)} h")
            break
    return fc


# ------------------------------------------------------------------ 4. metryki
def cat_scores(pairs, thr):
    h = sum(1 for p, o in pairs if p >= thr and o >= thr)
    fa = sum(1 for p, o in pairs if p >= thr and o < thr)
    mi = sum(1 for p, o in pairs if p < thr and o >= thr)
    nan = float("nan")
    return (h / (h + mi) if h + mi else nan, fa / (h + fa) if h + fa else nan,
            h / (h + fa + mi) if h + fa + mi else nan, (h + fa) / (h + mi) if h + mi else nan, h + mi)


def f2(x):
    return "—" if x != x else f"{x:.2f}"


def quantile(vals, q):
    if not vals:
        return float("nan")
    s = sorted(vals)
    return s[min(len(s) - 1, int(q * (len(s) - 1)))]


# ------------------------------------------------------------------ main
def main() -> None:
    OUT.mkdir(exist_ok=True)
    stations = load_stations()
    rr10, rr1h, t2m, notes = fetch_telemetry(set(stations))
    if not rr10:
        raise SystemExit("brak danych 10-minutowych z datastore – sprawdź log (zawartość archiwum)")
    offset, off_lines = detect_offset(rr10)
    log(f"przyjęte przesunięcie telemetrii: {offset:+d} h")
    hourly = hourly_from_10min(rr10, offset)
    rr1h_utc = {(c, fmt(ts + timedelta(hours=offset))): v for (c, ts), v in rr1h.items() if 0 <= v <= 150}
    t2m_h = {(c, fmt(end + timedelta(hours=offset))): a[0] / a[1] for (c, end), a in t2m.items() if a[1]}
    del rr10, rr1h, t2m

    last = max(t for _, t in hourly)
    end = min(date.fromisoformat(last[:10]), datetime.now(timezone.utc).date() - timedelta(days=1))
    fc = load_forecasts(stations, end)
    models = [m for m in ALL_MODELS if fc.get(m)]

    header = ["kod_stacji", "stacja", "lotnisko", "odl_lotnisko_km", "valid_time_utc",
              *[f"{m}_mm" for m in models], "obs_mm", "obs_n10", "obs_max10_mmh", "rr1h_imgw_mm",
              "t2m_c", "ryzyko_snieg"]
    rows = []
    for (code, t), (s, n, mx) in sorted(hourly.items()):
        st = stations[code]
        obs = round(s, 2) if n == 6 else None
        tm = t2m_h.get((code, t))
        tm = round(tm, 1) if tm is not None else None
        rows.append([code, st["name"], " ".join(a for a, _ in st["airports"]),
                     min((d for _, d in st["airports"]), default=""), t,
                     *[fc.get(m, {}).get(code, {}).get(t) for m in models],
                     obs, n, round(mx * 6, 1), rr1h_utc.get((code, t)), tm,
                     1 if tm is not None and tm < 1.0 else 0])
    with gzip.open(OUT / "zbior_1h_lead24.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    log(f"zbiór godzinowy: {len(rows)} wierszy -> history/zbior_1h_lead24.csv.gz")
    write_report(stations, rows, header, models, offset, off_lines, notes, end)


def write_report(stations, rows, header, models, offset, off_lines, notes, end):
    ix = {h: i for i, h in enumerate(header)}
    L = ["# Etap 1b – zbiór godzinowy (natężenie opadu, wyprzedzenie 24 h): raport\n",
         f"Wygenerowano {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Okres {START} – {end}. "
         "Obserwacje: telemetria IMGW (datastore), natężenie godzinowe = suma 6 wartości 10-minutowych; "
         f"prognozy: Open-Meteo Previous Runs `previous_day{LEAD}` (wydane ok. 24–47 h wcześniej).\n",
         "## Strefa czasowa telemetrii\n", *[f"- {l}" for l in off_lines],
         f"\n**Przyjęto przesunięcie {offset:+d} h** (czas w zbiorze = UTC, koniec godziny).\n"]
    if notes:
        L.append("Braki archiwów: " + "; ".join(notes) + "\n")

    obs_ok = [r for r in rows if r[ix["obs_mm"]] is not None]
    wet = [r[ix["obs_mm"]] for r in obs_ok if r[ix["obs_mm"]] >= 0.1]
    L += ["## Obserwacje\n",
          f"- Stacje: {len(stations)} (z lotniskiem: {sum(1 for s in stations.values() if s['airports'])}).",
          f"- Godzin z kompletem 6 wartości 10-min: {len(obs_ok)} z {len(rows)} ({len(obs_ok) / max(len(rows), 1) * 100:.1f} %).",
          f"- Godzin z opadem ≥ 0,1 mm: {len(wet) / max(len(obs_ok), 1) * 100:.1f} %.",
          f"- Natężenie w godzinach z opadem [mm/h]: mediana {f2(quantile(wet, .5))}, p90 {f2(quantile(wet, .9))}, "
          f"p99 {f2(quantile(wet, .99))}, maks. {f2(max(wet) if wet else float('nan'))}.",
          f"- Szczyt 10-minutowy (przeliczony na mm/h): p99 {f2(quantile([r[ix['obs_max10_mmh']] for r in obs_ok if r[ix['obs_mm']] >= 0.1], .99))}, "
          f"maks. {f2(max((r[ix['obs_max10_mmh']] for r in obs_ok), default=float('nan')))}.",
          f"- Godzin oznaczonych jako ryzyko śniegu w deszczomierzu (T < 1 °C, z opadem): "
          f"{sum(1 for r in obs_ok if r[ix['ryzyko_snieg']] and r[ix['obs_mm']] >= 0.1)}.\n"]

    pairs_rr = [(r[ix["obs_mm"]], r[ix["rr1h_imgw_mm"]]) for r in obs_ok if r[ix["rr1h_imgw_mm"]] is not None]
    if pairs_rr:
        mae = sum(abs(a - b) for a, b in pairs_rr) / len(pairs_rr)
        L.append(f"Spójność: suma z 10 min vs opad godzinowy IMGW (B00606S): MAE {mae:.3f} mm, N = {len(pairs_rr)}.\n")

    if models:
        L.append("## Surowy NWP – opad godzinowy, wyprzedzenie 24 h\n")
        for label, subset in [("wszystkie stacje", obs_ok), ("stacje lotniskowe", [r for r in obs_ok if r[ix["lotnisko"]]])]:
            L.append(f"### {label}\n")
            L.append("| Model | N | Próg [mm/h] | POD | FAR | CSI | Bias częstości | MAE [mm/h] | Błąd średni [mm/h] |")
            L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
            for m in models:
                pr = [(r[ix[f"{m}_mm"]], r[ix["obs_mm"]]) for r in subset if r[ix[f"{m}_mm"]] is not None]
                if not pr:
                    continue
                mae = sum(abs(p - o) for p, o in pr) / len(pr)
                bias = sum(p - o for p, o in pr) / len(pr)
                for k, thr in enumerate(THRESHOLDS):
                    pod, far, csi, fb, n_ev = cat_scores(pr, thr)
                    first = k == 0
                    L.append(f"| {m if first else ''} | {len(pr) if first else ''} | {thr} (zdarzeń: {n_ev}) | "
                             f"{f2(pod)} | {f2(far)} | {f2(csi)} | {f2(fb)} | {f2(mae) if first else ''} | {f2(bias) if first else ''} |")
            L.append("")
        L.append("Uwaga: GFS i UKMO są dostępne tylko dla 12 stacji z Etapu 1a, ICON i ECMWF dla wszystkich.\n")

    L += ["## Stacje\n", "| Stacja | Kod | Lotnisko | Godzin z pomiarem | Udział godzin z opadem | p99 natężenia [mm/h] |",
          "|---|---|---|---:|---:|---:|"]
    by = defaultdict(list)
    for r in obs_ok:
        by[r[0]].append(r[ix["obs_mm"]])
    for code, st in sorted(stations.items(), key=lambda x: x[1]["name"]):
        v = by.get(code, [])
        w_ = [x for x in v if x >= 0.1]
        aps = ", ".join(f"{a} ({d} km)" for a, d in st["airports"]) or "—"
        L.append(f"| {st['name']} | {code} | {aps} | {len(v)} | {(len(w_) / len(v) * 100 if v else 0):.1f} % | {f2(quantile(w_, .99))} |")
    L += ["\n## Pliki\n",
          "- `history/zbior_1h_lead24.csv.gz` – stacja × godzina: prognozy modeli wydane ok. 24 h wcześniej, "
          "obserwowany opad godzinowy (`obs_mm` = natężenie w mm/h), liczba wartości 10-min (`obs_n10`), "
          "szczyt 10-min w mm/h, opad godzinowy wg IMGW, temperatura, flaga ryzyka śniegu, kolumna `lotnisko`.",
          "- `history/prognozy_previous_runs/` – surowe prognozy godzinowe (uzupełnione o nowe stacje).",
          "\nDane telemetryczne IMGW nie są weryfikowane przez IMGW – wartości > 30 mm / 10 min odrzucono. "
          "1 mm/h ≈ 2,78 l/(s·ha). Źródła: IMGW-PIB (dane publiczne), Open-Meteo (CC BY 4.0)."]
    (OUT / "raport_etap1b.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> history/raport_etap1b.md")


if __name__ == "__main__":
    sys.exit(main())
