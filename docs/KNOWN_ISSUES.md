# Known issues

- **FadeHost free host deployed** — owner confirmed command response on 2026-12-03; startup log showed READY. Continuous availability and persistence across redeploys still need evidence. Free plan requires manual redeploy.
- Some staff permissions must be granted by the owner (bot lacks them by design) — SETUP.md.
- screenshots / gameplay-clips are forums instead of media channels (API version limitation of this session).
- GitHub feeds untested live (sandbox blocks GitHub); unit-tested.
- No free way to read X/Twitter posts automatically; use `/share <link>`.
- Rules Screening and Server Guide have no public API: optional manual setup in Server Settings.
- A previously shared token was replaced by the owner for hosting; verify the community bridge secret still works separately. Never share credentials.
