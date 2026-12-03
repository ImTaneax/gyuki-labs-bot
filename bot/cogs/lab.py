"""Gyuki Lab Workshop — progression without wagering or random rewards."""
import discord
from discord import app_commands
from discord.ext import commands
from glinfra.config import base_name
from ..app import embed
from ..logic.lab import BY_KEY, GEAR, JOBS, JOB_LIMIT, PUZZLE_LIMIT, LabStore, day_key, puzzle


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
            "They cannot be wagered, transferred, bought or redeemed.\n"
            "**/lab work** — choose Render, Compile or Archive (3 total jobs per UTC day).\n"
            "**/lab puzzle** — solve your number sequence; three attempts per day.\n"
            "**/lab shop** — nine gear upgrades; **/lab buy** — unlock the next tier.\n"
            "**/lab inventory** — your gear, earnings and daily limits.\n"
            "**/lab leaderboard** — total earned LC. No prizes or privileges.\n"
            "Upgrades increase only matching fixed job rewards, never game odds. "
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
        e.add_field(name="Buy", value="Use /lab buy and choose an upgrade.", inline=False)
        await interaction.followup.send(embed=e, ephemeral=True)

    @lab.command(name="buy", description="Unlock the next hardware upgrade with LC")
    @app_commands.choices(item=[app_commands.Choice(name=g.name, value=g.key) for g in GEAR])
    async def buy(self, interaction: discord.Interaction, item: app_commands.Choice[str]):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        error, total = await self.store.buy(interaction.user.id, item.value)
        g = BY_KEY[item.value]
        text = error or f"Unlocked **{g.name}**: +{g.bonus} LC for each matching job. Balance: {total:,} LC."
        await interaction.followup.send(text, ephemeral=True)

    @lab.command(name="inventory", description="Your Lab Credits, equipment and daily progress")
    async def inventory(self, interaction: discord.Interaction):
        if not await self.permitted(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        row = await self.store.status(interaction.user.id)
        gear = [g.name for g in GEAR if row[g.slot] == g.level]
        day = day_key()
        jobs = row["jobs"] if row["work_day"] == day else 0
        attempts = row["attempts"] if row["puzzle_day"] == day else 0
        await interaction.followup.send(embed=embed("Lab inventory",
            f"Balance: **{row['credits']:,} LC**\nLifetime earned: {row['earned']:,} LC\n"
            f"Equipped: {', '.join(gear) or 'No gear yet'}\n"
            f"Jobs: {jobs}/{JOB_LIMIT} · Puzzle attempts: {attempts}/{PUZZLE_LIMIT}"), ephemeral=True)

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
