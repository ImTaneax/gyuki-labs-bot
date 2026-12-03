"""Gyuki Lab Workshop — progression without wagering or random rewards."""
import discord
from discord import app_commands
from discord.ext import commands
from glinfra.config import base_name
from ..app import embed
from ..logic.lab import BY_KEY, GEAR, ASSETS, ASSET_BY_KEY, payback_hours, OFFLINE_HOURS, JOBS, JOB_LIMIT, PUZZLE_LIMIT, LabStore, day_key, puzzle


class Lab(commands.Cog):
    lab = app_commands.Group(name="lab", description="Free hardware workshop and skill challenges")

    def __init__(self, bot):
        self.bot = bot
        self.store = LabStore(bot.db.path)

    async def permitted(self, interaction):
        ch = interaction.channel.parent if isinstance(interaction.channel, discord.Thread) else interaction.channel
        if interaction.guild_id != self.bot.guild_id or base_name(getattr(ch, "name", "")) not in {
            "arcade-chat", "minigames", "virtual-economy", "bot-commands", "leaderboards"
        }:
            await interaction.response.send_message("Use Lab commands in the Community Arcade channels, outside casino-games.", ephemeral=True)
            return False
        return True

    @lab.command(name="help", description="How the hardware workshop works")
    async def help(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.send_message(embed=embed("Gyuki Lab Workshop",
            "**Lab Credits (LC)** are separate from VP and UnbelievaBoat coins. "
            "LC are used only in this hardware tycoon: jobs, puzzles, equipment and income assets. They cannot be wagered, transferred, purchased with real money or redeemed.\n"
            "**/lab work** — choose Render, Compile or Archive (3 total jobs per UTC day).\n"
            "**/lab puzzle** — solve your number sequence; three attempts per day.\n"
            "**/lab shop** — nine active upgrades and six income assets; **/lab buy** — unlock the next tier.\n"
            "**/lab inventory** — gear, passive income and limits.\n"
            "**/lab collect** — collect accrued LC; income accrues while offline, up to 7 days.\n"
            "**/lab leaderboard** — total earned LC. No prizes or privileges.\n"
            "Gear increases matching job rewards; income assets pay fixed LC/hour. Never game odds. "
            "No streak requirement; missed days carry no penalty."), ephemeral=True)

    @lab.command(name="work", description="Complete a fixed-reward workshop job")
    @app_commands.choices(task=[app_commands.Choice(name=spec[1], value=key) for key, spec in JOBS.items()])
    @app_commands.checks.cooldown(1, 3)
    async def work(self, interaction: discord.Interaction, task: app_commands.Choice[str]):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        amount, total, used = await self.store.work(interaction.user.id, task.value, day_key())
        text = f"Earned **{amount} LC** · balance **{total:,} LC**\nJobs used today: {used}/{JOB_LIMIT}." if amount else f"No further credits available today or balance cap reached. Balance: {total:,} LC."
        await interaction.followup.send(embed=embed("Workshop — " + task.name, text), ephemeral=True)

    @lab.command(name="shop", description="Browse functional hardware upgrades")
    async def shop(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        row = await self.store.status(interaction.user.id)
        e = embed("Hardware shop", f"Balance: **{row['credits']:,} LC**\nUnlock tiers in order; the highest tier replaces the previous bonus.")
        for slot, label in (("gpu", "GPU · Render"), ("cpu", "CPU · Compile"), ("ssd", "SSD · Archive")):
            lines = []
            for g in GEAR:
                if g.slot == slot:
                    owned = " · owned" if row[slot] >= g.level else ""
                    lines.append(f"**{g.name}** — {g.price:,} LC · +{g.bonus} LC/job{owned}")
            e.add_field(name=label, value="\n".join(lines), inline=False)
        for slot, label in (("node", "Compute assets · passive"), ("storage", "Storage assets · passive")):
            lines = [f"**{a.name}** — {a.price:,} LC · {a.bonus} LC/hour · upgrade payback ~{payback_hours(a):.0f}h" + (" · owned" if row["assets"].get(slot, 0) >= a.level else "") for a in ASSETS if a.slot == slot]
            e.add_field(name=label, value="\n".join(lines), inline=False)
        e.add_field(name="Buy", value=f"Use /lab buy. Passive earnings: {row['income_hour']} LC/hour, up to 7 days offline. Collected automatically on Lab actions or /lab collect.", inline=False)
        await interaction.followup.send(embed=e, ephemeral=True)

    @lab.command(name="buy", description="Unlock the next hardware upgrade with LC")
    @app_commands.choices(item=[app_commands.Choice(name=g.name, value=g.key) for g in (*GEAR, *ASSETS)])
    async def buy(self, interaction: discord.Interaction, item: app_commands.Choice[str]):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        error, total = await self.store.buy(interaction.user.id, item.value)
        g = BY_KEY.get(item.value) or ASSET_BY_KEY[item.value]
        benefit = f"{g.bonus} LC/hour (fixed; upgrade payback ~{payback_hours(g):.0f}h)" if item.value in ASSET_BY_KEY else f"+{g.bonus} LC for each matching job"
        text = error or f"Unlocked **{g.name}**: {benefit}. Balance: {total:,} LC."
        await interaction.followup.send(text, ephemeral=True)

    @lab.command(name="inventory", description="Your Lab Credits, equipment and daily progress")
    async def inventory(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        row = await self.store.status(interaction.user.id)
        gear = [g.name for g in GEAR if row[g.slot] == g.level]
        gear.extend(a.name for a in ASSETS if row["assets"].get(a.slot) == a.level)
        day = day_key()
        jobs = row["jobs"] if row["work_day"] == day else 0
        attempts = row["attempts"] if row["puzzle_day"] == day else 0
        await interaction.followup.send(embed=embed("Lab inventory",
            f"Balance: **{row['credits']:,} LC**\nLifetime earned: {row['earned']:,} LC\n"
            f"Equipped: {', '.join(gear) or 'No gear yet'}\n"
            f"Passive income: {row['income_hour']} LC/hour · accrued this action: {row['offline_paid']} LC\n"
            f"Jobs: {jobs}/{JOB_LIMIT} · Puzzle attempts: {attempts}/{PUZZLE_LIMIT}"), ephemeral=True)

    @lab.command(name="collect", description="Collect fixed offline workshop earnings")
    @app_commands.checks.cooldown(1, 5)
    async def collect(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        row = await self.store.status(interaction.user.id)
        await interaction.followup.send(embed=embed("Offline earnings", f"Collected **{row['offline_paid']:,} LC** · balance **{row['credits']:,} LC**\nRate: {row['income_hour']} LC/hour; at most {OFFLINE_HOURS} hours per collection. Lab actions also collect automatically."), ephemeral=True)

    @lab.command(name="puzzle", description="Solve a daily number sequence for fixed LC")
    @app_commands.describe(answer="Next number; omit to view your puzzle")
    @app_commands.checks.cooldown(1, 3)
    async def challenge(self, interaction: discord.Interaction, answer: int | None = None):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        day = day_key()
        if answer is None:
            row = await self.store.status(interaction.user.id)
            if row["puzzle_day"] == day and row["solved"]:
                await interaction.followup.send("Today's puzzle is already solved.", ephemeral=True)
                return
            question, _ = puzzle(interaction.user.id, day)
            await interaction.followup.send(f"Next number: **{question}**\nSubmit with /lab puzzle answer:. Fixed reward: 150 LC; three attempts per UTC day.", ephemeral=True)
            return
        result, amount = await self.store.answer(interaction.user.id, answer, day)
        msg = {"already": "Already solved today.", "limit": "Today's attempts are used.", "wrong": "Not quite. Check the pattern.", "correct": f"Correct! +{amount} LC."}[result]
        await interaction.followup.send(msg, ephemeral=True)

    @lab.command(name="leaderboard", description="Top workshop members by lifetime earned LC")
    async def leaderboard(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        rows = await self.store.leaderboard()
        text = "\n".join(f"{i}. <@{uid}> — {earned:,} LC" for i, (uid, earned) in enumerate(rows, 1)) or "No entries yet."
        await interaction.followup.send(embed=embed("Workshop leaderboard", text), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Lab(bot))
