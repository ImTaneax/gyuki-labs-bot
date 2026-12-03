"""Workshop commands use the single vendor wallet."""
import discord
from discord import app_commands
from discord.ext import commands
from glinfra.config import base_name
from ..app import embed
from ..logic.lab import GEAR,ASSETS,JOBS,puzzle,day_key,payback_hours
from ..logic.shared_coins import Vendor,SharedCoins,CoinUnavailable

class Lab(commands.Cog):
    lab=app_commands.Group(name="lab",description="Hardware workshop — shared UnbelievaBoat coins")
    def __init__(self,bot):
        self.bot=bot
        self.store=SharedCoins(bot.db.path,Vendor(bot.guild_id))

    async def permitted(self,i):
        ch=i.channel.parent if isinstance(i.channel,discord.Thread) else i.channel
        if i.guild_id!=self.bot.guild_id or base_name(getattr(ch,"name","")) not in {"arcade-chat","minigames","virtual-economy","bot-commands","leaderboards"}:
            await i.response.send_message("Use workshop commands in Community Arcade, outside casino-games.",ephemeral=True)
            return False
        return True

    async def execute(self,i,kind,value=None):
        if not await self.permitted(i):
            return
        await i.response.defer(ephemeral=True)
        try:
            message,amount=await self.store.action(i.user.id,kind,value)
            await i.followup.send(message+(f" · **{amount:,} shared coins**" if amount else ""),ephemeral=True)
        except CoinUnavailable as exc:
            await i.followup.send(str(exc),ephemeral=True)

    @lab.command(name="help",description="Hardware workshop instructions")
    async def help(self,i:discord.Interaction):
        if await self.permitted(i):
            await i.response.send_message(embed=embed("One shared coin economy","Use UnbelievaBoat /item store and /item buy for purchases. Old balances migrate automatically on the first shared action; /lab migrate can also be used manually. /lab work and /lab puzzle earn shared coins. /lab collect settles offline income (up to 7 days). Newly acquired assets start earning when first synchronized using /lab inventory or /lab collect. No real money, prizes, odds upgrades or paid privileges."),ephemeral=True)

    @lab.command(name="migrate",description="Transfer old local balances once to the shared wallet")
    @app_commands.checks.cooldown(1,10)
    async def migrate(self,i:discord.Interaction):
        await self.execute(i,"migrate")

    @lab.command(name="work",description="Complete a fixed-reward workshop job")
    @app_commands.choices(task=[app_commands.Choice(name=s[1],value=k) for k,s in JOBS.items()])
    @app_commands.checks.cooldown(1,5)
    async def work(self,i:discord.Interaction,task:app_commands.Choice[str]):
        await self.execute(i,"work",task.value)

    @lab.command(name="puzzle",description="Solve a daily number sequence")
    @app_commands.checks.cooldown(1,5)
    async def challenge(self,i:discord.Interaction,answer:int|None=None):
        if answer is not None:
            await self.execute(i,"puzzle",answer)
        elif await self.permitted(i):
            await i.response.send_message(f"Next number: **{puzzle(i.user.id,day_key())[0]}** — submit with /lab puzzle answer. Three attempts daily; 150 shared coins for a correct answer.",ephemeral=True)

    @lab.command(name="collect",description="Collect fixed offline income into the shared wallet")
    @app_commands.checks.cooldown(1,5)
    async def collect(self,i:discord.Interaction):
        await self.execute(i,"collect")

    @lab.command(name="inventory",description="Synchronize hardware owned in the shared store")
    async def inventory(self,i:discord.Interaction):
        await self.execute(i,"inventory")

    @lab.command(name="shop",description="See hardware prices in the shared store")
    async def shop(self,i:discord.Interaction):
        if not await self.permitted(i):
            return
        e=embed("Shared hardware catalog","Buy in UnbelievaBoat using /item buy. These are planned catalog prices until the store has been published.")
        e.add_field(name="Active gear",value="\n".join(f"{g.name}: {g.price:,} coins · +{g.bonus}/job" for g in GEAR),inline=False)
        e.add_field(name="Income assets",value="\n".join(f"{g.name}: {g.price:,} coins · {g.bonus}/h · ~{payback_hours(g):.0f}h upgrade payback" for g in ASSETS),inline=False)
        await i.response.send_message(embed=e,ephemeral=True)

    @lab.command(name="buy",description="Purchase hardware in UnbelievaBoat's store")
    async def buy(self,i:discord.Interaction):
        if await self.permitted(i):
            await i.response.send_message("Use UnbelievaBoat /item buy; no separate Gyuki wallet.",ephemeral=True)

    @lab.command(name="leaderboard",description="Workshop activity ranking (not a second wallet)")
    async def leaderboard(self,i:discord.Interaction):
        if not await self.permitted(i):
            return
        await i.response.defer(ephemeral=True)
        rows=await self.bot.db.all("SELECT user_id,earned FROM lab_players WHERE earned>0 ORDER BY earned DESC,user_id LIMIT 10")
        await i.followup.send(embed=embed("Lifetime workshop activity","\n".join(f"{n}. <@{r['user_id']}> — {r['earned']:,} earned" for n,r in enumerate(rows,1)) or "No entries yet."),ephemeral=True)

async def setup(bot):
    await bot.add_cog(Lab(bot))
