# Etap 1c – kontrola jakości i porównanie z PMAXTP: raport

Wygenerowano 2026-12-07 22:52 UTC. Zbiór: `history/zbior_1h_lead24.csv.gz`, 56 stacji, okres do 2026-11-01T00:00Z (UTC), 24840 godzin na stację.

## Decyzja o stacjach

- Do modeli: **54** stacji; wykluczone: **2**.
- Kryteria wykluczenia: kompletność < 80 % lub co najmniej 3 epizody zamrożonego czujnika. Izolowane skoki nie wykluczają stacji: to często prawdziwe lokalne burze, których modele nie przewidziały; są do przeglądu ręcznego.
- Stacje bez żadnej godziny w zbiorze (brak czujnika opadu) nie występują w tabeli.

| Stacja | Lotnisko | Kompletność | Flagi | Decyzja | Powód |
|---|---|---:|---:|---|---|
| BARWICE | — | 35.3 % | 0 | wykluczyć | kompletność 35 % < 80 % |
| CZĘSTOCHOWA | — | 99.4 % | 4 | do modeli | — |
| GDAŃSK-ŚWIBNO | EPGD | 97.3 % | 2 | do modeli | — |
| JELENIA GÓRA | — | 99.4 % | 2 | do modeli | — |
| KATOWICE-MUCHOWIEC | EPKT | 99.8 % | 1 | do modeli | — |
| LEGNICA | — | 99.3 % | 1 | do modeli | — |
| LUBLIN-RADAWIEC | EPLB | 96.8 % | 2 | do modeli | — |
| MIKOŁAJKI | — | 94.6 % | 2 | do modeli | — |
| POZNAŃ-ŁAWICA | EPPO | 99.1 % | 15 | do modeli | — |
| RZESZÓW-JASIONKA | EPRZ | 98.2 % | 20 | do modeli | — |
| SZCZECIN | EPSC | 99.9 % | 2 | do modeli | — |
| WARSZAWA-OKĘCIE | EPWA EPMO | 98.6 % | 5 | do modeli | — |
| WIELUŃ | — | 98.0 % | 3 | do modeli | — |
| WROCŁAW-STRACHOWICE | EPWR | 99.6 % | 3 | do modeli | — |
| WŁODAWA | — | 99.7 % | 2 | do modeli | — |
| ZIELONA GÓRA | EPZG | 99.8 % | 4 | do modeli | — |
| ŚNIEŻKA | — | 45.6 % | 0 | wykluczyć | kompletność 46 % < 80 % |

W tabeli tylko stacje wykluczone lub z co najmniej jedną flagą; pełna lista w `history/stacje_do_modeli.csv`.

## Flagi godzinowe

| Typ | Liczba | Kryterium |
|---|---:|---|
| nieprawdopodobna | 0 | opad > 120.0 mm/h |
| zamrożony czujnik | 0 | ta sama wartość ≥ 0.5 mm/h przez ≥ 6 h |
| izolowany skok (do przeglądu) | 16 | ≥ 10.0 mm/h, sąsiedzi SYNOP w 60 km (±1 h) i wszystkie prognozy < 0,1 mm |
| śnieg – rozbieżność 6 h | 52 | okno 6 h z T < 1.0 °C, telemetria i SYNOP różnią się o ≥ 1 mm i ≥ 50 % |

Godzin z opadem przy T < 1.0 °C łącznie: 13075. Pełna lista flag: `history/qc_flagi.csv.gz`.

## Zgodność telemetrii z SYNOP (sumy 6 h)

Uwaga: bardzo wysoka zgodność oznacza, że WO6G w archiwum SYNOP pochodzi z tego samego deszczomierza co telemetria. Porównanie potwierdza poprawność agregacji i strefy czasowej, ale nie jest niezależną kontrolą pomiaru, w tym opadu śniegu przy T < 1 °C.

| Stacja | Okna 6 h | MAE [mm] | Błąd średni [mm] | Korelacja | MAE przy T < 1 °C [mm] |
|---|---:|---:|---:|---:|---:|
| GDAŃSK-ŚWIBNO | 4005 | 0.01 | 0.00 | 1.00 | 0.01 |
| KATOWICE-MUCHOWIEC | 4118 | 0.01 | -0.00 | 1.00 | 0.00 |
| KOZIENICE | 4123 | 0.00 | 0.00 | 1.00 | 0.00 |
| KRAKÓW-BALICE | 4106 | 0.05 | -0.01 | 0.98 | 0.02 |
| LUBLIN-RADAWIEC | 3987 | 0.02 | 0.01 | 0.99 | 0.02 |
| POZNAŃ-ŁAWICA | 4091 | 0.04 | -0.02 | 0.99 | 0.07 |
| RZESZÓW-JASIONKA | 4052 | 0.05 | -0.03 | 0.98 | 0.10 |
| SZCZECIN | 4123 | 0.01 | 0.00 | 1.00 | 0.01 |
| WARSZAWA-OKĘCIE | 4045 | 0.02 | -0.00 | 1.00 | 0.04 |
| WROCŁAW-STRACHOWICE | 4106 | 0.01 | -0.01 | 1.00 | 0.03 |
| ZIELONA GÓRA | 4116 | 0.01 | 0.00 | 1.00 | 0.02 |
| ŁÓDŹ-LUBLINEK | 3979 | 0.02 | -0.01 | 0.99 | 0.03 |

## Maksima roczne a PMAXTP (metoda AMP)

Odsetek lat-stacji, w których maksimum roczne z telemetrii przekroczyło kwantyl PMAXTP. Przy zgodności atlasu z danymi oczekujemy wartości bliskich prawdopodobieństwu przewyższenia (p = 50 % → ok. połowa lat). Uwaga: maksimum 60 min liczone z godzin zegarowych, a 360 min z sum 6 kolejnych godzin, więc zaniżają maksima z okna ruchomego.

| Czas trwania | p = 50 % | p = 20 % | p = 10 % | Liczba lat-stacji |
|---|---:|---:|---:|---:|
| 10 min | 47.7 % | 16.1 % | 4.5 % | 155 |
| 60 min | 60.0 % | 28.4 % | 17.4 % | 155 |
| 360 min | 69.7 % | 36.1 % | 23.9 % | 155 |

Lata niepełne (< 80 % godzin) pominięto. Szczegóły: `history/pmaxtp_porownanie.csv`; progi deszczu miarodajnego dla każdej stacji (AMP i POT, 10–1440 min, p = 50–1 %): `history/pmaxtp_progi.csv`.

## Kompletność miesięczna

Miesiące z kompletnością < 80 % (stacja: miesiące):

- CHOJNICE: 2025-04, 2025-05, 2025-06

Źródła: IMGW-PIB (dane publiczne); PMAXTP – „Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu Badawczego pochodzące ze strony https://klimat.imgw.pl/opady-maksymalne zostały przetworzone”.
