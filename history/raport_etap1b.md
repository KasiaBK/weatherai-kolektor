# Etap 1b – zbiór godzinowy (natężenie opadu, wyprzedzenie 24 h): raport

Wygenerowano 2026-12-06 22:36 UTC. Okres 2024-01-01 – 2026-11-01. Obserwacje: telemetria IMGW (datastore), natężenie godzinowe = suma 6 wartości 10-minutowych; prognozy: Open-Meteo Previous Runs `previous_day1` (wydane ok. 24–47 h wcześniej).

## Strefa czasowa telemetrii

- przesunięcie +0 h: MAE sum 6 h względem WO6G = 0.021 mm (N = 48851)
- przesunięcie -1 h: MAE sum 6 h względem WO6G = 0.116 mm (N = 48845)
- przesunięcie -2 h: MAE sum 6 h względem WO6G = 0.211 mm (N = 48852)

**Przyjęto przesunięcie +0 h** (czas w zbiorze = UTC, koniec godziny).

Braki archiwów: 2026-11: brak archiwum; 2026-12: brak archiwum

## Obserwacje

- Stacje: 57 (z lotniskiem: 12).
- Godzin z kompletem 6 wartości 10-min: 1344283 z 1347675 (99.7 %).
- Godzin z opadem ≥ 0,1 mm: 8.0 %.
- Natężenie w godzinach z opadem [mm/h]: mediana 0.30, p90 1.80, p99 7.00, maks. 88.30.
- Szczyt 10-minutowy (przeliczony na mm/h): p99 22.20, maks. 130.80.
- Godzin oznaczonych jako ryzyko śniegu w deszczomierzu (T < 1 °C, z opadem): 13075.

Spójność: suma z 10 min vs opad godzinowy IMGW (B00606S): MAE 0.000 mm, N = 1344283.

## Surowy NWP – opad godzinowy, wyprzedzenie 24 h

### wszystkie stacje

| Model | N | Próg [mm/h] | POD | FAR | CSI | Bias częstości | MAE [mm/h] | Błąd średni [mm/h] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| icon | 1321151 | 0.1 (zdarzeń: 103879) | 0.58 | 0.59 | 0.32 | 1.39 | 0.09 | 0.00 |
|  |  | 1.0 (zdarzeń: 22674) | 0.31 | 0.69 | 0.18 | 1.02 |  |  |
|  |  | 5.0 (zdarzeń: 2087) | 0.06 | 0.90 | 0.04 | 0.62 |  |  |
| ecmwf | 1301552 | 0.1 (zdarzeń: 101266) | 0.68 | 0.63 | 0.31 | 1.84 | 0.09 | 0.01 |
|  |  | 1.0 (zdarzeń: 22321) | 0.31 | 0.69 | 0.18 | 1.02 |  |  |
|  |  | 5.0 (zdarzeń: 2087) | 0.02 | 0.86 | 0.02 | 0.15 |  |  |
| gfs | 288990 | 0.1 (zdarzeń: 21699) | 0.61 | 0.66 | 0.28 | 1.79 | 0.09 | 0.01 |
|  |  | 1.0 (zdarzeń: 4664) | 0.29 | 0.73 | 0.16 | 1.06 |  |  |
|  |  | 5.0 (zdarzeń: 457) | 0.06 | 0.85 | 0.04 | 0.37 |  |  |
| ukmo | 194590 | 0.1 (zdarzeń: 14189) | 0.61 | 0.65 | 0.29 | 1.73 | 0.08 | 0.01 |
|  |  | 1.0 (zdarzeń: 3007) | 0.30 | 0.74 | 0.16 | 1.15 |  |  |
|  |  | 5.0 (zdarzeń: 267) | 0.05 | 0.91 | 0.03 | 0.61 |  |  |

### stacje lotniskowe

