"""Optional arcade: free VIctory Points (no purchase, no transfer, no cash value) and minigames."""
from __future__ import annotations

import datetime as dt

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.config import load_bot_config, load_content

from glinfra.config import base_name

from ..app import embed
from ..logic.economy import can_buy, claim_daily, credit
from ..logic.games import (SLOT_PAYTABLE, Blackjack, ConnectFour, TicTacToe, coinflip, hand_value, pick_trivia,
                           roll_dice, roulette_payout, RED_NUMBERS, roulette_spin, slots_payout, slots_spin)

SHOP = load_bot_config()["economy"]["shop"]


class TriviaView(discord.ui.View):
    def __init__(self, cog, question: dict, asker: int):
        super().__init__(timeout=30)
        self.cog, self.q, self.asker, self.done = cog, question, asker, False
        for i, opt in enumerate(question["o"]):
            b = discord.ui.Button(label=opt[:80], style=discord.ButtonStyle.secondary, custom_id=f"t{i}")
            b.callback = self.make_cb(i)
            self.add_item(b)

    def make_cb(self, idx: int):
        async def cb(interaction: discord.Interaction):
            if interaction.user.id != self.asker:
                await interaction.response.send_message("Start your own with /trivia 🙂", ephemeral=True)
                return
            if self.done:
                return
            self.done = True
            correct = idx == self.q["a"]
            for i, child in enumerate(self.children):
                child.disabled = True
                if i == self.q["a"]:
                    child.style = discord.ButtonStyle.success
                elif i == idx:
                    child.style = discord.ButtonStyle.danger
            reward = self.cog.bot.cfg["arcade"]["trivia_reward"] if correct else 0
            if reward:
                await self.cog.add_points(interaction.user.id, reward)
            text = f"✅ Correct! +{reward} points." if correct else f"❌ The answer was **{self.q['o'][self.q['a']]}**."
            await interaction.response.edit_message(content=text, view=self)
            self.stop()
        return cb


