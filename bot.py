"""HexxaBot V7 entry point."""
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv
from supabase import Client, create_client

from utils.database import create_server_tables, run_db
from commands import basic, rps, guess_number, tictactoe, battle, flipnfind, kidnapped_jack, moderation, economy, roulette, job
from keep_alive import keep_alive

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
logger = logging.getLogger("hexxabot")

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
missing = [name for name, value in (("DISCORD_TOKEN", TOKEN), ("SUPABASE_URL", SUPABASE_URL), ("SUPABASE_KEY", SUPABASE_KEY)) if not value]
if missing:
    raise RuntimeError("Missing required environment variables: " + ", ".join(missing))

intents = discord.Intents.default()
intents.members = True
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)
bot.hexabot_version = "7.0.0"

logger.info("Initialising Supabase client")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


@bot.event
async def on_ready():
    logger.info("Connected as %s (HexxaBot V7)", bot.user)
    try:
        await bot.change_presence(activity=discord.Game(name="HexxaBot V7 • /help"))
    except Exception:
        logger.exception("Could not update bot presence")
    try:
        synced = await bot.tree.sync()
        logger.info("Synced %s application commands", len(synced))
    except Exception:
        logger.exception("Could not sync application commands")
    for guild in bot.guilds:
        try:
            # Supabase's Python client is synchronous. Never run it on the Discord loop.
            await run_db(create_server_tables, supabase, guild.id)
        except Exception:
            logger.exception("Could not ensure tables for guild %s", guild.id)


@bot.event
async def on_guild_join(guild):
    logger.info("Joined guild %s; ensuring V7 tables", guild.id)
    try:
        await run_db(create_server_tables, supabase, guild.id)
    except Exception:
        logger.exception("Could not create tables for new guild %s", guild.id)


@bot.event
async def on_guild_remove(guild):
    logger.info("Removed from guild %s", guild.id)


@bot.event
async def on_command_error(ctx, error):
    logger.error("Prefix command error: %s", error, exc_info=error)


basic.setup(bot)
rps.setup(bot, supabase)
guess_number.setup(bot, supabase)
tictactoe.setup(bot, supabase)
battle.setup(bot, supabase)
flipnfind.setup(bot, supabase)
kidnapped_jack.setup(bot, supabase)
moderation.setup(bot, supabase)
economy.setup(bot, supabase)
roulette.setup(bot, supabase)
job.setup(bot, supabase)

# Keep the website and live status page in the same deployment as the bot.
keep_alive(supabase=supabase, bot=bot)
logger.info("Starting HexxaBot V7.0.0")
bot.run(TOKEN, log_handler=None)
