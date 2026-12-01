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
