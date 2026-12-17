/* soulmate UI v2 — progressive enhancement only.
   Server-rendered templates work without this file; JS adds the live status
   chip, bucket/task filters, file selection, tabs and the read-only stubs. */
(() => {
  const desktop = window.matchMedia("(min-width: 900px)");

  const toastEl = document.querySelector("[data-toast]");
  let toastTimer = null;
  function toast(message) {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 2800);
  }

  // Read-only affordances: buttons with data-stub and forms with data-stub-form.
  document.addEventListener("click", (event) => {
    const stub = event.target.closest("[data-stub]");
    if (!stub) return;
    event.preventDefault();
    toast(stub.getAttribute("data-stub") || "Not wired on this branch yet.");
  });
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-stub-form]");
    if (!form) return;
    event.preventDefault();
    toast(form.getAttribute("data-stub-form") || "Not wired on this branch yet.");
  });

  // Top status bar: /api/status is the source of truth for spend, model, slskd.
  async function loadStatus() {
    try {
      const response = await fetch("/api/status", { headers: { accept: "application/json" } });
      if (!response.ok) return;
      const data = await response.json();
      const budget = data.budget || {};
      const provider = data.provider || {};
      const spend = Number(budget.spend_usd || 0);
      const cap = Number(budget.cap_usd || 0);
      document.querySelectorAll("[data-status-spend]").forEach((el) => {
        el.textContent = `$${spend.toFixed(2)}`;
      });
      document.querySelectorAll("[data-status-cap]").forEach((el) => {
        el.textContent = cap.toFixed(2);
      });
      const pct = cap > 0 ? Math.min(100, (spend / cap) * 100) : 0;
      document.querySelectorAll("[data-status-meter]").forEach((el) => {
        el.setAttribute("aria-valuenow", pct.toFixed(1));
        el.dataset.spent = spend > 0 ? "true" : "false";
        el.title = `Monthly LLM budget: ${pct.toFixed(1)}% of $${cap.toFixed(2)} used`;
        const fill = el.querySelector("[data-status-meter-fill]");
        if (fill) fill.style.width = `${pct}%`;
      });
      document.querySelectorAll("[data-status-model]").forEach((el) => {
        const name = provider.name === "none"
          ? "unconfigured"
          : (provider.model || provider.name || "unconfigured");
        el.textContent = name;
        // the pill ellipsizes on mobile, so the title carries the full value
        el.title = name;
      });
      const connected = Boolean((data.slskd || {}).connected);
      document.querySelectorAll("[data-status-slskd]").forEach((el) => {
        el.textContent = connected ? "Connected" : "Unreachable";
      });
      const item = document.querySelector("[data-status-slskd-item]");
      if (item) item.dataset.state = connected ? (data.mock ? "mock" : "configured") : "unreachable";
      const active = (data.queue || {}).active;
      document.querySelectorAll("[data-status-queue]").forEach((el) => {
        el.textContent = Number.isFinite(Number(active)) ? `${Number(active)} active` : "—";
      });
    } catch {
      /* offline preview: keep the server-rendered values */
    }
  }
  loadStatus();
  document.querySelectorAll("[data-status-refresh]").forEach((button) => {
    button.addEventListener("click", loadStatus);
  });

  // Redirect feedback from real routes (?scanned=, ?ok=, ?error=, ?deleted=).
  const query = new URLSearchParams(window.location.search);
  if (query.has("scanned")) toast(`${query.get("scanned")} new job(s) discovered`);
  if (query.get("ok")) toast("Download enqueued.");
  if (query.get("deleted")) toast(`Job #${query.get("deleted")} deleted — files were kept.`);
  if (query.get("error")) toast(query.get("error"));

  // Destructive menus (row ⋯ and the job-detail delete): one open at a time,
  // and an outside click closes them instead of leaving a live Delete button.
  const menus = [...document.querySelectorAll("details[data-row-menu]")];
  menus.forEach((menu) => {
    menu.addEventListener("toggle", () => {
      if (!menu.open) return;
      menus.forEach((other) => { if (other !== menu) other.open = false; });
    });
  });
  document.addEventListener("click", (event) => {
    menus.forEach((menu) => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
  });

  // Collapsible job-detail sections: open on desktop, respect the mobile default.
  function syncSections() {
    document.querySelectorAll("details[data-open-desktop]").forEach((el) => {
      if (desktop.matches) el.open = true;
      else el.open = el.hasAttribute("data-mobile-open");
    });
  }
  syncSections();
  if (desktop.addEventListener) desktop.addEventListener("change", syncSections);

  // Tabs (job detail footer).
  document.querySelectorAll("[data-tabs]").forEach((root) => {
    const tabs = [...root.querySelectorAll("[data-tab]")];
    const panels = [...root.querySelectorAll("[data-panel]")];
    if (!tabs.length) return;
    function select(name) {
      tabs.forEach((tab) => {
        const on = tab.dataset.tab === name;
        tab.classList.toggle("is-active", on);
        tab.setAttribute("aria-selected", String(on));
      });
      panels.forEach((panel) => { panel.hidden = panel.dataset.panel !== name; });
    }
    tabs.forEach((tab) => tab.addEventListener("click", () => select(tab.dataset.tab)));
    select((tabs.find((tab) => tab.classList.contains("is-active")) || tabs[0]).dataset.tab);
  });

  // Job-detail decision rows: the body is a sibling <tr>, so it opens inline
  // under its own row and the table columns never move (Stitch 42 §3).
  document.querySelectorAll("[data-decision-row]").forEach((row) => {
    const body = document.getElementById(row.dataset.decisionRow);
    if (!body) return;
    function setOpen(open) {
      row.setAttribute("aria-expanded", open ? "true" : "false");
      body.hidden = !open;
    }
    row.addEventListener("click", () => setOpen(row.getAttribute("aria-expanded") !== "true"));
    row.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      setOpen(row.getAttribute("aria-expanded") !== "true");
    });
    setOpen(false);
  });

  // Jobs bucket filter (the list route is intentionally unfiltered).
  const bucketButtons = [...document.querySelectorAll("[data-bucket-filter]")];
  function applyBucket(bucket, push) {
    bucketButtons.forEach((button) => {
      const active = button.dataset.bucketFilter === bucket;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    let visible = 0;
    document.querySelectorAll("[data-jobs-table] .job-row").forEach((row) => {
      const show = bucket === "all" || row.dataset.bucket === bucket;
      row.hidden = !show;
      if (show) visible += 1;
    });
    const empty = document.querySelector("[data-filter-empty]");
    if (empty) empty.hidden = visible > 0;
    if (push) {
      const url = new URL(window.location.href);
      if (bucket === "all") url.searchParams.delete("bucket");
      else url.searchParams.set("bucket", bucket);
      history.replaceState(null, "", url);
    }
  }
  bucketButtons.forEach((button) => {
    button.addEventListener("click", () => applyBucket(button.dataset.bucketFilter, true));
  });
  const initialBucket = query.get("bucket");
  if (initialBucket && bucketButtons.length) applyBucket(initialBucket, false);

  // Force-rule form: require a deliberate rule choice before submitting.
  document.querySelectorAll("[data-rule-form]").forEach((form) => {
    const select = form.querySelector("select[name='rule']");
    const submit = form.querySelector("[data-rule-submit]");
    if (!select || !submit) return;
    const sync = () => { submit.disabled = !select.value; };
    select.addEventListener("change", sync);
    sync();
  });

  // Review type filter.
  const taskButtons = [...document.querySelectorAll("[data-task-filter]")];
  function applyTask(task) {
    taskButtons.forEach((button) => {
      const active = button.dataset.taskFilter === task;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    let visible = 0;
    document.querySelectorAll("[data-decision-card]").forEach((card) => {
      const show = task === "all" || card.dataset.task === task;
      card.hidden = !show;
      if (show) visible += 1;
    });
    const empty = document.querySelector("[data-review-empty]");
    if (empty) empty.hidden = visible > 0;
  }
  taskButtons.forEach((button) => {
    button.addEventListener("click", () => applyTask(button.dataset.taskFilter));
  });

  // Review: no default selection; Apply stays disabled until a deliberate pick.
  document.querySelectorAll("[data-decision-card]").forEach((card) => {
    const choices = [...card.querySelectorAll("[data-decision-choice]")];
    const apply = card.querySelector("[data-apply]");
    const hint = card.querySelector("[data-choice-hint]");
    choices.forEach((choice) => choice.addEventListener("change", () => {
      const picked = choices.some((box) => box.checked);
      if (apply) apply.disabled = !picked;
      if (hint) hint.textContent = picked
        ? "Applies the chosen option to the job plan."
        : "Choose an option to apply.";
    }));
  });

  // Search file drawers: build the normalized [{filename,size}] payload the
  // backend's /search/download route expects.
  document.querySelectorAll("[data-file-drawer]").forEach((drawer) => {
    const form = drawer.querySelector("[data-enqueue-form]");
    const boxes = [...drawer.querySelectorAll("[data-file-select]")];
    const count = drawer.querySelector("[data-select-count]");
    const enqueue = drawer.querySelector("[data-enqueue]");
    if (!form) return;
    const hidden = form.querySelector("[data-files-input]");
    function sync() {
      const selected = boxes.filter((box) => box.checked && !box.disabled);
      if (hidden) {
        hidden.value = JSON.stringify(selected.map((box) => ({
          filename: box.dataset.filename,
          size: Number(box.dataset.size || 0),
        })));
      }
      if (count) count.textContent = `${selected.length} selected`;
      if (enqueue) {
        enqueue.disabled = selected.length === 0;
        enqueue.textContent = `Enqueue Selected (${selected.length})`;
      }
    }
    const all = drawer.querySelector("[data-select-all]");
    const none = drawer.querySelector("[data-select-none]");
    if (all) all.addEventListener("click", () => {
      boxes.forEach((box) => { if (!box.disabled) box.checked = true; });
      sync();
    });
    if (none) none.addEventListener("click", () => {
      boxes.forEach((box) => { box.checked = false; });
      sync();
    });
    boxes.forEach((box) => box.addEventListener("change", sync));
    sync();
  });

  // Each drawer opens in place from its row's path cell; ACTION carries the
  // Collapse control while one is open (spec §4D).
  document.querySelectorAll("[data-search-item]").forEach((item) => {
    const body = item.querySelector("[data-file-drawer]");
    if (!body) return;
    const openers = [...item.querySelectorAll("[data-drawer-toggle]")];
    const closers = [...item.querySelectorAll("[data-drawer-collapse]")];
    function setOpen(open) {
      body.hidden = !open;
      item.classList.toggle("is-open", open);
      openers.forEach((button) => button.setAttribute("aria-expanded", String(open)));
      closers.forEach((button) => { button.hidden = !open; });
    }
    openers.forEach((button) => button.addEventListener("click", () => setOpen(body.hidden)));
    closers.forEach((button) => button.addEventListener("click", () => setOpen(false)));
    setOpen(false);
  });

  // Client-side FLAC-only filter over already-ranked results.
  const flacOnly = document.querySelector("[data-search-flac-only]");
  if (flacOnly) {
    flacOnly.addEventListener("change", () => {
      let visible = 0;
      document.querySelectorAll("[data-search-item]").forEach((item) => {
        const show = !flacOnly.checked || item.dataset.lossless === "true";
        item.hidden = !show;
        if (show) visible += 1;
      });
      const empty = document.querySelector("[data-search-empty]");
      if (empty) empty.hidden = visible > 0;
    });
  }

  // Acquisition query pills come from job.query_plan_json, which the template
  // can pass through but Jinja cannot parse.
  document.querySelectorAll("[data-query-variants]").forEach((container) => {
    let plan = {};
    try {
      plan = JSON.parse(container.dataset.queryPlan || "{}");
    } catch {
      return;
    }
    const queries = Array.isArray(plan.queries) ? plan.queries : [];
    const hits = plan.hits || {};
    queries.forEach((value) => {
      const pill = document.createElement("span");
      pill.className = "variant";
      const label = document.createElement("span");
      label.className = "variant-query mono";
      label.textContent = value;
      pill.append(label);
      if (hits[value] !== undefined) {
        const count = document.createElement("span");
        count.className = "variant-hits mono";
        count.textContent = `${hits[value]} hits`;
        pill.append(count);
      }
      container.append(pill);
    });
    if (!queries.length) container.remove();
  });

  // Copy JSON payloads.
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy]");
    if (!button) return;
    const scope = button.closest(".json-body, .log-item, .json-block") || document;
    const pre = scope.querySelector("pre");
    if (!pre) return;
    try {
      await navigator.clipboard.writeText(pre.textContent);
    } catch {
      const range = document.createRange();
      range.selectNodeContents(pre);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    // the event-log copy affordance is icon-only: flip its colour instead of
    // swapping a text label (L-4b)
    if (button.classList.contains("log-copy")) {
      const label = button.getAttribute("title");
      button.classList.add("is-copied");
      button.title = "Copied";
      setTimeout(() => {
        button.classList.remove("is-copied");
        if (label) button.title = label;
      }, 1400);
      return;
    }
    const previous = button.textContent;
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = previous; }, 1400);
  });

  // Event log live tail: poll /api/events and announce new rows.
  const live = document.querySelector("[data-live-tail]");
  if (live) {
    const statusEl = document.querySelector("[data-tail-status]");
    const reload = document.querySelector("[data-tail-reload]");
    let afterId = Number(live.dataset.afterId || 0);
    let timer = null;

    async function poll() {
      try {
        const response = await fetch(`${live.dataset.endpoint}?after_id=${afterId}&limit=200`, {
          headers: { accept: "application/json" },
        });
        if (!response.ok) return;
        const data = await response.json();
        const events = data.events || [];
        if (events.length) {
          afterId = Math.max(afterId, Number(data.last_id || events[events.length - 1].id));
          if (statusEl && reload) {
            statusEl.hidden = false;
            reload.textContent = `${events.length} new event${events.length === 1 ? "" : "s"} — reload`;
            reload.href = window.location.href;
          }
        }
      } catch {
        /* offline preview: polling is optional */
      }
    }

    live.addEventListener("change", () => {
      if (live.checked) {
        poll();
        timer = setInterval(poll, 5000);
      } else {
        clearInterval(timer);
        timer = null;
        if (statusEl) statusEl.hidden = true;
      }
    });
  }

  // Audio previews: one small toggle button per file, one shared playback.
  let playing = null;
  function stopPlaying() {
    if (!playing) return;
    playing.audio.pause();
    playing.audio.currentTime = 0;
    playing.button.classList.remove("is-playing");
    playing.button.setAttribute("aria-label", playing.label || "Play preview");
    playing = null;
  }
  document.querySelectorAll("[data-audio-toggle]").forEach((button) => {
    const wrap = button.closest(".audio-preview");
    const audio = wrap && wrap.querySelector("[data-audio]");
    if (!audio) return;
    button.addEventListener("click", async () => {
      if (playing && playing.audio === audio) {
        stopPlaying();
        return;
      }
      stopPlaying();
      try {
        await audio.play();
        button.classList.add("is-playing");
        button.setAttribute("aria-label", "Pause preview");
        playing = { audio, button, label: button.getAttribute("aria-label") };
      } catch {
        toast("Preview unavailable for this file.");
      }
    });
    audio.addEventListener("ended", stopPlaying);
    audio.addEventListener("error", stopPlaying);
  });

  // Event log JSON: pretty-printed by the server, coloured here, collapsed on demand.
  const JSON_TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|\b(true|false|null)\b/g;
  const escapeHtml = (text) => text.replace(/[&<>]/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]
  ));
  function highlightJson(text) {
    let out = "";
    let last = 0;
    let match;
    JSON_TOKEN.lastIndex = 0;
    while ((match = JSON_TOKEN.exec(text))) {
      out += escapeHtml(text.slice(last, match.index));
      if (match[1] !== undefined) {
        if (match[2]) {
          out += `<span class="json-key">${escapeHtml(match[1])}</span>`
            + `<span class="json-punct">${escapeHtml(match[2])}</span>`;
        } else {
          out += `<span class="json-str">${escapeHtml(match[1])}</span>`;
        }
      } else if (match[3] !== undefined) {
        out += `<span class="json-num">${escapeHtml(match[3])}</span>`;
      } else {
        out += `<span class="json-bool">${escapeHtml(match[4])}</span>`;
      }
      last = JSON_TOKEN.lastIndex;
    }
    return out + escapeHtml(text.slice(last));
  }
  document.querySelectorAll("pre[data-json]").forEach((pre) => {
    pre.innerHTML = highlightJson(pre.textContent || "");
  });
  // The payload is nested inside each row and collapsed by default: clicking the
  // row — or Enter/Space on it — reveals it. Copy is the only inner control, so a
  // click there must not toggle.
  document.querySelectorAll("[data-log-row]").forEach((row) => {
    const wrap = row.querySelector(".log-json-wrap");
    if (!wrap) return;
    function setOpen(open) {
      row.setAttribute("aria-expanded", open ? "true" : "false");
      wrap.hidden = !open;
    }
    row.addEventListener("click", (event) => {
      if (event.target.closest("[data-copy]")) return;
      setOpen(row.getAttribute("aria-expanded") !== "true");
    });
    row.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      if (event.target !== row) return;
      event.preventDefault();
      setOpen(row.getAttribute("aria-expanded") !== "true");
    });
    setOpen(false);
  });
})();
