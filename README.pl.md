# Trailbook

[English](README.md) · **Polski**

Samodzielnie hostowane statystyki biegowe z własnego konta Strava. Trailbook działa na Twoim serwerze,
wczytuje aktywności z darmowego archiwum Stravy albo przez Strava API i trzyma je w lokalnej bazie.
Bez kont, bez chmury, bez śledzenia.

<p>
  <img src="docs/screenshots/dashboard-desktop.png" alt="Pulpit na komputerze" width="68%">
  <img src="docs/screenshots/dashboard-phone.png" alt="Pulpit na telefonie" width="22%">
</p>

<p>
  <img src="docs/screenshots/heatmap-desktop.jpg" alt="Mapa cieplna" width="45%">
  <img src="docs/screenshots/year-desktop.png" alt="Wszystko w liczbach" width="45%">
</p>

> Zrzuty ekranu pokazują tryb demo z wymyślonymi aktywnościami.

## Funkcje

- **Pulpit**: ten tydzień, miesiąc i rok w porównaniu z tym samym okresem rok wcześniej (miesiąc także
  z poprzednim miesiącem), sumy od początku, kilometry (albo przewyższenie, z metrami na km) z 12 ostatnich
  tygodni, seria tygodni z bieganiem, ostatnie aktywności.
- **Obciążenie**: ostatnie 7 dni wobec średniego tygodnia z 4 tygodni wcześniej – dystans i przewyższenie –
  z ostrzeżeniem, gdy objętość skacze (powyżej +30 %, a powyżej +50 % jako duży skok).
- **Kalendarz aktywności**: każdy dzień ostatniego roku jako kolorowy kwadrat, w stylu GitHuba;
  kliknięcie otwiera ten tydzień.
- **Rok w liczbach**: sumy z porównaniem do poprzedniego roku, dni aktywne i najdłuższa seria, sporty,
  najaktywniejszy miesiąc i dzień tygodnia, pora dnia, najdłuższe i najwyższe aktywności, najlepsze wyniki
  na dystansach (z oznaczeniem rekordów życiowych) i kalendarz roku – dla wszystkich sportów albo jednej
  grupy (wtedy karta sportów dzieli ją na rodzaje, np. spacery i wędrówki).
- **Aktywności**: na telefonie lista podzielona na tygodnie z sumami; na szerokim ekranie tygodnie z dniami
  w kolumnach albo tabela z sortowaniem; skok do dowolnego roku i miesiąca.
- **Plan treningowy**: treningi zaplanowane na dni – spokojny, długi, akcent, start, siła, inny sport albo
  wolne, z godziną, dystansem lub czasem i opisem – tydzień po tygodniu na tle tego, co zrobione: bieg
  w dniu zaplanowanego biegu zalicza trening, niezrobione są widoczne, a siłę w domu można odhaczyć ręcznie.
  Każdy tydzień porównuje kilometry z planu i przebiegnięte, pulpit pokazuje dzisiejszy i następny trening (na komputerze cały tydzień).
  Treningi dodajesz pojedynczo albo wczytujesz cały plan z JSON (to samo robi `POST /api/plan`). Wczytany
  plan z nazwą staje się **blokiem** („Q4”, „Styczeń”…): plan otwiera się na bieżącym bloku z jego
  podsumowaniem, a lista bloków pokazuje, jak poszedł każdy; bloki nie nachodzą na siebie. Przy
  połączonym Garminie wysyłasz treningi do kalendarza Garmin Connect – z własnymi krokami (rozgrzewka,
  powtórzenia, tętno albo tempo, ćwiczenia siłowe z seriami i ciężarem), zob. „Wysyłanie planu do Garmina”.
- **Mapa cieplna**: wszystkie trasy na jednej mapie, z filtrem sportu i roku – najczęściej używane ścieżki
  świecą najmocniej. Kliknięcie trasy pokazuje szczegóły; każda aktywność ma też małą mapkę swojej trasy.
