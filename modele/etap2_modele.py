"""Etap 2 WeatherAI: linie bazowe, SARIMAX i XGBoost dla godzinowego natężenia opadu (wyprzedzenie 24 h).

Dane: history/zbior_1h_lead24.csv.gz (Etap 1b), history/stacje_do_modeli.csv i history/pmaxtp_progi.csv (Etap 1c),
data/stacje_meteo.csv (współrzędne). Prognozy NWP w zbiorze to `previous_day1` z Open-Meteo, wydane ok. 24–47 h wcześniej.

Podział chronologiczny (UTC): trening 2024-01 – 2025-06, walidacja 2025-07 – 2025-12, test 2026-01 – 2026-10.
Walidacja służy tylko do wczesnego zatrzymania XGBoost i doboru progów decyzyjnych; test jest liczony raz.

Modele:
  * surowy NWP (ICON, ECMWF),
  * persystencja 24 h (opad sprzed 24 h),
  * klimatologia (stacja × miesiąc × godzina z okresu treningowego),
  * SARIMAX(1,0,1) per stacja na log(1 + opad), egzogeniczne: ICON, ECMWF, sin/cos pory dnia; prognoza na 24 h
    naprzód = część regresyjna + składnik ARMA przeniesiony o 24 kroki,
  * XGBoost: klasyfikatory P(opad ≥ 0,1 / 1 / 5 mm/h) i regresja kwantylowa (mediana, p90), jeden model dla
    wszystkich stacji.

Wyniki: wyniki/raport_etap2.md, wyniki/metryki_etap2.csv, wyniki/xgb_waznosc_cech.csv,
wyniki/predykcje_test.csv.gz.
"""
from __future__ import annotations

