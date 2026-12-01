"""Moderation cases, graduated actions and appeals.

Every automatic or manual action creates a case (number, time, rule, reason, evidence,
action, system, status). Members can appeal; moderators uphold or overturn.
Bans are never automatic: the strongest automatic step is a timeout + escalation.
"""
from __future__ import annotations

import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.sanitize import sanitize

from ..app import embed, staff_only
from ..db import now

# Graduated timeouts by number of cases in the last 30 days (1st, 2nd, 3rd+).
LADDER_MINUTES = [10, 60, 24 * 60]


class AppealReview(discord.ui.View):
    def __init__(self, cog: "Moderation"):
        super().__init__(timeout=None)
        self.cog = cog

    async def _decide(self, interaction: discord.Interaction, overturn: bool):
        if not self.cog.bot.has_any(interaction.user, "moderators"):
            await interaction.response.send_message("Moderators only.", ephemeral=True)
            return
        case = await self.cog.bot.db.one("SELECT * FROM cases WHERE appeal_message_id=?", interaction.message.id)
        if not case or case["status"] not in ("appealed",):
            await interaction.response.send_message("Already decided.", ephemeral=True)
            return
        status = "overturned" if overturn else "upheld"
        await self.cog.bot.db.run("UPDATE cases SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?",
                                  status, interaction.user.id, now(), case["id"])
        member = interaction.guild.get_member(case["user_id"])
        if overturn and member and member.is_timed_out():
            await member.timeout(None, reason=f"Case #{case['id']} overturned by {interaction.user}")
        e = interaction.message.embeds[0]
        e.add_field(name="Decision", value=f"{'✅ Overturned' if overturn else '⚖️ Upheld'} by {interaction.user.mention}", inline=False)
        await interaction.response.edit_message(embed=e, view=None)
        if member:
            try:
                await member.send(f"Gyuki Labs: your appeal for case #{case['id']} was "
                                  f"{'accepted — the action was reversed.' if overturn else 'reviewed and the decision stands.'}")
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Overturn", style=discord.ButtonStyle.success, custom_id="gl:appeal:overturn")
    async def overturn(self, interaction: discord.Interaction, _):
        await self._decide(interaction, True)

    @discord.ui.button(label="Uphold", style=discord.ButtonStyle.secondary, custom_id="gl:appeal:uphold")
    async def uphold(self, interaction: discord.Interaction, _):
        await self._decide(interaction, False)


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        bot.add_view(AppealReview(self))

    # ---------------------------------------------------------------- core API used by other cogs
    async def open_case(self, user: discord.abc.User, rule: str, reason: str, evidence: str, action: str,
                        system: str) -> int:
        cid = await self.bot.db.run(
            "INSERT INTO cases(user_id, rule, reason, evidence, action, system, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
            user.id, rule, reason[:300], sanitize(evidence or "")[:500], action, system, "open", now())
        log = self.bot.channel("moderation-logs")
        if isinstance(log, discord.TextChannel):
            e = embed(f"Case #{cid} — {rule}", reason[:1000], "warning")
            e.add_field(name="User", value=f"{user.mention} (`{user.id}`)")
            e.add_field(name="Action", value=action)
            e.add_field(name="System", value=system)
            if evidence:
                e.add_field(name="Evidence (sanitised)", value=sanitize(evidence)[:500], inline=False)
            await log.send(embed=e)
        try:
            await user.send(embed=embed(f"Gyuki Labs — case #{cid}", (
                f"**Rule:** {rule}\n**Action:** {action}\n**Reason:** {reason}\n\n"
                f"Think this was a mistake? Use `/appeal case:{cid}` on the server. A human moderator will review it."), "warning"))
        except discord.HTTPException:
            pass
        return cid

    async def recent_cases(self, user_id: int, days: int = 30) -> int:
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat(timespec="seconds")
        row = await self.bot.db.one("SELECT COUNT(*) AS n FROM cases WHERE user_id=? AND created_at>=? AND status!='overturned'",
                                    user_id, since)
        return row["n"]

    async def graduated_timeout(self, member: discord.Member, rule: str, reason: str, evidence: str, system: str) -> int:
        """Timeout length grows with repeated cases; 3rd+ case is escalated to humans."""
        n = await self.recent_cases(member.id)
        minutes = LADDER_MINUTES[min(n, len(LADDER_MINUTES) - 1)]
        action = f"timeout {minutes} min"
        try:
            await member.timeout(dt.timedelta(minutes=minutes), reason=f"{rule}: {reason}"[:400])
        except discord.HTTPException:
            action = "timeout failed (role hierarchy)"
        cid = await self.open_case(member, rule, reason, evidence, action, system)
        if n + 1 >= 3:
            await self.escalate(member, f"Repeated violations ({n + 1} cases in 30 days). Consider a longer timeout or a ban.", cid)
        return cid

    async def escalate(self, member: discord.abc.User, text: str, case_id: int | None = None):
        ch = self.bot.channel("security-alerts")
        if isinstance(ch, discord.TextChannel):
            from .security import BanView
            e = embed("👮 Human review needed", text, "danger")
            e.add_field(name="User", value=f"{member.mention} (`{member.id}`)")
            if case_id:
                e.add_field(name="Case", value=f"#{case_id}")
            await ch.send(embed=e, view=BanView(member.id))

    # ---------------------------------------------------------------- commands
    @app_commands.command(description="Appeal a moderation decision")
    async def appeal(self, interaction: discord.Interaction, case: int, explanation: app_commands.Range[str, 10, 1000]):
        row = await self.bot.db.one("SELECT * FROM cases WHERE id=?", case)
        if not row or row["user_id"] != interaction.user.id:
            await interaction.response.send_message("No case with this number belongs to you.", ephemeral=True)
            return
        if row["status"] != "open":
            await interaction.response.send_message(f"Case #{case} is already {row['status']}.", ephemeral=True)
            return
        ch = self.bot.channel("moderation")
        if not isinstance(ch, discord.TextChannel):
            await interaction.response.send_message("Appeals are not available right now — open a ticket.", ephemeral=True)
            return
        e = embed(f"Appeal — case #{case}", sanitize(explanation), "light")
        e.add_field(name="User", value=f"{interaction.user.mention} (`{interaction.user.id}`)")
        e.add_field(name="Original", value=f"{row['rule']} → {row['action']} ({row['system']})")
        e.add_field(name="Reason", value=row["reason"][:500], inline=False)
        msg = await ch.send(embed=e, view=AppealReview(self))
        await self.bot.db.run("UPDATE cases SET status='appealed', appeal_text=?, appeal_message_id=? WHERE id=?",
                              explanation[:1000], msg.id, case)
        await interaction.response.send_message("Your appeal was sent to the moderators.", ephemeral=True)

    @app_commands.command(description="Moderators: warn a member (creates a case)")
    @staff_only("moderators")
    async def warn(self, interaction: discord.Interaction, member: discord.Member, rule: str, reason: str):
        cid = await self.open_case(member, rule[:80], reason, "", "warning", f"manual ({interaction.user})")
        await interaction.response.send_message(f"Case #{cid} created and the member was informed.", ephemeral=True)

    @app_commands.command(description="Moderators: show a member's cases")
    @staff_only("moderators")
    async def cases(self, interaction: discord.Interaction, member: discord.User):
        rows = await self.bot.db.all("SELECT * FROM cases WHERE user_id=? ORDER BY id DESC LIMIT 15", member.id)
        lines = [f"`#{r['id']}` {r['created_at'][:10]} · {r['rule']} · {r['action']} · {r['system']} · **{r['status']}**" for r in rows]
        await interaction.response.send_message(embed=embed(f"Cases — {member}", "\n".join(lines) or "No cases.", "light"), ephemeral=True)

    @app_commands.command(name="moderation-stats", description="Moderators: moderation statistics (30 days)")
    @staff_only("moderators")
    async def moderation_stats(self, interaction: discord.Interaction):
        since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)).isoformat(timespec="seconds")
        by_rule = await self.bot.db.all("SELECT rule, COUNT(*) AS n FROM cases WHERE created_at>=? GROUP BY rule ORDER BY n DESC", since)
        by_status = await self.bot.db.all("SELECT status, COUNT(*) AS n FROM cases WHERE created_at>=? GROUP BY status", since)
        e = embed("Moderation — last 30 days", color="light")
        e.add_field(name="By rule", value="\n".join(f"{r['rule']}: {r['n']}" for r in by_rule) or "—", inline=True)
        e.add_field(name="By status", value="\n".join(f"{r['status']}: {r['n']}" for r in by_status) or "—", inline=True)
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Moderation(bot))
