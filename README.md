# Trailbook

**English** · [Polski](README.pl.md)

Self-hosted running statistics from your own Strava account. Trailbook runs on your server, downloads your
activities through the Strava API and keeps them in a local database. No accounts, no cloud, no tracking.

<p>
  <img src="docs/screenshots/dashboard-desktop.png" alt="Dashboard on a desktop" width="68%">
  <img src="docs/screenshots/dashboard-phone.png" alt="Dashboard on a phone" width="22%">
</p>

> Screenshots show demo mode with made-up activities.

## Features

- **Dashboard**: this week, month and year compared with the same period last year, all-time totals,
  weekly distance for the last 12 weeks, streak of weeks with at least one run, recent activities.
- **Activities**: a list on phones; a sortable table with a detail panel on wide screens.
- **Two layouts**: one column with bottom tabs on phones, a sidebar and a grid on desktops.
- **English and Polish**, metric and imperial units, light and dark theme.
- **Setup wizard**: paste the details of your own Strava API application and connect – no config files.
- **Demo mode**: try everything with generated data, without a Strava account.

Planned: heatmap of routes, activity calendar, personal records, parkrun timeline, race preparation,
fitness trend (pace vs heart rate), shoe mileage, year in review.

## Quick start

Requires Docker with Compose.

```sh
git clone <repository-url> trailbook
cd trailbook
docker compose up -d
```

Open <http://localhost:8090> and follow the wizard. To use another port, copy `.env.example` to `.env`
and set `TRAILBOOK_PORT`.

## Connecting Strava

Every Trailbook instance uses its **own** Strava API application. It is free and takes about two minutes:

1. Go to <https://www.strava.com/settings/api> and create an application.
   - **Application Name**: anything without the word “Strava”, e.g. “My Trailbook”.
   - **Category**: Visualizer. **Website**: the address of your Trailbook.
   - **Authorization Callback Domain**: the host name you open Trailbook with (shown in the wizard),
     e.g. `localhost` or `trailbook.example.com`.
2. Copy the **Client ID** and **Client Secret** into the wizard and click **Save**.
3. Click **Connect with Strava** and allow reading your activities.

The first download runs in the background. New activities are fetched every hour (configurable).
New Strava API applications can only be used by their owner, which is exactly what Trailbook needs.

## Configuration

All settings are optional environment variables (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `TRAILBOOK_PORT` | `8090` | Port on the host (Compose). |
| `TRAILBOOK_PUBLIC_URL` | – | Public address, needed behind a reverse proxy, e.g. `https://trailbook.example.com`. |
| `TRAILBOOK_SYNC_INTERVAL` | `3600` | Seconds between synchronisations (minimum 300). |
| `TRAILBOOK_DEMO` | – | `1` starts with demo data instead of the wizard. |
| `TRAILBOOK_DATA_DIR` | `data` (`/data` in Docker) | Where the database is stored. |

Language and units are changed in the app.

## Your data and Strava's terms

- Everything is stored in one SQLite file in the data volume: activities, the Client Secret and OAuth
  tokens. Nothing leaves your server except requests to Strava.
- **Disconnect and delete all data** in Settings revokes Trailbook's access on Strava and deletes
  everything Trailbook stored.
- Strava's API terms allow showing your data **only to you**. Do not expose Trailbook publicly; use it
  on your home network, over a VPN or behind your own login. Data from the Strava API may not be used
  to train or feed AI models.

Trailbook is not affiliated with or endorsed by Strava. Powered by Strava.

## Development

Requires Python 3.12+.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
TRAILBOOK_DEMO=1 python -m trailbook      # http://localhost:8080
pytest                                    # tests
ruff check . && ruff format --check .     # lint
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## License

[MIT](LICENSE)
