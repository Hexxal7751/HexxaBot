from supabase import create_client
import asyncio
import functools
import json
import logging

logger = logging.getLogger(__name__)


async def run_db(function, *args, **kwargs):
    """Run a synchronous Supabase helper away from Discord's event loop."""
    loop = asyncio.get_running_loop()
    call = functools.partial(function, *args, **kwargs)
    return await loop.run_in_executor(None, call)


def _apply_stat_delta(supabase, guild_id, game, user_id, increments=None, minima=None, maxima=None, sets=None):
    """Apply stat changes through one row-locked PostgreSQL RPC transaction."""
    if not guild_id:
        raise ValueError("guild_id is required for server statistics")
    table_name = f"{game}_stats_{int(guild_id)}"
    params = {
        "p_table_name": table_name,
        "p_user_id": str(user_id),
        "p_increments": increments or {},
        "p_minima": minima or {},
        "p_maxima": maxima or {},
        "p_sets": sets or {},
    }
    supabase.rpc("hexabot_apply_stat_delta", params).execute()
    return True

def create_server_tables(supabase, guild_id):
    """Create all necessary tables for a guild by calling the Supabase function."""
    try:
        logger.info(f"Attempting to create tables for guild {guild_id} via RPC...")
        # Try the RPC call first
        supabase.rpc("create_guild_tables", {"guild_id": str(guild_id)}).execute()
        logger.info(f"Successfully called create_guild_tables RPC for guild {guild_id}. Tables should be up-to-date.")
    except Exception as e:
        logger.warning(f"RPC call failed for guild {guild_id}: {str(e)}")
        logger.info("This is normal if the SQL function hasn't been created yet.")
        logger.info("Tables will be created automatically when games are played.")
        
        # Don't treat this as a critical error - the bot can still function
        # Tables will be created when needed by individual game functions
        
# Individual table creation functions are now just fallbacks and for reference
def create_rps_table(supabase, guild_id):
    """Create the RPS stats table for a guild if it doesn't exist."""
    table_name = f"rps_stats_{guild_id}"
    
    try:
        # Check if table exists
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist: {str(e)}")
        # We don't try to create directly - this is now handled by the create_guild_tables function

def create_guess_number_table(supabase, guild_id):
    """Create the Guess Number stats table for a guild if it doesn't exist."""
    table_name = f"guess_number_stats_{guild_id}"
    
    try:
        # Check if table exists
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist: {str(e)}")
        # We don't try to create directly - this is now handled by the create_guild_tables function

def create_tictactoe_table(supabase, guild_id):
    """Create the Tic Tac Toe stats table for a guild if it doesn't exist."""
    table_name = f"tictactoe_stats_{guild_id}"
    
    try:
        # Check if table exists
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist: {str(e)}")
        # We don't try to create directly - this is now handled by the create_guild_tables function

def get_tictactoe_stats(supabase, guild_id, user_id):
    """Get Tic Tac Toe stats for a user."""
    table_name = f"tictactoe_stats_{guild_id}"
    
    try:
        response = supabase.table(table_name).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting Tic Tac Toe stats: {str(e)}")
        return None

def update_tictactoe_stats(supabase, guild_id, user_id, result):
    """Atomically update Tic-Tac-Toe counters."""
    if result not in {"win", "loss", "draw"}:
        raise ValueError(f"Unsupported Tic-Tac-Toe result: {result}")
    increments = {"total_games": 1, {"win": "wins", "loss": "losses", "draw": "draws"}[result]: 1}
    return _apply_stat_delta(supabase, guild_id, "tictactoe", user_id, increments=increments)

def get_tictactoe_leaderboard(supabase, guild_id, limit=10):
    """Get Tic Tac Toe leaderboard for a guild."""
    table_name = f"tictactoe_stats_{guild_id}"
    
    try:
        response = supabase.table(table_name).select("*").order("wins", desc=True).limit(limit).execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting Tic Tac Toe leaderboard: {str(e)}")
        return []

# ✅ RPS Functions
def get_rps_stats(supabase, guild_id, user_id):
    """Fetch user stats for Rock Paper Scissors."""
    if not guild_id:
        logger.error("No guild_id provided for get_rps_stats")
        return None

    table = f"rps_stats_{guild_id}"
    try:
        response = supabase.table(table).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting RPS stats for user {user_id} in guild {guild_id}: {str(e)}")
        return None

