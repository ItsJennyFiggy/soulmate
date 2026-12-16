/* soulmate UI v2 — interactions only; all data rendering is server-side.
   Mutations are preview stubs: forms marked data-stub-form and buttons marked
   data-stub explain themselves in a toast instead of writing anything. */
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

  document.addEventListener("click", (event) => {
    const stub = event.target.closest("[data-stub]");
    if (!stub) return;
    event.preventDefault();
    toast(stub.getAttribute("data-stub") || "Read-only mock preview.");
  });

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-stub-form]");
    if (!form) return;
    event.preventDefault();
    toast(form.getAttribute("data-stub-form") || "Read-only mock preview.");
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

  // Search file drawers.
  document.querySelectorAll("[data-file-drawer]").forEach((drawer) => {
    const boxes = [...drawer.querySelectorAll("[data-file-select]")];
    const count = drawer.querySelector("[data-select-count]");
    const enqueue = drawer.querySelector("[data-enqueue]");
    function sync() {
      const picked = boxes.filter((box) => box.checked).length;
      if (count) count.textContent = `${picked} selected`;
      if (enqueue) {
        enqueue.disabled = picked === 0;
        enqueue.textContent = `Enqueue Selected (${picked})`;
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

  // Copy JSON payloads.
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-copy]");
    if (!button) return;
    const scope = button.closest(".json-body, .log-drawer, .json-block") || document;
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
    const previous = button.textContent;
    button.textContent = "Copied";
    setTimeout(() => { button.textContent = previous; }, 1400);
  });

  // Event log live tail: poll the cheap JSON feed and announce new rows.
  const live = document.querySelector("[data-live-tail]");
  if (live) {
    const statusEl = document.querySelector("[data-tail-status]");
    const reload = document.querySelector("[data-tail-reload]");
    let afterId = Number(live.dataset.afterId || 0);
    let timer = null;

    async function poll() {
      const params = new URLSearchParams({ after_id: String(afterId) });
      ["level", "stage", "job", "q"].forEach((key) => {
        const value = live.dataset[key];
        if (value) params.set(key, value);
      });
      try {
        const response = await fetch(`${live.dataset.endpoint}?${params.toString()}`, {
          headers: { accept: "application/json" },
        });
        if (!response.ok) return;
        const data = await response.json();
        if (data.next_id) afterId = Math.max(afterId, Number(data.next_id));
        const count = (data.events || []).length;
        if (count && statusEl && reload) {
          statusEl.hidden = false;
          reload.textContent = `${count} new event${count === 1 ? "" : "s"} — reload`;
          reload.href = window.location.href;
        }
      } catch {
        /* preview/offline: polling is optional */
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
})();
