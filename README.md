# HexxaBot V7 🎮

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![Discord.py](https://img.shields.io/badge/Discord.py-2.5-green.svg)](https://discordpy.readthedocs.io/)
[![Supabase](https://img.shields.io/badge/Database-Supabase-orange.svg)](https://supabase.com/)
[![Version](https://img.shields.io/badge/Version-7.0.0-purple.svg)](https://github.com/Hexxal7751/HexxaBot/releases)
[![Status](https://img.shields.io/badge/Status-Live-brightgreen.svg)](https://hexxabot.onrender.com/uptime)

HexxaBot is a Discord community bot with mini-games, bot opponents, multiplayer lobbies, leaderboards, careers and a virtual HXC economy. V7 also consolidates the project website and operational status page into the same Flask application as the bot.

**Website:** https://hexxabot.onrender.com/  
**Live status:** https://hexxabot.onrender.com/uptime  
**Repository:** https://github.com/Hexxal7751/HexxaBot

## V7 highlights

- **Bot opponents:** Tic Tac Toe includes an optimal minimax opponent. Flip & Find uses remembered card positions and can play all four difficulties. Battle already supports bot players. RPS is played against the bot and Guess Number is a solo game against the generated number.
- **Targeted multiplayer invitations:** The Kidnapped Jack host can select specific server members. Human invitees receive Accept/Decline invitations; Discord bots selected by the host are added directly to the lobby and take automated turns.
- **Non-blocking Supabase access:** Discord handlers run synchronous Supabase operations in the executor via `run_db`, keeping blocking HTTP/database work off the event loop.
- **Atomic updates:** V7 SQL RPCs increment balances, game counters, reward streaks and work progress inside PostgreSQL transactions instead of using vulnerable read-modify-write sequences.
- **One responsive website:** Home, privacy, terms and uptime pages are served by the bot deployment. The old `/guide` URL redirects to the game section.

## Games

| Game | Command | Modes |
|---|---|---|
| Tic Tac Toe | `/tictactoe` | Human challenge or HexxaBot; minimax AI |
| Flip & Find | `/flipnfind` | Human challenge or HexxaBot; Easy, Medium, Hard, Extreme |
| The Kidnapped Jack | `/kidnapped-jack` | 2–10 players; selected human invites and direct bot seats |
| Battle | `/battle` | 1v1, with bot opponent support and multiple modes |
| Rock Paper Scissors | `/rps` | Quick game against HexxaBot |
| Guess Number | `/guess-num` | Solo number puzzle, 1–100 |

Stats and leaderboards are available for the supported games with their corresponding `-stats` and `-lb` slash commands.

## Other systems

- Careers and interviews: `/job`
- Work challenges and experience: `/work`
- HXC balance and rewards: `/balance`, `/daily`, `/monthly`, `/yearly`
- Utilities: `/ping`, `/serverinfo`, `/userinfo`, `/math`, `/diceroll`, `/coinflip`
- Admin cleanup: `/purge-data`

Use `/help` in Discord to open the V7 game guide on the project website.

## Project layout

```text
HexxaBot/
├── bot.py
├── keep_alive.py
├── commands/
│   ├── basic.py
│   ├── battle.py
│   ├── economy.py
│   ├── flipnfind.py
│   ├── guess_number.py
│   ├── job.py
│   ├── kidnapped_jack.py
│   ├── moderation.py
│   ├── roulette.py
│   ├── rps.py
│   └── tictactoe.py
├── utils/
│   └── database.py
├── sql/
│   ├── initial.sql
│   └── v7_upgrade.sql
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── privacy.html
│   ├── terms.html
│   └── uptime.html
├── static/
│   ├── css/site.css
│   └── js/
│       ├── site.js
│       └── status.js
└── requirements.txt
```

## Installation

Requirements: Python 3.9 or later, a Discord application/bot, and a Supabase project.

1. Clone the repository and install dependencies:

   ```bash
   git clone https://github.com/Hexxal7751/HexxaBot.git
   cd HexxaBot
   pip install -r requirements.txt
   ```

2. Configure environment variables in your host's secret/environment settings (or a local `.env` file):

   ```env
   DISCORD_TOKEN=your_discord_bot_token
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_KEY=your_supabase_service_role_key
   ```

3. In Supabase SQL Editor:
   - For a **new** database, run `sql/initial.sql` first to create the tables and `create_guild_tables` function.
   - For an **existing installation**, keep its current tables; do not rerun the initial schema just for this upgrade.
   - For **both new and existing databases**, run **`sql/v7_upgrade.sql`** once. It installs the atomic V7 database functions used by the Python helpers. Do not drop or recreate existing stats tables.

4. Start the combined bot and website process:

   ```bash
   python bot.py
   ```

The app reads the hosting platform's `PORT` environment variable (default `8080`). On Render, deploy this as a web service with start command `python bot.py`; the website and bot run in the same process. Set `DISCORD_TOKEN`, `SUPABASE_URL`, and `SUPABASE_KEY` as secret environment variables. The V7 website endpoints are `/`, `/privacy`, `/terms`, `/uptime`, `/api/status`, `/health` and `/ping`.

## Discord configuration

Enable the Server Members Intent and Message Content Intent in the Discord Developer Portal if required by your installed command set. Invite the bot with the `bot` and `applications.commands` scopes and the permissions needed to send messages, embed links and use application commands. Avoid granting Administrator unless you have a separate reason to do so.

## Database and concurrency notes

The Supabase service-role key must remain server-side. The website does not connect to Supabase and never receives this key.

V7 uses these PostgreSQL RPCs from `sql/v7_upgrade.sql`:

- `hexabot_apply_stat_delta` — atomic stat increments, minima/maxima and JSON history replacement.
- `hexabot_adjust_balance` — atomic HXC balance, earned and spent totals.
- `hexabot_claim_reward` — row-locked reward claims and streak increments.
- `hexabot_add_work_progress` — atomic career experience and work totals.
- `hexabot_fire_user` — atomic job termination and experience reduction.

Run the SQL upgrade before starting the V7 bot. The bot cannot use the new atomic helpers until those functions exist. Back up the database before applying schema or function changes.

## Website routes

- `/` — responsive homepage and game guide
- `/privacy` — Privacy Policy
- `/terms` — Terms of Service
- `/uptime` — current deployment and Discord connection telemetry
- `/api/status` — machine-readable status JSON
- `/guide` — redirects to `/#games` for older links
- `/privacy.html` and `/tos.html` — compatibility aliases

The uptime page reports the current process's uptime and the latest checks. It is not a historical 30-day uptime report or an SLA.

## V7 implementation notes

- `run_db()` uses `asyncio`'s executor API so it works on Python 3.9+ and prevents synchronous Supabase requests from blocking Discord event handlers.
- The website runs in the same process as the bot. The Flask app uses Waitress when installed (included in `requirements.txt`) and has a local fallback for development.
- The bot process and the website share a deployment lifecycle; a bot restart also restarts the web process uptime counter.
- The current source must be tested in a staging Discord server before updating the production Render deployment, especially the new game invitation and turn flows.

## License

See [LICENSE](LICENSE). Contributions and bug reports are welcome through GitHub Issues and Pull Requests.

---

**HexxaBot V7 — built for Discord communities.**
