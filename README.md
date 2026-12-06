# weatherai-kolektor

Kolektor danych do eksperymentu **WeatherAI – predykcja opadów w Polsce na podstawie prognoz numerycznych** (doktorat, AGH). Zbiera na bieżąco obserwacje opadu i prognozy dla 14 polskich portów lotniczych, żeby zbudować zbiór prospektywny do ewaluacji modeli.

Działa w całości na GitHub Actions: nie potrzebuje serwera ani włączonego komputera.

## Co jest zbierane

| Źródło | Co | Jak często | Gdzie w repo |
|---|---|---|---|
| IMGW-PIB `/api/data/meteo` | opad 10-minutowy i temperatura powietrza ze wszystkich stacji automatycznych | co 10 min | `data/meteo/RRRR/MM/DD/GGMM.csv.gz` |
| IMGW-PIB `/api/data/synop` | pełny rekord 62 stacji synoptycznych, w tym `suma_opadu` | każdy nowy termin (co 1 h) | `data/synop/RRRR/MM/RRRR-MM-DD_GG.csv.gz` |
| aviationweather.gov METAR | depesze z 14 lotnisk | nowe depesze (co 30 min) | `data/metar/RRRR/MM/RRRR-MM-DD.csv` |
| Open-Meteo forecast | prognoza godzinowa na 4 doby: ICON, ECMWF IFS, GFS, UKMO; opad, deszcz, przelotne, śnieg, P(opad), T2m, RH, wiatr, ciśnienie, zachmurzenie, CAPE | raz na 3-godzinne okno UTC | `data/openmeteo/RRRR/MM/DD/GG00.csv.gz` |

Dodatkowo: `data/stacje_meteo.csv` (kody, nazwy, współrzędne stacji automatycznych) oraz `data/bledy.csv` (odpytania, w których któreś źródło nie odpowiedziało).

Czasy w nazwach plików i kolumnach `fetched_at`, `valid_time_utc`, `report_time_utc` są w **UTC**. Kolumny `opad_10min_data` i `temperatura_powietrza_data` z IMGW są zapisane bez zmian, tak jak podaje je API (czas lokalny).

Temperatura powietrza jest zapisywana po to, żeby zimą móc oznaczyć przypadki, w których śnieg zalega w nieogrzewanym deszczomierzu i jest rejestrowany z opóźnieniem.

## Jak to działa

Workflow `.github/workflows/kolektor.yml` startuje co godzinę. Jedno uruchomienie trwa ok. 5 h 40 min i w pętli co 10 minut (o xx:05, xx:15, …) wywołuje `collector/collect.py`, a potem commituje nowe pliki. Dzięki kolejce (`concurrency`) kolejne uruchomienie czeka i startuje od razu po poprzednim, więc opóźnienia harmonogramu GitHuba nie robią luk w danych 10-minutowych.

Repozytorium jest publiczne, bo GitHub Actions jest wtedy darmowe bez limitu minut. Zbierane dane są otwarte. Szacowany przyrost danych to ok. 2–3 MB na dobę.

## Uruchomienie

1. Wgraj pliki do repozytorium na GitHubie (repo publiczne).
2. W repo na github.com: **Settings → Actions → General → Workflow permissions** zaznacz **Read and write permissions** i zapisz.
3. Zakładka **Actions** → workflow **Kolektor danych** → **Run workflow**, żeby wystartować od razu, bez czekania na harmonogram.
4. Po kilkunastu minutach w repo powinien pojawić się katalog `data/` i commity „dane …”.

## Kontrola kompletności

Po pobraniu repo na komputer (Pull w GitHub Desktop):

```
python collector/check.py 7
```

Pokazuje dla każdego z ostatnich 7 dni liczbę zapisanych odpytań (meteo /144, synop /24, open-meteo /8, METAR na lotnisko), luki w danych 10-minutowych dłuższe niż 20 min i ostatnie błędy źródeł.

## Źródła i licencje

- Źródło danych: Instytut Meteorologii i Gospodarki Wodnej – Państwowy Instytut Badawczy (IMGW-PIB), dane publiczne.
- Prognozy: [Open-Meteo.com](https://open-meteo.com/), licencja CC BY 4.0, użycie niekomercyjne.
- METAR: [aviationweather.gov](https://aviationweather.gov/) (NOAA).
