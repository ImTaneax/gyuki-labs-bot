"""Private support tickets as private threads (no extra channels, no third-party bot)."""
from __future__ import annotations

import asyncio
import logging
import discord
from discord import app_commands
from discord.ext import commands

from glinfra.sanitize import sanitize

from ..app import embed, staff_only
from ..db import now
from ..logic.tickets import CATEGORIES, STATUS_LABELS, can_transition

PANEL_MARKER = "gl-ticket-panel"
log = logging.getLogger(__name__)


class TicketModal(discord.ui.Modal):
    hardware = discord.ui.TextInput(label="GPU, VRAM, CPU, RAM, Windows, driver", style=discord.TextStyle.paragraph,
                                    max_length=400, required=False)
    release = discord.ui.TextInput(label="Release, launcher, resolution, settings", style=discord.TextStyle.paragraph,
                                   max_length=400, required=False)
    problem = discord.ui.TextInput(label="Describe the problem", style=discord.TextStyle.paragraph, max_length=1500)

    def __init__(self, cog: "Tickets", category: str):
        super().__init__(title=f"Ticket — {CATEGORIES[category][1]}"[:45])
        self.cog, self.category = cog, category

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.open_ticket(interaction, self.category, self.hardware.value, self.release.value, self.problem.value)


class CategorySelect(discord.ui.Select):
    def __init__(self, cog: "Tickets"):
        super().__init__(custom_id="gl:ticket:category", placeholder="Choose what your ticket is about…",
                         options=[discord.SelectOption(label=label, value=key, emoji=emoji)
                                  for key, (emoji, label) in CATEGORIES.items()])
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(TicketModal(self.cog, self.values[0]))


class PanelView(discord.ui.View):
    def __init__(self, cog: "Tickets"):
        super().__init__(timeout=None)
        self.add_item(CategorySelect(cog))


class TicketControls(discord.ui.View):
    def __init__(self, cog: "Tickets"):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.secondary, emoji="🙋", custom_id="gl:ticket:claim")
    async def claim(self, interaction: discord.Interaction, _):
        if not self.cog.bot.has_any(interaction.user, "support"):
            await interaction.response.send_message("Only the support team can claim tickets.", ephemeral=True)
            return
        await self.cog.bot.db.run("UPDATE tickets SET claimed_by=?, status='investigating' WHERE thread_id=?",
                                  interaction.user.id, interaction.channel.id)
        await interaction.response.send_message(embed=embed(None, f"{interaction.user.mention} is looking into this "
                                                                  f"({STATUS_LABELS['investigating']}).", "light"))

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="gl:ticket:close")
    async def close(self, interaction: discord.Interaction, _):
        await self.cog.close_ticket(interaction)


