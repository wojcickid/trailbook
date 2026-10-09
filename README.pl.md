# Trailbook

[English](README.md) · **Polski**

Samodzielnie hostowane statystyki biegowe z własnego konta Strava. Trailbook działa na Twoim serwerze,
pobiera aktywności przez Strava API i trzyma je w lokalnej bazie. Bez kont, bez chmury, bez śledzenia.

<p>
  <img src="docs/screenshots/dashboard-desktop.png" alt="Pulpit na komputerze" width="68%">
  <img src="docs/screenshots/dashboard-phone.png" alt="Pulpit na telefonie" width="22%">
</p>

> Zrzuty ekranu pokazują tryb demo z wymyślonymi aktywnościami.

## Funkcje

- **Pulpit**: ten tydzień, miesiąc i rok w porównaniu z tym samym okresem rok wcześniej, sumy od
  początku, kilometry z 12 ostatnich tygodni, seria tygodni z bieganiem, ostatnie aktywności.
- **Aktywności**: lista na telefonie; na szerokim ekranie tabela z sortowaniem i panelem szczegółów.
- **Dwa układy**: na telefonie jedna kolumna i zakładki na dole, na komputerze menu z boku i siatka.
- **Polski i angielski**, jednostki metryczne i imperialne, jasny i ciemny motyw.
- **Kreator**: wklejasz dane własnej aplikacji API Strava i łączysz konto – bez plików konfiguracyjnych.
- **Tryb demo**: wszystko do wypróbowania na wygenerowanych danych, bez konta w Stravie.

W planach: mapa cieplna tras, kalendarz aktywności, rekordy, oś czasu parkrun, przygotowanie do startu,
forma (tempo a tętno), przebieg butów, podsumowanie roku.

## Szybki start

Wymaga Dockera z Compose.

```sh
git clone <adres-repozytorium> trailbook
cd trailbook
docker compose up -d
```

Otwórz <http://localhost:8090> i przejdź przez kreator. Inny port: skopiuj `.env.example` do `.env`
i ustaw `TRAILBOOK_PORT`.

## Połączenie ze Stravą

Każda instancja Trailbook używa **własnej** aplikacji API w Stravie. Jest darmowa, założenie trwa około
dwóch minut:

1. Wejdź na <https://www.strava.com/settings/api> i utwórz aplikację.
   - **Application Name**: dowolna nazwa bez słowa „Strava”, np. „Mój Trailbook”.
   - **Category**: Visualizer. **Website**: adres Twojego Trailbook.
   - **Authorization Callback Domain**: nazwa hosta, pod którą otwierasz Trailbook (pokazuje ją kreator),
     np. `localhost` albo `trailbook.example.com`.
2. Skopiuj **Client ID** i **Client Secret** do kreatora i kliknij **Zapisz**.
3. Kliknij **Połącz ze Stravą** i zezwól na odczyt aktywności.

Pierwsze pobieranie idzie w tle. Nowe aktywności pobierają się co godzinę (do zmiany). Nowe aplikacje
API w Stravie może używać tylko ich właściciel – dokładnie tyle, ile Trailbook potrzebuje.

## Konfiguracja

Wszystkie ustawienia to opcjonalne zmienne środowiskowe (zob. `.env.example`):

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `TRAILBOOK_PORT` | `8090` | Port na hoście (Compose). |
| `TRAILBOOK_PUBLIC_URL` | – | Adres publiczny, potrzebny za reverse proxy, np. `https://trailbook.example.com`. |
| `TRAILBOOK_SYNC_INTERVAL` | `3600` | Sekundy między synchronizacjami (minimum 300). |
| `TRAILBOOK_DEMO` | – | `1` uruchamia z danymi demo zamiast kreatora. |
| `TRAILBOOK_DATA_DIR` | `data` (`/data` w Dockerze) | Gdzie leży baza. |

Język i jednostki zmienia się w aplikacji.

## Twoje dane i regulamin Stravy

- Wszystko jest w jednym pliku SQLite w wolumenie z danymi: aktywności, Client Secret i tokeny OAuth.
  Poza zapytaniami do Stravy nic nie opuszcza Twojego serwera.
- **Rozłącz i usuń wszystkie dane** w Ustawieniach cofa dostęp Trailbook w Stravie i usuwa wszystko,
  co Trailbook zapisał.
- Regulamin Strava API pozwala pokazywać Twoje dane **tylko Tobie**. Nie wystawiaj Trailbook publicznie;
  używaj go w sieci domowej, przez VPN albo za własnym logowaniem. Danych ze Strava API nie wolno
  używać do trenowania ani zasilania modeli AI.

Trailbook nie jest powiązany ze Stravą ani przez nią wspierany. Powered by Strava.

## Rozwój

Wymaga Pythona 3.12+.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
TRAILBOOK_DEMO=1 python -m trailbook      # http://localhost:8080
pytest                                    # testy
ruff check . && ruff format --check .     # lint
```

Szczegóły w [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencja

[MIT](LICENSE)
