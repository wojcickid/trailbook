# Trailbook

**English** · [Polski](README.pl.md)

Self-hosted running statistics from your own Strava account. Trailbook runs on your server, reads your
activities from the free Strava archive or through the Strava API, and keeps them in a local database.
No accounts, no cloud, no tracking.

<p>
  <img src="docs/screenshots/dashboard-desktop.png" alt="Dashboard on a desktop" width="68%">
  <img src="docs/screenshots/dashboard-phone.png" alt="Dashboard on a phone" width="22%">
</p>

<p>
  <img src="docs/screenshots/heatmap-desktop.jpg" alt="Heatmap" width="45%">
  <img src="docs/screenshots/year-desktop.png" alt="All time in numbers" width="45%">
</p>

> Screenshots show demo mode with made-up activities.

## Features

- **Dashboard**: this week, month and year compared with the same period last year (the month also with
  the previous month), all-time totals, weekly distance (or elevation gain, with metres per km) for the
  last 12 weeks, streak of weeks with at least one run, recent activities.
- **Training load**: the last 7 days against the average week of the 4 weeks before – distance and
  elevation gain – with a warning when the volume jumps (over +30 %, and over +50 % as a big jump).
- **Activity calendar**: every day of the last year as a coloured square, GitHub style; a click opens
  that week.
- **Year in review**: totals with the comparison to the previous year, active days and the longest streak,
  sports, the most active month and weekday, time of day, the longest and highest activities, the best
  results on race distances (personal bests marked) and the calendar of the year – for all sports or one
  sport group (then the sports card splits it into sport types, e.g. walks and hikes).
- **Activities**: a list by week with its sums on phones; weeks with days in columns or a sortable table on
  wide screens; a jump to any year and month.
- **Training plan**: workouts planned on days – easy, long, hard, race, strength, cross-training or rest,
  with a time, distance or duration and notes – shown week by week against what you did: runs on the day
  of a planned run count as done, missed ones show up, and strength at home can be ticked by hand. Each
  week compares planned and run kilometres, the dashboard shows today's workout and the next one (the whole week on wide screens). Add
  workouts one by one or import a whole plan as JSON (`POST /api/plan` does the same). Name the import
  and it becomes a **block** of the plan ("Q4", "January"…): the plan opens on the current block with
  its own totals, and a list of blocks shows how each went; blocks never overlap. With Garmin
  connected, send workouts to the Garmin Connect calendar – with their own steps (warm-up, repeats, heart
  rate or pace, strength exercises with sets and weight), see "Sending the plan to Garmin" below.
- **Heatmap**: all your routes on one map, filtered by sport and year – the paths you use most glow
  brightest. Click a route for its details; each activity also shows a small map of its route.
- **Routes**: activities grouped into the routes you repeat (same start, finish, length and way), how
  often and when you did each, your best time, and the completion index: *i*n means n routes done at
  least n times each. Filter by sport and year.
- **Results**:
  - *Records*: running personal bests for 5 km, 10 km, half marathon, marathon, 50 km and 100 km, with
    the best of the last 12 months, the best of every year and the fastest five.
  - *Races*: mark a run as a race (or add a planned one) and see the weeks before it – volume per week,
    peak week, longest run, taper – compared with the build-up to another race. After a race: the first
    run and the 4 weeks back, against the build-up and another race. The list filters by
    distance (5 km, 10 km, half, marathon, 50 km, 100 km+).
  - *Fitness*: pace at 150 bpm from road runs with heart rate, per month and now vs. 3 months and a year
    ago, plus pace against heart rate for the last 90 days.
  - *Goals*: yearly goals for a sport – distance, time or elevation gain, either your own number or
    "beat year X". Progress against a linear plan for today and against the year to beat, the pace needed
    per week until the end of the year, this week's share, and a projection from the median week of the
    last 8 weeks (so one long race does not inflate it); on track, close or slipping away. Shown on the
    dashboard too. Goals for every week or month as well: a fixed number you can change from this or the
    next period on, or for one period only (past periods keep the target they had), or an automatic one
    that follows the average of the weeks or months before plus a few per cent, within your limits.
    Running distance goals follow the training plan when there is one, otherwise an even plan.
- **Year recap to share**: a story image and a reel (a series of images) for Instagram for any year –
  the numbers, a route map that does not show where you live, the months, highlights, goals and routes.
- **Two layouts**: one column with bottom tabs on phones, a sidebar and a grid on desktops.
- **English and Polish**, metric and imperial units, light and dark mode and eleven colour themes, five of them pastel
  (handy when one household runs two instances).
- **Two ways in**: import the free Strava archive (ZIP), or connect through the Strava API for automatic
  updates (requires a Strava subscription, see below). A setup wizard guides you – no config files.
