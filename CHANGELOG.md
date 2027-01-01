# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.38.0] - 2027-01-02

### Changed
- Dashboard on wide screens: the training plan takes one half, with the training load, goals and weight as
  small cards beside it, and the calendar stands under the weekly chart, next to the recent activities. The
  order chosen in Settings holds within these parts; phones look as before.
- The plan card on wide screens shows the whole week day by day, not only today's workout and the next one.

## [0.37.0] - 2026-12-31

### Added
- Activities: "Jump to" a year and month; the list starts there and goes on to the older ones.
- Activities on phones are split by week, each with its running kilometres, time and number of activities.
  On wide screens the weeks of all sports together show the running kilometres too.

### Changed
- Weekly and monthly goals for running distance follow the training plan when there is one: what is due by
  today comes from the planned runs, not from an even share of every day, so a long run on Sunday no longer
  makes the goal look lost from Monday on. The goal says how much the plan still brings and whether that is
  enough. Without planned runs nothing changes.

## [0.36.0] - 2026-12-31

### Changed
- "Disconnect and delete all data" lists everything that goes (activities, planned workouts, goals, races,
  weigh-ins) with the numbers, says what stays, and opens with "Cancel" selected.
- On phones an activity picked on the dashboard or in the plan opens over it instead of moving to Activities.

### Fixed
- On phones "back" closes the open activity and returns to the same place, instead of leaving the view.
- The labels of the weekly chart were tiny on phones: it is now drawn in its real width.

## [0.35.1] - 2026-12-31

### Changed
- "About" in Settings opens the changelog straight from the list, without a screen with a single link
  between; the version and the licence are in the list.

## [0.35.0] - 2026-12-31

### Changed
- Deleting the whole training plan moved from the Plan to its own section in Settings, and asks in a
  dialog that says how many workouts will be gone and opens with "Cancel" selected.

## [0.34.0] - 2026-12-31

### Added
- Activities on wide screens show weeks like the training plan: a week in each row with its totals, the
  days in columns, the details under the week. A switch brings back the sortable list and is remembered.

## [0.33.0] - 2026-12-30

### Added
- The training plan on wide screens is a table: a week in each row, its days from Monday to Sunday in
  columns, with the week's kilometres in front. A click on a workout opens its details under the week.
  Phones and narrow windows keep the list.

## [0.32.1] - 2026-12-30

### Fixed
- Maps showed "403 Access blocked" instead of some tiles: OpenStreetMap requires a `Referer`, which the
  app did not send. Tile requests now carry the address of the instance (without the path).

## [0.32.0] - 2026-12-30

### Changed
- Settings work like on a phone: a list of sections with icons and their current values, each opening its
  own screen (`#settings/garmin`, …), so the back button returns to the list. Wide screens show the list
  and the open section side by side.

## [0.31.0] - 2026-12-28

### Added
- Blocks of the training plan: give an import a name ("Q4 2026", "January 2027") – or put `"name"` in
  the plan file next to `"workouts"` – and its days become a named block. The plan opens on the current
  block (else the next, else the last) with that block's totals and weeks; a picker switches to another
  block or the whole plan, and a list shows every block with its kilometres and workouts done. Blocks
  never overlap: a new one shortens, splits or replaces those it covers. A block can be renamed or
  deleted (its workouts stay). API: `GET/POST /api/plan/blocks`, `PATCH/DELETE /api/plan/blocks/{id}`,
  `GET /api/plan?block=<id>|all`, `name` in `POST /api/plan`.

## [0.30.2] - 2026-12-16

### Fixed
- A yearly goal for a year that has not begun yet no longer shows a verdict ("close", "slipping away"):
  its state is `upcoming` and the goal card shows only that the year has not started.

## [0.30.1] - 2026-12-13

### Changed
- The 6:00 rule for to-date comparisons follows the last data refresh (Strava or Garmin sync, archive
  import), not the clock: data fetched before 6:00 compares up to the day before, data fetched later
  includes that day, and comparisons never count a day newer than the last refresh. Without any
  refresh on record (demo), comparisons include today.

