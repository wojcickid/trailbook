# Contributing to Trailbook

Thanks for your interest! Issues and pull requests are welcome.

## Development setup

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,garmin]"
TRAILBOOK_DEMO=1 TRAILBOOK_DATA_DIR=/tmp/trailbook python -m trailbook
```

The app runs at <http://localhost:8080> with demo data. No Strava account is needed for development:
tests use a fake Strava client, demo mode uses generated activities.

## Project layout

| Path | Contents |
|---|---|
| `trailbook/app.py` | HTTP API, Strava OAuth flow, serving the frontend |
| `trailbook/strava.py` | Strava API client |
| `trailbook/sync.py` | background synchronisation, rate-limit handling |
| `trailbook/archive.py` | import of the Strava archive (`activities.csv`) |
| `trailbook/tracks.py` | route geometry from GPX/TCX/FIT files, simplification, encoded polylines |
| `trailbook/trackimport.py` | background reading of route files from an imported archive |
| `trailbook/sports.py` | sport groups (running, walking, cycling, …) |
| `trailbook/stats.py` | dashboard, period summaries, records and heatmap queries |
| `trailbook/demo.py` | generated demo activities |
| `trailbook/static/format.js` | pure formatting helpers of the frontend, tested in `tests/js/` |
| `trailbook/static/` | frontend (plain HTML/CSS/JS, no build step), translations in `i18n/`, Leaflet in `vendor/` |
| `tests/` | pytest suite |

## Before opening a pull request

- `ruff check .` and `ruff format --check .` pass.
- `pytest` passes; new behaviour comes with tests.
- `node --test tests/js/*.test.js` passes (Node 22): pure helpers of the frontend live in
  `trailbook/static/format.js` and are tested there.
- User-facing texts are added to **both** `trailbook/static/i18n/en.json` and `pl.json`
  (a test checks that the keys match).
- Never commit real activity data, Strava credentials or tokens. Use demo data for screenshots.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/): `feat: …`, `fix: …`, `docs: …`,
`test: …`, `refactor: …`, `chore: …`. Keep the subject under 72 characters.

## Strava API rules

Trailbook must follow the [Strava API Agreement](https://www.strava.com/legal/api) and
[brand guidelines](https://developers.strava.com/guidelines/): no “Strava” in names, only
“Powered by Strava” / “Compatible with Strava”, “View on Strava” links, data shown only to its owner,
no use of Strava data in AI models.