def update_rps_stats(supabase, guild_id, user_id, result):
    """Atomically update Rock-Paper-Scissors counters."""
    if result not in {"win", "loss", "tie"}:
        raise ValueError(f"Unsupported RPS result: {result}")
    field = {"win": "wins", "loss": "losses", "tie": "ties"}[result]
    return _apply_stat_delta(
        supabase, guild_id, "rps", user_id,
        increments={"total_games": 1, field: 1}
    )

def get_rps_leaderboard(supabase, guild_id, limit=10):
    """Get the RPS leaderboard for a guild."""
    if not guild_id:
        logger.error("No guild_id provided for get_rps_leaderboard")
        return []

    table = f"rps_stats_{guild_id}"
    try:
        # Use the table API directly instead of raw SQL
        logger.info(f"Fetching RPS leaderboard for guild {guild_id}")
        response = supabase.table(table).select("*").gte("total_games", 1).execute()
        
        if not response.data:
            logger.info(f"No RPS data found for guild {guild_id}")
            return []
            
        # Sort the data in Python
        players = response.data
        
        # Calculate win percentage for sorting
        for player in players:
            total = player.get("total_games", 0)
            if total > 0:
                player["win_percentage"] = (player.get("wins", 0) / total) * 100
            else:
                player["win_percentage"] = 0
        
        # Sort by win percentage then by wins
        players.sort(key=lambda x: (x.get("win_percentage", 0), x.get("wins", 0)), reverse=True)
        
        logger.info(f"Found {len(players)} players for RPS leaderboard in guild {guild_id}")
        return players[:limit]
    except Exception as e:
        logger.error(f"Error getting RPS leaderboard for guild {guild_id}: {str(e)}")
        return []


# ✅ Guess Number Functions
def get_guess_stats(supabase, guild_id, user_id):
    """Fetch user stats for the Guess Number game."""
    if not guild_id:
        logger.error("No guild_id provided for get_guess_stats")
        return None

    table = f"guess_number_stats_{guild_id}"
    try:
        response = supabase.table(table).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting guess stats for user {user_id} in guild {guild_id}: {str(e)}")
        return None

def update_guess_stats(supabase, guild_id, user_id, result, guesses, guess_gaps):
    """Atomically increment Guess Number counters and replace latest attempt data."""
    if result not in {"correct", "incorrect"}:
        raise ValueError(f"Unsupported Guess Number result: {result}")
    field = "correct_guesses" if result == "correct" else "incorrect_guesses"
    return _apply_stat_delta(
        supabase, guild_id, "guess_number", user_id,
        increments={"total_games": 1, field: 1},
        sets={"guesses": guesses, "guess_gaps": guess_gaps}
    )

def get_guess_number_leaderboard(supabase, guild_id, limit=10):
    """Get the Guess Number leaderboard for a guild."""
    if not guild_id:
        logger.error("No guild_id provided for get_guess_number_leaderboard")
        return []

    table = f"guess_number_stats_{guild_id}"
    try:
        # Use the table API directly instead of raw SQL
        logger.info(f"Fetching Guess Number leaderboard for guild {guild_id}")
        response = supabase.table(table).select("*").gte("total_games", 1).execute()
        
        if not response.data:
            logger.info(f"No Guess Number data found for guild {guild_id}")
            return []
            
        # Sort the data in Python
        players = response.data
        
        # Calculate success rate for sorting
        for player in players:
            total = player.get("total_games", 0)
            if total > 0:
                player["success_rate"] = (player.get("correct_guesses", 0) / total) * 100
            else:
                player["success_rate"] = 0
        
        # Sort by success rate then by correct guesses
        players.sort(key=lambda x: (x.get("success_rate", 0), x.get("correct_guesses", 0)), reverse=True)
        
        logger.info(f"Found {len(players)} players for Guess Number leaderboard in guild {guild_id}")
        return players[:limit]
    except Exception as e:
        logger.error(f"Error getting Guess Number leaderboard for guild {guild_id}: {str(e)}")
        return []

# ✅ Cleanup Functions

def _read_table_user_ids(supabase, table_name):
    response = supabase.table(table_name).select("user_id").execute()
    return response.data or []


def _delete_table_user(supabase, table_name, user_id):
    response = supabase.table(table_name).delete().eq("user_id", user_id).execute()
    return len(response.data or [])


