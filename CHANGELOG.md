# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/wojcickid/trailbook/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/wojcickid/trailbook/compare/v0.3.4...v0.4.0
[0.3.4]: https://github.com/wojcickid/trailbook/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/wojcickid/trailbook/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/wojcickid/trailbook/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/wojcickid/trailbook/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/wojcickid/trailbook/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/wojcickid/trailbook/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/wojcickid/trailbook/releases/tag/v0.1.0