## [0.30.0] - 2026-12-13

### Changed
- Week, month and year to date comparisons (dashboard tiles and period pages) stop at yesterday on both
  sides until 6:00, and include today on both sides from 6:00. The tiles still show today's
  activities; only the percentages leave them out. The API adds `compared` (this period up to the
  compared day) and `compared_to` on the dashboard.

### Fixed
- The old database dumps for the migration tests are in the repository: `.gitignore` left them out, so
  those tests ran on nothing in CI.

## [0.29.0] - 2026-12-12

### Security
- Security headers: a Content Security Policy on the page (only its own scripts), `nosniff`, frames
  only from the same origin, referrer only to the same origin.

### Fixed
- Plan “run up to today” counts today's run only once it is done or skipped: the morning no longer shows
  a shortfall of the whole run.
- A week across New Year counts in the recap of the year it starts in only, not in both.
- “Beat year X” compares the same calendar dates when one of the years is a leap year.
- A late answer no longer draws over a newer view (quick navigation) or a newer activities filter (a
  distance typed quickly); a request that fails shows a message with “Try again” instead of an empty
  view.
- Dates without a time (races, weigh-ins, periods) were shown a day early west of UTC.
- Courses follow a changed sport of an activity.
- Hits and streaks of weekly and monthly goals count from the period the goal was set in; earlier ones
  stay in the chart (`before_goal` in the API). A yearly goal of a past year has no “this week”.
- An imported route archive that turns out not to be a ZIP is dropped instead of being read again at
  every start.
- Database connections are closed after use.

### Changed
- Pure helpers of the frontend are in `static/format.js` and tested with `node --test` (new CI job);
  a test checks that every text key of the app is in both translations.
- Tests of migrations from databases made by released versions (one per schema version), Garmin's
  paging and error mapping, upload limits and leaving demo for Strava.

## [0.28.0] - 2026-12-12

### Security
- Changes sent from a page of another site open in the browser (a hidden form posting to
  `/api/reset`, `/api/import` or `/api/setup/demo`) are refused with 403: POST, PUT, PATCH and DELETE
  must come from Trailbook's own page (`Sec-Fetch-Site`, or `Origin` for older browsers). Scripts that
  send neither header, such as Home Assistant or curl, work as before.
- Optional `TRAILBOOK_ALLOWED_HOSTS`: the host names and IP addresses the server answers to, against
  DNS rebinding.
- An imported archive whose `activities.csv` or route files unpack to more than 64 MB is refused
  (ZIP and gzip bombs); a CSV field too long for the reader is a clear error instead of a crash.

### Fixed
- An archive import or a Garmin fetch no longer deletes every activity added by hand up to its last
  day: only one that a newly added activity of the same day, sport group and a similar distance
  replaces. A run added by hand on Saturday stays when Garmin records a walk on Sunday.
- Days, weeks and years change at local midnight: `TZ` in Compose (e.g. `TZ=Europe/Warsaw` in `.env`).
  Without it the container lived in UTC, and on 1 January after midnight the new year's page was
  missing.
- Pace rounded up to a whole minute was shown a minute too fast (4:59.7 /km as “4:00”).
- A yearly goal is not “missed” on 31 December while the day lasts, and the pace needed for the rest of
  the year counts today.
- A gym session counts for planned strength training, not for cross training planned the same day.
- Garmin: a plan workout whose template was deleted in Garmin Connect is uploaded again instead of
  staying in an error; a route Garmin fails to give no longer stops the fetch of the others.
- `/healthz` reads the database and answers 503 when it cannot.
- An automatic goal rounds halves up (11 250 m → 11 500 m).

### Changed
- The tests pass on pytest 9.2, around New Year and in any order; pytest is pinned below 10.

## [0.27.0] - 2026-12-03