async def get_all_users_data(supabase, guild_id):
    """Fetch all user IDs from the legacy cleanup tables without blocking Discord."""
    if not guild_id:
        logger.error("No guild_id provided for get_all_users_data")
        return []
    users = set()
    for table in (f"rps_stats_{guild_id}", f"guess_number_stats_{guild_id}"):
        try:
            rows = await run_db(_read_table_user_ids, supabase, table)
            users.update(row.get("user_id") for row in rows if row.get("user_id"))
        except Exception:
            logger.exception("Could not read cleanup table %s", table)
    return list(users)


async def clean_missing_users_data(supabase, guild, member_ids):
    """Remove legacy RPS/Guess Number records for IDs not in the supplied guild list."""
    if not guild or not guild.id:
        logger.error("No guild provided for clean_missing_users_data")
        return 0, 0
    guild_id = str(guild.id)
    users = await get_all_users_data(supabase, guild_id)
    remove_ids = [uid for uid in users if uid not in member_ids]
    deleted = [0, 0]
    for index, table in enumerate((f"rps_stats_{guild_id}", f"guess_number_stats_{guild_id}")):
        for user_id in remove_ids:
            try:
                deleted[index] += await run_db(_delete_table_user, supabase, table, user_id)
            except Exception:
                logger.exception("Could not delete %s from %s", user_id, table)
    return tuple(deleted)

# ✅ Battle Game Functions

def create_battle_table(supabase, guild_id):
    """Create the Battle stats table for a guild if it doesn't exist."""
    table_name = f"battle_stats_{guild_id}"
    try:
        # Check if table exists
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist: {str(e)}")
        # We don't try to create directly - this is now handled by the create_guild_tables function

def get_battle_stats(supabase, guild_id, user_id):
    """Get Battle stats for a user."""
    table_name = f"battle_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting Battle stats: {str(e)}")
        return None

def update_battle_stats(supabase, guild_id, user_id, result):
    """Atomically update Battle counters."""
    if result not in {"win", "loss"}:
        raise ValueError(f"Unsupported Battle result: {result}")
    field = "wins" if result == "win" else "losses"
    return _apply_stat_delta(
        supabase, guild_id, "battle", user_id,
        increments={"total_games": 1, field: 1}
    )

def get_battle_leaderboard(supabase, guild_id, limit=10):
    """Get Battle leaderboard for a guild."""
    table_name = f"battle_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").order("wins", desc=True).limit(limit).execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting Battle leaderboard: {str(e)}")
        return []

# ✅ Flip & Find Functions

def create_flipnfind_table(supabase, guild_id):
    """Create the Flip & Find stats table for a guild if it doesn't exist."""
    table_name = f"flipnfind_stats_{guild_id}"
    try:
        # Check if table exists
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist: {str(e)}")
        # We don't try to create directly - this is now handled by the create_guild_tables function

def get_flipnfind_stats(supabase, guild_id, user_id):
    """Get Flip & Find stats for a user (now per-difficulty, user_id should be f'{user_id}_{difficulty}')."""
    table_name = f"flipnfind_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting Flip & Find stats: {str(e)}")
        return None

def update_flipnfind_stats(supabase, guild_id, user_id, result, game_time=None, turns=None, star_cards=None):
    """Atomically update Flip & Find counters and best-result values."""
    if result not in {"win", "loss"}:
        raise ValueError(f"Unsupported Flip & Find result: {result}")
    increments = {
        "total_games": 1,
        "total_turns": int(turns or 0),
        "total_time": float(game_time or 0),
        ("wins" if result == "win" else "losses"): 1,
    }
    if star_cards is not None:
        increments["star_cards"] = int(star_cards)
    minima = {}
    if game_time and game_time > 0:
        minima["best_time"] = float(game_time)
    if turns and turns > 0:
        minima["best_turns"] = int(turns)
    return _apply_stat_delta(
        supabase, guild_id, "flipnfind", user_id,
        increments=increments, minima=minima
    )

