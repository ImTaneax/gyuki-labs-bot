# Setup

## Already done (2026-12-01)
- Discord application "Gyuki Labs" (id 1577162283828912268) invited to server 1577164396008837120 with
  permission integer 1494917442800 (no Administrator).
- Server provisioned from `config/server.yaml`; permanent invite https://discord.gg/Yzxr2bhp4z.

## Owner-only steps (Discord does not allow bots to do these)
1. **Enable Community**: Server Settings → Enable Community → rules channel `#rules`, updates channel `#community-updates`.
   Then run `python scripts/provision.py --apply` — it creates the announcement, forum, media and stage channels,
   the welcome screen, onboarding and the impersonation-name AutoMod rule.
2. **2FA for moderation**: Server Settings → Safety Setup → require 2FA for moderator actions.
3. **Staff permissions the bot may not grant** (it lacks them on purpose). Server Settings → Roles:
   - Administrator: *Administrator*
   - Community Manager: Kick, Mention @everyone, Manage Nicknames, Manage Expressions, Manage/Create Events
   - Lead Developer: Mention @everyone, Manage/Create Events · Developer: Create Events
   - Moderator: Kick, Ban, Mute, Deafen, Move Members, Manage Nicknames
   The provisioner keeps permissions you add here.
4. Developer Portal → Bot: **Public Bot off**, **Requires OAuth2 Code Grant off**, Server Members + Message Content intents **on**.

## Bot token
Keep it in `.env` (`DISCORD_BOT_TOKEN=`) on the host only. If it was ever shared (chat, screenshot, commit):
Developer Portal → Bot → Reset Token, update `.env` on the host, restart the bot.

## GitHub announcements (in the VIctory repository)
1. In `#releases`, `#github-feed`, `#development-progress`: Channel settings → Integrations → Webhooks → New webhook → copy URL.
2. VIctory repo → Settings → Secrets → Actions: `DISCORD_RELEASE_WEBHOOK`, `DISCORD_FEED_WEBHOOK`, `DISCORD_PROGRESS_WEBHOOK`.
   Optional variable `DISCORD_RELEASE_ROLE_ID` (id of role "Release Notifications") to ping subscribers.
3. Copy `ci/victory-repo-workflows/*.yml` to `.github/workflows/` and `discord_notify.py` to `.github/scripts/`.
