# Bot registry — one owner per function

| Function | Responsible system | Notes |
|---|---|---|
| Spam, mention spam, slurs, scam links, piracy words, invites, impersonation names | **Discord AutoMod** | always on, even when our bot is offline |
| Raid detection, flood/copy-paste spam, new-account links, doxxing removal, anti-nuke, webhook alerts | **Gyuki Labs bot** (`security`) | graduated timeouts, never auto-ban |
| Moderation cases, warnings, appeals, stats | **Gyuki Labs bot** (`moderation`) | `/warn` `/cases` `/appeal` `/moderation-stats` |
| Bans | **Human moderators** | bot has no Ban permission by design |
| Tickets | **Gyuki Labs bot** (`tickets`) | private threads, categories, claim/close/status |
| Bug reports, suggestions | **Gyuki Labs bot** (`support`) | forum posts with status tags, sanitised |
| Log analysis | **Gyuki Labs bot** (`logs`) | `/submit-log`, in-memory only |
| Support assistant | **Gyuki Labs bot** (`assistant`) | `/ask`, verified sources only, lexical (no AI service) |
| Benchmarks & compatibility DB | **Gyuki Labs bot** (`benchmarks`) | verification labels |
| Levels, XP, thanks, starboard, leaderboards | **Gyuki Labs bot** (`community`) | anti-farming |
| Points, shop, minigames, casino games | **Gyuki Labs bot** (`arcade`) | free points only |
| Self roles | **Discord Onboarding** + bot role menu | same roles, no conflict (both just toggle) |
| Welcome | **Discord welcome screen** + #welcome embed | no welcome DMs, no join messages in public chat |
| Events | **Discord Scheduled Events** | no extra bot |
| GitHub, BuildWatch, PortWatch feeds | **Gyuki Labs bot** (`feeds`) | + optional GitHub Actions in the VIctory repo |
| Giveaways | **GiveawayBot** *(recommended, owner installs)* | free, minimal permissions, invite: https://giveawaybot.party/invite (link from the developer's [GitHub](https://github.com/jagrosh/giveawaybot)) |

Evaluated and **not** installed: Wick (practically needs Administrator; anti-nuke now in our bot), Ticket Tool / Tickets,
Carl-bot, Dyno, YAGPDB, Sapphire, Arcane, UnbelievaBoat, Sesh, Statbot (each duplicates an existing owner above and adds
permissions/data sharing). Re-evaluate only if a function above fails.