def get_flipnfind_leaderboard(supabase, guild_id, limit=10):
    """Get Flip & Find leaderboard for a guild (sum stats across all difficulties for each user)."""
    table_name = f"flipnfind_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").execute()
        if not response.data:
            return []
        from collections import defaultdict
        agg = defaultdict(lambda: {"wins": 0, "losses": 0, "total_games": 0, "star_cards": 0, "user_id": None})
        for row in response.data:
            base_id = row["user_id"].split("_")[0]
            agg[base_id]["user_id"] = base_id
            agg[base_id]["wins"] += row.get("wins", 0)
            agg[base_id]["losses"] += row.get("losses", 0)
            agg[base_id]["total_games"] += row.get("total_games", 0)
            agg[base_id]["star_cards"] += row.get("star_cards", 0)
        leaderboard = sorted(agg.values(), key=lambda x: (x["wins"], x["star_cards"]), reverse=True)
        return leaderboard[:limit]
    except Exception as e:
        logger.error(f"Error getting Flip & Find leaderboard: {str(e)}")
        return []

# ✅ The Kidnapped Jack Functions

def create_kidnapped_jack_table(supabase, guild_id):
    """Create the Kidnapped Jack stats table for a guild if it doesn't exist."""
    table_name = f"kidnapped_jack_stats_{guild_id}"
    try:
        # Check if table exists by trying to query it
        response = supabase.table(table_name).select("*").limit(1).execute()
        logger.info(f"Table {table_name} already exists")
    except Exception as e:
        logger.error(f"Table {table_name} doesn't exist or is inaccessible: {str(e)}")
        logger.error("This table should be created by the create_guild_tables SQL function.")
        logger.error("Please run the create_guild_tables function in your Supabase SQL editor.")
        # Don't raise the exception - let the game continue without stats
        return False
    return True

def get_kidnapped_jack_stats(supabase, guild_id, user_id):
    """Get Kidnapped Jack stats for a user."""
    table_name = f"kidnapped_jack_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting Kidnapped Jack stats: {str(e)}")
        return None

def update_kidnapped_jack_stats(supabase, guild_id, user_id, result, game_time=None, win_place=0):
    """Atomically update Kidnapped Jack placement and duration statistics."""
    if result not in {"escape", "kidnapper"}:
        raise ValueError(f"Unsupported Kidnapped Jack result: {result}")
    increments = {
        "games_played": 1,
        "total_time": float(game_time or 0),
        ("escapes" if result == "escape" else "kidnapper_count"): 1,
    }
    minima = {}
    if game_time and game_time > 0:
        minima["best_time"] = float(game_time)
    if win_place and win_place > 0:
        increments["total_wins"] = 1 if win_place == 1 else 0
        increments["total_placements"] = 1
        increments["placement_sum"] = int(win_place)
        minima["best_placement"] = int(win_place)
    return _apply_stat_delta(
        supabase, guild_id, "kidnapped_jack", user_id,
        increments=increments, minima=minima
    )

def get_kidnapped_jack_leaderboard(supabase, guild_id, limit=10):
    """Get Kidnapped Jack leaderboard for a guild."""
    table_name = f"kidnapped_jack_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").order("escapes", desc=True).limit(limit).execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting Kidnapped Jack leaderboard: {str(e)}")
        return []

# ✅ Economy Functions (Bot-wide, not guild-specific)

def get_user_balance(supabase, user_id):
    """Get user's HXC balance."""
    try:
        response = supabase.table("economy").select("*").eq("user_id", user_id).execute()
        if response.data:
            return response.data[0]
        else:
            # Create new user with starting balance of 1000 HXC
            new_user = {
                "user_id": user_id,
                "balance": 1000,
                "total_earned": 1000,
                "total_spent": 0
            }
            try:
                supabase.table("economy").insert(new_user).execute()
                return new_user
            except Exception:
                # Another concurrent request may have created the row first.
                retry = supabase.table("economy").select("*").eq("user_id", user_id).execute()
                if retry.data:
                    return retry.data[0]
                raise
    except Exception as e:
        logger.error(f"Error getting user balance for {user_id}: {str(e)}")
        return None

def update_user_balance(supabase, user_id, amount, operation="add"):
    """Atomically adjust HXC balance and lifetime earned/spent totals."""
    try:
        amount = int(amount)
        if amount < 0:
            raise ValueError("amount must be non-negative; use operation to choose direction")
        if operation == "add":
            delta = amount
        elif operation == "subtract":
            delta = -amount
        else:
            return False
        response = supabase.rpc(
            "hexabot_adjust_balance",
            {"p_user_id": str(user_id), "p_delta": delta}
        ).execute()
        return response.data is not False
    except Exception as e:
        logger.error(f"Atomic balance update failed for {user_id}: {str(e)}")
        raise

