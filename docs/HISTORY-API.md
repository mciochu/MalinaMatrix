# Malina Matrix — API historii pomiarów

## Źródło danych

SQLite pozostaje jedynym źródłem prawdy. Endpointy odczytują istniejącą tabelę
`readings`; nie tworzą kopii danych ani nie zmieniają timestampów w bazie.
Czas w kolumnie `timestamp` jest przechowywany tak jak dotychczas, a odpowiedzi
API zachowują dotychczasową reprezentację lokalnego czasu
`YYYY-MM-DD HH:MM:SS`. Kolejność rekordów wynika z oryginalnego timestampu w
SQLite (chronologia UTC), z `rowid` jako rozstrzygnięciem przy identycznym czasie.
W okresie jesiennej zmiany czasu lokalny tekst godziny może się cofnąć lub
powtórzyć; nie zmienia to kolejności chronologicznej i zachowuje stary format.

## Endpointy

### `GET /history?range=24h`

Obsługiwane wartości `range`: `24h`, `3d`, `7d`, `30d`. Brak parametru
oznacza `30d`. Zakres jest liczony wstecz od najnowszego zapisanego pomiaru,
tak jak dotychczasowy filtr panelu.

Odpowiedź:

```json
{
  "range": "24h",
  "count": 2,
  "latest": {
    "timestamp": "2026-11-04 20:02:47",
    "temperature": 24.1,
    "humidity": 48,
    "pressure": 1010
  },
  "data": [
    {
      "timestamp": "2026-11-04 19:57:46",
      "temperature": 24.2,
      "humidity": 49,
      "pressure": 1010
    },
    {
      "timestamp": "2026-11-04 20:02:47",
      "temperature": 24.1,
      "humidity": 48,
      "pressure": 1010
    }
  ]
}
```

Puste zakresy zwracają `count: 0`, `latest: null` i `data: []`. Wartości
pomiarowe mogą być `null`; API nie zastępuje braków zerami. Temperatura jest
zaokrąglana do jednego miejsca, wilgotność i ciśnienie do liczb całkowitych,
zgodnie z dotychczasowym eksportem.

### `GET /history/latest`

Zwraca wyłącznie najnowszy pomiar:

```json
{
  "latest": {
    "timestamp": "2026-11-04 20:02:47",
    "temperature": 24.1,
    "humidity": 48,
    "pressure": 1010
  }
}
```

Gdy baza nie zawiera rekordów, `latest` ma wartość `null`.

## Kody błędów

- `400` — nieobsługiwany zakres, brak wymaganej walidacji lub powtórzony parametr.
- `413` — zakres przekracza bezpieczny limit odpowiedzi.
- `503` — chwilowo niedostępna historia; odpowiedź nie ujawnia ścieżek ani wyjątków.

Odpowiedź jest ograniczona do 50 000 rekordów; przekroczenie limitu zwraca `413`.
Endpointy są tylko do odczytu. Działają w istniejącym serwerze HTTP na porcie
skonfigurowanym w sekcji `[web]`; nie powstaje drugi serwer.

## Indeks i zapytania

Powstaje jeden nieunikalny indeks `idx_readings_timestamp(timestamp)`. Krótkie
zakresy korzystają z indeksu. Testy na aktualnym zbiorze wykazały, że pełny skan
jest szybszy dla 7 i 30 dni, dlatego te zapytania jawnie używają `NOT INDEXED`.
Nie jest to reguła uniwersalna; po znacznym wzroście bazy należy ponowić pomiary.

Wykres matrycy odczytuje z SQLite wyłącznie dane z wymaganego przedziału plus
niewielki bufor strefy czasowej. Agregacja i ważenie zachowują dotychczasowe
18 słupków i obsługę braków danych.

## Zgodność legacy JSON

`/var/www/html/data.json` pozostaje w dotychczasowym formacie. W obecnej
instalacji katalog WWW nie jest zapisywalny przez użytkownika usługi
`mciochu`, mimo że sam plik jest zapisywalny. Dlatego eksporter nie wykonuje
nieatomowego zapisu zastępczego i pozostawia istniejący plik nietknięty.
Wszystkie znalezione wewnętrzne odbiorniki historii przechodzą na API/SQLite.
Niezweryfikowane zewnętrzne klienty mogą nadal oczekiwać aktualizowanego pliku;
do wznowienia publikacji potrzebne jest jawne przyznanie uprawnienia zapisu
do katalogu WWW przez administratora.


## Odświeżanie cache wykresu LED

Cache wykresu jest przygotowywany poza pętlą renderowania przez istniejący
wątek inicjalizacji historii oraz wątek zapisu pomiaru. Każdy poprawny zapis
SQLite unieważnia wersję cache i powoduje odświeżenie z tego wątku. Jeśli
zmiana zakresu wymaga cache, którego jeszcze nie ma, uruchamiany jest jeden
jednorazowy wątek; pętla matrycy korzysta z ostatnich poprawnych słupków (lub
na początku nie rysuje historii do czasu pierwszego przygotowania). Błędy SQL
są logowane z ograniczoną częstotliwością i nie blokują rysowania. Algorytm
zachowuje 18 słupków, puste przedziały, wagi i zaokrąglanie każdej próbki
w Pythonie, które wykonywał dawny eksport JSON.