- **Garmin Connect (experimental)**: new activities straight from your Garmin account, once a day at an hour
  you pick and with a "Fetch now" button – with routes from the original files. On top of an imported Strava
  archive it adds what came after the archive's last activity and replaces activities added by hand. It uses
  the unofficial [python-garminconnect](https://github.com/cyberjunky/python-garminconnect) library, so it can
  break when Garmin changes something; see "Option 3" below.
- **Demo mode**: try everything with generated data, without a Strava account.

Planned: best efforts within longer runs, parkrun timeline, shoe mileage.

## Quick start

Requires Docker with Compose.

```sh
git clone <repository-url> trailbook
cd trailbook
docker compose up -d
```

Open <http://localhost:8090> and choose how to load your activities. To use another port, copy `.env.example` to `.env`
and set `TRAILBOOK_PORT`.

One instance shows one athlete. For another person, clone the repository into a second directory and give
its `.env` its own `COMPOSE_PROJECT_NAME` (which also names the data volume), `TRAILBOOK_CONTAINER` and
`TRAILBOOK_PORT` – and, if you like, its own `TRAILBOOK_NAME`.

## Loading your activities

### Option 1: Strava archive (free)

1. On strava.com open **Settings → My Account → Download or Delete Your Account → Request Your Archive**.
2. Strava e-mails you a link to a ZIP file, usually within a few hours.
3. In Trailbook, upload the whole ZIP (or only `activities.csv` from it) in the setup wizard or in Settings.

Import a newer archive whenever you like – activities are updated, not duplicated. Dates in the archive
are in UTC; Trailbook converts them to the time zone of your browser. Upload the **whole ZIP** to get the
heatmap: routes are read from the activity files in it (GPX, TCX and FIT) in the background, which takes
a few minutes for thousands of activities.

**Between two archives** you can add activities by hand (Activities → **Add activity**: sport, date,
distance, time, optionally name, elevation and heart rate). They count everywhere except the heatmap and
are marked ✍. Settings and the dashboard show up to which day the archive reaches and how many were added
by hand. When you import a newer archive, activities added by hand up to its last day are removed – the
real ones take their place, and a race marked on one moves to the real activity.

### Option 2: Strava API (requires a Strava subscription)

Since July 2026 Strava only shares data with API applications whose **owner has a paid Strava
subscription**; otherwise the application is marked “Inactive” and Trailbook shows a message about it.
With a subscription, new activities are downloaded automatically every hour.

Every Trailbook instance uses its **own** Strava API application. Creating it takes about two minutes:

1. Go to <https://www.strava.com/settings/api> and create an application.
   - **Application Name**: anything without the word “Strava”, e.g. “My Trailbook”.
   - **Category**: Visualizer. **Website**: the address of your Trailbook.
   - **Authorization Callback Domain**: the host name you open Trailbook with (shown in the wizard),
     e.g. `localhost` or `trailbook.example.com`.
2. Copy the **Client ID** and **Client Secret** into the wizard and click **Save**.
3. Click **Connect with Strava** and allow reading your activities.

The first download runs in the background. New activities are fetched every hour (configurable).
New Strava API applications can only be used by their owner, which is exactly what Trailbook needs.

### Option 3: Garmin Connect (experimental)

Settings → Garmin Connect (or the first-run page): your Garmin e-mail and password, and the code Garmin
sends when two-step verification is on. Trailbook keeps only the session tokens (`garmin/` in the data
directory), never the password. New activities are fetched once a day (05:00 by default, in your browser's
time zone; or off) and with the "Fetch now" button, at most every 5 minutes. A normal day costs a few
requests: one page of the activity list and the original file of each new activity for its route; when
Garmin answers "too many requests", Trailbook waits for the next scheduled fetch.

- With a Strava archive imported first, the archive stays the history and Garmin brings everything that
  started after its last activity. Activities added by hand are replaced up to the day of the newest Garmin
  activity (a race marked on one moves to the Garmin activity). A later archive import adds only activities
  older than the first one from Garmin.
- Without an archive, Garmin brings your whole history (routes follow over the next fetches, 100 at a time).
- This uses an unofficial API that Garmin's terms do not provide for, the same way the Garmin Connect app
  signs in. It can stop working at any time; what was fetched stays. The Docker image includes the library;
  for a plain install use `pip install "trailbook[garmin]"`.

#### Sending the plan to Garmin

With Garmin connected, the Plan tab sends workouts to the Garmin Connect calendar – "Send to Garmin" for a
range of days (from today; past and rest days are left out), or "Send again" / "Remove from Garmin" on one
workout. The watch picks them up when it syncs. Workouts with the same content share one workout in the
Garmin library; a mark in the plan shows what is on Garmin and what changed after sending. Deleting a
workout that was sent asks whether to remove it from Garmin too. Sending happens only when you ask.

A workout goes as one step over its distance or time, or with its own steps (`steps`, in the workout form
under "Advanced" or in the imported JSON):

```json
[
  {"type": "warmup", "time": 900},
  {"repeat": 6, "steps": [{"type": "interval", "time": 20}, {"type": "recovery", "time": 60}]},
  {"type": "cooldown", "distance": 3500, "hr": [90, 140]}
]
```

- `type`: `warmup`, `interval`, `recovery`, `rest`, `cooldown` or `other`; ends after `distance` (metres) or
  `time` (seconds), or at the lap button; optional target `hr` [from, to] or `pace` [from, to] (seconds per
  km) and a `note` shown on the watch.
- Repeats: `{"repeat": n, "steps": [...], "skip_last_rest": true}` (one level).
- Strength workouts: `{"exercise": "LUNGE/DUMBBELL_BULGARIAN_SPLIT_SQUAT", "sets": 3, "reps": 10, "rest": 30,
  "weight": 12, "note": "..."}`, or `"time": 45` instead of `reps`; exercise names are Garmin's
  `CATEGORY/EXERCISE` (see `garminconnect.exercises`), weight in kg.

## API

Everything the web app shows comes from a JSON API, documented at **`/api/docs`** (Swagger UI, served from
the app itself; `/openapi.json` has the raw schema). Use it for your own scripts – for example to put this
week's kilometres on a home dashboard or to load a training plan with `POST /api/plan`.

There is no login: keep Trailbook in your home network or behind a VPN, as anyone who reaches it can read
and change everything. `POST /api/reset` deletes all data. Changes sent from a page of another site open in
the browser (CSRF) are refused.

## Configuration

All settings are optional environment variables (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `TRAILBOOK_PORT` | `8090` | Port on the host (Compose). |
| `TRAILBOOK_CONTAINER` | `trailbook` | Container name (Compose); change it for a second instance. |
| `TRAILBOOK_NAME` | `Trailbook` | What the instance calls itself in the page: tab title, logo, welcome and messages. |
| `TZ` | `UTC` | Your time zone, e.g. `Europe/Warsaw`: days, weeks and years change at your midnight. |
| `TRAILBOOK_ALLOWED_HOSTS` | – | Comma-separated host names and IP addresses the server answers to (against DNS rebinding). |
| `TRAILBOOK_PUBLIC_URL` | – | Public address, needed behind a reverse proxy, e.g. `https://trailbook.example.com`. |
| `TRAILBOOK_SYNC_INTERVAL` | `3600` | Seconds between synchronisations (minimum 300). |
| `TRAILBOOK_DEMO` | – | `1` starts with demo data instead of the wizard. |
| `TRAILBOOK_DATA_DIR` | `data` (`/data` in Docker) | Where the database is stored. |
| `TRAILBOOK_MAP_TILES` | OpenStreetMap | Map tile URL template, e.g. `https://tile.example.com/{z}/{x}/{y}.png`. |
| `TRAILBOOK_MAP_ATTRIBUTION` | OpenStreetMap | Attribution shown on the map for those tiles (HTML). |

Language and units are changed in the app.

## Your data and Strava's terms

- Everything is stored in one SQLite file in the data volume: activities, the Client Secret and OAuth
  tokens. Nothing leaves your server except requests to Strava.
- **Disconnect and delete all data** in Settings revokes Trailbook's access on Strava and deletes
  everything Trailbook stored.
- Strava's API terms allow showing your data **only to you**. Do not expose Trailbook publicly; use it
  on your home network, over a VPN or behind your own login. Data from the Strava API may not be used
  to train or feed AI models.

- The heatmap shows where you start and end most activities – usually where you live. Keep that in mind
  before sharing screenshots.
- Map tiles are loaded from OpenStreetMap by default. Their
  [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) fits personal use; for anything
  heavier set `TRAILBOOK_MAP_TILES` to another provider or your own tile server.

Trailbook is not affiliated with or endorsed by Strava. Powered by Strava.

## Development

Requires Python 3.12+.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,garmin]"
TRAILBOOK_DEMO=1 python -m trailbook      # http://localhost:8080
pytest                                    # tests
ruff check . && ruff format --check .     # lint
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## License

[MIT](LICENSE). Bundled third-party code and data: [Leaflet](https://leafletjs.com) 1.9.4 (BSD-2-Clause,
`trailbook/static/vendor/leaflet/LICENSE`) and country borders from [Natural Earth](https://www.naturalearthdata.com)
(public domain, `trailbook/static/vendor/naturalearth/`), [Swagger UI](https://github.com/swagger-api/swagger-ui)
5.17.14 for `/api/docs` (Apache-2.0, `trailbook/static/vendor/swagger-ui/LICENSE`).