def get_economy_leaderboard(supabase, limit=10):
    """Get economy leaderboard (richest users)."""
    try:
        response = supabase.table("economy").select("*").order("balance", desc=True).limit(limit).execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting economy leaderboard: {str(e)}")
        return []

# ✅ Roulette Functions (Guild-specific)

def get_roulette_stats(supabase, guild_id, user_id):
    """Get roulette stats for a user in a guild."""
    table_name = f"roulette_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting roulette stats: {str(e)}")
        return None

def update_roulette_stats(supabase, guild_id, user_id, result, bet_amount, winnings):
    """Atomically update roulette totals and biggest-result values."""
    bet_amount = int(bet_amount)
    winnings = int(winnings or 0)
    if result not in {"win", "loss"}:
        raise ValueError(f"Unsupported roulette result: {result}")
    increments = {"games_played": 1, "total_bet": bet_amount}
    maxima = {}
    if result == "win":
        increments.update({"games_won": 1, "total_won": winnings})
        maxima["biggest_win"] = winnings
    else:
        increments.update({"games_lost": 1, "total_lost": bet_amount})
        maxima["biggest_loss"] = bet_amount
    return _apply_stat_delta(supabase, guild_id, "roulette", user_id,
                             increments=increments, maxima=maxima)

def get_roulette_leaderboard(supabase, guild_id, limit=10):
    """Get roulette leaderboard for a guild."""
    table_name = f"roulette_stats_{guild_id}"
    try:
        response = supabase.table(table_name).select("*").order("total_won", desc=True).limit(limit).execute()
        return response.data
    except Exception as e:
        logger.error(f"Error getting roulette leaderboard: {str(e)}")
        return []

# ✅ Social Rewards Functions (Daily/Monthly/Yearly)

# Update get_social_data to be user-specific only
def get_social_data(supabase, user_id):
    """Get social rewards data for a user (global)."""
    try:
        response = supabase.table("social").select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting social data for {user_id}: {str(e)}")
        return None

# Update create_social_entry to be user-specific only
def create_social_entry(supabase, user_id):
    """Create a new social entry for a user (global)."""
    try:
        new_entry = {
            "user_id": user_id,
            "daily_streak": 0,
            "monthly_streak": 0,
            "yearly_streak": 0,
            "total_daily_claimed": 0,
            "total_monthly_claimed": 0,
            "total_yearly_claimed": 0
        }
        supabase.table("social").insert(new_entry).execute()
        return new_entry
    except Exception as e:
        logger.error(f"Error creating social entry for {user_id}: {str(e)}")
        return None

# Update can_claim_reward to be user-specific only
def can_claim_reward(supabase, user_id, reward_type):
    """Check if user can claim a reward (daily/monthly/yearly)."""
    try:
        from datetime import datetime, timezone, timedelta
        
        social_data = get_social_data(supabase, user_id)
        if not social_data:
            return True, None, 0
        
        now = datetime.now(timezone.utc)
        last_claim_field = f"last_{reward_type}"
        streak_field = f"{reward_type}_streak"
        
        last_claim = social_data.get(last_claim_field)
        current_streak = social_data.get(streak_field, 0)
        
        if not last_claim:
            return True, None, current_streak
        
        if isinstance(last_claim, str):
            last_claim = datetime.fromisoformat(last_claim.replace('Z', '+00:00'))
        
        # Calculate time differences based on reward type
        if reward_type == "daily":
            time_diff = timedelta(days=1)
            next_claim = last_claim + time_diff
        elif reward_type == "monthly":
            time_diff = timedelta(days=30)
            next_claim = last_claim + time_diff
        elif reward_type == "yearly":
            time_diff = timedelta(days=365)
            next_claim = last_claim + time_diff
        else:
            return False, "Invalid reward type", current_streak
        
        if now >= next_claim:
            return True, None, current_streak
        else:
            time_left = next_claim - now
            hours, remainder = divmod(int(time_left.total_seconds()), 3600)
            minutes, _ = divmod(remainder, 60)
            
            if hours > 0:
                time_left_str = f"{hours}h {minutes}m"
            else:
                time_left_str = f"{minutes}m"
                
            return False, time_left_str, current_streak
            
    except Exception as e:
        logger.error(f"Error checking {reward_type} claim for {user_id}: {str(e)}")
        return False, "Error occurred", 0

