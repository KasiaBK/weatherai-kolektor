# Etap 1 – zbiór historyczny: raport

Wygenerowano 2026-12-06 17:21 UTC. Okres 2024-01-01 – 2026-11-30. Cel: suma opadu za 6 h (WO6G z archiwum SYNOP IMGW), próg „pada” = 0.1 mm / 6 h.

## Stacje

| Stacja SYNOP | Kod | Lotniska (odległość) | Terminy z pomiarem | Braki | Udział okien z opadem |
|---|---|---|---:|---:|---:|
| WARSZAWA-OKĘCIE | 352200375 | EPWA (0.0 km), EPMO (38.8 km) | 4260 | 0 | 17.4 % |
| POZNAŃ-ŁAWICA | 352160330 | EPPO (0.0 km) | 4260 | 0 | 17.7 % |
| WROCŁAW-STRACHOWICE | 351160424 | EPWR (0.0 km) | 4260 | 0 | 17.2 % |
| KRAKÓW-BALICE | 350190566 | EPKK (0.1 km) | 4260 | 0 | 20.0 % |
| ŁÓDŹ-LUBLINEK | 351190465 | EPLL (1.1 km) | 4260 | 0 | 18.7 % |
| RZESZÓW-JASIONKA | 350220580 | EPRZ (1.2 km) | 4260 | 0 | 19.4 % |
| LUBLIN-RADAWIEC | 351220495 | EPLB (22.5 km) | 4260 | 0 | 18.7 % |
| KATOWICE-MUCHOWIEC | 350190560 | EPKT (26.7 km) | 4259 | 1 | 19.6 % |
| SZCZECIN | 353140205 | EPSC (28.0 km) | 4260 | 0 | 17.5 % |
| ZIELONA GÓRA | 351150400 | EPZG (28.9 km) | 4252 | 0 | 18.9 % |
| KOZIENICE | 351210488 | EPRA (30.1 km) | 4252 | 0 | 18.1 % |
| GDAŃSK-ŚWIBNO | 354180155 | EPGD (30.8 km) | 4252 | 0 | 17.1 % |

Dostępność WO6G wg terminu (UTC): 00: 12773/12774, 06: 12774/12774, 12: 12774/12774, 18: 12774/12774

## Surowy NWP – wszystkie stacje, wszystkie sezony

Pary prognoza–obserwacja, w których są wartości wszystkich modeli (porównanie na tych samych oknach). lead_day k = prognoza wydana ok. k dób przed oknem (Previous Runs `previous_day{k}`; 0 = najświeższy przebieg).

| Model | Lead [doby] | N | POD | FAR | CSI | Bias częstości | MAE [mm] | RMSE [mm] | Błąd średni [mm] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| icon | 0 | 49007 | 0.83 | 0.37 | 0.55 | 1.32 | 0.31 | 1.32 | 0.06 |
| icon | 1 | 34199 | 0.75 | 0.41 | 0.49 | 1.28 | 0.35 | 1.46 | 0.03 |
| icon | 2 | 31535 | 0.72 | 0.49 | 0.42 | 1.42 | 0.41 | 1.72 | 0.02 |
| icon | 3 | 29040 | 0.68 | 0.54 | 0.38 | 1.48 | 0.49 | 1.88 | 0.02 |
| icon | 4 | 30924 | 0.59 | 0.58 | 0.32 | 1.41 | 0.53 | 1.94 | 0.01 |
| icon | 5 | 30959 | 0.46 | 0.66 | 0.24 | 1.33 | 0.53 | 1.85 | 0.04 |
| icon | 6 | 33491 | 0.40 | 0.71 | 0.20 | 1.38 | 0.61 | 2.07 | 0.03 |
| ecmwf | 0 | 49007 | 0.85 | 0.45 | 0.50 | 1.57 | 0.36 | 1.38 | 0.10 |
| ecmwf | 1 | 34199 | 0.80 | 0.44 | 0.49 | 1.44 | 0.35 | 1.36 | 0.06 |
| ecmwf | 2 | 31535 | 0.73 | 0.49 | 0.43 | 1.42 | 0.41 | 1.58 | 0.04 |
| ecmwf | 3 | 29040 | 0.68 | 0.53 | 0.38 | 1.47 | 0.48 | 1.74 | 0.05 |
| ecmwf | 4 | 30924 | 0.61 | 0.58 | 0.33 | 1.46 | 0.52 | 1.85 | 0.06 |
| ecmwf | 5 | 30959 | 0.55 | 0.64 | 0.28 | 1.50 | 0.52 | 1.86 | 0.05 |
| ecmwf | 6 | 33491 | 0.53 | 0.70 | 0.24 | 1.77 | 0.60 | 1.91 | 0.06 |
| gfs | 0 | 49007 | 0.83 | 0.46 | 0.49 | 1.55 | 0.37 | 1.51 | 0.07 |
| gfs | 1 | 34199 | 0.79 | 0.47 | 0.46 | 1.50 | 0.36 | 1.41 | 0.02 |
| gfs | 2 | 31535 | 0.72 | 0.51 | 0.41 | 1.47 | 0.42 | 1.64 | -0.01 |
| gfs | 3 | 29040 | 0.66 | 0.56 | 0.36 | 1.51 | 0.49 | 1.92 | 0.01 |
| gfs | 4 | 30924 | 0.59 | 0.61 | 0.31 | 1.50 | 0.51 | 1.89 | -0.02 |
| gfs | 5 | 30959 | 0.44 | 0.63 | 0.25 | 1.19 | 0.39 | 1.61 | -0.15 |
| gfs | 6 | 33491 | 0.36 | 0.67 | 0.21 | 1.10 | 0.43 | 1.73 | -0.20 |
| ukmo | 0 | 49007 | 0.85 | 0.44 | 0.51 | 1.51 | 0.35 | 1.47 | 0.08 |
| ukmo | 1 | 34199 | 0.79 | 0.47 | 0.46 | 1.50 | 0.39 | 1.59 | 0.06 |
| ukmo | 2 | 31535 | 0.67 | 0.50 | 0.40 | 1.34 | 0.43 | 1.74 | 0.01 |
| ukmo | 3 | 29040 | 0.62 | 0.54 | 0.36 | 1.35 | 0.52 | 2.01 | 0.05 |
| ukmo | 4 | 30924 | 0.56 | 0.58 | 0.31 | 1.34 | 0.55 | 2.01 | 0.05 |
| ukmo | 5 | 30959 | 0.45 | 0.66 | 0.24 | 1.31 | 0.51 | 1.85 | -0.01 |
| ukmo | 6 | 33491 | 0.38 | 0.69 | 0.20 | 1.23 | 0.60 | 2.12 | 0.02 |

