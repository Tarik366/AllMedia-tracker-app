/* ============================================================
   Medya Günlüğü — Desktop Widget Logic (WebView2 + Fallback)
   ============================================================ */

(() => {
  "use strict";

  const CATEGORIES = {
    game:   { label: "Oyunlar",  singular: "Oyun",  icon: "🎮", color: "#38bdf8", grad: ["#0284c7", "#312e81"] },
    movie:  { label: "Filmler",  singular: "Film",  icon: "🎬", color: "#f43f5e", grad: ["#e11d48", "#4c1d95"] },
    series: { label: "Diziler",  singular: "Dizi",  icon: "📺", color: "#a855f7", grad: ["#9333ea", "#1e3a8a"] },
    anime:  { label: "Animeler", singular: "Anime", icon: "🌸", color: "#ec4899", grad: ["#db2777", "#3b0764"] },
    manga:  { label: "Mangalar", singular: "Manga", icon: "🗯️", color: "#f59e0b", grad: ["#d97706", "#7c2d12"] },
    book:   { label: "Kitaplar", singular: "Kitap", icon: "📚", color: "#10b981", grad: ["#059669", "#064e3b"] },
  };

  const state = {
    entries: [],
    searchEngines: {},
    config: {
      default_tab: "progress",
      categories: ["game", "movie", "series", "anime", "manga", "book"],
      density: "poster",
      always_on_top: false,
      locked: false,
      opacity: 0.96,
      max_items: 12,
      show_search_btn: true,
      show_progress_bar: true,
      auto_refresh_sec: 10,
    },
    activeTab: "progress",
    activeCat: "all",
    nativeBridge: null,
    refreshTimer: null,
    toastTimer: null,
    saveTimer: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function todayStr() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  function formatNumber(n) {
    const num = Number(n) || 0;
    return Number.isInteger(num) ? String(num) : num.toFixed(1).replace(/\.0$/, "");
  }

  function resolveCover(url) {
    if (!url) return "";
    if (url.startsWith("/api/") || url.startsWith("data:")) return url;
    return `/api/image-proxy?url=${encodeURIComponent(url)}`;
  }

  function buildSearchUrl(template, query) {
    const enc = encodeURIComponent(String(query || "").trim());
    return /%s/i.test(template) ? template.replace(/%s/gi, enc) : template + enc;
  }

  function showToast(msg) {
    const el = $("#wToast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.remove("show"), 2000);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function getBridge() {
    return window.pywebview?.api || null;
  }

  /* -------------------- Data & Sync -------------------- */

  async function loadAllData(silent = false) {
    try {
      const entriesRes = await api("/api/entries");
      state.entries = entriesRes.entries || [];
      try {
        const seRes = await api("/api/settings/search-engines");
        state.searchEngines = seRes.search_engines || {};
      } catch {
        // search engines optional
      }
      renderWidget();
      const now = new Date();
      const hh = String(now.getHours()).padStart(2, "0");
      const mm = String(now.getMinutes()).padStart(2, "0");
      $("#wFooterStatus").textContent = `Güncel · ${hh}:${mm}`;
    } catch (err) {
      $("#wSubCounter").textContent = "Bağlantı hatası";
      $("#wBody").innerHTML = `<div class="w-empty"><div class="w-empty-icon">⚠️</div><strong>Veriler yüklenemedi</strong><span style="font-size:11.5px">${esc(err.message)}</span></div>`;
      if (!silent) showToast("Bağlantı hatası");
    }
  }

  async function loadConfig() {
    try {
      const res = await api("/api/settings/widget");
      if (res.config) {
        state.config = { ...state.config, ...res.config };
      }
      state.activeTab = state.config.default_tab || "progress";
    } catch {
      // use defaults
    }
    syncConfigControls();
  }

  function saveConfigDebounced() {
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(async () => {
      try {
        await api("/api/settings/widget", {
          method: "PUT",
          body: JSON.stringify({ config: state.config }),
        });
      } catch {
        // ignore transient errors
      }
    }, 280);
  }

  /* -------------------- Native Bridge Controls -------------------- */

  function applyLockState() {
    const locked = Boolean(state.config.locked);
    const hdr = $("#wHeader");
    hdr.classList.toggle("pywebview-drag-region", !locked);
    hdr.classList.toggle("is-locked", locked);
    $("#btnLockPos").textContent = locked ? "🔒" : "🔓";
    $("#btnLockPos").classList.toggle("active-warn", locked);
    $("#btnLockPos").title = locked ? "Konum Kilitli (Kilidi Aç)" : "Konumu Kilitle";
    $("#wLockBadge").style.display = locked ? "inline" : "none";
  }

  function applyPinState() {
    const pinned = Boolean(state.config.always_on_top);
    $("#btnPinTop").classList.toggle("active", pinned);
    $("#btnPinTop").title = pinned ? "Her Zaman Üstte: Açık" : "Her Zaman Üstte: Kapalı";
  }

  async function initNativeBridge() {
    const bridge = getBridge();
    const isNative = Boolean(bridge);
    $$(".native-only").forEach((el) => {
      el.style.display = isNative ? "inline-flex" : "none";
    });
    $("#opacityRow").style.display = isNative ? "block" : "none";

    if (!bridge || state.nativeBridge === bridge) return;
    state.nativeBridge = bridge;
    try {
      const caps = await bridge.get_capabilities();
      if (caps?.supports_startup) {
        $("#startupRow").style.display = "inline-flex";
        $("#cfgStartup").checked = Boolean(caps.startup_enabled);
      }
    } catch {
      // ignore if bridge not ready
    }
  }

  function syncConfigControls() {
    applyPinState();
    applyLockState();

    // Category checkboxes
    const enabled = new Set(state.config.categories || Object.keys(CATEGORIES));
    $("#drawerCatChecks").innerHTML = Object.entries(CATEGORIES).map(([k, cat]) => `
      <label class="cat-toggle-chip" style="--chip-c:${cat.color}">
        <input type="checkbox" value="${k}" ${enabled.has(k) ? "checked" : ""} />
        <span>${cat.icon} ${cat.label}</span>
      </label>`).join("");

    $("#cfgDensity").value = state.config.density || "poster";
    $("#cfgMaxItems").value = String(state.config.max_items || 12);
    const opPct = Math.round((Number(state.config.opacity) || 0.96) * 100);
    $("#cfgOpacity").value = String(opPct);
    $("#cfgOpacityVal").textContent = `%${opPct}`;
    $("#cfgProgBar").checked = state.config.show_progress_bar !== false;
    $("#cfgSearchBtn").checked = state.config.show_search_btn !== false;
  }

  /* -------------------- Rendering -------------------- */

  function getEnabledCategories() {
    const cats = state.config.categories;
    return Array.isArray(cats) && cats.length ? cats : Object.keys(CATEGORIES);
  }

  function renderWidget() {
    const enabledCats = getEnabledCategories();
    const enabledSet = new Set(enabledCats);

    if (state.activeCat !== "all" && !enabledSet.has(state.activeCat)) {
      state.activeCat = "all";
    }

    const scoped = state.entries.filter((e) => enabledSet.has(e.category));
    const activeAll = scoped.filter((e) => e.status === "in_progress");
    const backlogAll = scoped.filter((e) => e.status === "planned");

    $("#tabCountProgress").textContent = activeAll.length;
    $("#tabCountBacklog").textContent = backlogAll.length;
    $("#wSubCounter").textContent = `${activeAll.length} devam · ${backlogAll.length} backlog`;

    $$(".w-tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === state.activeTab));

    // Category filter pills
    const strip = $("#wCatStrip");
    if (state.activeTab === "summary") {
      strip.style.display = "none";
    } else {
      strip.style.display = "flex";
      strip.innerHTML = `<button type="button" class="w-cat-pill ${state.activeCat === "all" ? "active" : ""}" data-cat="all">Tümü</button>` +
        enabledCats.map((k) => {
          const c = CATEGORIES[k];
          return `<button type="button" class="w-cat-pill ${state.activeCat === k ? "active" : ""}" style="--pill-c:${c.color}" data-cat="${k}">${c.icon} ${c.label}</button>`;
        }).join("");
    }

    const body = $("#wBody");

    if (state.activeTab === "summary") {
      body.innerHTML = `<div class="w-summary-grid">${enabledCats.map((k) => {
        const c = CATEGORIES[k];
        const list = state.entries.filter((e) => e.category === k);
        const prog = list.filter((e) => e.status === "in_progress").length;
        const plan = list.filter((e) => e.status === "planned").length;
        const done = list.filter((e) => e.status === "completed").length;
        const pct = list.length ? Math.round((done / list.length) * 100) : 0;
        return `
          <div class="w-sum-card" style="--sum-c:${c.color}" data-jump-cat="${k}">
            <div class="w-sum-top">
              <span class="w-sum-name">${c.icon} ${c.label}</span>
              <span style="font-size:11px;font-weight:700;color:${c.color}">%${pct} bitti</span>
            </div>
            <div class="w-sum-nums">
              <span>⚡ <strong>${prog}</strong> devam</span>
              <span>📌 <strong>${plan}</strong> backlog</span>
              <span>✅ <strong>${done}</strong> bitti</span>
            </div>
            <div class="w-prog-track" style="margin-top:7px"><div class="w-prog-fill" style="width:${pct}%;background:${c.color}"></div></div>
          </div>`;
      }).join("")}</div>`;
      return;
    }

    const isProgress = state.activeTab === "progress";
    let items = (isProgress ? activeAll : backlogAll).filter(
      (e) => state.activeCat === "all" || e.category === state.activeCat
    );

    const maxItems = Number(state.config.max_items) || 12;
    const totalMatching = items.length;
    items = items.slice(0, maxItems);

    if (!items.length) {
      body.innerHTML = `
        <div class="w-empty">
          <div class="w-empty-icon">${isProgress ? "🎮" : "📌"}</div>
          <strong>${isProgress ? "Şu an devam eden kayıt yok" : "Backlog boş"}</strong>
          <span style="font-size:11.5px">${isProgress ? "Backlog sekmesinden ▶ ile birine başlayabilirsin." : "Ana uygulamadan planladığın yapımları ekleyebilirsin."}</span>
        </div>`;
      return;
    }

    const compact = state.config.density === "compact";
    const showBar = state.config.show_progress_bar !== false;
    const showSearch = state.config.show_search_btn !== false;

    body.innerHTML = items.map((e) => {
      const cat = CATEGORIES[e.category] || CATEGORIES.game;
      const pct = e.progress_total > 0 ? Math.min(100, Math.round((e.progress_current / e.progress_total) * 100)) : 0;
      const progTxt = e.progress_total > 0
        ? `${formatNumber(e.progress_current)} / ${formatNumber(e.progress_total)} ${esc(e.progress_unit)}`
        : (e.progress_current > 0 ? `${formatNumber(e.progress_current)} ${esc(e.progress_unit)}` : (e.platform_meta || cat.singular));

      const leftVisual = compact
        ? `<span class="w-compact-icon">${cat.icon}</span>`
        : `<div class="w-poster">
             ${e.cover_url
               ? `<img src="${esc(resolveCover(e.cover_url))}" alt="" loading="lazy" onerror="this.style.display='none';this.nextElementSibling.style.display='flex';" />
                  <div class="w-gen-poster" style="display:none;background:linear-gradient(135deg,${cat.grad[0]},${cat.grad[1]})">${cat.icon}</div>`
               : `<div class="w-gen-poster" style="background:linear-gradient(135deg,${cat.grad[0]},${cat.grad[1]})">${cat.icon}</div>`}
           </div>`;

      const actionBtns = isProgress
        ? `${showSearch ? `<button type="button" class="w-act-btn" data-search-id="${e.id}" title="Ara">🔎</button>` : ""}
           <button type="button" class="w-act-btn" data-inc-id="${e.id}" title="İlerlemeyi +1 artır">+1</button>
           <button type="button" class="w-act-btn done" data-done-id="${e.id}" title="Bitirdi olarak işaretle">✅</button>`
        : `${showSearch ? `<button type="button" class="w-act-btn" data-search-id="${e.id}" title="Ara">🔎</button>` : ""}
           <button type="button" class="w-act-btn done" data-start-id="${e.id}" title="Bugün başlat (Devam'a al)">▶ Başlat</button>`;

      return `
        <div class="w-item ${compact ? "compact" : ""}" style="--item-c:${cat.color}">
          ${leftVisual}
          <div class="w-item-info">
            <div class="w-item-title" title="${esc(e.title)}">${esc(e.title)}</div>
            <div class="w-item-meta">
              <span style="color:${cat.color}">${compact ? cat.singular : `${cat.icon} ${cat.singular}`}</span>
              <span>•</span>
              <span>${esc(progTxt)}</span>
              ${isProgress && e.progress_total > 0 ? `<span>(%${pct})</span>` : ""}
            </div>
            ${isProgress && showBar && e.progress_total > 0 ? `<div class="w-prog-track"><div class="w-prog-fill" style="width:${pct}%"></div></div>` : ""}
          </div>
          <div class="w-item-actions">${actionBtns}</div>
        </div>`;
    }).join("") + (totalMatching > maxItems
      ? `<div style="text-align:center;font-size:11px;color:var(--text-dim);padding:4px">+${totalMatching - maxItems} kayıt daha (⚙️ Ayarlardan artırabilirsin)</div>`
      : "");
  }

  /* -------------------- External Search -------------------- */

  async function runExternalSearch(engine, title) {
    const url = buildSearchUrl(engine.url, title);
    try {
      await api("/api/open-external", { method: "POST", body: JSON.stringify({ url }) });
      showToast(`${engine.name} açılıyor...`);
    } catch {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  function openSearchMenu(entry, x, y) {
    const engines = state.searchEngines[entry.category] || [];
    if (!engines.length) {
      showToast("Bu kategori için arama motoru yok");
      return;
    }
    if (engines.length === 1) {
      runExternalSearch(engines[0], entry.title);
      return;
    }
    const pop = $("#wSearchPopover");
    $("#wPopTitle").textContent = `🔎 ${entry.title}`;
    $("#wPopList").innerHTML = engines.map((eng, idx) =>
      `<button type="button" class="w-pop-btn" data-pop-idx="${idx}"><span>${esc(eng.name)}</span><span>↗</span></button>`
    ).join("");
    pop.style.display = "block";
    const pw = pop.offsetWidth || 190;
    const ph = pop.offsetHeight || 110;
    pop.style.left = `${Math.min(window.innerWidth - pw - 8, Math.max(8, x - pw + 20))}px`;
    pop.style.top = `${Math.min(window.innerHeight - ph - 8, Math.max(8, y + 8))}px`;

    pop.querySelectorAll("[data-pop-idx]").forEach((b) => {
      b.addEventListener("click", () => {
        const eng = engines[Number(b.dataset.popIdx)];
        pop.style.display = "none";
        if (eng) runExternalSearch(eng, entry.title);
      });
    });
  }

  /* -------------------- Events -------------------- */

  function bindEvents() {
    // Window controls
    $("#btnPinTop").addEventListener("click", async () => {
      state.config.always_on_top = !state.config.always_on_top;
      applyPinState();
      saveConfigDebounced();
      const b = getBridge();
      if (b) await b.set_on_top(state.config.always_on_top);
      showToast(state.config.always_on_top ? "📌 Her zaman üstte" : "Serbest pencere");
    });

    $("#btnLockPos").addEventListener("click", async () => {
      state.config.locked = !state.config.locked;
      applyLockState();
      saveConfigDebounced();
      const b = getBridge();
      if (b) await b.set_locked(state.config.locked);
      showToast(state.config.locked ? "🔒 Konum kilitlendi" : "🔓 Kilit açıldı");
    });

    $("#btnRefresh").addEventListener("click", () => {
      loadAllData(false);
      showToast("Yenilendi ↻");
    });

    $("#btnCustomize").addEventListener("click", () => {
      const open = $("#wDrawer").classList.toggle("open");
      $("#btnCustomize").classList.toggle("active", open);
    });

    $("#btnOpenMain").addEventListener("click", async () => {
      const b = getBridge();
      if (b) {
        await b.open_main_app();
      } else {
        window.open("/", "_blank");
      }
    });

    $("#btnMin").addEventListener("click", async () => {
      const b = getBridge();
      if (b) await b.minimize_widget();
    });

    $("#btnClose").addEventListener("click", async () => {
      const b = getBridge();
      if (b) await b.close_widget();
      else window.close();
    });

    // Customization drawer controls
    $("#drawerCatChecks").addEventListener("change", () => {
      const checked = $$("#drawerCatChecks input:checked").map((i) => i.value);
      if (!checked.length) {
        showToast("En az 1 kategori seçili olmalı");
        syncConfigControls();
        return;
      }
      state.config.categories = checked;
      saveConfigDebounced();
      renderWidget();
    });

    $("#cfgDensity").addEventListener("change", (ev) => {
      state.config.density = ev.target.value;
      saveConfigDebounced();
      renderWidget();
    });

    $("#cfgMaxItems").addEventListener("change", (ev) => {
      state.config.max_items = Number(ev.target.value) || 12;
      saveConfigDebounced();
      renderWidget();
    });

    $("#cfgOpacity").addEventListener("input", async (ev) => {
      const pct = Number(ev.target.value) || 96;
      $("#cfgOpacityVal").textContent = `%${pct}`;
      state.config.opacity = pct / 100;
      const b = getBridge();
      if (b) await b.set_opacity(state.config.opacity);
      saveConfigDebounced();
    });

    $("#cfgProgBar").addEventListener("change", (ev) => {
      state.config.show_progress_bar = ev.target.checked;
      saveConfigDebounced();
      renderWidget();
    });

    $("#cfgSearchBtn").addEventListener("change", (ev) => {
      state.config.show_search_btn = ev.target.checked;
      saveConfigDebounced();
      renderWidget();
    });

    $("#cfgStartup").addEventListener("change", async (ev) => {
      const b = getBridge();
      if (!b) return;
      const res = await b.set_startup_enabled(ev.target.checked);
      showToast(res.enabled ? "Windows başlangıcına eklendi ✓" : "Başlangıçtan kaldırıldı");
    });

    // Tabs
    $$(".w-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.activeTab = tab.dataset.tab;
        state.config.default_tab = state.activeTab;
        saveConfigDebounced();
        renderWidget();
      });
    });

    // Category filter strip
    $("#wCatStrip").addEventListener("click", (ev) => {
      const pill = ev.target.closest("[data-cat]");
      if (!pill) return;
      state.activeCat = pill.dataset.cat;
      renderWidget();
    });

    // Body actions
    $("#wBody").addEventListener("click", async (ev) => {
      const jump = ev.target.closest("[data-jump-cat]");
      if (jump) {
        state.activeCat = jump.dataset.jumpCat;
        state.activeTab = "progress";
        renderWidget();
        return;
      }

      const searchBtn = ev.target.closest("[data-search-id]");
      if (searchBtn) {
        ev.stopPropagation();
        const entry = state.entries.find((e) => e.id === Number(searchBtn.dataset.searchId));
        if (entry) openSearchMenu(entry, ev.clientX, ev.clientY);
        return;
      }

      const incBtn = ev.target.closest("[data-inc-id]");
      if (incBtn) {
        const entry = state.entries.find((e) => e.id === Number(incBtn.dataset.incId));
        if (!entry) return;
        const nextVal = (Number(entry.progress_current) || 0) + 1;
        await api(`/api/entries/${entry.id}`, {
          method: "PATCH",
          body: JSON.stringify({ progress_current: nextVal }),
        });
        showToast(`${entry.title}: ${formatNumber(nextVal)} ${entry.progress_unit}`);
        await loadAllData(true);
        return;
      }

      const doneBtn = ev.target.closest("[data-done-id]");
      if (doneBtn) {
        const entry = state.entries.find((e) => e.id === Number(doneBtn.dataset.doneId));
        if (!entry) return;
        const patch = { status: "completed", end_date: entry.end_date || todayStr() };
        if (entry.progress_total > 0 && entry.progress_current < entry.progress_total) {
          patch.progress_current = entry.progress_total;
        }
        await api(`/api/entries/${entry.id}`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        showToast(`✅ ${entry.title} bitirildi!`);
        await loadAllData(true);
        return;
      }

      const startBtn = ev.target.closest("[data-start-id]");
      if (startBtn) {
        const entry = state.entries.find((e) => e.id === Number(startBtn.dataset.startId));
        if (!entry) return;
        await api(`/api/entries/${entry.id}`, {
          method: "PATCH",
          body: JSON.stringify({ status: "in_progress", start_date: entry.start_date || todayStr() }),
        });
        showToast(`▶ ${entry.title} başlatıldı!`);
        await loadAllData(true);
      }
    });

    // Close popover on outside click
    document.addEventListener("click", (ev) => {
      const pop = $("#wSearchPopover");
      if (pop.style.display === "block" && !pop.contains(ev.target)) {
        pop.style.display = "none";
      }
    });

    // Auto refresh on focus & periodic interval
    window.addEventListener("focus", () => loadAllData(true));
  }

  async function init() {
    bindEvents();
    await loadConfig();
    await loadAllData(true);
    await initNativeBridge();

    window.addEventListener("pywebviewready", () => {
      initNativeBridge();
    });

    const sec = Number(state.config.auto_refresh_sec) || 10;
    if (sec > 0) {
      state.refreshTimer = setInterval(() => loadAllData(true), sec * 1000);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