import os
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
HIST = ROOT / "history"
OUT = ROOT / "wyniki"
THRESHOLDS = [0.1, 1.0, 5.0]
TRAIN_END = pd.Timestamp("2025-07-01")
VAL_END = pd.Timestamp("2026-01-01")
N_BOOT = 300
RNG = np.random.default_rng(42)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------------ dane i cechy
def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    st = pd.read_csv(HIST / "stacje_do_modeli.csv", dtype={"kod_stacji": str})
    keep = set(st.loc[st["decyzja"] == "do modeli", "kod_stacji"])
    meta = pd.read_csv(ROOT / "data" / "stacje_meteo.csv", dtype={"kod_stacji": str})
    meta = meta.drop_duplicates("kod_stacji").set_index("kod_stacji")

    df = pd.read_csv(HIST / "zbior_1h_lead24.csv.gz", dtype={"kod_stacji": str, "lotnisko": str})
    df = df[df["kod_stacji"].isin(keep)].copy()
    lim = int(os.environ.get("WEATHERAI_MAX_STACJI", "0"))  # tylko do testów
    if lim:
        df = df[df["kod_stacji"].isin(sorted(df["kod_stacji"].unique())[:lim])]
    df["t"] = pd.to_datetime(df["valid_time_utc"].str.replace("Z", ""), format="%Y-%m-%dT%H:%M")
    df = df.sort_values(["kod_stacji", "t"]).reset_index(drop=True)
    df["lotnisko"] = df["lotnisko"].fillna("")
    for c in ("lat", "lon", "wysokosc_npm"):
        df[c] = df["kod_stacji"].map(meta[c]).astype(float)
    log(f"dane: {len(df)} godzin, {df['kod_stacji'].nunique()} stacji")

    # cechy: wyłącznie to, co jest znane w chwili wydania prognozy
    g = df.groupby("kod_stacji", sort=False)
    nwp = [c for c in ("icon_mm", "ecmwf_mm", "gfs_mm", "ukmo_mm") if c in df]
    for c in nwp:
        df[f"{c}_m1"] = g[c].shift(1)
        df[f"{c}_p1"] = g[c].shift(-1)
        df[f"{c}_okno5"] = g[c].transform(lambda s: s.rolling(5, center=True, min_periods=3).sum())
    main = [c for c in ("icon_mm", "ecmwf_mm") if c in df]
    df["nwp_srednia"] = df[main].mean(axis=1)
    df["nwp_rozrzut"] = df[nwp].max(axis=1) - df[nwp].min(axis=1)
    df["obs_lag48"] = g["obs_mm"].shift(48)  # pomiar na pewno dostępny przy wydaniu prognozy
    df["obs_lag48_suma24"] = g["obs_mm"].transform(lambda s: s.shift(48).rolling(24, min_periods=12).sum())
    df["persystencja24"] = g["obs_mm"].shift(24)
    h = df["t"].dt.hour + df["t"].dt.minute / 60
    d = df["t"].dt.dayofyear
    df["godz_sin"], df["godz_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    df["dzien_sin"], df["dzien_cos"] = np.sin(2 * np.pi * d / 365.25), np.cos(2 * np.pi * d / 365.25)
    df["okres"] = np.where(df["t"] < TRAIN_END, "trening", np.where(df["t"] < VAL_END, "walidacja", "test"))

    prog = pd.read_csv(HIST / "pmaxtp_progi.csv", dtype={"kod_stacji": str})
    prog = prog[(prog["metoda"] == "AMP") & (prog["czas_trwania_min"] == 60)]
    pm = prog.pivot_table(index="kod_stacji", columns="p_proc", values="opad_mm")
    df["pmaxtp60_p50"] = df["kod_stacji"].map(pm.get(50, pd.Series(dtype=float)))
    df["pmaxtp60_p20"] = df["kod_stacji"].map(pm.get(20, pd.Series(dtype=float)))
    return df, st


FEATURES = None  # ustalane w main po wczytaniu danych


# ------------------------------------------------------------------ metryki
def cat(pred: np.ndarray, obs: np.ndarray, thr: float) -> dict:
    p, o = pred >= thr, obs >= thr
    h, fa, mi = np.sum(p & o), np.sum(p & ~o), np.sum(~p & o)
    return {
        "POD": h / (h + mi) if h + mi else np.nan,
        "FAR": fa / (h + fa) if h + fa else np.nan,
        "CSI": h / (h + fa + mi) if h + fa + mi else np.nan,
        "bias_czestosci": (h + fa) / (h + mi) if h + mi else np.nan,
        "zdarzen": int(h + mi),
    }


def csi_ci(pred: np.ndarray, obs: np.ndarray, thr: float, days: np.ndarray) -> tuple[float, float]:
    """95% przedział CSI z bootstrapu blokowego po dniach (godziny jednego dnia są zależne)."""
    p, o = pred >= thr, obs >= thr
    uniq, inv = np.unique(days, return_inverse=True)
    hit = np.bincount(inv, weights=(p & o)).astype(float)
    fa = np.bincount(inv, weights=(p & ~o)).astype(float)
    mi = np.bincount(inv, weights=(~p & o)).astype(float)
    vals = []
    for _ in range(N_BOOT):
        idx = RNG.integers(0, len(uniq), len(uniq))
        hh, ff, mm = hit[idx].sum(), fa[idx].sum(), mi[idx].sum()
        if hh + ff + mm:
            vals.append(hh / (hh + ff + mm))
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (np.nan, np.nan)


def brier(prob: np.ndarray, obs: np.ndarray, thr: float) -> float:
    return float(np.mean((prob - (obs >= thr)) ** 2))


def pinball(q: np.ndarray, obs: np.ndarray, alpha: float) -> float:
    d = obs - q
    return float(np.mean(np.maximum(alpha * d, (alpha - 1) * d)))


# ------------------------------------------------------------------ modele
def climatology(df: pd.DataFrame) -> pd.DataFrame:
    tr = df[(df["okres"] == "trening") & df["obs_mm"].notna()]
    key = [tr["kod_stacji"], tr["t"].dt.month, tr["t"].dt.hour]
    out = pd.DataFrame(index=df.index)
    kfull = [df["kod_stacji"], df["t"].dt.month, df["t"].dt.hour]
    for thr in THRESHOLDS:
        p = (tr["obs_mm"] >= thr).groupby(key).mean()
        out[f"klim_p{thr}"] = pd.MultiIndex.from_arrays(kfull).map(p).astype(float)
    # kwantyle klimatologiczne: stacja × miesiąc (godzinowy podział dałby zbyt małe próby)
    km = [tr["kod_stacji"], tr["t"].dt.month]
    kmf = pd.MultiIndex.from_arrays([df["kod_stacji"], df["t"].dt.month])
    for a in (0.5, 0.9):
        q = tr["obs_mm"].groupby(km).quantile(a)
        out[f"klim_q{int(a * 100)}"] = kmf.map(q).astype(float)
    return out


def sarimax(df: pd.DataFrame) -> pd.Series:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    exog_cols = [c for c in ("icon_mm", "ecmwf_mm") if c in df] + ["godz_sin", "godz_cos"]
    pred = pd.Series(np.nan, index=df.index)
    params_log = []
    for k, (code, g) in enumerate(df.groupby("kod_stacji", sort=False), 1):
        g = g.set_index("t").asfreq("h")
        idx = df.index[df["kod_stacji"] == code]
        y = np.log1p(g["obs_mm"])
        X = g[exog_cols].copy()
        for c in exog_cols[:-2]:
            X[c] = np.log1p(X[c].fillna(X[c].mean()))
        X = X.fillna(0)
        tr = g.index < TRAIN_END
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                mod = SARIMAX(y[tr], exog=X[tr], order=(1, 0, 1), trend="c",
                              enforce_stationarity=True, enforce_invertibility=True)
                res = mod.fit(disp=False, maxiter=200)
                full = res.apply(y, exog=X)
        except Exception as e:  # noqa: BLE001
            log(f"  SARIMAX {g['stacja'].dropna().iloc[0]}: błąd {e}")
            continue
        p = full.params
        phi, theta = p.get("ar.L1", 0.0), p.get("ma.L1", 0.0)
        beta = np.array([p[c] for c in exog_cols])
        reg = p.get("intercept", 0.0) + X.values @ beta
        u = (y - reg).values  # błąd regresji (część ARMA) w chwili t, znany po pomiarze
        eps = full.resid.values  # innowacja jednokrokowa
        # prognoza błędu ARMA(1,1) na h = 24 kroki z chwili t-24: phi^23 * (phi*u + theta*eps)
        u_t, e_t = np.roll(u, 24), np.roll(eps, 24)
        u_t[:24], e_t[:24] = np.nan, np.nan
        carry = phi ** 23 * (phi * np.nan_to_num(u_t) + theta * np.nan_to_num(e_t))
        fc = np.clip(np.expm1(reg + carry), 0, None)
        s = pd.Series(fc, index=g.index)
        tt = df.loc[idx, "t"]
        pred.loc[idx] = s.reindex(tt.values).values
        params_log.append((code, phi, theta, beta[0], beta[1] if len(beta) > 3 else np.nan))
        if k % 10 == 0:
            log(f"  SARIMAX: {k} stacji")
    log(f"SARIMAX: {len(params_log)} stacji; mediana phi = {np.median([x[1] for x in params_log]):.2f}, "
        f"phi^24 = {np.median([x[1] for x in params_log]) ** 24:.1e}")
    return pred


def xgboost_models(df: pd.DataFrame, feats: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    import xgboost as xgb

    ok = df["obs_mm"].notna()
    tr, va = ok & (df["okres"] == "trening"), ok & (df["okres"] == "walidacja")
    X = df[feats]
    out = pd.DataFrame(index=df.index)
    imp = {}
    common = dict(n_estimators=2000, learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=0.8,
                  tree_method="hist", early_stopping_rounds=50, n_jobs=-1)
    for thr in THRESHOLDS:
        clf = xgb.XGBClassifier(objective="binary:logistic", eval_metric="logloss", **common)
        clf.fit(X[tr], (df.loc[tr, "obs_mm"] >= thr).astype(int),
                eval_set=[(X[va], (df.loc[va, "obs_mm"] >= thr).astype(int))], verbose=False)
        out[f"xgb_p{thr}"] = clf.predict_proba(X)[:, 1]
        imp[f"klasyfikator_{thr}"] = clf.feature_importances_
        log(f"XGBoost P(≥{thr}): {clf.best_iteration} drzew")
    reg = xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=np.array([0.5, 0.9]), **common)
    reg.fit(X[tr], df.loc[tr, "obs_mm"], eval_set=[(X[va], df.loc[va, "obs_mm"])], verbose=False)
    q = np.clip(reg.predict(X), 0, None)
    out["xgb_q50"], out["xgb_q90"] = q[:, 0], np.maximum(q[:, 1], q[:, 0])
    imp["kwantyle"] = reg.feature_importances_
    log(f"XGBoost kwantyle: {reg.best_iteration} drzew")
    return out, pd.DataFrame(imp, index=feats)


def tune_cutoff(prob: np.ndarray, obs: np.ndarray, thr: float) -> float:
    best, cut = -1, 0.5
    for c in np.arange(0.05, 0.96, 0.025):
        p, o = prob >= c, obs >= thr
        h, fa, mi = np.sum(p & o), np.sum(p & ~o), np.sum(~p & o)
        csi = h / (h + fa + mi) if h + fa + mi else 0
        if csi > best:
            best, cut = csi, c
    return float(cut)


# ------------------------------------------------------------------ main
def main() -> None:
    OUT.mkdir(exist_ok=True)
    df, st = load()
    feats = [c for c in df.columns if c.endswith(("_mm", "_m1", "_p1", "_okno5")) and c.split("_")[0] in
             ("icon", "ecmwf", "gfs", "ukmo")]
    feats += ["nwp_srednia", "nwp_rozrzut", "obs_lag48", "obs_lag48_suma24", "godz_sin", "godz_cos",
              "dzien_sin", "dzien_cos", "lat", "lon", "wysokosc_npm"]
    log(f"cechy XGBoost ({len(feats)}): {feats}")

    df = df.join(climatology(df))
    log("klimatologia gotowa")
    df["sarimax_mm"] = sarimax(df)
    xg, imp = xgboost_models(df, feats)
    df = df.join(xg)
    imp.sort_values("kwantyle", ascending=False).to_csv(OUT / "xgb_waznosc_cech.csv", float_format="%.4f")

    # progi decyzyjne klasyfikatorów z walidacji
    va = (df["okres"] == "walidacja") & df["obs_mm"].notna()
    cuts = {thr: tune_cutoff(df.loc[va, f"xgb_p{thr}"].values, df.loc[va, "obs_mm"].values, thr)
            for thr in THRESHOLDS}
    log(f"progi decyzyjne z walidacji: {cuts}")

    te = df[(df["okres"] == "test") & df["obs_mm"].notna()].copy()
    days = te["t"].dt.strftime("%Y-%m-%d").values
    det = {"surowy ICON": "icon_mm", "surowy ECMWF": "ecmwf_mm", "persystencja 24 h": "persystencja24",
           "SARIMAX": "sarimax_mm", "XGBoost mediana": "xgb_q50"}
    rows = []
    for subset, mask in (("wszystkie", np.ones(len(te), bool)), ("lotniska", (te["lotnisko"] != "").values)):
        sub = te[mask]
        o = sub["obs_mm"].values
        d = days[mask]
        for name, col in det.items():
            p = sub[col].values
            m = ~np.isnan(p)
            r = {"zbior": subset, "model": name, "N": int(m.sum()),
                 "MAE_mm_h": float(np.mean(np.abs(p[m] - o[m]))), "blad_sredni_mm_h": float(np.mean(p[m] - o[m]))}
            for thr in THRESHOLDS:
                c = cat(p[m], o[m], thr)
                for k2, v in c.items():
                    r[f"{k2}_{thr}"] = v
                r[f"brier_{thr}"] = brier((p[m] >= thr).astype(float), o[m], thr)
            rows.append(r)
        # klasyfikator XGBoost (z progiem z walidacji) i klimatologia (Brier)
        r = {"zbior": subset, "model": "XGBoost klasyfikator", "N": len(sub)}
        rk = {"zbior": subset, "model": "klimatologia", "N": len(sub)}
        for thr in THRESHOLDS:
            prob = sub[f"xgb_p{thr}"].values
            c = cat(np.where(prob >= cuts[thr], thr, 0.0), o, thr)
            for k2, v in c.items():
                r[f"{k2}_{thr}"] = v
            r[f"brier_{thr}"] = brier(prob, o, thr)
            kp = sub[f"klim_p{thr}"].fillna(0).values
            rk[f"brier_{thr}"] = brier(kp, o, thr)
            r[f"BSS_{thr}"] = 1 - r[f"brier_{thr}"] / rk[f"brier_{thr}"]
        rows += [r, rk]
    met = pd.DataFrame(rows)
    met.to_csv(OUT / "metryki_etap2.csv", index=False, float_format="%.4f")

    # kwantyle
    qrows = []
    for subset, sub in (("wszystkie", te), ("lotniska", te[te["lotnisko"] != ""])):
        o = sub["obs_mm"].values
        for name, q50, q90 in (("XGBoost", "xgb_q50", "xgb_q90"), ("klimatologia", "klim_q50", "klim_q90")):
            a, b = sub[q50].fillna(0).values, sub[q90].fillna(0).values
            qrows.append({"zbior": subset, "model": name, "pinball_q50": pinball(a, o, 0.5),
                          "pinball_q90": pinball(b, o, 0.9), "pokrycie_q90": float(np.mean(o <= b)),
                          "pokrycie_q90_godz_z_opadem": float(np.mean((o <= b)[o >= 0.1]))})
    qdf = pd.DataFrame(qrows)

    # PMAXTP: godziny przekraczające deszcz 60-min p = 50 % (AMP)
    ex = te.dropna(subset=["pmaxtp60_p50"])
    o_ex = ex["obs_mm"].values >= ex["pmaxtp60_p50"].values
    pm_rows = []
    for name, col in (("surowy ICON", "icon_mm"), ("surowy ECMWF", "ecmwf_mm"), ("XGBoost p90", "xgb_q90")):
        p_ex = ex[col].fillna(0).values >= ex["pmaxtp60_p50"].values
        h, fa = int(np.sum(p_ex & o_ex)), int(np.sum(p_ex & ~o_ex))
        pm_rows.append((name, int(o_ex.sum()), h, fa))
    # najlepsza godzina „prawie przekroczenia”: P(≥5 mm) jako sygnał
    p5 = ex["xgb_p5.0"].values
    pm_rows.append((f"XGBoost P(≥5 mm/h) ≥ {cuts[5.0]:.2f}", int(o_ex.sum()),
                    int(np.sum((p5 >= cuts[5.0]) & o_ex)), int(np.sum((p5 >= cuts[5.0]) & ~o_ex))))

    # przedziały ufności CSI dla 1 mm/h
    ci = {}
    o_all = te["obs_mm"].values
    for name, arr in (("surowy ICON", te["icon_mm"].values), ("surowy ECMWF", te["ecmwf_mm"].values),
                      ("SARIMAX", te["sarimax_mm"].values),
                      ("XGBoost klasyfikator", np.where(te["xgb_p1.0"].values >= cuts[1.0], 1.0, 0.0))):
        m = ~np.isnan(arr)
        ci[name] = csi_ci(arr[m], o_all[m], 1.0, days[m])

    pd.DataFrame({"kod_stacji": te["kod_stacji"], "valid_time_utc": te["valid_time_utc"], "obs_mm": te["obs_mm"],
                  "icon_mm": te["icon_mm"], "ecmwf_mm": te["ecmwf_mm"], "sarimax_mm": te["sarimax_mm"].round(3),
                  **{f"xgb_p{t}": te[f"xgb_p{t}"].round(4) for t in THRESHOLDS},
                  "xgb_q50": te["xgb_q50"].round(3), "xgb_q90": te["xgb_q90"].round(3)}
                 ).to_csv(OUT / "predykcje_test.csv.gz", index=False, compression="gzip")

    write_report(df, te, met, qdf, pm_rows, ci, cuts, imp, st)


def f2(x) -> str:
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.2f}"