| Model | N | Próg [mm/h] | POD | FAR | CSI | Bias częstości | MAE [mm/h] | Błąd średni [mm/h] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| icon | 288990 | 0.1 (zdarzeń: 21699) | 0.60 | 0.61 | 0.31 | 1.53 | 0.08 | 0.01 |
|  |  | 1.0 (zdarzeń: 4664) | 0.32 | 0.70 | 0.19 | 1.06 |  |  |
|  |  | 5.0 (zdarzeń: 457) | 0.04 | 0.92 | 0.03 | 0.54 |  |  |
| ecmwf | 284557 | 0.1 (zdarzeń: 21151) | 0.68 | 0.64 | 0.31 | 1.87 | 0.09 | 0.01 |
|  |  | 1.0 (zdarzeń: 4589) | 0.32 | 0.70 | 0.18 | 1.07 |  |  |
|  |  | 5.0 (zdarzeń: 457) | 0.02 | 0.91 | 0.01 | 0.19 |  |  |
| gfs | 288990 | 0.1 (zdarzeń: 21699) | 0.61 | 0.66 | 0.28 | 1.79 | 0.09 | 0.01 |
|  |  | 1.0 (zdarzeń: 4664) | 0.29 | 0.73 | 0.16 | 1.06 |  |  |
|  |  | 5.0 (zdarzeń: 457) | 0.06 | 0.85 | 0.04 | 0.37 |  |  |
| ukmo | 194590 | 0.1 (zdarzeń: 14189) | 0.61 | 0.65 | 0.29 | 1.73 | 0.08 | 0.01 |
|  |  | 1.0 (zdarzeń: 3007) | 0.30 | 0.74 | 0.16 | 1.15 |  |  |
|  |  | 5.0 (zdarzeń: 267) | 0.05 | 0.91 | 0.03 | 0.61 |  |  |

Uwaga: GFS i UKMO są dostępne tylko dla 12 stacji z Etapu 1a, ICON i ECMWF dla wszystkich.

## Stacje