class TTTButton(discord.ui.Button):
    def __init__(self, cell: int):
        super().__init__(label="​", style=discord.ButtonStyle.secondary, row=cell // 3)
        self.cell = cell

    async def callback(self, interaction: discord.Interaction):
        view: TTTView = self.view
        res = view.game.play(interaction.user.id, self.cell)
        if res != "ok":
            await interaction.response.send_message({"not your turn": "Not your turn.", "invalid": "That square is taken.",
                                                     "over": "The game is over."}.get(res, res), ephemeral=True)
            return
        self.label = "X" if view.game.board[self.cell] == 1 else "O"
        self.style = discord.ButtonStyle.danger if self.label == "X" else discord.ButtonStyle.primary
        self.disabled = True
        await view.after_move(interaction)


class TTTView(discord.ui.View):
    def __init__(self, cog, game: TicTacToe):
        super().__init__(timeout=300)
        self.cog, self.game = cog, game
        for i in range(9):
            self.add_item(TTTButton(i))

    async def after_move(self, interaction):
        w = self.game.winner()
        if w or self.game.full():
            for c in self.children:
                c.disabled = True
            if w:
                await self.cog.add_points(w, self.cog.bot.cfg["arcade"]["game_reward"])
            text = f"🏆 <@{w}> wins! (+{self.cog.bot.cfg['arcade']['game_reward']} points)" if w else "🤝 Draw."
            self.stop()
        else:
            text = f"Tic-Tac-Toe — <@{self.game.current}>'s turn"
        await interaction.response.edit_message(content=text, view=self)


class C4View(discord.ui.View):
    def __init__(self, cog, game: ConnectFour):
        super().__init__(timeout=600)
        self.cog, self.game = cog, game
        for col in range(game.cols):
            b = discord.ui.Button(label=str(col + 1), style=discord.ButtonStyle.secondary, row=0 if col < 4 else 1)
            b.callback = self.make_cb(col)
            self.add_item(b)

    def make_cb(self, col: int):
        async def cb(interaction: discord.Interaction):
            res = self.game.drop(interaction.user.id, col)
            if res != "ok":
                await interaction.response.send_message({"not your turn": "Not your turn.", "invalid": "That column is full.",
                                                         "over": "The game is over."}.get(res, res), ephemeral=True)
                return
            w = self.game.winner()
            if w or self.game.full():
                for c in self.children:
                    c.disabled = True
                if w:
                    await self.cog.add_points(w, self.cog.bot.cfg["arcade"]["game_reward"])
                head = f"🏆 <@{w}> wins!" if w else "🤝 Draw."
                self.stop()
            else:
                head = f"Connect Four — <@{self.game.current}>'s turn ({'🔴' if self.game.turn == 0 else '⚪'})"
            await interaction.response.edit_message(content=f"{head}\n{self.game.render()}", view=self)
        return cb


class ChallengeView(discord.ui.View):
    def __init__(self, opponent: int):
        super().__init__(timeout=120)
        self.opponent, self.accepted = opponent, None

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.opponent:
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return
        self.accepted = interaction
        self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.opponent:
            await interaction.response.send_message("This challenge isn't for you.", ephemeral=True)
            return
        self.accepted = False
        await interaction.response.edit_message(content="Challenge declined.", view=None)
        self.stop()


class BlackjackView(discord.ui.View):
    def __init__(self, cog, uid: int, game: Blackjack):
        super().__init__(timeout=120)
        self.cog, self.uid, self.game = cog, uid, game

    def render(self) -> discord.Embed:
        g = self.game
        dealer = " ".join(g.dealer) if g.finished else f"{g.dealer[0]} 🂠"
        e = embed("🃏 Blackjack", color="primary")
        e.add_field(name=f"You ({hand_value(g.player)})", value=" ".join(g.player), inline=True)
        e.add_field(name=f"Dealer ({hand_value(g.dealer) if g.finished else '?'})", value=dealer, inline=True)
        e.add_field(name="Bet", value=f"{g.bet} pts", inline=True)
        if g.finished:
            net = g.payout()
            e.add_field(name="Result", value={"blackjack": "Blackjack! 🎉", "win": "You win!", "push": "Push — bet returned.",
                                              "lose": "Dealer wins.", "bust": "Bust!"}[g.result] + f" ({net:+} pts)", inline=False)
        return e

    async def finish(self, interaction: discord.Interaction):
        if self.game.finished:
            for c in self.children:
                c.disabled = True
            await self.cog.add_points(self.uid, self.game.payout() + self.game.bet)   # stake was reserved at start
            self.stop()
        await interaction.response.edit_message(embed=self.render(), view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.uid:
            await interaction.response.send_message("This is not your table — start your own with /blackjack.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, _):
        self.game.hit()
        await self.finish(interaction)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, _):
        self.game.stand()
        await self.finish(interaction)

    async def on_timeout(self):
        if not self.game.finished:   # auto-stand so a reserved stake is never lost to a timeout
            self.game.stand()
            await self.cog.add_points(self.uid, self.game.payout() + self.game.bet)


class Arcade(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.recent_trivia: list[str] = []

    async def add_points(self, uid: int, amount: int) -> int:
        u = await self.bot.db.user(uid)
        new = credit(u["points"], amount, self.bot.cfg["economy"]["max_balance"])
        await self.bot.db.update_user(uid, points=new)
        return new

    @property
    def eco(self):
        return self.bot.cfg["economy"]

    @app_commands.command(description="Claim your free daily points")
    async def daily(self, interaction: discord.Interaction):
        u = await self.bot.db.user(interaction.user.id)
        res = claim_daily(u["last_daily"], u["streak"], dt.date.today(), self.eco["daily"], self.eco["daily_streak_bonus"],
                          self.eco["daily_streak_cap"])
        if res is None:
            await interaction.response.send_message("Already claimed today — come back tomorrow.", ephemeral=True)
            return
        amount, streak = res
        await self.bot.db.update_user(interaction.user.id, last_daily=dt.date.today().isoformat(), streak=streak)
        total = await self.add_points(interaction.user.id, amount)
        await interaction.response.send_message(embed=embed("Daily points", f"+**{amount}** {self.eco['symbol']} "
                                                            f"(streak {streak}) · balance **{total:,}**", "success"))

    @app_commands.command(description="Your VIctory Points balance")
    async def balance(self, interaction: discord.Interaction):
        u = await self.bot.db.user(interaction.user.id)
        await interaction.response.send_message(embed=embed(self.eco["currency"], f"**{u['points']:,}** {self.eco['symbol']}\n"
                                                            "Free points for fun only — they can't be bought, traded or cashed out.",
                                                            "light"), ephemeral=True)

    @app_commands.command(description="Cosmetic badges you can unlock with points")
    async def shop(self, interaction: discord.Interaction):
        lines = [f"`{i['key']}` — **{i['name']}** · {i['price']:,} {self.eco['symbol']}" for i in self.eco["shop"]]
        await interaction.response.send_message(embed=embed("Shop (cosmetic only)", "\n".join(lines) + "\n\nUse `/buy`. For functional hardware upgrades, see `/lab shop` (separate Lab Credits).", "light"),
                                                ephemeral=True)

    @app_commands.command(description="Unlock a cosmetic badge")
    @app_commands.choices(item=[app_commands.Choice(name=i["name"], value=i["key"]) for i in SHOP])
    async def buy(self, interaction: discord.Interaction, item: app_commands.Choice[str]):
        spec = next(i for i in self.eco["shop"] if i["key"] == item.value)
        u = await self.bot.db.user(interaction.user.id)
        err = can_buy(u["points"], spec["price"], set(u["badges"]), spec["key"])
        if err:
            await interaction.response.send_message(err, ephemeral=True)
            return
        await self.bot.db.update_user(interaction.user.id, points=u["points"] - spec["price"], badges=u["badges"] + [spec["key"]])
        await interaction.response.send_message(f"Unlocked **{spec['name']}** — it shows on your `/profile`.", ephemeral=True)

    @app_commands.command(description="A quick trivia question (+points if right)")
    @app_commands.checks.cooldown(1, 20)
    async def trivia(self, interaction: discord.Interaction):
        q = pick_trivia(load_content("trivia.yaml")["questions"], self.recent_trivia)
        self.recent_trivia = (self.recent_trivia + [q["q"]])[-10:]
        await interaction.response.send_message(f"🧠 **{q['q']}** (30s)", view=TriviaView(self, q, interaction.user.id))

    async def _challenge(self, interaction, opponent: discord.Member, game_name: str) -> discord.Interaction | None:
        if opponent.bot or opponent.id == interaction.user.id:
            await interaction.response.send_message("Challenge another member.", ephemeral=True)
            return None
        view = ChallengeView(opponent.id)
        await interaction.response.send_message(f"{opponent.mention}, {interaction.user.mention} challenges you to **{game_name}**!",
                                                view=view, allowed_mentions=discord.AllowedMentions(users=[opponent]))
        await view.wait()
        if not view.accepted:
            if view.accepted is None:
                await interaction.edit_original_response(content="Challenge expired.", view=None)
            return None
        return view.accepted

    @app_commands.command(description="Tic-Tac-Toe against another member")
    async def tictactoe(self, interaction: discord.Interaction, opponent: discord.Member):
        acc = await self._challenge(interaction, opponent, "Tic-Tac-Toe")
        if acc:
            game = TicTacToe((interaction.user.id, opponent.id))
            await acc.response.edit_message(content=f"Tic-Tac-Toe — <@{game.current}>'s turn (X)", view=TTTView(self, game))

    @app_commands.command(description="Connect Four against another member")
    async def connect4(self, interaction: discord.Interaction, opponent: discord.Member):
        acc = await self._challenge(interaction, opponent, "Connect Four")
        if acc:
            game = ConnectFour((interaction.user.id, opponent.id))
            await acc.response.edit_message(content=f"Connect Four — <@{game.current}>'s turn (🔴)\n{game.render()}",
                                            view=C4View(self, game))

    # ---------------------------------------------------------------- casino games (free points only)
    async def _stake(self, interaction: discord.Interaction, bet: int) -> bool:
        a = self.bot.cfg["arcade"]
        if not a.get("casino_enabled"):
            await interaction.response.send_message("Casino games are switched off.", ephemeral=True)
            return False
        ch = interaction.channel.parent if isinstance(interaction.channel, discord.Thread) else interaction.channel
        if base_name(getattr(ch, "name", "")) != a["casino_channel"]:
            target = self.bot.channel(a["casino_channel"])
            await interaction.response.send_message(f"Please play in {target.mention if target else '#' + a['casino_channel']}.",
                                                    ephemeral=True)
            return False
        if not 1 <= bet <= a["casino_max_bet"]:
            await interaction.response.send_message(f"Bet between 1 and {a['casino_max_bet']} points.", ephemeral=True)
            return False
        u = await self.bot.db.user(interaction.user.id)
        if u["points"] < bet:
            await interaction.response.send_message(f"You only have {u['points']} points. Get free points with /daily.", ephemeral=True)
            return False
        await self.bot.db.update_user(interaction.user.id, points=u["points"] - bet)   # reserve the stake
        return True

    @app_commands.command(description="Blackjack with free points (dealer stands on 17, blackjack pays 3:2)")
    @app_commands.checks.cooldown(1, 5)
    async def blackjack(self, interaction: discord.Interaction, bet: app_commands.Range[int, 1, 100000]):
        if not await self._stake(interaction, bet):
            return
        game = Blackjack(bet)
        view = BlackjackView(self, interaction.user.id, game)
        if game.finished:   # natural blackjack on the deal
            for c in view.children:
                c.disabled = True
            await self.add_points(interaction.user.id, game.payout() + bet)
        await interaction.response.send_message(embed=view.render(), view=view)

    @app_commands.command(description="Roulette with free points (European wheel, single zero)")
    @app_commands.choices(bet_on=[app_commands.Choice(name=n, value=v) for n, v in (
        ("Red (1:1)", "red"), ("Black (1:1)", "black"), ("Even (1:1)", "even"), ("Odd (1:1)", "odd"),
        ("1-18 (1:1)", "low"), ("19-36 (1:1)", "high"), ("Single number (35:1)", "number"))])
    @app_commands.checks.cooldown(1, 5)
    async def roulette(self, interaction: discord.Interaction, bet: app_commands.Range[int, 1, 100000],
                       bet_on: app_commands.Choice[str], number: app_commands.Range[int, 0, 36] | None = None):
        if bet_on.value == "number" and number is None:
            await interaction.response.send_message("Pick a number (0-36) for a single-number bet.", ephemeral=True)
            return
        if not await self._stake(interaction, bet):
            return
        result = roulette_spin()
        net = roulette_payout(bet_on.value, number, result, bet)
        total = await self.add_points(interaction.user.id, net + bet)
        colour = "🟢" if result == 0 else ("🔴" if result in RED_NUMBERS else "⚫")
        await interaction.response.send_message(embed=embed("🎡 Roulette", f"The ball lands on **{colour} {result}**.\n"
                                                            f"Your bet: {bet_on.name}{f' on {number}' if number is not None and bet_on.value == 'number' else ''}\n"
                                                            f"**{net:+} pts** · balance {total:,}", "primary"))

    @app_commands.command(description="Slots with free points (paytable: /slots shows it)")
    @app_commands.checks.cooldown(1, 5)
    async def slots(self, interaction: discord.Interaction, bet: app_commands.Range[int, 1, 100000]):
        if not await self._stake(interaction, bet):
            return
        reels = slots_spin()
        net = slots_payout(reels, bet)
        total = await self.add_points(interaction.user.id, net + bet)
        table = " · ".join(f"{s}×3 = {m}×" for s, m in SLOT_PAYTABLE.items())
        await interaction.response.send_message(embed=embed("🎰 Slots", f"**{' | '.join(reels)}**\n**{net:+} pts** · balance {total:,}\n\n"
                                                            f"-# Pair = bet back · {table}", "primary"))

    @app_commands.command(description="Flip a coin (just for fun)")
    async def coinflip(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🪙 **{coinflip()}**")

    @app_commands.command(description="Roll dice (just for fun)")
    async def dice(self, interaction: discord.Interaction, sides: app_commands.Range[int, 2, 100] = 6,
                   count: app_commands.Range[int, 1, 10] = 1):
        rolls = roll_dice(sides, count)
        await interaction.response.send_message(f"🎲 {', '.join(map(str, rolls))}" + (f" (total {sum(rolls)})" if count > 1 else ""))


async def setup(bot):
    await bot.add_cog(Arcade(bot))
