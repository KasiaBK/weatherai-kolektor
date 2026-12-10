"""Etap 4 WeatherAI: LSTM i TimesFM 3.0 dla godzinowego natężenia opadu (wyprzedzenie 24 h).

Dane, podział (trening 2024-01 – 2025-06, walidacja 2025-07 – 12, test 2026-01 – 10) i metryki są takie same
jak w Etapach 2–3 (modele/etap2_modele.py, modele/etap3_modele.py), więc wyniki można porównać jeden do jednego.

Uruchomienie (trzy kroki, w workflow etap4.yml dwa pierwsze idą równolegle):
  python modele/etap4_modele.py lstm      -> wyniki/etap4_pred_lstm.csv.gz
  python modele/etap4_modele.py timesfm   -> wyniki/etap4_pred_timesfm.csv.gz
  python modele/etap4_modele.py raport    -> wyniki/raport_etap4.md, wyniki/metryki_etap4.csv

LSTM
  Jedna sieć dla wszystkich stacji. Wejście dla godziny docelowej t: sekwencja godzin t-12 … t+12 z prognozami
  ICON, ECMWF, GFS, UKMO (log(1 + mm), brak = 0 + kanał maski) i porą dnia (to wszystko pochodzi z tego samego
  wydania prognozy), oraz cechy stałe: położenie stacji, pora roku, pomiar sprzed 48 h, progi PMAXTP i osadzenie
  (embedding) stacji. Dwukierunkowy LSTM. Wyjścia (uczone razem): P(opad ≥ 0,1 / 1 / 5 mm/h), P(przekroczenie
  PMAXTP 60 min i 360 min, p = 50 %), kwantyle 50 % i 90 % natężenia (strata pinball). Wczesne zatrzymanie na
  walidacji.

TimesFM 3.0 (google/timesfm-3.0-pytorch, model bazowy bez douczania, licencja niekomercyjna)
  Dla każdego dnia D i stacji: kontekst = pomiary log(1 + mm) z 512 godzin kończących się o 23:00 UTC dnia D-1,
  horyzont 48 h, z którego bierzemy dobę D+1 (wyprzedzenie 25–48 h, jak prognozy NWP `previous_day1`).
  Dwa warianty: „TimesFM + NWP” (prognozy ICON i ECMWF jako współzmienne znane w przeszłości i przyszłości)
  oraz „TimesFM bez NWP” (sam szereg pomiarów). Wynik: decyle 10–90 %. Prawdopodobieństwa przekroczeń progów
  wyznaczane z decyli i kalibrowane izotonicznie na walidacji.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from etap2_modele import (HIST, OUT, THRESHOLDS, brier, cat, climatology, csi_ci, f2, load, log,  # noqa: E402
                          pinball, tune_cutoff)
from etap3_modele import auc_scores, best_cut  # noqa: E402

WIN = 12  # godzin przed i po godzinie docelowej w sekwencji LSTM
NWP = ["icon_mm", "ecmwf_mm", "gfs_mm", "ukmo_mm"]
DECILES = np.arange(1, 10) / 10
SEED = 42
MAX_MMH = 150.0  # fizyczny górny limit natężenia (maks. w danych 88,3 mm/h); ucina wybuchy decyli TimesFM


def prepare() -> pd.DataFrame:
    df, _ = load()
    prog = pd.read_csv(HIST / "pmaxtp_progi.csv", dtype={"kod_stacji": str})
    p360 = prog[(prog["metoda"] == "AMP") & (prog["czas_trwania_min"] == 360) & (prog["p_proc"] == 50)]
    df["pmaxtp360_p50"] = df["kod_stacji"].map(p360.set_index("kod_stacji")["opad_mm"])
    g = df.groupby("kod_stacji", sort=False)
    df["obs_suma6"] = g["obs_mm"].transform(lambda s: s.rolling(6, min_periods=6).sum())
    df["y_exc60"] = np.where(df["obs_mm"].notna() & df["pmaxtp60_p50"].notna(),
                             (df["obs_mm"] >= df["pmaxtp60_p50"]).astype(float), np.nan)
    df["y_exc360"] = np.where(df["obs_suma6"].notna() & df["pmaxtp360_p50"].notna(),
                              (df["obs_suma6"] >= df["pmaxtp360_p50"]).astype(float), np.nan)
    return df


def hourly_grid(df: pd.DataFrame, pad: int) -> tuple[pd.DataFrame, np.ndarray]:
    """Ciągła siatka godzinowa: stacje jedna po drugiej, z `pad` pustymi godzinami na obu końcach każdej stacji.
    Zwraca siatkę i pozycję każdego wiersza df w siatce."""
    parts, pos = [], np.empty(len(df), dtype=np.int64)
    off = 0
    for code, g in df.groupby("kod_stacji", sort=False):
        t0, t1 = g["t"].min() - pd.Timedelta(hours=pad), g["t"].max() + pd.Timedelta(hours=pad)
        idx = pd.date_range(t0, t1, freq="h")
        gg = g.set_index("t").reindex(idx)
        gg["kod_stacji"] = code
        gg["t"] = idx
        pos[df.index.get_indexer(g.index)] = off + idx.get_indexer(g["t"])
        parts.append(gg.reset_index(drop=True))
        off += len(idx)
    return pd.concat(parts, ignore_index=True), pos


# ====================================================================== LSTM
def run_lstm() -> None:
    import torch
    from torch import nn

    torch.manual_seed(SEED)
    np.random.seed(SEED)
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    df = prepare()
    grid, pos = hourly_grid(df, WIN)

    # kanały sekwencji (godziny t-12 … t+12)
    seq = []
    for c in NWP:
        v = grid[c].to_numpy(float)
        seq += [np.log1p(np.nan_to_num(np.clip(v, 0, None))), np.isnan(v).astype(float)]
    h = grid["t"].dt.hour.to_numpy()
    seq += [np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)]
    S = np.stack(seq, axis=1).astype(np.float32)
    n_seq = S.shape[1]

    # cechy stałe dla godziny docelowej
    stat_cols = []
    st = pd.DataFrame(index=df.index)
    for c in ("lat", "lon", "wysokosc_npm"):
        st[c] = ((df[c] - df[c].mean()) / df[c].std()).fillna(0)  # np. brak wysokości stacji Kwidzyn
    st["dzien_sin"], st["dzien_cos"] = df["dzien_sin"], df["dzien_cos"]
    for c in ("obs_lag48", "obs_lag48_suma24"):
        st[c] = np.log1p(df[c].fillna(0).clip(lower=0))
        st[c + "_brak"] = df[c].isna().astype(float)
    for c in ("pmaxtp60_p50", "pmaxtp360_p50"):
        v = np.log(df[c])
        st[c] = ((v - v.mean()) / v.std()).fillna(0)
    stat_cols = list(st.columns)
    Z = st.to_numpy(np.float32)
    assert np.isfinite(Z).all() and np.isfinite(S).all(), "NaN w cechach LSTM"
    codes = {c: i for i, c in enumerate(sorted(df["kod_stacji"].unique()))}
    sid = df["kod_stacji"].map(codes).to_numpy(np.int64)

    obs = df["obs_mm"].to_numpy(np.float32)
    Y = np.stack([(obs >= t).astype(np.float32) for t in THRESHOLDS] +
                 [df["y_exc60"].to_numpy(np.float32), df["y_exc360"].to_numpy(np.float32)], axis=1)
    Y[np.isnan(obs), :3] = np.nan
    n_cls = Y.shape[1]
    okres = df["okres"].to_numpy()
    tr = np.where((okres == "trening") & ~np.isnan(obs))[0]
    va = np.where((okres == "walidacja") & ~np.isnan(obs))[0]
    pw = []
    for k in range(n_cls):
        y = Y[tr, k]
        y = y[~np.isnan(y)]
        pw.append(1.0 if k < 3 else float(min((len(y) - y.sum()) / max(y.sum(), 1), 50.0)))
    pos_weight = torch.tensor(pw)
    log(f"LSTM: {len(tr)} próbek treningowych, {len(va)} walidacyjnych, {n_seq} kanałów sekwencji, "
        f"{len(stat_cols)} cech stałych; wagi klas rzadkich: {[round(x, 1) for x in pw]}")
    offs = np.arange(-WIN, WIN + 1)

    def batch(ix):
        x = torch.from_numpy(S[pos[ix][:, None] + offs[None, :]])
        return x, torch.from_numpy(Z[ix]), torch.from_numpy(sid[ix])

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.emb = nn.Embedding(len(codes), 8)
            self.lstm = nn.LSTM(n_seq, 64, num_layers=2, batch_first=True, bidirectional=True, dropout=0.1)
            self.head = nn.Sequential(nn.Linear(128 * 2 + Z.shape[1] + 8, 128), nn.ReLU(), nn.Dropout(0.1),
                                      nn.Linear(128, n_cls + 2))

        def forward(self, x, z, s):
            o, _ = self.lstm(x)
            mid = o[:, WIN]  # stan w godzinie docelowej
            pooled = o.mean(dim=1)
            out = self.head(torch.cat([mid, pooled, z, self.emb(s)], dim=1))
            q50 = nn.functional.softplus(out[:, n_cls])
            q90 = q50 + nn.functional.softplus(out[:, n_cls + 1])
            return out[:, :n_cls], q50, q90

    net = Net()
    opt = torch.optim.Adam(net.parameters(), lr=2e-3)
    bce = nn.BCEWithLogitsLoss(pos_weight=pos_weight, reduction="none")
    head_w = torch.tensor([1.0, 1.0, 1.0, 0.5, 0.5])

    def loss_fn(ix, train: bool):
        x, z, s = batch(ix)
        logits, q50, q90 = net(x, z, s)
        y = torch.from_numpy(Y[ix])
        m = ~torch.isnan(y)
        lc = (bce(logits, torch.nan_to_num(y)) * m * head_w).sum() / m.sum().clamp(min=1)
        o = torch.from_numpy(obs[ix])
        d50, d90 = o - q50, o - q90
        lq = torch.maximum(0.5 * d50, -0.5 * d50).mean() + torch.maximum(0.9 * d90, -0.1 * d90).mean()
        return lc + 5.0 * lq

    bs, best, best_state, bad = 2048, np.inf, None, 0
    max_ep = int(os.environ.get("WEATHERAI_LSTM_EPOKI", "15"))
    rng = np.random.default_rng(SEED)
    for ep in range(1, max_ep + 1):
        t0 = time.time()
        net.train()
        perm = rng.permutation(tr)
        tot = 0.0
        for i in range(0, len(perm), bs):
            opt.zero_grad()
            ls = loss_fn(perm[i:i + bs], True)
            ls.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            tot += ls.item() * len(perm[i:i + bs])
        net.eval()
        with torch.no_grad():
            vl = sum(float(loss_fn(va[i:i + 8192], False)) * len(va[i:i + 8192]) for i in range(0, len(va), 8192))
        vl /= len(va)
        log(f"LSTM epoka {ep}: strata trening {tot / len(tr):.4f}, walidacja {vl:.4f} ({time.time() - t0:.0f} s)")
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = {k: v.clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
            for gr in opt.param_groups:
                gr["lr"] *= 0.5
            if bad >= 3:
                break
    if best_state is None:
        raise SystemExit("LSTM: strata walidacji nie jest skończona (NaN) – sprawdź dane wejściowe")
    net.load_state_dict(best_state)
    net.eval()

    sel = np.where(okres != "trening")[0]
    probs, q50s, q90s = [], [], []
    with torch.no_grad():
        for i in range(0, len(sel), 8192):
            logits, q50, q90 = net(*batch(sel[i:i + 8192]))
            probs.append(torch.sigmoid(logits).numpy())
            q50s.append(q50.numpy())
            q90s.append(q90.numpy())
    P = np.concatenate(probs)
    out = pd.DataFrame({"kod_stacji": df["kod_stacji"].values[sel], "valid_time_utc": df["valid_time_utc"].values[sel],
                        **{f"lstm_p{t}": P[:, k].round(5) for k, t in enumerate(THRESHOLDS)},
                        "lstm_p_przekr_60": P[:, 3].round(6), "lstm_p_przekr_360": P[:, 4].round(6),
                        "lstm_q50": np.concatenate(q50s).round(4), "lstm_q90": np.concatenate(q90s).round(4)})
    OUT.mkdir(exist_ok=True)
    out.to_csv(OUT / "etap4_pred_lstm.csv.gz", index=False, compression="gzip")
    log(f"LSTM: zapisano {len(out)} prognoz -> wyniki/etap4_pred_lstm.csv.gz (najlepsza strata walidacji {best:.4f})")


# ====================================================================== TimesFM
def run_timesfm() -> None:
    import torch
    from timesfm3 import TimesFM3Forecaster

    gotowe = OUT / "etap4_pred_timesfm.csv.gz"
    if gotowe.exists() and os.environ.get("WEATHERAI_TIMESFM_PONOWNIE") != "1":
        log(f"TimesFM: prognozy już są w repo ({gotowe.name}) – pomijam liczenie "
            "(WEATHERAI_TIMESFM_PONOWNIE=1 wymusza ponowne)")
        return
    budget_min = float(os.environ.get("WEATHERAI_TIMESFM_MINUT", "290"))
    t_start = time.time()
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    ctx_len = int(os.environ.get("WEATHERAI_TIMESFM_KONTEKST", "512"))
    model = TimesFM3Forecaster.from_pretrained("google/timesfm-3.0-pytorch", device=dev,
                                               per_core_batch_size=64 if dev == "cuda" else 32)
    log(f"TimesFM 3.0 wczytany ({dev}), kontekst {ctx_len} h")

    df = prepare()
    grid, _ = hourly_grid(df, 0)
    y = np.log1p(grid["obs_mm"].clip(lower=0)).to_numpy(np.float32)
    cov = np.stack([np.log1p(grid["icon_mm"].clip(lower=0)), np.log1p(grid["ecmwf_mm"].clip(lower=0))]
                   ).astype(np.float32)
    # pozycja godziny 00:00 każdego dnia w siatce danej stacji
    starts = {}
    off = 0
    for code, g in grid.groupby("kod_stacji", sort=False):
        starts[code] = (off, g["t"].iloc[0], len(g))
        off += len(g)

    val_days = pd.date_range("2025-07-01", "2025-12-31", freq="D")
    test_days = pd.date_range("2026-01-01", "2026-10-31", freq="D")

    def queries(days):
        q = []
        for code, (o, t0, n) in starts.items():
            for d in days:  # d = doba docelowa D+1; kontekst kończy się o 23:00 dnia D-1
                end = o + int((d - pd.Timedelta(days=1) - t0) / pd.Timedelta(hours=1))  # indeks 00:00 dnia D
                if end - ctx_len < o or end + 48 > o + n:
                    continue
                q.append((code, d, end))
        return q

    def run(qs, with_cov: bool):
        rows = []
        for i in range(0, len(qs), 512):
            chunk = qs[i:i + 512]
            ctxs = [y[e - ctx_len:e] for _, _, e in chunk]
            pf = [cov[:, e - ctx_len:e + 48] for _, _, e in chunk] if with_cov else None
            outs = model.predict_batch(ctxs, horizon=48, past_future_covariates=pf, return_quantiles=True,
                                       use_symmetric_averaging=False, make_positive=True)
            for (code, d, _), o in zip(chunk, outs):
                q = np.expm1(np.clip(o.quantiles[24:48], 0, np.log1p(MAX_MMH)))  # (24, 9) w mm/h
                for hh in range(24):
                    rows.append((code, (d + pd.Timedelta(hours=hh)).strftime("%Y-%m-%dT%H:%MZ"), *q[hh]))
        return rows

    # pomiar szybkości i dobór gęstości dni walidacyjnych do budżetu czasu
    probe = queries(test_days[:4])
    t0 = time.time()
    rows_cov = run(probe, True)
    t_cov = (time.time() - t0) / len(probe)
    t0 = time.time()
    rows_uni = run(probe, False)
    t_uni = (time.time() - t0) / len(probe)
    n_st = len(starts)
    left = budget_min * 60 - (time.time() - t_start) - 300
    need_test = (len(test_days) - 4) * n_st * (t_cov + t_uni)
    per_val_day = n_st * (t_cov + t_uni)
    stride = max(1, int(np.ceil(len(val_days) * per_val_day / max(left - need_test, 1))))
    log(f"TimesFM: {t_cov:.3f} s/szereg z NWP, {t_uni:.3f} s/szereg bez NWP; test ok. {need_test / 60:.0f} min; "
        f"walidacja co {stride}. dzień")
    if left - need_test < 600:
        log("TimesFM: za mało czasu na pełny test – wynik będzie częściowy")
    val_sel = val_days[::stride]

    rest_test = queries(test_days[4:])
    rest_val = queries(val_sel)
    for name, qs in (("walidacja", rest_val), ("test", rest_test)):
        for j in range(0, len(qs), 20 * n_st):
            if time.time() - t_start > budget_min * 60:
                log("TimesFM: budżet czasu wyczerpany")
                break
            part = qs[j:j + 20 * n_st]
            rows_cov += run(part, True)
            rows_uni += run(part, False)
            log(f"TimesFM {name}: {min(j + 20 * n_st, len(qs))}/{len(qs)} szeregów")
    cols = ["kod_stacji", "valid_time_utc"]
    a = pd.DataFrame(rows_cov, columns=cols + [f"tfm_nwp_q{int(x * 100)}" for x in DECILES])
    b = pd.DataFrame(rows_uni, columns=cols + [f"tfm_q{int(x * 100)}" for x in DECILES])
    out = a.merge(b, on=cols, how="outer").round(4)
    OUT.mkdir(exist_ok=True)
    out.to_csv(OUT / "etap4_pred_timesfm.csv.gz", index=False, compression="gzip")
    log(f"TimesFM: zapisano {len(out)} godzin -> wyniki/etap4_pred_timesfm.csv.gz "
        f"({(time.time() - t_start) / 60:.0f} min)")


# ====================================================================== raport
def prob_from_deciles(Q: np.ndarray, thr: np.ndarray | float) -> np.ndarray:
    """P(Y ≥ próg) z decyli: liniowa interpolacja dystrybuanty, poza zakresem 0,05 / 0,95 (dalej kalibracja)."""
    thr = np.broadcast_to(np.asarray(thr, float), (Q.shape[0],))
    F = np.empty(Q.shape[0])
    for i in range(Q.shape[0]):
        q = Q[i]
        if thr[i] <= q[0]:
            F[i] = 0.05 * thr[i] / q[0] if q[0] > 0 else 0.05
        elif thr[i] > q[-1]:
            F[i] = 0.95 + 0.05 * (1 - np.exp(-(thr[i] - q[-1]) / max(q[-1], 0.1)))
        else:
            F[i] = np.interp(thr[i], q, DECILES)
    return 1 - F


def run_raport() -> None:
    from sklearn.isotonic import IsotonicRegression

    df = prepare()
    df = df.join(climatology(df))
    keys = ["kod_stacji", "valid_time_utc"]
    have = {}
    for name in ("lstm", "timesfm"):
        p = OUT / f"etap4_pred_{name}.csv.gz"
        if p.exists():
            df = df.merge(pd.read_csv(p, dtype={"kod_stacji": str}), on=keys, how="left")
            qc = [c for c in df.columns if c.startswith(("tfm_", "lstm_q"))]
            df[qc] = df[qc].clip(lower=0, upper=MAX_MMH)
            have[name] = True
            log(f"wczytano {p.name}")
        else:
            log(f"brak {p.name} – pomijam")
    if not have:
        raise SystemExit("brak prognoz Etapu 4")

    models = {}  # nazwa -> dict(prob kolumny per próg, q50, q90, exc60, exc360)
    if "lstm" in have:
        models["LSTM"] = dict(p={t: f"lstm_p{t}" for t in THRESHOLDS}, q50="lstm_q50", q90="lstm_q90",
                              exc60="lstm_p_przekr_60", exc360="lstm_p_przekr_360", calib=True)
    if "timesfm" in have:
        for name, pref in (("TimesFM + NWP", "tfm_nwp_q"), ("TimesFM bez NWP", "tfm_q")):
            Q = df[[f"{pref}{int(x * 100)}" for x in DECILES]].to_numpy(float)
            okq = ~np.isnan(Q).any(axis=1)
            base = pref.rstrip("q")
            for t in THRESHOLDS:
                v = np.full(len(df), np.nan)
                v[okq] = prob_from_deciles(Q[okq], t)
                df[f"{base}p{t}"] = v
            v = np.full(len(df), np.nan)
            m = okq & df["pmaxtp60_p50"].notna().to_numpy()
            v[m] = prob_from_deciles(Q[m], df["pmaxtp60_p50"].to_numpy()[m])
            df[f"{base}p_przekr_60"] = v
            models[name] = dict(p={t: f"{base}p{t}" for t in THRESHOLDS}, q50=f"{pref}50", q90=f"{pref}90",
                                exc60=f"{base}p_przekr_60", exc360=None, calib=True)

    # wspólny zbiór oceny: godziny z pomiarem, dla których są prognozy wszystkich modeli Etapu 4
    ok = df["obs_mm"].notna()
    for mdl in models.values():
        ok &= df[mdl["q50"]].notna() | (df["okres"] == "trening")
    va, te_m = ok & (df["okres"] == "walidacja"), ok & (df["okres"] == "test")
    te = df[te_m].copy()
    days = te["t"].dt.strftime("%Y-%m-%d").values
    log(f"ocena: {va.sum()} godzin walidacji, {len(te)} godzin testu")

    # kalibracja izotoniczna na walidacji wszystkich prawdopodobieństw LSTM i TimesFM
    for name, mdl in models.items():
        cols = [(mdl["p"][t], (df["obs_mm"] >= t).astype(float)) for t in THRESHOLDS] if mdl["calib"] else []
        cols += [(mdl["exc60"], df["y_exc60"])]
        if mdl["exc360"]:
            cols += [(mdl["exc360"], df["y_exc360"])]
        for col, yv in cols:
            m = va & df[col].notna() & yv.notna()
            iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(df.loc[m, col], yv[m])
            df[col + "_kal"] = np.where(df[col].notna(), iso.predict(df[col].fillna(0)), np.nan)
            te[col + "_kal"] = df.loc[te.index, col + "_kal"]
            if col in mdl["p"].values():
                mdl["p"] = {t: (c + "_kal" if c == col else c) for t, c in mdl["p"].items()}
            if col == mdl["exc60"]:
                mdl["exc60"] = col + "_kal"
            if col == mdl["exc360"]:
                mdl["exc360"] = col + "_kal"

    # ------------------------------------------------ klasyfikatory opadu
    rows = []
    for subset, mask in (("wszystkie", np.ones(len(te), bool)), ("lotniska", (te["lotnisko"] != "").values)):
        sub, d = te[mask], days[mask]
        o = sub["obs_mm"].values
        for name, col in (("surowy ICON", "icon_mm"), ("surowy ECMWF", "ecmwf_mm")):
            p = sub[col].values
            m = ~np.isnan(p)
            rows.append({"zbior": subset, "model": name,
                         **{f"CSI_{t}": cat(p[m], o[m], t)["CSI"] for t in THRESHOLDS}})
        for name, mdl in models.items():
            r = {"zbior": subset, "model": name}
            for t in THRESHOLDS:
                c = mdl["p"][t]
                cut = tune_cutoff(df.loc[va, c].values, df.loc[va, "obs_mm"].values, t)
                prob = sub[c].values
                pred = np.where(prob >= cut, t, 0.0)
                cc = cat(pred, o, t)
                r[f"CSI_{t}"], r[f"POD_{t}"], r[f"FAR_{t}"] = cc["CSI"], cc["POD"], cc["FAR"]
                r[f"BSS_{t}"] = 1 - brier(prob, o, t) / brier(sub[f"klim_p{t}"].fillna(0).values, o, t)
                r[f"prog_{t}"] = cut
                if subset == "wszystkie" and t == 1.0:
                    r["CSI_1.0_od"], r["CSI_1.0_do"] = csi_ci(pred, o, t, d)
            rows.append(r)
    cls = pd.DataFrame(rows)

    # ------------------------------------------------ kwantyle
    o = te["obs_mm"].values
    wet = o >= 0.1
    q_rows = []
    for name, mdl in models.items():
        q50, q90 = te[mdl["q50"]].values, te[mdl["q90"]].values
        q_rows.append({"model": name, "pinball_q50": pinball(q50, o, 0.5), "pinball_q90": pinball(q90, o, 0.9),
                       "pokrycie_q90": float(np.mean(o <= q90)), "MAE_mediany": float(np.mean(np.abs(q50 - o))),
                       "pokrycie_q90_godz_z_opadem": float(np.mean((o <= q90)[wet]))})
    q_rows.append({"model": "klimatologia", "pinball_q50": pinball(te["klim_q50"].fillna(0).values, o, 0.5),
                   "pinball_q90": pinball(te["klim_q90"].fillna(0).values, o, 0.9),
                   "pokrycie_q90": float(np.mean(o <= te["klim_q90"].fillna(0).values)), "MAE_mediany": np.nan,
                   "pokrycie_q90_godz_z_opadem": np.nan})
    qdf = pd.DataFrame(q_rows)

    # ------------------------------------------------ przekroczenie PMAXTP
    ex_rows = []
    for dur, ycol, raw in (("60 min", "y_exc60", ("icon_mm", "pmaxtp60_p50")),
                           ("360 min", "y_exc360", None)):
        okd = te[ycol].notna().values
        yt = te.loc[okd, ycol].values
        trn = df[(df["okres"] == "trening") & df[ycol].notna()]
        clim = te.loc[okd, "kod_stacji"].map(trn.groupby("kod_stacji")[ycol].mean()).fillna(0).values
        bs_c = brier(clim, yt, 0.5)
        for name, mdl in models.items():
            col = mdl["exc60"] if dur == "60 min" else mdl["exc360"]
            if col is None:
                continue
            mv = va & df[ycol].notna()
            cut = best_cut(df.loc[mv, col].values, df.loc[mv, ycol].values)
            pt = te.loc[okd, col].values
            auc, ap = auc_scores(pt, yt)
            c = cat(np.where(pt >= cut, 1.0, 0.0), yt, 0.5)
            ex_rows.append({"czas": dur, "model": name, "zdarzen_test": int(yt.sum()), "ROC_AUC": auc, "PR_AUC": ap,
                            "BSS": 1 - brier(pt, yt, 0.5) / bs_c, "POD": c["POD"], "FAR": c["FAR"], "CSI": c["CSI"]})
    exdf = pd.DataFrame(ex_rows)

    met = pd.concat([cls.assign(czesc="klasyfikatory"), qdf.assign(czesc="kwantyle"),
                     exdf.assign(czesc="przekroczenie PMAXTP")], ignore_index=True)
    met.to_csv(OUT / "metryki_etap4.csv", index=False, float_format="%.4f")

    # ------------------------------------------------ porównanie z Etapami 2–3
    e3 = OUT / "metryki_etap3.csv"
    ref = pd.read_csv(e3) if e3.exists() else pd.DataFrame()
    L = ["# Etap 4 – LSTM i TimesFM: raport\n",
         f"Wygenerowano {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. Dane, podział i metryki jak w Etapach 2–3; "
         f"zbiór testowy 01–10.2026, {len(te)} godzin ze wszystkich {te['kod_stacji'].nunique()} stacji "
         f"(walidacja: {int(va.sum())} godzin).\n",
         "## 1. Opad godzinowy z wyprzedzeniem 24 h\n",
         "| Zbiór | Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | BSS ≥ 0,1 | BSS ≥ 1 | BSS ≥ 5 |",
         "|---|---|---:|---:|---:|---:|---:|---:|"]
    for subset in ("wszystkie", "lotniska"):
        for _, r in cls[cls["zbior"] == subset].iterrows():
            L.append(f"| {subset} | {r['model']} | {f2(r['CSI_0.1'])} | {f2(r['CSI_1.0'])} | {f2(r['CSI_5.0'])} | "
                     f"{f2(r.get('BSS_0.1'))} | {f2(r.get('BSS_1.0'))} | {f2(r.get('BSS_5.0'))} |")
        if len(ref):
            for _, r in ref[(ref["czesc"] == "klasyfikatory") & (ref["zbior"] == subset) &
                            ref["model"].isin(["XGBoost", "RandomForest"])].iterrows():
                L.append(f"| {subset} | {r['model']} (Etap 3) | {f2(r['CSI_0.1'])} | {f2(r['CSI_1.0'])} | "
                         f"{f2(r['CSI_5.0'])} | {f2(r['BSS_0.1'])} | {f2(r['BSS_1.0'])} | {f2(r['BSS_5.0'])} |")
    ci = cls.dropna(subset=["CSI_1.0_od"]) if "CSI_1.0_od" in cls else pd.DataFrame()
    if len(ci):
        L.append("\n95 % przedziały CSI ≥ 1 mm/h (bootstrap blokowy po dniach): " + "; ".join(
            f"{r['model']} {f2(r['CSI_1.0_od'])}–{f2(r['CSI_1.0_do'])}" for _, r in ci.iterrows()) +
                 ". Dla porównania Etap 3: XGBoost 0,19–0,26, RandomForest 0,18–0,26.")
    L += ["\nProgi decyzyjne wybrane na walidacji (maks. CSI). Modele Etapu 3 oceniane na pełnym zbiorze testowym; "
          "różnica zbiorów jest pomijalna, jeśli TimesFM objął cały test.\n",
          "## 2. Prognoza kwantylowa\n",
          "| Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) | Pokrycie q90 w godz. z opadem | MAE mediany |",
          "|---|---:|---:|---:|---:|---:|"]
    for _, r in qdf.iterrows():
        L.append(f"| {r['model']} | {r['pinball_q50']:.4f} | {r['pinball_q90']:.4f} | {f2(r['pokrycie_q90'])} | "
                 f"{f2(r['pokrycie_q90_godz_z_opadem'])} | {f2(r['MAE_mediany'])} |")
    if len(ref):
        for _, r in ref[ref["czesc"] == "kwantyle"].iterrows():
            if r["model"] != "klimatologia":
                L.append(f"| {r['model']} | {r['pinball_q50']:.4f} | {r['pinball_q90']:.4f} | "
                         f"{f2(r['pokrycie_q90'])} | — | — |")
    L += ["\n## 3. Przekroczenie deszczu miarodajnego (PMAXTP, AMP, p = 50 %)\n",
          "| Czas trwania | Prognoza | Zdarzeń w teście | ROC AUC | PR AUC | BSS | POD | FAR | CSI |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for _, r in exdf.iterrows():
        L.append(f"| {r['czas']} | {r['model']} | {r['zdarzen_test']} | {f2(r['ROC_AUC'])} | {r['PR_AUC']:.3f} | "
                 f"{f2(r['BSS'])} | {f2(r['POD'])} | {f2(r['FAR'])} | {f2(r['CSI'])} |")
    if len(ref):
        for _, r in ref[(ref["czesc"] == "przekroczenie PMAXTP") & (ref["model"] == "XGBoost przekroczenie")].iterrows():
            L.append(f"| {r['czas']} | XGBoost (Etap 3) | {int(r['zdarzen_test'])} | {f2(r['ROC_AUC'])} | "
                     f"{r['PR_AUC']:.3f} | {f2(r['BSS'])} | {f2(r['POD'])} | {f2(r['FAR'])} | {f2(r['CSI'])} |")
    L += ["\n## Uwagi metodyczne\n",
          "- LSTM: dwukierunkowy, 2 warstwy × 64, sekwencja godzin t-12 … t+12 z prognozami NWP jednego wydania, "
          "cechy stałe i osadzenie stacji; wszystkie wyjścia uczone razem, wczesne zatrzymanie na walidacji. "
          "Wszystkie prawdopodobieństwa kalibrowane izotonicznie na walidacji (klasyfikatory XGBoost i RandomForest "
          "z Etapów 2–3 były bez kalibracji, przekroczenia PMAXTP z kalibracją).",
          "- TimesFM 3.0 bez douczania (zero-shot), kontekst 512 h pomiarów kończący się o 23:00 UTC dnia D-1, "
          "doba docelowa D+1 (wyprzedzenie 25–48 h). Wariant „+ NWP” dostaje prognozy ICON i ECMWF jako "
          "współzmienne. Szereg w skali log(1 + mm); decyle przeliczone z powrotem na mm/h. Prawdopodobieństwa "
          "z decyli, kalibrowane izotonicznie na walidacji. Suma 6 h (360 min) nie wynika z decyli godzinowych, "
          "więc dla TimesFM liczono tylko przekroczenie 60 min.",
          "- Wagi TimesFM 3.0 mają licencję niekomercyjną (dopuszczalne badania naukowe).",
          "- Pliki: `wyniki/metryki_etap4.csv`, `wyniki/etap4_pred_lstm.csv.gz`, `wyniki/etap4_pred_timesfm.csv.gz`."]
    (OUT / "raport_etap4.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    log("raport -> wyniki/raport_etap4.md")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"lstm": run_lstm, "timesfm": run_timesfm, "raport": run_raport}.get(
        cmd, lambda: sys.exit("użycie: etap4_modele.py lstm | timesfm | raport"))()
