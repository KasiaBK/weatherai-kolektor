# Etap 2 – linie bazowe, SARIMAX i XGBoost: raport

Wygenerowano 2026-12-08 22:06 UTC. Cel: godzinowe natężenie opadu [mm/h], prognozy NWP wydane ok. 24–47 h wcześniej (Open-Meteo `previous_day1`). 54 stacji z Etapu 1c.

| Okres | Od | Do | Godzin z pomiarem |
|---|---|---|---:|
| trening | 2024-01-01 | 2025-06-30 | 698191 |
| walidacja | 2025-07-01 | 2025-12-31 | 235840 |
| test | 2026-01-01 | 2026-10-31 | 390167 |

Progi decyzyjne klasyfikatora XGBoost (z walidacji, maks. CSI): P(≥0.1) ≥ 0.275, P(≥1.0) ≥ 0.200, P(≥5.0) ≥ 0.050.

## Wyniki na zbiorze testowym (2026) – wszystkie stacje

| Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | POD ≥ 1 | FAR ≥ 1 | Bias częst. ≥ 1 | Brier ≥ 1 | MAE [mm/h] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| surowy ICON | 0.28 | 0.17 | 0.06 | 0.28 | 0.70 | 0.95 | 0.0222 | 0.08 |
| surowy ECMWF | 0.27 | 0.18 | 0.03 | 0.30 | 0.71 | 1.02 | 0.0227 | 0.09 |
| persystencja 24 h | 0.06 | 0.01 | 0.00 | 0.03 | 0.97 | 1.00 | 0.0312 | 0.11 |
| SARIMAX | 0.31 | 0.02 | 0.00 | 0.03 | 0.39 | 0.04 | 0.0159 | 0.07 |
| XGBoost mediana | 0.17 | 0.07 | 0.00 | 0.07 | 0.29 | 0.10 | 0.0153 | 0.05 |
| XGBoost klasyfikator | 0.35 | 0.22 | 0.07 | 0.39 | 0.65 | 1.11 | 0.0127 | — |
| klimatologia | — | — | — | — | — | — | 0.0161 | — |

Brier Skill Score klasyfikatora XGBoost względem klimatologii: ≥ 0,1 mm/h 0.32, ≥ 1 mm/h 0.21, ≥ 5 mm/h 0.08 (0 = jak klimatologia, 1 = idealnie). Liczba godzin z opadem ≥ 5 mm/h w teście: 603.

## Wyniki na zbiorze testowym (2026) – stacje lotniskowe

| Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | POD ≥ 1 | FAR ≥ 1 | Bias częst. ≥ 1 | Brier ≥ 1 | MAE [mm/h] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| surowy ICON | 0.27 | 0.17 | 0.04 | 0.28 | 0.71 | 0.95 | 0.0213 | 0.08 |
| surowy ECMWF | 0.26 | 0.18 | 0.01 | 0.30 | 0.70 | 1.00 | 0.0215 | 0.08 |
| persystencja 24 h | 0.05 | 0.01 | 0.00 | 0.02 | 0.98 | 1.00 | 0.0300 | 0.11 |
| SARIMAX | 0.30 | 0.02 | 0.00 | 0.02 | 0.39 | 0.03 | 0.0152 | 0.07 |
| XGBoost mediana | 0.20 | 0.11 | 0.00 | 0.11 | 0.25 | 0.15 | 0.0141 | 0.05 |
| XGBoost klasyfikator | 0.34 | 0.22 | 0.09 | 0.37 | 0.64 | 1.01 | 0.0120 | — |
| klimatologia | — | — | — | — | — | — | 0.0154 | — |

Brier Skill Score klasyfikatora XGBoost względem klimatologii: ≥ 0,1 mm/h 0.32, ≥ 1 mm/h 0.22, ≥ 5 mm/h 0.09 (0 = jak klimatologia, 1 = idealnie). Liczba godzin z opadem ≥ 5 mm/h w teście: 131.

## Przedziały ufności CSI (≥ 1 mm/h, wszystkie stacje)

95 % przedział z bootstrapu blokowego po dniach (300 powtórzeń):

- surowy ICON: 0.14 – 0.21
- surowy ECMWF: 0.14 – 0.21
- SARIMAX: 0.01 – 0.04
- XGBoost klasyfikator: 0.19 – 0.27

## Prognoza kwantylowa

| Zbiór | Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) | Pokrycie q90 w godzinach z opadem |
|---|---|---:|---:|---:|---:|
| wszystkie | XGBoost | 0.0274 | 0.0328 | 0.97 | 0.50 |
| wszystkie | klimatologia | 0.0288 | 0.0528 | 0.94 | 0.09 |
| lotniska | XGBoost | 0.0258 | 0.0317 | 0.97 | 0.50 |
| lotniska | klimatologia | 0.0275 | 0.0502 | 0.94 | 0.07 |

## Przekroczenie deszczu miarodajnego (PMAXTP, 60 min, p = 50 %, AMP)

| Prognoza | Godzin z przekroczeniem w teście | Trafione | Fałszywe alarmy |
|---|---:|---:|---:|
| surowy ICON | 37 | 1 | 35 |
| surowy ECMWF | 37 | 0 | 0 |
| XGBoost p90 | 37 | 0 | 0 |
| XGBoost P(≥5 mm/h) ≥ 0.05 | 37 | 15 | 2000 |

Godzina zegarowa zaniża maksimum 60-minutowe z okna ruchomego, więc liczba przekroczeń jest dolnym oszacowaniem.

## Najważniejsze cechy XGBoost (regresja kwantylowa)

| Cecha | Ważność |
|---|---:|
| nwp_srednia | 0.186 |
| ecmwf_mm_okno5 | 0.069 |
| ecmwf_mm_m1 | 0.066 |
| ecmwf_mm | 0.063 |
| icon_mm | 0.061 |
| icon_mm_okno5 | 0.060 |
| icon_mm_m1 | 0.050 |
| dzien_cos | 0.044 |
| nwp_rozrzut | 0.038 |
| obs_lag48 | 0.035 |

## Uwagi metodyczne

- SARIMAX(1,0,1) na log(1 + opad) per stacja; składnik ARMA po 24 krokach jest znikomy (phi^24, w logu), więc prognoza na 24 h to praktycznie regresja liniowa na prognozach NWP.
- Cechy XGBoost zawierają tylko informacje dostępne w chwili wydania prognozy: prognozy NWP dla godziny docelowej i sąsiednich, pomiar sprzed 48 h, porę dnia i roku, położenie stacji. Temperatura zmierzona w godzinie docelowej nie jest używana (wyciek informacji).
- GFS i UKMO są dostępne tylko dla 12 stacji lotniskowych; XGBoost traktuje ich brak jako brak danych.
- Pliki: `wyniki/metryki_etap2.csv`, `wyniki/xgb_waznosc_cech.csv`, `wyniki/predykcje_test.csv.gz`.
