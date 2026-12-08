"""Etap 3 WeatherAI: RandomForest, model przekroczenia deszczu miarodajnego (PMAXTP) i model dwuczęściowy kwantyli.

Korzysta z tych samych danych, cech, podziału (trening 2024-01 – 2025-06, walidacja 2025-07 – 12, test 2026-01 – 10)
i metryk co Etap 2 (modele/etap2_modele.py).

1. RandomForest – klasyfikatory P(opad ≥ 0,1 / 1 / 5 mm/h), porównanie z XGBoost i surowym NWP.
2. Przekroczenie deszczu miarodajnego – klasyfikator XGBoost uczony wprost na zdarzeniu
   „opad przekroczył próg PMAXTP (AMP, p = 50 %)” dla 60 min (godzina) i 360 min (suma 6 h).
   Dodatkowe cechy: prognozy NWP podzielone przez próg stacji, co pozwala uczyć jeden model dla wszystkich stacji.
   Metryki dla zdarzeń rzadkich: ROC AUC, średnia precyzja (PR AUC), Brier Skill Score, POD/FAR/CSI.
3. Model dwuczęściowy kwantyli: P(opad) × rozkład natężenia pod warunkiem opadu. Kwantyl bezwarunkowy
   q_tau = 0, gdy P(opad) < 1 - tau, w przeciwnym razie kwantyl warunkowy na poziomie 1 - (1 - tau) / P(opad).

Wyniki: wyniki/raport_etap3.md, wyniki/metryki_etap3.csv, wyniki/predykcje_test_etap3.csv.gz.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from etap2_modele import (OUT, THRESHOLDS, brier, cat, climatology, csi_ci, f2, load, log,  # noqa: E402
                          pinball, tune_cutoff)

ALPHAS = np.array([0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99])


def base_features(df: pd.DataFrame) -> list[str]:
    feats = [c for c in df.columns if c.endswith(("_mm", "_m1", "_p1", "_okno5")) and c.split("_")[0] in
             ("icon", "ecmwf", "gfs", "ukmo")]
    return feats + ["nwp_srednia", "nwp_rozrzut", "obs_lag48", "obs_lag48_suma24", "godz_sin", "godz_cos",
                    "dzien_sin", "dzien_cos", "lat", "lon", "wysokosc_npm"]


def add_exceedance_features(df: pd.DataFrame) -> list[str]:
    g = df.groupby("kod_stacji", sort=False)
    new = []
    for c in ("icon_mm", "ecmwf_mm"):
        s6 = g[c].transform(lambda s: s.rolling(6, min_periods=5).sum())
        mx6 = g[c].transform(lambda s: s.rolling(6, min_periods=5).max())
        df[f"{c}_suma6"], df[f"{c}_maks6"] = s6, mx6
        df[f"{c}_wzgl60"] = df[c] / df["pmaxtp60_p50"]
        df[f"{c}_wzgl360"] = s6 / df["pmaxtp360_p50"]
        new += [f"{c}_suma6", f"{c}_maks6", f"{c}_wzgl60", f"{c}_wzgl360"]
    df["obs_suma6"] = g["obs_mm"].transform(lambda s: s.rolling(6, min_periods=6).sum())
    df["prog60"] = df["pmaxtp60_p50"]
    df["prog360"] = df["pmaxtp360_p50"]
    return new + ["prog60", "prog360"]


def best_cut(prob: np.ndarray, y: np.ndarray) -> float:
    """Próg decyzyjny maksymalizujący CSI, szukany po kwantylach prawdopodobieństwa (zdarzenia rzadkie)."""
    cands = np.unique(np.quantile(prob[prob > 0], np.linspace(0.5, 0.9999, 200))) if (prob > 0).any() else [0.5]
    best, cut = -1.0, 0.5
    for c in cands:
        p = prob >= c
        h, fa, mi = np.sum(p & (y == 1)), np.sum(p & (y == 0)), np.sum(~p & (y == 1))
        csi = h / (h + fa + mi) if h + fa + mi else 0.0
        if csi > best:
            best, cut = csi, float(c)
    return cut


def auc_scores(prob: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    from sklearn.metrics import average_precision_score, roc_auc_score
    if y.sum() == 0 or y.sum() == len(y):
        return np.nan, np.nan
    return float(roc_auc_score(y, prob)), float(average_precision_score(y, prob))


def main() -> None:
    import xgboost as xgb
    from sklearn.ensemble import RandomForestClassifier

    OUT.mkdir(exist_ok=True)
    df, _ = load()
    prog = pd.read_csv(Path(OUT).parent / "history" / "pmaxtp_progi.csv", dtype={"kod_stacji": str})
    p360 = prog[(prog["metoda"] == "AMP") & (prog["czas_trwania_min"] == 360) & (prog["p_proc"] == 50)]
    df["pmaxtp360_p50"] = df["kod_stacji"].map(p360.set_index("kod_stacji")["opad_mm"])
    feats = base_features(df)
    ex_feats = feats + add_exceedance_features(df)
    df = df.join(climatology(df))
    ok = df["obs_mm"].notna()
    tr, va = ok & (df["okres"] == "trening"), ok & (df["okres"] == "walidacja")
    X = df[feats]
    log(f"cechy: {len(feats)} podstawowe, {len(ex_feats)} w modelu przekroczeń")

    # ---------------------------------------------------------- 1. RandomForest i XGBoost (klasyfikatory)
    common = dict(n_estimators=2000, learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=0.8,
                  tree_method="hist", early_stopping_rounds=50, n_jobs=-1)
    for thr in THRESHOLDS:
        y_tr, y_va = (df.loc[tr, "obs_mm"] >= thr).astype(int), (df.loc[va, "obs_mm"] >= thr).astype(int)
        rf = RandomForestClassifier(n_estimators=150, min_samples_leaf=20, max_features="sqrt", max_samples=0.25,
                                    n_jobs=-1, random_state=42)
        rf.fit(X[tr], y_tr)
        df[f"rf_p{thr}"] = rf.predict_proba(X)[:, 1]
        clf = xgb.XGBClassifier(objective="binary:logistic", eval_metric="logloss", **common)
        clf.fit(X[tr], y_tr, eval_set=[(X[va], y_va)], verbose=False)
        df[f"xgb_p{thr}"] = clf.predict_proba(X)[:, 1]
        log(f"RandomForest i XGBoost P(≥{thr}) gotowe")
    rf_imp = pd.Series(rf.feature_importances_, index=feats).sort_values(ascending=False)

    # ---------------------------------------------------------- 2. przekroczenie PMAXTP
    ex_rows, ex_pred = [], {}
    for dur, target, thr_col, raw_cols in (
            ("60 min", "obs_mm", "pmaxtp60_p50", ("icon_mm", "ecmwf_mm")),
            ("360 min", "obs_suma6", "pmaxtp360_p50", ("icon_mm_suma6", "ecmwf_mm_suma6"))):
        okd = df[target].notna() & df[thr_col].notna()
        y = (df[target] >= df[thr_col]).astype(int)
        trd, vad, ted = okd & (df["okres"] == "trening"), okd & (df["okres"] == "walidacja"), okd & (df["okres"] == "test")
        pos = int(y[trd].sum())
        spw = float((trd.sum() - pos) / max(pos, 1))
        clf = xgb.XGBClassifier(objective="binary:logistic", eval_metric="aucpr", n_estimators=2000,
                                learning_rate=0.03, max_depth=4, subsample=0.8, colsample_bytree=0.8,
                                min_child_weight=5, scale_pos_weight=min(spw, 200.0), tree_method="hist",
                                early_stopping_rounds=100, n_jobs=-1)
        clf.fit(df.loc[trd, ex_feats], y[trd], eval_set=[(df.loc[vad, ex_feats], y[vad])], verbose=False)
        prob = clf.predict_proba(df[ex_feats])[:, 1]
        # prawdopodobieństwo skalowane wagą klas – kalibracja izotoniczna na walidacji
        from sklearn.isotonic import IsotonicRegression
        iso = IsotonicRegression(out_of_bounds="clip").fit(prob[vad.values], y[vad].values)
        prob_c = iso.predict(prob)
        ex_pred[dur] = prob_c
        cut = best_cut(prob_c[vad.values], y[vad].values)
        yt, pt = y[ted].values, prob_c[ted.values]
        base = df.loc[trd].groupby("kod_stacji").apply(lambda s: (s[target] >= s[thr_col]).mean())
        clim = df.loc[ted, "kod_stacji"].map(base).fillna(0).values
        auc, ap = auc_scores(pt, yt)
        c = cat(np.where(pt >= cut, 1.0, 0.0), yt.astype(float), 0.5)
        bs, bs_c = brier(pt, yt.astype(float), 0.5), brier(clim, yt.astype(float), 0.5)
        ex_rows.append({"czas": dur, "model": "XGBoost przekroczenie", "zdarzen_trening": pos,
                        "zdarzen_test": int(yt.sum()), "ROC_AUC": auc, "PR_AUC": ap, "BSS": 1 - bs / bs_c,
                        "prog_decyzyjny": cut, **c})
        for rc in raw_cols:
            raw = df.loc[ted, rc].values
            thr_v = df.loc[ted, thr_col].values
            ratio = np.nan_to_num(raw / thr_v)
            auc_r, ap_r = auc_scores(ratio, yt)
            c_r = cat(np.where(ratio >= 1, 1.0, 0.0), yt.astype(float), 0.5)
            ex_rows.append({"czas": dur, "model": f"surowy {rc.split('_')[0].upper()} ≥ próg", "zdarzen_trening": pos,
                            "zdarzen_test": int(yt.sum()), "ROC_AUC": auc_r, "PR_AUC": ap_r, "BSS": np.nan,
                            "prog_decyzyjny": 1.0, **c_r})
        ex_rows.append({"czas": dur, "model": "klimatologia stacji", "zdarzen_trening": pos,
                        "zdarzen_test": int(yt.sum()), "ROC_AUC": auc_scores(clim, yt)[0],
                        "PR_AUC": auc_scores(clim, yt)[1], "BSS": 0.0, "prog_decyzyjny": np.nan})
        log(f"przekroczenie {dur}: {pos} zdarzeń w treningu, {int(yt.sum())} w teście, AUC {auc:.3f}, PR AUC {ap:.3f}")
    exdf = pd.DataFrame(ex_rows)

    # ---------------------------------------------------------- 3. model dwuczęściowy kwantyli
    wet_tr, wet_va = tr & (df["obs_mm"] >= 0.1), va & (df["obs_mm"] >= 0.1)
    qreg = xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=ALPHAS, n_estimators=2000,
                            learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=0.8,
                            tree_method="hist", early_stopping_rounds=50, n_jobs=-1)
    qreg.fit(X[wet_tr], df.loc[wet_tr, "obs_mm"], eval_set=[(X[wet_va], df.loc[wet_va, "obs_mm"])], verbose=False)
    cq = np.maximum.accumulate(np.clip(qreg.predict(X), 0.1, None), axis=1)  # kwantyle warunkowe, monotoniczne
    p_wet = df["xgb_p0.1"].values
    for tau in (0.5, 0.9):
        level = 1 - (1 - tau) / np.maximum(p_wet, 1e-9)
        q = np.array([np.interp(lv, ALPHAS, row) if lv > 0 else 0.0 for lv, row in zip(level, cq)])
        df[f"dw_q{int(tau * 100)}"] = q
    df["dw_warunkowy_q90"] = cq[:, list(ALPHAS).index(0.9)]
    log("model dwuczęściowy gotowy")

    # ---------------------------------------------------------- metryki
    te = df[(df["okres"] == "test") & ok].copy()
    days = te["t"].dt.strftime("%Y-%m-%d").values
    vam = va
    rows = []
    for subset, mask in (("wszystkie", np.ones(len(te), bool)), ("lotniska", (te["lotnisko"] != "").values)):
        sub, d = te[mask], days[mask]
        o = sub["obs_mm"].values
        for name, col in (("surowy ICON", "icon_mm"), ("surowy ECMWF", "ecmwf_mm")):
            r = {"zbior": subset, "model": name}
            p = sub[col].values
            m = ~np.isnan(p)
            for thr in THRESHOLDS:
                r[f"CSI_{thr}"] = cat(p[m], o[m], thr)["CSI"]
                r[f"BSS_{thr}"] = np.nan
            rows.append(r)
        for name, pref in (("RandomForest", "rf_p"), ("XGBoost", "xgb_p")):
            r = {"zbior": subset, "model": name}
            for thr in THRESHOLDS:
                cut = tune_cutoff(df.loc[vam, f"{pref}{thr}"].values, df.loc[vam, "obs_mm"].values, thr)
                prob = sub[f"{pref}{thr}"].values
                r[f"CSI_{thr}"] = cat(np.where(prob >= cut, thr, 0.0), o, thr)["CSI"]
                kb = brier(sub[f"klim_p{thr}"].fillna(0).values, o, thr)
                r[f"BSS_{thr}"] = 1 - brier(prob, o, thr) / kb
                if subset == "wszystkie" and thr == 1.0:
                    r["CSI_1.0_przedzial"] = csi_ci(np.where(prob >= cut, thr, 0.0), o, thr, d)
            rows.append(r)
    cls = pd.DataFrame(rows)

    q_rows = []
    o = te["obs_mm"].values
    wet = o >= 0.1
    etap2 = Path(OUT) / "predykcje_test.csv.gz"
    e2 = pd.read_csv(etap2, dtype={"kod_stacji": str}) if etap2.exists() else None
    cands = [("dwuczęściowy (Etap 3)", te["dw_q50"].values, te["dw_q90"].values)]
    if e2 is not None:
        m2 = te[["kod_stacji", "valid_time_utc"]].merge(e2, on=["kod_stacji", "valid_time_utc"], how="left")
        cands.append(("XGBoost kwantylowy (Etap 2)", m2["xgb_q50"].fillna(0).values, m2["xgb_q90"].fillna(0).values))
    cands.append(("klimatologia", te["klim_q50"].fillna(0).values, te["klim_q90"].fillna(0).values))
    for name, q50, q90 in cands:
        q_rows.append({"model": name, "pinball_q50": pinball(q50, o, 0.5), "pinball_q90": pinball(q90, o, 0.9),
                       "pokrycie_q90": float(np.mean(o <= q90))})
    cond_cov = float(np.mean(o[wet] <= te["dw_warunkowy_q90"].values[wet]))
    qdf = pd.DataFrame(q_rows)

    # ---------------------------------------------------------- zapis
    met = pd.concat([cls.assign(czesc="klasyfikatory"), exdf.assign(czesc="przekroczenie PMAXTP"),
                     qdf.assign(czesc="kwantyle")], ignore_index=True)
    met.to_csv(OUT / "metryki_etap3.csv", index=False, float_format="%.4f")
    pd.DataFrame({"kod_stacji": te["kod_stacji"], "valid_time_utc": te["valid_time_utc"], "obs_mm": te["obs_mm"],
                  **{f"rf_p{t}": te[f"rf_p{t}"].round(4) for t in THRESHOLDS},
                  "p_przekr_60": ex_pred["60 min"][te.index].round(5),
                  "p_przekr_360": ex_pred["360 min"][te.index].round(5),
                  "dw_q50": te["dw_q50"].round(3), "dw_q90": te["dw_q90"].round(3)}
                 ).to_csv(OUT / "predykcje_test_etap3.csv.gz", index=False, compression="gzip")

    L = ["# Etap 3 – RandomForest, przekroczenie deszczu miarodajnego, model dwuczęściowy: raport\n",
         f"Wygenerowano {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. Dane, podział i cechy jak w Etapie 2; "
         "zbiór testowy 01–10.2026.\n",
         "## 1. RandomForest a XGBoost i surowy NWP (opad godzinowy, 24 h)\n",
         "| Zbiór | Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | BSS ≥ 0,1 | BSS ≥ 1 | BSS ≥ 5 |",
         "|---|---|---:|---:|---:|---:|---:|---:|"]
    for _, r in cls.iterrows():
        L.append(f"| {r['zbior']} | {r['model']} | {f2(r['CSI_0.1'])} | {f2(r['CSI_1.0'])} | {f2(r['CSI_5.0'])} | "
                 f"{f2(r['BSS_0.1'])} | {f2(r['BSS_1.0'])} | {f2(r['BSS_5.0'])} |")
    ci = cls.dropna(subset=["CSI_1.0_przedzial"]) if "CSI_1.0_przedzial" in cls else pd.DataFrame()
    if len(ci):
        L.append("\n95 % przedziały CSI ≥ 1 mm/h (bootstrap blokowy po dniach): " + "; ".join(
            f"{r['model']} {f2(r['CSI_1.0_przedzial'][0])}–{f2(r['CSI_1.0_przedzial'][1])}" for _, r in ci.iterrows()) + ".")
    L += ["\nBSS: Brier Skill Score względem klimatologii stacji × miesiąca × godziny (0 = jak klimatologia).\n",
          "Najważniejsze cechy RandomForest (P ≥ 5 mm/h): " + ", ".join(
              f"{k} ({v:.3f})" for k, v in rf_imp.head(6).items()) + ".\n",
          "## 2. Przekroczenie deszczu miarodajnego (PMAXTP, AMP, p = 50 %)\n",
          "Cel: godzina (60 min) lub suma 6 h (360 min) ≥ progu atlasu dla danej stacji. Zdarzenia rzadkie, więc "
          "główne metryki to ROC AUC (zdolność rozróżniania, 0,5 = losowo) i PR AUC (średnia precyzja; "
          "losowy model ma PR AUC równe udziałowi zdarzeń).\n",
          "| Czas trwania | Prognoza | Zdarzeń (trening / test) | ROC AUC | PR AUC | BSS | POD | FAR | CSI |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for _, r in exdf.iterrows():
        L.append(f"| {r['czas']} | {r['model']} | {r['zdarzen_trening']} / {r['zdarzen_test']} | {f2(r['ROC_AUC'])} | "
                 f"{r['PR_AUC']:.3f} | {f2(r['BSS'])} | {f2(r.get('POD'))} | {f2(r.get('FAR'))} | {f2(r.get('CSI'))} |")
    L += ["\nUdział godzin-zdarzeń w teście (poziom PR AUC losowego modelu): " + ", ".join(
              f"{r['czas']} {r['zdarzen_test'] / len(te):.5f}" for _, r in exdf.drop_duplicates('czas').iterrows()) + ".",
          "Prawdopodobieństwa modelu przekroczeń są skalibrowane izotonicznie na walidacji. Zdarzenia sąsiednich "
          "godzin i stacji nie są niezależne, a próba jest mała, więc wyniki są orientacyjne.\n",
          "## 3. Prognoza kwantylowa: model dwuczęściowy\n",
          "| Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) |", "|---|---:|---:|---:|"]
    for _, r in qdf.iterrows():
        L.append(f"| {r['model']} | {r['pinball_q50']:.4f} | {r['pinball_q90']:.4f} | {f2(r['pokrycie_q90'])} |")
    L += [f"\nPokrycie warunkowego kwantyla 90 % (natężenie pod warunkiem opadu) w godzinach z opadem: {cond_cov:.2f} "
          "(oczekiwane 0,90). Bezwarunkowy kwantyl 90 % nie powinien obejmować 90 % godzin z opadem, tylko 90 % "
          "wszystkich godzin; dla scenariusza „jeśli będzie padać” właściwa jest wersja warunkowa.\n",
          "## Pliki\n",
          "- `wyniki/metryki_etap3.csv`, `wyniki/predykcje_test_etap3.csv.gz` (prawdopodobieństwa RF, prawdopodobieństwa "
          "przekroczenia PMAXTP, kwantyle modelu dwuczęściowego dla zbioru testowego)."]
    (OUT / "raport_etap3.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> wyniki/raport_etap3.md")


if __name__ == "__main__":
    main()