- **Trasy**: aktywności pogrupowane w powtarzane trasy (ten sam start, meta, długość i przebieg) – ile razy
  i kiedy, najlepszy czas oraz indeks ukończeń: *i*n to n tras pokonanych co najmniej n razy. Filtr sportu
  i roku.
- **Wyniki**:
  - *Rekordy*: rekordy biegowe na 5 km, 10 km, półmaraton, maraton, 50 km i 100 km, z najlepszym wynikiem
    z ostatnich 12 miesięcy, najlepszym w każdym roku i pięcioma najszybszymi.
  - *Starty*: oznacz bieg jako start (albo dodaj planowany) i zobacz tygodnie przed nim – kilometry
    w tygodniach, najmocniejszy tydzień, najdłuższy bieg, tapering – w porównaniu z przygotowaniami do
    innego startu. Po starcie: pierwszy bieg i 4 tygodnie powrotu na tle przygotowań i innego startu. Listę filtrujesz po dystansie (5 km, 10 km, półmaraton, maraton, 50 km, 100 km+).
  - *Forma*: tempo przy 150 ud./min z biegów po drodze z tętnem, w miesiącach i teraz wobec 3 miesięcy
    i roku temu, oraz tempo względem tętna z ostatnich 90 dni.
  - *Cele*: roczne cele dla sportu – dystans, czas albo przewyższenie, własna liczba albo „pobić rok X”.
    Postęp wobec liniowego planu na dziś i wobec roku do pobicia, potrzebne tempo na tydzień do końca roku,
    rata na bieżący tydzień i prognoza z mediany tygodni z ostatnich 8 tygodni (jeden długi start jej nie
    zawyża); w planie, na styk albo cel odjeżdża. Widoczne też na pulpicie. Do tego cele na każdy tydzień
    albo miesiąc: stała liczba, którą zmienisz od tego lub następnego okresu albo tylko na jeden (minione
    okresy zachowują swój cel), albo cel automatyczny – średnia z poprzednich tygodni lub miesięcy plus
    kilka procent, w podanych granicach. Cele na dystans biegu idą za planem treningowym, jeśli go masz,
    a bez niego za równym podziałem na dni.
- **Podsumowanie roku do udostępnienia**: obraz na Story i rolka (seria obrazów) na Instagram za dowolny
  rok – liczby, mapa tras, która nie zdradza, gdzie mieszkasz, miesiące, wyróżnienia, cele i trasy.
- **Dwa układy**: na telefonie jedna kolumna i zakładki na dole, na komputerze menu z boku i siatka.
- **Polski i angielski**, jednostki metryczne i imperialne, tryb jasny i ciemny oraz jedenaście motywów
  kolorystycznych, w tym pięć pastelowych (łatwo odróżnić dwie instancje w jednym domu).
- **Dwie drogi**: import darmowego archiwum Stravy (ZIP) albo połączenie przez Strava API z automatycznym
  pobieraniem (wymaga subskrypcji Strava, zob. niżej). Prowadzi kreator – bez plików konfiguracyjnych.
