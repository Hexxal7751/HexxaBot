"""Tic-Tac-Toe for HexxaBot V7: human invites and an unbeatable minimax bot."""
import asyncio
import logging
import discord
from discord import app_commands
from utils.database import get_tictactoe_stats, update_tictactoe_stats, get_tictactoe_leaderboard, run_db

logger = logging.getLogger(__name__)
active_games = {}
INVITE_TIMEOUT = 60
MOVE_TIMEOUT = 20
EMPTY, X, O = "⬜", "❌", "⭕"


class TicTacToeGame:
    def __init__(self, player1, player2, guild_id):
        self.players = [player1, player2]
        self.player1, self.player2 = self.players
        self.guild_id = int(guild_id)
        self.board = [EMPTY] * 9
        self.turn = 0
        self.winner = None
        self.draw = False
        self.quit_by = None
        self.started_at = discord.utils.utcnow()
        self.last_move_at = self.started_at
        self.moves = 0
        self.finished = False

    @property
    def current_player(self):
        return self.players[self.turn]

    def symbol(self, player):
        return X if player.id == self.player1.id else O

    def make_move(self, index):
        if self.finished or not 0 <= index < 9 or self.board[index] != EMPTY:
            return False
        player = self.current_player
        self.board[index] = self.symbol(player)
        self.moves += 1
        self.last_move_at = discord.utils.utcnow()
        if self._has_won(self.board, self.board[index]):
            self.winner = player
            self.finished = True
        elif EMPTY not in self.board:
            self.draw = self.finished = True
        else:
            self.turn = 1 - self.turn
        return True

    @staticmethod
    def _has_won(board, mark):
        lines = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))
        return any(all(board[i] == mark for i in line) for line in lines)

    def minimax_move(self):
        """Choose an optimal O move. Minimax guarantees the bot will not lose."""
        bot_mark, human_mark = O, X
        best_score, best_move = -100, None
        for i, cell in enumerate(self.board):
            if cell != EMPTY:
                continue
            self.board[i] = bot_mark
            score = self._minimax(self.board, False, bot_mark, human_mark, 0)
            self.board[i] = EMPTY
            if score > best_score:
                best_score, best_move = score, i
        return best_move

    @classmethod
    def _minimax(cls, board, maximizing, bot_mark, human_mark, depth):
        if cls._has_won(board, bot_mark): return 10 - depth
        if cls._has_won(board, human_mark): return depth - 10
        if EMPTY not in board: return 0
        if maximizing:
            best = -100
            for i, cell in enumerate(board):
                if cell == EMPTY:
                    board[i] = bot_mark
                    best = max(best, cls._minimax(board, False, bot_mark, human_mark, depth + 1))
                    board[i] = EMPTY
            return best
        best = 100
        for i, cell in enumerate(board):
            if cell == EMPTY:
                board[i] = human_mark
                best = min(best, cls._minimax(board, True, bot_mark, human_mark, depth + 1))
                board[i] = EMPTY
        return best

    def embed(self):
        board_text = "\n".join("　".join(self.board[r:r+3]) for r in (0,3,6))
        embed = discord.Embed(title="⭕ Tic Tac Toe", color=discord.Color.blurple())
        embed.description = f"```\n{board_text}\n```"
        embed.add_field(name="Players", value=f"❌ {self.player1.mention}\n⭕ {self.player2.mention}", inline=True)
        if self.winner:
            embed.add_field(name="Winner", value=f"🏆 {self.winner.mention}", inline=True)
        elif self.draw:
            embed.add_field(name="Result", value="🤝 It's a draw!", inline=True)
        else:
            embed.add_field(name="Turn", value=f"{self.symbol(self.current_player)} {self.current_player.mention}", inline=True)
        embed.set_footer(text=f"HexxaBot V7 • {self.moves} moves • {MOVE_TIMEOUT}s turn limit")
        return embed


class TicTacToeInvite(discord.ui.View):
    def __init__(self, host, opponent):
        super().__init__(timeout=INVITE_TIMEOUT)
        self.host, self.opponent = host, opponent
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
        for item in self.children: item.disabled = True
        await interaction.response.edit_message(content="Challenge accepted. Starting the match!", embed=None, view=self)
        self.event.set(); self.stop()

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger, emoji="✖️")
    async def decline(self, interaction, button):
        self.accepted = False
        for item in self.children: item.disabled = True
        await interaction.response.edit_message(content="Challenge declined.", embed=None, view=self)
        self.event.set(); self.stop()

    async def on_timeout(self):
        for item in self.children: item.disabled = True
        if self.message:
            try:
                await self.message.edit(content="This Tic Tac Toe invitation has expired.", embed=None, view=self)
            except (discord.NotFound, discord.HTTPException):
                pass
        self.stop()