### Added
- Year recap to share (Year in numbers → “Year recap to share”, `#recap/<year>/<sports>`), for any year
  with activities and only the sports picked to show off (the year's main one to start with; e.g.
  running alone, or running and cycling), drawn in the browser as 1080×1920 PNG images in the theme's
  colour:
  - a **story**: one image with the year, a map of the routes, the distance against the year before,
    time, activities and elevation, the months and one highlight (a goal reached, a personal best, a
    race, the longest activity or the longest streak – automatic or picked);
  - a **reel**: up to 11 images – intro, distance, time, elevation, sports, rhythm of the year,
    consistency (every day of the year), highlights, goals, routes and a closing story – each can be
    left out; downloaded as a ZIP or, on a phone, shared straight to Instagram and other apps.
  The map has no tiles underneath and leaves out the first and last 300 m of every route and far trips.
  API: `GET /api/recap/{year}?group=run,ride` (one group, several or `all`).
- Database schema version 10: the day a goal was set (`created`), so a weekly or monthly goal counts in
  a recap from then on.

## [0.26.0] - 2026-12-02

### Added
- Weekly and monthly goals in two variants, picked when the goal is set:
  - **Fixed** – one number that can be changed with “Change goal”: from this week (month) on, from the
    next one, or for this one only (“usually 20 km”, with a way back). A change for the next period is
    shown until it starts and can be cancelled.
  - **Automatic** – the average of the 4 weeks (3 months) before plus a percentage (10% by default),
    rounded and kept between a minimum and an optional maximum; set when the period starts.
  Finished periods are judged against the target they had, so changing a goal no longer rewrites its
  history or streak; the chart shows each period's target. API: `mode`, `increase`, `min_target`,
  `max_target` in `POST /api/goals`, `POST /api/goals/{id}/changes`,
  `DELETE /api/goals/{id}/changes/{change_id}`; each weekly / monthly goal gets `rule`, `only`, `usual`,
  `upcoming`, `auto_base` and a `target` per finished period.
- Database schema version 9: a `goal_changes` table; existing weekly and monthly goals keep their target
  (upgraded automatically on start).

## [0.25.0] - 2026-11-29

### Added
- Routes: a new tab that groups activities into the routes you repeat (the same sport, start and
  finish, length and way), with how often and when each was done, the best time, a thumbnail and a
  map with all its activities, filtered by sport and year. The completion index iN means N routes done
  at least N times each, with the completions missing for the next step. API: `GET /api/courses`.
- Settings: the order of the menu tabs and of the dashboard blocks, with a reset to the default.
  API: `nav_order` and `dashboard_order` in `PUT /api/settings`.

### Changed
- On phones the bottom bar holds the first five tabs; the sixth button opens the rest above it.

## [0.24.0] - 2026-11-25

### Added
- Pastel colour themes: mint, sky, lavender, peach and rose (light and dark). Links and numbers in the
  accent colour use a deeper shade of it, so they stay readable on white.

## [0.23.0] - 2026-11-25

### Added
- Colour themes in Settings: forest (the default), ocean, violet, berry, sunset and graphite, each with
  a light and a dark palette. The theme belongs to the instance, so two instances (e.g. two people in
  one household) are easy to tell apart. API: `theme` in `PUT /api/settings`.

## [0.22.0] - 2026-11-25

### Added
- Weight goal: a target weight, optionally by a day. Results → Weight shows the progress from the 7-day
  average when it was set, what is left, the pace needed and the pace of the last 4 weeks, when the goal
  would be reached at that pace and, with a day, the plan for today; the chart shows the target and the
  planned line, the dashboard tile what is left. API: `PUT`/`DELETE /api/weight/goal`.

## [0.21.0] - 2026-11-25

### Added
- Weight from Garmin Connect (a Garmin Index scale or entered in the app), fetched with the activities:
  the whole history the first time, then the last 30 days again. Results → Weight shows the latest
  weigh-in with body fat, water, muscle, bone and BMI, the change of the 7-day average over 7 and 30
  days, a chart (3 months, a year or all; weight, body fat or muscle) and the recent weigh-ins; a
  dashboard tile shows the latest weight. API: `GET /api/weight`.

