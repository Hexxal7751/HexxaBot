"""Flip & Find for HexxaBot V7, including a memory-based bot opponent."""
import asyncio
import logging
import random
import time
import discord
from discord import app_commands
from utils.database import get_flipnfind_stats, update_flipnfind_stats, get_flipnfind_leaderboard, run_db

logger = logging.getLogger(__name__)
active_games = {}
INVITE_TIMEOUT = 60
DIFFICULTY_CONFIG = {
    "easy": {"grid": 4, "time_limit": None, "pairs": 8},
    "medium": {"grid": 4, "time_limit": 90, "pairs": 8},
    "hard": {"grid": 5, "time_limit": None, "pairs": 12},
    "extreme": {"grid": 5, "time_limit": 120, "pairs": 12},
}
SYMBOLS = ["🍎", "🍋", "🍇", "🍒", "🥝", "🍉", "🍓", "🥥", "🍍", "🥑", "🍑", "🫐"]
STAR = "⭐"


class FlipGame:
    def __init__(self, p1, p2, difficulty):
        self.players = [p1, p2]
        self.difficulty = difficulty
        self.config = DIFFICULTY_CONFIG[difficulty]
        values = SYMBOLS[:self.config["pairs"]] * 2
        if self.config["grid"] == 5:
            values.append(STAR)
        random.shuffle(values)
        self.cards = values
        self.matched = set()
        self.revealed = set()
        self.scores = {p1.id: 0, p2.id: 0}
        self.star_cards = {p1.id: 0, p2.id: 0}
        self.known = {p1.id: {}, p2.id: {}}
        self.turn = 0
        self.first_pick = None
        self.turns = 0
        self.started = time.monotonic()
        self.deadline = self.started + self.config["time_limit"] if self.config["time_limit"] else None
        self.finished = False
        self.winner = None
        self.reason = None
        self.locked = False

    @property
    def current(self): return self.players[self.turn]
    @property
    def size(self): return self.config["grid"]
    @property
    def elapsed(self): return time.monotonic() - self.started
    @property
    def remaining(self): return max(0, int(self.deadline - time.monotonic())) if self.deadline else None

    def face_up(self, index): return index in self.matched or index in self.revealed

    def embed(self):
        rows = []
        for r in range(self.size):
            cells = []
            for c in range(self.size):
                i = r * self.size + c
                cells.append(self.cards[i] if self.face_up(i) else "▧")
            rows.append(" ".join(cells))
        desc = "\n".join(f"`{i+1:02}` {row}" for i, row in enumerate(rows))
        embed = discord.Embed(title="🎴 Flip & Find", description=f"**{self.difficulty.title()} mode** · {self.size}×{self.size}\n```\n{desc}\n```", color=discord.Color.purple())
        embed.add_field(name=f"{getattr(self.players[0], 'display_name', getattr(self.players[0], 'name', 'Player'))}", value=f"⭐ {self.scores[self.players[0].id]} points", inline=True)
        embed.add_field(name=f"{getattr(self.players[1], 'display_name', getattr(self.players[1], 'name', 'Player'))}", value=f"⭐ {self.scores[self.players[1].id]} points", inline=True)
        if self.finished:
            if self.winner: embed.add_field(name="Winner", value=f"🏆 {self.winner.mention}", inline=False)
            else: embed.add_field(name="Result", value=self.reason or "Game ended", inline=False)
        else:
            turn_text = f"{self.current.mention}'s turn" + (f" · {self.remaining}s left" if self.remaining is not None else "")
            embed.add_field(name="Current turn", value=turn_text, inline=False)
            embed.add_field(name="Cards left", value=str(len(self.cards) - len(self.matched)), inline=True)
            embed.add_field(name="Moves", value=str(self.turns), inline=True)
        embed.set_footer(text="HexxaBot V7 • Match pairs to score • A star card is worth a bonus point")
        return embed

    def remember_visible(self, player):
        memory = self.known[player.id]
        for index in self.revealed | self.matched:
            memory[index] = self.cards[index]

    def choose_bot_cards(self):
        bot = self.current
        available = [i for i in range(len(self.cards)) if i not in self.matched]
        memory = {i: v for i, v in self.known[bot.id].items() if i in available}
        # First choose two remembered identical cards, if any.
        groups = {}
        for idx, value in memory.items(): groups.setdefault(value, []).append(idx)
        for value, indexes in groups.items():
            if value != STAR and len(indexes) >= 2:
                return indexes[0], indexes[1]
        # Otherwise use one known card and probe an unknown card, or probe two unknown cards.
        known_unmatched = [i for i in available if i in memory]
        unknown = [i for i in available if i not in memory]
        first = random.choice(known_unmatched) if known_unmatched else random.choice(unknown)
        remaining = [i for i in available if i != first]
        # Slightly smarter selection: if known pair partner not found, explore unknowns.
        second = random.choice([i for i in remaining if i not in memory] or remaining)
        return first, second


