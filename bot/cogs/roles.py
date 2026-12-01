"""Self-assignable role menus and tester applications."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.config import load as load_server

from ..app import embed
from ..db import now

GROUPS = {"hardware": "🖥️ Hardware", "language": "🌍 Languages", "notifications": "🔔 Notifications", "fun": "🕹️ Fun extras"}
PANEL_MARKER = "gl-role-panel"


def self_roles() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {g: [] for g in GROUPS}
    for r in load_server().roles:
        if r.get("self_assignable") and r.get("group") in out and not r.get("permissions"):
            out[r["group"]].append(r["name"])
    return out


class RoleSelect(discord.ui.Select):
    def __init__(self, bot, group: str, names: list[str], member: discord.Member | None):
        current = {r.name for r in member.roles} if member else set()
        super().__init__(custom_id=f"gl:roles:{group}", placeholder=GROUPS[group], min_values=0, max_values=len(names),
                         options=[discord.SelectOption(label=n, value=n, default=n in current) for n in names])
        self.bot, self.group, self.names = bot, group, names

    async def callback(self, interaction: discord.Interaction):
        member = interaction.user
        allowed = set(self_roles()[self.group])            # re-check against config on every use
        chosen = set(self.values) & allowed
        add = [r for r in (self.bot.role(n) for n in chosen) if r and r not in member.roles]
        remove = [r for r in member.roles if r.name in allowed and r.name not in chosen]
        for r in add + remove:
            if r.permissions.value or r >= interaction.guild.me.top_role:
                await interaction.response.send_message("That role can't be self-assigned.", ephemeral=True)
                return
        try:
            if add:
                await member.add_roles(*add, reason="Self-assigned role menu")
            if remove:
                await member.remove_roles(*remove, reason="Self-assigned role menu")
        except discord.Forbidden:
            await interaction.response.send_message("I can't change these roles — please tell the staff.", ephemeral=True)
            return
        parts = ([f"added {', '.join(r.name for r in add)}"] if add else []) + ([f"removed {', '.join(r.name for r in remove)}"] if remove else [])
        await interaction.response.send_message(("Updated: " + "; ".join(parts)) if parts else "No changes.", ephemeral=True)


class RolePanel(discord.ui.View):
    """Persistent panel. Defaults are not shown (shared message); each click is per user."""
    def __init__(self, bot):
        super().__init__(timeout=None)
        for group, names in self_roles().items():
            if names:
                self.add_item(RoleSelect(bot, group, names[:25], None))


class TesterModal(discord.ui.Modal, title="Apply as Beta Tester"):
    hardware = discord.ui.TextInput(label="Your hardware (GPU+VRAM, CPU, RAM, OS)", style=discord.TextStyle.paragraph, max_length=400)
    experience = discord.ui.TextInput(label="Testing experience / why you want to help", style=discord.TextStyle.paragraph, max_length=800)
    time = discord.ui.TextInput(label="How often can you test?", max_length=100)

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        ch = self.bot.channel("tester_applications")
        if not isinstance(ch, discord.TextChannel):
            await interaction.response.send_message("Applications are not open yet.", ephemeral=True)
            return
        app_id = await self.bot.db.run("INSERT INTO tester_apps(user_id, created_at) VALUES (?,?)", interaction.user.id, now())
        e = embed(f"🧪 Tester application #{app_id}", color="light")
        e.add_field(name="Applicant", value=f"{interaction.user.mention} (`{interaction.user.id}`)", inline=False)
        e.add_field(name="Hardware", value=self.hardware.value, inline=False)
        e.add_field(name="Experience", value=self.experience.value, inline=False)
        e.add_field(name="Availability", value=self.time.value, inline=False)
        msg = await ch.send(embed=e, view=TesterReview(self.bot))
        await self.bot.db.run("UPDATE tester_apps SET message_id=? WHERE id=?", msg.id, app_id)
        await interaction.response.send_message("Thanks! The team will review your application.", ephemeral=True)


class TesterReview(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def _decide(self, interaction: discord.Interaction, approve: bool):
        if not self.bot.has_any(interaction.user, "developers") and not self.bot.has_any(interaction.user, "moderators"):
            await interaction.response.send_message("Only developers or moderators can decide.", ephemeral=True)
            return
        row = await self.bot.db.one("SELECT * FROM tester_apps WHERE message_id=?", interaction.message.id)
        if not row or row["status"] != "pending":
            await interaction.response.send_message("Already decided.", ephemeral=True)
            return
        await self.bot.db.run("UPDATE tester_apps SET status=? WHERE id=?", "approved" if approve else "declined", row["id"])
        member = interaction.guild.get_member(row["user_id"])
        if approve and member:
            role = self.bot.role(self.bot.cfg["roles"]["beta_tester"])
            if role:
                await member.add_roles(role, reason=f"Tester application approved by {interaction.user}")
        e = interaction.message.embeds[0]
        e.add_field(name="Decision", value=f"{'✅ Approved' if approve else '❌ Declined'} by {interaction.user.mention}", inline=False)
        await interaction.response.edit_message(embed=e, view=None)
        if member:
            try:
                await member.send(f"Your Gyuki Labs tester application was {'approved — welcome to the test team! 🧪' if approve else 'not accepted this time. Thank you for applying!'}")
            except discord.HTTPException:
                pass

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success, custom_id="gl:tester:approve")
    async def approve(self, interaction: discord.Interaction, _):
        await self._decide(interaction, True)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary, custom_id="gl:tester:decline")
    async def decline(self, interaction: discord.Interaction, _):
        await self._decide(interaction, False)


def role_panel_embed() -> discord.Embed:
    e = embed("Choose your roles", color="primary", description=(
        "Pick your **hardware**, **languages**, **notifications** and optional **fun extras** "
        "(arcade, minigames, memes, events, giveaways).\n\n"
        "**How:** tap the server name at the top → **Channels & Roles** (Kanäle & Rollen) → **Customize**. "
        "Change it any time — it always works.\n\n"
        "Testers: apply with `/tester`."))
    e.set_footer(text=f"Gyuki Labs · {PANEL_MARKER}")
    return e


class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        bot.add_view(TesterReview(bot))

    @app_commands.command(description="Choose your hardware, language, notification and fun roles")
    async def hardware(self, interaction: discord.Interaction):
        v = discord.ui.View(timeout=600)
        for group, names in self_roles().items():
            if names:
                sel = RoleSelect(self.bot, group, names[:25], interaction.user)
                sel.custom_id = f"gl:roles:{group}:{interaction.id}"
                v.add_item(sel)
        await interaction.response.send_message("Pick what fits you — changes apply instantly.", view=v, ephemeral=True)

    @app_commands.command(description="Apply to become a Beta Tester")
    @app_commands.checks.cooldown(1, 86400)
    async def tester(self, interaction: discord.Interaction):
        role = self.bot.role(self.bot.cfg["roles"]["beta_tester"])
        if role and role in interaction.user.roles:
            await interaction.response.send_message("You are already a Beta Tester. 🧪", ephemeral=True)
            return
        await interaction.response.send_modal(TesterModal(self.bot))

    async def post_panel(self):
        """The panel points to Discord's native Channels & Roles (works even when the bot is offline)."""
        ch = self.bot.channel("choose-your-roles")
        if not isinstance(ch, discord.TextChannel):
            return
        e = role_panel_embed()
        async for m in ch.history(limit=30):
            if m.author == self.bot.user and m.embeds and PANEL_MARKER in (m.embeds[0].footer.text or ""):
                await m.edit(embed=e, view=None)
                return
        await ch.send(embed=e)

    @commands.Cog.listener()
    async def on_ready(self):
        await self.post_panel()


async def setup(bot):
    await bot.add_cog(Roles(bot))