# Update claim_reward to be user-specific only
def claim_reward(supabase, user_id, reward_type):
    """Claim a reward atomically; the database locks the user's reward row."""
    if reward_type not in {"daily", "monthly", "yearly"}:
        return False, 0, 0
    try:
        response = supabase.rpc(
            "hexabot_claim_reward",
            {"p_user_id": str(user_id), "p_reward_type": reward_type}
        ).execute()
        data = response.data
        if isinstance(data, list):
            data = data[0] if data else {}
        if not isinstance(data, dict):
            return False, 0, 0
        return bool(data.get("success")), int(data.get("reward", 0)), int(data.get("streak", 0))
    except Exception as e:
        logger.error(f"Atomic {reward_type} reward claim failed for {user_id}: {str(e)}")
        raise

def get_job_data(supabase, user_id):
    """Get job data for a user."""
    try:
        response = supabase.table("jobs").select("*").eq("user_id", user_id).execute()
        return response.data[0] if response.data else None
    except Exception as e:
        logger.error(f"Error getting job data for {user_id}: {str(e)}")
        return None

def create_job_data(supabase, user_id):
    """Create initial job data for a new user."""
    try:
        new_data = {
            "user_id": user_id,
            "current_job": None,
            "experience": 0,
            "last_work": None,
            "work_count": 0,
            "grace_period_start": None,
            "total_earned": 0
        }
        supabase.table("jobs").insert(new_data).execute()
        return new_data
    except Exception as e:
        # A concurrent /job or /work may have created this user's row first.
        try:
            existing = get_job_data(supabase, user_id)
            if existing:
                return existing
        except Exception:
            pass
        logger.error(f"Error creating job data for {user_id}: {str(e)}")
        return None

def update_job_data(supabase, user_id, updates):
    """Update job data for a user."""
    try:
        from datetime import datetime, timezone
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        supabase.table("jobs").update(updates).eq("user_id", user_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error updating job data for {user_id}: {str(e)}")
        return False

def assign_job(supabase, user_id, job_name):
    """Assign a job to a user."""
    try:
        from datetime import datetime, timezone
        updates = {
            "current_job": job_name,
            "work_count": 0,
            "grace_period_start": None,
            "last_work": datetime.now(timezone.utc).isoformat()
        }
        return update_job_data(supabase, user_id, updates)
    except Exception as e:
        logger.error(f"Error assigning job to {user_id}: {str(e)}")
        return False

def quit_job(supabase, user_id):
    """Remove a user's current job."""
    try:
        updates = {
            "current_job": None,
            "work_count": 0,
            "grace_period_start": None
        }
        return update_job_data(supabase, user_id, updates)
    except Exception as e:
        logger.error(f"Error quitting job for {user_id}: {str(e)}")
        return False

def add_work_experience(supabase, user_id, exp_amount, earnings):
    """Atomically increment work experience, count, and lifetime earnings."""
    try:
        response = supabase.rpc(
            "hexabot_add_work_progress",
            {
                "p_user_id": str(user_id),
                "p_experience": int(exp_amount),
                "p_earnings": int(earnings),
            }
        ).execute()
        return response.data is not False
    except Exception as e:
        logger.error(f"Atomic work progress update failed for {user_id}: {str(e)}")
        raise

def start_grace_period(supabase, user_id):
    """Start grace period for a user who hasn't worked enough."""
    try:
        from datetime import datetime, timezone
        updates = {
            "grace_period_start": datetime.now(timezone.utc).isoformat()
        }
        return update_job_data(supabase, user_id, updates)
    except Exception as e:
        logger.error(f"Error starting grace period for {user_id}: {str(e)}")
        return False

def fire_user(supabase, user_id, exp_penalty):
    """Fire a user without losing experience updates from concurrent work."""
    try:
        response = supabase.rpc(
            "hexabot_fire_user",
            {"p_user_id": str(user_id), "p_exp_penalty": int(exp_penalty)}
        ).execute()
        return response.data is not False
    except Exception as e:
        logger.error(f"Atomic job termination failed for {user_id}: {str(e)}")
        raise

