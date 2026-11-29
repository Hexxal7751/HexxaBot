"""Admin-only data cleanup with database work off the Discord event loop."""
import logging
import discord
from discord import app_commands
from utils.database import run_db

logger = logging.getLogger(__name__)


def _read_user_ids(supabase, table):
    response = supabase.table(table).select("user_id").execute()
    return response.data or []


def _delete_user_row(supabase, table, user_id):
    response = supabase.table(table).delete().eq("user_id", user_id).execute()
    return len(response.data or [])


def _is_admin(interaction: discord.Interaction) -> bool:
    return bool(interaction.user.guild_permissions.administrator)


class CleanupConfirmationModal(discord.ui.Modal):
    def __init__(self, supabase, guild_id: int, title: str = "Confirm Data Cleanup"):
        super().__init__(title=title)
        self.supabase = supabase
        self.guild_id = guild_id

    confirmation = discord.ui.TextInput(
        label="Type CONFIRM to proceed", placeholder="CONFIRM",
        required=True, max_length=7
    )

    async def on_submit(self, interaction: discord.Interaction):
        if self.confirmation.value.strip().upper() != "CONFIRM":
            return await interaction.response.send_message("❌ Confirmation failed. Cleanup cancelled.", ephemeral=True)

        await interaction.response.defer(ephemeral=True, thinking=True)
        tables = [
            f"rps_stats_{self.guild_id}",
            f"guess_number_stats_{self.guild_id}",
            f"tictactoe_stats_{self.guild_id}",
            f"battle_stats_{self.guild_id}",
            f"flipnfind_stats_{self.guild_id}",
            f"kidnapped_jack_stats_{self.guild_id}",
            f"roulette_stats_{self.guild_id}",
        ]
        deleted = 0
        try:
            guild = interaction.guild
            for table in tables:
                try:
                    rows = await run_db(_read_user_ids, self.supabase, table)
                except Exception:
                    logger.exception("Could not read cleanup table %s", table)
                    continue
                for row in rows:
                    user_id = row.get("user_id")
                    if not user_id:
                        continue
                    try:
                        await guild.fetch_member(int(str(user_id).split("_")[0]))
                    except discord.NotFound:
                        try:
                            deleted += await run_db(_delete_user_row, self.supabase, table, user_id)
                        except Exception:
                            logger.exception("Could not delete row %s from %s", user_id, table)
                    except discord.HTTPException:
                        # Fail closed: don't delete a row when Discord membership could not be verified.
                        logger.warning("Skipped deletion for %s in %s because membership lookup failed", user_id, table)
            await interaction.followup.send(
                f"✅ Cleanup completed. Removed **{deleted}** game-stat record(s) for users no longer in this server.",
                ephemeral=True
            )
        except Exception:
            logger.exception("Moderation cleanup failed")
            await interaction.followup.send("❌ Cleanup encountered an error. Check the bot logs.", ephemeral=True)


def setup(bot: discord.Client, supabase):
    @bot.tree.command(name="purge-data", description="Remove game stats for users who left this server (Admin only)")
    async def purge_data(interaction: discord.Interaction):
        if not interaction.guild or not _is_admin(interaction):
            return await interaction.response.send_message("❌ This command is for server administrators only.", ephemeral=True)
        await interaction.response.send_modal(CleanupConfirmationModal(supabase, interaction.guild.id))

    logger.info("HexxaBot V7 moderation command loaded")