def write_report(df, te, met, qdf, pm_rows, ci, cuts, imp, st):
    n_st = df["kod_stacji"].nunique()
    L = ["# Etap 2 – linie bazowe, SARIMAX i XGBoost: raport\n",
         f"Wygenerowano {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. Cel: godzinowe natężenie opadu [mm/h], "
         f"prognozy NWP wydane ok. 24–47 h wcześniej (Open-Meteo `previous_day1`). {n_st} stacji z Etapu 1c.\n",
         "| Okres | Od | Do | Godzin z pomiarem |", "|---|---|---|---:|"]
    for okres in ("trening", "walidacja", "test"):
        s = df[(df["okres"] == okres) & df["obs_mm"].notna()]
        L.append(f"| {okres} | {s['t'].min():%Y-%m-%d} | {s['t'].max():%Y-%m-%d} | {len(s)} |")
    L.append(f"\nProgi decyzyjne klasyfikatora XGBoost (z walidacji, maks. CSI): "
             + ", ".join(f"P(≥{t}) ≥ {c:.3f}" for t, c in cuts.items()) + ".\n")

    for subset in ("wszystkie", "lotniska"):
        m = met[met["zbior"] == subset]
        L += [f"## Wyniki na zbiorze testowym (2026) – {'wszystkie stacje' if subset == 'wszystkie' else 'stacje lotniskowe'}\n",
              "| Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | POD ≥ 1 | FAR ≥ 1 | Bias częst. ≥ 1 | Brier ≥ 1 | MAE [mm/h] |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for _, r in m.iterrows():
            L.append(f"| {r['model']} | {f2(r.get('CSI_0.1'))} | {f2(r.get('CSI_1.0'))} | {f2(r.get('CSI_5.0'))} | "
                     f"{f2(r.get('POD_1.0'))} | {f2(r.get('FAR_1.0'))} | {f2(r.get('bias_czestosci_1.0'))} | "
                     f"{r.get('brier_1.0', np.nan):.4f} | {f2(r.get('MAE_mm_h'))} |")
        xr = m[m["model"] == "XGBoost klasyfikator"].iloc[0]
        L.append(f"\nBrier Skill Score klasyfikatora XGBoost względem klimatologii: ≥ 0,1 mm/h {f2(xr['BSS_0.1'])}, "
                 f"≥ 1 mm/h {f2(xr['BSS_1.0'])}, ≥ 5 mm/h {f2(xr['BSS_5.0'])} (0 = jak klimatologia, 1 = idealnie). "
                 f"Liczba godzin z opadem ≥ 5 mm/h w teście: {int(xr['zdarzen_5.0'])}.\n")

    L += ["## Przedziały ufności CSI (≥ 1 mm/h, wszystkie stacje)\n",
          f"95 % przedział z bootstrapu blokowego po dniach ({N_BOOT} powtórzeń):\n"]
    for k, (a, b) in ci.items():
        L.append(f"- {k}: {f2(a)} – {f2(b)}")

    L += ["\n## Prognoza kwantylowa\n",
          "| Zbiór | Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) | Pokrycie q90 w godzinach z opadem |",
          "|---|---|---:|---:|---:|---:|"]
    for _, r in qdf.iterrows():
        L.append(f"| {r['zbior']} | {r['model']} | {r['pinball_q50']:.4f} | {r['pinball_q90']:.4f} | "
                 f"{f2(r['pokrycie_q90'])} | {f2(r['pokrycie_q90_godz_z_opadem'])} |")

    L += ["\n## Przekroczenie deszczu miarodajnego (PMAXTP, 60 min, p = 50 %, AMP)\n",
          "| Prognoza | Godzin z przekroczeniem w teście | Trafione | Fałszywe alarmy |", "|---|---:|---:|---:|"]
    for name, n, h, fa in pm_rows:
        L.append(f"| {name} | {n} | {h} | {fa} |")
    L.append("\nGodzina zegarowa zaniża maksimum 60-minutowe z okna ruchomego, więc liczba przekroczeń jest dolnym oszacowaniem.\n")

    L += ["## Najważniejsze cechy XGBoost (regresja kwantylowa)\n", "| Cecha | Ważność |", "|---|---:|"]
    for f, v in imp["kwantyle"].sort_values(ascending=False).head(10).items():
        L.append(f"| {f} | {v:.3f} |")
    L += ["\n## Uwagi metodyczne\n",
          "- SARIMAX(1,0,1) na log(1 + opad) per stacja; składnik ARMA po 24 krokach jest znikomy (phi^24, w logu), "
          "więc prognoza na 24 h to praktycznie regresja liniowa na prognozach NWP.",
          "- Cechy XGBoost zawierają tylko informacje dostępne w chwili wydania prognozy: prognozy NWP dla godziny "
          "docelowej i sąsiednich, pomiar sprzed 48 h, porę dnia i roku, położenie stacji. Temperatura zmierzona "
          "w godzinie docelowej nie jest używana (wyciek informacji).",
          "- GFS i UKMO są dostępne tylko dla 12 stacji lotniskowych; XGBoost traktuje ich brak jako brak danych.",
          "- Pliki: `wyniki/metryki_etap2.csv`, `wyniki/xgb_waznosc_cech.csv`, `wyniki/predykcje_test.csv.gz`."]
    (OUT / "raport_etap2.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> wyniki/raport_etap2.md")


if __name__ == "__main__":
    main()
