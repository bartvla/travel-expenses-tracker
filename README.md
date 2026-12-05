# travel-expenses-tracker

Aplikacja do śledzenia wydatków z podróży: frontend (React) + backend (FastAPI) + baza danych w kontenerze.

## Wymagania

- Docker z wtyczką Compose — wystarcza do uruchomienia całej aplikacji.

Tylko do pracy nad kodem poza kontenerami:

- [uv](https://docs.astral.sh/uv/) — zarządzanie środowiskiem backendu,
- Node.js — frontend.

## Konfiguracja

Plik `.env` jest **opcjonalny**. Każda zmienna w `compose.yaml` ma wartość domyślną (składnia `${ZMIENNA:-domyślna}`), więc stack startuje z czystego klonu bez żadnej konfiguracji. Domyślne dane logowania to `admin` / `change_me` — zarówno do bazy, jak i do Grafany.

Żeby ustawić własne hasła lub progi alertów, utwórz `.env` na podstawie szablonu:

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

Frontend to React (JavaScript, pliki `.jsx`) budowany Vite. Ma trzy ekrany: listę podróży, szczegóły wybranej podróży z jej wydatkami oraz listę alertów. Dane pobiera wyłącznie z API backendu, przez funkcje w `src/api.js`.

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
| `expense_id` | INTEGER | nie | Wydatek, który wyzwolił alert; po jego usunięciu pole przyjmuje NULL |
| `rule` | ENUM | tak | `budget_warning`, `budget_exceeded`, `large_expense`, `daily_spike` |
| `severity` | ENUM | tak | `info`, `warning`, `critical` |
| `message` | VARCHAR(255) | tak | Gotowy opis dla interfejsu |
| `observed_value` | DECIMAL(12,2) | tak | Zmierzona wartość |
| `threshold_value` | DECIMAL(12,2) | tak | Próg, który został przekroczony |
| `acknowledged_at` | TIMESTAMP (UTC) | nie | NULL oznacza alert otwarty |
| `created_at` | TIMESTAMP (UTC) | tak | Data utworzenia |

`observed_value` i `threshold_value` są zapisane obok siebie po to, żeby alert dał się zrozumieć bez ponownego przeliczania czegokolwiek — widać wprost „1045,00 przy progu 900,00”.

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
- Alert może wskazywać wydatek (`expenses.id` → `alerts.expense_id`). Usunięcie wydatku zeruje to wskazanie, ale alert zostaje — fakt przekroczenia progu nadal miał miejsce.
- Wpis historii wskazuje rekord parą (`entity_type`, `entity_id`), a podróż przez `trip_id`. To powiązanie logiczne, **bez klucza obcego** — historia ma przetrwać usunięcie rekordu, którego dotyczy.

### Skrypty inicjalizujące

Są dwa skrypty, o różnym przeznaczeniu:

| Skrypt | Kiedy działa | Czy kasuje dane |
|---|---|---|
| `backend/init_db.py` | automatycznie, jako usługa `init` przy każdym `docker compose up` | nie — dane startowe wstawia tylko do pustej bazy |
| `backend/reset_db.py` | ręcznie, gdy chcesz wrócić do stanu początkowego | **tak** |

Schemat tworzy `init` jeszcze przed startem backendu. Przy `--scale backend=N` repliki nie próbują więc tworzyć tabel i typów ENUM jednocześnie, a to mogłoby skończyć się błędem `duplicate key` w katalogu systemowym Postgresa.

`backend/reset_db.py` odtwarza schemat od zera i wstawia dane startowe: sześć podróży wraz z ich wydatkami (14 rekordów w `expenses`), a następnie przepuszcza te wydatki przez reguły alertów, co daje 6 wierszy w `alerts`. Alerty utworzone przy tym przez reguły trafiają do `change_history` z autorem `system`; podróże i wydatki z danych startowych nie mają wpisów historii. **Kasuje wszystkie dane** — tabele są najpierw usuwane, a potem tworzone na nowo.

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
| GET | `/api/alerts` | Lista alertów; filtry `trip_id`, `rule`, `open_only` | 200 |
| GET | `/api/alerts/{alert_id}` | Jeden alert | 200 |
| GET | `/api/trips/{trip_id}/alerts` | Alerty danej podróży | 200 |
| PATCH | `/api/alerts/{alert_id}/acknowledge` | Potwierdzenie (zamknięcie) alertu | 200 |
| DELETE | `/api/alerts/{alert_id}` | Usunięcie alertu | 200 |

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
| `DELETE` na podróży, wydatku lub alercie | `delete` z ostatnimi wartościami rekordu |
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

Metryki zbiera **Prometheus**, a wykresy rysuje **Grafana**. Obie usługi startują razem z resztą stacku (`docker compose up -d`) i nie wymagają żadnej konfiguracji w UI.

### Zbierane metryki

| Metryka | Typ | Opis |
|---|---|---|
| `http_requests_total{handler,method,status}` | Counter | Łączna liczba żądań. Licznik tylko rośnie, więc sama wartość niewiele mówi — sens ma dopiero `rate()`, czyli liczba żądań na sekundę |
| `http_request_duration_seconds{handler,method}` | Histogram | Czas odpowiedzi w koszykach; z koszyków `histogram_quantile()` wylicza percentyle |
| `http_request_size_bytes`, `http_response_size_bytes` | Summary | Rozmiary żądań i odpowiedzi |
| `alerts_created_total{rule,severity}` | Counter | Liczba zapisanych alertów (patrz [Alerty](#alerty)) |

Etykieta `handler` zawiera **wzorzec ścieżki** (`/api/trips/{trip_id}`), a nie konkretne id. Gdyby trafiało tam `/api/trips/7`, każda podróż tworzyłaby osobną serię czasową i liczba serii rosłaby w nieskończoność.

Granice koszyków histogramu ustawia `LATENCY_BUCKETS` w `backend/metrics.py`. Domyślne koszyki biblioteki to `(0.1, 0.5, 1)` — przy lokalnym API wszystkie żądania wpadają do pierwszego z nich, więc p95 zawsze wychodzi 0,095 s i wykres jest płaską linią. Dlatego progi są zagęszczone poniżej 100 ms.

Podgląd surowych metryk:

```sh
docker compose exec prometheus wget -qO- http://backend:8000/metrics | head -40
```

### Panele dashboardu

Dashboard **Travel Expenses – backend** jest dostępny w Grafanie od razu po starcie. Ma trzy panele:

| Panel | Zapytanie PromQL | Co pokazuje |
|---|---|---|
| Żądania na sekundę wg endpointu | `sum by (handler) (rate(http_requests_total{job="backend"}[1m]))` | Natężenie ruchu na każdym endpoincie, uśrednione z ostatniej minuty |
| Czas odpowiedzi p95 wg endpointu | `histogram_quantile(0.95, sum by (le, handler) (rate(http_request_duration_seconds_bucket{job="backend"}[5m])))` | 95. percentyl czasu odpowiedzi — 95% żądań jest obsłużonych szybciej niż pokazana wartość |
| Alerty wg reguły | `sum by (rule) (increase(alerts_created_total[5m]))` | Ile alertów każdej reguły przybyło w oknie czasowym |

Świeżo uruchomiony dashboard jest pusty, bo `rate()` potrzebuje co najmniej dwóch odczytów w oknie czasowym. Żeby zobaczyć dane, trzeba wygenerować ruch i odczekać kilkanaście sekund:

```sh
for i in $(seq 1 200); do curl -s -o /dev/null localhost:8080/api/trips; sleep 0.3; done
```

## Alerty

Backend wykrywa nietypowe wydatki regułami progowymi i zapisuje je jako alerty. Nie ma tu uczenia maszynowego ani statystyki — to jawne, czytelne progi liczone względem budżetu podróży.

### Jak to działa

Zapis wydatku jest **zdarzeniem**. Endpoint nie liczy niczego sam — zgłasza zdarzenie do silnika reguł w `backend/alerts.py`:

```
POST /api/trips/1/expenses
  → INSERT wydatku + wpis historii (jeszcze bez commita)
  → process_expense_event(): dolicza sumę podróży i sumę dnia
  → każda reguła sprawdza swój próg
  → naruszenie → INSERT do alerts + wpis historii (autor „system”)
  → COMMIT — wydatek, alerty i historia razem, w jednej transakcji
  → alerts_created_total++ (dopiero po udanym commicie)
  → zwrot 201
```

Ocena jest synchroniczna, w tym samym żądaniu — bez kolejki i bez brokera. Dzięki temu efekt jest natychmiastowy i deterministyczny: dodajesz wydatek, odświeżasz ekran alertów, alert tam jest. To samo dzieje się przy `PUT /api/expenses/{id}`, bo zmiana kwoty też może przekroczyć próg.

Dodanie nowej reguły sprowadza się do dopisania funkcji i wciągnięcia jej na listę `RULES` — endpointy zostają nietknięte.

### Reguły

| Reguła | Warunek | Waga | Zmienna środowiskowa |
|---|---|---|---|
| `budget_warning` | suma wydatków ≥ 80% budżetu | `warning` | `ALERT_BUDGET_WARN_RATIO` |
| `budget_exceeded` | suma wydatków > 100% budżetu | `critical` | `ALERT_BUDGET_RATIO` |
| `large_expense` | pojedynczy wydatek > 40% budżetu | `warning` | `ALERT_LARGE_EXPENSE_SHARE` |
| `daily_spike` | wydatki z jednego dnia > 3 × (budżet ÷ długość podróży) | `warning` | `ALERT_DAILY_SPIKE_FACTOR` |

Progi są konfigurowane zmiennymi środowiskowymi i mają wartości domyślne wpisane w `compose.yaml`, więc `.env` jest w tej części opcjonalny.

Dwie reguły budżetowe wykluczają się nawzajem — przekroczenie ma pierwszeństwo przed ostrzeżeniem, więc jeden wydatek nie wygeneruje obu naraz. Podróże bez ustawionego `budget` są pomijane przez wszystkie reguły, bo nie ma od czego liczyć progu. `daily_spike` wymaga dodatkowo `end_date`, bez którego nie da się wyznaczyć długości podróży.

### Deduplikacja

Bez zabezpieczenia każdy kolejny wydatek po przekroczeniu budżetu tworzyłby nowy alert tej samej reguły. Pilnuje tego **częściowy indeks unikalny** na tabeli `alerts`:

```sql
CREATE UNIQUE INDEX uq_alerts_open_per_rule
    ON alerts (trip_id, rule) WHERE acknowledged_at IS NULL;
```

Dla danej podróży może istnieć tylko jeden **niepotwierdzony** alert z danej reguły; zapis idzie przez `INSERT ... ON CONFLICT DO NOTHING`. Potwierdzenie alertu wypełnia `acknowledged_at`, wiersz wypada z indeksu i ta sama reguła może zadziałać ponownie.

Ograniczenie stoi w bazie, a nie w kodzie, i to jest istotne: przy `docker compose up --scale backend=N` sprawdzenie „czy taki alert już istnieje” wykonane w Pythonie przegrywa wyścig między równoległymi żądaniami trafiającymi na różne repliki. Baza jest jedynym wspólnym punktem synchronizacji.

### Widok alertów

Trzeci ekran frontendu, dostępny przyciskiem **Alerty** w pasku górnym. Przycisk pokazuje liczbę otwartych alertów. Lista ma przełącznik „tylko otwarte” i przycisk *Potwierdź* przy każdym otwartym alercie; potwierdzone zostają widoczne, ale są wyszarzone i opatrzone datą.

### Metryka i panel

Licznik `alerts_created_total{rule,severity}` rośnie przy każdym zapisanym alercie, a panel **Alerty wg reguły** rysuje `sum by (rule) (increase(alerts_created_total[5m]))`.

Świadomie nie ma tu wskaźnika typu Gauge z liczbą otwartych alertów czytaną z bazy. Przy kilku replikach backendu każda zgłaszałaby tę samą liczbę z tej samej bazy, więc `sum()` w PromQL pokazałby wynik przemnożony przez liczbę replik. Licznik jest od tego wolny — każda replika zlicza własne zapisy, a `sum()` je składa. Liczbę otwartych alertów frontend bierze z `GET /api/alerts?open_only=true`.

Alerty utworzone przez `reset_db.py` **nie zwiększają** tego licznika: skrypt działa jako osobny proces, z własnym rejestrem metryk, który znika razem z nim. W bazie te alerty są, ale panel w Grafanie zaczyna się wypełniać dopiero od ruchu przez API. Jest to zgodne z tym, co licznik ma mierzyć — aktywność działającej aplikacji, a nie zasiew bazy.

### Dane startowe

`backend/reset_db.py` po wstawieniu podróży i wydatków przepuszcza je przez te same reguły, co działająca aplikacja — alerty nie są wpisane na sztywno. Na danych startowych powstaje **6 alertów** pokrywających wszystkie cztery reguły.

### Skalowanie a zbieranie metryk

Konfiguracja Prometheusa używa `dns_sd_configs` zamiast `static_configs`. Przy `--scale backend=N` nazwa `backend` ma w sieci compose N rekordów A; `static_configs` odpytywałoby tylko jedną, przypadkową replikę, więc alerty wygenerowane przez pozostałe nie trafiłyby na wykres. Z wykrywaniem przez DNS Prometheus sam znajduje wszystkie repliki i odświeża listę co 10 sekund. Stan celów widać na http://localhost:9090/targets.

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

- strumień zdarzeń: zapis wydatku zgłasza zdarzenie do silnika reguł
- prosta reguła progowa: cztery reguły liczone względem budżetu podróży
- zapis alertów w osobnej tabeli `alerts` powiązanej z `trips` i `expenses`
- widok alertów: trzeci ekran frontendu oraz panel w Grafanie