## CSI wg sezonu (lead 1 doba)

| Model | DJF | MAM | JJA | SON |
|---|---:|---:|---:|---:|
| icon | 0.49 | 0.47 | 0.45 | 0.52 |
| ecmwf | 0.51 | 0.46 | 0.42 | 0.54 |
| gfs | 0.50 | 0.40 | 0.41 | 0.51 |
| ukmo | 0.47 | 0.44 | 0.43 | 0.49 |

## CSI wg stacji (lead 1 doba)

| Stacja | icon | ecmwf | gfs | ukmo |
|---|---:|---:|---:|---:|
| KATOWICE-MUCHOWIEC | 0.52 | 0.52 | 0.49 | 0.50 |
| KRAKÓW-BALICE | 0.51 | 0.52 | 0.49 | 0.50 |
| RZESZÓW-JASIONKA | 0.50 | 0.53 | 0.48 | 0.48 |
| ZIELONA GÓRA | 0.49 | 0.49 | 0.47 | 0.49 |
| WROCŁAW-STRACHOWICE | 0.51 | 0.47 | 0.46 | 0.46 |
| ŁÓDŹ-LUBLINEK | 0.51 | 0.52 | 0.48 | 0.47 |
| KOZIENICE | 0.47 | 0.48 | 0.44 | 0.43 |
| LUBLIN-RADAWIEC | 0.48 | 0.49 | 0.46 | 0.45 |
| POZNAŃ-ŁAWICA | 0.50 | 0.50 | 0.47 | 0.43 |
| WARSZAWA-OKĘCIE | 0.48 | 0.49 | 0.45 | 0.43 |
| SZCZECIN | 0.45 | 0.44 | 0.44 | 0.46 |
| GDAŃSK-ŚWIBNO | 0.44 | 0.43 | 0.43 | 0.43 |

## Pliki

- `history/zbior_6h.csv.gz` – zbiór: stacja × okno 6 h × lead → prognozy modeli + obserwacja.
- `history/obserwacje_synop_6h.csv.gz` – wszystkie terminy z archiwum (z kodem statusu, rodzajem opadu ROPT i temperaturą).
- `history/prognozy_previous_runs/` – surowe prognozy godzinowe (model × stacja), do późniejszych celów godzinowych.

Metryki: POD – odsetek wykrytych okien z opadem, FAR – odsetek fałszywych alarmów, CSI – wskaźnik trafień (1 = idealnie), bias częstości > 1 – model prognozuje opad za często. Źródła: IMGW-PIB (dane publiczne), Open-Meteo (CC BY 4.0).
