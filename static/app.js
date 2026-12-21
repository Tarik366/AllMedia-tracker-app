/* ============================================================
   Medya Günlüğü — Frontend Application & Tier List Engine
   ============================================================ */

(() => {
  "use strict";

  const CATEGORIES = {
    game:   { label: "Oyunlar",  singular: "Oyun",  icon: "🎮", color: "#38bdf8", grad: ["#0284c7", "#312e81"], unit: "saat",  activeVerb: "Oynuyorum", metaLabel: "Platform",         metaPlaceholder: "PC, Steam, PS5, Switch..." },
    movie:  { label: "Filmler",  singular: "Film",  icon: "🎬", color: "#f43f5e", grad: ["#e11d48", "#4c1d95"], unit: "dk",    activeVerb: "İzliyorum", metaLabel: "Yönetmen / Yer",   metaPlaceholder: "Yönetmen veya platform..." },
    series: { label: "Diziler",  singular: "Dizi",  icon: "📺", color: "#a855f7", grad: ["#9333ea", "#1e3a8a"], unit: "bölüm", activeVerb: "İzliyorum", metaLabel: "Platform / Sezon", metaPlaceholder: "Netflix, HBO, 2. Sezon..." },
    anime:  { label: "Animeler", singular: "Anime", icon: "🌸", color: "#ec4899", grad: ["#db2777", "#3b0764"], unit: "bölüm", activeVerb: "İzliyorum", metaLabel: "Stüdyo / Sezon",   metaPlaceholder: "Madhouse, MAPPA..." },
    manga:   { label: "Mangalar", singular: "Manga",   icon: "🗯️", color: "#f59e0b", grad: ["#d97706", "#7c2d12"], unit: "bölüm", activeVerb: "Okuyorum",  metaLabel: "Yazar / Çizer",    metaPlaceholder: "Takehiko Inoue, Kentaro Miura..." },
    book:    { label: "Kitaplar", singular: "Kitap",   icon: "📚", color: "#10b981", grad: ["#059669", "#064e3b"], unit: "sayfa", activeVerb: "Okuyorum",  metaLabel: "Yazar / Yayınevi", metaPlaceholder: "Frank Herbert, İthaki..." },
    youtube: { label: "YouTube",  singular: "YouTube", icon: "▶️", color: "#ef4444", grad: ["#dc2626", "#450a0a"], unit: "dk",    activeVerb: "İzliyorum", metaLabel: "Kanal",            metaPlaceholder: "Kanal adı..." },
  };

  const CLASSIC_CATEGORIES = ["game", "movie", "series", "anime", "manga", "book"];

  const STATUS_META = {
    in_progress: { label: "Devam Ediyor", icon: "⚡" },
    completed:   { label: "Bitirdim",     icon: "✅" },
    planned:     { label: "Planlıyorum",  icon: "📌" },
    on_hold:     { label: "Beklemede",    icon: "⏸️" },
    dropped:     { label: "Bıraktım",     icon: "❌" },
  };

  const MONTHS_TR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];

  const DEFAULT_TIERS = [
    { id: "S", label: "S", color: "#ff595e" },
    { id: "A", label: "A", color: "#ff924c" },
    { id: "B", label: "B", color: "#ffca3a" },
    { id: "C", label: "C", color: "#8ac926" },
    { id: "D", label: "D", color: "#1982c4" },
    { id: "F", label: "F", color: "#8b5cf6" },
  ];

  const EXTRA_TIER_COLORS = ["#ec4899", "#14b8a6", "#f97316", "#64748b", "#ef4444", "#22c55e"];

  const AWARD_TEMPLATES = {
    mixed: [
      { icon: "🏆", title: "Yılın En İyisi (Genel)" },
      { icon: "🎮", title: "Yılın Oyunu (GOTY)" },
      { icon: "🎬", title: "Yılın Filmi" },
      { icon: "📺", title: "Yılın Dizisi" },
      { icon: "🌸", title: "Yılın Animesi" },
      { icon: "🗯️", title: "Yılın Mangası" },
      { icon: "📚", title: "Yılın Kitabı" },
      { icon: "💎", title: "Yılın Gizli Hazinesi" },
    ],
    game_awards: [
      { icon: "🏆", title: "Yılın Oyunu (GOTY)" },
      { icon: "📖", title: "En İyi Hikaye / Anlatım" },
      { icon: "🎨", title: "En İyi Sanat Yönetimi" },
      { icon: "🎵", title: "En İyi Müzik / Soundtrack" },
      { icon: "⚔️", title: "En İyi Aksiyon / Oynanış" },
      { icon: "👑", title: "En İyi Boss / Unutulmaz An" },
      { icon: "💎", title: "En İyi Bağımsız (Indie) Oyun" },
      { icon: "🔥", title: "En Çok Saat Gömdüğüm Oyun" },
    ],
    anime_manga: [
      { icon: "👑", title: "Yılın Animesi" },
      { icon: "🗯️", title: "Yılın Mangası" },
      { icon: "🎨", title: "En İyi Animasyon / Çizim" },
      { icon: "🎵", title: "En İyi Opening / OST" },
      { icon: "⚔️", title: "En İyi Dövüş Sahnesi" },
      { icon: "😭", title: "En Duygusal Bölüm / Final" },
    ],
    fun_personal: [
      { icon: "🤯", title: "En Büyük Sürpriz / Plot Twist" },
      { icon: "😭", title: "En Çok Duygulandıran" },
      { icon: "😂", title: "En Çok Güldüren" },
      { icon: "🔥", title: "Başından Kalkamadığım Yapım" },
      { icon: "💎", title: "Beklediğimden Çok Daha İyi Çıkan" },
      { icon: "💔", title: "Yılın Hayal Kırıklığı" },
    ],
  };

  const state = {
    entries: [],
    currentView: "dashboard",
    libraryCategory: "all",
    libraryStatus: "all",
    libraryYear: "all",
    librarySort: "updated_desc",
    libraryFavOnly: false,
    libraryMode: "grid", // grid | table
    searchQuery: "",

    // Tier list state
    tierYear: String(new Date().getFullYear()),
    tierCategory: "all",
    tierScope: "completed",
    tierTitle: "",
    tiers: structuredClone(DEFAULT_TIERS),
    placements: {},
    tierSaveTimer: null,
    dragEntryId: null,

    // Stats state
    statsYear: String(new Date().getFullYear()),

    // Personal Awards state
    awardsListKey: `year:${new Date().getFullYear()}`,
    awardsCustomLists: [],
    awardsTitle: "",
    awardsSubtitle: "",
    awardsItems: [],
    awardsSaveTimer: null,
    editingAwardId: null,
    awardModalMode: "winner", // winner | nominees
    awardDraftWinnerId: null,
    awardDraftNomineeIds: [],

    // Modal state
    modalCategory: "game",
    editingId: null,

    // Search engines per category (Issue #3)
    searchEngines: {},
    defaultSearchEngines: {},
    settingsSeCategory: "game",

    // Episode Rating & Heatmap state
    epEntry: null,
    epList: [],
    epStats: null,
    epViewMode: "heatmap", // heatmap | list
    epSelectedKey: null,   // "season:episode_number"
    epSettings: {
      fetch_titles: true,
      fetch_dates_runtime: true,
      fetch_filler: true,
      tmdb_api_key: "",
      tmdb_language: "tr-TR",
    },

    // YouTube Archive state
    ytSearch: "",
    ytTag: "all",
    ytYear: "all",
    ytSort: "updated_desc",
    ytFavOnly: false,
    editingYtId: null,

    // GIF Vault state
    gifs: [],
    gifSearch: "",
    gifTag: "all",
    gifFavOnly: false,
    gifPerfMode: localStorage.getItem("medya_gif_perf") === "1",
    editingGifId: null,
  };

  /* -------------------- Helpers -------------------- */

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
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function formatDateTR(iso) {
    if (!iso) return "";
    const parts = iso.split("-");
    if (parts.length !== 3) return iso;
    const mIdx = parseInt(parts[1], 10) - 1;
    const mName = MONTHS_TR[mIdx] || parts[1];
    return `${parseInt(parts[2], 10)} ${mName} ${parts[0]}`;
  }

  function calcDaysBetween(startIso, endIso) {
    if (!startIso || !endIso) return null;
    const s = new Date(startIso + "T00:00:00");
    const e = new Date(endIso + "T00:00:00");
    if (isNaN(s) || isNaN(e) || e < s) return null;
    const days = Math.round((e - s) / 86400000) + 1;
    return days;
  }

  function entryYear(entry) {
    if (entry.end_date && entry.end_date.length >= 4) return entry.end_date.slice(0, 4);
    if (entry.start_date && entry.start_date.length >= 4) return entry.start_date.slice(0, 4);
    if (entry.created_at && entry.created_at.length >= 4) return entry.created_at.slice(0, 4);
    return String(new Date().getFullYear());
  }

  function formatNumber(n) {
    const num = Number(n) || 0;
    return Number.isInteger(num) ? String(num) : num.toFixed(1).replace(/\.0$/, "");
  }

  function getStatusLabel(status, category) {
    if (status === "in_progress" && CATEGORIES[category]) {
      return CATEGORIES[category].activeVerb;
    }
    return STATUS_META[status]?.label || status;
  }

  function getInitials(title) {
    const words = String(title || "?").trim().split(/\s+/).filter(Boolean);
    if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
  }

  function hashTitle(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) {
      h = ((h << 5) - h + str.charCodeAt(i)) | 0;
    }
    return Math.abs(h);
  }

  function posterGradient(entry) {
    const cat = CATEGORIES[entry.category] || CATEGORIES.game;
    const angle = 125 + (hashTitle(entry.title) % 55);
    return `linear-gradient(${angle}deg, ${cat.grad[0]}, ${cat.grad[1]})`;
  }

  function resolveCoverSrc(coverUrl) {
    if (!coverUrl) return "";
    if (coverUrl.startsWith("/api/") || coverUrl.startsWith("data:")) return coverUrl;
    return `/api/image-proxy?url=${encodeURIComponent(coverUrl)}`;
  }

  function renderPosterHtml(entry, compact = false) {
    const cat = CATEGORIES[entry.category] || CATEGORIES.game;
    if (entry.cover_url) {
      return `<img src="${esc(resolveCoverSrc(entry.cover_url))}" alt="${esc(entry.title)}" loading="lazy" onerror="this.style.display='none';this.nextElementSibling.style.display='flex';" />
              <div class="gen-poster" style="display:none;background:${posterGradient(entry)}">
                <div class="gen-poster-top"><span>${cat.icon}</span></div>
                ${compact ? "" : `<div class="gen-poster-initials">${esc(getInitials(entry.title))}</div>`}
                <div class="gen-poster-title">${esc(entry.title)}</div>
              </div>`;
    }
    return `<div class="gen-poster" style="background:${posterGradient(entry)}">
              <div class="gen-poster-top"><span>${cat.icon}</span></div>
              ${compact ? "" : `<div class="gen-poster-initials">${esc(getInitials(entry.title))}</div>`}
              <div class="gen-poster-title">${esc(entry.title)}</div>
            </div>`;
  }

  function toast(msg, type = "info") {
    const wrap = $("#toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(6px)";
      el.style.transition = "all 0.2s";
      setTimeout(() => el.remove(), 220);
    }, 2800);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  /* -------------------- Data Loading -------------------- */

  async function loadSearchEngines() {
    try {
      const data = await api("/api/settings/search-engines");
      state.searchEngines = data.search_engines || {};
      state.defaultSearchEngines = data.defaults || {};
    } catch {
      // Keep existing state if offline/error
    }
  }

  function buildSearchUrl(template, query) {
    const encoded = encodeURIComponent(String(query || "").trim());
    if (/%s/i.test(template)) {
      return template.replace(/%s/gi, encoded);
    }
    return template + encoded;
  }

  async function openExternalSearch(engine, title) {
    const q = String(title || "").trim();
    if (!q) {
      toast("Aramak için önce bir isim gir.", "error");
      return;
    }
    const url = buildSearchUrl(engine.url, q);
    try {
      await api("/api/open-external", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      toast(`${engine.name} açılıyor...`, "info");
    } catch {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  function getEnginesForCategory(cat) {
    return state.searchEngines[cat] || [];
  }

  function showSearchPopoverForEntry(entry, x, y) {
    const engines = getEnginesForCategory(entry.category);
    if (!engines.length) {
      toast(`${CATEGORIES[entry.category]?.label || "Bu kategori"} için arama motoru tanımlı değil. Ayarlardan ekleyebilirsin.`, "info");
      state.settingsSeCategory = entry.category;
      switchView("settings");
      return;
    }
    if (engines.length === 1) {
      openExternalSearch(engines[0], entry.title);
      return;
    }

    const pop = $("#searchEnginePopover");
    $("#sepTitle").textContent = `🔎 ${entry.title}`;
    $("#sepCustomizeBtn").dataset.cat = entry.category;
    $("#sepList").innerHTML = engines.map((eng, idx) => `
      <button type="button" class="sep-btn" data-sep-idx="${idx}">
        <span>${esc(eng.name)}</span>
        <span style="font-size:11px;color:var(--text-dim)">↗</span>
      </button>`).join("");

    pop.style.display = "block";
    const pw = pop.offsetWidth || 240;
    const ph = pop.offsetHeight || 140;
    const left = Math.min(window.innerWidth - pw - 12, Math.max(12, x + 8));
    const top = Math.min(window.innerHeight - ph - 12, Math.max(12, y + 8));
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;

    pop.querySelectorAll("[data-sep-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const eng = engines[Number(btn.dataset.sepIdx)];
        hideSearchPopover();
        if (eng) openExternalSearch(eng, entry.title);
      });
    });
  }

  function hideSearchPopover() {
    $("#searchEnginePopover").style.display = "none";
  }

  function renderModalSearchStrip() {
    const wrap = $("#modalSearchStrip");
    if (!wrap) return;
    const title = $("#fTitle").value.trim();
    const engines = getEnginesForCategory(state.modalCategory);
    if (!title || !engines.length) {
      wrap.innerHTML = "";
      return;
    }
    wrap.innerHTML = engines.map((eng, idx) =>
      `<button type="button" class="se-chip-btn" data-modal-se-idx="${idx}" title="${esc(buildSearchUrl(eng.url, title))}">🔎 ${esc(eng.name)} ↗</button>`
    ).join("");
    wrap.querySelectorAll("[data-modal-se-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const eng = engines[Number(btn.dataset.modalSeIdx)];
        if (eng) openExternalSearch(eng, $("#fTitle").value.trim());
      });
    });
  }

  async function loadEntries() {
    const data = await api("/api/entries");
    state.entries = data.entries || [];
    updateSidebarBadges();
    populateYearSelects();
    renderCurrentView();
  }

  function updateSidebarBadges() {
    const classicTotal = state.entries.filter((e) => e.category !== "youtube").length;
    $("#badge-all").textContent = classicTotal;
    for (const cat of Object.keys(CATEGORIES)) {
      const count = state.entries.filter((e) => e.category === cat).length;
      const el = $(`#badge-${cat}`);
      if (el) el.textContent = count;
    }
    const gEl = $("#badge-gifs");
    if (gEl) gEl.textContent = state.gifs.length;
  }

  function getAvailableYears() {
    const curYear = String(new Date().getFullYear());
    const years = new Set([curYear]);
    for (const e of state.entries) {
      years.add(entryYear(e));
    }
    return Array.from(years).sort((a, b) => b.localeCompare(a));
  }

  function populateYearSelects() {
    const years = getAvailableYears();

    // Library year filter
    const libSel = $("#filterYear");
    const prevLib = state.libraryYear;
    libSel.innerHTML = `<option value="all">Tüm Yıllar</option>` +
      years.map((y) => `<option value="${y}">${y}</option>`).join("");
    libSel.value = years.includes(prevLib) || prevLib === "all" ? prevLib : "all";

    // Tier list year filter
    const tierSel = $("#tierYear");
    const prevTier = state.tierYear;
    tierSel.innerHTML = years.map((y) => `<option value="${y}">${y} Yılı</option>`).join("") +
      `<option value="all">Tüm Yıllar</option>`;
    tierSel.value = years.includes(prevTier) || prevTier === "all" ? prevTier : years[0];
    state.tierYear = tierSel.value;

    // Stats year filter
    const statsSel = $("#statsYearSelect");
    const prevStats = state.statsYear;
    statsSel.innerHTML = years.map((y) => `<option value="${y}">${y} Yılı</option>`).join("") +
      `<option value="all">Tüm Zamanlar</option>`;
    statsSel.value = years.includes(prevStats) || prevStats === "all" ? prevStats : years[0];
    state.statsYear = statsSel.value;

    // YouTube year filter
    const ytYearSel = $("#ytYearFilter");
    if (ytYearSel) {
      const prevYt = state.ytYear;
      ytYearSel.innerHTML = `<option value="all">Tüm Yıllar</option>` +
        years.map((y) => `<option value="${y}">${y}</option>`).join("");
      ytYearSel.value = years.includes(prevYt) || prevYt === "all" ? prevYt : "all";
    }
  }

  /* -------------------- Navigation -------------------- */

  function switchView(view, category = null) {
    state.currentView = view;
    if (view === "library" && category !== null) {
      state.libraryCategory = category;
    }

    $$(".view").forEach((v) => v.classList.remove("active"));
    const activeSection = $(`#view-${view}`);
    if (activeSection) activeSection.classList.add("active");

    $$(".sidebar .nav-item").forEach((btn) => {
      const btnView = btn.dataset.view;
      const btnCat = btn.dataset.cat;
      let match = btnView === view;
      if (view === "library") {
        match = btnView === "library" && btnCat === state.libraryCategory;
      }
      btn.classList.toggle("active", match);
    });

    // Update topbar title
    const titleEl = $("#pageTitle");
    const subEl = $("#pageSubtitle");
    if (view === "dashboard") {
      titleEl.textContent = "Genel Bakış";
      subEl.textContent = "Oyun, film, dizi, anime, manga ve kitap yolculuğun";
    } else if (view === "library") {
      if (state.libraryCategory === "all") {
        titleEl.textContent = "Tüm Kütüphane";
        subEl.textContent = "Tüm kategorilerdeki kayıtların, tarihlerin ve notların";
      } else {
        const c = CATEGORIES[state.libraryCategory];
        titleEl.textContent = `${c.icon} ${c.label}`;
        subEl.textContent = `${c.label} kategorisindeki kayıtların ve notların`;
      }
    } else if (view === "tierlist") {
      titleEl.textContent = "🏆 Yıl Sonu Tier List";
      subEl.textContent = "Yıl boyunca bitirdiklerini S'den F'ye sırala ve görsel olarak kaydet";
    } else if (view === "awards") {
      titleEl.textContent = "🎖️ Yılın Ödülleri";
      subEl.textContent = "The Game Awards tarzında kendi başlıklarını oluştur ve yılın kazananlarını taçlandır";
    } else if (view === "youtube") {
      titleEl.textContent = "▶️ YouTube Arşivi";
      subEl.textContent = "Beğendiğin videoları HD thumbnail, puan, etiket ve zaman damgalı notlarla sakla";
    } else if (view === "gifs") {
      titleEl.textContent = "🎞️ GIF Kasası";
      subEl.textContent = "Favori GIF'lerini yerelde sakla, etiketle, tek tıkla kopyala veya indir";
    } else if (view === "stats") {
      titleEl.textContent = "📊 Yıl Özeti & İstatistikler";
      subEl.textContent = "Aylık tempo, harcanan süreler ve yılın en iyileri";
    } else if (view === "settings") {
      titleEl.textContent = "⚙️ Yedekleme & Ayarlar";
      subEl.textContent = "Veritabanı yedekleme, içe/dışa aktarma ve uygulama kontrolleri";
    }

    $("#sidebar").classList.remove("open");
    renderCurrentView();
  }

  function renderCurrentView() {
    if (state.currentView === "dashboard") renderDashboard();
    else if (state.currentView === "library") renderLibrary();
    else if (state.currentView === "tierlist") loadAndRenderTierList();
    else if (state.currentView === "awards") loadAndRenderAwards();
    else if (state.currentView === "youtube") renderYoutubeView();
    else if (state.currentView === "gifs") renderGifsView();
    else if (state.currentView === "stats") renderStats();
    else if (state.currentView === "settings") {
      renderSearchEnginesSettings();
      loadMalSyncStatus();
      loadEpisodeSettings();
    }
  }

  /* -------------------- Dashboard View -------------------- */

  function renderDashboard() {
    const curYear = String(new Date().getFullYear());
    const total = state.entries.length;
    const completed = state.entries.filter((e) => e.status === "completed");
    const active = state.entries.filter((e) => e.status === "in_progress");
    const thisYearCompleted = completed.filter((e) => entryYear(e) === curYear);
    const rated = state.entries.filter((e) => e.rating > 0);
    const avgRating = rated.length
      ? (rated.reduce((acc, e) => acc + e.rating, 0) / rated.length).toFixed(1)
      : "—";

    $("#dashboardKpis").innerHTML = `
      <div class="kpi-card" style="--kpi-color:#38bdf8">
        <div class="kpi-label"><span>Toplam Kayıt</span><span>🗂️</span></div>
        <div class="kpi-value">${total}</div>
        <div class="kpi-foot">${state.entries.filter((e) => e.favorite).length} favori yapım</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#10b981">
        <div class="kpi-label"><span>Bitirilenler</span><span>✅</span></div>
        <div class="kpi-value">${completed.length}</div>
        <div class="kpi-foot">${curYear} yılında ${thisYearCompleted.length} yapım bitti</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#a855f7">
        <div class="kpi-label"><span>Şu An Devam Eden</span><span>⚡</span></div>
        <div class="kpi-value">${active.length}</div>
        <div class="kpi-foot">${state.entries.filter((e) => e.status === "planned").length} planlanan sırada</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#facc15">
        <div class="kpi-label"><span>Ortalama Puan</span><span>⭐</span></div>
        <div class="kpi-value">${avgRating}</div>
        <div class="kpi-foot">${rated.length} puanlanmış kayıt</div>
      </div>
    `;

    // Active List
    const activeWrap = $("#dashboardActiveList");
    if (!active.length) {
      activeWrap.innerHTML = `
        <div class="empty-state" style="padding:28px 16px">
          <div class="empty-icon">🎮</div>
          <h3>Şu an devam eden kayıt yok</h3>
          <p>Oynadığın bir oyun, izlediğin bir dizi/anime ya da okuduğun bir kitabı ekleyerek başla.</p>
          <div class="empty-actions">
            <button class="btn-primary btn-sm" id="dashEmptyAdd">+ Yeni Kayıt Ekle</button>
            ${total === 0 ? `<button class="btn-secondary btn-sm" id="dashEmptySeed">✨ Örnek Verilerle Dene</button>` : ""}
          </div>
        </div>`;
      $("#dashEmptyAdd")?.addEventListener("click", () => openEntryModal());
      $("#dashEmptySeed")?.addEventListener("click", seedSampleData);
    } else {
      activeWrap.innerHTML = active.slice(0, 6).map((e) => {
        const cat = CATEGORIES[e.category];
        const pct = e.progress_total > 0 ? Math.min(100, Math.round((e.progress_current / e.progress_total) * 100)) : 0;
        const progTxt = e.progress_total > 0
          ? `${formatNumber(e.progress_current)} / ${formatNumber(e.progress_total)} ${esc(e.progress_unit)}`
          : `${formatNumber(e.progress_current)} ${esc(e.progress_unit)}`;
        return `
          <div class="mini-row" data-open-id="${e.id}">
            <div class="mini-cover">${renderPosterHtml(e, true)}</div>
            <div class="mini-info">
              <div class="mini-title">${esc(e.title)}</div>
              <div class="mini-meta">
                <span style="color:${cat.color}">${cat.icon} ${cat.singular}</span>
                <span>•</span>
                <span>${progTxt}</span>
                ${e.start_date ? `<span>• Başlangıç: ${formatDateTR(e.start_date)}</span>` : ""}
              </div>
              ${e.progress_total > 0 ? `<div class="prog-bar-wrap"><div class="prog-bar-fill" style="width:${pct}%"></div></div>` : ""}
            </div>
            <div class="mini-actions">
              <button class="btn-secondary btn-xs" data-search-id="${e.id}" title="Arama motorunda ara">🔎</button>
              <button class="btn-secondary btn-xs" data-inc-id="${e.id}" title="İlerlemeyi +1 artır">+1</button>
              <button class="btn-secondary btn-xs" data-done-id="${e.id}" title="Bugün bitirdi olarak işaretle">✅</button>
            </div>
          </div>`;
      }).join("");
    }

    // Recent Completed
    const recentWrap = $("#dashboardRecentList");
    const recentCompleted = [...completed].sort((a, b) =>
      (b.end_date || b.updated_at).localeCompare(a.end_date || a.updated_at)
    );
    if (!recentCompleted.length) {
      recentWrap.innerHTML = `<div class="empty-state" style="padding:28px 16px"><p>Henüz bitirilen kayıt yok. Bitirdiklerin burada listelenir ve yıl sonu Tier List'e hazır olur.</p></div>`;
    } else {
      recentWrap.innerHTML = recentCompleted.slice(0, 6).map((e) => {
        const cat = CATEGORIES[e.category];
        const days = calcDaysBetween(e.start_date, e.end_date);
        return `
          <div class="mini-row" data-open-id="${e.id}">
            <div class="mini-cover">${renderPosterHtml(e, true)}</div>
            <div class="mini-info">
              <div class="mini-title">${esc(e.title)}</div>
              <div class="mini-meta">
                <span style="color:${cat.color}">${cat.icon} ${cat.singular}</span>
                ${e.end_date ? `<span>• Bitiş: ${formatDateTR(e.end_date)}</span>` : ""}
                ${days ? `<span>(${days} gün)</span>` : ""}
              </div>
            </div>
            <div class="mini-actions">
              ${e.rating > 0 ? `<span class="rating-badge">★ ${formatNumber(e.rating)}</span>` : ""}
              <button class="btn-secondary btn-xs" data-search-id="${e.id}" title="Arama motorunda ara">🔎</button>
            </div>
          </div>`;
      }).join("");
    }

    // Category Overview Grid (6 classic media categories)
    $("#dashboardCatGrid").innerHTML = CLASSIC_CATEGORIES.map((key) => {
      const cat = CATEGORIES[key];
      const items = state.entries.filter((e) => e.category === key);
      const doneCount = items.filter((e) => e.status === "completed").length;
      const actCount = items.filter((e) => e.status === "in_progress").length;
      return `
        <div class="cat-stat-card" style="--cat-c:${cat.color}" data-goto-cat="${key}">
          <div class="cat-stat-top">
            <span class="cat-stat-name">${cat.icon} ${cat.label}</span>
            <span class="cat-stat-total">${items.length}</span>
          </div>
          <div class="cat-stat-nums">
            <span>✅ ${doneCount} bitti</span>
            <span>⚡ ${actCount} devam</span>
          </div>
        </div>`;
    }).join("");
  }

  /* -------------------- Library View -------------------- */

  function getFilteredLibraryEntries() {
    const q = state.searchQuery.trim().toLowerCase();
    let list = state.entries.filter((e) => {
      if (state.libraryCategory === "all" && e.category === "youtube") return false;
      if (state.libraryCategory !== "all" && e.category !== state.libraryCategory) return false;
      if (state.libraryStatus !== "all" && e.status !== state.libraryStatus) return false;
      if (state.libraryYear !== "all" && entryYear(e) !== state.libraryYear) return false;
      if (state.libraryFavOnly && !e.favorite) return false;
      if (q) {
        const hay = `${e.title} ${e.notes} ${e.platform_meta}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sort = state.librarySort;
    list.sort((a, b) => {
      if (sort === "end_desc") return (b.end_date || "").localeCompare(a.end_date || "") || b.id - a.id;
      if (sort === "start_desc") return (b.start_date || "").localeCompare(a.start_date || "") || b.id - a.id;
      if (sort === "rating_desc") return (b.rating - a.rating) || b.id - a.id;
      if (sort === "title_asc") return a.title.localeCompare(b.title, "tr");
      if (sort === "progress_desc") return (b.progress_current - a.progress_current) || b.id - a.id;
      return (b.updated_at || "").localeCompare(a.updated_at || "") || b.id - a.id;
    });

    return list;
  }

  function renderLibrary() {
    // Sync filter UI
    $$("#statusPills .pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.status === state.libraryStatus);
    });
    $("#filterYear").value = state.libraryYear;
    $("#filterSort").value = state.librarySort;
    $("#filterFav").checked = state.libraryFavOnly;
    $$(".vt-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === state.libraryMode));

    const items = getFilteredLibraryEntries();
    $("#libraryCountText").textContent = `${items.length} kayıt gösteriliyor`;
    const hasFilter =
      state.libraryStatus !== "all" ||
      state.libraryYear !== "all" ||
      state.libraryFavOnly ||
      state.searchQuery.trim() !== "";
    $("#btnClearFilters").style.display = hasFilter ? "inline-flex" : "none";

    const container = $("#libraryContainer");
    if (!items.length) {
      container.className = "media-grid";
      container.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">${state.libraryCategory === "all" ? "🗂️" : CATEGORIES[state.libraryCategory].icon}</div>
          <h3>${hasFilter ? "Filtrelere uygun kayıt bulunamadı" : "Bu bölüm henüz boş"}</h3>
          <p>${hasFilter ? "Arama kelimesini veya filtreleri temizleyip tekrar deneyebilirsin." : "Yeni bir kayıt ekleyerek başlangıç-bitiş tarihlerini ve notlarını tutmaya başla."}</p>
          <div class="empty-actions">
            <button class="btn-primary" id="libEmptyAdd">+ Yeni Kayıt Ekle</button>
            ${state.entries.length === 0 ? `<button class="btn-secondary" id="libEmptySeed">✨ Örnek Verilerle Dene</button>` : ""}
          </div>
        </div>`;
      $("#libEmptyAdd")?.addEventListener("click", () => {
        openEntryModal(null, state.libraryCategory === "all" ? "game" : state.libraryCategory);
      });
      $("#libEmptySeed")?.addEventListener("click", seedSampleData);
      return;
    }

    if (state.libraryMode === "table") {
      container.className = "media-table-wrap";
      container.innerHTML = `
        <table class="media-table">
          <thead>
            <tr>
              <th>İsim</th>
              <th>Kategori</th>
              <th>Durum</th>
              <th>Başlangıç</th>
              <th>Bitiş</th>
              <th>Süre / İlerleme</th>
              <th>Puan</th>
              <th>Ara</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((e) => {
              const cat = CATEGORIES[e.category];
              const prog = e.progress_total > 0
                ? `${formatNumber(e.progress_current)} / ${formatNumber(e.progress_total)} ${esc(e.progress_unit)}`
                : (e.progress_current > 0 ? `${formatNumber(e.progress_current)} ${esc(e.progress_unit)}` : "—");
              const days = calcDaysBetween(e.start_date, e.end_date);
              return `
                <tr data-open-id="${e.id}">
                  <td>
                    <div class="tbl-title-cell">
                      <div class="tbl-thumb">${renderPosterHtml(e, true)}</div>
                      <div>
                        <div style="font-weight:700">${e.favorite ? "★ " : ""}${esc(e.title)}</div>
                        ${e.platform_meta ? `<div style="font-size:11.5px;color:var(--text-dim)">${esc(e.platform_meta)}</div>` : ""}
                      </div>
                    </div>
                  </td>
                  <td><span class="cat-tag" style="border-color:${cat.color}55">${cat.icon} ${cat.singular}</span></td>
                  <td><span class="poster-status-bar status-${e.status}" style="position:static">${getStatusLabel(e.status, e.category)}</span></td>
                  <td style="color:var(--text-muted)">${formatDateTR(e.start_date) || "—"}</td>
                  <td style="color:var(--text-muted)">${formatDateTR(e.end_date) || "—"}${days ? ` <small style="color:var(--text-dim)">(${days}g)</small>` : ""}</td>
                  <td>${prog}</td>
                  <td>${e.rating > 0 ? `<span class="rating-badge">★ ${formatNumber(e.rating)}</span>` : "—"}</td>
                  <td>
                    <div style="display:flex;gap:4px">
                      ${["series", "anime"].includes(e.category) ? `<button class="btn-secondary btn-xs" data-ep-id="${e.id}" title="Bölümleri Puanla (Isı Haritası)">📊</button>` : ""}
                      <button class="btn-secondary btn-xs" data-search-id="${e.id}" title="Özel arama motorunda ara">🔎</button>
                    </div>
                  </td>
                </tr>`;
            }).join("")}
          </tbody>
        </table>`;
      return;
    }

    // Poster Grid Mode
    container.className = "media-grid";
    container.innerHTML = items.map((e) => {
      const cat = CATEGORIES[e.category];
      const pct = e.progress_total > 0 ? Math.min(100, Math.round((e.progress_current / e.progress_total) * 100)) : 0;
      const dateStr = e.start_date && e.end_date
        ? `${formatDateTR(e.start_date)} → ${formatDateTR(e.end_date)}`
        : e.end_date
          ? `Bitiş: ${formatDateTR(e.end_date)}`
          : e.start_date
            ? `Başlangıç: ${formatDateTR(e.start_date)}`
            : "Tarih eklenmedi";
      const days = calcDaysBetween(e.start_date, e.end_date);
      const progText = e.progress_total > 0
        ? `${formatNumber(e.progress_current)} / ${formatNumber(e.progress_total)} ${esc(e.progress_unit)}`
        : (e.progress_current > 0 ? `${formatNumber(e.progress_current)} ${esc(e.progress_unit)}` : "");

      return `
        <article class="media-card" style="--card-accent:${cat.color}" data-open-id="${e.id}">
          <div class="card-poster">
            ${renderPosterHtml(e)}
            <div class="poster-badges-top">
              <span class="cat-tag">${cat.icon} ${cat.singular}</span>
              ${e.rating > 0 ? `<span class="rating-badge">★ ${formatNumber(e.rating)}</span>` : ""}
            </div>
            <span class="poster-status-bar status-${e.status}">${getStatusLabel(e.status, e.category)}</span>
            ${["series", "anime"].includes(e.category) ? `<button class="poster-ep-btn" data-ep-id="${e.id}" title="Bölümleri Puanla (Isı Haritası)">📊${e.episode_avg_rating > 0 ? ` ${formatNumber(e.episode_avg_rating)}` : ""}</button>` : ""}
            <button class="poster-search-btn" data-search-id="${e.id}" title="Dışarıda Ara">🔎</button>
            <button class="poster-fav-btn ${e.favorite ? "is-fav" : ""}" data-fav-id="${e.id}" title="Favori">★</button>
          </div>
          <div class="card-body">
            <div class="card-title">${esc(e.title)}</div>
            <div class="card-dates">
              <span>📅 ${dateStr}</span>
              ${days ? `<span style="color:var(--accent)">(${days}g)</span>` : ""}
            </div>
            ${progText ? `
              <div class="card-progress-row">
                <span>⏱️ ${progText}</span>
                ${e.progress_total > 0 ? `<span>%${pct}</span>` : ""}
              </div>
              ${e.progress_total > 0 ? `<div class="prog-bar-wrap" style="margin-top:2px"><div class="prog-bar-fill" style="width:${pct}%;background:${cat.color}"></div></div>` : ""}
            ` : ""}
            ${e.notes ? `<div class="card-note-preview">${esc(e.notes)}</div>` : ""}
          </div>
        </article>`;
    }).join("");
  }

  /* -------------------- Add / Edit Entry Modal -------------------- */

  function setModalCategory(catKey) {
    state.modalCategory = catKey;
    const cat = CATEGORIES[catKey] || CATEGORIES.game;
    $$("#categoryPicker .cat-chip").forEach((c) => c.classList.toggle("active", c.dataset.cat === catKey));
    $("#labelPlatform").textContent = cat.metaLabel;
    $("#fPlatform").placeholder = cat.metaPlaceholder;
    if (!$("#fProgUnit").dataset.userEdited) {
      $("#fProgUnit").value = cat.unit;
    }
    $("#coverPlaceholder .cover-ph-icon").textContent = cat.icon;
    renderModalSearchStrip();
  }

  function updateCoverPreview(url) {
    const img = $("#coverPreviewImg");
    const ph = $("#coverPlaceholder");
    if (url) {
      img.src = resolveCoverSrc(url);
      img.style.display = "block";
      ph.style.display = "none";
      img.onerror = () => {
        img.style.display = "none";
        ph.style.display = "flex";
      };
    } else {
      img.src = "";
      img.style.display = "none";
      ph.style.display = "flex";
    }
  }

  function updateRatingDisplay(val) {
    const n = parseFloat(val) || 0;
    $("#ratingValueDisplay").textContent = n > 0 ? `★ ${formatNumber(n)} / 10` : "Puansız";
  }

  function openEntryModal(entry = null, defaultCat = null) {
    if (entry && entry.category === "youtube") {
      openYoutubeModal(entry);
      return;
    }
    state.editingId = entry ? entry.id : null;
    $("#entryForm").reset();
    $("#onlineResults").innerHTML = "";
    $("#onlineSearchInput").value = "";
    $("#fProgUnit").dataset.userEdited = "";

    const catKey = entry ? entry.category : (defaultCat || (state.libraryCategory !== "all" ? state.libraryCategory : "game"));
    setModalCategory(catKey);

    if (entry) {
      $("#modalTitle").textContent = "Kaydı Düzenle";
      $("#fId").value = entry.id;
      $("#fTitle").value = entry.title;
      $("#fStatus").value = entry.status;
      $("#fPlatform").value = entry.platform_meta || "";
      $("#fStartDate").value = entry.start_date || "";
      $("#fEndDate").value = entry.end_date || "";
      $("#fProgCurrent").value = entry.progress_current || "";
      $("#fProgTotal").value = entry.progress_total || "";
      $("#fProgUnit").value = entry.progress_unit || CATEGORIES[catKey].unit;
      $("#fProgUnit").dataset.userEdited = "1";
      $("#fRating").value = entry.rating || 0;
      updateRatingDisplay(entry.rating || 0);
      $("#fFavorite").checked = Boolean(entry.favorite);
      $("#fNotes").value = entry.notes || "";
      $("#fCoverUrl").value = entry.cover_url || "";
      updateCoverPreview(entry.cover_url || "");
      $("#btnDeleteEntry").style.display = "inline-flex";
      $("#btnOpenEpisodesFromEntry").style.display = ["series", "anime"].includes(entry.category) ? "inline-flex" : "none";
    } else {
      $("#modalTitle").textContent = "Yeni Kayıt Ekle";
      $("#fId").value = "";
      $("#fStatus").value = "in_progress";
      $("#fStartDate").value = todayStr();
      $("#fEndDate").value = "";
      $("#fProgUnit").value = CATEGORIES[catKey].unit;
      $("#fRating").value = 0;
      updateRatingDisplay(0);
      $("#fCoverUrl").value = "";
      updateCoverPreview("");
      $("#btnDeleteEntry").style.display = "none";
      $("#btnOpenEpisodesFromEntry").style.display = "none";
    }

    $("#entryModal").classList.add("open");
    $("#entryModal").setAttribute("aria-hidden", "false");
    renderModalSearchStrip();
    setTimeout(() => $("#fTitle").focus(), 40);
  }

  function closeEntryModal() {
    $("#entryModal").classList.remove("open");
    $("#entryModal").setAttribute("aria-hidden", "true");
    state.editingId = null;
  }

  async function saveEntryFromModal(ev) {
    ev.preventDefault();
    const payload = {
      title: $("#fTitle").value.trim(),
      category: state.modalCategory,
      status: $("#fStatus").value,
      platform_meta: $("#fPlatform").value.trim(),
      start_date: $("#fStartDate").value,
      end_date: $("#fEndDate").value,
      progress_current: parseFloat($("#fProgCurrent").value) || 0,
      progress_total: parseFloat($("#fProgTotal").value) || 0,
      progress_unit: $("#fProgUnit").value.trim() || CATEGORIES[state.modalCategory].unit,
      rating: parseFloat($("#fRating").value) || 0,
      favorite: $("#fFavorite").checked,
      notes: $("#fNotes").value.trim(),
      cover_url: $("#fCoverUrl").value.trim(),
    };

    if (!payload.title) {
      toast("Lütfen bir isim gir.", "error");
      return;
    }

    const btn = $("#btnSaveEntry");
    btn.disabled = true;
    try {
      if (state.editingId) {
        await api(`/api/entries/${state.editingId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        toast("Kayıt güncellendi ✓", "success");
      } else {
        await api("/api/entries", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        toast("Yeni kayıt eklendi ✓", "success");
      }
      closeEntryModal();
      await loadEntries();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  }

  async function deleteEditingEntry() {
    if (!state.editingId) return;
    const entry = state.entries.find((e) => e.id === state.editingId);
    if (!confirm(`"${entry?.title || "Bu kayıt"}" kalıcı olarak silinsin mi?`)) return;
    try {
      await api(`/api/entries/${state.editingId}`, { method: "DELETE" });
      toast("Kayıt silindi.", "info");
      closeEntryModal();
      await loadEntries();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function handleOnlineSearch() {
    const q = ($("#onlineSearchInput").value.trim() || $("#fTitle").value.trim());
    if (!q) {
      toast("Aramak için bir isim yaz.", "error");
      return;
    }
    const resWrap = $("#onlineResults");
    const btn = $("#btnOnlineSearch");
    btn.disabled = true;
    btn.textContent = "⏳ Aranıyor...";
    resWrap.innerHTML = `<div style="grid-column:1/-1;color:var(--text-muted);font-size:12px">İnternetten aranıyor...</div>`;

    try {
      const data = await api(`/api/search?category=${encodeURIComponent(state.modalCategory)}&q=${encodeURIComponent(q)}`);
      if (!data.online && data.error) {
        resWrap.innerHTML = `<div style="grid-column:1/-1;color:#fda4af;font-size:12px">⚠️ ${esc(data.error)}</div>`;
        return;
      }
      const list = data.results || [];
      if (!list.length) {
        resWrap.innerHTML = `<div style="grid-column:1/-1;color:var(--text-muted);font-size:12px">Sonuç bulunamadı. Farklı bir yazımla deneyebilir veya PC'den resim seçebilirsin.</div>`;
        return;
      }
      resWrap.innerHTML = list.map((r, idx) => {
        const ori = r.orientation === "vertical"
          ? `<span class="ori-badge ori-v">Dikey ✓</span>`
          : (r.orientation === "horizontal" ? `<span class="ori-badge ori-h">Yatay</span>` : "");
        const fb = (r.fallback_cover_urls && r.fallback_cover_urls[0]) || r.fallback_cover_url || "";
        return `
        <button type="button" class="online-item" data-oidx="${idx}">
          <div class="online-item-thumb">
            <img src="${esc(r.cover_url ? resolveCoverSrc(r.cover_url) : "")}" alt="" onerror="if(this.dataset.fb && this.src!==this.dataset.fb){this.src=this.dataset.fb;}" data-fb="${esc(fb ? resolveCoverSrc(fb) : "")}" />
          </div>
          <div class="online-item-info">
            <div class="online-item-title">${esc(r.title)}</div>
            <div class="online-item-sub">${esc(r.subtitle || "")}</div>
            ${ori}
          </div>
        </button>`;
      }).join("");

      resWrap.querySelectorAll(".online-item").forEach((el) => {
        el.addEventListener("click", async () => {
          const item = list[Number(el.dataset.oidx)];
          if (!item) return;
          $("#fTitle").value = item.title;
          renderModalSearchStrip();
          if (item.platform_meta && !$("#fPlatform").value.trim()) {
            $("#fPlatform").value = item.platform_meta;
          }
          if (item.progress_total > 0 && !$("#fProgTotal").value) {
            $("#fProgTotal").value = item.progress_total;
          }
          if (item.cover_url) {
            toast("Dikey kapak yerel önbelleğe kaydediliyor...", "info");
            try {
              const cached = await api("/api/covers/cache", {
                method: "POST",
                body: JSON.stringify({
                  url: item.cover_url,
                  fallback_url: item.fallback_cover_url || "",
                  fallback_urls: item.fallback_cover_urls || [],
                  prefer_vertical: true,
                }),
              });
              $("#fCoverUrl").value = cached.cover_url;
              updateCoverPreview(cached.cover_url);
              const label = cached.orientation === "vertical" ? "Dikey kapak kaydedildi ✓" : "Kapak kaydedildi ✓";
              toast(label, "success");
            } catch {
              $("#fCoverUrl").value = item.cover_url;
              updateCoverPreview(item.cover_url);
            }
          }
          resWrap.innerHTML = "";
        });
      });
    } catch (err) {
      resWrap.innerHTML = `<div style="grid-column:1/-1;color:#fda4af;font-size:12px">Hata: ${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
      btn.textContent = "🌐 Kapak Ara";
    }
  }

  async function uploadCoverFile(file) {
    if (!file || !file.type.startsWith("image/")) {
      toast("Lütfen geçerli bir görsel dosyası seç.", "error");
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await api("/api/covers/upload", {
          method: "POST",
          body: JSON.stringify({ data_url: reader.result }),
        });
        $("#fCoverUrl").value = res.cover_url;
        updateCoverPreview(res.cover_url);
        toast("Kapak görseli yüklendi ✓", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    reader.readAsDataURL(file);
  }

  /* -------------------- Episode Rating & SeriesGraph Heatmap -------------------- */

  const EP_QUICK_SCORES = [0, 3, 5, 6, 7, 7.5, 8, 8.5, 9, 9.5, 10];

  function epTierInfo(rating, watched) {
    const r = Number(rating) || 0;
    if (r >= 9.0) return { cls: "ep-tier-awesome", bg: "#38bdf8", fg: "#05101c", label: "Başyapıt" };
    if (r >= 8.0) return { cls: "ep-tier-great",   bg: "#10b981", fg: "#041510", label: "Çok İyi" };
    if (r >= 7.0) return { cls: "ep-tier-good",    bg: "#eab308", fg: "#161102", label: "İyi" };
    if (r >= 5.5) return { cls: "ep-tier-regular", bg: "#f97316", fg: "#180902", label: "Orta" };
    if (r > 0)    return { cls: "ep-tier-bad",     bg: "#ef4444", fg: "#ffffff", label: "Zayıf" };
    if (watched)  return { cls: "ep-tier-watched", bg: "#24334d", fg: "#cbd5e1", label: "İzlendi" };
    return { cls: "ep-tier-unwatched", bg: "#121a2b", fg: "#64748b", label: "İzlenmedi" };
  }

  function epKey(ep) {
    return `${ep.season}:${ep.episode_number}`;
  }

  async function openEpisodesModal(entryId) {
    try {
      await loadEpisodeSettings();
      const data = await api(`/api/entries/${entryId}/episodes`);
      state.epEntry = data.entry;
      state.epList = data.episodes || [];
      state.epStats = data.stats || null;
      state.epSelectedKey = null;

      // Sync fetch option defaults from saved settings
      $("#epOptTitles").checked = state.epSettings.fetch_titles !== false;
      $("#epOptDates").checked = state.epSettings.fetch_dates_runtime !== false;
      $("#epOptFiller").checked = state.epSettings.fetch_filler !== false;
      $("#epOptOverwrite").checked = false;
      $("#epOptSource").value = "auto";
      $("#epFetchOptsBar").style.display = "none";

      const cat = CATEGORIES[state.epEntry.category] || CATEGORIES.series;
      $("#epModalTitle").textContent = `${state.epEntry.title}`;
      $("#epModalSub").textContent = `${cat.icon} ${cat.singular} · Bölüm Isı Haritası & Puanlama`;
      $("#epHeaderPoster").innerHTML = renderPosterHtml(state.epEntry, true);

      // Suggest sensible next season & count
      const seasons = [...new Set(state.epList.map((e) => e.season))];
      $("#epAddSeason").value = String(seasons.length ? Math.max(...seasons) : 1);
      const defaultCount = state.epList.length === 0 && state.epEntry.progress_total > 0
        ? Math.min(500, Math.round(state.epEntry.progress_total))
        : 12;
      $("#epAddCount").value = String(defaultCount);

      renderEpisodesModal();
      $("#episodesModal").classList.add("open");
      $("#episodesModal").setAttribute("aria-hidden", "false");
    } catch (err) {
      toast("Bölümler yüklenemedi: " + err.message, "error");
    }
  }

  function closeEpisodesModal() {
    $("#episodesModal").classList.remove("open");
    $("#episodesModal").setAttribute("aria-hidden", "true");
    state.epSelectedKey = null;
  }

  function renderEpisodesModal() {
    const entry = state.epEntry;
    const eps = state.epList;
    const st = state.epStats || { total: 0, watched: 0, rated: 0, avg_rating: 0, best_episode: null, worst_episode: null };

    // View toggle buttons
    $$("[data-ep-view]").forEach((b) => b.classList.toggle("active", b.dataset.epView === state.epViewMode));

    // Stats Strip
    const best = st.best_episode;
    const worst = st.worst_episode;
    const applyBtnHtml = st.rated > 0
      ? `<button type="button" class="btn-gold btn-sm" id="btnEpApplyAvg" title="Bölüm ortalamasını ana kaydın genel puanı yap">⭐ Ortalamayı Genel Puana Uygula (${formatNumber(Math.round(st.avg_rating * 2) / 2)})</button>`
      : "";

    $("#epStatsStrip").innerHTML = `
      <div class="ep-stat-pills">
        <span class="ep-stat-pill">📺 İzlendi: <strong>${st.watched} / ${st.total}</strong></span>
        <span class="ep-stat-pill">⭐ Ort: <strong>${st.rated > 0 ? st.avg_rating.toFixed(2) : "—"}</strong> <small style="color:var(--text-dim)">(${st.rated} puan)</small></span>
        ${best ? `<span class="ep-stat-pill best">🏆 En İyi: <strong>S${best.season}B${best.episode_number} (${formatNumber(best.rating)})</strong></span>` : ""}
        ${worst && st.rated > 1 ? `<span class="ep-stat-pill">📉 En Düşük: <strong style="color:#fb7185">S${worst.season}B${worst.episode_number} (${formatNumber(worst.rating)})</strong></span>` : ""}
      </div>
      ${applyBtnHtml}
    `;

    $("#btnEpApplyAvg")?.addEventListener("click", async () => {
      const rounded = Math.round(st.avg_rating * 2) / 2;
      try {
        await api(`/api/entries/${entry.id}`, {
          method: "PATCH",
          body: JSON.stringify({ rating: rounded }),
        });
        toast(`Genel puan ★ ${formatNumber(rounded)} olarak güncellendi ⭐`, "success");
        await loadEntries();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Main Canvas Area
    const area = $("#epCanvasArea");
    if (!eps.length) {
      const totalHint = entry.progress_total > 0 ? Math.min(500, Math.round(entry.progress_total)) : 0;
      area.innerHTML = `
        <div class="empty-state" style="padding:28px 16px">
          <div class="empty-icon">📊</div>
          <h3>Henüz bölüm eklenmedi</h3>
          <p>Bölüm isimlerini internetten tek tıkla çekebilir veya yukarıdan sezon &amp; bölüm sayısı girip anında ısı haritanı oluşturabilirsin.</p>
          <div class="empty-actions">
            <button type="button" class="btn-primary btn-sm" id="epEmptyFetch">🌐 Bölüm İsimlerini Çek</button>
            ${totalHint > 0 ? `<button type="button" class="btn-secondary btn-sm" id="epEmptyQuickGen">⚡ ${totalHint} Bölüm Oluştur (Sezon 1)</button>` : ""}
          </div>
        </div>`;
      $("#epEmptyFetch")?.addEventListener("click", fetchOnlineEpisodesForModal);
      $("#epEmptyQuickGen")?.addEventListener("click", () => bulkAddEpisodes(1, totalHint));
      $("#epEditorPanel").style.display = "none";
      return;
    }

    // Group episodes by season
    const bySeason = new Map();
    for (const ep of eps) {
      if (!bySeason.has(ep.season)) bySeason.set(ep.season, []);
      bySeason.get(ep.season).push(ep);
    }

    const seasonsSorted = Array.from(bySeason.keys()).sort((a, b) => a - b);

    area.innerHTML = seasonsSorted.map((sNum) => {
      const sEps = bySeason.get(sNum);
      const sRated = sEps.filter((e) => e.rating > 0);
      const sAvg = sRated.length ? (sRated.reduce((a, e) => a + e.rating, 0) / sRated.length).toFixed(2) : null;
      const sWatched = sEps.filter((e) => e.watched).length;

      let contentHtml = "";
      if (state.epViewMode === "heatmap") {
        contentHtml = `<div class="ep-heatmap-grid">${sEps.map((ep) => {
          const info = epTierInfo(ep.rating, ep.watched);
          const key = epKey(ep);
          const sel = state.epSelectedKey === key ? "selected" : "";
          const scoreTxt = ep.rating > 0 ? formatNumber(ep.rating) : (ep.watched ? "✓" : "—");
          const metaParts = [
            `S${ep.season} B${ep.episode_number}`,
            ep.title || "",
            ep.air_date ? `📅 ${formatDateTR(ep.air_date)}` : "",
            ep.runtime > 0 ? `⏱️ ${ep.runtime} dk` : "",
            ep.is_filler ? "⚠️ Filler" : (ep.is_recap ? "🔁 Recap" : ""),
            ep.rating > 0 ? `★ ${formatNumber(ep.rating)}` : "",
          ].filter(Boolean);
          const tip = metaParts.join(" · ") + (ep.note ? `\n“${ep.note}”` : "");
          const flagHtml = ep.is_filler
            ? `<span class="ep-tile-flag filler">F</span>`
            : (ep.is_recap ? `<span class="ep-tile-flag recap">R</span>` : "");
          return `
            <button type="button" class="ep-tile ${info.cls} ${sel}" data-select-ep="${key}" title="${esc(tip)}">
              ${flagHtml}
              ${ep.note ? `<span class="ep-tile-note-dot"></span>` : ""}
              <span class="ep-tile-num">B${ep.episode_number}</span>
              <span class="ep-tile-score">${scoreTxt}</span>
            </button>`;
        }).join("")}</div>`;
      } else {
        contentHtml = `<div class="ep-list-table">${sEps.map((ep) => {
          const info = epTierInfo(ep.rating, ep.watched);
          const key = epKey(ep);
          const sel = state.epSelectedKey === key ? "selected" : "";
          const metaTags = [
            ep.air_date ? `<span>📅 ${formatDateTR(ep.air_date)}</span>` : "",
            ep.runtime > 0 ? `<span>⏱️ ${ep.runtime} dk</span>` : "",
            ep.is_filler ? `<span class="ep-tag-filler">⚠️ Filler</span>` : "",
            ep.is_recap ? `<span class="ep-tag-recap">🔁 Recap</span>` : "",
          ].filter(Boolean).join("");
          return `
            <div class="ep-list-row ${sel}" data-select-ep="${key}">
              <span class="ep-list-score-pill ${info.cls}">${ep.rating > 0 ? formatNumber(ep.rating) : (ep.watched ? "✓" : "—")}</span>
              <div class="ep-list-info">
                <div class="ep-list-title"><strong>B${ep.episode_number}</strong>${ep.title ? ` · ${esc(ep.title)}` : ""}</div>
                ${metaTags ? `<div class="ep-list-meta-tags">${metaTags}</div>` : ""}
                ${ep.note ? `<div class="ep-list-note">“${esc(ep.note)}”</div>` : ""}
              </div>
              <span style="font-size:11.5px;color:${ep.watched ? "var(--success)" : "var(--text-dim)"}">${ep.watched ? "✅ İzlendi" : "İzlenmedi"}</span>
            </div>`;
        }).join("")}</div>`;
      }

      return `
        <div class="ep-season-block">
          <div class="ep-season-head">
            <div class="ep-season-title">
              <span>Sezon ${sNum}</span>
              <span style="font-size:11.5px;font-weight:500;color:var(--text-muted)">${sWatched}/${sEps.length} izlendi</span>
              ${sAvg ? `<span class="ep-season-avg">★ ${sAvg}</span>` : ""}
            </div>
            <button type="button" class="btn-ghost btn-xs" data-del-season="${sNum}" title="Sezon ${sNum} bölümlerini sil">Sezonu Sil</button>
          </div>
          ${contentHtml}
        </div>`;
    }).join("");

    renderEpisodeEditorPanel();
  }

  function renderEpisodeEditorPanel() {
    const panel = $("#epEditorPanel");
    if (!state.epSelectedKey) {
      panel.style.display = "none";
      return;
    }
    const idx = state.epList.findIndex((e) => epKey(e) === state.epSelectedKey);
    if (idx < 0) {
      panel.style.display = "none";
      return;
    }
    const ep = state.epList[idx];
    panel.style.display = "flex";
    $("#epEdCode").textContent = `S${ep.season} B${ep.episode_number}`;
    $("#epEdTitle").value = ep.title || "";
    $("#epEdNote").value = ep.note || "";
    $("#epEdAirDate").value = ep.air_date || "";
    $("#epEdRuntime").value = ep.runtime > 0 ? String(ep.runtime) : "";
    $("#epEdFiller").checked = Boolean(ep.is_filler);
    $("#epEdRecap").checked = Boolean(ep.is_recap);
    $("#epEdWatched").checked = Boolean(ep.watched);
    $("#epEdScoreSlider").value = String(ep.rating || 0);
    $("#epEdScoreVal").textContent = ep.rating > 0 ? `★ ${formatNumber(ep.rating)}` : "Puansız";
    $("#btnEpPrev").disabled = idx <= 0;
    $("#btnEpNext").disabled = idx >= state.epList.length - 1;

    // Quick Score buttons
    $("#epQuickScores").innerHTML = EP_QUICK_SCORES.map((val) => {
      const info = epTierInfo(val, true);
      const active = Number(ep.rating) === val ? "active" : "";
      const style = val > 0 ? `background:${info.bg};color:${info.fg};border-color:transparent` : "";
      return `<button type="button" class="ep-qscore-btn ${active}" style="${style}" data-qscore="${val}">${val === 0 ? "Puansız" : formatNumber(val)}</button>`;
    }).join("");
  }

  async function saveSelectedEpisode(overrideRating = null, silentToast = false) {
    if (!state.epEntry || !state.epSelectedKey) return;
    const ep = state.epList.find((e) => epKey(e) === state.epSelectedKey);
    if (!ep) return;

    const rating = overrideRating !== null ? Number(overrideRating) : (parseFloat($("#epEdScoreSlider").value) || 0);
    const watched = overrideRating !== null && rating > 0 ? true : $("#epEdWatched").checked;
    const title = $("#epEdTitle").value.trim();
    const note = $("#epEdNote").value.trim();
    const air_date = $("#epEdAirDate").value;
    const runtime = parseInt($("#epEdRuntime").value, 10) || 0;
    const is_filler = $("#epEdFiller").checked;
    const is_recap = $("#epEdRecap").checked;
    const sync_progress = $("#epAutoSyncProg").checked;

    try {
      const res = await api(`/api/entries/${state.epEntry.id}/episodes/upsert`, {
        method: "PUT",
        body: JSON.stringify({
          season: ep.season,
          episode_number: ep.episode_number,
          title,
          rating,
          watched,
          note,
          air_date,
          runtime,
          is_filler,
          is_recap,
          sync_progress,
        }),
      });
      state.epEntry = res.entry;
      state.epList = res.episodes || [];
      state.epStats = res.stats || null;
      renderEpisodesModal();
      await loadEntries();
      if (!silentToast) toast(`S${ep.season} B${ep.episode_number} kaydedildi ✓`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function bulkAddEpisodes(season, count) {
    if (!state.epEntry) return;
    try {
      const res = await api(`/api/entries/${state.epEntry.id}/episodes/bulk`, {
        method: "POST",
        body: JSON.stringify({ season, count }),
      });
      state.epEntry = res.entry;
      state.epList = res.episodes || [];
      state.epStats = res.stats || null;
      renderEpisodesModal();
      await loadEntries();
      toast(`Sezon ${season} için ${res.added} yeni bölüm eklendi ✓`, "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function fetchOnlineEpisodesForModal() {
    if (!state.epEntry) return;
    const btn = $("#btnEpFetchOnline");
    btn.disabled = true;
    btn.textContent = "⏳ Çekiliyor...";
    try {
      const res = await api(`/api/entries/${state.epEntry.id}/episodes/fetch-online`, {
        method: "POST",
        body: JSON.stringify({
          fetch_titles: $("#epOptTitles").checked,
          fetch_dates_runtime: $("#epOptDates").checked,
          fetch_filler: $("#epOptFiller").checked,
          overwrite_titles: $("#epOptOverwrite").checked,
          source: $("#epOptSource").value,
        }),
      });
      state.epEntry = res.entry;
      state.epList = res.episodes || [];
      state.epStats = res.stats || null;
      renderEpisodesModal();
      await loadEntries();
      const srcTag = res.source ? ` [${res.source}]` : "";
      toast(`${res.fetched} bölüm çekildi${srcTag} (${res.added} yeni, ${res.updated_titles} güncel) 🌐`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🌐 Detayları Çek";
    }
  }

  async function exportEpisodesHeatmapPng() {
    if (!state.epEntry || !state.epList.length) {
      toast("Isı haritası indirmek için önce bölüm ekle.", "error");
      return;
    }
    const btn = $("#btnEpExportPng");
    btn.disabled = true;
    btn.textContent = "⏳ Hazırlanıyor...";

    try {
      const entry = state.epEntry;
      const eps = state.epList;
      const st = state.epStats || { total: eps.length, watched: 0, rated: 0, avg_rating: 0, best_episode: null };

      const bySeason = new Map();
      for (const ep of eps) {
        if (!bySeason.has(ep.season)) bySeason.set(ep.season, []);
        bySeason.get(ep.season).push(ep);
      }
      const seasons = Array.from(bySeason.keys()).sort((a, b) => a - b);

      const MAX_COLS = 15;
      const TILE_W = 58;
      const TILE_H = 48;
      const TILE_GAP = 7;
      const LABEL_W = 92;
      const AVG_W = 84;
      const PAD = 36;
      const HEADER_H = 128;
      const LEGEND_H = 54;
      const SEASON_GAP = 14;

      const maxRowCols = Math.min(MAX_COLS, Math.max(8, ...seasons.map((s) => bySeason.get(s).length)));
      const W = Math.max(820, PAD * 2 + LABEL_W + maxRowCols * TILE_W + (maxRowCols - 1) * TILE_GAP + AVG_W + 20);

      const seasonLayouts = seasons.map((sNum) => {
        const list = bySeason.get(sNum);
        const lines = Math.max(1, Math.ceil(list.length / MAX_COLS));
        const h = lines * TILE_H + (lines - 1) * TILE_GAP;
        const sRated = list.filter((e) => e.rating > 0);
        const avg = sRated.length ? (sRated.reduce((a, e) => a + e.rating, 0) / sRated.length).toFixed(2) : "—";
        return { sNum, list, lines, h, avg };
      });

      const bodyH = seasonLayouts.reduce((a, s) => a + s.h, 0) + Math.max(0, seasonLayouts.length - 1) * SEASON_GAP;
      const H = PAD + HEADER_H + bodyH + LEGEND_H + PAD;

      const posterImg = entry.cover_url ? await loadImageForCanvas(resolveCoverSrc(entry.cover_url)) : null;

      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = W * scale;
      canvas.height = H * scale;
      const ctx = canvas.getContext("2d");
      ctx.scale(scale, scale);

      // Background
      const bg = ctx.createLinearGradient(0, 0, W, H);
      bg.addColorStop(0, "#080c16");
      bg.addColorStop(1, "#10192b");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);

      // Header poster
      const px = PAD, py = PAD, pw = 66, ph = 94;
      ctx.save();
      drawRoundedRect(ctx, px, py, pw, ph, 8);
      ctx.clip();
      if (posterImg) {
        const ir = posterImg.width / posterImg.height;
        const cr = pw / ph;
        let sx = 0, sy = 0, sw = posterImg.width, sh = posterImg.height;
        if (ir > cr) { sw = posterImg.height * cr; sx = (posterImg.width - sw) / 2; }
        else { sh = posterImg.width / cr; sy = (posterImg.height - sh) / 2; }
        ctx.drawImage(posterImg, sx, sy, sw, sh, px, py, pw, ph);
      } else {
        const cat = CATEGORIES[entry.category] || CATEGORIES.series;
        const pg = ctx.createLinearGradient(px, py, px + pw, py + ph);
        pg.addColorStop(0, cat.grad[0]);
        pg.addColorStop(1, cat.grad[1]);
        ctx.fillStyle = pg;
        ctx.fillRect(px, py, pw, ph);
      }
      ctx.restore();

      // Header text
      const tx = px + pw + 18;
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillStyle = "#f8fafc";
      ctx.font = "800 28px 'Segoe UI', sans-serif";
      const showTitle = entry.title.length > 38 ? entry.title.slice(0, 36) + "…" : entry.title;
      ctx.fillText(showTitle, tx, py + 4);

      const cat = CATEGORIES[entry.category] || CATEGORIES.series;
      ctx.fillStyle = "#94a3b8";
      ctx.font = "600 14px 'Segoe UI', sans-serif";
      const bestTxt = st.best_episode ? `  ·  🏆 En İyi: S${st.best_episode.season}B${st.best_episode.episode_number} (${formatNumber(st.best_episode.rating)})` : "";
      ctx.fillText(`${cat.singular} Bölüm Isı Haritası  ·  ${st.watched}/${st.total} İzlendi${bestTxt}`, tx, py + 42);

      // Big Average Pill on right
      if (st.rated > 0) {
        const bw = 112, bh = 54, bx = W - PAD - bw, by = py + 14;
        drawRoundedRect(ctx, bx, by, bw, bh, 12);
        const avgInfo = epTierInfo(st.avg_rating, true);
        ctx.fillStyle = avgInfo.bg;
        ctx.fill();
        ctx.fillStyle = avgInfo.fg;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.font = "900 24px 'Segoe UI', sans-serif";
        ctx.fillText(`★ ${st.avg_rating.toFixed(1)}`, bx + bw / 2, by + 22);
        ctx.font = "700 10px 'Segoe UI', sans-serif";
        ctx.fillText(`${st.rated} BÖLÜM ORT.`, bx + bw / 2, by + 42);
      }

      // Divider
      ctx.fillStyle = "rgba(148,163,184,0.18)";
      ctx.fillRect(PAD, PAD + 110, W - PAD * 2, 1);

      // Season rows
      let curY = PAD + HEADER_H;
      for (const sl of seasonLayouts) {
        // Season label
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#e2e8f0";
        ctx.font = "800 16px 'Segoe UI', sans-serif";
        ctx.fillText(`Sezon ${sl.sNum}`, PAD, curY + TILE_H / 2);

        // Tiles
        sl.list.forEach((ep, idx) => {
          const col = idx % MAX_COLS;
          const line = Math.floor(idx / MAX_COLS);
          const x = PAD + LABEL_W + col * (TILE_W + TILE_GAP);
          const y = curY + line * (TILE_H + TILE_GAP);
          const info = epTierInfo(ep.rating, ep.watched);

          drawRoundedRect(ctx, x, y, TILE_W, TILE_H, 8);
          ctx.fillStyle = info.bg;
          ctx.fill();
          ctx.strokeStyle = "rgba(255,255,255,0.12)";
          ctx.lineWidth = 1;
          ctx.stroke();

          ctx.fillStyle = info.fg;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.font = "700 9.5px 'Segoe UI', sans-serif";
          ctx.globalAlpha = 0.78;
          ctx.fillText(`B${ep.episode_number}`, x + TILE_W / 2, y + 14);
          ctx.globalAlpha = 1;
          ctx.font = "900 16px 'Segoe UI', sans-serif";
          ctx.fillText(ep.rating > 0 ? formatNumber(ep.rating) : (ep.watched ? "✓" : "—"), x + TILE_W / 2, y + 32);
        });

        // Season average on right
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#7dd3fc";
        ctx.font = "800 14px 'Segoe UI', sans-serif";
        ctx.fillText(sl.avg === "—" ? "—" : `★ ${sl.avg}`, W - PAD, curY + TILE_H / 2);

        curY += sl.h + SEASON_GAP;
      }

      // Legend footer
      const legY = H - PAD - 16;
      const legendItems = [
        { c: "#38bdf8", t: "9.0+ Başyapıt" },
        { c: "#10b981", t: "8.0–8.9 Çok İyi" },
        { c: "#eab308", t: "7.0–7.9 İyi" },
        { c: "#f97316", t: "5.5–6.9 Orta" },
        { c: "#ef4444", t: "<5.5 Zayıf" },
      ];
      let lx = PAD;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.font = "600 12px 'Segoe UI', sans-serif";
      for (const li of legendItems) {
        drawRoundedRect(ctx, lx, legY - 6, 12, 12, 3);
        ctx.fillStyle = li.c;
        ctx.fill();
        ctx.fillStyle = "#94a3b8";
        ctx.fillText(li.t, lx + 17, legY);
        lx += ctx.measureText(li.t).width + 34;
      }
      ctx.textAlign = "right";
      ctx.fillStyle = "#64748b";
      ctx.fillText("Medya Günlüğü · SeriesGraph Isı Haritası", W - PAD, legY);

      const a = document.createElement("a");
      const safe = entry.title.toLowerCase().replace(/[^a-z0-9çğıöşü]+/gi, "-").replace(/^-|-$/g, "");
      a.download = `${safe || "bolumler"}-isi-haritasi.png`;
      a.href = canvas.toDataURL("image/png");
      a.click();
      toast("Bölüm Isı Haritası PNG olarak indirildi 📸", "success");
    } catch (err) {
      toast("PNG oluşturulamadı: " + err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "📸 Isı Haritası (PNG)";
    }
  }

  /* -------------------- YouTube Archive (16:9 + Timestamps) -------------------- */

  function openExternalUrlRaw(url) {
    if (!url) return;
    api("/api/open-external", { method: "POST", body: JSON.stringify({ url }) }).catch(() => {
      window.open(url, "_blank", "noopener,noreferrer");
    });
  }

  function parseTimestampToSec(tsStr) {
    const parts = tsStr.split(":").map((p) => parseInt(p, 10));
    if (parts.some((n) => isNaN(n) || n < 0)) return 0;
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    return 0;
  }

  function buildYoutubeTimestampUrl(sourceUrl, seconds) {
    if (!sourceUrl) return "";
    try {
      const u = new URL(sourceUrl);
      u.searchParams.set("t", `${seconds}s`);
      return u.toString();
    } catch {
      return `${sourceUrl}${sourceUrl.includes("?") ? "&" : "?"}t=${seconds}s`;
    }
  }

  function renderTimestampNotesHtml(notes, sourceUrl) {
    if (!notes) return "";
    const escaped = esc(notes);
    if (!sourceUrl) return escaped.replace(/\n/g, "<br/>");
    return escaped
      .replace(/\b(\d{1,2}:\d{2}(?::\d{2})?)\b/g, (match) => {
        const secs = parseTimestampToSec(match);
        const jumpUrl = buildYoutubeTimestampUrl(sourceUrl, secs);
        return `<button type="button" class="ts-chip" data-yt-open="${esc(jumpUrl)}" title="${match} saniyesinde YouTube'da aç">⏱️ ${match} ↗</button>`;
      })
      .replace(/\n/g, "<br/>");
  }

  function parseTagsList(tagsStr) {
    return String(tagsStr || "")
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
  }

  function appendQuickTag(inputSel, tag) {
    const inp = $(inputSel);
    const current = parseTagsList(inp.value);
    if (!current.some((t) => t.toLowerCase() === tag.toLowerCase())) {
      current.push(tag);
      inp.value = current.join(", ");
    }
  }

  function renderYoutubeView() {
    const allYt = state.entries.filter((e) => e.category === "youtube");

    // Dynamic tag pills
    const tagCounts = new Map();
    for (const v of allYt) {
      for (const t of parseTagsList(v.tags)) {
        tagCounts.set(t, (tagCounts.get(t) || 0) + 1);
      }
    }
    const tagBar = $("#ytTagBar");
    if (tagCounts.size > 0) {
      const sortedTags = Array.from(tagCounts.entries()).sort((a, b) => b[1] - a[1]);
      tagBar.innerHTML = `<button type="button" class="pill ${state.ytTag === "all" ? "active" : ""}" data-yt-tag="all">Tümü (${allYt.length})</button>` +
        sortedTags.map(([t, c]) =>
          `<button type="button" class="pill ${state.ytTag === t ? "active" : ""}" data-yt-tag="${esc(t)}">#${esc(t)} (${c})</button>`
        ).join("");
    } else {
      tagBar.innerHTML = "";
      state.ytTag = "all";
    }

    const q = state.ytSearch.trim().toLowerCase();
    let list = allYt.filter((v) => {
      if (state.ytFavOnly && !v.favorite) return false;
      if (state.ytYear !== "all" && entryYear(v) !== state.ytYear) return false;
      if (state.ytTag !== "all") {
        const tags = parseTagsList(v.tags).map((x) => x.toLowerCase());
        if (!tags.includes(state.ytTag.toLowerCase())) return false;
      }
      if (q) {
        const hay = `${v.title} ${v.platform_meta} ${v.tags} ${v.notes}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sort = state.ytSort;
    list.sort((a, b) => {
      if (sort === "rating_desc") return (b.rating - a.rating) || b.id - a.id;
      if (sort === "date_desc") return (b.end_date || b.start_date || "").localeCompare(a.end_date || a.start_date || "") || b.id - a.id;
      if (sort === "title_asc") return a.title.localeCompare(b.title, "tr");
      if (sort === "channel_asc") return (a.platform_meta || "").localeCompare(b.platform_meta || "", "tr");
      return (b.updated_at || "").localeCompare(a.updated_at || "") || b.id - a.id;
    });

    $("#ytCountText").textContent = `${list.length} video gösteriliyor`;
    const grid = $("#ytGrid");
    if (!list.length) {
      grid.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">▶️</div>
          <h3>${allYt.length ? "Filtrelere uyan video yok" : "YouTube arşivin henüz boş"}</h3>
          <p>Sevdiğin video essay, inceleme, müzik veya komik videoların linkini yapıştır; başlık, kanal ve 16:9 thumbnail otomatik çekilsin!</p>
          <div class="empty-actions">
            <button type="button" class="btn-primary" id="ytEmptyAdd">+ İlk YouTube Videosunu Ekle</button>
          </div>
        </div>`;
      $("#ytEmptyAdd")?.addEventListener("click", () => openYoutubeModal());
      return;
    }

    grid.innerHTML = list.map((v) => {
      const tags = parseTagsList(v.tags);
      const refDate = v.end_date || v.start_date;
      return `
        <article class="yt-card" data-open-yt="${v.id}">
          <div class="yt-thumb-wrap">
            ${v.cover_url
              ? `<img src="${esc(resolveCoverSrc(v.cover_url))}" alt="${esc(v.title)}" loading="lazy" />`
              : `<div class="gen-poster" style="background:${posterGradient(v)}"><div class="gen-poster-top"><span>▶️</span></div><div class="gen-poster-title">${esc(v.title)}</div></div>`}
            <div class="poster-badges-top">
              <span class="cat-tag" style="border-color:rgba(239,68,68,0.5)">▶️ YouTube</span>
              ${v.rating > 0 ? `<span class="rating-badge">★ ${formatNumber(v.rating)}</span>` : ""}
            </div>
            ${v.source_url ? `<button type="button" class="yt-play-open" data-yt-open="${esc(v.source_url)}" title="YouTube'da Aç">▶ İzle ↗</button>` : ""}
            <button type="button" class="poster-fav-btn ${v.favorite ? "is-fav" : ""}" data-fav-id="${v.id}" title="Favori">★</button>
          </div>
          <div class="yt-card-body">
            <div class="yt-card-title">${esc(v.title)}</div>
            <div class="yt-card-meta">
              ${v.platform_meta ? `<span>📺 ${esc(v.platform_meta)}</span>` : ""}
              ${refDate ? `<span>📅 ${formatDateTR(refDate)}</span>` : ""}
            </div>
            ${tags.length ? `<div class="yt-tags-row">${tags.map((t) => `<span class="mini-tag">#${esc(t)}</span>`).join("")}</div>` : ""}
            ${v.notes ? `<div class="yt-notes-box">${renderTimestampNotesHtml(v.notes, v.source_url)}</div>` : ""}
          </div>
        </article>`;
    }).join("");
  }

  function updateYtThumbPreview(url) {
    const img = $("#ytThumbImg");
    const ph = $("#ytThumbPh");
    if (url) {
      img.src = resolveCoverSrc(url);
      img.style.display = "block";
      ph.style.display = "none";
      img.onerror = () => { img.style.display = "none"; ph.style.display = "flex"; };
    } else {
      img.src = "";
      img.style.display = "none";
      ph.style.display = "flex";
    }
  }

  function openYoutubeModal(entry = null) {
    state.editingYtId = entry ? entry.id : null;
    $("#ytForm").reset();
    if (entry) {
      $("#ytModalTitle").textContent = "✏️ YouTube Videosunu Düzenle";
      $("#ytId").value = entry.id;
      $("#ytExtId").value = entry.external_id || "";
      $("#ytUrlInput").value = entry.source_url || "";
      $("#ytCoverUrl").value = entry.cover_url || "";
      $("#ytTitle").value = entry.title || "";
      $("#ytChannel").value = entry.platform_meta || "";
      $("#ytDate").value = entry.end_date || entry.start_date || "";
      $("#ytTags").value = entry.tags || "";
      $("#ytRating").value = entry.rating || 0;
      $("#ytRatingDisplay").textContent = entry.rating > 0 ? `★ ${formatNumber(entry.rating)} / 10` : "Puansız";
      $("#ytFavorite").checked = Boolean(entry.favorite);
      $("#ytNotes").value = entry.notes || "";
      updateYtThumbPreview(entry.cover_url || "");
      $("#btnDeleteYt").style.display = "inline-flex";
    } else {
      $("#ytModalTitle").textContent = "▶️ YouTube Videosu Ekle";
      $("#ytId").value = "";
      $("#ytExtId").value = "";
      $("#ytDate").value = todayStr();
      $("#ytRating").value = 0;
      $("#ytRatingDisplay").textContent = "Puansız";
      updateYtThumbPreview("");
      $("#btnDeleteYt").style.display = "none";
    }
    $("#youtubeModal").classList.add("open");
    $("#youtubeModal").setAttribute("aria-hidden", "false");
    setTimeout(() => $("#ytUrlInput").focus(), 40);
  }

  function closeYoutubeModal() {
    $("#youtubeModal").classList.remove("open");
    $("#youtubeModal").setAttribute("aria-hidden", "true");
    state.editingYtId = null;
  }

  async function resolveYoutubeFromModal() {
    const url = $("#ytUrlInput").value.trim();
    if (!url) {
      toast("Önce bir YouTube linki yapıştır.", "error");
      return;
    }
    const btn = $("#btnYtResolve");
    btn.disabled = true;
    btn.textContent = "⏳ Çekiliyor...";
    try {
      const info = await api("/api/youtube/resolve", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      $("#ytUrlInput").value = info.source_url;
      $("#ytExtId").value = info.external_id || "";
      if (info.title && !$("#ytTitle").value.trim()) $("#ytTitle").value = info.title;
      if (info.platform_meta && !$("#ytChannel").value.trim()) $("#ytChannel").value = info.platform_meta;
      if (info.cover_url) {
        $("#ytCoverUrl").value = info.cover_url;
        updateYtThumbPreview(info.cover_url);
      }
      toast(info.cached ? "Video bilgileri ve HD thumbnail önbelleğe alındı ✓" : "Video bilgileri dolduruldu ✓", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🌐 Bilgileri Çek";
    }
  }

  async function saveYoutubeFromModal(ev) {
    ev.preventDefault();
    const dateVal = $("#ytDate").value || todayStr();
    const payload = {
      title: $("#ytTitle").value.trim(),
      category: "youtube",
      status: "completed",
      start_date: dateVal,
      end_date: dateVal,
      progress_current: 0,
      progress_total: 0,
      progress_unit: "dk",
      rating: parseFloat($("#ytRating").value) || 0,
      platform_meta: $("#ytChannel").value.trim(),
      notes: $("#ytNotes").value.trim(),
      cover_url: $("#ytCoverUrl").value.trim(),
      source_url: $("#ytUrlInput").value.trim(),
      tags: $("#ytTags").value.trim(),
      external_id: $("#ytExtId").value.trim(),
      favorite: $("#ytFavorite").checked,
    };
    if (!payload.title) {
      toast("Video başlığı gerekli.", "error");
      return;
    }
    try {
      if (state.editingYtId) {
        await api(`/api/entries/${state.editingYtId}`, { method: "PUT", body: JSON.stringify(payload) });
        toast("YouTube kaydı güncellendi ✓", "success");
      } else {
        await api("/api/entries", { method: "POST", body: JSON.stringify(payload) });
        toast("YouTube videosu arşive eklendi ▶️", "success");
      }
      closeYoutubeModal();
      await loadEntries();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  /* -------------------- GIF Vault (Local Cache + Hover Performance Mode) -------------------- */

  async function loadGifs() {
    try {
      const res = await api("/api/gifs");
      state.gifs = res.gifs || [];
      updateSidebarBadges();
      if (state.currentView === "gifs") renderGifsView();
    } catch {
      // ignore
    }
  }

  function renderGifStaticFrame(imgEl) {
    const canvas = imgEl.parentElement?.querySelector("canvas");
    if (!canvas || !imgEl.naturalWidth || !imgEl.naturalHeight) return;
    canvas.width = imgEl.naturalWidth;
    canvas.height = imgEl.naturalHeight;
    try {
      const ctx = canvas.getContext("2d");
      ctx.drawImage(imgEl, 0, 0, canvas.width, canvas.height);
    } catch {
      canvas.style.display = "none";
    }
  }

  function renderGifsView() {
    $("#gifPerfMode").checked = state.gifPerfMode;
    const allGifs = state.gifs;

    const tagCounts = new Map();
    for (const g of allGifs) {
      for (const t of parseTagsList(g.tags)) {
        tagCounts.set(t, (tagCounts.get(t) || 0) + 1);
      }
    }
    const tagBar = $("#gifTagBar");
    if (tagCounts.size > 0) {
      const sorted = Array.from(tagCounts.entries()).sort((a, b) => b[1] - a[1]);
      tagBar.innerHTML = `<button type="button" class="pill ${state.gifTag === "all" ? "active" : ""}" data-gif-filter-tag="all">Tümü (${allGifs.length})</button>` +
        sorted.map(([t, c]) =>
          `<button type="button" class="pill ${state.gifTag === t ? "active" : ""}" data-gif-filter-tag="${esc(t)}">#${esc(t)} (${c})</button>`
        ).join("");
    } else {
      tagBar.innerHTML = "";
      state.gifTag = "all";
    }

    const q = state.gifSearch.trim().toLowerCase();
    const list = allGifs.filter((g) => {
      if (state.gifFavOnly && !g.favorite) return false;
      if (state.gifTag !== "all") {
        const tags = parseTagsList(g.tags).map((x) => x.toLowerCase());
        if (!tags.includes(state.gifTag.toLowerCase())) return false;
      }
      if (q && !`${g.title} ${g.tags} ${g.notes}`.toLowerCase().includes(q)) return false;
      return true;
    });

    $("#gifCountText").textContent = `${list.length} GIF gösteriliyor${state.gifPerfMode ? " · ⚡ Performans Modu Açık (Üzerine gelince oynar)" : ""}`;
    const grid = $("#gifGrid");

    if (!list.length) {
      grid.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🎞️</div>
          <h3>${allGifs.length ? "Eşleşen GIF bulunamadı" : "GIF Kasan henüz boş"}</h3>
          <p>PC'den .gif/.webp yükle, Ctrl+V ile yapıştır veya Tenor/Giphy/GIF URL'si ekle; hepsi yerelde güvenle saklansın!</p>
          <div class="empty-actions">
            <button type="button" class="btn-primary" id="gifEmptyAdd">+ İlk GIF'ini Ekle</button>
          </div>
        </div>`;
      $("#gifEmptyAdd")?.addEventListener("click", () => openGifModal());
      return;
    }

    const perfCls = state.gifPerfMode ? "perf-hover" : "";
    grid.innerHTML = list.map((g) => {
      const tags = parseTagsList(g.tags);
      const src = resolveCoverSrc(g.gif_url);
      return `
        <article class="gif-card ${perfCls}" data-open-gif="${g.id}">
          <div class="gif-stage">
            <span class="gif-badge-pill">${state.gifPerfMode ? "▶ GIF" : "GIF"}</span>
            <img src="${esc(src)}" alt="${esc(g.title)}" loading="lazy" class="gif-img" />
            ${state.gifPerfMode ? `<canvas class="gif-freeze-canvas"></canvas>` : ""}
            <button type="button" class="poster-fav-btn ${g.favorite ? "is-fav" : ""}" data-gif-fav="${g.id}" title="Favori">★</button>
          </div>
          <div class="gif-card-body">
            <div class="gif-card-head">
              <div class="gif-card-title" title="${esc(g.title)}">${esc(g.title)}</div>
            </div>
            ${tags.length ? `<div class="yt-tags-row">${tags.map((t) => `<span class="mini-tag">#${esc(t)}</span>`).join("")}</div>` : ""}
            <div class="gif-card-actions">
              <button type="button" class="btn-secondary btn-xs" data-gif-copy="${g.id}" title="Linki panoya kopyala">📋 Kopyala</button>
              <a class="btn-secondary btn-xs" href="${esc(src)}" download="${esc(g.title.replace(/[^a-z0-9çğıöşü_-]+/gi, "-") || "animasyon")}.gif" data-gif-dl="1" style="text-decoration:none" title="GIF dosyasını indir">⬇️ İndir</a>
            </div>
          </div>
        </article>`;
    }).join("");

    if (state.gifPerfMode) {
      grid.querySelectorAll(".gif-img").forEach((img) => {
        if (img.complete && img.naturalWidth > 0) renderGifStaticFrame(img);
        else img.addEventListener("load", () => renderGifStaticFrame(img), { once: true });
      });
    }
  }

  function updateGifPreview(url) {
    const img = $("#gifPreviewImg");
    const ph = $("#gifPreviewPh");
    if (url) {
      img.src = resolveCoverSrc(url);
      img.style.display = "block";
      ph.style.display = "none";
      img.onerror = () => { img.style.display = "none"; ph.style.display = "flex"; };
    } else {
      img.src = "";
      img.style.display = "none";
      ph.style.display = "flex";
    }
  }

  function openGifModal(gif = null) {
    state.editingGifId = gif ? gif.id : null;
    $("#gifForm").reset();
    if (gif) {
      $("#gifModalTitle").textContent = "✏️ GIF'i Düzenle";
      $("#gifId").value = gif.id;
      $("#gifLocalUrl").value = gif.gif_url;
      $("#gifRemoteUrl").value = gif.source_url || "";
      $("#gifTitle").value = gif.title;
      $("#gifTags").value = gif.tags || "";
      $("#gifNotes").value = gif.notes || "";
      $("#gifFavorite").checked = Boolean(gif.favorite);
      $("#gifWidth").value = gif.width || 0;
      $("#gifHeight").value = gif.height || 0;
      updateGifPreview(gif.gif_url);
      $("#btnDeleteGif").style.display = "inline-flex";
    } else {
      $("#gifModalTitle").textContent = "🎞️ Yeni GIF Ekle";
      $("#gifId").value = "";
      $("#gifLocalUrl").value = "";
      $("#gifWidth").value = 0;
      $("#gifHeight").value = 0;
      updateGifPreview("");
      $("#btnDeleteGif").style.display = "none";
    }
    $("#gifModal").classList.add("open");
    $("#gifModal").setAttribute("aria-hidden", "false");
    setTimeout(() => $("#gifTitle").focus(), 40);
  }

  function closeGifModal() {
    $("#gifModal").classList.remove("open");
    $("#gifModal").setAttribute("aria-hidden", "true");
    state.editingGifId = null;
  }

  async function uploadGifFile(file) {
    if (!file || !file.type.startsWith("image/")) {
      toast("Lütfen geçerli bir GIF/WebP dosyası seç.", "error");
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await api("/api/gifs/upload", {
          method: "POST",
          body: JSON.stringify({ data_url: reader.result }),
        });
        $("#gifLocalUrl").value = res.gif_url;
        $("#gifWidth").value = res.width || 0;
        $("#gifHeight").value = res.height || 0;
        if (!$("#gifTitle").value.trim() && file.name) {
          $("#gifTitle").value = file.name.replace(/\.[^.]+$/, "");
        }
        updateGifPreview(res.gif_url);
        toast("GIF yerel kasaya yüklendi ✓", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    reader.readAsDataURL(file);
  }

  async function cacheGifFromUrl() {
    const url = $("#gifRemoteUrl").value.trim();
    if (!url) {
      toast("Önce bir GIF URL'si veya Tenor/Giphy linki yapıştır.", "error");
      return;
    }
    const btn = $("#btnGifCacheUrl");
    btn.disabled = true;
    btn.textContent = "⏳ İndiriliyor...";
    try {
      const res = await api("/api/gifs/cache", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      $("#gifLocalUrl").value = res.gif_url;
      $("#gifWidth").value = res.width || 0;
      $("#gifHeight").value = res.height || 0;
      updateGifPreview(res.gif_url);
      toast("GIF yerelde önbelleğe alındı ✓", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "📥 Önbelleğe Al";
    }
  }

  async function saveGifFromModal(ev) {
    ev.preventDefault();
    let gifUrl = $("#gifLocalUrl").value.trim();
    const remoteUrl = $("#gifRemoteUrl").value.trim();
    if (!gifUrl && remoteUrl) {
      // Automatically cache remote URL before saving!
      await cacheGifFromUrl();
      gifUrl = $("#gifLocalUrl").value.trim() || remoteUrl;
    }
    if (!gifUrl) {
      toast("Lütfen PC'den bir GIF seç veya URL gir.", "error");
      return;
    }
    const payload = {
      title: $("#gifTitle").value.trim(),
      gif_url: gifUrl,
      source_url: remoteUrl,
      tags: $("#gifTags").value.trim(),
      notes: $("#gifNotes").value.trim(),
      favorite: $("#gifFavorite").checked,
      width: parseInt($("#gifWidth").value, 10) || 0,
      height: parseInt($("#gifHeight").value, 10) || 0,
    };
    try {
      if (state.editingGifId) {
        await api(`/api/gifs/${state.editingGifId}`, { method: "PUT", body: JSON.stringify(payload) });
        toast("GIF güncellendi ✓", "success");
      } else {
        await api("/api/gifs", { method: "POST", body: JSON.stringify(payload) });
        toast("GIF kasaya eklendi 🎞️", "success");
      }
      closeGifModal();
      await loadGifs();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  /* -------------------- Tier List Builder & PNG Export -------------------- */

  function getTierListKey() {
    return `${state.tierYear}:${state.tierCategory}:${state.tierScope}`;
  }

  function getDefaultTierTitle() {
    const yLbl = state.tierYear === "all" ? "Tüm Zamanlar" : `${state.tierYear} Yılı`;
    const cLbl = state.tierCategory === "all" ? "Genel" : CATEGORIES[state.tierCategory].label;
    return `${yLbl} — ${cLbl} Tier List`;
  }

  function getTierEligibleEntries() {
    return state.entries.filter((e) => {
      if (state.tierYear !== "all" && entryYear(e) !== state.tierYear) return false;
      if (state.tierCategory !== "all" && e.category !== state.tierCategory) return false;
      if (state.tierScope === "completed" && e.status !== "completed") return false;
      if (state.tierScope === "active_completed" && !["completed", "in_progress"].includes(e.status)) return false;
      return true;
    });
  }

  async function loadAndRenderTierList() {
    const key = getTierListKey();
    try {
      const data = await api(`/api/tierlist?key=${encodeURIComponent(key)}`);
      state.tiers = (data.tiers && data.tiers.length) ? data.tiers : structuredClone(DEFAULT_TIERS);
      state.placements = data.placements || {};
      state.tierTitle = data.title || getDefaultTierTitle();
      $("#tierTitleInput").value = state.tierTitle;
      $("#tierSaveState").textContent = data.exists ? "Kayıtlı ✓" : "Hazır";
    } catch (err) {
      toast("Tier list yüklenemedi: " + err.message, "error");
    }
    renderTierBoard();
  }

  function scheduleTierSave() {
    $("#tierSaveState").textContent = "Kaydediliyor...";
    clearTimeout(state.tierSaveTimer);
    state.tierSaveTimer = setTimeout(async () => {
      try {
        await api("/api/tierlist", {
          method: "PUT",
          body: JSON.stringify({
            list_key: getTierListKey(),
            title: state.tierTitle || getDefaultTierTitle(),
            tiers: state.tiers,
            placements: state.placements,
          }),
        });
        $("#tierSaveState").textContent = "Kaydedildi ✓";
      } catch (err) {
        $("#tierSaveState").textContent = "Kayıt hatası!";
        toast(err.message, "error");
      }
    }, 350);
  }

  function renderTierCardHtml(entry) {
    return `
      <div class="tier-card" draggable="true" data-entry-id="${entry.id}" title="${esc(entry.title)}${entry.rating > 0 ? ` (★ ${formatNumber(entry.rating)})` : ""}">
        ${renderPosterHtml(entry, true)}
        ${entry.rating > 0 ? `<span class="tier-card-score">★${formatNumber(entry.rating)}</span>` : ""}
        <div class="tier-card-caption">${esc(entry.title)}</div>
      </div>`;
  }

  function renderTierBoard() {
    const eligible = getTierEligibleEntries();
    const eligibleMap = new Map(eligible.map((e) => [e.id, e]));
    const placedSet = new Set();

    // Clean placements so only valid eligible ids remain rendered
    const boardEl = $("#tierBoard");
    boardEl.innerHTML = state.tiers.map((tier, idx) => {
      const ids = (state.placements[tier.id] || []).filter((id) => {
        if (!eligibleMap.has(id) || placedSet.has(id)) return false;
        placedSet.add(id);
        return true;
      });
      state.placements[tier.id] = ids;

      return `
        <div class="tier-row" data-tier-id="${esc(tier.id)}">
          <div class="tier-label-col" style="--tier-color:${esc(tier.color)}">
            <input type="text" class="tier-label-input" value="${esc(tier.label)}" data-tier-label="${esc(tier.id)}" maxlength="12" />
            <div class="tier-row-controls">
              <input type="color" value="${esc(tier.color)}" data-tier-color="${esc(tier.id)}" title="Renk Değiştir" style="width:22px;height:22px;border:none;background:none;cursor:pointer;padding:0" />
              ${idx > 0 ? `<button type="button" class="tier-mini-btn" data-tier-move="${esc(tier.id)}" data-dir="-1" title="Yukarı">↑</button>` : ""}
              ${idx < state.tiers.length - 1 ? `<button type="button" class="tier-mini-btn" data-tier-move="${esc(tier.id)}" data-dir="1" title="Aşağı">↓</button>` : ""}
              ${state.tiers.length > 2 ? `<button type="button" class="tier-mini-btn" data-tier-del="${esc(tier.id)}" title="Kademeyi Sil">✕</button>` : ""}
            </div>
          </div>
          <div class="tier-items-zone dropzone" data-tier="${esc(tier.id)}">
            ${ids.map((id) => renderTierCardHtml(eligibleMap.get(id))).join("")}
          </div>
        </div>`;
    }).join("");

    // Unplaced pool
    const unplaced = eligible.filter((e) => !placedSet.has(e.id));
    $("#tierPoolCount").textContent = unplaced.length;
    const poolEl = $("#tierPool");
    if (!eligible.length) {
      poolEl.innerHTML = `<div style="color:var(--text-muted);font-size:13px;padding:12px">Seçili yıl/kategori için uygun kayıt bulunamadı. "Dahil Et" seçeneğini değiştirebilir veya yeni kayıt ekleyebilirsin.</div>`;
    } else if (!unplaced.length) {
      poolEl.innerHTML = `<div style="color:var(--success);font-size:13px;padding:12px">🎉 Harika! Bu listedeki tüm yapımları kademelere yerleştirdin.</div>`;
    } else {
      poolEl.innerHTML = unplaced.map(renderTierCardHtml).join("");
    }

    bindTierBoardEvents();
  }

  function moveEntryToTier(entryId, targetTierId, beforeEntryId = null) {
    entryId = Number(entryId);
    // Remove from all tiers first
    for (const t of state.tiers) {
      state.placements[t.id] = (state.placements[t.id] || []).filter((id) => id !== entryId);
    }
    if (targetTierId !== "__pool__") {
      const arr = state.placements[targetTierId] || [];
      if (beforeEntryId !== null) {
        const idx = arr.indexOf(Number(beforeEntryId));
        if (idx >= 0) arr.splice(idx, 0, entryId);
        else arr.push(entryId);
      } else {
        arr.push(entryId);
      }
      state.placements[targetTierId] = arr;
    }
    renderTierBoard();
    scheduleTierSave();
  }

  function bindTierBoardEvents() {
    // Label edits
    $$("[data-tier-label]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const t = state.tiers.find((x) => x.id === inp.dataset.tierLabel);
        if (t) {
          t.label = inp.value || t.id;
          scheduleTierSave();
        }
      });
    });

    // Color edits
    $$("[data-tier-color]").forEach((inp) => {
      inp.addEventListener("input", () => {
        const t = state.tiers.find((x) => x.id === inp.dataset.tierColor);
        if (t) {
          t.color = inp.value;
          inp.closest(".tier-label-col").style.setProperty("--tier-color", inp.value);
          scheduleTierSave();
        }
      });
    });

    // Move tier rows up/down
    $$("[data-tier-move]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.tierMove;
        const dir = Number(btn.dataset.dir);
        const idx = state.tiers.findIndex((t) => t.id === id);
        const nextIdx = idx + dir;
        if (idx < 0 || nextIdx < 0 || nextIdx >= state.tiers.length) return;
        [state.tiers[idx], state.tiers[nextIdx]] = [state.tiers[nextIdx], state.tiers[idx]];
        renderTierBoard();
        scheduleTierSave();
      });
    });

    // Delete tier row
    $$("[data-tier-del]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.tierDel;
        state.tiers = state.tiers.filter((t) => t.id !== id);
        delete state.placements[id];
        renderTierBoard();
        scheduleTierSave();
      });
    });

    // Drag & Drop for cards
    $$(".tier-card").forEach((card) => {
      card.addEventListener("dragstart", (ev) => {
        state.dragEntryId = Number(card.dataset.entryId);
        card.classList.add("dragging");
        ev.dataTransfer.effectAllowed = "move";
        ev.dataTransfer.setData("text/plain", String(state.dragEntryId));
        hideQuickTierPopover();
      });

      card.addEventListener("dragend", () => {
        card.classList.remove("dragging");
        state.dragEntryId = null;
        $$(".dropzone").forEach((z) => z.classList.remove("drag-over"));
      });

      // Allow dropping onto another card to reorder cleanly
      card.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        ev.dataTransfer.dropEffect = "move";
      });

      card.addEventListener("drop", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const dragged = Number(ev.dataTransfer.getData("text/plain") || state.dragEntryId);
        const targetId = Number(card.dataset.entryId);
        const zone = card.closest(".dropzone");
        if (!dragged || !zone || dragged === targetId) return;
        moveEntryToTier(dragged, zone.dataset.tier, targetId);
      });

      // Click for Quick Tier Assign popover
      card.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const entryId = Number(card.dataset.entryId);
        showQuickTierPopover(entryId, ev.clientX, ev.clientY);
      });
    });

    // Dropzones
    $$(".dropzone").forEach((zone) => {
      zone.addEventListener("dragover", (ev) => {
        ev.preventDefault();
        zone.classList.add("drag-over");
      });
      zone.addEventListener("dragleave", (ev) => {
        if (!zone.contains(ev.relatedTarget)) zone.classList.remove("drag-over");
      });
      zone.addEventListener("drop", (ev) => {
        ev.preventDefault();
        zone.classList.remove("drag-over");
        const dragged = Number(ev.dataTransfer.getData("text/plain") || state.dragEntryId);
        if (!dragged) return;
        moveEntryToTier(dragged, zone.dataset.tier);
      });
    });
  }

  function showQuickTierPopover(entryId, x, y) {
    const entry = state.entries.find((e) => e.id === entryId);
    if (!entry) return;
    const pop = $("#quickTierPopover");
    $("#qtpTitle").textContent = entry.title;
    $("#qtpButtons").innerHTML = state.tiers.map((t) =>
      `<button type="button" class="qtp-btn" style="background:${esc(t.color)}" data-assign-tier="${esc(t.id)}">${esc(t.label)}</button>`
    ).join("") +
      `<button type="button" class="qtp-btn pool-btn" data-assign-tier="__pool__">Havuz</button>` +
      `<button type="button" class="qtp-btn pool-btn" data-edit-entry="${entryId}">✏️</button>`;

    pop.style.display = "block";
    const pw = pop.offsetWidth || 240;
    const ph = pop.offsetHeight || 86;
    const left = Math.min(window.innerWidth - pw - 12, Math.max(12, x + 8));
    const top = Math.min(window.innerHeight - ph - 12, Math.max(12, y + 8));
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;

    pop.querySelectorAll("[data-assign-tier]").forEach((btn) => {
      btn.addEventListener("click", () => {
        moveEntryToTier(entryId, btn.dataset.assignTier);
        hideQuickTierPopover();
      });
    });
    pop.querySelector("[data-edit-entry]")?.addEventListener("click", () => {
      hideQuickTierPopover();
      openEntryModal(entry);
    });
  }

  function hideQuickTierPopover() {
    $("#quickTierPopover").style.display = "none";
  }

  function autoFillTiersByRating() {
    const eligible = getTierEligibleEntries();
    if (!eligible.length) {
      toast("Yerleştirilecek kayıt yok.", "error");
      return;
    }
    const newPlacements = {};
    for (const t of state.tiers) newPlacements[t.id] = [];

    const tierIds = state.tiers.map((t) => t.id);
    const pick = (preferredIndex) => tierIds[Math.min(preferredIndex, tierIds.length - 1)];

    let placedCount = 0;
    for (const e of [...eligible].sort((a, b) => b.rating - a.rating)) {
      if (!e.rating || e.rating <= 0) continue;
      let idx = 5;
      if (e.rating >= 9.5) idx = 0;      // S
      else if (e.rating >= 8.0) idx = 1; // A
      else if (e.rating >= 6.5) idx = 2; // B
      else if (e.rating >= 5.0) idx = 3; // C
      else if (e.rating >= 3.0) idx = 4; // D
      else idx = 5;                      // F
      newPlacements[pick(idx)].push(e.id);
      placedCount++;
    }

    if (placedCount === 0) {
      toast("Otomatik dizmek için kayıtlara önce 1-10 arası puan vermelisin.", "error");
      return;
    }
    state.placements = newPlacements;
    renderTierBoard();
    scheduleTierSave();
    toast(`${placedCount} yapım puanlarına göre yerleştirildi ✨`, "success");
  }

  function addCustomTierRow() {
    const label = prompt("Yeni kademe adı (Örn: S+, E, İzlenmeli):", "E");
    if (!label || !label.trim()) return;
    const id = "T" + Date.now().toString(36);
    const color = EXTRA_TIER_COLORS[state.tiers.length % EXTRA_TIER_COLORS.length];
    state.tiers.push({ id, label: label.trim().slice(0, 12), color });
    state.placements[id] = [];
    renderTierBoard();
    scheduleTierSave();
  }

  function resetTierPlacements() {
    if (!confirm("Bu Tier List'teki tüm yerleşimler sıfırlanıp havuza gönderilsin mi?")) return;
    for (const t of state.tiers) state.placements[t.id] = [];
    renderTierBoard();
    scheduleTierSave();
    toast("Yerleşimler sıfırlandı.", "info");
  }

  function loadImageForCanvas(src) {
    return new Promise((resolve) => {
      if (!src) return resolve(null);
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = src;
    });
  }

  function drawRoundedRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  async function exportTierListToPng() {
    const btn = $("#btnTierExportPng");
    btn.disabled = true;
    btn.textContent = "⏳ Hazırlanıyor...";

    try {
      const eligible = getTierEligibleEntries();
      const eligibleMap = new Map(eligible.map((e) => [e.id, e]));

      const W = 1280;
      const PAD = 32;
      const HEADER_H = 86;
      const FOOTER_H = 44;
      const LABEL_W = 112;
      const CARD_W = 96;
      const CARD_H = 126;
      const CARD_GAP = 10;
      const ROW_PAD = 12;
      const ROW_GAP = 10;

      const itemsAreaW = W - PAD * 2 - LABEL_W - ROW_PAD * 2;
      const perRow = Math.max(1, Math.floor((itemsAreaW + CARD_GAP) / (CARD_W + CARD_GAP)));

      // Compute rows & preload cover images
      const rowLayouts = [];
      const imgCache = new Map();
      let totalPlaced = 0;

      for (const tier of state.tiers) {
        const entries = (state.placements[tier.id] || [])
          .map((id) => eligibleMap.get(id))
          .filter(Boolean);
        totalPlaced += entries.length;
        const lines = Math.max(1, Math.ceil(entries.length / perRow));
        const rowH = ROW_PAD * 2 + lines * CARD_H + (lines - 1) * CARD_GAP;
        rowLayouts.push({ tier, entries, rowH });

        for (const e of entries) {
          if (e.cover_url && !imgCache.has(e.id)) {
            imgCache.set(e.id, await loadImageForCanvas(resolveCoverSrc(e.cover_url)));
          }
        }
      }

      const boardH = rowLayouts.reduce((acc, r) => acc + r.rowH, 0) + Math.max(0, rowLayouts.length - 1) * ROW_GAP;
      const H = PAD + HEADER_H + boardH + FOOTER_H + PAD;

      const scale = 2; // Crisp Retina PNG
      const canvas = document.createElement("canvas");
      canvas.width = W * scale;
      canvas.height = H * scale;
      const ctx = canvas.getContext("2d");
      ctx.scale(scale, scale);

      // Background
      const bgGrad = ctx.createLinearGradient(0, 0, W, H);
      bgGrad.addColorStop(0, "#090d16");
      bgGrad.addColorStop(1, "#111a2e");
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, W, H);

      // Header
      const titleText = state.tierTitle || getDefaultTierTitle();
      ctx.fillStyle = "#f8fafc";
      ctx.font = "800 30px 'Segoe UI', sans-serif";
      ctx.textBaseline = "top";
      ctx.fillText(titleText, PAD, PAD);

      ctx.fillStyle = "#94a3b8";
      ctx.font = "500 15px 'Segoe UI', sans-serif";
      ctx.fillText(`Medya Günlüğü · ${totalPlaced} yapım sıralandı`, PAD, PAD + 40);

      // Rows
      let curY = PAD + HEADER_H;
      for (const { tier, entries, rowH } of rowLayouts) {
        // Row background
        ctx.save();
        drawRoundedRect(ctx, PAD, curY, W - PAD * 2, rowH, 12);
        ctx.fillStyle = "#131c2e";
        ctx.fill();
        ctx.strokeStyle = "rgba(148,163,184,0.18)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.clip();

        // Label block
        ctx.fillStyle = tier.color || "#ff595e";
        ctx.fillRect(PAD, curY, LABEL_W, rowH);

        ctx.fillStyle = "#090d16";
        ctx.font = tier.label.length > 3 ? "800 22px 'Segoe UI', sans-serif" : "900 34px 'Segoe UI', sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(tier.label, PAD + LABEL_W / 2, curY + rowH / 2);

        // Cards
        entries.forEach((entry, idx) => {
          const col = idx % perRow;
          const line = Math.floor(idx / perRow);
          const cx = PAD + LABEL_W + ROW_PAD + col * (CARD_W + CARD_GAP);
          const cy = curY + ROW_PAD + line * (CARD_H + CARD_GAP);

          ctx.save();
          drawRoundedRect(ctx, cx, cy, CARD_W, CARD_H, 8);
          ctx.clip();

          const img = imgCache.get(entry.id);
          if (img) {
            // Cover-fit crop
            const ir = img.width / img.height;
            const cr = CARD_W / CARD_H;
            let sx = 0, sy = 0, sw = img.width, sh = img.height;
            if (ir > cr) {
              sw = img.height * cr;
              sx = (img.width - sw) / 2;
            } else {
              sh = img.width / cr;
              sy = (img.height - sh) / 2;
            }
            ctx.drawImage(img, sx, sy, sw, sh, cx, cy, CARD_W, CARD_H);
          } else {
            const cat = CATEGORIES[entry.category] || CATEGORIES.game;
            const g = ctx.createLinearGradient(cx, cy, cx + CARD_W, cy + CARD_H);
            g.addColorStop(0, cat.grad[0]);
            g.addColorStop(1, cat.grad[1]);
            ctx.fillStyle = g;
            ctx.fillRect(cx, cy, CARD_W, CARD_H);

            ctx.fillStyle = "rgba(255,255,255,0.22)";
            ctx.font = "900 30px 'Segoe UI', sans-serif";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(getInitials(entry.title), cx + CARD_W / 2, cy + CARD_H * 0.42);
          }

          // Bottom caption scrim
          const scrim = ctx.createLinearGradient(0, cy + CARD_H - 44, 0, cy + CARD_H);
          scrim.addColorStop(0, "rgba(5,8,15,0)");
          scrim.addColorStop(1, "rgba(5,8,15,0.94)");
          ctx.fillStyle = scrim;
          ctx.fillRect(cx, cy + CARD_H - 44, CARD_W, 44);

          // Caption text (2 lines max)
          ctx.fillStyle = "#f8fafc";
          ctx.font = "700 10.5px 'Segoe UI', sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          const words = entry.title.split(" ");
          let line1 = "";
          let line2 = "";
          for (const w of words) {
            if ((line1 + " " + w).trim().length <= 13) line1 = (line1 + " " + w).trim();
            else if ((line2 + " " + w).trim().length <= 13) line2 = (line2 + " " + w).trim();
            else { line2 = line2.slice(0, 11) + "…"; break; }
          }
          if (line2) {
            ctx.fillText(line1, cx + CARD_W / 2, cy + CARD_H - 16);
            ctx.fillText(line2, cx + CARD_W / 2, cy + CARD_H - 4);
          } else {
            ctx.fillText(line1, cx + CARD_W / 2, cy + CARD_H - 6);
          }

          // Rating badge
          if (entry.rating > 0) {
            drawRoundedRect(ctx, cx + CARD_W - 34, cy + 5, 29, 16, 8);
            ctx.fillStyle = "rgba(9,13,22,0.86)";
            ctx.fill();
            ctx.fillStyle = "#fde047";
            ctx.font = "800 9.5px 'Segoe UI', sans-serif";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(formatNumber(entry.rating), cx + CARD_W - 19.5, cy + 13);
          }

          ctx.restore();

          // Border
          drawRoundedRect(ctx, cx, cy, CARD_W, CARD_H, 8);
          ctx.strokeStyle = "rgba(255,255,255,0.18)";
          ctx.lineWidth = 1;
          ctx.stroke();
        });

        ctx.restore();
        curY += rowH + ROW_GAP;
      }

      // Footer
      ctx.fillStyle = "#64748b";
      ctx.font = "500 12.5px 'Segoe UI', sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(`Oluşturulma: ${formatDateTR(todayStr())}`, PAD, H - PAD - 8);
      ctx.textAlign = "right";
      ctx.fillText("Medya Günlüğü — Yerel HLTB & Tier List", W - PAD, H - PAD - 8);

      const dataUrl = canvas.toDataURL("image/png");
      const a = document.createElement("a");
      const safeName = titleText.toLowerCase().replace(/[^a-z0-9çğıöşü]+/gi, "-").replace(/^-|-$/g, "");
      a.download = `${safeName || "tier-list"}.png`;
      a.href = dataUrl;
      a.click();
      toast("Tier List PNG olarak indirildi 📸", "success");
    } catch (err) {
      toast("PNG oluşturulamadı: " + err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "📸 PNG İndir";
    }
  }

  /* -------------------- Personal Awards (Game Awards Style) -------------------- */

  function defaultAwardTitleForKey(key) {
    if (key === "all") return "Tüm Zamanlar Kişisel Ödüllerim";
    if (key.startsWith("year:")) return `${key.slice(5)} Medya Ödüllerim`;
    const found = state.awardsCustomLists.find((l) => l.list_key === key);
    return found?.title || "Özel Ödül Listem";
  }

  function populateAwardListSelect() {
    const years = getAvailableYears();
    const sel = $("#awardsListSelect");
    const builtInKeys = new Set(years.map((y) => `year:${y}`));
    builtInKeys.add("all");

    const customOnly = state.awardsCustomLists.filter((l) => !builtInKeys.has(l.list_key));

    let html = `<optgroup label="Yıllık Törenler">`;
    html += years.map((y) => `<option value="year:${y}">🏆 ${y} Ödülleri</option>`).join("");
    html += `<option value="all">👑 Tüm Zamanlar Ödülleri</option>`;
    html += `</optgroup>`;

    if (customOnly.length) {
      html += `<optgroup label="Özel Listelerim">`;
      html += customOnly.map((l) =>
        `<option value="${esc(l.list_key)}">🎖️ ${esc(l.title || l.list_key)}</option>`
      ).join("");
      html += `</optgroup>`;
    }

    sel.innerHTML = html;
    const allOpts = Array.from(sel.options).map((o) => o.value);
    if (!allOpts.includes(state.awardsListKey)) {
      state.awardsListKey = `year:${years[0]}`;
    }
    sel.value = state.awardsListKey;

    const isCustom = !builtInKeys.has(state.awardsListKey);
    $("#btnDeleteAwardList").style.display = isCustom ? "inline-flex" : "none";
  }

  async function loadAndRenderAwards() {
    try {
      const listRes = await api("/api/awards/list");
      state.awardsCustomLists = listRes.award_lists || [];
      populateAwardListSelect();

      const data = await api(`/api/awards?key=${encodeURIComponent(state.awardsListKey)}`);
      state.awardsTitle = data.title || defaultAwardTitleForKey(state.awardsListKey);
      state.awardsSubtitle = data.subtitle || "";
      state.awardsItems = Array.isArray(data.awards) ? data.awards : [];
      $("#awardsTitleInput").value = state.awardsTitle;
      $("#awardsSubtitleInput").value = state.awardsSubtitle;
      $("#awardsSaveState").textContent = data.exists ? "Kayıtlı ✓" : "Hazır";
    } catch (err) {
      toast("Ödül listesi yüklenemedi: " + err.message, "error");
    }
    renderAwardsGrid();
  }

  function scheduleAwardsSave() {
    $("#awardsSaveState").textContent = "Kaydediliyor...";
    clearTimeout(state.awardsSaveTimer);
    state.awardsSaveTimer = setTimeout(async () => {
      try {
        await api("/api/awards", {
          method: "PUT",
          body: JSON.stringify({
            list_key: state.awardsListKey,
            title: state.awardsTitle || defaultAwardTitleForKey(state.awardsListKey),
            subtitle: state.awardsSubtitle || "",
            awards: state.awardsItems,
          }),
        });
        $("#awardsSaveState").textContent = "Kaydedildi ✓";
        const listRes = await api("/api/awards/list");
        state.awardsCustomLists = listRes.award_lists || [];
        populateAwardListSelect();
      } catch (err) {
        $("#awardsSaveState").textContent = "Kayıt hatası!";
        toast(err.message, "error");
      }
    }, 300);
  }

  function renderAwardsGrid() {
    const grid = $("#awardsGrid");
    const entryMap = new Map(state.entries.map((e) => [e.id, e]));

    if (!state.awardsItems.length) {
      grid.innerHTML = `
        <div class="empty-state" style="border-color:rgba(250,204,21,0.3)">
          <div class="empty-icon">🎖️</div>
          <h3>Henüz ödül başlığı eklemedin</h3>
          <p>The Game Awards gibi kendi kategorilerini oluştur ("Yılın Oyunu", "En İyi Müzik", "En Büyük Plot Twist"...) ve her başlık için kazananını seç!</p>
          <div class="empty-actions">
            <button type="button" class="btn-gold" id="awEmptyAdd">+ İlk Başlığını Oluştur</button>
            <button type="button" class="btn-secondary" id="awEmptyMixed">✨ Genel Medya Şablonunu Yükle</button>
            <button type="button" class="btn-secondary" id="awEmptyGame">🎮 Game Awards Şablonunu Yükle</button>
          </div>
        </div>`;
      $("#awEmptyAdd")?.addEventListener("click", () => openAwardModal());
      $("#awEmptyMixed")?.addEventListener("click", () => applyAwardTemplate("mixed"));
      $("#awEmptyGame")?.addEventListener("click", () => applyAwardTemplate("game_awards"));
      return;
    }

    grid.innerHTML = state.awardsItems.map((aw, idx) => {
      const winner = aw.winner_id ? entryMap.get(aw.winner_id) : null;
      const nominees = (aw.nominee_ids || [])
        .map((id) => entryMap.get(id))
        .filter((e) => e && e.id !== aw.winner_id);

      let winnerHtml = "";
      if (winner) {
        const cat = CATEGORIES[winner.category];
        winnerHtml = `
          <div class="award-winner-box" data-edit-award="${esc(aw.id)}">
            <div class="award-winner-poster">${renderPosterHtml(winner, true)}</div>
            <div class="award-winner-info">
              <span class="winner-crown-tag">👑 Kazanan</span>
              <div class="award-winner-name">${esc(winner.title)}</div>
              <div class="award-winner-meta">
                <span style="color:${cat.color}">${cat.icon} ${cat.singular}</span>
                ${winner.rating > 0 ? `<span class="rating-badge">★ ${formatNumber(winner.rating)}</span>` : ""}
                ${winner.end_date ? `<span>📅 ${formatDateTR(winner.end_date)}</span>` : ""}
              </div>
              ${aw.note ? `<div class="award-winner-note">“${esc(aw.note)}”</div>` : ""}
            </div>
          </div>`;
      } else {
        winnerHtml = `
          <div class="award-empty-slot" data-edit-award="${esc(aw.id)}">
            <span style="font-size:24px">🏆</span>
            <strong>Kazanan Seçilmedi</strong>
            <span style="font-size:12px">Kütüphanenden kazanan ve adayları seçmek için tıkla</span>
          </div>`;
      }

      const nomineesHtml = nominees.length ? `
        <div class="award-nominees-bar">
          <div class="award-nominees-label">🎖️ Diğer Adaylar (Taçlandırmak için tıkla)</div>
          <div class="award-nominees-chips">
            ${nominees.map((n) => `
              <button type="button" class="nominee-chip" data-crown-award="${esc(aw.id)}" data-crown-entry="${n.id}" title="${esc(n.title)} — Kazanan yap">
                <span class="nominee-chip-thumb">${renderPosterHtml(n, true)}</span>
                <span class="nominee-chip-name">${esc(n.title)}</span>
              </button>`).join("")}
          </div>
        </div>` : "";

      return `
        <article class="award-card" data-award-id="${esc(aw.id)}">
          <div class="award-card-head">
            <div class="award-card-title-wrap">
              <div class="award-icon-badge">${esc(aw.icon || "🏆")}</div>
              <div>
                <div class="award-card-kicker">Ödül #${idx + 1}</div>
                <div class="award-card-title">${esc(aw.title)}</div>
              </div>
            </div>
            <div class="award-card-tools">
              ${idx > 0 ? `<button type="button" class="award-tool-btn" data-aw-move="${esc(aw.id)}" data-dir="-1" title="Öne Al">↑</button>` : ""}
              ${idx < state.awardsItems.length - 1 ? `<button type="button" class="award-tool-btn" data-aw-move="${esc(aw.id)}" data-dir="1" title="Sona Al">↓</button>` : ""}
              <button type="button" class="award-tool-btn" data-edit-award="${esc(aw.id)}" title="Düzenle / Kazanan Seç">✏️</button>
              <button type="button" class="award-tool-btn" data-del-award="${esc(aw.id)}" title="Başlığı Sil">✕</button>
            </div>
          </div>
          ${winnerHtml}
          ${nomineesHtml}
        </article>`;
    }).join("");
  }

  function applyAwardTemplate(templateKey) {
    const items = AWARD_TEMPLATES[templateKey];
    if (!items) return;
    const existingTitles = new Set(state.awardsItems.map((a) => a.title.toLowerCase()));
    let added = 0;
    for (const t of items) {
      if (existingTitles.has(t.title.toLowerCase())) continue;
      state.awardsItems.push({
        id: "aw_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 6),
        icon: t.icon,
        title: t.title,
        winner_id: null,
        nominee_ids: [],
        note: "",
      });
      added++;
    }
    if (added > 0) {
      renderAwardsGrid();
      scheduleAwardsSave();
      toast(`${added} ödül başlığı eklendi ✨`, "success");
    } else {
      toast("Bu şablondaki tüm başlıklar zaten listende var.", "info");
    }
  }

  async function createCustomAwardList() {
    const name = prompt("Yeni özel ödül listesinin adı (Örn: 2026 RPG Ödüllerim, Yaz Sezonu En İyileri):");
    if (!name || !name.trim()) return;
    const cleanName = name.trim();
    const key = "custom:" + Date.now().toString(36);
    state.awardsListKey = key;
    state.awardsTitle = cleanName;
    state.awardsSubtitle = "";
    state.awardsItems = [];
    await api("/api/awards", {
      method: "PUT",
      body: JSON.stringify({
        list_key: key,
        title: cleanName,
        subtitle: "",
        awards: [],
      }),
    });
    toast(`"${cleanName}" listesi oluşturuldu 🎖️`, "success");
    await loadAndRenderAwards();
  }

  async function deleteCurrentAwardList() {
    if (!state.awardsListKey.startsWith("custom:")) return;
    if (!confirm(`"${state.awardsTitle}" özel ödül listesi kalıcı olarak silinsin mi?`)) return;
    try {
      await api(`/api/awards?key=${encodeURIComponent(state.awardsListKey)}`, { method: "DELETE" });
      toast("Özel ödül listesi silindi.", "info");
      state.awardsListKey = `year:${new Date().getFullYear()}`;
      await loadAndRenderAwards();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function openAwardModal(award = null) {
    state.editingAwardId = award ? award.id : null;
    state.awardModalMode = "winner";
    state.awardDraftWinnerId = award?.winner_id ?? null;
    state.awardDraftNomineeIds = Array.isArray(award?.nominee_ids) ? [...award.nominee_ids] : [];

    $("#awardForm").reset();
    $("#awId").value = award?.id || "";
    $("#awIcon").value = award?.icon || "🏆";
    $("#awTitle").value = award?.title || "";
    $("#awNote").value = award?.note || "";
    $("#awSearchEntry").value = "";
    $("#awCatFilter").value = "all";

    const listYear = state.awardsListKey.startsWith("year:") ? state.awardsListKey.slice(5) : null;
    const yearToggle = $("#awOnlyListYear");
    if (listYear) {
      yearToggle.disabled = false;
      yearToggle.checked = false;
      $("#awYearFilterLabel").textContent = `Sadece ${listYear}`;
    } else {
      yearToggle.disabled = true;
      yearToggle.checked = false;
      $("#awYearFilterLabel").textContent = "Tüm Yıllar";
    }

    $("#awardModalTitle").textContent = award ? "✏️ Ödül Başlığını Düzenle" : "🎖️ Yeni Ödül Başlığı Ekle";
    $("#btnDeleteAwardCategory").style.display = award ? "inline-flex" : "none";

    updateAwardPickerTabs();
    renderAwardEntryPicker();

    $("#awardModal").classList.add("open");
    $("#awardModal").setAttribute("aria-hidden", "false");
    setTimeout(() => $("#awTitle").focus(), 40);
  }

  function closeAwardModal() {
    $("#awardModal").classList.remove("open");
    $("#awardModal").setAttribute("aria-hidden", "true");
    state.editingAwardId = null;
  }

  function updateAwardPickerTabs() {
    $("#tabPickWinner").classList.toggle("active", state.awardModalMode === "winner");
    $("#tabPickNominees").classList.toggle("active", state.awardModalMode === "nominees");
    $("#awNomCount").textContent = state.awardDraftNomineeIds.length;
  }

  function renderAwardEntryPicker() {
    const entryMap = new Map(state.entries.map((e) => [e.id, e]));
    const winner = state.awardDraftWinnerId ? entryMap.get(state.awardDraftWinnerId) : null;
    const nomNames = state.awardDraftNomineeIds
      .map((id) => entryMap.get(id)?.title)
      .filter(Boolean);

    const summaryEl = $("#awSelectedSummary");
    summaryEl.innerHTML = `
      <span><strong>🏆 Kazanan:</strong> ${winner ? `<span style="color:#fde047">${esc(winner.title)}</span> <button type="button" class="link-btn" id="btnClearAwWinner">(Kaldır)</button>` : "Seçilmedi"}</span>
      <span style="opacity:0.35">|</span>
      <span><strong>🎖️ Adaylar:</strong> ${nomNames.length ? esc(nomNames.join(", ")) : "Yok (opsiyonel)"}</span>
    `;
    $("#btnClearAwWinner")?.addEventListener("click", () => {
      state.awardDraftWinnerId = null;
      renderAwardEntryPicker();
    });

    const q = $("#awSearchEntry").value.trim().toLowerCase();
    const catFilter = $("#awCatFilter").value;
    const onlyYear = $("#awOnlyListYear").checked && state.awardsListKey.startsWith("year:")
      ? state.awardsListKey.slice(5)
      : null;

    const filtered = state.entries.filter((e) => {
      if (catFilter !== "all" && e.category !== catFilter) return false;
      if (onlyYear && entryYear(e) !== onlyYear) return false;
      if (q && !`${e.title} ${e.platform_meta}`.toLowerCase().includes(q)) return false;
      return true;
    }).sort((a, b) => (b.rating - a.rating) || b.id - a.id);

    const grid = $("#awEntryPickerGrid");
    if (!filtered.length) {
      grid.innerHTML = `<div style="grid-column:1/-1;color:var(--text-muted);font-size:12.5px;padding:10px;text-align:center">Eşleşen kayıt bulunamadı. Önce kütüphanene kayıt ekleyebilir veya filtreyi temizleyebilirsin.</div>`;
      return;
    }

    grid.innerHTML = filtered.map((e) => {
      const cat = CATEGORIES[e.category];
      const isWinner = state.awardDraftWinnerId === e.id;
      const isNominee = state.awardDraftNomineeIds.includes(e.id);
      return `
        <button type="button" class="aw-pick-item ${isWinner ? "is-winner" : (isNominee ? "is-nominee" : "")}" data-pick-entry="${e.id}">
          <div class="aw-pick-thumb">${renderPosterHtml(e, true)}</div>
          <div class="aw-pick-info">
            <div class="aw-pick-title">${isWinner ? "👑 " : (isNominee ? "🎖️ " : "")}${esc(e.title)}</div>
            <div class="aw-pick-sub">${cat.icon} ${cat.singular}${e.rating > 0 ? ` · ★${formatNumber(e.rating)}` : ""}</div>
          </div>
        </button>`;
    }).join("");

    grid.querySelectorAll("[data-pick-entry]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const eid = Number(btn.dataset.pickEntry);
        if (state.awardModalMode === "winner") {
          state.awardDraftWinnerId = state.awardDraftWinnerId === eid ? null : eid;
          // Ensure winner is not duplicated in nominees list (or keep clean)
          state.awardDraftNomineeIds = state.awardDraftNomineeIds.filter((id) => id !== eid);
        } else {
          if (state.awardDraftWinnerId === eid) {
            toast("Bu yapım zaten Kazanan olarak seçili.", "info");
            return;
          }
          if (state.awardDraftNomineeIds.includes(eid)) {
            state.awardDraftNomineeIds = state.awardDraftNomineeIds.filter((id) => id !== eid);
          } else {
            state.awardDraftNomineeIds.push(eid);
          }
        }
        updateAwardPickerTabs();
        renderAwardEntryPicker();
      });
    });
  }

  function saveAwardFromModal(ev) {
    ev.preventDefault();
    const title = $("#awTitle").value.trim();
    if (!title) {
      toast("Lütfen bir ödül başlığı yaz.", "error");
      return;
    }
    const item = {
      id: state.editingAwardId || ("aw_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 6)),
      icon: ($("#awIcon").value.trim() || "🏆").slice(0, 8),
      title,
      winner_id: state.awardDraftWinnerId,
      nominee_ids: state.awardDraftNomineeIds.filter((id) => id !== state.awardDraftWinnerId),
      note: $("#awNote").value.trim(),
    };

    if (state.editingAwardId) {
      const idx = state.awardsItems.findIndex((a) => a.id === state.editingAwardId);
      if (idx >= 0) state.awardsItems[idx] = item;
      toast("Ödül başlığı güncellendi ✓", "success");
    } else {
      state.awardsItems.push(item);
      toast(`"${title}" eklendi 🏆`, "success");
    }

    closeAwardModal();
    renderAwardsGrid();
    scheduleAwardsSave();
  }

  async function exportAwardsToPng() {
    if (!state.awardsItems.length) {
      toast("Afiş oluşturmak için en az bir ödül başlığı ekle.", "error");
      return;
    }
    const btn = $("#btnAwardsExportPng");
    btn.disabled = true;
    btn.textContent = "⏳ Hazırlanıyor...";

    try {
      const entryMap = new Map(state.entries.map((e) => [e.id, e]));
      const imgCache = new Map();
      for (const aw of state.awardsItems) {
        const w = aw.winner_id ? entryMap.get(aw.winner_id) : null;
        if (w?.cover_url && !imgCache.has(w.id)) {
          imgCache.set(w.id, await loadImageForCanvas(resolveCoverSrc(w.cover_url)));
        }
      }

      const W = 1320;
      const PAD = 40;
      const COLS = state.awardsItems.length === 1 ? 1 : 2;
      const GAP = 20;
      const CARD_W = (W - PAD * 2 - GAP * (COLS - 1)) / COLS;
      const CARD_H = 196;
      const HEADER_H = 112;
      const FOOTER_H = 48;
      const ROWS = Math.ceil(state.awardsItems.length / COLS);
      const H = PAD + HEADER_H + ROWS * CARD_H + Math.max(0, ROWS - 1) * GAP + FOOTER_H + PAD;

      const scale = 2;
      const canvas = document.createElement("canvas");
      canvas.width = W * scale;
      canvas.height = H * scale;
      const ctx = canvas.getContext("2d");
      ctx.scale(scale, scale);

      // Dark luxury obsidian & gold glow backdrop
      const bg = ctx.createLinearGradient(0, 0, W, H);
      bg.addColorStop(0, "#070b14");
      bg.addColorStop(0.5, "#0d1424");
      bg.addColorStop(1, "#090d16");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);

      const glow = ctx.createRadialGradient(W / 2, 0, 20, W / 2, 40, 560);
      glow.addColorStop(0, "rgba(245, 158, 11, 0.22)");
      glow.addColorStop(1, "rgba(245, 158, 11, 0)");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, W, 380);

      // Header
      const mainTitle = state.awardsTitle || defaultAwardTitleForKey(state.awardsListKey);
      const subTitle = state.awardsSubtitle || `${state.awardsItems.length} Özel Ödül Kategorisi`;

      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillStyle = "#f59e0b";
      ctx.font = "800 13px 'Segoe UI', sans-serif";
      ctx.fillText("★  KİŞİSEL ÖDÜL TÖRENİ  ★", W / 2, PAD);

      const titleGrad = ctx.createLinearGradient(W / 2 - 260, 0, W / 2 + 260, 0);
      titleGrad.addColorStop(0, "#fef3c7");
      titleGrad.addColorStop(0.5, "#facc15");
      titleGrad.addColorStop(1, "#fef3c7");
      ctx.fillStyle = titleGrad;
      ctx.font = "900 36px 'Segoe UI', sans-serif";
      ctx.fillText(mainTitle, W / 2, PAD + 22);

      ctx.fillStyle = "#94a3b8";
      ctx.font = "500 15px 'Segoe UI', sans-serif";
      ctx.fillText(subTitle, W / 2, PAD + 68);

      // Divider line
      const lineGrad = ctx.createLinearGradient(PAD, 0, W - PAD, 0);
      lineGrad.addColorStop(0, "rgba(250,204,21,0)");
      lineGrad.addColorStop(0.5, "rgba(250,204,21,0.5)");
      lineGrad.addColorStop(1, "rgba(250,204,21,0)");
      ctx.fillStyle = lineGrad;
      ctx.fillRect(PAD, PAD + 96, W - PAD * 2, 1.5);

      // Award Cards
      const startY = PAD + HEADER_H;
      state.awardsItems.forEach((aw, idx) => {
        const col = idx % COLS;
        const row = Math.floor(idx / COLS);
        const x = PAD + col * (CARD_W + GAP);
        const y = startY + row * (CARD_H + GAP);

        ctx.save();
        drawRoundedRect(ctx, x, y, CARD_W, CARD_H, 16);
        const cardBg = ctx.createLinearGradient(x, y, x, y + CARD_H);
        cardBg.addColorStop(0, "#151f34");
        cardBg.addColorStop(1, "#0d1322");
        ctx.fillStyle = cardBg;
        ctx.fill();
        ctx.strokeStyle = "rgba(250, 204, 21, 0.34)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
        ctx.clip();

        // Top accent bar
        const topBar = ctx.createLinearGradient(x, y, x + CARD_W, y);
        topBar.addColorStop(0, "#f59e0b");
        topBar.addColorStop(1, "rgba(245, 158, 11, 0.12)");
        ctx.fillStyle = topBar;
        ctx.fillRect(x, y, CARD_W, 4);

        // Award Title Header
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillStyle = "#fde68a";
        ctx.font = "800 18px 'Segoe UI', sans-serif";
        const headText = `${aw.icon || "🏆"}  ${aw.title}`;
        ctx.fillText(headText.length > 42 ? headText.slice(0, 40) + "…" : headText, x + 18, y + 30);

        ctx.fillStyle = "rgba(250, 204, 21, 0.16)";
        ctx.fillRect(x + 18, y + 50, CARD_W - 36, 1);

        const winner = aw.winner_id ? entryMap.get(aw.winner_id) : null;
        if (winner) {
          const px = x + 18;
          const py = y + 62;
          const pw = 84;
          const ph = 116;

          ctx.save();
          drawRoundedRect(ctx, px, py, pw, ph, 9);
          ctx.clip();
          const img = imgCache.get(winner.id);
          if (img) {
            const ir = img.width / img.height;
            const cr = pw / ph;
            let sx = 0, sy = 0, sw = img.width, sh = img.height;
            if (ir > cr) { sw = img.height * cr; sx = (img.width - sw) / 2; }
            else { sh = img.width / cr; sy = (img.height - sh) / 2; }
            ctx.drawImage(img, sx, sy, sw, sh, px, py, pw, ph);
          } else {
            const cat = CATEGORIES[winner.category] || CATEGORIES.game;
            const pg = ctx.createLinearGradient(px, py, px + pw, py + ph);
            pg.addColorStop(0, cat.grad[0]);
            pg.addColorStop(1, cat.grad[1]);
            ctx.fillStyle = pg;
            ctx.fillRect(px, py, pw, ph);
            ctx.fillStyle = "rgba(255,255,255,0.28)";
            ctx.font = "900 28px 'Segoe UI', sans-serif";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(getInitials(winner.title), px + pw / 2, py + ph / 2);
          }
          ctx.restore();

          drawRoundedRect(ctx, px, py, pw, ph, 9);
          ctx.strokeStyle = "rgba(250, 204, 21, 0.7)";
          ctx.lineWidth = 1.8;
          ctx.stroke();

          // Info column
          const ix = px + pw + 16;
          const maxTextW = CARD_W - (ix - x) - 18;

          // Winner pill
          drawRoundedRect(ctx, ix, py + 2, 86, 20, 10);
          ctx.fillStyle = "#f59e0b";
          ctx.fill();
          ctx.fillStyle = "#090d16";
          ctx.font = "800 10.5px 'Segoe UI', sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText("👑 KAZANAN", ix + 43, py + 12);

          // Winner title
          ctx.textAlign = "left";
          ctx.textBaseline = "top";
          ctx.fillStyle = "#ffffff";
          ctx.font = "800 20px 'Segoe UI', sans-serif";
          let wTitle = winner.title;
          while (wTitle.length > 4 && ctx.measureText(wTitle).width > maxTextW) {
            wTitle = wTitle.slice(0, -2) + "…";
          }
          ctx.fillText(wTitle, ix, py + 30);

          // Category & score
          const cat = CATEGORIES[winner.category];
          ctx.fillStyle = "#94a3b8";
          ctx.font = "600 12.5px 'Segoe UI', sans-serif";
          const metaLine = `${cat.icon} ${cat.singular}${winner.rating > 0 ? `   ·   ★ ${formatNumber(winner.rating)}/10` : ""}`;
          ctx.fillText(metaLine, ix, py + 58);

          // Note (up to 2 lines)
          if (aw.note) {
            ctx.fillStyle = "#cbd5e1";
            ctx.font = "italic 12.5px 'Segoe UI', sans-serif";
            const words = aw.note.split(/\s+/);
            let l1 = "", l2 = "";
            for (const wd of words) {
              const test1 = (l1 + " " + wd).trim();
              if (ctx.measureText(test1).width <= maxTextW && !l2) l1 = test1;
              else {
                const test2 = (l2 + " " + wd).trim();
                if (ctx.measureText(test2).width <= maxTextW - 14) l2 = test2;
                else { l2 = l2 + "…"; break; }
              }
            }
            ctx.fillText(`“${l1}${l2 ? "" : "”"}`, ix, py + 82);
            if (l2) ctx.fillText(`${l2}”`, ix, py + 99);
          } else {
            const nomCount = (aw.nominee_ids || []).filter((nid) => nid !== aw.winner_id && entryMap.has(nid)).length;
            if (nomCount > 0) {
              ctx.fillStyle = "#64748b";
              ctx.font = "500 12px 'Segoe UI', sans-serif";
              ctx.fillText(`+${nomCount} aday arasından seçildi`, ix, py + 86);
            }
          }
        } else {
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillStyle = "#64748b";
          ctx.font = "600 14px 'Segoe UI', sans-serif";
          ctx.fillText("Henüz kazanan belirlenmedi", x + CARD_W / 2, y + 122);
        }

        ctx.restore();
      });

      // Footer
      ctx.fillStyle = "#64748b";
      ctx.font = "500 12.5px 'Segoe UI', sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(`Tarih: ${formatDateTR(todayStr())}`, PAD, H - PAD - 8);
      ctx.textAlign = "right";
      ctx.fillText("Medya Günlüğü — Kişisel Ödül Töreni", W - PAD, H - PAD - 8);

      const a = document.createElement("a");
      const safeName = mainTitle.toLowerCase().replace(/[^a-z0-9çğıöşü]+/gi, "-").replace(/^-|-$/g, "");
      a.download = `${safeName || "yilin-odulleri"}.png`;
      a.href = canvas.toDataURL("image/png");
      a.click();
      toast("Ödül afişi PNG olarak indirildi 📸", "success");
    } catch (err) {
      toast("Afiş oluşturulamadı: " + err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "📸 Ödül Afişi (PNG)";
    }
  }

  /* -------------------- Stats / Year Wrapped View -------------------- */

  function renderStats() {
    const year = state.statsYear;
    $("#statsHeading").textContent = year === "all" ? "Tüm Zamanlar Özeti" : `${year} Yıl Özeti`;

    const scoped = state.entries.filter((e) => year === "all" || entryYear(e) === year);
    const completed = scoped.filter((e) => e.status === "completed");
    const rated = scoped.filter((e) => e.rating > 0);
    const avgRating = rated.length
      ? (rated.reduce((s, e) => s + e.rating, 0) / rated.length).toFixed(1)
      : "—";

    const durations = completed
      .map((e) => calcDaysBetween(e.start_date, e.end_date))
      .filter((d) => d !== null);
    const avgDays = durations.length
      ? Math.round(durations.reduce((s, d) => s + d, 0) / durations.length)
      : null;

    const totalGameHours = scoped
      .filter((e) => e.category === "game")
      .reduce((s, e) => s + (Number(e.progress_current) || 0), 0);

    $("#statsKpis").innerHTML = `
      <div class="kpi-card" style="--kpi-color:#10b981">
        <div class="kpi-label"><span>Bitirilen Yapım</span><span>✅</span></div>
        <div class="kpi-value">${completed.length}</div>
        <div class="kpi-foot">Toplam ${scoped.length} kayıt içinde</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#facc15">
        <div class="kpi-label"><span>Ortalama Puan</span><span>⭐</span></div>
        <div class="kpi-value">${avgRating}</div>
        <div class="kpi-foot">${scoped.filter((e) => e.favorite).length} favori seçildi</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#38bdf8">
        <div class="kpi-label"><span>Toplam Oyun Süresi</span><span>🎮</span></div>
        <div class="kpi-value">${formatNumber(totalGameHours)}<small style="font-size:14px;font-weight:600;color:var(--text-muted)"> saat</small></div>
        <div class="kpi-foot">Oyun kategorisindeki süre toplamı</div>
      </div>
      <div class="kpi-card" style="--kpi-color:#a855f7">
        <div class="kpi-label"><span>Ort. Bitirme Süresi</span><span>⏱️</span></div>
        <div class="kpi-value">${avgDays !== null ? avgDays + " gün" : "—"}</div>
        <div class="kpi-foot">${durations.length} tarihli tamamlama</div>
      </div>
    `;

    // Monthly bar chart
    const monthCounts = new Array(12).fill(0);
    for (const e of completed) {
      const refDate = e.end_date || e.start_date;
      if (refDate && refDate.length >= 7) {
        const m = parseInt(refDate.slice(5, 7), 10) - 1;
        if (m >= 0 && m < 12) monthCounts[m]++;
      }
    }
    const maxM = Math.max(1, ...monthCounts);
    $("#statsMonthChart").innerHTML = monthCounts.map((c, idx) => {
      const hPct = c > 0 ? Math.max(10, Math.round((c / maxM) * 100)) : 3;
      return `
        <div class="month-col">
          <span class="month-val">${c || ""}</span>
          <div class="month-bar" style="height:${hPct}%;opacity:${c ? 1 : 0.2}"></div>
          <span class="month-lbl">${MONTHS_TR[idx]}</span>
        </div>`;
    }).join("");

    // Category distribution & sum
    const maxCat = Math.max(1, ...Object.keys(CATEGORIES).map((k) => scoped.filter((e) => e.category === k).length));
    $("#statsCatBars").innerHTML = Object.entries(CATEGORIES).map(([k, cat]) => {
      const items = scoped.filter((e) => e.category === k);
      const done = items.filter((e) => e.status === "completed").length;
      const sumProg = items.reduce((s, e) => s + (Number(e.progress_current) || 0), 0);
      const pct = Math.round((items.length / maxCat) * 100);
      return `
        <div class="csb-row">
          <div class="csb-top">
            <span>${cat.icon} <strong>${cat.label}</strong></span>
            <span style="color:var(--text-muted)">${done} bitti / ${items.length} toplam${sumProg > 0 ? ` · ${formatNumber(sumProg)} ${cat.unit}` : ""}</span>
          </div>
          <div class="csb-track"><div class="csb-fill" style="width:${pct}%;background:${cat.color}"></div></div>
        </div>`;
    }).join("");

    // Top Rated
    const topRated = [...scoped]
      .filter((e) => e.rating > 0)
      .sort((a, b) => b.rating - a.rating || Number(b.favorite) - Number(a.favorite))
      .slice(0, 12);
    const topWrap = $("#statsTopRated");
    if (!topRated.length) {
      topWrap.innerHTML = `<div style="color:var(--text-muted);font-size:13px">Bu dönemde henüz puanlanmış kayıt yok.</div>`;
    } else {
      topWrap.innerHTML = topRated.map((e) => {
        const cat = CATEGORIES[e.category];
        return `
          <div class="media-card" style="--card-accent:${cat.color}" data-open-id="${e.id}">
            <div class="card-poster" style="aspect-ratio:2/2.6">
              ${renderPosterHtml(e)}
              <div class="poster-badges-top">
                <span class="cat-tag">${cat.icon}</span>
                <span class="rating-badge">★ ${formatNumber(e.rating)}</span>
              </div>
            </div>
            <div class="card-body" style="padding:8px 10px">
              <div class="card-title" style="font-size:12.5px">${esc(e.title)}</div>
            </div>
          </div>`;
      }).join("");
    }
  }

  /* -------------------- Settings / Backup / Seed -------------------- */

  const SE_SAMPLE_BY_CAT = {
    game: "Elden Ring",
    movie: "Dune",
    series: "Severance",
    anime: "Frieren",
    manga: "Bakapple",
    book: "Dune",
  };

  async function saveSearchEngines() {
    try {
      const res = await api("/api/settings/search-engines", {
        method: "PUT",
        body: JSON.stringify({ search_engines: state.searchEngines }),
      });
      state.searchEngines = res.search_engines;
      renderSearchEnginesSettings();
      toast("Arama motorları kaydedildi ✓", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderSearchEnginesSettings() {
    const cat = state.settingsSeCategory;
    $$("#seCatTabs .pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.seCat === cat);
    });

    const list = state.searchEngines[cat] || [];
    const sample = SE_SAMPLE_BY_CAT[cat] || "Ornek";
    const wrap = $("#seList");

    if (!list.length) {
      wrap.innerHTML = `<div style="color:var(--text-muted);font-size:13px;padding:12px;border:1px dashed var(--border);border-radius:10px">Bu kategori için arama motoru yok. Aşağıdan yeni bir URL şablonu ekleyebilirsin.</div>`;
      return;
    }

    wrap.innerHTML = list.map((eng, idx) => `
      <div class="se-item" data-se-idx="${idx}">
        <div class="se-item-main">
          <div class="se-item-name">
            <span>${esc(eng.name)}</span>
            ${idx === 0 ? `<span class="se-primary-badge">Varsayılan</span>` : ""}
          </div>
          <div class="se-item-url">${esc(eng.url)}</div>
          <div class="se-item-preview">Örnek (${esc(sample)}): ${esc(buildSearchUrl(eng.url, sample))}</div>
        </div>
        <div class="se-item-actions">
          <button type="button" class="btn-secondary btn-xs" data-se-test="${idx}" title="Örnek isimle tarayıcıda test et">Test ↗</button>
          ${idx > 0 ? `<button type="button" class="btn-secondary btn-xs" data-se-move="${idx}" data-dir="-1" title="Yukarı">↑</button>` : ""}
          ${idx < list.length - 1 ? `<button type="button" class="btn-secondary btn-xs" data-se-move="${idx}" data-dir="1" title="Aşağı">↓</button>` : ""}
          <button type="button" class="btn-danger-outline btn-xs" data-se-del="${idx}" title="Sil">✕</button>
        </div>
      </div>`).join("");
  }

  async function loadEpisodeSettings() {
    try {
      const res = await api("/api/settings/episodes");
      if (res.settings) {
        state.epSettings = { ...state.epSettings, ...res.settings };
      }
      if ($("#setEpTitles")) {
        $("#setEpTitles").checked = state.epSettings.fetch_titles !== false;
        $("#setEpDates").checked = state.epSettings.fetch_dates_runtime !== false;
        $("#setEpFiller").checked = state.epSettings.fetch_filler !== false;
        $("#setTmdbKey").value = state.epSettings.tmdb_api_key || "";
        $("#setTmdbLang").value = state.epSettings.tmdb_language || "tr-TR";
      }
    } catch {
      // ignore
    }
  }

  async function saveEpisodeSettings() {
    const payload = {
      fetch_titles: $("#setEpTitles").checked,
      fetch_dates_runtime: $("#setEpDates").checked,
      fetch_filler: $("#setEpFiller").checked,
      tmdb_api_key: $("#setTmdbKey").value.trim(),
      tmdb_language: $("#setTmdbLang").value,
    };
    try {
      const res = await api("/api/settings/episodes", {
        method: "PUT",
        body: JSON.stringify({ settings: payload }),
      });
      state.epSettings = res.settings;
      toast("Bölüm detay ayarları kaydedildi ✓", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function loadMalSyncStatus() {
    try {
      const s = await api("/api/sync/mal/status");
      if (s.username && !$("#malUsernameInput").value) {
        $("#malUsernameInput").value = s.username;
      }
      const badge = $("#malStatusBadge");
      if (s.linked_count > 0) {
        badge.textContent = `${s.linked_count} MAL kaydı bağlı${s.last_sync ? ` · Son: ${s.last_sync.slice(0, 16)}` : ""}`;
      } else {
        badge.textContent = "API Key Gerekmez";
      }
      const fillBar = $("#malCoverFillBar");
      if (s.missing_covers > 0) {
        fillBar.style.display = "flex";
        $("#malMissingCoverText").textContent = `${s.missing_covers} MAL kaydında kapak eksik`;
      } else {
        fillBar.style.display = "none";
      }
    } catch {
      // ignore
    }
  }

  function showMalResult(text, isWarn = false) {
    const el = $("#malResultBanner");
    el.textContent = text;
    el.className = `mal-result-banner${isWarn ? " warn" : ""}`;
    el.style.display = "block";
  }

  async function handleMalUsernameSync(ev) {
    ev.preventDefault();
    const username = $("#malUsernameInput").value.trim();
    if (!username) {
      toast("Lütfen MAL kullanıcı adını yaz.", "error");
      return;
    }
    const include_anime = $("#malIncAnime").checked;
    const include_manga = $("#malIncManga").checked;
    const mode = $("#malSyncMode").value;

    const btn = $("#btnMalSyncUser");
    btn.disabled = true;
    btn.textContent = "⏳ MAL'dan çekiliyor...";
    try {
      const res = await api("/api/sync/mal/username", {
        method: "POST",
        body: JSON.stringify({ username, include_anime, include_manga, mode }),
      });
      const warnSuffix = res.warnings?.length ? ` (Uyarı: ${res.warnings.join(" | ")})` : "";
      showMalResult(
        `✅ ${username} senkronize edildi: ${res.added} yeni eklendi, ${res.updated} güncellendi, ${res.skipped} atlandı (Toplam ${res.total} kayıt).${warnSuffix}`,
        Boolean(res.warnings?.length)
      );
      toast(`MAL senkronizasyonu tamamlandı (${res.added} yeni, ${res.updated} güncel) ✓`, "success");
      await loadEntries();
      await loadMalSyncStatus();
    } catch (err) {
      showMalResult(`⚠️ ${err.message}`, true);
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🔄 MAL'dan Senkronize Et";
    }
  }

  async function handleMalXmlUpload(file) {
    if (!file) return;
    const mode = $("#malSyncMode").value;
    const lbl = $("#lblMalXmlUpload");
    lbl.style.opacity = "0.65";
    showMalResult(`⏳ "${file.name}" ayrıştırılıyor...`, false);
    try {
      const b64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Dosya okunamadı."));
        reader.readAsDataURL(file);
      });
      const res = await api("/api/sync/mal/xml", {
        method: "POST",
        body: JSON.stringify({ content_base64: b64, filename: file.name, mode }),
      });
      const kind = res.media_type === "manga" ? "Manga" : "Anime";
      showMalResult(
        `✅ MAL ${kind} XML aktarıldı: ${res.added} yeni eklendi, ${res.updated} güncellendi, ${res.skipped} atlandı (Toplam ${res.total} kayıt).`
      );
      toast(`MAL ${kind} listesi aktarıldı ✓`, "success");
      await loadEntries();
      await loadMalSyncStatus();
    } catch (err) {
      showMalResult(`⚠️ ${err.message}`, true);
      toast(err.message, "error");
    } finally {
      lbl.style.opacity = "1";
    }
  }

  async function handleMalFillCovers() {
    const btn = $("#btnMalFillCovers");
    btn.disabled = true;
    btn.textContent = "⏳ Kapaklar çekiliyor...";
    try {
      const res = await api("/api/sync/mal/fill-covers", {
        method: "POST",
        body: JSON.stringify({ limit: 12 }),
      });
      toast(`${res.filled} dikey kapak indirildi!${res.remaining > 0 ? ` (${res.remaining} kaldı)` : ""}`, "success");
      await loadEntries();
      await loadMalSyncStatus();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "🖼️ Eksik Kapakları Çek";
    }
  }

  async function exportJsonBackup() {
    try {
      const data = await api("/api/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `medya-gunlugu-yedek-${todayStr()}.json`;
      a.click();
      URL.revokeObjectURL(url);
      toast("Tam yedek (JSON) indirildi 💾", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function exportCsvBackup() {
    if (!state.entries.length) {
      toast("Dışa aktarılacak kayıt yok.", "error");
      return;
    }
    const headers = ["İsim", "Kategori", "Durum", "Başlangıç", "Bitiş", "İlerleme", "Toplam", "Birim", "Puan", "Favori", "Platform/Yazar", "Notlar"];
    const csvEsc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = state.entries.map((e) => [
      e.title,
      CATEGORIES[e.category]?.singular || e.category,
      getStatusLabel(e.status, e.category),
      e.start_date,
      e.end_date,
      e.progress_current,
      e.progress_total,
      e.progress_unit,
      e.rating || "",
      e.favorite ? "Evet" : "Hayır",
      e.platform_meta,
      e.notes,
    ].map(csvEsc).join(","));

    const bom = "\uFEFF";
    const blob = new Blob([bom + headers.map(csvEsc).join(",") + "\n" + rows.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `medya-gunlugu-${todayStr()}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast("CSV dosyası indirildi 📄", "success");
  }

  async function handleImportJsonFile(file, mode) {
    if (!file) return;
    if (mode === "replace" && !confirm("Mevcut TÜM kayıtlar ve Tier List'ler silinip bu yedek yüklenecek. Emin misin?")) {
      return;
    }
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await api("/api/import", {
        method: "POST",
        body: JSON.stringify({ mode, data: parsed }),
      });
      toast(`${res.imported_count} kayıt başarıyla içe aktarıldı ✓`, "success");
      await loadSearchEngines();
      await loadGifs();
      await loadEntries();
    } catch (err) {
      toast("Yedek yüklenemedi: " + err.message, "error");
    }
  }

  async function seedSampleData() {
    try {
      const res = await api("/api/seed-sample", { method: "POST" });
      toast(`${res.added} örnek kayıt eklendi ✨`, "success");
      await loadEntries();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function launchDesktopWidget() {
    try {
      await api("/api/launch-widget", { method: "POST" });
      toast("Masaüstü Widget başlatılıyor 📌", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function shutdownServer() {
    if (!confirm("Yerel uygulama sunucusu kapatılsın mı?")) return;
    try {
      await api("/api/shutdown", { method: "POST" });
      document.body.innerHTML = `<div style="display:flex;height:100vh;align-items:center;justify-content:center;flex-direction:column;gap:12px;color:#cbd5e1;font-family:sans-serif">
        <div style="font-size:40px">👋</div>
        <h2>Medya Günlüğü kapatıldı</h2>
        <p style="color:#64748b">Bu pencereyi güvenle kapatabilirsin.</p>
      </div>`;
    } catch (err) {
      toast(err.message, "error");
    }
  }

  /* -------------------- Event Binding -------------------- */

  function bindGlobalEvents() {
    // Sidebar nav
    $$(".sidebar .nav-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchView(btn.dataset.view, btn.dataset.cat ?? null);
      });
    });

    $("#btnToggleSidebar").addEventListener("click", () => {
      $("#sidebar").classList.toggle("open");
    });

    $("#btnNewEntry").addEventListener("click", () => openEntryModal());
    $("#btnDashAddActive").addEventListener("click", () => openEntryModal());
    $("#btnDashSeeAll").addEventListener("click", () => switchView("library", "all"));
    $("#btnLaunchWidgetTop").addEventListener("click", launchDesktopWidget);
    $("#btnQuickAwards").addEventListener("click", () => switchView("awards"));
    $("#btnQuickTierList").addEventListener("click", () => switchView("tierlist"));

    // Global search
    $("#globalSearch").addEventListener("input", (ev) => {
      state.searchQuery = ev.target.value;
      if (state.currentView !== "library" && state.searchQuery.trim()) {
        switchView("library", "all");
      } else if (state.currentView === "library") {
        renderLibrary();
      }
    });

    // Keyboard shortcuts (Ctrl+K search, Esc close modal)
    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        $("#globalSearch").focus();
        $("#globalSearch").select();
      } else if (ev.key === "Escape") {
        closeEntryModal();
        closeYoutubeModal();
        closeGifModal();
        closeEpisodesModal();
        closeAwardModal();
        hideQuickTierPopover();
        hideSearchPopover();
      }
    });

    // Close popovers on outside click
    document.addEventListener("click", (ev) => {
      const pop = $("#quickTierPopover");
      if (pop.style.display === "block" && !pop.contains(ev.target)) {
        hideQuickTierPopover();
      }
      const spop = $("#searchEnginePopover");
      if (spop.style.display === "block" && !spop.contains(ev.target)) {
        hideSearchPopover();
      }
    });

    $("#sepCustomizeBtn").addEventListener("click", () => {
      const cat = $("#sepCustomizeBtn").dataset.cat;
      hideSearchPopover();
      if (cat) state.settingsSeCategory = cat;
      switchView("settings");
    });

    // Library filters
    $$("#statusPills .pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.libraryStatus = pill.dataset.status;
        renderLibrary();
      });
    });

    $("#filterYear").addEventListener("change", (ev) => {
      state.libraryYear = ev.target.value;
      renderLibrary();
    });

    $("#filterSort").addEventListener("change", (ev) => {
      state.librarySort = ev.target.value;
      renderLibrary();
    });

    $("#filterFav").addEventListener("change", (ev) => {
      state.libraryFavOnly = ev.target.checked;
      renderLibrary();
    });

    $$(".vt-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.libraryMode = btn.dataset.mode;
        renderLibrary();
      });
    });

    $("#btnClearFilters").addEventListener("click", () => {
      state.libraryStatus = "all";
      state.libraryYear = "all";
      state.libraryFavOnly = false;
      state.searchQuery = "";
      $("#globalSearch").value = "";
      renderLibrary();
    });

    // Delegated clicks inside main area (open entry, fav toggle, search, episodes, quick +1, quick done, goto cat)
    $(".main-area").addEventListener("click", async (ev) => {
      const epBtn = ev.target.closest("[data-ep-id]");
      if (epBtn) {
        ev.stopPropagation();
        openEpisodesModal(Number(epBtn.dataset.epId));
        return;
      }

      const searchBtn = ev.target.closest("[data-search-id]");
      if (searchBtn) {
        ev.stopPropagation();
        const id = Number(searchBtn.dataset.searchId);
        const entry = state.entries.find((e) => e.id === id);
        if (entry) showSearchPopoverForEntry(entry, ev.clientX, ev.clientY);
        return;
      }

      const favBtn = ev.target.closest("[data-fav-id]");
      if (favBtn) {
        ev.stopPropagation();
        const id = Number(favBtn.dataset.favId);
        const entry = state.entries.find((e) => e.id === id);
        if (!entry) return;
        try {
          await api(`/api/entries/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ favorite: !entry.favorite }),
          });
          await loadEntries();
        } catch (err) { toast(err.message, "error"); }
        return;
      }

      const incBtn = ev.target.closest("[data-inc-id]");
      if (incBtn) {
        ev.stopPropagation();
        const id = Number(incBtn.dataset.incId);
        const entry = state.entries.find((e) => e.id === id);
        if (!entry) return;
        const nextVal = (Number(entry.progress_current) || 0) + 1;
        try {
          await api(`/api/entries/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ progress_current: nextVal }),
          });
          toast(`${entry.title}: ${formatNumber(nextVal)} ${entry.progress_unit}`, "success");
          await loadEntries();
        } catch (err) { toast(err.message, "error"); }
        return;
      }

      const doneBtn = ev.target.closest("[data-done-id]");
      if (doneBtn) {
        ev.stopPropagation();
        const id = Number(doneBtn.dataset.doneId);
        const entry = state.entries.find((e) => e.id === id);
        if (!entry) return;
        const patch = { status: "completed", end_date: entry.end_date || todayStr() };
        if (entry.progress_total > 0 && entry.progress_current < entry.progress_total) {
          patch.progress_current = entry.progress_total;
        }
        try {
          await api(`/api/entries/${id}`, {
            method: "PATCH",
            body: JSON.stringify(patch),
          });
          toast(`Tebrikler! "${entry.title}" bitirildi ✅`, "success");
          await loadEntries();
        } catch (err) { toast(err.message, "error"); }
        return;
      }

      const gotoCat = ev.target.closest("[data-goto-cat]");
      if (gotoCat) {
        switchView("library", gotoCat.dataset.gotoCat);
        return;
      }

      const openCard = ev.target.closest("[data-open-id]");
      if (openCard) {
        const id = Number(openCard.dataset.openId);
        const entry = state.entries.find((e) => e.id === id);
        if (entry) openEntryModal(entry);
      }
    });

    // Modal events
    $("#btnCloseModal").addEventListener("click", closeEntryModal);
    $("#btnCancelModal").addEventListener("click", closeEntryModal);
    $("#entryModal").addEventListener("click", (ev) => {
      if (ev.target === $("#entryModal")) closeEntryModal();
    });

    $$("#categoryPicker .cat-chip").forEach((chip) => {
      chip.addEventListener("click", () => setModalCategory(chip.dataset.cat));
    });

    $("#fProgUnit").addEventListener("input", () => {
      $("#fProgUnit").dataset.userEdited = "1";
    });

    $("#fStatus").addEventListener("change", (ev) => {
      if (ev.target.value === "completed" && !$("#fEndDate").value) {
        $("#fEndDate").value = todayStr();
      }
      if (ev.target.value === "in_progress" && !$("#fStartDate").value) {
        $("#fStartDate").value = todayStr();
      }
    });

    $$("[data-today]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $(`#${btn.dataset.today}`).value = todayStr();
      });
    });

    $("#fRating").addEventListener("input", (ev) => updateRatingDisplay(ev.target.value));
    $("#fTitle").addEventListener("input", renderModalSearchStrip);
    $("#fCoverUrl").addEventListener("input", (ev) => updateCoverPreview(ev.target.value.trim()));
    $("#btnClearCover").addEventListener("click", () => {
      $("#fCoverUrl").value = "";
      updateCoverPreview("");
    });

    $("#fCoverFile").addEventListener("change", (ev) => {
      if (ev.target.files?.[0]) uploadCoverFile(ev.target.files[0]);
      ev.target.value = "";
    });

    // Allow pasting screenshot/image directly while Entry or GIF modal is open!
    document.addEventListener("paste", (ev) => {
      const entryOpen = $("#entryModal").classList.contains("open");
      const gifOpen = $("#gifModal").classList.contains("open");
      if (!entryOpen && !gifOpen) return;
      const items = ev.clipboardData?.items || [];
      for (const item of items) {
        if (item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) {
            if (gifOpen) uploadGifFile(file);
            else uploadCoverFile(file);
          }
          break;
        }
      }
    });

    $("#btnOnlineSearch").addEventListener("click", handleOnlineSearch);
    $("#onlineSearchInput").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        handleOnlineSearch();
      }
    });

    $("#entryForm").addEventListener("submit", saveEntryFromModal);
    $("#btnDeleteEntry").addEventListener("click", deleteEditingEntry);
    $("#btnOpenEpisodesFromEntry").addEventListener("click", () => {
      const id = state.editingId;
      if (!id) return;
      closeEntryModal();
      openEpisodesModal(id);
    });

    // Episodes Modal events
    $("#btnCloseEpisodesModal").addEventListener("click", closeEpisodesModal);
    $("#episodesModal").addEventListener("click", (ev) => {
      if (ev.target === $("#episodesModal")) closeEpisodesModal();
    });
    $("#btnEpExportPng").addEventListener("click", exportEpisodesHeatmapPng);
    $("#btnEpFetchOnline").addEventListener("click", fetchOnlineEpisodesForModal);
    $("#btnEpToggleFetchOpts").addEventListener("click", () => {
      const bar = $("#epFetchOptsBar");
      bar.style.display = bar.style.display === "none" ? "flex" : "none";
    });
    $("#btnEpBulkAdd").addEventListener("click", () => {
      const s = Math.max(1, parseInt($("#epAddSeason").value, 10) || 1);
      const c = Math.max(1, Math.min(500, parseInt($("#epAddCount").value, 10) || 12));
      bulkAddEpisodes(s, c);
    });
    $$("[data-ep-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.epViewMode = btn.dataset.epView;
        renderEpisodesModal();
      });
    });
    $("#epCanvasArea").addEventListener("click", async (ev) => {
      const delSeason = ev.target.closest("[data-del-season]");
      if (delSeason && state.epEntry) {
        const sNum = delSeason.dataset.delSeason;
        if (!confirm(`Sezon ${sNum} içindeki tüm bölüm puanları silinsin mi?`)) return;
        try {
          const res = await api(`/api/entries/${state.epEntry.id}/episodes?season=${sNum}`, { method: "DELETE" });
          state.epEntry = res.entry;
          state.epList = res.episodes || [];
          state.epStats = res.stats || null;
          state.epSelectedKey = null;
          renderEpisodesModal();
          await loadEntries();
          toast(`Sezon ${sNum} silindi.`, "info");
        } catch (err) {
          toast(err.message, "error");
        }
        return;
      }
      const tile = ev.target.closest("[data-select-ep]");
      if (tile) {
        state.epSelectedKey = tile.dataset.selectEp;
        renderEpisodesModal();
      }
    });
    $("#epQuickScores").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-qscore]");
      if (!btn) return;
      const val = Number(btn.dataset.qscore);
      $("#epEdScoreSlider").value = String(val);
      $("#epEdScoreVal").textContent = val > 0 ? `★ ${formatNumber(val)}` : "Puansız";
      if (val > 0) $("#epEdWatched").checked = true;
      saveSelectedEpisode(val, true);
    });
    $("#epEdScoreSlider").addEventListener("input", (ev) => {
      const v = parseFloat(ev.target.value) || 0;
      $("#epEdScoreVal").textContent = v > 0 ? `★ ${formatNumber(v)}` : "Puansız";
      if (v > 0) $("#epEdWatched").checked = true;
    });
    $("#btnEpSaveOne").addEventListener("click", () => saveSelectedEpisode(null, false));
    $("#epEdNote").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        saveSelectedEpisode(null, false);
      }
    });
    $("#btnEpPrev").addEventListener("click", () => {
      const idx = state.epList.findIndex((e) => epKey(e) === state.epSelectedKey);
      if (idx > 0) {
        state.epSelectedKey = epKey(state.epList[idx - 1]);
        renderEpisodesModal();
      }
    });
    $("#btnEpNext").addEventListener("click", () => {
      const idx = state.epList.findIndex((e) => epKey(e) === state.epSelectedKey);
      if (idx >= 0 && idx < state.epList.length - 1) {
        state.epSelectedKey = epKey(state.epList[idx + 1]);
        renderEpisodesModal();
      }
    });
    $("#btnEpMarkUpTo").addEventListener("click", async () => {
      if (!state.epEntry || !state.epSelectedKey) return;
      const ep = state.epList.find((e) => epKey(e) === state.epSelectedKey);
      if (!ep) return;
      try {
        const res = await api(`/api/entries/${state.epEntry.id}/episodes/mark-up-to`, {
          method: "POST",
          body: JSON.stringify({
            season: ep.season,
            episode_number: ep.episode_number,
            sync_progress: $("#epAutoSyncProg").checked,
          }),
        });
        state.epEntry = res.entry;
        state.epList = res.episodes || [];
        state.epStats = res.stats || null;
        renderEpisodesModal();
        await loadEntries();
        toast(`S${ep.season} B${ep.episode_number}'e kadar tüm bölümler izlendi işaretlendi ✅`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("#btnEpDeleteOne").addEventListener("click", async () => {
      if (!state.epEntry || !state.epSelectedKey) return;
      const ep = state.epList.find((e) => epKey(e) === state.epSelectedKey);
      if (!ep || !confirm(`S${ep.season} B${ep.episode_number} silinsin mi?`)) return;
      try {
        const res = await api(`/api/entries/${state.epEntry.id}/episodes?season=${ep.season}&episode=${ep.episode_number}`, { method: "DELETE" });
        state.epEntry = res.entry;
        state.epList = res.episodes || [];
        state.epStats = res.stats || null;
        state.epSelectedKey = null;
        renderEpisodesModal();
        await loadEntries();
        toast("Bölüm silindi.", "info");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Tier list toolbar events
    $("#tierYear").addEventListener("change", (ev) => {
      state.tierYear = ev.target.value;
      loadAndRenderTierList();
    });
    $("#tierCategory").addEventListener("change", (ev) => {
      state.tierCategory = ev.target.value;
      loadAndRenderTierList();
    });
    $("#tierScope").addEventListener("change", (ev) => {
      state.tierScope = ev.target.value;
      loadAndRenderTierList();
    });
    $("#tierTitleInput").addEventListener("input", (ev) => {
      state.tierTitle = ev.target.value;
      scheduleTierSave();
    });
    $("#btnTierAutoFill").addEventListener("click", autoFillTiersByRating);
    $("#btnTierAddRow").addEventListener("click", addCustomTierRow);
    $("#btnTierReset").addEventListener("click", resetTierPlacements);
    $("#btnTierExportPng").addEventListener("click", exportTierListToPng);

    // Personal Awards events
    $("#awardsListSelect").addEventListener("change", (ev) => {
      state.awardsListKey = ev.target.value;
      loadAndRenderAwards();
    });
    $("#btnNewAwardList").addEventListener("click", createCustomAwardList);
    $("#btnDeleteAwardList").addEventListener("click", deleteCurrentAwardList);
    $("#awardsTitleInput").addEventListener("input", (ev) => {
      state.awardsTitle = ev.target.value;
      scheduleAwardsSave();
    });
    $("#awardsSubtitleInput").addEventListener("input", (ev) => {
      state.awardsSubtitle = ev.target.value;
      scheduleAwardsSave();
    });
    $("#btnAddAwardCategory").addEventListener("click", () => openAwardModal());
    $("#awardsTemplateSelect").addEventListener("change", (ev) => {
      if (ev.target.value) {
        applyAwardTemplate(ev.target.value);
        ev.target.value = "";
      }
    });
    $("#btnAwardsExportPng").addEventListener("click", exportAwardsToPng);

    // Delegated clicks inside awards grid
    $("#awardsGrid").addEventListener("click", (ev) => {
      const moveBtn = ev.target.closest("[data-aw-move]");
      if (moveBtn) {
        const id = moveBtn.dataset.awMove;
        const dir = Number(moveBtn.dataset.dir);
        const idx = state.awardsItems.findIndex((a) => a.id === id);
        const nextIdx = idx + dir;
        if (idx >= 0 && nextIdx >= 0 && nextIdx < state.awardsItems.length) {
          [state.awardsItems[idx], state.awardsItems[nextIdx]] = [state.awardsItems[nextIdx], state.awardsItems[idx]];
          renderAwardsGrid();
          scheduleAwardsSave();
        }
        return;
      }

      const delBtn = ev.target.closest("[data-del-award]");
      if (delBtn) {
        const id = delBtn.dataset.delAward;
        const aw = state.awardsItems.find((a) => a.id === id);
        if (!aw || !confirm(`"${aw.title}" başlığı silinsin mi?`)) return;
        state.awardsItems = state.awardsItems.filter((a) => a.id !== id);
        renderAwardsGrid();
        scheduleAwardsSave();
        toast("Ödül başlığı silindi.", "info");
        return;
      }

      const crownBtn = ev.target.closest("[data-crown-award]");
      if (crownBtn) {
        const aw = state.awardsItems.find((a) => a.id === crownBtn.dataset.crownAward);
        const newWinnerId = Number(crownBtn.dataset.crownEntry);
        if (aw && newWinnerId) {
          const prevWinner = aw.winner_id;
          aw.winner_id = newWinnerId;
          aw.nominee_ids = (aw.nominee_ids || []).filter((id) => id !== newWinnerId);
          if (prevWinner && prevWinner !== newWinnerId && !aw.nominee_ids.includes(prevWinner)) {
            aw.nominee_ids.push(prevWinner);
          }
          renderAwardsGrid();
          scheduleAwardsSave();
          toast("Yeni kazanan taçlandırıldı 👑", "success");
        }
        return;
      }

      const editEl = ev.target.closest("[data-edit-award]");
      if (editEl) {
        const aw = state.awardsItems.find((a) => a.id === editEl.dataset.editAward);
        if (aw) openAwardModal(aw);
      }
    });

    // Award Modal events
    $("#btnCloseAwardModal").addEventListener("click", closeAwardModal);
    $("#btnCancelAwardModal").addEventListener("click", closeAwardModal);
    $("#awardModal").addEventListener("click", (ev) => {
      if (ev.target === $("#awardModal")) closeAwardModal();
    });
    $("#awEmojiBar").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".emoji-btn");
      if (btn) $("#awIcon").value = btn.textContent.trim();
    });
    $("#tabPickWinner").addEventListener("click", () => {
      state.awardModalMode = "winner";
      updateAwardPickerTabs();
      renderAwardEntryPicker();
    });
    $("#tabPickNominees").addEventListener("click", () => {
      state.awardModalMode = "nominees";
      updateAwardPickerTabs();
      renderAwardEntryPicker();
    });
    $("#awSearchEntry").addEventListener("input", renderAwardEntryPicker);
    $("#awCatFilter").addEventListener("change", renderAwardEntryPicker);
    $("#awOnlyListYear").addEventListener("change", renderAwardEntryPicker);
    $("#awardForm").addEventListener("submit", saveAwardFromModal);
    $("#btnDeleteAwardCategory").addEventListener("click", () => {
      if (!state.editingAwardId) return;
      const aw = state.awardsItems.find((a) => a.id === state.editingAwardId);
      if (!confirm(`"${aw?.title || "Bu başlık"}" silinsin mi?`)) return;
      state.awardsItems = state.awardsItems.filter((a) => a.id !== state.editingAwardId);
      closeAwardModal();
      renderAwardsGrid();
      scheduleAwardsSave();
      toast("Ödül başlığı silindi.", "info");
    });

    // Stats year selector
    $("#statsYearSelect").addEventListener("change", (ev) => {
      state.statsYear = ev.target.value;
      renderStats();
    });

    // Settings — Search Engines (Issue #3)
    $$("#seCatTabs .pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.settingsSeCategory = pill.dataset.seCat;
        renderSearchEnginesSettings();
      });
    });

    $("#seAddForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const cat = state.settingsSeCategory;
      const name = $("#seNewName").value.trim();
      const url = $("#seNewUrl").value.trim();
      if (!url) return;
      if (!/^https?:\/\//i.test(url)) {
        toast("URL http:// veya https:// ile başlamalı.", "error");
        return;
      }
      const list = [...(state.searchEngines[cat] || [])];
      list.push({
        id: `se_${cat}_${Date.now().toString(36)}`,
        name: name || url.replace(/^https?:\/\/(www\.)?/i, "").split("/")[0],
        url,
      });
      state.searchEngines[cat] = list;
      $("#seNewName").value = "";
      $("#seNewUrl").value = "";
      await saveSearchEngines();
    });

    $("#seList").addEventListener("click", async (ev) => {
      const cat = state.settingsSeCategory;
      const list = [...(state.searchEngines[cat] || [])];

      const testBtn = ev.target.closest("[data-se-test]");
      if (testBtn) {
        const eng = list[Number(testBtn.dataset.seTest)];
        if (eng) openExternalSearch(eng, SE_SAMPLE_BY_CAT[cat] || "Test");
        return;
      }

      const moveBtn = ev.target.closest("[data-se-move]");
      if (moveBtn) {
        const idx = Number(moveBtn.dataset.seMove);
        const nextIdx = idx + Number(moveBtn.dataset.dir);
        if (nextIdx >= 0 && nextIdx < list.length) {
          [list[idx], list[nextIdx]] = [list[nextIdx], list[idx]];
          state.searchEngines[cat] = list;
          await saveSearchEngines();
        }
        return;
      }

      const delBtn = ev.target.closest("[data-se-del]");
      if (delBtn) {
        const idx = Number(delBtn.dataset.seDel);
        list.splice(idx, 1);
        state.searchEngines[cat] = list;
        await saveSearchEngines();
      }
    });

    $("#btnResetSearchEngines").addEventListener("click", async () => {
      const cat = state.settingsSeCategory;
      if (!confirm(`${CATEGORIES[cat].label} kategorisinin arama motorları varsayılanlara döndürülsün mü?`)) return;
      state.searchEngines[cat] = structuredClone(state.defaultSearchEngines[cat] || []);
      await saveSearchEngines();
    });

    // YouTube Archive events
    $("#btnNewYoutube").addEventListener("click", () => openYoutubeModal());
    $("#ytSearchInput").addEventListener("input", (ev) => { state.ytSearch = ev.target.value; renderYoutubeView(); });
    $("#ytYearFilter").addEventListener("change", (ev) => { state.ytYear = ev.target.value; renderYoutubeView(); });
    $("#ytSort").addEventListener("change", (ev) => { state.ytSort = ev.target.value; renderYoutubeView(); });
    $("#ytFavOnly").addEventListener("change", (ev) => { state.ytFavOnly = ev.target.checked; renderYoutubeView(); });
    $("#ytTagBar").addEventListener("click", (ev) => {
      const pill = ev.target.closest("[data-yt-tag]");
      if (pill) { state.ytTag = pill.dataset.ytTag; renderYoutubeView(); }
    });
    $("#ytGrid").addEventListener("click", (ev) => {
      const openLink = ev.target.closest("[data-yt-open]");
      if (openLink) {
        ev.stopPropagation();
        openExternalUrlRaw(openLink.dataset.ytOpen);
        return;
      }
      if (ev.target.closest("[data-fav-id]")) return; // handled by main-area delegate
      const card = ev.target.closest("[data-open-yt]");
      if (card) {
        const entry = state.entries.find((e) => e.id === Number(card.dataset.openYt));
        if (entry) openYoutubeModal(entry);
      }
    });
    $("#btnCloseYtModal").addEventListener("click", closeYoutubeModal);
    $("#btnCancelYtModal").addEventListener("click", closeYoutubeModal);
    $("#youtubeModal").addEventListener("click", (ev) => { if (ev.target === $("#youtubeModal")) closeYoutubeModal(); });
    $("#btnYtResolve").addEventListener("click", resolveYoutubeFromModal);
    $("#ytUrlInput").addEventListener("paste", () => {
      setTimeout(() => {
        if (!$("#ytTitle").value.trim() && /youtu\.?be/i.test($("#ytUrlInput").value)) {
          resolveYoutubeFromModal();
        }
      }, 80);
    });
    $("#ytCoverUrl").addEventListener("input", (ev) => updateYtThumbPreview(ev.target.value.trim()));
    $("#ytRating").addEventListener("input", (ev) => {
      const n = parseFloat(ev.target.value) || 0;
      $("#ytRatingDisplay").textContent = n > 0 ? `★ ${formatNumber(n)} / 10` : "Puansız";
    });
    $("#ytQuickTags").addEventListener("click", (ev) => {
      const chip = ev.target.closest("[data-add-tag]");
      if (chip) appendQuickTag("#ytTags", chip.dataset.addTag);
    });
    $("#ytForm").addEventListener("submit", saveYoutubeFromModal);
    $("#btnDeleteYt").addEventListener("click", async () => {
      if (!state.editingYtId) return;
      if (!confirm("Bu YouTube kaydı kalıcı olarak silinsin mi?")) return;
      try {
        await api(`/api/entries/${state.editingYtId}`, { method: "DELETE" });
        toast("YouTube kaydı silindi.", "info");
        closeYoutubeModal();
        await loadEntries();
      } catch (err) { toast(err.message, "error"); }
    });

    // GIF Vault events
    $("#btnNewGif").addEventListener("click", () => openGifModal());
    $("#gifSearchInput").addEventListener("input", (ev) => { state.gifSearch = ev.target.value; renderGifsView(); });
    $("#gifFavOnly").addEventListener("change", (ev) => { state.gifFavOnly = ev.target.checked; renderGifsView(); });
    $("#gifPerfMode").addEventListener("change", (ev) => {
      state.gifPerfMode = ev.target.checked;
      localStorage.setItem("medya_gif_perf", state.gifPerfMode ? "1" : "0");
      renderGifsView();
    });
    $("#gifTagBar").addEventListener("click", (ev) => {
      const pill = ev.target.closest("[data-gif-filter-tag]");
      if (pill) { state.gifTag = pill.dataset.gifFilterTag; renderGifsView(); }
    });
    $("#gifGrid").addEventListener("click", async (ev) => {
      if (ev.target.closest("[data-gif-dl]")) {
        ev.stopPropagation();
        return;
      }
      const favBtn = ev.target.closest("[data-gif-fav]");
      if (favBtn) {
        ev.stopPropagation();
        const gid = Number(favBtn.dataset.gifFav);
        const g = state.gifs.find((x) => x.id === gid);
        if (!g) return;
        await api(`/api/gifs/${gid}`, { method: "PATCH", body: JSON.stringify({ favorite: !g.favorite }) });
        await loadGifs();
        return;
      }
      const copyBtn = ev.target.closest("[data-gif-copy]");
      if (copyBtn) {
        ev.stopPropagation();
        const g = state.gifs.find((x) => x.id === Number(copyBtn.dataset.gifCopy));
        if (!g) return;
        const textToCopy = g.source_url || (window.location.origin + g.gif_url);
        try {
          await navigator.clipboard.writeText(textToCopy);
          toast("GIF bağlantısı panoya kopyalandı 📋", "success");
        } catch {
          prompt("Bağlantıyı kopyala:", textToCopy);
        }
        return;
      }
      const card = ev.target.closest("[data-open-gif]");
      if (card) {
        const g = state.gifs.find((x) => x.id === Number(card.dataset.openGif));
        if (g) openGifModal(g);
      }
    });
    $("#btnCloseGifModal").addEventListener("click", closeGifModal);
    $("#btnCancelGifModal").addEventListener("click", closeGifModal);
    $("#gifModal").addEventListener("click", (ev) => { if (ev.target === $("#gifModal")) closeGifModal(); });
    $("#btnGifCacheUrl").addEventListener("click", cacheGifFromUrl);
    $("#gifFileInput").addEventListener("change", (ev) => {
      if (ev.target.files?.[0]) uploadGifFile(ev.target.files[0]);
      ev.target.value = "";
    });
    $("#gifQuickTags").addEventListener("click", (ev) => {
      const chip = ev.target.closest("[data-gif-tag]");
      if (chip) appendQuickTag("#gifTags", chip.dataset.gifTag);
    });
    $("#gifForm").addEventListener("submit", saveGifFromModal);
    $("#btnDeleteGif").addEventListener("click", async () => {
      if (!state.editingGifId) return;
      if (!confirm("Bu GIF kalıcı olarak silinsin mi?")) return;
      try {
        await api(`/api/gifs/${state.editingGifId}`, { method: "DELETE" });
        toast("GIF silindi.", "info");
        closeGifModal();
        await loadGifs();
      } catch (err) { toast(err.message, "error"); }
    });

    // Settings — MyAnimeList Sync (Issue #1)
    $("#malUsernameForm").addEventListener("submit", handleMalUsernameSync);
    $("#inputMalXml").addEventListener("change", (ev) => {
      handleMalXmlUpload(ev.target.files?.[0]);
      ev.target.value = "";
    });
    $("#btnOpenMalExportPage").addEventListener("click", async () => {
      const url = "https://myanimelist.net/panel.php?go=export";
      try {
        await api("/api/open-external", { method: "POST", body: JSON.stringify({ url }) });
      } catch {
        window.open(url, "_blank", "noopener,noreferrer");
      }
    });
    $("#btnMalFillCovers").addEventListener("click", handleMalFillCovers);
    $("#btnSaveEpSettings").addEventListener("click", saveEpisodeSettings);
    $("#btnOpenTmdbPage").addEventListener("click", async () => {
      const url = "https://www.themoviedb.org/settings/api";
      try {
        await api("/api/open-external", { method: "POST", body: JSON.stringify({ url }) });
      } catch {
        window.open(url, "_blank", "noopener,noreferrer");
      }
    });

    // Settings
    $("#btnExportJson").addEventListener("click", exportJsonBackup);
    $("#btnExportCsv").addEventListener("click", exportCsvBackup);
    $("#inputImportMerge").addEventListener("change", (ev) => {
      handleImportJsonFile(ev.target.files?.[0], "merge");
      ev.target.value = "";
    });
    $("#inputImportReplace").addEventListener("change", (ev) => {
      handleImportJsonFile(ev.target.files?.[0], "replace");
      ev.target.value = "";
    });
    $("#btnSeedSamples").addEventListener("click", seedSampleData);
    $("#btnLaunchWidgetSettings").addEventListener("click", launchDesktopWidget);
    $("#btnShutdownApp").addEventListener("click", shutdownServer);
  }

  /* -------------------- Init -------------------- */

  async function init() {
    bindGlobalEvents();
    try {
      await loadSearchEngines();
      await loadGifs();
      await loadEntries();
    } catch (err) {
      toast("Sunucuya bağlanılamadı: " + err.message, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
