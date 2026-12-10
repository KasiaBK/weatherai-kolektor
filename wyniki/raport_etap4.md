# Etap 4 – LSTM i TimesFM: raport

Wygenerowano 2026-12-10 07:19 UTC. Dane, podział i metryki jak w Etapach 2–3; zbiór testowy 01–10.2026, 390167 godzin ze wszystkich 54 stacji (walidacja: 235840 godzin).

## 1. Opad godzinowy z wyprzedzeniem 24 h

| Zbiór | Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | BSS ≥ 0,1 | BSS ≥ 1 | BSS ≥ 5 |
|---|---|---:|---:|---:|---:|---:|---:|
| wszystkie | surowy ICON | 0.28 | 0.17 | 0.06 | — | — | — |
| wszystkie | surowy ECMWF | 0.27 | 0.18 | 0.03 | — | — | — |
| wszystkie | LSTM | 0.34 | 0.22 | 0.08 | 0.31 | 0.21 | 0.07 |
| wszystkie | TimesFM + NWP | 0.29 | 0.18 | 0.04 | 0.24 | 0.14 | 0.04 |
| wszystkie | TimesFM bez NWP | 0.07 | 0.00 | 0.00 | 0.02 | 0.02 | 0.03 |
| wszystkie | RandomForest (Etap 3) | 0.35 | 0.22 | 0.10 | 0.32 | 0.21 | 0.08 |
| wszystkie | XGBoost (Etap 3) | 0.35 | 0.22 | 0.07 | 0.32 | 0.21 | 0.08 |
| lotniska | surowy ICON | 0.27 | 0.17 | 0.04 | — | — | — |
| lotniska | surowy ECMWF | 0.26 | 0.18 | 0.01 | — | — | — |
| lotniska | LSTM | 0.33 | 0.22 | 0.07 | 0.31 | 0.22 | 0.06 |
| lotniska | TimesFM + NWP | 0.27 | 0.16 | 0.03 | 0.23 | 0.12 | 0.04 |
| lotniska | TimesFM bez NWP | 0.07 | 0.00 | 0.00 | 0.02 | 0.02 | 0.03 |
| lotniska | RandomForest (Etap 3) | 0.34 | 0.22 | 0.08 | 0.32 | 0.22 | 0.08 |
| lotniska | XGBoost (Etap 3) | 0.34 | 0.22 | 0.09 | 0.32 | 0.22 | 0.09 |

95 % przedziały CSI ≥ 1 mm/h (bootstrap blokowy po dniach): LSTM 0.17–0.26; TimesFM + NWP 0.15–0.21; TimesFM bez NWP 0.00–0.00. Dla porównania Etap 3: XGBoost 0,19–0,26, RandomForest 0,18–0,26.

Progi decyzyjne wybrane na walidacji (maks. CSI). Modele Etapu 3 oceniane na pełnym zbiorze testowym; różnica zbiorów jest pomijalna, jeśli TimesFM objął cały test.

## 2. Prognoza kwantylowa

| Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) | Pokrycie q90 w godz. z opadem | MAE mediany |
|---|---:|---:|---:|---:|---:|
| LSTM | 0.0272 | 0.0328 | 0.97 | 0.54 | 0.05 |
| TimesFM + NWP | 0.0291 | 0.0447 | 0.96 | 0.46 | 0.06 |
| TimesFM bez NWP | 0.0302 | 0.0651 | 0.94 | 0.13 | 0.06 |
| klimatologia | 0.0288 | 0.0528 | 0.94 | — | — |
| dwuczęściowy (Etap 3) | 0.0271 | 0.0327 | 0.97 | — | — |
| XGBoost kwantylowy (Etap 2) | 0.0274 | 0.0328 | 0.97 | — | — |

## 3. Przekroczenie deszczu miarodajnego (PMAXTP, AMP, p = 50 %)

| Czas trwania | Prognoza | Zdarzeń w teście | ROC AUC | PR AUC | BSS | POD | FAR | CSI |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 60 min | LSTM | 37 | 0.96 | 0.012 | 0.01 | 0.22 | 0.97 | 0.02 |
| 60 min | TimesFM + NWP | 37 | 0.80 | 0.001 | 0.00 | 0.19 | 1.00 | 0.00 |
| 60 min | TimesFM bez NWP | 37 | 0.50 | 0.000 | 0.00 | 1.00 | 1.00 | 0.00 |
| 360 min | LSTM | 213 | 0.98 | 0.130 | 0.06 | 0.44 | 0.80 | 0.16 |
| 60 min | XGBoost (Etap 3) | 37 | 0.91 | 0.009 | 0.00 | 0.11 | 0.97 | 0.02 |
| 360 min | XGBoost (Etap 3) | 213 | 0.97 | 0.157 | 0.08 | 0.48 | 0.74 | 0.20 |

## Uwagi metodyczne

- LSTM: dwukierunkowy, 2 warstwy × 64, sekwencja godzin t-12 … t+12 z prognozami NWP jednego wydania, cechy stałe i osadzenie stacji; wszystkie wyjścia uczone razem, wczesne zatrzymanie na walidacji. Wszystkie prawdopodobieństwa kalibrowane izotonicznie na walidacji (klasyfikatory XGBoost i RandomForest z Etapów 2–3 były bez kalibracji, przekroczenia PMAXTP z kalibracją).
- TimesFM 3.0 bez douczania (zero-shot), kontekst 512 h pomiarów kończący się o 23:00 UTC dnia D-1, doba docelowa D+1 (wyprzedzenie 25–48 h). Wariant „+ NWP” dostaje prognozy ICON i ECMWF jako współzmienne. Szereg w skali log(1 + mm); decyle przeliczone z powrotem na mm/h. Prawdopodobieństwa z decyli, kalibrowane izotonicznie na walidacji. Suma 6 h (360 min) nie wynika z decyli godzinowych, więc dla TimesFM liczono tylko przekroczenie 60 min.
- Wagi TimesFM 3.0 mają licencję niekomercyjną (dopuszczalne badania naukowe).
- Pliki: `wyniki/metryki_etap4.csv`, `wyniki/etap4_pred_lstm.csv.gz`, `wyniki/etap4_pred_timesfm.csv.gz`.
