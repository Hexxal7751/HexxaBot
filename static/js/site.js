(() => {
  "use strict";

  // Mobile navigation
  const menu = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".nav-links");

  if (menu && nav) {
    menu.addEventListener("click", () => {
      const isOpen = menu.getAttribute("aria-expanded") === "true";

      menu.setAttribute("aria-expanded", String(!isOpen));
      nav.classList.toggle("open", !isOpen);
    });

    nav.querySelectorAll("a").forEach(link => {
      link.addEventListener("click", () => {
        menu.setAttribute("aria-expanded", "false");
        nav.classList.remove("open");
      });
    });
  }

  // Dynamic copyright year
  const year = document.getElementById("year");

  if (year) {
    year.textContent = new Date().getFullYear();
  }

  // Game search and filtering
  const cards = [...document.querySelectorAll(".game-card")];
  const tabs = [...document.querySelectorAll(".filter-tab")];
  const search = document.getElementById("game-search");
  const empty = document.getElementById("empty-games");

  let activeFilter = "all";

  function filterGames() {
    const term = (search?.value || "").trim().toLowerCase();
    let visible = 0;

    cards.forEach(card => {
      const categories = (card.dataset.category || "").split(/\s+/);

      const haystack = (
        `${card.dataset.search || ""} ${card.textContent}`
      ).toLowerCase();

      const categoryMatch =
        activeFilter === "all" ||
        categories.includes(activeFilter);

      const searchMatch =
        !term || haystack.includes(term);

      const matches = categoryMatch && searchMatch;

      card.hidden = !matches;

      if (matches) visible++;
    });

    if (empty) {
      empty.hidden = visible !== 0;
    }
  }

  tabs.forEach(tab => {
    tab.addEventListener("click", () => {
      activeFilter = tab.dataset.filter || "all";

      tabs.forEach(other => {
        other.classList.toggle("active", other === tab);
      });

      filterGames();
    });
  });

  search?.addEventListener("input", filterGames);

  // Scroll reveal animations
  const revealNodes = document.querySelectorAll(".reveal");

  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;

  if ("IntersectionObserver" in window && !reducedMotion) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, {
      threshold: 0.08,
      rootMargin: "0px 0px -25px 0px"
    });

    revealNodes.forEach(node => observer.observe(node));
  } else {
    revealNodes.forEach(node => {
      node.classList.add("is-visible");
    });
  }

  // Homepage live bot status
  const live = document.querySelector("[data-live-status]");

  if (live) {
    const label = live.querySelector("b");

    fetch("/api/status", {
      cache: "no-store"
    })
      .then(response => {
        if (!response.ok) {
          throw new Error("Status request failed");
        }

        return response.json();
      })
      .then(data => {
        const state = data.status || "Status unavailable";

        if (label) {
          label.textContent =
            state === "Operational"
              ? "Bot is online"
              : state;
        }

        live.classList.toggle(
          "is-online",
          state === "Operational"
        );

        live.classList.toggle(
          "is-offline",
          state === "Bot unavailable"
        );

        live.classList.toggle(
          "is-degraded",
          state === "Degraded"
        );
      })
      .catch(() => {
        if (label) {
          label.textContent = "Status unavailable";
        }

        live.classList.add("is-offline");
      });
  }
})();
