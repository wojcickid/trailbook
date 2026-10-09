# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