class FlipInvite(discord.ui.View):
    def __init__(self, opponent):
        super().__init__(timeout=INVITE_TIMEOUT)
        self.opponent = opponent
        self.accepted = None
        self.event = asyncio.Event()
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("This invitation is not for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success, emoji="✅")
    async def accept(self, interaction, button):
        self.accepted = True
        for child in self.children: child.disabled = True
        await interaction.response.edit_message(content="Challenge accepted. Starting the match!", embed=None, view=self)
        self.event.set(); self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, emoji="✖️")
    async def decline(self, interaction, button):
        self.accepted = False
        for child in self.children: child.disabled = True
        await interaction.response.edit_message(content="Challenge declined.", embed=None, view=self)
        self.event.set(); self.stop()

    async def on_timeout(self):
        for child in self.children: child.disabled = True
        if self.message:
            try: await self.message.edit(content="This Flip & Find invitation has expired.", embed=None, view=self)
            except (discord.NotFound, discord.HTTPException): pass
        self.stop()


class FlipView(discord.ui.View):
    def __init__(self, game, supabase, guild_id):
        super().__init__(timeout=900)
        self.game, self.supabase, self.guild_id = game, supabase, int(guild_id)
        self.message = None
        self.finished_saved = False
        self.ai_task = None
        self.timer_task = asyncio.create_task(self._timer())
        self._build()

    def _build(self):
        self.clear_items()
        for index, value in enumerate(self.game.cards):
            visible = self.game.face_up(index)
            label = value if visible else "?"
            style = discord.ButtonStyle.success if index in self.game.matched else (discord.ButtonStyle.primary if index in self.game.revealed else discord.ButtonStyle.secondary)
            disabled = self.game.finished or self.game.locked or visible
            button = discord.ui.Button(label=label, style=style, row=index // self.game.size, custom_id=f"flip7_{index}", disabled=disabled)
            async def callback(interaction, i=index): await self._pick(interaction, i)
            button.callback = callback
            self.add_item(button)
        # A 5x5 board uses all 25 Discord components; a separate quit control would exceed the platform limit.
        if self.game.size == 4:
            quit_button = discord.ui.Button(label="Quit", style=discord.ButtonStyle.danger, row=4, disabled=self.game.finished)
            quit_button.callback = self._quit
            self.add_item(quit_button)

    async def _edit(self):
        self._build()
        if self.message:
            try: await self.message.edit(embed=self.game.embed(), view=self)
            except (discord.NotFound, discord.HTTPException): pass

    async def _pick(self, interaction, index):
        g = self.game
        if g.finished: return await interaction.response.send_message("This game has ended.", ephemeral=True)
        if interaction.user.id != g.current.id: return await interaction.response.send_message("It's not your turn.", ephemeral=True)
        if g.locked or index in g.matched or index in g.revealed: return await interaction.response.send_message("Choose a face-down card.", ephemeral=True)
        g.revealed.add(index)
        g.remember_visible(g.current)
        if g.cards[index] == STAR:
            scorer = g.current
            g.matched.add(index)
            g.scores[scorer.id] += 1
            g.star_cards[scorer.id] += 1
            g.turns += 1
            g.turn = 1 - g.turn
            if len(g.matched) == len(g.cards):
                g.finished = True
                p1, p2 = g.players
                if g.scores[p1.id] > g.scores[p2.id]: g.winner = p1
                elif g.scores[p2.id] > g.scores[p1.id]: g.winner = p2
                else: g.reason = "It's a tie!"
            self._build()
            await interaction.response.edit_message(embed=g.embed(), view=self)
            if g.finished: await self._finish()
            elif g.current.bot: self.ai_task = asyncio.create_task(self._bot_turn())
            return
        if g.first_pick is None:
            g.first_pick = index
            self._build()
            await interaction.response.edit_message(embed=g.embed(), view=self)
            return
        # Second pick: resolve the pair while controls are locked.
        first = g.first_pick
        second = index
        g.first_pick = None
        g.turns += 1
        g.locked = True
        g.remember_visible(g.current)
        self._build()
        await interaction.response.edit_message(embed=g.embed(), view=self)
        await self._resolve_pair(first, second)

    async def _resolve_pair(self, first, second):
        g = self.game
        player = g.current
        a, b = g.cards[first], g.cards[second]
        if a == b and a != STAR:
            g.matched.update((first, second))
            g.scores[player.id] += 1
            # Correct matches keep the player's turn.
        elif a == STAR or b == STAR:
            star_index = first if a == STAR else second
            other_index = second if a == STAR else first
            g.matched.add(star_index)
            g.revealed.discard(other_index)
            g.scores[player.id] += 1
            g.star_cards[player.id] += 1
            g.turn = 1 - g.turn
        else:
            await asyncio.sleep(1.1)
            if g.finished:
                return
            g.revealed.discard(first); g.revealed.discard(second)
            g.turn = 1 - g.turn
        g.locked = False
        for player_obj in g.players: g.remember_visible(player_obj)
        if len(g.matched) == len(g.cards):
            g.finished = True
            p1, p2 = g.players
            if g.scores[p1.id] > g.scores[p2.id]: g.winner = p1
            elif g.scores[p2.id] > g.scores[p1.id]: g.winner = p2
            else: g.reason = "It's a tie!"
        if g.deadline and time.monotonic() >= g.deadline:
            g.finished = True
            p1, p2 = g.players
            if g.scores[p1.id] > g.scores[p2.id]: g.winner = p1
            elif g.scores[p2.id] > g.scores[p1.id]: g.winner = p2
            else: g.reason = "Time expired — it's a tie!"
        await self._edit()
        if g.finished:
            await self._finish()
        elif g.current.bot:
            self.ai_task = asyncio.create_task(self._bot_turn())

    async def _bot_turn(self):
        await asyncio.sleep(0.8)
        g = self.game
        if g.finished or g.locked or not g.current.bot: return
        picks = g.choose_bot_cards()
        if not picks: return
        first, second = picks
        if g.cards[first] == STAR:
            scorer = g.current
            g.revealed.add(first)
            g.matched.add(first)
            g.scores[scorer.id] += 1
            g.star_cards[scorer.id] += 1
            g.turns += 1
            g.turn = 1 - g.turn
            if len(g.matched) == len(g.cards):
                g.finished = True
                p1, p2 = g.players
                if g.scores[p1.id] > g.scores[p2.id]: g.winner = p1
                elif g.scores[p2.id] > g.scores[p1.id]: g.winner = p2
                else: g.reason = "It's a tie!"
            await self._edit()
            if g.finished: await self._finish()
            elif g.current.bot: self.ai_task = asyncio.create_task(self._bot_turn())
            return
        g.revealed.add(first); g.remember_visible(g.current)
        await self._edit()
        await asyncio.sleep(0.65)
        g.revealed.add(second); g.remember_visible(g.current)
        g.first_pick = first; g.turns += 1; g.locked = True
        await self._edit()
        await self._resolve_pair(first, second)

    async def _timer(self):
        try:
            while not self.game.finished:
                await asyncio.sleep(1)
                if self.game.deadline and time.monotonic() >= self.game.deadline:
                    g = self.game
                    g.finished = True
                    p1, p2 = g.players
                    if g.scores[p1.id] > g.scores[p2.id]: g.winner = p1
                    elif g.scores[p2.id] > g.scores[p1.id]: g.winner = p2
                    else: g.reason = "Time expired — it's a tie!"
                    g.revealed.clear(); g.first_pick = None; g.locked = False
                    await self._finish()
                    return
        except asyncio.CancelledError:
            pass

    async def _quit(self, interaction):
        if interaction.user.id not in {p.id for p in self.game.players}:
            return await interaction.response.send_message("You're not a player in this game.", ephemeral=True)
        self.game.finished = True
        self.game.reason = f"{interaction.user.display_name} left the match."
        self.game.winner = self.game.players[1] if interaction.user.id == self.game.players[0].id else self.game.players[0]
        await interaction.response.edit_message(embed=self.game.embed(), view=self)
        await self._finish()

    async def _finish(self):
        if self.finished_saved: return
        self.finished_saved = True
        g = self.game
        g.finished = True
        if self.timer_task and self.timer_task is not asyncio.current_task(): self.timer_task.cancel()
        if self.ai_task and self.ai_task is not asyncio.current_task(): self.ai_task.cancel()
        for p in g.players: active_games.pop(p.id, None)
        elapsed = max(0.1, g.elapsed)
        for player in g.players:
            if player.bot: continue
            result = "win" if g.winner and player.id == g.winner.id else "loss"
            try:
                await run_db(update_flipnfind_stats, self.supabase, self.guild_id, f"{player.id}_{g.difficulty}", result, elapsed, g.turns, g.star_cards[player.id])
            except Exception:
                logger.exception("Could not save Flip & Find stats for %s", player.id)
        await self._edit()
        self.stop()

    async def on_timeout(self):
        if not self.game.finished:
            self.game.finished = True
            self.game.reason = "The game timed out."
            await self._finish()


async def _start_game(interaction, opponent, difficulty, supabase):
    if interaction.user.id in active_games or (not opponent.bot and opponent.id in active_games):
        return await interaction.followup.send("One of the players is already in a game.", ephemeral=True)
    game = FlipGame(interaction.user, opponent, difficulty)
    view = FlipView(game, supabase, interaction.guild_id)
    msg = await interaction.channel.send(embed=game.embed(), view=view)
    view.message = msg
    if not interaction.user.bot: active_games[interaction.user.id] = game
    if not opponent.bot: active_games[opponent.id] = game
    if opponent.bot: view.ai_task = asyncio.create_task(view._bot_turn())
    await interaction.followup.send(f"Flip & Find started against {opponent.mention} — {difficulty.title()} mode.", ephemeral=True)


def setup(bot, supabase):
    @bot.tree.command(name="flipnfind", description="Play Flip & Find against a member or HexxaBot")
    @app_commands.describe(opponent="Optional member opponent. Leave empty to play HexxaBot.", difficulty="Choose a difficulty")
    @app_commands.choices(difficulty=[
        app_commands.Choice(name="Easy (4×4)", value="easy"),
        app_commands.Choice(name="Medium (4×4 · 90s)", value="medium"),
        app_commands.Choice(name="Hard (5×5)", value="hard"),
        app_commands.Choice(name="Extreme (5×5 · 120s)", value="extreme"),
    ])
    async def flipnfind(interaction: discord.Interaction, opponent: discord.Member = None, difficulty: app_commands.Choice[str] = None):
        target = opponent or bot.user
        if target is None: return await interaction.response.send_message("The bot is starting. Try again shortly.", ephemeral=True)
        if interaction.user.id == target.id: return await interaction.response.send_message("You can't challenge yourself.", ephemeral=True)
        if interaction.user.id in active_games or (not target.bot and target.id in active_games):
            return await interaction.response.send_message("One of the players is already in a game.", ephemeral=True)
        chosen = difficulty.value if difficulty else "easy"
        if target.bot:
            await interaction.response.defer(ephemeral=True)
            return await _start_game(interaction, target, chosen, supabase)
        invite = FlipInvite(target)
        embed = discord.Embed(title="🎴 Flip & Find challenge", description=f"{target.mention}, {interaction.user.mention} challenged you to Flip & Find ({chosen.title()}).\nAccept within {INVITE_TIMEOUT} seconds to play.", color=discord.Color.purple())
        await interaction.response.defer(ephemeral=True)
        try:
            invite.message = await target.send(embed=embed, view=invite)
            await interaction.followup.send(f"Invitation sent to {target.mention} by DM.", ephemeral=True)
        except discord.Forbidden:
            invite.message = await interaction.channel.send(embed=embed, view=invite)
            await interaction.followup.send("I couldn't DM them, so the invitation is in this channel.", ephemeral=True)
        try: await asyncio.wait_for(invite.event.wait(), timeout=INVITE_TIMEOUT)
        except asyncio.TimeoutError: invite.accepted = False
        if invite.accepted: await _start_game(interaction, target, chosen, supabase)
        else: await interaction.followup.send("The Flip & Find invitation expired or was declined.", ephemeral=True)

    @bot.tree.command(name="flipnfind-stats", description="Check Flip & Find stats")
    @app_commands.describe(member="Optional member to check")
    async def flipnfind_stats(interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        try:
            stats = {}
            for difficulty in DIFFICULTY_CONFIG:
                stats[difficulty] = await run_db(get_flipnfind_stats, supabase, interaction.guild_id, f"{target.id}_{difficulty}") or {}
            wins = sum(int(v.get("wins", 0) or 0) for v in stats.values())
            losses = sum(int(v.get("losses", 0) or 0) for v in stats.values())
            games = sum(int(v.get("total_games", 0) or 0) for v in stats.values())
            stars = sum(int(v.get("star_cards", 0) or 0) for v in stats.values())
            embed = discord.Embed(title=f"🎴 {target.display_name}'s Flip & Find stats", color=discord.Color.purple())
            embed.add_field(name="Overall", value=f"Games: **{games}**\nWins: **{wins}**\nLosses: **{losses}**\nStar cards: **{stars}**", inline=False)
            for difficulty, row in stats.items():
                embed.add_field(name=difficulty.title(), value=f"{row.get('wins',0)}W / {row.get('losses',0)}L · {row.get('total_games',0)} games", inline=True)
            await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception:
            logger.exception("Flip & Find stats lookup failed")
            await interaction.response.send_message("Could not load stats right now.", ephemeral=True)

    @bot.tree.command(name="flipnfind-lb", description="Show the server Flip & Find leaderboard")
    async def flipnfind_leaderboard(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            rows = await run_db(get_flipnfind_leaderboard, supabase, interaction.guild_id, 10)
            if not rows: return await interaction.followup.send("No one has played Flip & Find yet.")
            lines = []
            for n, row in enumerate(rows, 1):
                member = interaction.guild.get_member(int(row["user_id"]))
                name = member.display_name if member else f"User {str(row['user_id'])[-4:]}"
                lines.append(f"**#{n} {name}** — {row.get('wins',0)} wins · ⭐ {row.get('star_cards',0)}")
            await interaction.followup.send(embed=discord.Embed(title="🎴 Flip & Find leaderboard", description="\n".join(lines), color=discord.Color.gold()))
        except Exception:
            logger.exception("Flip & Find leaderboard failed")
            await interaction.followup.send("Could not load the leaderboard right now.")
