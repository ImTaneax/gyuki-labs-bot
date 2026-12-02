# Automations

| What | Trigger | Where | Status |
|---|---|---|---|
| Own repo commits | every 10 min | #github-feed | code + tests ✓; live blocked in the cloud sandbox (GitHub not reachable), works on a normal host |
| Own releases (no pre-releases) | every 10 min | #releases | same as above |
| Top-6 BuildWatch projects' releases | every 30 min | #upstream-research | same as above |
| BuildWatch changes (new project, status, score) | every 30 min | #upstream-research | ✓ live fetch works |
| PortWatch news (Leak category excluded) | every 30 min | #media | ✓ live, 3 posts |
| Weekly leaderboard | Sundays 18:07 UTC | #leaderboards | code ✓ |
| Daily bot health | 09:13 UTC | #bot-status | code ✓ |
| Raid mode reset | every minute while active | — | code ✓ |
| GitHub Actions release/feed/milestone | GitHub events | webhooks | prepared in `ci/victory-repo-workflows/`, not installed in the VIctory repo |
| X/Twitter posts | — | — | no free API for reading posts; `/share <link>` posts a rich preview in one click |

All feeds store what they posted in the database → no duplicates across restarts.

## Feed resilience update — 2026-12-02
Source-side improvements: independent retry boundaries, per-loop locks, no silent successful send to a missing channel, no mentions for automatic feed messages, exact own-release URL deduplication against bot/webhook history, separate stable release state so future promotions can be recognized, and optional feeds.own_releases_enabled=false for a deliberate one-sender cutover. The first run of the new stable state seeds the current eligible releases silently, as the original first-run policy did; it does not backfill releases. History cap fails closed. History matching is not an atomic inter-process lock; do not activate a second sender. These changes require deployment to the existing host; no deployment or continuous runtime is claimed. No new hosting.
