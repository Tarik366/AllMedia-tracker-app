/* ============================================================
   Medya Günlüğü — ES Module Entrypoint & Navigation Orchestrator
   ============================================================ */

import {
  CATEGORIES, state, $, $$, todayStr, entryYear, formatNumber, toast, api, actions,
} from "./core.js";
import { loadSearchEngines, showSearchPopoverForEntry, hideSearchPopover, renderSearchEnginesSettings, bindSearchEngineEvents } from "./search_engines.js";
import { renderDashboard, renderStats, bindStatsEvents } from "./dashboard.js";
import { renderLibrary, openEntryModal, closeEntryModal, uploadCoverFile, bindLibraryEvents } from "./library.js";
import { openEpisodesModal, closeEpisodesModal, bindEpisodeEvents } from "./episodes.js";
import { renderYoutubeView, openYoutubeModal, closeYoutubeModal, bindYoutubeEvents } from "./youtube.js";
import { loadGifs, renderGifsView, openGifModal, closeGifModal, uploadGifFile, bindGifEvents } from "./gifs.js";
import { loadAndRenderTierList, hideQuickTierPopover, bindTierListEvents } from "./tierlist.js";
import { loadAndRenderAwards, closeAwardModal, bindAwardsEvents } from "./awards.js";
import { loadAndRenderCalendar, closeCalendarEventModal, bindCalendarEvents } from "./calendar.js";
import { loadEpisodeSettings, loadMalSyncStatus, runMalAutoSyncIfEnabled, loadCoverSettingsAndAudit, loadBrowserSettings, updateMissingReleaseDatesUi, seedSampleData, launchDesktopWidget, bindSettingsEvents } from "./settings.js";
import { initPluginsRuntime, loadPluginsManager, bindPluginEvents, closeThemeBuilderModal, closePluginConfigModal, closePluginReportModal } from "./plugins.js";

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
  } else if (view === "calendar") {
    titleEl.textContent = "📅 Takvim & Aktivite Isı Haritası";
    subEl.textContent = "Yıllık tüketim yoğunluğun, serilerin ve yaklaşan oyun/film/dizi/anime çıkışları";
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
    titleEl.textContent = "⚙️ Ayarlar & Yedekleme";
    subEl.textContent = "MyAnimeList, medya & kapaklar, arama motorları, tarayıcı ve yedekleme yönetimi";
  }

  $("#sidebar").classList.remove("open");
  renderCurrentView();
}

function renderCurrentView() {
  if (state.currentView === "dashboard") renderDashboard();
  else if (state.currentView === "library") renderLibrary();
  else if (state.currentView === "calendar") loadAndRenderCalendar();
  else if (state.currentView === "tierlist") loadAndRenderTierList();
  else if (state.currentView === "awards") loadAndRenderAwards();
  else if (state.currentView === "youtube") renderYoutubeView();
  else if (state.currentView === "gifs") renderGifsView();
  else if (state.currentView === "stats") renderStats();
  else if (state.currentView === "settings") {
    renderSearchEnginesSettings();
    loadMalSyncStatus();
    loadPluginsManager();
    loadEpisodeSettings();
    loadCoverSettingsAndAudit();
    loadBrowserSettings();
    updateMissingReleaseDatesUi();
  }
}


// Wire decoupled cross-module actions
Object.assign(actions, {
  loadEntries,
  loadGifs,
  loadSearchEngines,
  loadEpisodeSettings,
  switchView,
  updateSidebarBadges,
  getAvailableYears,
  openEntryModal,
  openYoutubeModal,
  openEpisodesModal,
  seedSampleData,
});

function bindCoreEvents() {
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
      closeCalendarEventModal();
      closeYoutubeModal();
      closeGifModal();
      closeEpisodesModal();
      closeAwardModal();
      closeThemeBuilderModal();
      closePluginConfigModal();
      closePluginReportModal();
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
}

async function init() {
  bindCoreEvents();
  bindLibraryEvents();
  bindEpisodeEvents();
  bindTierListEvents();
  bindAwardsEvents();
  bindCalendarEvents();
  bindStatsEvents();
  bindSearchEngineEvents();
  bindYoutubeEvents();
  bindGifEvents();
  bindSettingsEvents();
  bindPluginEvents();

  try {
    await initPluginsRuntime();
    await loadSearchEngines();
    await loadGifs();
    await loadEntries();
    // Optional non-blocking MAL auto-sync on app start (only runs if user enabled it)
    runMalAutoSyncIfEnabled();
  } catch (err) {
    toast("Sunucuya bağlanılamadı: " + err.message, "error");
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
