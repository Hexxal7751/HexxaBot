(() => {
  "use strict";

  const $ = id => document.getElementById(id);

  const formatDate = value => {
    if (!value) return "Not available yet";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
      return "Not available";
    }

    return date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short"
    });
  };

  const set = (id, value) => {
    const node = $(id);

    if (node) {
      node.textContent = value;
    }
  };

  async function refresh() {
    try {
      const response = await fetch("/api/status", {
        cache: "no-store"
      });

      if (!response.ok) {
        throw new Error("Status request failed");
      }

      const data = await response.json();

      const online = data.status === "Operational";
      const degraded = data.status === "Degraded";
      const unavailable = data.status === "Bot unavailable";

      // Main status
      set(
        "status-title",
        online
          ? "All systems operational"
          : degraded
            ? "Database check needs attention"
            : data.status || "Status unavailable"
      );

      set(
        "status-description",
        online
          ? "The bot is connected to Discord and the latest database check is healthy."
          : degraded
            ? "The bot is connected to Discord, but the latest Supabase connectivity check failed."
            : "The web status endpoint is responding, but the Discord bot is not reporting ready."
      );

      set(
        "status-label",
        online
          ? "OPERATIONAL"
          : (data.status || "UNKNOWN").toUpperCase()
      );

      // Status indicator
      const light = $("status-light");

      if (light) {
        light.classList.toggle("operational", online);
        light.classList.toggle("degraded", degraded);
        light.classList.toggle("offline", unavailable);
      }

      // Metrics
      set("uptime-value", data.process_uptime || "—");

      set(
        "discord-latency",
        data.discord_latency_ms == null
          ? "—"
          : `${data.discord_latency_ms} ms`
      );

      set(
        "http-latency",
        data.http_ping_latency_ms == null
          ? "Waiting"
          : `${data.http_ping_latency_ms} ms`
      );

      set(
        "database-state",
        data.database_check_ok == null
          ? "Not checked"
          : data.database_check_ok
            ? "Connected"
            : "Check failed"
      );

      // Timestamps
      set("checked-at", formatDate(data.checked_at));
      set("started-at", formatDate(data.started_at));

      // Bot readiness
      set(
        "bot-state",
        data.bot_ready ? "Ready" : "Not ready"
      );

    } catch (error) {
      console.error("HexxaBot uptime refresh failed:", error);

      set("status-title", "Status endpoint unavailable");

      set(
        "status-description",
        "Live status data could not be loaded. The service may be restarting."
      );

      set("status-label", "NO DATA");

      $("status-light")?.classList.add("offline");
    }
  }

  // Initial refresh
  refresh();

  // Refresh every 15 seconds
  window.setInterval(refresh, 15000);

})();
