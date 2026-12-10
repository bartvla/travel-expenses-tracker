# travel-expenses-tracker

Aplikacja do śledzenia wydatków z podróży: frontend (React) + backend (FastAPI) + baza danych w kontenerze.

## Architektura

![Kontenery i sieci docker compose](docs/architektura.png)

Aplikacja składa się z siedmiu kontenerów połączonych trzema sieciami compose. Backend jest jedynym kontenerem, który należy do wszystkich trzech sieci. Na hosta wystawione są tylko porty 8080 (aplikacja), 9090 (Prometheus) i 3000 (Grafana).

| Sieć | Kontenery | Rola |
|---|---|---|
| `frontend-net` | frontend, backend | nginx przekazuje żądania `/api/*` do backendu |
| `backend-net` (`internal: true`) | backend, db, redis, init | baza i cache, bez wyjścia do internetu i bez portów na hoście |
| `monitoring-net` | backend, prometheus, grafana | Prometheus odpytuje `/metrics`, Grafana czyta dane z Prometheusa |

| Kontener | Obraz | Zadanie |
|---|---|---|
| `frontend` | build `./frontend` (nginx) | serwuje zbudowany React i jest proxy do API |
| `backend` | build `./backend` (FastAPI) | REST API, historia zmian, reguła alertów, metryki |
| `db` | `postgres:17` | trwałe dane (wolumen `data`) |
| `redis` | `redis:7-alpine` | cache listy podróży (60 s) |
| `init` | build `./backend` | jednorazowo tworzy tabele i dane startowe, potem kończy pracę |
| `prometheus` | `prom/prometheus` | co 10 s zbiera metryki z backendu |
| `grafana` | `grafana/grafana` | dashboard z metrykami, konfigurowany przez provisioning |

## Wymagania

- Docker z wtyczką Compose — wystarcza do uruchomienia całej aplikacji.

Tylko do pracy nad kodem poza kontenerami:

- [uv](https://docs.astral.sh/uv/) — zarządzanie środowiskiem backendu,
- Node.js — frontend.

## Konfiguracja

Plik `.env` jest **opcjonalny**. Każda zmienna w `compose.yaml` ma wartość domyślną (składnia `${ZMIENNA:-domyślna}`), więc stack startuje z czystego klonu bez żadnej konfiguracji. Domyślne dane logowania to `admin` / `change_me` — zarówno do bazy, jak i do Grafany.

Żeby ustawić własne hasła lub próg alertu, utwórz `.env` na podstawie szablonu:

```sh
cp .env.example .env
```

Plik `.env` leży w katalogu głównym repozytorium i jest wczytywany inaczej w zależności od trybu uruchomienia:

- **W kontenerach** `compose.yaml` podstawia z `.env` zmienne `POSTGRES_*` do kontenera bazy i buduje z nich `DATABASE_URL` dla backendu (host bazy to `db`). Sam plik `.env` nie trafia do obrazu — jest na liście `backend/.dockerignore`.
- **Lokalnie, poza Dockerem** `backend/database.py` czyta `DATABASE_URL` z `.env` przez `python-dotenv`.

Hasło występuje w `.env` dwa razy — osobno w `POSTGRES_PASSWORD` i wewnątrz `DATABASE_URL`. Obie wartości muszą być identyczne, inaczej backend uruchomiony lokalnie nie uwierzytelni się w bazie.

`.env` jest w `.gitignore` i nie trafia do repozytorium. Do repozytorium trafia tylko `.env.example`.

## Uruchomienie

Cała aplikacja — baza, backend, frontend i monitoring — startuje jedną komendą z katalogu głównego repozytorium, bez żadnych kroków ręcznych:

```sh
docker compose up -d
```

Kolejność startu wymuszają `depends_on`:

```
db (healthy) → init (zakończony z kodem 0) → backend (healthy) → frontend, prometheus → grafana
```

`init` to jednorazowy kontener z obrazu backendu, który uruchamia `init_db.py`: tworzy brakujące tabele i — tylko jeśli baza jest pusta — wstawia dane startowe. Potem kończy pracę, a w `docker compose ps -a` widać go jako `Exited (0)`. Przy kolejnych `docker compose up` widzi istniejące dane i niczego nie dopisuje.

Sprawdzenie, czy kontenery wstały:

```sh
docker compose ps
```

Adresy po uruchomieniu:

| Usługa | Adres |
|---|---|
| Frontend | http://localhost:8080 |
| API | http://localhost:8080/api |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |

Backend nie publikuje już portu na hosta — ruch do API idzie przez nginx w kontenerze frontendu, który przekazuje dalej tylko ścieżki `/api/`. Oznacza to, że `/docs` i `/metrics` **nie są osiągalne z przeglądarki**. Żeby się do nich dostać, trzeba albo dopisać ich lokalizacje w `frontend/nginx.conf`, albo tymczasowo odsłonić port backendu, dodając w `compose.yaml` do usługi `backend`:

```yaml
    ports:
      - "8000:8000"
```

Baza nie publikuje portu na hosta — jest dostępna wyłącznie dla backendu, przez wewnętrzną sieć compose `backend-net`.

Zatrzymanie:

```sh
docker compose down
```

Po zmianie kodu backendu lub frontendu obrazy trzeba przebudować:

```sh
docker compose up -d --build
```

## Baza danych

PostgreSQL 17 działa w kontenerze opisanym w `compose.yaml`.

Połączenie z bazą z linii poleceń (apostrofy są konieczne — zmienne mają się podstawić w kontenerze, nie na hoście):

```sh
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Dane bazy przechowuje nazwany wolumen `data` i przeżywają `docker compose down`. Żeby skasować bazę razem z zawartością:

```sh
docker compose down -v
```

Zmienne `POSTGRES_*` są odczytywane wyłącznie przy pierwszej inicjalizacji wolumenu. Jeśli zmienisz użytkownika lub hasło w `.env` już po utworzeniu bazy, trzeba usunąć wolumen (`docker compose down -v`), a potem postawić kontener na nowo — w przeciwnym razie backend dostanie `password authentication failed`.

## Backend

Backend korzysta z FastAPI, a dostęp do bazy realizuje przez SQLAlchemy ORM (sterownik `psycopg`). Środowisko jest zarządzane za pomocą narzędzia uv.

W kontenerze startuje automatycznie razem z resztą stacku (`docker compose up -d`) i czeka na bazę przez `depends_on: condition: service_healthy`.

Do pracy lokalnej, z przeładowywaniem kodu — baza musi być uruchomiona, a `DATABASE_URL` w `.env` musi wskazywać na adres osiągalny z hosta:

```sh
cd backend
uv run fastapi dev main.py
```

Pełna lista endpointów w sekcji [API](#api).

## Frontend

Frontend to React (JavaScript, pliki `.jsx`) budowany Vite. Ma trzy ekrany: listę podróży, szczegóły wybranej podróży z jej wydatkami (z przełącznikiem na historię zmian) oraz listę alertów. Dane pobiera wyłącznie z API backendu, przez funkcje w `src/api.js`.

W kontenerze obraz budowany jest dwuetapowo (`frontend/dockerfile`): najpierw `npm run build`, potem gotowe pliki trafiają do nginx. Nginx serwuje statyczny build i przekazuje żądania `/api/` na `http://backend:8000` (`frontend/nginx.conf`) — to on, a nie Vite, jest proxy w działającym stacku.

```sh
docker compose up -d
```

Serwuje pod http://localhost:8080/.

Uruchomienie przez `npm run dev` na hoście postawi serwer deweloperski, ale każde żądanie do API padnie — proxy nie znajdzie hosta `backend`. Żeby pracować tak nad frontendem, trzeba najpierw zmienić `target` proxy w `vite.config.js` na `http://127.0.0.1:8000` i uruchomić backend lokalnie.

## Model danych

Aplikacja jest jednoosobowa — nie ma kont użytkowników ani logowania. Kwoty w jednej walucie na podróż, bez przeliczania kursów.

#### `trips` – podróże

| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `id` | SERIAL | tak | Klucz główny, nadawany przez bazę |
| `name` | VARCHAR(120) | tak | Nazwa podróży, np. „Lizbona 2026” |
| `destination` | VARCHAR(120) | nie | Kraj lub miasto |
| `start_date` | DATE | tak | Pierwszy dzień podróży |
| `end_date` | DATE | nie | Ostatni dzień podróży, nie wcześniejszy niż `start_date` |
| `currency` | VARCHAR(3) | tak | Waluta podróży, kod ISO 4217 (np. `EUR`) |
| `budget` | DECIMAL(12,2) | nie | Planowany budżet |
| `notes` | TEXT | nie | Notatki |
| `created_at` | TIMESTAMP (UTC) | tak | Data utworzenia |

#### `expenses` – wydatki

| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `id` | SERIAL | tak | Klucz główny, nadawany przez bazę |
| `trip_id` | INTEGER | tak | Podróż, klucz obcy do `trips.id` (usuwanie kaskadowe) |
| `amount` | DECIMAL(12,2) | tak | Kwota w walucie podróży; większa od zera |
| `spent_on` | DATE | tak | Dzień wydatku |
| `description` | VARCHAR(255) | nie | Opis, np. „Kolacja” |
| `created_at` | TIMESTAMP (UTC) | tak | Data utworzenia |

#### `alerts` – alerty

| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `id` | SERIAL | tak | Klucz główny |
| `trip_id` | INTEGER | tak | Podróż, klucz obcy do `trips.id` (usuwanie kaskadowe) |
| `message` | VARCHAR(255) | tak | Opis, np. „Budzet przekroczony: wydano 1045.00 EUR przy progu 900.00 EUR.” |
| `acknowledged_at` | TIMESTAMP (UTC) | nie | NULL oznacza alert otwarty |
| `created_at` | TIMESTAMP (UTC) | tak | Data utworzenia |

#### `change_history` – historia zmian

| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `id` | SERIAL | tak | Klucz główny |
| `entity_type` | ENUM | tak | Rodzaj rekordu: `trip`, `expense`, `alert` |
| `entity_id` | INTEGER | tak | Id rekordu w jego tabeli |
| `trip_id` | INTEGER | tak | Podróż, do której należy rekord (dla podróży — ona sama) |
| `action` | ENUM | tak | `create`, `update`, `delete` |
| `changed_by` | VARCHAR(80) | tak | Kto: `użytkownik` (zmiana przez API) lub `system` (alert utworzony przez regułę) |
| `changed_at` | TIMESTAMP (UTC) | tak | Kiedy |
| `changes` | JSONB | tak | Zmienione pola: `{"pole": {"old": …, "new": …}}` |

Szczegóły w sekcji [Historia zmian](#historia-zmian).

#### Relacje

- Podróż ma wiele wydatków (`trips.id` → `expenses.trip_id`). Usunięcie podróży usuwa jej wydatki.
- Podróż ma wiele alertów (`trips.id` → `alerts.trip_id`). Usunięcie podróży usuwa jej alerty.
- Wpis historii wskazuje rekord parą (`entity_type`, `entity_id`), a podróż przez `trip_id`. To powiązanie logiczne, **bez klucza obcego** — historia ma przetrwać usunięcie rekordu, którego dotyczy.

### Skrypty inicjalizujące

Są dwa skrypty, o różnym przeznaczeniu:

| Skrypt | Kiedy działa | Czy kasuje dane |
|---|---|---|
| `backend/init_db.py` | automatycznie, jako usługa `init` przy każdym `docker compose up` | nie — dane startowe wstawia tylko do pustej bazy |
| `backend/reset_db.py` | ręcznie, gdy chcesz wrócić do stanu początkowego | **tak** |

Schemat tworzy `init` jeszcze przed startem backendu. Przy `--scale backend=N` repliki nie próbują więc tworzyć tabel i typów ENUM jednocześnie, a to mogłoby skończyć się błędem `duplicate key` w katalogu systemowym Postgresa.

`backend/reset_db.py` odtwarza schemat od zera i wstawia dane startowe: sześć podróży wraz z ich wydatkami (14 rekordów w `expenses`), a następnie sprawdza na nich regułę alertu, co daje 1 wiersz w `alerts` (Rzym przekracza budżet). Alerty utworzone przy tym przez regułę trafiają do `change_history` z autorem `system`; podróże i wydatki z danych startowych nie mają wpisów historii. **Kasuje wszystkie dane** — tabele są najpierw usuwane, a potem tworzone na nowo.

Uruchomienie w kontenerze backendu (baza nie ma opublikowanego portu, więc z hosta jest nieosiągalna):

```sh
docker compose exec backend python reset_db.py
```

Uruchomienie lokalnie, poza Dockerem — wymaga bazy dostępnej pod adresem z `DATABASE_URL`:

```sh
cd backend
uv run python reset_db.py
```

## API

Formatem wymiany danych jest **JSON** — zarówno w ciele żądania, jak i w odpowiedzi. Żądania z ciałem wymagają nagłówka `Content-Type: application/json`. Interaktywna dokumentacja (OpenAPI) jest pod `/docs`, ale backend nie publikuje portu na hosta i nginx nie przekazuje tej sciezki - patrz uwaga w sekcji [Uruchomienie](#uruchomienie).

Wszystkie ścieżki mają prefiks `/api`.

| Metoda | Ścieżka | Opis | Kod przy sukcesie |
|---|---|---|---|
| GET | `/api/health` | Stan aplikacji i połączenia z bazą | 200 |
| GET | `/api/trips` | Lista podróży, od najnowszej `start_date` | 200 |
| GET | `/api/trips/{trip_id}` | Jedna podróż | 200 |
| POST | `/api/trips` | Nowa podróż | 201 |
| PUT | `/api/trips/{trip_id}` | Nadpisanie całej podróży | 200 |
| DELETE | `/api/trips/{trip_id}` | Usunięcie podróży wraz z jej wydatkami i alertami | 200 |
| GET | `/api/trips/{trip_id}/history` | Historia podróży razem z jej wydatkami i alertami | 200 |
| GET | `/api/trips/{trip_id}/expenses` | Wydatki danej podróży, od najnowszego `spent_on` | 200 |
| POST | `/api/trips/{trip_id}/expenses` | Nowy wydatek w podróży | 201 |
| PUT | `/api/expenses/{expense_id}` | Nadpisanie całego wydatku | 200 |
| DELETE | `/api/expenses/{expense_id}` | Usunięcie wydatku | 200 |
| GET | `/api/expenses/{expense_id}/history` | Historia wydatku | 200 |
| GET | `/api/alerts` | Lista alertów, od najnowszego; filtr `open_only` | 200 |
| PATCH | `/api/alerts/{alert_id}/acknowledge` | Potwierdzenie (zamknięcie) alertu | 200 |

Kody błędów wspólne dla wszystkich endpointów: **404** — rekord nie istnieje, **422** — błędne dane wejściowe (walidacja Pydantic, np. ujemna kwota, `end_date` przed `start_date`).

## Historia zmian

Wymaganie klienta: *„Klient chce wiedzieć kto i kiedy zmienił, dodał lub usunął każdy rekord”*.

### Jak to działa

Każdy endpoint zmieniający dane wywołuje `record()` z `backend/history.py` **przed** `db.commit()`. Wpis historii trafia więc do tej samej transakcji co sama zmiana — albo zapisują się oba, albo żaden.

| Endpoint | Wpis w historii |
|---|---|
| `POST /api/trips`, `POST /api/trips/{id}/expenses` | `create` z wartościami nowego rekordu |
| `PUT /api/trips/{id}`, `PUT /api/expenses/{id}` | `update` ze starą i nową wartością każdego zmienionego pola |
| `PATCH /api/alerts/{id}/acknowledge` | `update` pola `acknowledged_at` |
| `DELETE` na podróży lub wydatku | `delete` z ostatnimi wartościami rekordu |
| alert utworzony przez regułę progową | `create`, autor `system` |

Przykładowy wpis po zmianie kwoty wydatku:

```json
{
  "entity_type": "expense", "entity_id": 15, "trip_id": 7,
  "action": "update", "changed_by": "użytkownik", "changed_at": "2026-12-05T18:02:11Z",
  "changes": {
    "amount": {"old": "700.00", "new": "650.00"},
    "description": {"old": null, "new": "Hotel"}
  }
}
```

### Widok historii

Na ekranie podróży przycisk **Historia zmian** przełącza listę wydatków na historię podróży (`frontend/src/components/HistoryList.jsx`). Każdy wpis pokazuje akcję i rekord („usunieto wydatek #13”), autora, datę oraz zmienione pola w postaci `pole: stara → nowa`. Przy każdym wydatku jest przycisk **Usun**, więc usunięcie można sprawdzić w historii bez użycia `curl`.

### Kto zmienił

Aplikacja jest jednoosobowa i nie ma logowania, więc „kto” przyjmuje dwie wartości: `użytkownik` — każda zmiana wykonana przez API, oraz `system` — alert utworzony automatycznie przez regułę progową. To wystarcza, żeby odróżnić to, co zrobił człowiek, od tego, co zrobiła aplikacja.

```sh
curl -X PUT localhost:8080/api/expenses/1 \
  -H 'Content-Type: application/json' \
  -d '{"amount": "99.00", "spent_on": "2026-04-12"}'
curl localhost:8080/api/expenses/1/history
```

### Decyzje projektowe

- **Jedna tabela dla wszystkich zasobów.** Rekord wskazuje para (`entity_type`, `entity_id`). Nowy zasób nie wymaga nowej tabeli historii, tylko wpisu w `_ENTITY_TYPES`.
- **Brak klucza obcego.** `ON DELETE CASCADE` skasowałby historię razem z rekordem, a `SET NULL` zgubiłby wskazanie. Dlatego `GET …/history` działa także dla usuniętego rekordu — na górze listy jest wpis `delete`. **404** pada tylko dla id, które nigdy nie istniało.
- **Kaskada zapisana jawnie.** Usunięcie podróży usuwa w bazie jej wydatki i alerty. Endpoint zapisuje wpis `delete` dla każdego z nich, inaczej ich historia urwałaby się bez śladu.
- **Tylko zmienione pola.** `changes` zawiera wyłącznie pola, których wartość się zmieniła. `PUT` z identycznymi danymi też zostawia wpis (z pustym `changes`), bo wymaganie mówi o *każdej* zmianie.
- **Historia zamiast miękkiego usuwania.** Alternatywą było oznaczanie rekordów jako usuniętych. Historia daje więcej — oprócz usunięć pokazuje też, kto i co zmienił wcześniej.

## Monitoring

Metryki zbiera **Prometheus**, a wykresy rysuje **Grafana**. Obie usługi startują razem z resztą stacku i nie wymagają konfiguracji w UI — źródło danych i dashboard wczytują się z plików w `monitoring/grafana/provisioning` i `monitoring/grafana/dashboards`.

```
backend:8000/metrics ◄── co 10 s ── Prometheus ◄── PromQL ── Grafana
```

`backend/metrics.py` wpina middleware biblioteki `prometheus-fastapi-instrumentator`, które przy każdym żądaniu aktualizuje metryki i wystawia je pod `/metrics`. Prometheus sam je odpytuje (model *pull*).

| Metryka | Typ | Opis |
|---|---|---|
| `http_requests_total{handler,method,status}` | Counter | Liczba żądań. Licznik tylko rośnie, więc sens ma dopiero `rate()` — żądania na sekundę |
| `http_request_duration_seconds{handler,method}` | Histogram | Czas odpowiedzi w koszykach; z nich `histogram_quantile()` wylicza percentyle |

Etykieta `handler` zawiera **wzorzec ścieżki** (`/api/trips/{trip_id}`), a nie konkretne id — inaczej każda podróż tworzyłaby osobną serię czasową. Koszyki histogramu (`LATENCY_BUCKETS`) są zagęszczone poniżej 100 ms, bo przy domyślnych `(0.1, 0.5, 1)` wszystkie żądania lokalnego API wpadałyby do pierwszego i p95 byłby płaską linią.

Przy `--scale backend=N` Prometheus znajduje wszystkie repliki przez DNS (`dns_sd_configs`), a nie tylko jedną. Stan celów: http://localhost:9090/targets.

### Dashboard

Dashboard **Travel Expenses – backend** ma dwa panele:

| Panel | Zapytanie PromQL |
|---|---|
| Żądania na sekundę wg endpointu | `sum by (handler) (rate(http_requests_total{job="backend"}[1m]))` |
| Czas odpowiedzi p95 wg endpointu | `histogram_quantile(0.95, sum by (le, handler) (rate(http_request_duration_seconds_bucket{job="backend"}[5m])))` |

Świeżo uruchomiony dashboard jest pusty, bo `rate()` potrzebuje co najmniej dwóch odczytów. Żeby zobaczyć dane, trzeba wygenerować ruch:

```sh
for i in $(seq 1 200); do curl -s -o /dev/null localhost:8080/api/trips; sleep 0.3; done
```

## Alerty

Backend wykrywa przekroczenie budżetu podróży jedną regułą progową i zapisuje je jako alert.

### Jak to działa

Zapis wydatku jest **zdarzeniem**: `POST` i `PUT` wydatku wywołują `check_budget()` z `backend/alerts.py`.

```
POST /api/trips/1/expenses
  → INSERT wydatku + wpis historii
  → check_budget(): suma wydatków podróży > budżet × ALERT_BUDGET_RATIO ?
      tak, i podróż nie ma otwartego alertu → INSERT do alerts + wpis historii (autor „system”)
  → COMMIT — wydatek, alert i historia w jednej transakcji
  → 201
```

- **Próg:** `ALERT_BUDGET_RATIO`, domyślnie `1.0`, czyli cały budżet. Przy `0.8` alert pojawi się po wydaniu 80% budżetu.
- **Podróże bez budżetu** są pomijane — nie ma od czego liczyć progu.
- **Bez duplikatów:** dopóki podróż ma niepotwierdzony alert, kolejne wydatki nie tworzą następnego. Po potwierdzeniu reguła może zadziałać ponownie. Przy kilku replikach backendu dwa równoczesne żądania mogą wyjątkowo utworzyć dwa alerty — to świadomy kompromis na rzecz prostoty.

### Widok alertów

Trzeci ekran frontendu, przycisk **Alerty** w pasku górnym (z liczbą otwartych alertów). Lista ma przełącznik „tylko otwarte” i przycisk *Potwierdź*; potwierdzone alerty są wyszarzone.

`backend/reset_db.py` i usługa `init` sprawdzają regułę na danych startowych, więc ekran alertów nie jest pusty od razu — alerty nie są wpisane na sztywno.

## Cache i skalowanie

Backend jest bezstanowy — stan sesji nie jest przechowywany w pamięci procesu, dzięki czemu można uruchomić wiele jego replik bez utraty spójności danych.

### Cache listy podróży (Redis)

Endpoint `GET /api/trips` buforuje zserializowaną listę podróży w Redisie (`redis:7-alpine`) pod kluczem `trips:all` z czasem wygaśnięcia **60 sekund** (`backend/routers/trips.py`).

| Operacja | Zachowanie cache |
|---|---|
| `GET /api/trips` (trafienie) | Zwraca dane bezpośrednio z Redisa bez odpytywania PostgreSQL |
| `GET /api/trips` (pudło) | Pobiera dane z bazy, zapisuje w Redisie na 60 s i zwraca odpowiedź |
| `POST`, `PUT`, `DELETE` na `/api/trips` | Usuwa klucz `trips:all`, dzięki czemu kolejne pobranie odświeża listę |

### Reverse proxy i skalowanie replik

Ruch z zewnątrz trafia do kontenera `frontend` (Nginx), który serwuje aplikację React i przekazuje żądania `/api/` do usługi `backend:8000` (`frontend/nginx.conf`).

Uruchomienie kilku instancji backendu:

```sh
docker compose up -d --scale backend=3
```

- **Nginx (`frontend/nginx.conf`):** korzysta z wbudowanego resolvera DNS Dockera (`resolver 127.0.0.11 valid=5s`) oraz zmiennej `set $backend http://backend:8000`, dzięki czemu przy każdym wygaśnięciu wpisu DNS odświeża listę adresów IP i rozdziela ruch między wszystkie działające repliki backendu.
- **Prometheus (`monitoring/prometheus/prometheus.yml`):** wykrywa wszystkie repliki przez `dns_sd_configs` zamiast statycznego adresu i zbiera metryki `/metrics` z każdej instancji osobno.
- **Inicjalizacja bazy (`init`):** schemat i dane startowe tworzy jednorazowy kontener `init` przed startem replik backendu, co eliminuje wyścig przy tworzeniu tabel i typów `ENUM`.

Wygenerowanie ruchu testowego do weryfikacji rozkładu obciążenia w logach (`docker compose logs -f backend`) oraz na wykresie RPS w Grafanie:

```sh
for i in $(seq 1 200); do curl -s -o /dev/null localhost:8080/api/trips; sleep 0.3; done
```

### Testy

Automatyczne testy endpointów API (`pytest`) uruchamia się jedną komendą w działającym kontenerze backendu:

```sh
docker compose exec backend pytest -v
```

Plik `backend/test_api.py` izoluje testy od środowiska produkcyjnego:

- podmienia silnik SQLAlchemy na bazę **SQLite w pamięci RAM** (`sqlite:///:memory:`) z włączoną obsługą kluczy obcych (`PRAGMA foreign_keys=ON`),
- zastępuje połączenie z Redisem lekką zaślepką `FakeRedis`,
- przed każdym testem odtwarza czyste tabele (`autouse=True`).

Suita zawiera 9 zestawów testowych pokrywających wszystkie 14 endpointów API (przypadki sukcesu `200`/`201`, błędy `404` oraz walidację `422`), kaskadowe usuwanie rekordów, rejestrowanie historii zmian (`create`, `update`, `delete`) oraz regułę wykroczenia poza budżet i potwierdzania alertów.

## Wykorzystanie AI

W trakcie realizacji projektu korzystano pomocniczo z modelu językowego **Claude** (oraz narzędzi AI do wsparcia programistycznego). AI zostało wykorzystane w następujących obszarach:

- **Wizualizacja architektury:** przygotowanie diagramu przedstawiającego kontenery oraz przepływ ruchu w sieciach Docker Compose (`docs/architektura.png`).
- **Dokumentacja projektu:** zredagowanie oraz sformatowanie większości pliku `README.md` w spójny i czytelny sposób.
- **Pogłębienie wiedzy technicznej:** wyjaśnianie i weryfikacja mechanizmów działania poszczególnych komponentów (m.in. konfiguracji sieci w Compose, cache'owania w Redisie, provisioningu Grafany oraz izolacji testów w `pytest`).
- **Wspomagana implementacja kodu i testów:** na bazie samodzielnie zaprojektowanej logiki i architektury tworzone były pierwsze wersje fragmentów kodu (w tym zestawu testów automatycznych w `backend/test_api.py`), które następnie były ręcznie analizowane, dostosowywane, testowane i integrowane z resztą aplikacji.

### Zasady korzystania z AI

1. **Brak bezmyślnego kopiowania kodu** — każdy wygenerowany fragment był weryfikowany pod kątem działania, bezpieczeństwa i zgodności z resztą systemu przed włączeniem do repozytorium.
2. **Podział odpowiedzialności** — za architekturę, logikę biznesową, model danych oraz decyzje projektowe odpowiada autor projektu; AI pełniło wyłącznie rolę wsparcia przy wdrożeniu technicznym i redakcji.
3. **Narzędzie do nauki i diagnostyki** — modele AI służyły do szybszego zrozumienia używanych narzędzi i analizy błędów konfiguracyjnych, a nie do zastąpienia samodzielnej pracy.

### Cel wykorzystania

Głównym celem włączenia narzędzi AI do procesu wytwórczego było przyspieszenie pracy nad powtarzalnymi elementami kodu (*boilerplate*), testami jednostkowymi oraz dokumentacją. Pozwoliło to sprawnie zintegrować rozbudowany stos technologiczny (FastAPI, React, PostgreSQL, Redis, Nginx, Prometheus, Grafana) w ograniczonym czasie semestralnym, przy jednoczesnym zachowaniu pełnej kontroli nad jakością i działaniem aplikacji.

###  Spis wymagań dotyczących projektu:

## wymagania dot. backendu (ujawniane KM1):

- min. 4 endpointy
    - GET: pojedynczy zasób
    - GET: lista zasobów
    - POST
    - PUT/PATCH lub DELETE
- format wymiany danych: JSON, udokumentowany w README
- podstawowa walidacja danych wejściowych, np. kod 400 przy błędnych danych
- kod 404 dla nieistniejącego zasobu
- endpoint /health
- healthcheck w compose korzystający z /health oraz depends_on: condition: service_healthy
- konfiguracja przez zmienne środowiskowe

## wymagania dot. bazy danych (ujawniane KM2):

- gotowy oficjalny obraz, np. : postgres, mysql, mongo
- dane trwałe na nazwanym wolumenie
- minimum dwie powiązane tabele lub kolekcje
- skrypt inicjalizujący: schemat i dane startowe
- brak opublikowanego portu; baza dostępna dla backend przez sieć compose

## wymagania dot. frontendu (ujawniane KM2):

- min. dwa ekrany / widoki
- komunikacja wyłącznie z API backendu
- własny Dockerfile (nie tylko bind mount)

## wymagania dot. monitoringu (ujawniane KM3):

- Prometheus + Grafana w compose
- endpoint `/metrics` na backendzie
- scrape metryk backendu przez Prometheusa
- dashboard w Grafanie z min. 2 panelami

## wymagania dot. alertów (ujawniane KM4):

- strumień zdarzeń: zapis wydatku wywołuje sprawdzenie reguły
- prosta reguła progowa: suma wydatków podróży > budżet × `ALERT_BUDGET_RATIO`
- zapis alertów w osobnej tabeli `alerts` powiązanej z `trips`
- widok alertów: trzeci ekran frontendu
