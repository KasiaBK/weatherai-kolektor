"""Etap 1c WeatherAI: kontrola jakości zbioru godzinowego i porównanie z atlasem PMAXTP.

Wejście (z Etapów 1a i 1b): history/zbior_1h_lead24.csv.gz, history/obserwacje_synop_6h.csv.gz,
data/stacje_meteo.csv. Dodatkowo API atlasu PMAXTP IMGW-PIB (kwantyle opadów maksymalnych w punkcie).

Kontrole:
  1. kompletność (stacja, miesiąc) i stacje z krótkim szeregiem,
  2. wartości nieprawdopodobne (limity fizyczne),
  3. „zamrożone” czujniki – ta sama niezerowa wartość godzinowa przez >= 6 h,
  4. izolowane skoki – silny opad przy suchych sąsiadach i suchych prognozach,
  5. godziny „śnieżne” (T < 1 °C) – porównanie sum 6 h z SYNOP (WO6G),
  6. zgodność sum 6 h telemetrii z SYNOP dla stacji z archiwum Etapu 1a,
  7. maksima roczne 10 / 60 / 360 min a kwantyle PMAXTP (AMP) – odsetek przekroczeń.

Wyjście: history/raport_etap1c.md, history/stacje_do_modeli.csv, history/qc_flagi.csv.gz,
history/pmaxtp_progi.csv, history/pmaxtp_porownanie.csv.
Tylko biblioteka standardowa. Uruchamiane przez .github/workflows/etap1c.yml.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HIST = ROOT / "history"
UA = "WeatherAI-etap1c/1.0 (projekt badawczy, dane IMGW-PIB)"
PMAXTP = "https://powietrze.imgw.pl/tpmax-api/point/{m}/KS/{lat:.4f}/{lon:.4f}"

DURATIONS = {"10": "max10_mm", "60": "h1_mm", "360": "h6_mm"}  # czas trwania [min] -> kolumna maksimum
PROBS = ["50", "20", "10", "5", "2", "1"]  # prawdopodobieństwa przewyższenia [%] zapisywane do progów
MIN_COVERAGE = 0.80  # stacja do modeli: >= 80% godzin z kompletem pomiarów
MAX_HOURLY = 120.0  # mm/h – powyżej: wartość nieprawdopodobna dla Polski
STUCK_RUN = 6  # godzin tej samej wartości
STUCK_MIN = 0.5  # mm/h – niżej to zwykle mżawka na granicy rozdzielczości deszczomierza (0,1 mm), nie awaria
SPIKE_MM = 10.0  # mm/h – próg silnej godziny do testu izolacji
NEIGH_KM = 60.0
SNOW_T = 1.0


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def num(s):
    if s is None or s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def km(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def get_json(url: str, tries: int = 4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(5 * (i + 1))
        except Exception:  # noqa: BLE001
            time.sleep(5 * (i + 1))
    return None


def f2(x):
    return "—" if x is None or x != x else f"{x:.2f}"


def pct(a, b):
    return "—" if not b else f"{a / b * 100:.1f} %"


# ------------------------------------------------------------------ dane
def load():
    coords = {}
    with open(ROOT / "data" / "stacje_meteo.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["lat"] and r["lon"]:
                coords[r["kod_stacji"]] = (float(r["lat"]), float(r["lon"]))
    by_st: dict[str, dict] = defaultdict(dict)  # kod -> czas -> wiersz
    names, airports = {}, {}
    models = []
    with gzip.open(HIST / "zbior_1h_lead24.csv.gz", "rt", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        models = [c[:-3] for c in rd.fieldnames if c.endswith("_mm") and c not in ("obs_mm", "rr1h_imgw_mm")]
        for r in rd:
            code = r["kod_stacji"]
            names[code] = r["stacja"]
            airports[code] = r["lotnisko"]
            by_st[code][r["valid_time_utc"]] = {
                "obs": num(r["obs_mm"]), "n10": int(r["obs_n10"] or 0), "max10": num(r["obs_max10_mmh"]),
                "t": num(r["t2m_c"]), "fc": [num(r.get(f"{m}_mm")) for m in models],
            }
    log(f"zbiór godzinowy: {len(by_st)} stacji, {sum(len(v) for v in by_st.values())} godzin, modele {models}")
    synop = {}
    p = HIST / "obserwacje_synop_6h.csv.gz"
    if p.exists():
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                synop[(r["kod_stacji"], r["valid_time_utc"])] = (num(r["obs_mm"]), r["ropt"], num(r["temp_c"]))
    return coords, by_st, names, airports, models, synop


T0 = datetime(2024, 1, 1, 1)


def ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%MZ")


def key(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%MZ")


# ------------------------------------------------------------------ kontrole
def main() -> None:
    coords, by_st, names, airports, models, synop = load()
    last = max(max(v) for v in by_st.values() if v)
    n_hours = int((ts(last) - T0).total_seconds() // 3600) + 1
    flags: list[list] = []  # kod, czas, typ, wartość, opis

    # 1. kompletność
    cover = {}
    month_cov: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for code, hours in by_st.items():
        ok = sum(1 for h in hours.values() if h["obs"] is not None)
        cover[code] = ok / n_hours
        for t, h in hours.items():
            mc = month_cov[code][t[:7]]
            mc[1] += 1
            mc[0] += h["obs"] is not None
    log("kompletność policzona")

    # 2. wartości nieprawdopodobne, 3. zamrożone czujniki
    for code, hours in by_st.items():
        run_val, run_start, run_len = None, None, 0
        for t in sorted(hours):
            o = hours[t]["obs"]
            if o is not None and o > MAX_HOURLY:
                flags.append([code, t, "nieprawdopodobna", o, f"> {MAX_HOURLY} mm/h"])
            if o is not None and o >= STUCK_MIN and o == run_val:
                run_len += 1
            else:
                if run_len >= STUCK_RUN:
                    flags.append([code, run_start, "zamrożony_czujnik", run_val, f"{run_len} h tej samej wartości"])
                run_val, run_start, run_len = (o, t, 1) if o and o >= STUCK_MIN else (None, None, 0)
        if run_len >= STUCK_RUN:
            flags.append([code, run_start, "zamrożony_czujnik", run_val, f"{run_len} h tej samej wartości"])

    # 4. izolowane skoki
    neigh = {}
    for c in by_st:
        if c not in coords:
            continue
        d = sorted(((km(*coords[c], *coords[o]), o) for o in by_st if o != c and o in coords))
        neigh[c] = [o for dist, o in d if dist <= NEIGH_KM][:4]
    n_spikes_checked = 0
    for code, hours in by_st.items():
        for t, h in hours.items():
            o = h["obs"]
            if o is None or o < SPIKE_MM:
                continue
            n_spikes_checked += 1
            dt = ts(t)
            window = [key(dt + timedelta(hours=k)) for k in (-1, 0, 1)]
            nb = [by_st[n].get(w, {}).get("obs") for n in neigh.get(code, []) for w in window]
            nb = [x for x in nb if x is not None]
            fc = [x for x in h["fc"] if x is not None]
            if len(nb) >= 3 and max(nb) < 0.1 and (not fc or max(fc) < 0.1):
                flags.append([code, t, "izolowany_skok", o, "sąsiedzi ±1 h suche i prognozy suche"])
    log(f"skoki: sprawdzono {n_spikes_checked} godzin >= {SPIKE_MM} mm")

    # 5–6. porównanie z SYNOP (sumy 6 h) i godziny śnieżne
    syn_pairs = defaultdict(list)  # kod -> [(telemetria, synop, zimno)]
    for (code, t), (wo, ropt, temp) in synop.items():
        if wo is None or code not in by_st:
            continue
        end = ts(t)
        hs = [by_st[code].get(key(end - timedelta(hours=k))) for k in range(6)]
        if not all(h and h["obs"] is not None for h in hs):
            continue
        tele = sum(h["obs"] for h in hs)
        cold = any(h["t"] is not None and h["t"] < SNOW_T for h in hs)
        syn_pairs[code].append((tele, wo, cold))
        if cold and abs(tele - wo) >= max(1.0, 0.5 * max(tele, wo)):
            flags.append([code, t, "śnieg_rozbieżność_6h", round(tele - wo, 2),
                          f"telemetria {tele:.1f} mm vs SYNOP {wo:.1f} mm, ROPT={ropt}"])
    snow_hours = sum(1 for hours in by_st.values() for h in hours.values()
                     if h["obs"] and h["obs"] >= 0.1 and h["t"] is not None and h["t"] < SNOW_T)

    # 7. maksima roczne i PMAXTP
    annual: dict[tuple[str, str], dict[str, float]] = {}
    for code, hours in by_st.items():
        years = defaultdict(lambda: {"max10_mm": 0.0, "h1_mm": 0.0, "h6_mm": 0.0, "n": 0})
        keys_sorted = sorted(hours)
        for i, t in enumerate(keys_sorted):
            h = hours[t]
            if h["obs"] is None:
                continue
            y = years[t[:4]]
            y["n"] += 1
            y["h1_mm"] = max(y["h1_mm"], h["obs"])
            if h["max10"] is not None:
                y["max10_mm"] = max(y["max10_mm"], h["max10"] / 6)
            dt = ts(t)
            six = [hours.get(key(dt - timedelta(hours=k)), {}).get("obs") for k in range(6)]
            if all(x is not None for x in six):
                y["h6_mm"] = max(y["h6_mm"], sum(six))
        for yr, v in years.items():
            annual[(code, yr)] = v
    log("maksima roczne policzone; pobieram PMAXTP")

    pm = {}
    with open(HIST / "pmaxtp_progi.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kod_stacji", "stacja", "metoda", "czas_trwania_min", "p_proc", "opad_mm", "natezenie_mm_h",
                    "natezenie_dm3_s_ha", "gorna_granica_mm"])
        for code in sorted(by_st):
            if code not in coords:
                continue
            for meth in ("A", "P"):
                js = get_json(PMAXTP.format(m=meth, lat=coords[code][0], lon=coords[code][1]))
                time.sleep(1)
                if not js:
                    log(f"PMAXTP {meth} {names[code]}: brak odpowiedzi")
                    continue
                d = js.get("data", js)
                pm[(code, meth)] = d
                for dur in ["10", "15", "30", "60", "120", "360", "720", "1440"]:
                    for p in PROBS:
                        v = (d.get("ks", {}).get(dur) or {}).get(p)
                        if v is None:
                            continue
                        mmh = v * 60 / int(dur)
                        w.writerow([code, names[code], "AMP" if meth == "A" else "POT", dur, p, v,
                                    round(mmh, 2), round(mmh * 2.7778, 1), (d.get("sg", {}).get(dur) or {}).get(p)])
    log(f"PMAXTP: {len(pm)} odpowiedzi")

    comp_rows = []
    exceed = defaultdict(lambda: [0, 0])  # (czas, p) -> [przekroczenia, lata]
    for (code, yr), v in sorted(annual.items()):
        full = v["n"] >= 0.8 * (24 * (366 if yr == "2024" else 365))
        d = pm.get((code, "A"))
        if not d or not full:
            continue
        for dur, col in DURATIONS.items():
            q = d.get("ks", {}).get(dur) or {}
            row = [code, names[code], yr, dur, round(v[col], 2)] + [q.get(p) for p in ("50", "20", "10")]
            comp_rows.append(row)
            for p in ("50", "20", "10"):
                if q.get(p) is not None:
                    exceed[(dur, p)][1] += 1
                    exceed[(dur, p)][0] += v[col] > q[p]
    with open(HIST / "pmaxtp_porownanie.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kod_stacji", "stacja", "rok", "czas_trwania_min", "maks_roczne_mm", "pmaxtp_amp_p50_mm",
                    "pmaxtp_amp_p20_mm", "pmaxtp_amp_p10_mm"])
        w.writerows(comp_rows)

    # flagi i lista stacji
    with gzip.open(HIST / "qc_flagi.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kod_stacji", "valid_time_utc", "typ", "wartosc", "opis"])
        w.writerows(sorted(flags))
    flag_cnt = defaultdict(lambda: defaultdict(int))
    for fl in flags:
        flag_cnt[fl[0]][fl[2]] += 1
    station_rows = []
    for code in sorted(by_st, key=lambda c: names[c]):
        reasons = []
        if cover[code] < MIN_COVERAGE:
            reasons.append(f"kompletność {cover[code] * 100:.0f} % < {MIN_COVERAGE * 100:.0f} %")
        if flag_cnt[code]["zamrożony_czujnik"] >= 3:
            reasons.append("wielokrotnie zamrożony czujnik")
        decision = "wykluczyć" if reasons else "do modeli"
        station_rows.append([code, names[code], airports[code], f"{cover[code] * 100:.1f}",
                             sum(flag_cnt[code].values()), decision, "; ".join(reasons)])
    with open(HIST / "stacje_do_modeli.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kod_stacji", "stacja", "lotnisko", "kompletnosc_proc", "liczba_flag", "decyzja", "powod"])
        w.writerows(station_rows)

    # raport
    L = ["# Etap 1c – kontrola jakości i porównanie z PMAXTP: raport\n",
         f"Wygenerowano {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Zbiór: `history/zbior_1h_lead24.csv.gz`, "
         f"{len(by_st)} stacji, okres do {last} (UTC), {n_hours} godzin na stację.\n",
         "## Decyzja o stacjach\n",
         f"- Do modeli: **{sum(1 for r in station_rows if r[5] == 'do modeli')}** stacji; wykluczone: "
         f"**{sum(1 for r in station_rows if r[5] == 'wykluczyć')}**.",
         f"- Kryteria wykluczenia: kompletność < {MIN_COVERAGE * 100:.0f} % lub co najmniej 3 epizody zamrożonego czujnika. "
         "Izolowane skoki nie wykluczają stacji: to często prawdziwe lokalne burze, których modele nie przewidziały; "
         "są do przeglądu ręcznego.",
         f"- Stacje bez żadnej godziny w zbiorze (brak czujnika opadu) nie występują w tabeli.\n",
         "| Stacja | Lotnisko | Kompletność | Flagi | Decyzja | Powód |", "|---|---|---:|---:|---|---|"]
    for r in station_rows:
        if r[5] == "wykluczyć" or r[4]:
            L.append(f"| {r[1]} | {r[2] or '—'} | {r[3]} % | {r[4]} | {r[5]} | {r[6] or '—'} |")
    L.append("\nW tabeli tylko stacje wykluczone lub z co najmniej jedną flagą; pełna lista w `history/stacje_do_modeli.csv`.\n")

    tcount = defaultdict(int)
    for fl in flags:
        tcount[fl[2]] += 1
    L += ["## Flagi godzinowe\n", "| Typ | Liczba | Kryterium |", "|---|---:|---|",
          f"| nieprawdopodobna | {tcount['nieprawdopodobna']} | opad > {MAX_HOURLY} mm/h |",
          f"| zamrożony czujnik | {tcount['zamrożony_czujnik']} | ta sama wartość ≥ {STUCK_MIN} mm/h przez ≥ {STUCK_RUN} h |",
          f"| izolowany skok (do przeglądu) | {tcount['izolowany_skok']} | ≥ {SPIKE_MM} mm/h, sąsiedzi SYNOP w {NEIGH_KM:.0f} km (±1 h) i wszystkie prognozy < 0,1 mm |",
          f"| śnieg – rozbieżność 6 h | {tcount['śnieg_rozbieżność_6h']} | okno 6 h z T < {SNOW_T} °C, telemetria i SYNOP różnią się o ≥ 1 mm i ≥ 50 % |",
          f"\nGodzin z opadem przy T < {SNOW_T} °C łącznie: {snow_hours}. Pełna lista flag: `history/qc_flagi.csv.gz`.\n"]

    L += ["## Zgodność telemetrii z SYNOP (sumy 6 h)\n",
          "Uwaga: bardzo wysoka zgodność oznacza, że WO6G w archiwum SYNOP pochodzi z tego samego deszczomierza co "
          "telemetria. Porównanie potwierdza poprawność agregacji i strefy czasowej, ale nie jest niezależną kontrolą "
          "pomiaru, w tym opadu śniegu przy T < 1 °C.\n",
          "| Stacja | Okna 6 h | MAE [mm] | Błąd średni [mm] | Korelacja | MAE przy T < 1 °C [mm] |",
          "|---|---:|---:|---:|---:|---:|"]
    for code, pr in sorted(syn_pairs.items(), key=lambda x: names[x[0]]):
        n = len(pr)
        mae = sum(abs(a - b) for a, b, _ in pr) / n
        bias = sum(a - b for a, b, _ in pr) / n
        ma, mb = sum(a for a, _, _ in pr) / n, sum(b for _, b, _ in pr) / n
        cov = sum((a - ma) * (b - mb) for a, b, _ in pr)
        va = math.sqrt(sum((a - ma) ** 2 for a, _, _ in pr))
        vb = math.sqrt(sum((b - mb) ** 2 for _, b, _ in pr))
        corr = cov / (va * vb) if va and vb else float("nan")
        cold = [(a, b) for a, b, c in pr if c]
        mae_c = sum(abs(a - b) for a, b in cold) / len(cold) if cold else float("nan")
        L.append(f"| {names[code]} | {n} | {f2(mae)} | {f2(bias)} | {f2(corr)} | {f2(mae_c)} |")

    L += ["\n## Maksima roczne a PMAXTP (metoda AMP)\n",
          "Odsetek lat-stacji, w których maksimum roczne z telemetrii przekroczyło kwantyl PMAXTP. "
          "Przy zgodności atlasu z danymi oczekujemy wartości bliskich prawdopodobieństwu przewyższenia "
          "(p = 50 % → ok. połowa lat). Uwaga: maksimum 60 min liczone z godzin zegarowych, a 360 min z sum "
          "6 kolejnych godzin, więc zaniżają maksima z okna ruchomego.\n",
          "| Czas trwania | p = 50 % | p = 20 % | p = 10 % | Liczba lat-stacji |", "|---|---:|---:|---:|---:|"]
    for dur in DURATIONS:
        e = [exceed[(dur, p)] for p in ("50", "20", "10")]
        L.append(f"| {dur} min | {pct(*e[0])} | {pct(*e[1])} | {pct(*e[2])} | {e[0][1]} |")
    L += ["\nLata niepełne (< 80 % godzin) pominięto. Szczegóły: `history/pmaxtp_porownanie.csv`; progi deszczu "
          "miarodajnego dla każdej stacji (AMP i POT, 10–1440 min, p = 50–1 %): `history/pmaxtp_progi.csv`.\n",
          "## Kompletność miesięczna\n",
          "Miesiące z kompletnością < 80 % (stacja: miesiące):\n"]
    for code in sorted(month_cov, key=lambda c: names[c]):
        bad = [m for m, (ok, n) in sorted(month_cov[code].items()) if n >= 24 * 20 and ok / n < 0.8]
        if bad:
            L.append(f"- {names[code]}: {', '.join(bad)}")
    L += ["\nŹródła: IMGW-PIB (dane publiczne); PMAXTP – „Dane Instytutu Meteorologii i Gospodarki Wodnej – "
          "Państwowego Instytutu Badawczego pochodzące ze strony https://klimat.imgw.pl/opady-maksymalne zostały "
          "przetworzone”."]
    (HIST / "raport_etap1c.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> history/raport_etap1c.md")


if __name__ == "__main__":
    main()