| Stacja | Kod | Lotnisko | Godzin z pomiarem | Udział godzin z opadem | p99 natężenia [mm/h] |
|---|---|---|---:|---:|---:|
| BARWICE | 353160213 | — | 8768 | 6.5 % | 7.00 |
| BIAŁYSTOK | 353230295 | — | 24500 | 8.6 % | 5.20 |
| CHOJNICE | 353170235 | — | 23456 | 8.5 % | 5.30 |
| CZĘSTOCHOWA | 350190550 | — | 24695 | 9.4 % | 6.90 |
| ELBLĄG-MILEJEWO | 354190160 | — | 24819 | 10.2 % | 7.00 |
| GDAŃSK-ŚWIBNO | 354180155 | EPGD (30.8 km) | 24169 | 7.4 % | 8.60 |
| GORZÓW WIELKOPOLSKI | 352150300 | — | 24660 | 6.9 % | 5.50 |
| HEL | 354180135 | — | 24785 | 8.6 % | 6.70 |
| JELENIA GÓRA | 350150500 | — | 24693 | 8.8 % | 9.30 |
| KALISZ | 351180435 | — | 24808 | 7.0 % | 7.40 |
| KATOWICE-MUCHOWIEC | 350190560 | EPKT (26.7 km) | 24789 | 8.7 % | 7.70 |
| KIELCE-SUKÓW | 350200570 | — | 24780 | 8.3 % | 6.80 |
| KOSZALIN | 354160105 | — | 24811 | 9.5 % | 6.20 |
| KOZIENICE | 351210488 | EPRA (30.1 km) | 24809 | 7.5 % | 7.30 |
| KOŁO-RADOSZEWICE | 352180345 | — | 24790 | 7.1 % | 7.00 |
| KOŁOBRZEG-DŹWIRZYNO | 354150100 | — | 24657 | 8.5 % | 6.10 |
| KRAKÓW-BALICE | 350190566 | EPKK (0.1 km) | 24699 | 8.0 % | 7.30 |
| KWIDZYN | 353180255 | — | 21099 | 10.0 % | 6.50 |
| KĘTRZYN | 354210185 | — | 24769 | 9.0 % | 7.70 |
| KŁODZKO | 350160520 | — | 24799 | 6.9 % | 6.80 |
| LEGNICA | 351160415 | — | 24663 | 6.4 % | 8.50 |
| LESZNO | 351160418 | — | 24710 | 6.8 % | 9.10 |
| LUBLIN-RADAWIEC | 351220495 | EPLB (22.5 km) | 24041 | 8.6 % | 5.70 |
| LĘBORK | 354170125 | — | 24655 | 12.1 % | 5.60 |
| MIKOŁAJKI | 353210280 | — | 23489 | 7.4 % | 8.60 |
| MŁAWA | 353200270 | — | 24666 | 7.9 % | 6.90 |
| OLSZTYN | 353200272 | — | 24763 | 9.1 % | 7.00 |
| OPOLE | 350170530 | — | 24463 | 7.1 % | 5.90 |
| OSTROŁĘKA | 353210285 | — | 24641 | 8.3 % | 8.40 |
| PIŁA | 353160230 | — | 24813 | 7.9 % | 6.00 |
| POZNAŃ-ŁAWICA | 352160330 | EPPO (0.0 km) | 24627 | 6.7 % | 7.90 |
| PŁOCK | 352190360 | — | 24689 | 6.5 % | 7.80 |
| RACIBÓRZ | 350180540 | — | 24678 | 6.9 % | 9.60 |
| RESKO-SMÓLSKO | 353150210 | — | 24779 | 8.2 % | 6.30 |
| RZESZÓW-JASIONKA | 350220580 | EPRZ (1.2 km) | 24394 | 7.7 % | 5.90 |
| SANDOMIERZ | 350210585 | — | 24794 | 7.5 % | 5.80 |
| SIEDLCE | 352220385 | — | 24734 | 7.7 % | 5.80 |
| SULEJÓW | 351190469 | — | 24518 | 7.2 % | 7.10 |
| SUWAŁKI | 354220195 | — | 24774 | 9.1 % | 5.00 |
| SZCZECIN | 353140205 | EPSC (28.0 km) | 24812 | 7.6 % | 6.10 |
| SZCZECINEK | 353160215 | — | 0 | 0.0 % | — |
| SŁUBICE | 352140310 | — | 24781 | 7.3 % | 8.10 |
| TARNÓW | 350200575 | — | 24436 | 9.2 % | 6.40 |
| TERESPOL | 352230399 | — | 24773 | 7.1 % | 5.70 |
| TORUŃ | 353180250 | — | 24803 | 7.7 % | 6.50 |
| USTKA | 354160115 | — | 23340 | 8.6 % | 6.20 |
| WARSZAWA-OKĘCIE | 352200375 | EPWA (0.0 km), EPMO (38.8 km) | 24491 | 7.4 % | 5.90 |
| WIELUŃ | 351180455 | — | 24345 | 7.8 % | 7.40 |
| WROCŁAW | 351160425 | — | 24820 | 7.9 % | 6.80 |
| WROCŁAW-STRACHOWICE | 351160424 | EPWR (0.0 km) | 24749 | 6.8 % | 8.20 |
| WŁODAWA | 351230497 | — | 24777 | 7.3 % | 7.20 |
| ZAMOŚĆ | 350230595 | — | 24636 | 7.8 % | 6.90 |
| ZIELONA GÓRA | 351150400 | EPZG (28.9 km) | 24781 | 8.3 % | 6.20 |
| ŁEBA | 354170120 | — | 24499 | 8.3 % | 6.00 |
| ŁÓDŹ-LUBLINEK | 351190465 | EPLL (1.1 km) | 23921 | 7.4 % | 6.70 |
| ŚNIEŻKA | 350150510 | — | 11317 | 9.7 % | 8.00 |
| ŚWINOUJŚCIE | 353140200 | — | 24756 | 8.2 % | 6.60 |

## Pliki

- `history/zbior_1h_lead24.csv.gz` – stacja × godzina: prognozy modeli wydane ok. 24 h wcześniej, obserwowany opad godzinowy (`obs_mm` = natężenie w mm/h), liczba wartości 10-min (`obs_n10`), szczyt 10-min w mm/h, opad godzinowy wg IMGW, temperatura, flaga ryzyka śniegu, kolumna `lotnisko`.
- `history/prognozy_previous_runs/` – surowe prognozy godzinowe (uzupełnione o nowe stacje).

Dane telemetryczne IMGW nie są weryfikowane przez IMGW – wartości > 30 mm / 10 min odrzucono. 1 mm/h ≈ 2,78 l/(s·ha). Źródła: IMGW-PIB (dane publiczne), Open-Meteo (CC BY 4.0).