class TicTacToeView(discord.ui.View):
    def __init__(self, game, supabase):
        super().__init__(timeout=900)
        self.game, self.supabase = game, supabase
        self.message = None
        self.ai_task = None
        self.timer_task = None
        self.stats_saved = False
        self._build()
        self.timer_task = asyncio.create_task(self._turn_timer())

    def _build(self):
        self.clear_items()
        for index in range(9):
            mark = self.game.board[index]
            button = discord.ui.Button(label=mark, style=discord.ButtonStyle.secondary if mark == EMPTY else (discord.ButtonStyle.primary if mark == X else discord.ButtonStyle.success), row=index // 3, custom_id=f"ttt7_{index}", disabled=mark != EMPTY or self.game.finished)
            async def callback(interaction, i=index):
                await self._move(interaction, i)
            button.callback = callback
            self.add_item(button)
        quit_button = discord.ui.Button(label="Quit", emoji="🚪", style=discord.ButtonStyle.danger, row=3, disabled=self.game.finished)
        quit_button.callback = self._quit
        self.add_item(quit_button)

    async def _edit(self):
        self._build()
        if self.message:
            try: await self.message.edit(embed=self.game.embed(), view=self)
            except (discord.NotFound, discord.HTTPException): pass

    async def _move(self, interaction, index):
        if self.game.finished:
            return await interaction.response.send_message("This match has ended.", ephemeral=True)
        if interaction.user.id != self.game.current_player.id:
            return await interaction.response.send_message("It's not your turn.", ephemeral=True)
        if not self.game.make_move(index):
            return await interaction.response.send_message("That square is unavailable.", ephemeral=True)

        # Rebuild the buttons from the updated board before editing the message.
        self._build()
        await interaction.response.edit_message(embed=self.game.embed(), view=self)
        if self.game.finished:
            await self._finish()
        elif self.game.current_player.bot:
            self.ai_task = asyncio.create_task(self._bot_turn())

    async def _bot_turn(self):
        await asyncio.sleep(0.85)
        if self.game.finished or not self.game.current_player.bot:
            return
        move = self.game.minimax_move()
        if move is not None:
            self.game.make_move(move)
            await self._edit()
        if self.game.finished:
            await self._finish()

    async def _turn_timer(self):
        try:
            while not self.game.finished:
                await asyncio.sleep(1)
                elapsed = (discord.utils.utcnow() - self.game.last_move_at).total_seconds()
                if elapsed >= MOVE_TIMEOUT:
                    self.game.winner = self.game.players[1 - self.game.turn]
                    self.game.finished = True
                    await self._edit()
                    await self._finish()
                    return
        except asyncio.CancelledError:
            pass

    async def _quit(self, interaction):
        if interaction.user.id not in {p.id for p in self.game.players}:
            return await interaction.response.send_message("You're not in this match.", ephemeral=True)
        self.game.quit_by = interaction.user
        self.game.winner = self.game.players[1] if interaction.user.id == self.game.players[0].id else self.game.players[0]
        self.game.finished = True
        await interaction.response.edit_message(embed=self.game.embed(), view=self)
        await self._finish()

    async def _finish(self):
        if self.stats_saved:
            return
        self.stats_saved = True
        self.game.finished = True
        if self.ai_task and self.ai_task is not asyncio.current_task(): self.ai_task.cancel()
        if self.timer_task and self.timer_task is not asyncio.current_task(): self.timer_task.cancel()
        for player in self.game.players:
            active_games.pop(player.id, None)
        for player in self.game.players:
            if player.bot: continue
            if self.game.draw:
                result = "draw"
            else:
                result = "win" if self.game.winner and player.id == self.game.winner.id else "loss"
            try:
                await run_db(update_tictactoe_stats, self.supabase, self.game.guild_id, str(player.id), result)
            except Exception:
                logger.exception("Could not save Tic Tac Toe stats for %s", player.id)
        await self._edit()
        self.stop()

    async def on_timeout(self):
        if not self.game.finished:
            self.game.winner = self.game.players[1 - self.game.turn]
            self.game.finished = True
            await self._finish()


async def _start_game(interaction, opponent, supabase):
    if interaction.user.id == opponent.id:
        return await interaction.followup.send("You can't play against yourself.", ephemeral=True)
    if interaction.user.id in active_games or (not opponent.bot and opponent.id in active_games):
        return await interaction.followup.send("One of the players is already in a game.", ephemeral=True)
    game = TicTacToeGame(interaction.user, opponent, interaction.guild_id)
    view = TicTacToeView(game, supabase)
    message = await interaction.channel.send(embed=game.embed(), view=view)
    view.message = message
    if not interaction.user.bot: active_games[interaction.user.id] = game
    if not opponent.bot: active_games[opponent.id] = game
    if opponent.bot:
        view.ai_task = asyncio.create_task(view._bot_turn())
    await interaction.followup.send(f"Match started: {interaction.user.mention} vs {opponent.mention}.", ephemeral=True)


def setup(bot, supabase):
    @bot.tree.command(name="tictactoe", description="Play Tic Tac Toe against a member or HexxaBot")
    @app_commands.describe(opponent="Optional: challenge a server member. Leave empty to play HexxaBot.")
    async def tictactoe(interaction: discord.Interaction, opponent: discord.Member = None):
        target = opponent or bot.user
        if target is None:
            return await interaction.response.send_message("The bot account is not ready yet. Try again shortly.", ephemeral=True)
        if interaction.user.id == target.id:
            return await interaction.response.send_message("You can't play against yourself.", ephemeral=True)
        if interaction.user.id in active_games or (not target.bot and target.id in active_games):
            return await interaction.response.send_message("One of the players is already in a match.", ephemeral=True)
        if target.bot:
            await interaction.response.defer(ephemeral=True)
            return await _start_game(interaction, target, supabase)
        invite = TicTacToeInvite(interaction.user, target)
        embed = discord.Embed(title="⭕ Tic Tac Toe challenge", description=f"{target.mention}, {interaction.user.mention} challenged you to Tic Tac Toe.\n\nAccept within {INVITE_TIMEOUT} seconds to start.", color=discord.Color.blurple())
        await interaction.response.defer(ephemeral=True)
        try:
            invite.message = await target.send(embed=embed, view=invite)
            await interaction.followup.send(f"Invitation sent to {target.mention} by DM.", ephemeral=True)
        except discord.Forbidden:
            msg = await interaction.channel.send(embed=embed, view=invite)
            invite.message = msg
            await interaction.followup.send("I couldn't DM them, so the invitation is in this channel.", ephemeral=True)
        try:
            await asyncio.wait_for(invite.event.wait(), timeout=INVITE_TIMEOUT)
        except asyncio.TimeoutError:
            invite.accepted = False
        if invite.accepted:
            await _start_game(interaction, target, supabase)
        else:
            await interaction.followup.send("The Tic Tac Toe invitation expired or was declined.", ephemeral=True)

    @bot.tree.command(name="tictactoe-stats", description="Check Tic Tac Toe stats")
    @app_commands.describe(member="Optional member to check")
    async def tictactoe_stats(interaction: discord.Interaction, member: discord.Member = None):
        target = member or interaction.user
        try:
            stats = await run_db(get_tictactoe_stats, supabase, interaction.guild_id, str(target.id)) or {}
            wins, losses, draws = (int(stats.get(k, 0) or 0) for k in ("wins", "losses", "draws"))
            total = int(stats.get("total_games", 0) or 0)
            embed = discord.Embed(title=f"⭕ {target.display_name}'s Tic Tac Toe stats", color=discord.Color.blurple())
            embed.add_field(name="Games", value=str(total), inline=True)
            embed.add_field(name="Wins", value=str(wins), inline=True)
            embed.add_field(name="Losses / draws", value=f"{losses} / {draws}", inline=True)
            embed.add_field(name="Win rate", value=f"{(wins / total * 100) if total else 0:.1f}%", inline=True)
            await interaction.response.send_message(embed=embed, ephemeral=True)
        except Exception:
            logger.exception("Tic Tac Toe stats lookup failed")
            await interaction.response.send_message("Could not retrieve stats right now.", ephemeral=True)

    @bot.tree.command(name="tictactoe-lb", description="Show the server Tic Tac Toe leaderboard")
    async def tictactoe_leaderboard(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            rows = await run_db(get_tictactoe_leaderboard, supabase, interaction.guild_id, 10)
            if not rows:
                return await interaction.followup.send("No Tic Tac Toe games have been recorded yet.")
            lines = []
            for idx, row in enumerate(rows, 1):
                member = interaction.guild.get_member(int(row["user_id"]))
                name = member.display_name if member else f"User {str(row['user_id'])[-4:]}"
                lines.append(f"**#{idx} {name}** — {row.get('wins', 0)} wins · {row.get('total_games', 0)} games")
            embed = discord.Embed(title="⭕ Tic Tac Toe leaderboard", description="\n".join(lines), color=discord.Color.gold())
            await interaction.followup.send(embed=embed)
        except Exception:
            logger.exception("Tic Tac Toe leaderboard failed")
            await interaction.followup.send("Could not load the leaderboard right now.")
