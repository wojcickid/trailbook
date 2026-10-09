# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
for this repository instead. You will get an answer as soon as possible.

## What Trailbook stores

The database in the data directory contains your Strava API application secret, OAuth tokens and your
activities. Keep that directory private and back it up like any other personal data.

Trailbook has no user accounts. Run it on your home network or behind your own authentication
(VPN, reverse proxy with login). Strava's API terms only allow showing your data to you.
