/* Admin review of mappings from stored AniList studios to tracked companies. */
(function () {
  const ENDPOINT = "/api/v1/admin/anilist-studio-tickers";
  const REASONS = new Map([
    ["exact", "Names match"],
    ["similar", "Similar names"],
    ["related", "Possibly related company or subsidiary; verify before confirming"],
  ]);

  class AniListMappingsPanel {
    constructor(document, fetchJson) {
      this.document = document;
      this.fetch = fetchJson;
      this.panel = document.getElementById("anilist-mapping-panel");
      this.message = document.getElementById("anilist-mapping-message");
      this.suggestions = document.getElementById("anilist-suggestion-list");
      this.confirmed = document.getElementById("anilist-confirmed-list");
      this.form = document.getElementById("anilist-manual-form");
      this.studioSelect = document.getElementById("anilist-manual-studio");
      this.symbolSelect = document.getElementById("anilist-manual-symbol");
      this.busy = false;
      this.generation = 0;
      this.form.addEventListener("submit", (event) => {
        event.preventDefault();
        const studio = this.studioSelect.selectedOptions[0];
        const symbol = this.symbolSelect.value;
        if (!studio || !studio.value || !symbol) {
          return;
        }
        this.confirm(Number(studio.value), symbol, studio.dataset.name || studio.textContent);
      });
    }

    element(tag, content) {
      const node = this.document.createElement(tag);
      if (content !== undefined) {
        node.textContent = content;
      }
      return node;
    }

    async setSignedIn(signedIn) {
      this.generation += 1;
      this.panel.hidden = !signedIn;
      this.clear();
      if (signedIn) {
        await this.load();
      }
    }

    clear() {
      this.suggestions.replaceChildren();
      this.confirmed.replaceChildren();
      this.studioSelect.replaceChildren();
      this.symbolSelect.replaceChildren();
      this.message.textContent = "";
    }

    async load() {
      const generation = this.generation;
      try {
        const response = await this.fetch(ENDPOINT, { credentials: "same-origin" });
        if (!response.ok) {
          throw new Error("mappings");
        }
        const data = await response.json();
        if (generation !== this.generation || this.panel.hidden) {
          return;
        }
        this.render(data);
      } catch (_error) {
        if (generation === this.generation && !this.panel.hidden) {
          this.message.textContent = "Could not load AniList mapping suggestions.";
        }
      }
    }

    fill(select, items, valueOf, labelOf, emptyLabel) {
      const current = select.value;
      const empty = this.element("option", emptyLabel);
      empty.value = "";
      const options = [empty];
      for (const item of items) {
        const option = this.element("option", labelOf(item));
        option.value = valueOf(item);
        if (item.name) {
          option.dataset.name = item.name;
        }
        options.push(option);
      }
      select.replaceChildren(...options);
      select.value = current;
      if (select.value !== current) {
        select.value = "";
      }
    }

    button(label, accessibleLabel, action) {
      const button = this.element("button", label);
      button.type = "button";
      button.disabled = this.busy;
      button.setAttribute("aria-label", accessibleLabel);
      button.addEventListener("click", action);
      return button;
    }

    render(data) {
      const suggestions = data.suggestions || [];
      const confirmed = data.confirmed || [];
      const studios = data.studios || [];
      this.suggestions.replaceChildren();
      if (!suggestions.length) {
        this.suggestions.append(
          this.element(
            "li",
            studios.length
              ? "No pending suggestions."
              : "No AniList studios are stored yet. They appear after the daily title details collection.",
          ),
        );
      }
      for (const suggestion of suggestions) {
        const item = this.element("li");
        const heading = this.element(
          "strong",
          `${suggestion.studio_name} → ${suggestion.company_name} (${suggestion.symbol})`,
        );
        const detail = this.element(
          "p",
          `AniList ID ${suggestion.anilist_studio_id} · Stored titles: ${suggestion.title_count} · ${REASONS.get(suggestion.reason) || "Review required"}`,
        );
        item.append(
          heading,
          detail,
          this.button(
            "Confirm mapping",
            `Confirm mapping ${suggestion.studio_name} to ${suggestion.symbol}`,
            () => this.confirm(
              suggestion.anilist_studio_id,
              suggestion.symbol,
              suggestion.studio_name,
            ),
          ),
        );
        this.suggestions.append(item);
      }

      this.confirmed.replaceChildren();
      if (!confirmed.length) {
        this.confirmed.append(this.element("li", "No confirmed AniList mappings yet."));
      }
      for (const mapping of confirmed) {
        const item = this.element("li");
        item.append(
          this.element(
            "strong",
            `${mapping.studio_name} → ${mapping.company_name} (${mapping.symbol})`,
          ),
          this.element(
            "p",
            `AniList ID ${mapping.anilist_studio_id} · Stored titles: ${mapping.title_count}`,
          ),
          this.button(
            "Remove mapping",
            `Remove mapping ${mapping.studio_name} from ${mapping.symbol}`,
            () => this.write(
              `${ENDPOINT}/${mapping.id}`,
              "DELETE",
              null,
              `Removed mapping for ${mapping.studio_name}.`,
            ),
          ),
        );
        this.confirmed.append(item);
      }

      this.fill(
        this.studioSelect,
        studios,
        (studio) => String(studio.anilist_id),
        (studio) => `${studio.name} · AniList ID ${studio.anilist_id} · Titles: ${studio.title_count}`,
        "Select an AniList studio",
      );
      this.fill(
        this.symbolSelect,
        data.tickers || [],
        (ticker) => ticker.symbol,
        (ticker) => `${ticker.symbol} · ${ticker.name_en}`,
        "Select a ticker",
      );
    }

    confirm(studioId, symbol, name) {
      return this.write(
        ENDPOINT,
        "POST",
        { anilist_studio_id: studioId, symbol, confirmed: true },
        `Confirmed mapping for ${name} to ${symbol}.`,
      );
    }

    setBusy(busy) {
      this.busy = busy;
      for (const control of this.panel.querySelectorAll("button, select")) {
        control.disabled = busy;
      }
    }

    async write(path, method, payload, success) {
      if (this.busy) {
        return;
      }
      const generation = this.generation;
      this.setBusy(true);
      this.message.textContent = "";
      try {
        const csrf = await this.fetch("/api/v1/admin/csrf", { credentials: "same-origin" });
        if (!csrf.ok) {
          throw new Error("csrf");
        }
        const token = (await csrf.json()).csrf_token;
        const headers = { "X-CSRF-Token": token };
        const options = { method, credentials: "same-origin", headers };
        if (payload !== null) {
          headers["Content-Type"] = "application/json";
          options.body = JSON.stringify(payload);
        }
        const response = await this.fetch(path, options);
        if (generation !== this.generation) {
          return;
        }
        if (!response.ok) {
          this.message.textContent = "Could not save the mapping. Reload the page and try again.";
          return;
        }
        if (method === "POST" && path === ENDPOINT) {
          this.form.reset();
        }
        await this.load();
        if (generation === this.generation && !this.message.textContent) {
          this.message.textContent = success;
        }
      } catch (_error) {
        if (generation === this.generation) {
          this.message.textContent = "Admin is unavailable.";
        }
      } finally {
        this.setBusy(false);
      }
    }
  }

  window.MvsAniListMappings = new AniListMappingsPanel(
    document,
    (...args) => fetch(...args),
  );
})();