class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._open_lock = asyncio.Lock()
        bot.add_view(PanelView(self))
        bot.add_view(TicketControls(self))

    async def open_ticket(self, interaction, category, hardware, release, problem):
        bot, user = self.bot, interaction.user
        await interaction.response.defer(ephemeral=True, thinking=True)
        if interaction.guild_id != bot.guild_id or category not in CATEGORIES:
            await interaction.followup.send("Ticket creation is unavailable here.", ephemeral=True)
            return
        async with self._open_lock:
            open_count = await bot.db.one("SELECT COUNT(*) AS n FROM tickets WHERE user_id=? AND status!='closed'", user.id)
            if open_count["n"] >= bot.cfg["limits"]["ticket_open_per_user"]:
                await interaction.followup.send("You already have open tickets. Please continue there.", ephemeral=True)
                return
            ch = bot.channel("tickets")
            if not isinstance(ch, discord.TextChannel):
                await interaction.followup.send("The ticket channel is not set up yet.", ephemeral=True)
                return
            perms = ch.permissions_for(interaction.guild.me)
            if not (perms.view_channel and perms.create_private_threads and perms.send_messages_in_threads and perms.manage_threads):
                await interaction.followup.send("Private ticket creation is unavailable. Please contact support privately.", ephemeral=True)
                return
            tid = None
            thread = None
            try:
                tid = await bot.db.run("INSERT INTO tickets(user_id, category, opened_at) VALUES (?,?,?)", user.id, category, now())
                emoji, label = CATEGORIES[category]
                thread = await ch.create_thread(name=f"ticket-{tid:04d}-{label}"[:100], type=discord.ChannelType.private_thread,
                                                invitable=False, auto_archive_duration=10080)
                await bot.db.run("UPDATE tickets SET thread_id=? WHERE id=?", thread.id, tid)
                if thread.type != discord.ChannelType.private_thread or thread.invitable:
                    raise RuntimeError("Private thread verification failed")
                await thread.add_user(user)
                names = (user.name, user.display_name)
                e = embed(f"{emoji} Ticket #{tid:04d} — {label}", sanitize(problem, names)[:4000], "primary")
                if hardware:
                    e.add_field(name="Hardware & system", value=sanitize(hardware, names)[:1024], inline=False)
                if release:
                    e.add_field(name="Release & settings", value=sanitize(release, names)[:1024], inline=False)
                e.add_field(name="Status", value=STATUS_LABELS["open"], inline=True)
                e.add_field(name="Next step", value="Review logs and screenshots for personal data before posting. Authorized staff can access this private thread.", inline=False)
                await thread.send(content=user.mention, embed=e, view=TicketControls(self),
                                  allowed_mentions=discord.AllowedMentions(users=[user]))
            except Exception as exc:
                log.warning("Ticket creation failed (%s)", type(exc).__name__)
                if thread is not None:
                    try:
                        await thread.edit(archived=True, locked=True)
                    except discord.HTTPException:
                        log.warning("Incomplete ticket could not be archived")
                if tid is not None:
                    await bot.db.run("UPDATE tickets SET status='closed', closed_at=? WHERE id=?", now(), tid)
                await interaction.followup.send("Ticket setup failed. Please try again or contact support privately.", ephemeral=True)
                return
        await interaction.followup.send(f"Your private ticket is open: {thread.mention}", ephemeral=True)
        intake = bot.get_cog("TicketIntake")
        if intake is not None:
            try:
                await intake.scan_once()
            except Exception as exc:
                log.warning("Ticket notification scan failed (%s); periodic reconciliation will retry", type(exc).__name__)

    async def close_ticket(self, interaction: discord.Interaction):
        row = await self.bot.db.one("SELECT * FROM tickets WHERE thread_id=?", interaction.channel.id)
        if not row:
            await interaction.response.send_message("This is not a ticket.", ephemeral=True)
            return
        if interaction.user.id != row["user_id"] and not self.bot.has_any(interaction.user, "support"):
            await interaction.response.send_message("Only the ticket owner or support can close it.", ephemeral=True)
            return
        await self.bot.db.run("UPDATE tickets SET status='closed', closed_at=? WHERE id=?", now(), row["id"])
        await interaction.response.send_message(embed=embed("Ticket closed", f"Closed by {interaction.user.mention}. "
                                                            "Need more help? Open a new ticket.", "steel"))
        log = self.bot.channel("ticket_logs")
        if isinstance(log, discord.TextChannel):
            e = embed(f"Ticket #{row['id']:04d} closed", color="steel")
            e.add_field(name="Category", value=CATEGORIES[row["category"]][1])
            e.add_field(name="Owner", value=f"<@{row['user_id']}>")
            e.add_field(name="Closed by", value=interaction.user.mention)
            e.add_field(name="Thread", value=interaction.channel.mention)
            await log.send(embed=e)  # metadata only; the conversation stays in the private thread
        if isinstance(interaction.channel, discord.Thread):
            await interaction.channel.edit(archived=True, locked=True)

    # ---------------------------------------------------------------- commands
    ticket = app_commands.Group(name="ticket", description="Private support tickets")

    @ticket.command(name="open", description="Open a private support ticket")
    async def ticket_open(self, interaction: discord.Interaction):
        v = discord.ui.View(timeout=300)
        v.add_item(CategorySelect(self))
        v.children[0].custom_id = f"gl:ticket:category:{interaction.id}"
        await interaction.response.send_message("What is your ticket about?", view=v, ephemeral=True)

    @ticket.command(name="status", description="Support: set the status of this ticket")
    @app_commands.choices(status=[app_commands.Choice(name=l, value=k) for k, l in STATUS_LABELS.items()])
    @staff_only("support")
    async def ticket_status(self, interaction: discord.Interaction, status: app_commands.Choice[str]):
        row = await self.bot.db.one("SELECT * FROM tickets WHERE thread_id=?", interaction.channel.id)
        if not row:
            await interaction.response.send_message("Use this inside a ticket.", ephemeral=True)
            return
        if status.value == "closed":
            await self.close_ticket(interaction)
            return
        if not can_transition(row["status"], status.value):
            await interaction.response.send_message("That status change is not allowed.", ephemeral=True)
            return
        await self.bot.db.run("UPDATE tickets SET status=? WHERE id=?", status.value, row["id"])
        await interaction.response.send_message(embed=embed(None, f"Status: **{STATUS_LABELS[status.value]}**", "light"))

    @ticket.command(name="close", description="Close this ticket")
    async def ticket_close(self, interaction: discord.Interaction):
        await self.close_ticket(interaction)

    @ticket.command(name="panel", description="Staff: post or refresh the ticket panel")
    @staff_only("moderators")
    async def ticket_panel(self, interaction: discord.Interaction):
        await self.post_panel()
        await interaction.response.send_message("Ticket panel is up to date.", ephemeral=True)

    async def post_panel(self) -> None:
        ch = self.bot.channel("tickets")
        if not isinstance(ch, discord.TextChannel):
            return
        e = embed("🛟 Private support ticket", color="primary", description=(
            "Choose a category below. A **private thread** opens that you and authorized staff can access.\n\n"
            "Before opening a ticket, please check `/faq`, `/knownissues` and #troubleshooting.\n"
            "Public questions help others too — use #technical-support when it's not private.\n\n"
            "-# No reaction to the menu? Use /ticket open or contact support privately. Do not post private information in public channels."))
        e.set_footer(text=f"Gyuki Labs · {PANEL_MARKER}")
        async for m in ch.history(limit=30):
            if m.author == self.bot.user and m.embeds and PANEL_MARKER in (m.embeds[0].footer.text or ""):
                await m.edit(embed=e, view=PanelView(self))
                return
        await ch.send(embed=e, view=PanelView(self))

    @commands.Cog.listener()
    async def on_ready(self):
        await self.post_panel()


async def setup(bot):
    await bot.add_cog(Tickets(bot))
