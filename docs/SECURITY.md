# Security

Layers
1. **Discord native**: verification level medium (account e-mail + 5 min on Discord), explicit media filter for all members,
   2FA for moderators (owner step), Community safety alerts channel.
2. **AutoMod** (`config/server.yaml`): mention spam + raid protection (timeout), spam filter, slurs/sexual content preset,
   scam links (fake Nitro/Steam), piracy & leaks, foreign invite links, impersonation names (needs Community).
3. **Gyuki Labs bot** (`bot/cogs/security.py`):
   - raid detection (≥8 joins/60 s) → verification level HIGH for 15 min + alert;
   - message flood (≥6 messages/8 s) and copy-paste across channels → delete + 60 min timeout + alert;
   - links from accounts younger than 3 days or members who joined <10 min ago → delete + timeout;
   - anti-doxxing: public IPs, phone numbers, e-mails, IBANs, Discord tokens are deleted, the author is told why;
   - all alerts go to `#security-alerts` with **Ban** / **Remove timeout** buttons for moderators;
   - **anti-nuke**: 3+ channel/role deletions or bans by one account within 60 s → its removable roles are stripped,
     1 h timeout, case + alert (owner never affected); webhook changes are reported;
   - every automatic action is a numbered **case** with graduated timeouts (10 min → 60 min → 24 h + human escalation)
     and an **appeal** path (`/appeal`); bans are never automatic;
   - staff and roles above the bot are never auto-punished.
4. **Least privilege**: the bot cannot ban, cannot manage webhooks and is not Administrator; if its token leaked,
   an attacker could not ban members or delete the server.
5. **Secrets**: token only in `.env`/secret store; logs and embeds never print it; user logs are sanitised (`glinfra/sanitize.py`).
6. **Backups**: provisioner writes a JSON snapshot of the guild before changes (`backups/`), bot DB backup script `deploy/backup_db.sh`.

Incident: token leaked → Reset Token in the Developer Portal → update `.env` → restart. Raid → pause invites
(Server Settings → Invites), keep raid mode, review `#security-alerts`.

## Arcade / casino games
Blackjack, roulette and slots use free VIctory Points only: no purchase, no deposits/withdrawals, no transfers between
members, no prizes of real-world value, no ads for gambling. This is outside Discord's gambling policy, which requires a
wager or prize of real-world value ([policy explainer](https://discord.com/safety/gambling-policy-explainer)).
Odds are fair and published (European roulette, dealer stands on 17, equal-weight slot symbols). No age gate (owner decision).

## AI moderation
Not enabled: no free AI service meets the privacy requirement of not sending member messages to third parties. Context-sensitive cases are escalated to humans instead; the bot never claims AI judgement.
