"""Structured bug reports, user reports and suggestions."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.sanitize import sanitize

from ..app import embed, staff_only
from ..db import now
from ..logic.tickets import CATEGORIES, FORUM_TAG, STATUS_LABELS, can_transition

CATEGORY_CHOICES = [app_commands.Choice(name=label, value=key) for key, (_, label) in CATEGORIES.items()]
STATUS_CHOICES = [app_commands.Choice(name=label, value=key) for key, label in STATUS_LABELS.items()]


def clean(interaction: discord.Interaction, text: str) -> str:
    return sanitize(text or "", extra_names=(interaction.user.name, interaction.user.display_name))


async def post_to_forum(bot, channel_key: str, title: str, content: str | None, e: discord.Embed,
                        tag_names: list[str]) -> discord.abc.Messageable | None:
    ch = bot.channel(channel_key)
    if isinstance(ch, discord.ForumChannel):
        tags = [t for t in ch.available_tags if t.name in tag_names][:5]
        created = await ch.create_thread(name=title[:100], content=content, embed=e, applied_tags=tags,
                                         allowed_mentions=discord.AllowedMentions.none())
        return created.thread
    if isinstance(ch, discord.TextChannel):  # before Community is enabled the forum may not exist yet
        msg = await ch.send(content=content, embed=e)
        return await msg.create_thread(name=title[:100])
    return None


class BugReportModal(discord.ui.Modal, title="Bug report"):
    summary = discord.ui.TextInput(label="Short title", max_length=90, placeholder="e.g. Black textures on buildings at night")
    hardware = discord.ui.TextInput(label="Hardware & system", style=discord.TextStyle.paragraph, max_length=400,
                                    placeholder="GPU + VRAM, CPU, RAM, Windows version, GPU driver version")
    setup = discord.ui.TextInput(label="Release, launcher & settings", style=discord.TextStyle.paragraph, max_length=500,
                                 placeholder="Release tag, launcher, profile, output/internal resolution, upscaler, frame generation")
    what = discord.ui.TextInput(label="What happened? What did you expect?", style=discord.TextStyle.paragraph, max_length=1000,
                                placeholder="Include the exact error message if there is one")
    steps = discord.ui.TextInput(label="Steps to reproduce", style=discord.TextStyle.paragraph, max_length=800,
                                 placeholder="1. Start ... 2. Go to ... 3. ...")

    def __init__(self, bot, category: str):
        super().__init__()
        self.bot, self.category = bot, category

    async def on_submit(self, interaction: discord.Interaction):
        emoji, label = CATEGORIES[self.category]
        e = embed(f"{emoji} {clean(interaction, self.summary.value)}", color="danger")
        e.add_field(name="Category", value=label, inline=True)
        e.add_field(name="Status", value=STATUS_LABELS["open"], inline=True)
        e.add_field(name="Hardware & system", value=clean(interaction, self.hardware.value)[:1024], inline=False)
        e.add_field(name="Release, launcher & settings", value=clean(interaction, self.setup.value)[:1024], inline=False)
        e.add_field(name="What happened", value=clean(interaction, self.what.value)[:1024], inline=False)
        e.add_field(name="Steps to reproduce", value=clean(interaction, self.steps.value)[:1024], inline=False)
        e.set_author(name=f"Reported by {interaction.user.display_name}")
        await interaction.response.defer(ephemeral=True, thinking=True)
        thread = await post_to_forum(self.bot, "bug_reports", f"[{label}] {clean(interaction, self.summary.value)}",
                                     f"Reporter: {interaction.user.mention} — add screenshots and logs below "
                                     "(remove personal paths and names first).", e, ["Open", "Graphics" if self.category == "graphics" else
                                                                                       "Performance" if self.category == "performance" else
                                                                                       "Crash" if self.category == "crash" else ""])
        if thread is None:
            await interaction.followup.send("The bug-reports channel is not set up yet. Please tell the staff.", ephemeral=True)
            return
        await self.bot.db.run("INSERT INTO bugreports(user_id, thread_id, title, created_at) VALUES (?,?,?,?)",
                              interaction.user.id, thread.id, clean(interaction, self.summary.value)[:90], now())
        await interaction.followup.send(f"Thanks! Your report is here: {thread.mention}\n"
                                        "Common sensitive patterns were filtered; please review attachments and avoid sharing personal data.",
                                        ephemeral=True)


class ReportModal(discord.ui.Modal, title="Report to moderators"):
    reason = discord.ui.TextInput(label="What is wrong?", style=discord.TextStyle.paragraph, max_length=800)

    def __init__(self, bot, target: discord.abc.User | None, message: discord.Message | None):
        super().__init__()
        self.bot, self.target, self.message = bot, target, message

    async def on_submit(self, interaction: discord.Interaction):
        ch = self.bot.channel("moderation_logs")
        e = embed("🚩 Member report", self.reason.value, "warning")
        e.add_field(name="Reporter", value=f"{interaction.user.mention} (`{interaction.user.id}`)", inline=True)
        if self.target:
            e.add_field(name="Reported", value=f"{self.target.mention} (`{self.target.id}`)", inline=True)
        if self.message:
            e.add_field(name="Message", value=f"[Jump]({self.message.jump_url})\n>>> {discord.utils.escape_mentions(self.message.content[:700]) or '(no text)'}",
                        inline=False)
        await interaction.response.defer(ephemeral=True)
        verified = self.bot.role("Verified")
        if not isinstance(ch, discord.TextChannel) or ch.permissions_for(ch.guild.default_role).view_channel or (verified and ch.permissions_for(verified).view_channel):
            await interaction.followup.send("Private report delivery is unavailable. Please contact the moderation team privately.", ephemeral=True)
            return
        try:
            await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            await interaction.followup.send("Report could not be delivered. Please try again or contact a moderator privately.", ephemeral=True)
            return
        await interaction.followup.send("Your report was delivered to the restricted moderation channel.", ephemeral=True)


class SuggestModal(discord.ui.Modal, title="Suggestion"):
    idea = discord.ui.TextInput(label="Your idea in one line", max_length=90)
    details = discord.ui.TextInput(label="Details — why would it help?", style=discord.TextStyle.paragraph, max_length=1500)

    def __init__(self, bot, area: str):
        super().__init__()
        self.bot, self.area = bot, area

    async def on_submit(self, interaction: discord.Interaction):
        e = embed(f"💡 {clean(interaction, self.idea.value)}", clean(interaction, self.details.value), "light")
        e.add_field(name="Status", value="Open", inline=False)
        e.set_footer(text="Gyuki Labs | managed-suggestion-v1")
        e.set_author(name=f"Suggested by {interaction.user.display_name}")
        await interaction.response.defer(ephemeral=True)
        thread = await post_to_forum(self.bot, "suggestions", clean(interaction, self.idea.value), None, e, [self.area])
        if thread is None:
            await interaction.followup.send("The suggestions channel is not set up yet.", ephemeral=True)
            return
        try:
            starter = thread.starter_message or await thread.fetch_message(thread.id)
            await starter.add_reaction("👍")
            await starter.add_reaction("👎")
        except discord.HTTPException:
            pass
        await interaction.followup.send(f"Posted: {thread.mention}", ephemeral=True)


class Support(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.ctx_report = app_commands.ContextMenu(name="Report message", callback=self.report_message)
        bot.tree.add_command(self.ctx_report)

    async def cog_unload(self):
        self.bot.tree.remove_command(self.ctx_report.name, type=self.ctx_report.type)

    @app_commands.command(description="Report a bug with a structured form")
    @app_commands.choices(category=CATEGORY_CHOICES)
    async def bugreport(self, interaction: discord.Interaction, category: app_commands.Choice[str]):
        if not self.bot.limits.hit("bug", interaction.user.id, self.bot.cfg["limits"]["bugreport_per_hour"]):
            await interaction.response.send_message("You reached the bug report limit for this hour.", ephemeral=True)
            return
        await interaction.response.send_modal(BugReportModal(self.bot, category.value))

    @app_commands.command(description="Staff: set the status of a bug report (use inside its post)")
    @app_commands.choices(status=STATUS_CHOICES)
    @staff_only("support")
    async def bugstatus(self, interaction: discord.Interaction, status: app_commands.Choice[str]):
        thread = interaction.channel
        row = await self.bot.db.one("SELECT * FROM bugreports WHERE thread_id=?", getattr(thread, "id", 0))
        if not row:
            await interaction.response.send_message("Use this inside a bug report post.", ephemeral=True)
            return
        if not can_transition(row["status"], status.value):
            await interaction.response.send_message(f"Can't change {row['status']} → {status.value}.", ephemeral=True)
            return
        await self.bot.db.run("UPDATE bugreports SET status=? WHERE id=?", status.value, row["id"])
        if isinstance(thread, discord.Thread) and isinstance(thread.parent, discord.ForumChannel):
            status_tags = set(FORUM_TAG.values())
            keep = [t for t in thread.applied_tags if t.name not in status_tags]
            new = [t for t in thread.parent.available_tags if t.name == FORUM_TAG[status.value]]
            await thread.edit(applied_tags=(keep + new)[:5], archived=status.value == "closed",
                              locked=status.value == "closed")
        await interaction.response.send_message(embed=embed(f"Status: {STATUS_LABELS[status.value]}",
                                                            f"Updated by {interaction.user.mention}", "light"))

    @app_commands.command(description="Report a member privately to the moderators")
    async def report(self, interaction: discord.Interaction, member: discord.Member):
        if not self.bot.limits.hit("report", interaction.user.id, self.bot.cfg["limits"]["report_per_hour"]):
            await interaction.response.send_message("Too many reports this hour.", ephemeral=True)
            return
        await interaction.response.send_modal(ReportModal(self.bot, member, None))

    async def report_message(self, interaction: discord.Interaction, message: discord.Message):
        if not self.bot.limits.hit("report", interaction.user.id, self.bot.cfg["limits"]["report_per_hour"]):
            await interaction.response.send_message("Too many reports this hour.", ephemeral=True)
            return
        await interaction.response.send_modal(ReportModal(self.bot, message.author, message))

    @app_commands.command(name="suggest-status", description="Staff: update a managed suggestion in its forum post")
    @staff_only("staff")
    @app_commands.choices(status=[app_commands.Choice(name=s, value=s) for s in ("Open", "Reviewing", "Planned", "Implemented", "Declined")])
    async def suggest_status(self, interaction: discord.Interaction, status: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True)
        thread = interaction.channel
        parent = self.bot.channel("suggestions")
        if not isinstance(thread, discord.Thread) or parent is None or thread.parent_id != parent.id:
            await interaction.followup.send("Use this inside a suggestion post.", ephemeral=True)
            return
        try:
            m = thread.starter_message or await thread.fetch_message(thread.id)
            if m.author.id != self.bot.user.id or len(m.embeds) != 1 or m.embeds[0].footer.text != "Gyuki Labs | managed-suggestion-v1":
                await interaction.followup.send("This is not a managed suggestion.", ephemeral=True)
                return
            e = discord.Embed.from_dict(m.embeds[0].to_dict())
            idx = next(i for i, f in enumerate(e.fields) if f.name == "Status")
            e.set_field_at(idx, name="Status", value=status.value, inline=False)
            await m.edit(embed=e, allowed_mentions=discord.AllowedMentions.none())
        except (discord.HTTPException, StopIteration):
            await interaction.followup.send("Could not update the suggestion.", ephemeral=True)
            return
        await interaction.followup.send("Suggestion status updated.", ephemeral=True)

    @app_commands.command(description="Suggest something for the server or the project")
    @app_commands.choices(area=[app_commands.Choice(name="Server", value="Server"), app_commands.Choice(name="Project", value="Project")])
    @app_commands.checks.cooldown(3, 3600)
    async def suggest(self, interaction: discord.Interaction, area: app_commands.Choice[str]):
        await interaction.response.send_modal(SuggestModal(self.bot, area.value))


async def setup(bot):
    await bot.add_cog(Support(bot))