## [0.20.0] - 2026-11-25

### Added
- `TRAILBOOK_NAME`: what an instance calls itself in the page – tab title, logo, welcome and the
  messages that name it. The version in Settings still says Trailbook.

## [0.19.0] - 2026-11-24

### Added
- Goals for every week (Monday–Sunday) or calendar month besides the yearly ones: a fixed distance,
  time or elevation per sport group. The card shows the current period against an even plan, what is
  left and needed per day, and the 8 weeks / 6 months before as bars, with how many hit the goal and
  the streak. They can be shown on the dashboard too. API: `period` in `POST /api/goals`.

### Changed
- Compose: the container name comes from `TRAILBOOK_CONTAINER`, so a second instance can run on the
  same host (README: one instance per person).
- Garmin: each run reads again the activities of the last 7 days, so a distance corrected in Garmin
  Connect afterwards (e.g. from a treadmill's display) comes through.

### Fixed
- Garmin: indoor and treadmill walks count as walks, not workouts.

## [0.18.0] - 2026-11-18

### Added
- Activity details show what the source knows besides the basics, each only when there is a value:
  calories, relative effort, grade adjusted pace, best pace / max speed, cadence, steps, power, altitude
  range, descent, share of unpaved surface, temperature, the description, the gear and, from the Strava
  archive, the weather. API: `extras` in `GET /api/activity/{id}`.
- Garmin: training effect (aerobic / anaerobic, with its label), training load, VO2 max, time in
  heart-rate zones, running dynamics (stride length, ground contact, vertical oscillation), Body Battery
  change, sweat loss and the place.

### Changed
- Garmin: the activity summary is kept; activities fetched before get it with the next run.

## [0.17.1] - 2026-10-27

### Fixed
- Plan: today's workouts count among the workouts done once they are done or skipped – before, they
  counted only from the next day, while the distance done already included today.
- Plan: distances (week, to date, planned, dashboard tile) show one decimal, so 41.98 km no longer
  reads as 42 km.

## [0.17.0] - 2026-10-27

### Added
- The version (in the sidebar and in Settings) opens the release notes – this changelog. API:
  `GET /api/changelog`.

### Changed
- Plan: the button to the routes of a run's distance comes first among the workout's buttons, across the
  whole width on phones.
- "Powered by Strava" shows only with the Strava API connected (its terms ask for it there); with the
  archive, Garmin or demo data the sidebar and Settings give just the version.

## [0.16.0] - 2026-10-27

### Added
- Plan: a run with a distance has a button to the runs of about that distance, starting at home when home
  is set – a route to run again.

### Changed
- The distance tolerance of the activities filter is ±5 % by default (was ±10 %); a tolerance picked
  before stays.

## [0.15.1] - 2026-10-27

### Changed
- Activities open on the default group from the settings (renamed to "Default group on the dashboard and
  in Activities"); with "Automatic" they show all sports, as before.

## [0.15.0] - 2026-10-27

### Added
- Activities filter by distance and start place: "Distance about" keeps the activities within ±10 % of the
  distance typed in (the tolerance can be changed from ±5 to ±30 % and is remembered in the browser), and a pin put on the map keeps those whose route starts within 300 m of it. The pin
  can be remembered as home, which then has its own button next to the filter and can be forgotten in
  Settings. Activities without a route (added by hand) are left out while a place is picked.
- API: `min_distance`, `max_distance` (metres), `near=lat,lon` and `radius` (metres, 300 by default) on
  `/api/activities`; `home` in the settings (`PUT /api/settings` with `{"home": {"lat", "lon"}}`, `null`
  forgets it).

## [0.14.1] - 2026-10-23

### Changed
- Year in review: the charts of months (years) and weekdays show each bar's value above it – hours and
  activities, the top one in bold; the time charts' titles give the unit (h).

## [0.14.0] - 2026-10-23

### Added
- Year in review for one sport group: chips under the years switch between all sports and a group (run,
  walk, ride, swim, other). Totals, the comparison with the previous year, rhythm, highlights and the
  calendar then count only that group, the sports card splits it into sport types, and best results show
  for running only. The group is kept in the address (`#year/2025/run`) and the period summary's link to
  the year passes its group on. API: `group` on `/api/year/{year}`, with `groups` and `by_sport` in the
  answer.

## [0.13.0] - 2026-10-22

### Added
- Training plan → Garmin Connect calendar (experimental, with Garmin connected): "Send to Garmin" sends the
  workouts of a range of days (from today; past and rest days left out, workouts already sent and unchanged
  too unless asked), and each workout can be sent again or removed from Garmin. Sending runs in the
  background with progress in the Plan tab and stops when Garmin starts refusing requests. Workouts with
  the same content share one workout in the Garmin library, which is deleted once nothing uses it. A mark
  in the plan shows workouts on Garmin, changed after sending or failed; deleting or replacing workouts
  that were sent asks whether to remove them from Garmin too.
- Workout steps (`steps`): warm-up, intervals, recovery, rest, cool-down, repeats, heart rate or pace
  targets, and strength exercises from Garmin's catalog with sets, reps or time, rest and weight. Shown
  in the workout's details, edited as JSON in the workout form ("Advanced") and accepted by the plan
  import. Without steps a workout goes to Garmin as one step over its distance or time.
- API: `POST /api/plan/garmin`, `DELETE /api/plan/{id}/garmin`, `garmin=true` on `DELETE /api/plan`,
  `DELETE /api/plan/{id}` and (as `"garmin": true`) on `POST /api/plan` with `replace`; `garmin` and
  `steps` on plan workouts; `garmin.plan` in `/api/status`. Database schema 6.
- The version number next to "Powered by Strava" in the sidebar.

## [0.12.0] - 2026-10-17

### Added
- Garmin Connect as a source (experimental, through the unofficial python-garminconnect library): connect
  in Settings or on the first-run page with the Garmin e-mail and password and, when asked, the two-step
  verification code; only the session tokens are kept. New activities are fetched once a day at a chosen
  hour (05:00 by default, the browser's time zone; or off) and with a "Fetch now" button (at most every
  5 minutes; also on the dashboard and in the Plan tab), with routes from the original activity files.
  On top of a Strava archive Garmin adds what started after the archive's last activity, replaces
  activities added by hand up to the day of its newest activity (moving races marked on them), and skips
  activities already there from another source; a later archive import adds only activities older than the
  first one from Garmin. Activities can be added by hand with Garmin too.
- API: `POST /api/garmin/connect`, `POST /api/garmin/code`, `POST /api/garmin/sync`, `PUT/DELETE /api/garmin`;
  `garmin` in `/api/status`; the import answer has `skipped_after_garmin`.
- Optional dependency `trailbook[garmin]`; the Docker image installs it.

## [0.11.1] - 2026-10-17

### Fixed
- Training plan: "run up to today" counted runs of the week shown before the plan starts; it now
  counts from the first day of the plan.

## [0.11.0] - 2026-10-17

### Added
- Training plan (new "Plan" tab): workouts planned on days – easy run, long run, hard workout, race,
  strength, cross-training or rest – with an optional time, distance or duration and notes. Weeks show
  the planned workouts next to what was done: an activity of the matching sport on that day marks a
  workout done, past ones without it are missed, and any workout can be marked done or skipped by hand
  (for strength at home with nothing recorded). Each week compares planned and run distance; runs on
  days without a planned run are listed as not in the plan. Workouts are added one by one or a whole plan
  is imported as JSON, optionally replacing the plan on the days it covers.
- Dashboard tile with this week of the plan: planned and run distance, today's workouts and the next one.
- The demo has a training plan from two weeks ago to four weeks ahead.
- API: `GET/POST/DELETE /api/plan`, `PUT/PATCH/DELETE /api/plan/{id}`; the dashboard response has `plan`.
- API documentation at `/api/docs` (Swagger UI bundled with the app, no CDN; `/api` leads there), with
  endpoints grouped by section and described, and an "API" section in the README.

### Changed
- Database schema version 5 (new table `plan_workouts`); the upgrade is automatic.

## [0.10.0] - 2026-10-13

### Added
- The "This month" tile on the dashboard also compares with the previous month up to the same day
  ("MTD vs Sep"); on a day the previous month does not have, with the whole of it.

### Fixed
- Counts of one in the singular: "1 run" instead of "1 runs", "in 1 day", and in Polish "za 1 dzień",
  "1 dzień z rzędu".

## [0.9.0] - 2026-10-13

### Added
- Training load on the dashboard: the last 7 days against the average week of the 4 weeks before them
  (rolling windows, so a Monday does not look like a drop), by distance and elevation gain for distance
  sports and by time for the others. A status – lighter than usual, steady, rising quickly (from +30 %),
  big jump (from +50 %) – decided by the measure that rose the most. Shown once the 4 weeks hold at
  least 3 activities.
- Back after a race: past races show the first run after race day and the running volume of the 4 weeks
  after, against the average week of the build-up and, when comparing, against the other race.
- The weekly chart on the dashboard switches between distance and elevation gain (running, walking,
  cycling); the elevation view adds the average week and metres per km (feet per mile).

### Fixed
- Race details on phones: the "Compare with" list no longer makes the page wider than the screen when a
  race has a long name, and numbers in the weeks table no longer wrap.

## [0.8.0] - 2026-10-11

### Added
- Goals in Results: yearly goals per sport group for distance, time or elevation gain – an own target or
  "beat year X" (the target is that year's total). Each goal shows progress with a mark for where a
  linear plan is today, the difference to the plan and to the year to beat, the pace needed per week until
  the end of the year, this week against its share, a projection from the median week of the last 8 weeks,
  a status (on track, close, slipping away, reached) and a cumulative chart with the plan, the year to
  beat and the projection. This year's goals also get a tile on the dashboard, each one unless its
  "Show on the dashboard" box is unticked.

### Changed
- Database schema version 4: a `goals` table (created automatically on start, existing data unchanged).

## [0.7.0] - 2026-10-11

### Added
- Activities added by hand between two imports of the Strava archive: "Add activity" in Activities
  (sport, date and time, distance, duration; optionally name, elevation gain and heart rate), with edit
  and delete in the details. They count in all statistics except the heatmap and are marked ✍. Without
  a name they get one like Strava's ("Morning Run"), or "parkrun" for about 5 km on a Saturday around 9:00.
- Where the data comes from: Settings show up to which day the archive reaches and how many activities
  were added by hand; the dashboard links to them while there are any.
- Importing an archive removes activities added by hand up to its last day, as the real ones take their
  place; a race marked on one moves to the archive activity of the same day and sport.

### Changed
- Database schema version 3: an index on the activity source (added automatically on start).

## [0.6.0] - 2026-10-10

### Added
- Results tab (formerly Records) with three sections: Records, Races and Fitness.
- Races: mark a run as a race from its details ("That was a race") or add a planned race (name, date,
  distance). Race preparation shows 8 to 30 weeks before the race (by default from 8 for a 10 km race
  to 24 for an ultra): distance, time, runs and the longest run per week, totals, peak week, taper, and
  the build-up of another race for comparison.
  Planned races count down the days. The list filters by distance ranges named after classic distances
  (5 km, 10 km, half, marathon, 50 km, 100 km+), so a 30 km trail race counts as a half.
- Fitness: pace at 150 bpm (from metres per heartbeat) for road runs of at least 3 km with heart rate,
  per month with months of few runs marked, now vs. 3 months and a year ago, and pace against heart rate
  for the last 90 days; points open the run.

### Changed
- Database schema version 2: a `races` table (created automatically on start, existing data unchanged).

## [0.5.1] - 2026-10-10

### Added
- "Borders only" map styles, light and dark: no tiles, just land, coasts and country borders (Natural
  Earth 1:50m, public domain, bundled and loaded only when chosen), so routes stand out most. Their colours
  are fixed, independent of the page theme. Also used for the route map in the details.

### Fixed
- The map background under loading tiles was Leaflet's default grey instead of the page colour.

## [0.5.0] - 2026-10-10

### Added
- Activity calendar on the dashboard: the last 53 weeks as coloured days (levels by quartiles of the
  active days) for the selected sport group; hover for the day's total, click to open that week. On
  phones it scrolls sideways and starts at the latest weeks.
- Year in review (from the calendar or the year summary, `#year/2025`): totals with the comparison to the
  previous year (to the same day while the year runs), Everest and Earth equivalents, active days, longest
  streak of days, sports, time per month, activities per weekday, time of day, the longest, longest-by-time
  and highest activities, the best results on the record distances with personal bests marked, and the
  calendar of the year. Arrows and swipe move between years. "All time" (`#year/all`) shows the same for
  the whole history, with time per year and the personal bests with the number of runs.
- Chart bars lead one level down: months of a year review or year summary open that month, years of the
  all-time views open that year, days of a month summary open their week. The whole column is clickable.
- Heatmap: all routes on one map (Leaflet, OpenStreetMap tiles by default), translucent lines so often
  used paths stand out, filters by sport group and year, click a route for its details.
- A small map of the route in the activity details.
- Routes are read from the activity files of the imported Strava archive (GPX, TCX, FIT, also gzipped),
  simplified and stored as encoded polylines. This runs in the background with progress shown in the
  banner, resumes after a restart and skips routes already stored. FIT files are read with a small
  reader that only takes positions (about 100 times faster than full decoding; `fitdecode` remains the
  fallback): an archive with 3,000 activities is processed in about 20 seconds.
- The map opens where most activities start, and line opacity adapts to the number of routes so that
  often used paths stand out.
- Map styles: grey (default – routes stand out best), light, dark and terrain (OpenTopoMap); the choice is
  remembered in the browser and also used for the route map in the details.
- Full screen button for the map (with its filters); falls back to filling the browser window where the
  browser has no full screen for elements.
- A picked route shows its details in a card floating over the map (a sheet from the bottom on phones);
  the map keeps its size, moves only if the route is hidden under the card, and a click on empty map
  closes the card.
- `TRAILBOOK_MAP_TILES` and `TRAILBOOK_MAP_ATTRIBUTION` to use another tile provider.
- Demo data includes made-up routes.

### Fixed
- Re-importing the archive CSV no longer erases stored routes.

## [0.4.0] - 2026-10-10

### Added
- Records tab for running: 5 km, 10 km, half marathon, marathon, 50 km and 100 km. For each distance the
  number of runs, the personal best (elapsed time, as a race result, with pace, date and moving time),
  the best of the last 12 months, the best of every year and the fastest five. Whole runs count when their
  distance is within a GPS margin of the race distance (e.g. 4.85–5.4 km, 95–115 km); distances without
  runs are hidden.

## [0.3.4] - 2026-10-09

### Fixed
- Phones kept old copies of `app.js` and `style.css` after an update, so fixes did not show up. Static
  files are now revalidated on every load and their URLs carry the version, so a new release is picked up
  immediately.
- Refreshing a period summary jumped back to “this week”. The period, sport group and date are now kept
  in the address (e.g. `#period/year/run/2025-01-01`), so refresh, links and the back button work.

## [0.3.3] - 2026-10-09

### Fixed
- On phones a period summary could be wider than the screen (a long activity name in the highlights
  stretched the layout, the browser zoomed out and the chart grew with every swipe). Long names are now
  cut with “…” and the chart is never wider than the screen.

## [0.3.2] - 2026-10-09

### Changed
- Comparisons say what they compare with: dashboard tiles show “WTD / MTD / YTD vs 2025”; period
  summaries show “MTD vs Sep 2026” for a running period and “vs 2024 (full year)” for a finished one.

### Fixed
- Period summaries compared a finished period with the same number of days of the previous one instead
  of the whole previous period: a finished March was compared with February plus 1–3 March, and 2025 with
  2024 without 31 December (leap year). Running periods (week, month and year to date) are unchanged.

## [0.3.1] - 2026-10-09

### Fixed
- After disconnecting Strava, an old synchronisation error (e.g. “inactive application”) was still shown
  next to imported or demo data. Sync errors are now cleared on disconnect and shown only while connected
  to the API.

## [0.3.0] - 2026-10-09

### Added
- Import of the free Strava archive (the ZIP from “Request Your Archive”, or its `activities.csv`) in the
  setup wizard and in Settings, with an upload progress bar. Re-importing updates activities instead of
  duplicating them; UTC dates are converted to the browser's time zone.

### Changed
- The setup wizard offers the archive import first and explains that the Strava API requires a Strava
  subscription of the application owner (since July 2026).
- Readable messages for an inactive Strava API application and for revoked access, instead of the raw
  API error.

## [0.2.0] - 2026-10-09

### Added
- Sport groups: running, walking (walks and hikes), cycling, swimming, other and all. Group chips on the
  dashboard and as a filter in activities. The dashboard offers only groups with activities in the last
  12 months (so no group shows just zeros); the activity filter keeps every group in the history.
- Each group uses its own measure: distance and pace for running and walking, speed for cycling,
  metres and pace per 100 m for swimming, time for other activities and for all of them together.
- Default dashboard group: the one with the most activities, or chosen in Settings.
- Period summaries: the week, month, year and all-time tiles on the dashboard open a summary of that
  period with ‹ › to browse earlier periods: totals, comparison with the previous period and the same
  period a year earlier, a chart by day, month or year, the longest, highest and fastest activity, and
  the list of activities with details. Only groups with activities in the period are offered. On touch
  screens a horizontal swipe works like the arrows (right: earlier, left: later).
- Demo data includes walks, hikes, swims and strength training.

### Changed
- Activity details show only values that apply (no distance or pace for a strength workout).

## [0.1.0] - 2026-10-09

### Added
- First-run setup wizard: create your own Strava API application, paste its details, connect with OAuth.
- Background synchronisation of activities into SQLite, incremental, respecting Strava rate limits.
- Dashboard: this week, month and year compared with last year, all-time totals, weekly distance chart,
  streak of weeks with runs, recent activities.
- Activities: list on phones, sortable table with a detail panel on wide screens.
- Settings: language (English, Polish), units (metric, imperial), disconnect and delete all data.
- Demo mode with generated, made-up activities.
- Docker image and Compose file.

[Unreleased]: https://github.com/wojcickid/trailbook/compare/v0.18.0...HEAD
[0.18.0]: https://github.com/wojcickid/trailbook/compare/v0.17.1...v0.18.0
[0.17.1]: https://github.com/wojcickid/trailbook/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/wojcickid/trailbook/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/wojcickid/trailbook/compare/v0.15.1...v0.16.0
[0.15.1]: https://github.com/wojcickid/trailbook/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/wojcickid/trailbook/compare/v0.14.1...v0.15.0
[0.14.1]: https://github.com/wojcickid/trailbook/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/wojcickid/trailbook/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/wojcickid/trailbook/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/wojcickid/trailbook/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/wojcickid/trailbook/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/wojcickid/trailbook/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/wojcickid/trailbook/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/wojcickid/trailbook/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/wojcickid/trailbook/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/wojcickid/trailbook/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/wojcickid/trailbook/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/wojcickid/trailbook/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/wojcickid/trailbook/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/wojcickid/trailbook/compare/v0.3.4...v0.4.0
[0.3.4]: https://github.com/wojcickid/trailbook/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/wojcickid/trailbook/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/wojcickid/trailbook/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/wojcickid/trailbook/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/wojcickid/trailbook/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/wojcickid/trailbook/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/wojcickid/trailbook/releases/tag/v0.1.0
