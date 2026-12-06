"""Etap 1 WeatherAI: zbiór historyczny prognoza–obserwacja (opad 6-godzinny).

Kroki:
  1. Dobór stacji: dla każdego z 14 lotnisk najbliższa stacja SYNOP IMGW (z data/stacje_meteo.csv),
     o ile leży w promieniu MAX_KM.
  2. Obserwacje: archiwum IMGW terminowe/synop (2024–2025 pliki per stacja, 2026 pliki miesięczne),
     kolumna WO6G = suma opadu za 6 h kończące się w terminie 00/06/12/18 UTC.
  3. Prognozy: Open-Meteo Previous Runs API, precipitation_previous_day0..7 dla 4 modeli,
     w punkcie stacji SYNOP; godzinowe sumy agregowane do tych samych okien 6 h.
  4. Zbiór: history/zbior_6h.csv.gz (stacja × okno × wyprzedzenie → prognozy modeli + obserwacja)
     oraz raport history/raport_etap1.md z pierwszymi metrykami surowego NWP.

Tylko biblioteka standardowa. Uruchamiane przez .github/workflows/etap1.yml.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import math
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
UA = "WeatherAI-etap1/1.0 (projekt badawczy, dane otwarte IMGW-PIB i Open-Meteo)"
IMGW = "https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/terminowe/synop"
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"

START = date(2024, 1, 1)
MAX_KM = 40.0
LEADS = list(range(0, 8))  # previous_day0..7
MODELS = {  # nazwa w zbiorze -> identyfikatory do wypróbowania w API
    "icon": ["icon_seamless"],
    "ecmwf": ["ecmwf_ifs025", "ecmwf_ifs"],
    "gfs": ["gfs_seamless"],
    "ukmo": ["ukmo_seamless"],
}
THR = 0.1  # mm / 6 h: próg „pada”
PAUSE_S = 12  # odstęp między zapytaniami do Open-Meteo (limity: 600/min, 5000/h, 10 000/dobę)

# kolumny archiwum s_t (1-based wg s_t_nagłówek.csv): NSP, POST, ROK, MC, DZ, GG ... TEMP 30, WTEMP 31, WO6G 49, WWO6G 50, ROPT 51
C_CODE, C_NAME, C_Y, C_M, C_D, C_H = 0, 1, 2, 3, 4, 5
C_TEMP, C_WO6G, C_WWO6G, C_ROPT = 29, 48, 49, 50

AIRPORTS = [
    ("EPWA", "Warszawa Chopina", 52.163, 20.961), ("EPPO", "Poznań-Ławica", 52.417, 16.835),
    ("EPWR", "Wrocław-Strachowice", 51.1032, 16.8998), ("EPKK", "Kraków-Balice", 50.078, 19.797),
    ("EPKT", "Katowice-Pyrzowice", 50.478, 19.085), ("EPLL", "Łódź-Lublinek", 51.724, 19.401),
    ("EPRZ", "Rzeszów-Jasionka", 50.112, 22.025), ("EPSC", "Szczecin-Goleniów", 53.585, 14.902),
    ("EPGD", "Gdańsk im. L. Wałęsy", 54.379, 18.466), ("EPZG", "Zielona Góra-Babimost", 52.137, 15.779),
    ("EPBY", "Bydgoszcz", 53.0962, 17.9949), ("EPMO", "Warszawa-Modlin", 52.452, 20.642),
    ("EPRA", "Radom", 51.39, 21.211), ("EPLB", "Lublin", 51.239, 22.714),
]


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def get(url: str, tries: int = 4, timeout: int = 120) -> bytes | None:
    """Zwraca treść albo None dla 404; ponawia przy błędach sieci i limicie 429."""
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
            wait = 70 if e.code == 429 else 10 * (i + 1)
            log(f"  HTTP {e.code}, czekam {wait} s ({body[:120]})")
            time.sleep(wait)
        except Exception as e:  # noqa: BLE001
            log(f"  błąd sieci: {e}; ponawiam")
            time.sleep(10 * (i + 1))
    raise RuntimeError(f"nie udało się pobrać {url}")


def km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def num(s: str) -> float | None:
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------ 1. stacje
def pick_stations() -> dict[str, dict]:
    """kod 9-cyfrowy -> {name, lat, lon, airports:[(icao, km)]}; tylko stacje SYNOP (kod 35xxxxxxx)."""
    synop = []
    with open(ROOT / "data" / "stacje_meteo.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["kod_stacji"].startswith("35") and r["lat"] and r["lon"]:
                synop.append((r["kod_stacji"], r["nazwa_stacji"], float(r["lat"]), float(r["lon"])))
    chosen: dict[str, dict] = {}
    for icao, _name, lat, lon in AIRPORTS:
        code, sname, slat, slon = min(synop, key=lambda s: km(lat, lon, s[2], s[3]))
        d = km(lat, lon, slat, slon)
        if d > MAX_KM:
            log(f"{icao}: najbliższa stacja SYNOP {sname} {d:.1f} km – pomijam (> {MAX_KM} km)")
            continue
        st = chosen.setdefault(code, {"name": sname, "lat": slat, "lon": slon, "airports": []})
        st["airports"].append((icao, round(d, 1)))
        log(f"{icao}: stacja SYNOP {sname} ({code}), {d:.1f} km")
    return chosen


# ------------------------------------------------------------------ 2. obserwacje IMGW
def read_zip_rows(blob: bytes, codes: set[str]) -> list[list[str]]:
    rows = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if not name.lower().endswith(".csv"):
                continue
            text = z.read(name).decode("cp1250", errors="replace")
            for r in csv.reader(io.StringIO(text)):
                if len(r) > C_ROPT and r[C_CODE].strip() in codes:
                    rows.append(r)
    return rows


def fetch_observations(stations: dict[str, dict]) -> dict[tuple[str, str], dict]:
    codes = set(stations)
    rows: list[list[str]] = []
    this_year = datetime.now(timezone.utc).year
    for y in range(START.year, this_year + 1):
        got_any = False
        for code in sorted(codes):  # pliki roczne per stacja
            blob = get(f"{IMGW}/{y}/{y}_{code[-3:]}_s.zip")
            if blob:
                got_any = True
                rows += read_zip_rows(blob, codes)
        if not got_any:  # rok bieżący: pliki miesięczne ze wszystkimi stacjami
            for m in range(1, 13):
                blob = get(f"{IMGW}/{y}/{y}_{m:02d}_s.zip")
                if blob:
                    rows += read_zip_rows(blob, codes)
        log(f"archiwum {y}: łącznie {len(rows)} wierszy terminowych")
    obs: dict[tuple[str, str], dict] = {}
    for r in rows:
        h = int(r[C_H])
        if h % 6:
            continue
        t = f"{int(r[C_Y]):04d}-{int(r[C_M]):02d}-{int(r[C_D]):02d}T{h:02d}:00Z"
        status = r[C_WWO6G].strip()
        val = num(r[C_WO6G])
        if status == "9":
            val = 0.0  # brak zjawiska = brak opadu
        elif status == "8":
            val = None  # brak pomiaru
        obs[(r[C_CODE].strip(), t)] = {"obs_mm": val, "status": status,
                                       "ropt": r[C_ROPT].strip(), "temp": num(r[C_TEMP])}
    return obs


# ------------------------------------------------------------------ 3. prognozy Previous Runs
def fetch_forecasts(stations: dict[str, dict], end: date) -> dict[str, dict]:
    """model -> kod -> {time: [p_day0..p_day7]} (godzinowe); zapisuje też surowe pliki."""
    RAW_FC.mkdir(parents=True, exist_ok=True)
    hourly_vars = ["precipitation"] + [f"precipitation_previous_day{k}" for k in LEADS if k > 0]
    out: dict[str, dict] = {}
    for mname, ids in MODELS.items():
        ok_id = None
        for code, st in sorted(stations.items()):
            for mid in ([ok_id] if ok_id else ids):
                q = urllib.parse.urlencode({
                    "latitude": st["lat"], "longitude": st["lon"], "hourly": ",".join(hourly_vars),
                    "models": mid, "start_date": START.isoformat(), "end_date": end.isoformat(),
                    "timezone": "GMT",
                })
                try:
                    blob = get(f"{PREV}?{q}")
                except RuntimeError as e:
                    log(f"{mname}/{mid} {code}: {e}")
                    time.sleep(PAUSE_S)
                    continue
                time.sleep(PAUSE_S)
                if not blob:
                    continue
                hr = json.loads(blob)["hourly"]
                ok_id = mid
                series = {t + "Z": [hr.get(v, [None] * len(hr["time"]))[i] for v in hourly_vars]
                          for i, t in enumerate(hr["time"])}
                out.setdefault(mname, {})[code] = series
                path = RAW_FC / f"{mname}_{code}.csv.gz"
                with open(path, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as gz:
                    buf = io.StringIO()
                    w = csv.writer(buf, lineterminator="\n")
                    w.writerow(["valid_time_utc"] + [f"p_day{k}" for k in LEADS])
                    w.writerows([t, *v] for t, v in series.items())
                    gz.write(buf.getvalue().encode())
                n_ok = sum(1 for v in series.values() if v[1] is not None)
                log(f"{mname} ({mid}) {st['name']}: {len(series)} h, {n_ok} z prognozą day1")
                break
        if mname not in out:
            log(f"{mname}: brak danych z żadnego identyfikatora modelu {ids}")
    return out


def to_6h(series: dict[str, list]) -> dict[str, list]:
    """Okno 6 h kończące się w T = suma godzin T-5h..T (Open-Meteo: wartość = suma za poprzednią godzinę)."""
    res = {}
    for t in series:
        dt = datetime.strptime(t, "%Y-%m-%dT%H:%MZ")
        if dt.hour % 6:
            continue
        hours = [(dt - timedelta(hours=k)).strftime("%Y-%m-%dT%H:%MZ") for k in range(6)]
        if not all(h in series for h in hours):
            continue
        sums = []
        for li in range(len(LEADS)):
            vals = [series[h][li] for h in hours]
            sums.append(None if any(v is None for v in vals) else round(sum(vals), 2))
        res[t] = sums
    return res


# ------------------------------------------------------------------ 4. zbiór i raport
def scores(pairs: list[tuple[float, float]]) -> dict:
    hits = sum(1 for p, o in pairs if p >= THR and o >= THR)
    fa = sum(1 for p, o in pairs if p >= THR and o < THR)
    miss = sum(1 for p, o in pairs if p < THR and o >= THR)
    n = len(pairs)
    err = [p - o for p, o in pairs]
    return {
        "n": n,
        "pod": hits / (hits + miss) if hits + miss else float("nan"),
        "far": fa / (hits + fa) if hits + fa else float("nan"),
        "csi": hits / (hits + fa + miss) if hits + fa + miss else float("nan"),
        "fbias": (hits + fa) / (hits + miss) if hits + miss else float("nan"),
        "mae": sum(abs(e) for e in err) / n if n else float("nan"),
        "rmse": math.sqrt(sum(e * e for e in err) / n) if n else float("nan"),
        "bias": sum(err) / n if n else float("nan"),
    }


def season(t: str) -> str:
    return {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM",
            6: "JJA", 7: "JJA", 8: "JJA"}.get(int(t[5:7]), "SON")


def f3(x: float) -> str:
    return "—" if x != x else f"{x:.2f}"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    stations = pick_stations()
    if not stations:
        raise SystemExit("brak stacji SYNOP w promieniu – sprawdź data/stacje_meteo.csv")

    obs = fetch_observations(stations)
    if not obs:
        raise SystemExit("nie wczytano żadnych obserwacji z archiwum IMGW")
    last_obs = max(t for _, t in obs)[:10]
    end = min(date.fromisoformat(last_obs), datetime.now(timezone.utc).date() - timedelta(days=1))
    log(f"obserwacje: {len(obs)} terminów, ostatni {last_obs}; prognozy do {end}")

    with gzip.open(OUT / "obserwacje_synop_6h.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kod_stacji", "valid_time_utc", "obs_mm", "status_wwo6g", "ropt", "temp_c"])
        for (code, t), o in sorted(obs.items()):
            w.writerow([code, t, o["obs_mm"], o["status"], o["ropt"], o["temp"]])

    fc_hourly = fetch_forecasts(stations, end)
    fc6 = {m: {c: to_6h(s) for c, s in by.items()} for m, by in fc_hourly.items()}
    models = [m for m in MODELS if m in fc6]

    # zbiór: jeden wiersz = stacja × okno × wyprzedzenie
    rows = []
    for code, st in sorted(stations.items()):
        times = sorted({t for c, t in obs if c == code})
        for t in times:
            o = obs[(code, t)]["obs_mm"]
            for li, lead in enumerate(LEADS):
                preds = [fc6[m].get(code, {}).get(t, [None] * len(LEADS))[li] for m in models]
                if o is None and all(p is None for p in preds):
                    continue
                rows.append([code, st["name"], " ".join(a for a, _ in st["airports"]), t, lead, *preds, o])
    header = ["kod_stacji", "stacja", "lotniska", "valid_time_utc", "lead_day", *[f"{m}_mm" for m in models], "obs_mm"]
    with gzip.open(OUT / "zbior_6h.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    log(f"zbiór: {len(rows)} wierszy -> history/zbior_6h.csv.gz")

    write_report(stations, obs, rows, models, end)


def write_report(stations, obs, rows, models, end) -> None:
    L = []
    L.append("# Etap 1 – zbiór historyczny: raport\n")
    L.append(f"Wygenerowano {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Okres {START} – {end}. "
             f"Cel: suma opadu za 6 h (WO6G z archiwum SYNOP IMGW), próg „pada” = {THR} mm / 6 h.\n")
    L.append("## Stacje\n")
    L.append("| Stacja SYNOP | Kod | Lotniska (odległość) | Terminy z pomiarem | Braki | Udział okien z opadem |")
    L.append("|---|---|---|---:|---:|---:|")
    for code, st in sorted(stations.items(), key=lambda x: x[1]["airports"][0][1]):
        vals = [o["obs_mm"] for (c, _), o in obs.items() if c == code]
        ok = [v for v in vals if v is not None]
        wet = sum(1 for v in ok if v >= THR)
        aps = ", ".join(f"{a} ({d} km)" for a, d in st["airports"])
        L.append(f"| {st['name']} | {code} | {aps} | {len(ok)} | {len(vals) - len(ok)} | "
                 f"{(wet / len(ok) * 100 if ok else 0):.1f} % |")
    by_h = defaultdict(lambda: [0, 0])
    for (_, t), o in obs.items():
        by_h[t[11:13]][0] += 1
        by_h[t[11:13]][1] += o["obs_mm"] is not None
    L.append("\nDostępność WO6G wg terminu (UTC): " +
             ", ".join(f"{h}: {ok}/{n}" for h, (n, ok) in sorted(by_h.items())) + "\n")

    if not models:
        L.append("**Brak prognoz z Open-Meteo – metryki pominięte.**\n")
    else:
        mi = {m: 5 + k for k, m in enumerate(models)}
        oi = 5 + len(models)
        L.append("## Surowy NWP – wszystkie stacje, wszystkie sezony\n")
        L.append("Pary prognoza–obserwacja, w których są wartości wszystkich modeli (porównanie na tych samych oknach). "
                 "lead_day k = prognoza wydana ok. k dób przed oknem (Previous Runs `previous_day{k}`; 0 = najświeższy przebieg).\n")
        L.append("| Model | Lead [doby] | N | POD | FAR | CSI | Bias częstości | MAE [mm] | RMSE [mm] | Błąd średni [mm] |")
        L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        common = [r for r in rows if r[oi] is not None and all(r[mi[m]] is not None for m in models)]
        for m in models:
            for lead in LEADS:
                s = scores([(r[mi[m]], r[oi]) for r in common if r[4] == lead])
                if s["n"]:
                    L.append(f"| {m} | {lead} | {s['n']} | {f3(s['pod'])} | {f3(s['far'])} | {f3(s['csi'])} | "
                             f"{f3(s['fbias'])} | {f3(s['mae'])} | {f3(s['rmse'])} | {f3(s['bias'])} |")
        L.append("\n## CSI wg sezonu (lead 1 doba)\n")
        L.append("| Model | DJF | MAM | JJA | SON |")
        L.append("|---|---:|---:|---:|---:|")
        for m in models:
            cells = []
            for sz in ["DJF", "MAM", "JJA", "SON"]:
                s = scores([(r[mi[m]], r[oi]) for r in common if r[4] == 1 and season(r[3]) == sz])
                cells.append(f3(s["csi"]) if s["n"] else "—")
            L.append(f"| {m} | " + " | ".join(cells) + " |")
        L.append("\n## CSI wg stacji (lead 1 doba)\n")
        L.append("| Stacja | " + " | ".join(models) + " |")
        L.append("|---|" + "---:|" * len(models))
        for code, st in sorted(stations.items()):
            cells = [f3(scores([(r[mi[m]], r[oi]) for r in common if r[0] == code and r[4] == 1])["csi"]) for m in models]
            L.append(f"| {st['name']} | " + " | ".join(cells) + " |")
    L.append("\n## Pliki\n")
    L.append("- `history/zbior_6h.csv.gz` – zbiór: stacja × okno 6 h × lead → prognozy modeli + obserwacja.")
    L.append("- `history/obserwacje_synop_6h.csv.gz` – wszystkie terminy z archiwum (z kodem statusu, rodzajem opadu ROPT i temperaturą).")
    L.append("- `history/prognozy_previous_runs/` – surowe prognozy godzinowe (model × stacja), do późniejszych celów godzinowych.")
    L.append("\nMetryki: POD – odsetek wykrytych okien z opadem, FAR – odsetek fałszywych alarmów, CSI – wskaźnik trafień "
             "(1 = idealnie), bias częstości > 1 – model prognozuje opad za często. Źródła: IMGW-PIB (dane publiczne), "
             "Open-Meteo (CC BY 4.0).")
    (OUT / "raport_etap1.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> history/raport_etap1.md")


if __name__ == "__main__":
    main()