- **Garmin Connect (eksperymentalnie)**: nowe aktywności prosto z konta Garmin, raz na dobę o wybranej godzinie
  i przyciskiem „Pobierz teraz” – z trasami z oryginalnych plików. Na wgranym archiwum Stravy dokłada to, co
  przyszło po jego ostatniej aktywności, i zastępuje aktywności dodane ręcznie. Korzysta z nieoficjalnej
  biblioteki [python-garminconnect](https://github.com/cyberjunky/python-garminconnect), więc może przestać
  działać, gdy Garmin coś zmieni; zob. „Opcja 3” niżej.
- **Tryb demo**: wszystko do wypróbowania na wygenerowanych danych, bez konta w Stravie.

W planach: najlepsze odcinki w dłuższych biegach, oś czasu parkrun, przebieg butów.

## Szybki start

Wymaga Dockera z Compose.

```sh
git clone <adres-repozytorium> trailbook
cd trailbook
docker compose up -d
```

Otwórz <http://localhost:8090> i wybierz, jak wczytać aktywności. Inny port: skopiuj `.env.example` do `.env`
i ustaw `TRAILBOOK_PORT`.

Jedna instancja pokazuje jedną osobę. Dla kolejnej sklonuj repozytorium do drugiego katalogu i daj jej `.env`
własne `COMPOSE_PROJECT_NAME` (od niego zależy też nazwa wolumenu z danymi), `TRAILBOOK_CONTAINER`
i `TRAILBOOK_PORT`, a jeśli chcesz, także własne `TRAILBOOK_NAME`.

## Wczytanie aktywności

### Opcja 1: archiwum Stravy (za darmo)

1. Na strava.com otwórz **Ustawienia → Moje konto → Pobierz swoje konto** i kliknij **Poproś o archiwum**.
2. Strava wyśle e-mailem link do pliku ZIP, zwykle w ciągu kilku godzin.
3. W Trailbook wgraj cały ZIP (albo sam `activities.csv` z niego) w kreatorze albo w Ustawieniach.

Nowsze archiwum możesz wgrać w każdej chwili – aktywności się zaktualizują, nie zdublują. Daty
w archiwum są w UTC; Trailbook przelicza je na strefę czasową Twojej przeglądarki. Do mapy cieplnej wgraj
**cały ZIP**: trasy są odczytywane z plików aktywności (GPX, TCX i FIT) w tle, co przy tysiącach aktywności
trwa kilka minut.

**Między dwoma archiwami** możesz dodawać aktywności ręcznie (Aktywności → **Dodaj aktywność**: sport,
data, dystans, czas, opcjonalnie nazwa, przewyższenie i tętno). Liczą się wszędzie poza mapą cieplną
i są oznaczone ✍. Ustawienia i pulpit pokazują, do którego dnia sięga archiwum i ile aktywności dodano
ręcznie. Po wgraniu nowszego archiwum aktywności dodane ręcznie do dnia jego ostatniej aktywności są
usuwane – zastępują je prawdziwe, a oznaczony na nich start przechodzi na prawdziwą aktywność.

### Opcja 2: Strava API (wymaga subskrypcji Strava)

Od lipca 2026 Strava udostępnia dane tylko aplikacjom API, których **właściciel ma płatną subskrypcję
Strava**; bez niej aplikacja dostaje status „Inactive”, a Trailbook pokazuje o tym komunikat. Z subskrypcją
nowe aktywności pobierają się same co godzinę.

Każda instancja Trailbook używa **własnej** aplikacji API w Stravie. Założenie trwa około dwóch minut:

1. Wejdź na <https://www.strava.com/settings/api> i utwórz aplikację.
   - **Application Name**: dowolna nazwa bez słowa „Strava”, np. „Mój Trailbook”.
   - **Category**: Visualizer. **Website**: adres Twojego Trailbook.
   - **Authorization Callback Domain**: nazwa hosta, pod którą otwierasz Trailbook (pokazuje ją kreator),
     np. `localhost` albo `trailbook.example.com`.
2. Skopiuj **Client ID** i **Client Secret** do kreatora i kliknij **Zapisz**.
3. Kliknij **Połącz ze Stravą** i zezwól na odczyt aktywności.

Pierwsze pobieranie idzie w tle. Nowe aktywności pobierają się co godzinę (do zmiany). Nowe aplikacje
API w Stravie może używać tylko ich właściciel – dokładnie tyle, ile Trailbook potrzebuje.

### Opcja 3: Garmin Connect (eksperymentalnie)

Ustawienia → Garmin Connect (albo strona pierwszego uruchomienia): e-mail i hasło do Garmina oraz kod, który
Garmin wysyła przy weryfikacji dwuetapowej. Trailbook zapisuje tylko sesję (`garmin/` w katalogu danych),
nigdy hasła. Nowe aktywności pobierają się raz na dobę (domyślnie o 5:00 w strefie czasowej przeglądarki;
można wyłączyć) i przyciskiem „Pobierz teraz”, najwyżej co 5 minut. Zwykły dzień to kilka zapytań: jedna strona
listy aktywności i oryginalny plik każdej nowej (trasa); gdy Garmin odpowie „za dużo zapytań”, Trailbook czeka
do następnego pobrania.

- Przy wcześniej wgranym archiwum Stravy archiwum zostaje historią, a Garmin dokłada wszystko, co zaczęło się po
  jego ostatniej aktywności. Aktywności dodane ręcznie są zastępowane do dnia najnowszej aktywności z Garmina
  (oznaczony na nich start przechodzi na aktywność z Garmina). Późniejszy import archiwum dokłada tylko
  aktywności starsze niż pierwsza z Garmina.
- Bez archiwum Garmin przynosi całą historię (trasy dochodzą przy kolejnych pobraniach, po 100 naraz).
- To nieoficjalne API, którego regulamin Garmina nie przewiduje – loguje się tak jak aplikacja Garmin Connect.
  Może w każdej chwili przestać działać; pobrane dane zostają. Obraz Dockera ma bibliotekę; przy zwykłej
  instalacji `pip install "trailbook[garmin]"`.

#### Wysyłanie planu do Garmina

Przy połączonym Garminie zakładka Plan wysyła treningi do kalendarza Garmin Connect – „Wyślij do Garmina” dla
zakresu dni (od dziś; minione dni i wolne są pomijane) albo „Wyślij ponownie” / „Usuń z Garmina” przy jednym
treningu. Zegarek pobiera je przy synchronizacji. Treningi o tej samej treści dzielą jeden trening w bibliotece
Garmina; znaczek w planie pokazuje, co jest w Garminie i co zmieniło się po wysłaniu. Usuwając wysłany trening,
Trailbook pyta, czy usunąć go też z Garmina. Wysyłanie odbywa się tylko na żądanie.

Trening idzie jako jeden krok na cały dystans albo czas, albo z własnymi krokami (`steps`, w formularzu
treningu w „Zaawansowane” albo w importowanym JSON):

```json
[
  {"type": "warmup", "time": 900},
  {"repeat": 6, "steps": [{"type": "interval", "time": 20}, {"type": "recovery", "time": 60}]},
  {"type": "cooldown", "distance": 3500, "hr": [90, 140]}
]
```

- `type`: `warmup`, `interval`, `recovery`, `rest`, `cooldown` albo `other`; koniec po `distance` (metry) albo
  `time` (sekundy), bez nich – przyciskiem okrążenia; opcjonalny cel `hr` [od, do] albo `pace` [od, do]
  (sekundy na km) i `note` widoczna na zegarku.
- Powtórzenia: `{"repeat": n, "steps": [...], "skip_last_rest": true}` (jeden poziom).
- Siła: `{"exercise": "LUNGE/DUMBBELL_BULGARIAN_SPLIT_SQUAT", "sets": 3, "reps": 10, "rest": 30, "weight": 12,
  "note": "..."}` albo `"time": 45` zamiast `reps`; nazwy ćwiczeń to `KATEGORIA/ĆWICZENIE` z katalogu Garmina
  (zob. `garminconnect.exercises`), ciężar w kg.

## API

Wszystko, co pokazuje strona, pochodzi z API w JSON, opisanego pod **`/api/docs`** (Swagger UI serwowany
przez samą aplikację; surowy schemat pod `/openapi.json`). Przydaje się do własnych skryptów – np. żeby
pokazać kilometry z tego tygodnia na domowym pulpicie albo wczytać plan treningowy przez `POST /api/plan`.

Nie ma logowania: trzymaj Trailbook w sieci domowej albo za VPN, bo każdy, kto do niego dotrze, może
wszystko odczytać i zmienić. `POST /api/reset` usuwa wszystkie dane. Zmiany wysłane z innej strony otwartej
w przeglądarce (CSRF) są odrzucane.

## Konfiguracja

Wszystkie ustawienia to opcjonalne zmienne środowiskowe (zob. `.env.example`):

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `TRAILBOOK_PORT` | `8090` | Port na hoście (Compose). |
| `TRAILBOOK_CONTAINER` | `trailbook` | Nazwa kontenera (Compose); zmień dla drugiej instancji. |
| `TRAILBOOK_NAME` | `Trailbook` | Jak instancja nazywa się na stronie: tytuł karty, logo, powitanie i komunikaty. |
| `TZ` | `UTC` | Twoja strefa czasowa, np. `Europe/Warsaw`: dni, tygodnie i lata zmieniają się o Twojej północy. |
| `TRAILBOOK_ALLOWED_HOSTS` | – | Nazwy hostów i adresy IP (po przecinku), na które serwer odpowiada (ochrona przed DNS rebinding). |
| `TRAILBOOK_PUBLIC_URL` | – | Adres publiczny, potrzebny za reverse proxy, np. `https://trailbook.example.com`. |
| `TRAILBOOK_SYNC_INTERVAL` | `3600` | Sekundy między synchronizacjami (minimum 300). |
| `TRAILBOOK_DEMO` | – | `1` uruchamia z danymi demo zamiast kreatora. |
| `TRAILBOOK_DATA_DIR` | `data` (`/data` w Dockerze) | Gdzie leży baza. |
| `TRAILBOOK_MAP_TILES` | OpenStreetMap | Szablon adresu kafelków mapy, np. `https://tile.example.com/{z}/{x}/{y}.png`. |
| `TRAILBOOK_MAP_ATTRIBUTION` | OpenStreetMap | Opis źródła mapy pokazywany na mapie (HTML). |

Język i jednostki zmienia się w aplikacji.

## Twoje dane i regulamin Stravy

- Wszystko jest w jednym pliku SQLite w wolumenie z danymi: aktywności, Client Secret i tokeny OAuth.
  Poza zapytaniami do Stravy nic nie opuszcza Twojego serwera.
- **Rozłącz i usuń wszystkie dane** w Ustawieniach cofa dostęp Trailbook w Stravie i usuwa wszystko,
  co Trailbook zapisał.
- Regulamin Strava API pozwala pokazywać Twoje dane **tylko Tobie**. Nie wystawiaj Trailbook publicznie;
  używaj go w sieci domowej, przez VPN albo za własnym logowaniem. Danych ze Strava API nie wolno
  używać do trenowania ani zasilania modeli AI.

- Mapa cieplna pokazuje, gdzie zaczynasz i kończysz większość aktywności – zwykle tam, gdzie mieszkasz.
  Pamiętaj o tym, zanim udostępnisz zrzut ekranu.
- Kafelki mapy są domyślnie z OpenStreetMap. Ich
  [zasady korzystania](https://operations.osmfoundation.org/policies/tiles/) pasują do użytku osobistego;
  przy większym ruchu ustaw `TRAILBOOK_MAP_TILES` na innego dostawcę albo własny serwer kafelków.

Trailbook nie jest powiązany ze Stravą ani przez nią wspierany. Powered by Strava.

## Rozwój

Wymaga Pythona 3.12+.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,garmin]"
TRAILBOOK_DEMO=1 python -m trailbook      # http://localhost:8080
pytest                                    # testy
ruff check . && ruff format --check .     # lint
```

Szczegóły w [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencja

[MIT](LICENSE). Dołączony kod i dane innych autorów: [Leaflet](https://leafletjs.com) 1.9.4 (BSD-2-Clause,
`trailbook/static/vendor/leaflet/LICENSE`) oraz granice państw z [Natural Earth](https://www.naturalearthdata.com)
(domena publiczna, `trailbook/static/vendor/naturalearth/`), [Swagger UI](https://github.com/swagger-api/swagger-ui)
5.17.14 dla `/api/docs` (Apache-2.0, `trailbook/static/vendor/swagger-ui/LICENSE`).
