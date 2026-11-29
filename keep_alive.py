"""HexxaBot V7 web application and health telemetry.

The Flask app is the single website/status service. It deliberately does not
expose Supabase credentials or query the database from public routes.
"""
from datetime import datetime, timezone
from threading import Thread, Lock
import os
import time

import requests
from flask import Flask, jsonify, redirect, render_template, url_for

app = Flask(__name__, template_folder="templates", static_folder="static")
START_TIME = datetime.now(timezone.utc)
TELEMETRY_LOCK = Lock()
BOT = None
SUPABASE = None
TELEMETRY = {
    "last_ping_latency_ms": None,
    "last_ping_at": None,
    "last_ping_ok": None,
    "last_supabase_check_at": None,
    "last_supabase_check_ok": None,
}


def _duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{seconds}s")
    return " ".join(parts)


def _status_payload():
    now = datetime.now(timezone.utc)
    bot_ready = bool(BOT and getattr(BOT, "is_ready", lambda: False)())
    bot_connected = bool(BOT and getattr(BOT, "is_closed", lambda: True)() is False)
    with TELEMETRY_LOCK:
        snapshot = dict(TELEMETRY)
    if not bot_ready and bot_connected:
        status = "Starting"
    elif not bot_ready:
        status = "Bot unavailable"
    elif snapshot.get("last_supabase_check_ok") is False:
        status = "Degraded"
    else:
        status = "Operational"
    latency = getattr(BOT, "latency", None) if bot_ready else None
    discord_latency_ms = round(latency * 1000, 1) if isinstance(latency, (int, float)) else None
    ping_at = snapshot.get("last_ping_at")
    db_at = snapshot.get("last_supabase_check_at")
    return {
        "name": "HexxaBot",
        "version": "7.0.0",
        "status": status,
        "bot_ready": bot_ready,
        "process_uptime_seconds": int((now - START_TIME).total_seconds()),
        "process_uptime": _duration((now - START_TIME).total_seconds()),
        "started_at": START_TIME.isoformat(),
        "checked_at": now.isoformat(),
        "discord_latency_ms": discord_latency_ms,
        "http_ping_latency_ms": snapshot.get("last_ping_latency_ms"),
        "last_http_ping_at": ping_at.isoformat() if ping_at else None,
        "http_ping_ok": snapshot.get("last_ping_ok"),
        "last_database_check_at": db_at.isoformat() if db_at else None,
        "database_check_ok": snapshot.get("last_supabase_check_ok"),
        "note": "Uptime shown here is for this running process, not a historical monthly SLA.",
    }


@app.get("/")
def home():
    return render_template("index.html", page="home", title="HexxaBot V7 — Games for your server")


@app.get("/privacy")
@app.get("/privacy.html")
def privacy():
    return render_template("privacy.html", page="privacy", title="Privacy Policy — HexxaBot V7")


@app.get("/terms")
@app.get("/tos")
@app.get("/tos.html")
def terms():
    return render_template("terms.html", page="terms", title="Terms of Service — HexxaBot V7")


@app.get("/uptime")
@app.get("/status")
def uptime():
    return render_template("uptime.html", page="uptime", title="Live Status — HexxaBot V7")


@app.get("/guide")
@app.get("/guide.html")
def guide_redirect():
    return redirect(url_for("home") + "#games", code=302)


@app.get("/api/status")
def api_status():
    return jsonify(_status_payload()), 200


@app.get("/health")
def health():
    payload = _status_payload()
    return jsonify({"status": "ok", "bot_ready": payload["bot_ready"], "version": "7.0.0"}), 200


@app.get("/ping")
def ping():
    return "pong", 200, {"Cache-Control": "no-store"}


@app.get("/.well-known/discord")
def discord_verification():
    # Retain the verification endpoint from the previous public site.
    return "dh=5293309e401c417683c45a3e5ee2a945be275176\n", 200, {"Content-Type": "text/plain; charset=utf-8"}


def _run_server():
    port = int(os.getenv("PORT", "8080"))
    try:
        from waitress import serve
        serve(app, host="0.0.0.0", port=port, threads=8)
    except ImportError:
        app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True)


def _self_ping():
    base_url = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not base_url:
        port = int(os.getenv("PORT", "8080"))
        base_url = f"http://127.0.0.1:{port}"
    while True:
        try:
            started = time.perf_counter()
            response = requests.get(f"{base_url}/ping", timeout=20)
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            with TELEMETRY_LOCK:
                TELEMETRY["last_ping_latency_ms"] = elapsed
                TELEMETRY["last_ping_at"] = datetime.now(timezone.utc)
                TELEMETRY["last_ping_ok"] = response.ok
        except Exception:
            with TELEMETRY_LOCK:
                TELEMETRY["last_ping_ok"] = False
        time.sleep(600)


def _supabase_keepalive():
    while True:
        time.sleep(900)
        try:
            SUPABASE.table("economy").select("user_id").limit(1).execute()
            okay = True
        except Exception:
            okay = False
        with TELEMETRY_LOCK:
            TELEMETRY["last_supabase_check_at"] = datetime.now(timezone.utc)
            TELEMETRY["last_supabase_check_ok"] = okay


def keep_alive(*args, supabase=None, bot=None):
    """Start the web site. Keeps compatibility with the earlier positional call keep_alive(db, bot)."""
    global BOT, SUPABASE
    if supabase is None and len(args) > 0:
        supabase = args[0]
    if bot is None and len(args) > 1:
        bot = args[1]
    BOT, SUPABASE = bot, supabase
    Thread(target=_run_server, name="hexxabot-web", daemon=True).start()
    Thread(target=_self_ping, name="hexxabot-self-ping", daemon=True).start()
    if SUPABASE is not None:
        Thread(target=_supabase_keepalive, name="hexxabot-supabase-ping", daemon=True).start()
