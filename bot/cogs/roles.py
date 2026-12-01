"""Self-assignable role menus and tester applications."""
from __future__ import annotations

import asyncio
import weakref

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.config import load as load_server

from ..app import embed
from ..db import now

GROUPS = {"hardware": "🖥️ Hardware", "language": "🌍 Languages", "notifications": "🔔 Notifications", "fun": "🕹️ Fun extras"}
PANEL_MARKER = "gl-role-panel"
ROLE_LOCKS: weakref.WeakValueDictionary = weakref.WeakValueDictionary()


def member_lock(guild_id: int, user_id: int) -> asyncio.Lock:
    return ROLE_LOCKS.setdefault((guild_id, user_id), asyncio.Lock())


def role_safe(role: discord.Role, top: discord.Role) -> bool:
    return not role.managed and not role.is_default() and not role.permissions.value and role < top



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
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        if guild is None or guild.id != self.bot.guild_id or guild.me is None:
            await interaction.followup.send("Role selection is unavailable here.", ephemeral=True)
            return
        async with member_lock(guild.id, interaction.user.id):
            try:
                allowed = set(self_roles()[self.group])
                chosen = set(self.values)
                if not chosen <= allowed or not chosen <= set(self.names):
                    await interaction.followup.send("This menu is outdated. Open a new one.", ephemeral=True)
                    return
                member = await guild.fetch_member(interaction.user.id)
                # Resolve every requested role unambiguously, using fresh membership.
                resolved = {}
                for name in chosen:
                    matches = [r for r in guild.roles if r.name == name]
                    if len(matches) != 1 or not role_safe(matches[0], guild.me.top_role):
                        await interaction.followup.send("A selected role is unavailable. Please open a new menu or contact staff.", ephemeral=True)
                        return
                    resolved[name] = matches[0]
                add = [r for r in resolved.values() if r not in member.roles]
                remove = [r for r in member.roles if r.name in allowed and r.name not in chosen]
                if any(not role_safe(r, guild.me.top_role) for r in add + remove):
                    await interaction.followup.send("A role cannot be self-assigned. Please contact staff.", ephemeral=True)
                    return
                # Use individual role endpoints, preserving unrelated roles.
                if add:
                    await member.add_roles(*add, reason="Self-assigned role menu")
                if remove:
                    await member.remove_roles(*remove, reason="Self-assigned role menu")
                confirmed = await guild.fetch_member(member.id)
                actual = {r.name for r in confirmed.roles if r.name in allowed}
                if actual != chosen:
                    await interaction.followup.send("The selected roles could not all be confirmed. Reopen the menu to check.", ephemeral=True)
                    return
            except discord.HTTPException:
                await interaction.followup.send("Role changes could not be fully confirmed. Reopen the menu or use Channels & Roles.", ephemeral=True)
                return
        await interaction.followup.send("Roles updated." if add or remove else "No changes.", ephemeral=True)


class GroupButton(discord.ui.Button):
    def __init__(self, bot, group: str, row: int):
        emoji, label = GROUPS[group].split(" ", 1)
        super().__init__(label=label, emoji=emoji, style=discord.ButtonStyle.secondary,
                         custom_id=f"gl:role-group:{group}", row=row)
        self.bot, self.group = bot, group

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        if guild is None or guild.id != self.bot.guild_id:
            await interaction.followup.send("Role selection is unavailable here.", ephemeral=True)
            return
        try:
            member = await guild.fetch_member(interaction.user.id)
            names = self_roles()[self.group]
            if not names or len(names) > 25:
                await interaction.followup.send("This category is unavailable. Use Channels & Roles.", ephemeral=True)
                return
            view = discord.ui.View(timeout=600)
            select = RoleSelect(self.bot, self.group, names, member)
            select.custom_id = f"gl:roles:{self.group}:{interaction.id}"
            view.add_item(select)
            await interaction.followup.send("Select all that apply; deselect to remove roles in this category.",
                                            view=view, ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("Could not load your roles. Use Channels & Roles or try again.", ephemeral=True)


class RolePanel(discord.ui.View):
    """Persistent public category buttons; each opens a private, preselected menu."""
    def __init__(self, bot):
        super().__init__(timeout=None)
        for row, group in enumerate(GROUPS):
            self.add_item(GroupButton(bot, group, row))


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
        "Pick your **hardware**, **languages**, **notifications** and optional **fun extras**.\n\n"
        "Open a category, select everything that fits, and deselect to remove roles. "
        "Your existing selections are shown in your private menu.\n\n"
        "**Alternative:** Server → Channels & Roles → Customize. "
        "Testers: apply with `/tester`."))
    e.set_footer(text=f"Gyuki Labs · {PANEL_MARKER}")
    return e


class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        bot.add_view(TesterReview(bot))
        bot.add_view(RolePanel(bot))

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
                await m.edit(embed=e, view=RolePanel(self.bot))
                return
        await ch.send(embed=e, view=RolePanel(self.bot))

    @commands.Cog.listener()
    async def on_ready(self):
        await self.post_panel()


async def setup(bot):
    await bot.add_cog(Roles(bot))
