# Test results (2026-12-01)

## Automated — `pytest -q`: **43 passed**
Config validation (incl. onboarding limit), provisioner (idempotent, dry-run no writes, never deletes, keeps unmanaged,
edits messages, least-privilege grants), XP/anti-farm, economy, all games incl. blackjack/roulette/slots maths,
benchmarks, tickets, sanitiser, doxxing detector (incl. false positives), log analyser, support assistant answers,
feeds parsers on real BuildWatch/PortWatch snapshots, GitHub notifier, anti-nuke (mocked Discord objects).

## Live server
- Provisioner: applied; repeated dry run **0 changes** (fully idempotent on the real server).
- `scripts/live_permission_tests.py`: **39/39** (staff areas, owner panel, mod logs, role-gated vendor/language/meme/arcade/
  casino channels, testers). No non-staff role has privileged permissions; @everyone has none.
- Role assignment: bot added and removed a role on itself successfully; role order applied.
- Bot started live 7×: 50 commands registered, panels not duplicated, emoji channel names resolved.
- Feeds: PortWatch posted 3 news items; BuildWatch fetched; GitHub API/Atom blocked **in this sandbox only** (HTTP 403).
- Permanent invite: max_age 0, max_uses 0, not duplicated.

## Not tested (needs a real member, a second account, or a normal host)
Button/menu/modal clicks (tickets, role menu, games, appeals), raid/flood/anti-nuke against real traffic (destructive tests
are not run on the live server), GitHub feeds live, GitHub Actions in the VIctory repo, mobile layout.

## Follow-up CI 46746997033
45 passed, 1 warning; offline provisioner second run zero changes. Atomic XP / duplicate thanks and public-link-only starboard regressions added. These fixes have not been deployed on a gateway host. Hosting bootstrap hardened in follow-up: no token in cloud-init, no blind updater, restricted service and verified SQLite backup. Host acceptance remains pending.
