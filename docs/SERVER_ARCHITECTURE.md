# Server architecture

Categories (in order): START HERE · VICTORY PROJECT · COMMUNITY · INTERNATIONAL · SUPPORT CENTER ·
PERFORMANCE LAB · DEVELOPMENT · COMMUNITY ARCADE · VOICE · PRIVATE STAFF. The exact list is `config/server.yaml`.

Design rules
- Read-only info channels are written by the bot (embeds re-synced from `config/content`, edited in place).
- Optional areas are unlocked by roles chosen in onboarding / `#choose-your-roles` / `/hardware`:
  languages (english, german; french/spanish/portuguese prepared but disabled until there is demand),
  arcade (Arcade or Minigames role), so new members are not flooded with channels.
- Support is forum-based (one post per problem, status tags) plus private ticket threads.
- Private staff area: staff see staff-chat; only moderators see moderation/logs/alerts; only Administrator sees owner-panel;
  developers + trusted testers see private-testing and release-management.
- Casino-style arcade games run only in `#casino-games` with free, non-purchasable, non-transferable points.

Scaling
- <100 members: current layout; language channels english+german only.
- ~1,000: enable more language channels when ≥30 members hold a language role; add Trial Moderators.
- 5,000+: raise AutoMod strictness, add a second support shift, consider a dedicated bot host with monitoring.
- 10,000+: Discord Server Discovery, partner program requirements, moderation rota, weekly audit of roles.
