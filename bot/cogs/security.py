"""Anti-raid, anti-spam, new-account and anti-doxxing protection.

Works on top of Discord AutoMod (configured by the provisioner). Automatic actions
are reversible (delete + timeout); bans are one click for moderators.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from collections import defaultdict, deque

import discord
from discord.ext import commands, tasks

from ..app import embed

# Personal data / secrets that must never stay public.
DOXX_PATTERNS = {
    "IP address": re.compile(r"\b(?!(?:10|127)\.)(?!192\.168\.)(?!172\.(?:1[6-9]|2\d|3[01])\.)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
    "phone number": re.compile(r"(?<![\w.])\+\d{1,3}[\s./-]?\(?\d{2,4}\)?[\s./-]?\d{3,4}[\s./-]?\d{3,5}\b"),
    "e-mail address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "Discord token": re.compile(r"\b[MNO][\w-]{23,25}\.[\w-]{6}\.[\w-]{27,38}\b"),
    "IBAN": re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}\b"),
}
LINK = re.compile(r"https?://|discord\.gg/|www\.", re.I)


class BanView(discord.ui.View):
    def __init__(self, user_id: int):
        super().__init__(timeout=86400)
        self.user_id = user_id

    @discord.ui.button(label="Ban", style=discord.ButtonStyle.danger, emoji="🔨")
    async def ban(self, interaction: discord.Interaction, _):
        if not interaction.user.guild_permissions.ban_members:
            await interaction.response.send_message("You need the Ban Members permission.", ephemeral=True)
            return
        try:
            await interaction.guild.ban(discord.Object(id=self.user_id), reason=f"Security alert, banned by {interaction.user}",
                                        delete_message_seconds=86400)
            msg = f"🔨 Banned by {interaction.user.mention}"
        except discord.Forbidden:
            # The bot has no ban permission by design; moderators ban directly.
            msg = "I can't ban (no permission by design). Right-click the user → Ban."
        await interaction.response.send_message(msg, ephemeral=msg.startswith("I can't"))

    @discord.ui.button(label="Remove timeout", style=discord.ButtonStyle.secondary)
    async def untimeout(self, interaction: discord.Interaction, _):
        if not interaction.user.guild_permissions.moderate_members:
            await interaction.response.send_message("Moderators only.", ephemeral=True)
            return
        member = interaction.guild.get_member(self.user_id)
        if member:
            await member.timeout(None, reason=f"False positive, cleared by {interaction.user}")
        await interaction.response.send_message(f"Timeout removed by {interaction.user.mention}.")


class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        s = bot.cfg.get("security", {})
        self.raid_joins = s.get("raid_joins", 8)
        self.raid_window = s.get("raid_window_seconds", 60)
        self.new_account_days = s.get("new_account_days", 3)
        self.flood_messages = s.get("flood_messages", 6)
        self.flood_window = s.get("flood_window_seconds", 8)
        self.timeout_minutes = s.get("timeout_minutes", 60)
        self.joins: deque[float] = deque()
        self.raid_until = 0.0
        self.saved_level: discord.VerificationLevel | None = None
        self.msgs: dict[int, deque] = defaultdict(deque)       # user -> (time, normalized content, channel, message)
        self.destructive: dict[int, deque] = defaultdict(deque)   # actor -> times of destructive actions
        self.nuke_limit = s.get("nuke_actions", 3)
        self.nuke_window = s.get("nuke_window_seconds", 60)
        self.raid_reset.start()

    def cog_unload(self):
        self.raid_reset.cancel()

    async def alert(self, title: str, text: str, member: discord.abc.User | None = None, color: str = "danger"):
        ch = self.bot.channel("security-alerts")
        if not isinstance(ch, discord.TextChannel):
            return
        e = embed(title, text, color)
        if member:
            e.add_field(name="User", value=f"{member.mention} `{member}` (`{member.id}`)", inline=False)
            created = discord.utils.snowflake_time(member.id)
            e.add_field(name="Account created", value=f"<t:{int(created.timestamp())}:R>", inline=True)
        await ch.send(embed=e, view=BanView(member.id) if member else None)

    async def punish(self, member: discord.Member, reason: str, messages: list[discord.Message]):
        evidence = "\n".join(m.content[:120] for m in messages[:3])
        for m in messages:
            try:
                await m.delete()
            except discord.HTTPException:
                pass
        if member.guild_permissions.manage_messages or member.top_role >= member.guild.me.top_role:
            return  # never act on staff or roles above the bot
        mod = self.bot.get_cog("Moderation")
        if mod:
            cid = await mod.graduated_timeout(member, reason, f"{len(messages)} message(s) deleted automatically",
                                              evidence, "Gyuki Labs security")
            await self.alert(f"🚨 {reason} — case #{cid}", f"{len(messages)} message(s) deleted, graduated timeout applied.", member)

    # ---------------------------------------------------------------- raids
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.guild.id != self.bot.guild_id:
            return
        now = time.time()
        self.joins.append(now)
        while self.joins and now - self.joins[0] > self.raid_window:
            self.joins.popleft()
        age = dt.datetime.now(dt.timezone.utc) - discord.utils.snowflake_time(member.id)
        if member.bot:
            await self.alert("🤖 Bot added", "A bot joined the server. Check that this was intended.", member, "warning")
        elif age < dt.timedelta(days=self.new_account_days):
            await self.alert("🆕 Very new account joined", f"Account is {age.days} day(s) old. Links from it are blocked for now.",
                             member, "warning")
        if len(self.joins) >= self.raid_joins and now > self.raid_until:
            self.raid_until = now + 900
            guild = member.guild
            self.saved_level = guild.verification_level
            try:
                if guild.verification_level < discord.VerificationLevel.high:
                    await guild.edit(verification_level=discord.VerificationLevel.high, reason="Raid protection")
                lvl = "Verification level raised to HIGH for 15 minutes."
            except discord.HTTPException:
                lvl = "Could not raise the verification level."
            await self.alert("🛡️ Possible raid", f"{len(self.joins)} joins in {self.raid_window}s. {lvl} "
                             "Consider pausing invites (Server Settings → Invites).")

    @tasks.loop(minutes=1)
    async def raid_reset(self):
        if self.saved_level is not None and time.time() > self.raid_until and self.bot.guild:
            try:
                await self.bot.guild.edit(verification_level=self.saved_level, reason="Raid protection ended")
                await self.alert("✅ Raid protection ended", "Verification level restored.", color="success")
            except discord.HTTPException:
                pass
            self.saved_level = None

    @raid_reset.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    # ---------------------------------------------------------------- anti-nuke
    async def _actor(self, guild: discord.Guild, action: discord.AuditLogAction, target_id: int) -> discord.Member | None:
        try:
            async for entry in guild.audit_logs(limit=5, action=action):
                if entry.target and getattr(entry.target, "id", None) == target_id:
                    return guild.get_member(entry.user.id) if entry.user else None
        except discord.HTTPException:
            return None
        return None

    async def destructive_action(self, guild: discord.Guild, action: discord.AuditLogAction, target_id: int, what: str):
        if guild.id != self.bot.guild_id:
            return
        actor = await self._actor(guild, action, target_id)
        if actor is None or actor.id in (guild.owner_id, self.bot.user.id):
            return  # the owner is never restricted; our own provisioning never deletes
        now = time.time()
        q = self.destructive[actor.id]
        q.append(now)
        while q and now - q[0] > self.nuke_window:
            q.popleft()
        await self.alert(f"🗑️ {what} deleted", f"By {actor.mention}. ({len(q)} destructive action(s) in {self.nuke_window}s)",
                         actor, "warning")
        if len(q) >= self.nuke_limit:
            removable = [r for r in actor.roles if r < guild.me.top_role and not r.is_default() and not r.managed]
            try:
                if removable:
                    await actor.remove_roles(*removable, reason="Anti-nuke: mass deletion detected")
                if not actor.bot:
                    await actor.timeout(dt.timedelta(hours=1), reason="Anti-nuke: mass deletion detected")
                done = f"Removed {len(removable)} role(s)" + ("" if actor.bot else " and timed out for 1 h")
            except discord.HTTPException:
                done = "Could not restrict the account (role above the bot?) — act manually NOW"
            q.clear()
            mod = self.bot.get_cog("Moderation")
            if mod:
                await mod.open_case(actor, "Anti-nuke", f"{self.nuke_limit}+ deletions within {self.nuke_window}s", "",
                                    done, "Gyuki Labs security")
            await self.alert("☢️ ANTI-NUKE TRIGGERED", f"{done}. Check the audit log, restore with "
                             "`python scripts/provision.py --apply` (recreates missing channels/roles from config).", actor)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        await self.destructive_action(channel.guild, discord.AuditLogAction.channel_delete, channel.id, f"Channel #{channel.name}")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        await self.destructive_action(role.guild, discord.AuditLogAction.role_delete, role.id, f"Role {role.name}")

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        await self.destructive_action(guild, discord.AuditLogAction.ban, user.id, f"Member {user} banned —")

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel):
        await self.alert("🪝 Webhooks changed", f"A webhook was created/changed in {channel.mention}. Make sure this was intended.",
                         color="warning")

    # ---------------------------------------------------------------- messages
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild or message.guild.id != self.bot.guild_id:
            return
        member = message.author
        if not isinstance(member, discord.Member) or member.guild_permissions.manage_messages:
            return
        content = message.content or ""

        # 1) doxxing / secrets
        hits = [name for name, rx in DOXX_PATTERNS.items() if rx.search(content)]
        if hits:
            try:
                await message.delete()
            except discord.HTTPException:
                pass
            try:
                await member.send(f"Your message in #{message.channel} was removed because it contained a {', '.join(hits)}. "
                                  "Never post personal data or tokens publicly. If it was your own token, reset it now.")
            except discord.HTTPException:
                pass
            mod = self.bot.get_cog("Moderation")
            cid = await mod.open_case(member, "Privacy / doxxing", f"Message contained {', '.join(hits)}",
                                      "", "message deleted (notice)", "Gyuki Labs security") if mod else "?"
            await self.alert(f"🔒 Personal data removed — case #{cid}", f"Detected: {', '.join(hits)} in {message.channel.mention}. "
                             "The message was deleted (content not repeated here).", member, "warning")
            return

        # 2) links from brand-new accounts
        age = dt.datetime.now(dt.timezone.utc) - discord.utils.snowflake_time(member.id)
        joined = dt.datetime.now(dt.timezone.utc) - (member.joined_at or dt.datetime.now(dt.timezone.utc))
        if LINK.search(content) and (age < dt.timedelta(days=self.new_account_days) or joined < dt.timedelta(minutes=10)):
            await self.punish(member, "Link from a brand-new account", [message])
            return

        # 3) flooding and cross-channel copy-paste spam
        now = time.time()
        q = self.msgs[member.id]
        norm = re.sub(r"\s+", " ", content.lower()).strip()
        q.append((now, norm, message.channel.id, message))
        while q and now - q[0][0] > 30:
            q.popleft()
        recent = [x for x in q if now - x[0] <= self.flood_window]
        same = [x for x in q if x[1] and x[1] == norm]
        if len(recent) >= self.flood_messages:
            await self.punish(member, "Message flood", [x[3] for x in recent])
            q.clear()
        elif len(same) >= 3 and len({x[2] for x in same}) >= 2:
            await self.punish(member, "Copy-paste spam across channels", [x[3] for x in same])
            q.clear()


async def setup(bot):
    await bot.add_cog(Security(bot))
