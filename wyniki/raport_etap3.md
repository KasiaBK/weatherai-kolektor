# Etap 3 – RandomForest, przekroczenie deszczu miarodajnego, model dwuczęściowy: raport

Wygenerowano 2026-12-08 22:31 UTC. Dane, podział i cechy jak w Etapie 2; zbiór testowy 01–10.2026.

## 1. RandomForest a XGBoost i surowy NWP (opad godzinowy, 24 h)

| Zbiór | Model | CSI ≥ 0,1 | CSI ≥ 1 | CSI ≥ 5 | BSS ≥ 0,1 | BSS ≥ 1 | BSS ≥ 5 |
|---|---|---:|---:|---:|---:|---:|---:|
| wszystkie | surowy ICON | 0.28 | 0.17 | 0.06 | — | — | — |
| wszystkie | surowy ECMWF | 0.27 | 0.18 | 0.03 | — | — | — |
| wszystkie | RandomForest | 0.35 | 0.22 | 0.10 | 0.32 | 0.21 | 0.08 |
| wszystkie | XGBoost | 0.35 | 0.22 | 0.07 | 0.32 | 0.21 | 0.08 |
| lotniska | surowy ICON | 0.27 | 0.17 | 0.04 | — | — | — |
| lotniska | surowy ECMWF | 0.26 | 0.18 | 0.01 | — | — | — |
| lotniska | RandomForest | 0.34 | 0.22 | 0.08 | 0.32 | 0.22 | 0.08 |
| lotniska | XGBoost | 0.34 | 0.22 | 0.09 | 0.32 | 0.22 | 0.09 |

95 % przedziały CSI ≥ 1 mm/h (bootstrap blokowy po dniach): RandomForest 0.18–0.26; XGBoost 0.19–0.26.

BSS: Brier Skill Score względem klimatologii stacji × miesiąca × godziny (0 = jak klimatologia).

Najważniejsze cechy RandomForest (P ≥ 5 mm/h): ecmwf_mm_okno5 (0.106), icon_mm_okno5 (0.079), dzien_cos (0.077), nwp_srednia (0.067), ecmwf_mm_m1 (0.064), dzien_sin (0.059).

## 2. Przekroczenie deszczu miarodajnego (PMAXTP, AMP, p = 50 %)

Cel: godzina (60 min) lub suma 6 h (360 min) ≥ progu atlasu dla danej stacji. Zdarzenia rzadkie, więc główne metryki to ROC AUC (zdolność rozróżniania, 0,5 = losowo) i PR AUC (średnia precyzja; losowy model ma PR AUC równe udziałowi zdarzeń).

| Czas trwania | Prognoza | Zdarzeń (trening / test) | ROC AUC | PR AUC | BSS | POD | FAR | CSI |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 60 min | XGBoost przekroczenie | 109 / 37 | 0.91 | 0.009 | 0.00 | 0.11 | 0.97 | 0.02 |
| 60 min | surowy ICON ≥ próg | 109 / 37 | 0.77 | 0.011 | — | 0.03 | 0.97 | 0.01 |
| 60 min | surowy ECMWF ≥ próg | 109 / 37 | 0.86 | 0.010 | — | 0.00 | — | 0.00 |
| 60 min | klimatologia stacji | 109 / 37 | 0.61 | 0.000 | 0.00 | — | — | — |
| 360 min | XGBoost przekroczenie | 478 / 213 | 0.97 | 0.157 | 0.08 | 0.48 | 0.74 | 0.20 |
| 360 min | surowy ICON ≥ próg | 478 / 213 | 0.92 | 0.097 | — | 0.16 | 0.83 | 0.09 |
| 360 min | surowy ECMWF ≥ próg | 478 / 213 | 0.94 | 0.194 | — | 0.07 | 0.55 | 0.06 |
| 360 min | klimatologia stacji | 478 / 213 | 0.61 | 0.001 | 0.00 | — | — | — |

Udział godzin-zdarzeń w teście (poziom PR AUC losowego modelu): 60 min 0.00009, 360 min 0.00055.
Prawdopodobieństwa modelu przekroczeń są skalibrowane izotonicznie na walidacji. Zdarzenia sąsiednich godzin i stacji nie są niezależne, a próba jest mała, więc wyniki są orientacyjne.

## 3. Prognoza kwantylowa: model dwuczęściowy

| Model | Pinball q50 | Pinball q90 | Pokrycie q90 (oczek. 0,90) |
|---|---:|---:|---:|
| dwuczęściowy (Etap 3) | 0.0271 | 0.0327 | 0.97 |
| XGBoost kwantylowy (Etap 2) | 0.0274 | 0.0328 | 0.97 |
| klimatologia | 0.0288 | 0.0528 | 0.94 |

Pokrycie warunkowego kwantyla 90 % (natężenie pod warunkiem opadu) w godzinach z opadem: 0.89 (oczekiwane 0,90). Bezwarunkowy kwantyl 90 % nie powinien obejmować 90 % godzin z opadem, tylko 90 % wszystkich godzin; dla scenariusza „jeśli będzie padać” właściwa jest wersja warunkowa.

## Pliki

- `wyniki/metryki_etap3.csv`, `wyniki/predykcje_test_etap3.csv.gz` (prawdopodobieństwa RF, prawdopodobieństwa przekroczenia PMAXTP, kwantyle modelu dwuczęściowego dla zbioru testowego).
