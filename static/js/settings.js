/* ============================================================
   Ayarlar, MAL Senkronizasyon, TMDB, Yedekleme & Uygulama Kontrolü
   ============================================================ */

import { CATEGORIES, state, $, todayStr, getStatusLabel, toast, api, actions } from "./core.js";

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
    await actions.loadEntries();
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
    await actions.loadEntries();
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
    await actions.loadEntries();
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
    await actions.loadSearchEngines();
    await actions.loadGifs();
    await actions.loadEntries();
  } catch (err) {
    toast("Yedek yüklenemedi: " + err.message, "error");
  }
}

async function seedSampleData() {
  try {
    const res = await api("/api/seed-sample", { method: "POST" });
    toast(`${res.added} örnek kayıt eklendi ✨`, "success");
    await actions.loadEntries();
  } catch (err) {
    toast(err.message, "error");
  }
}

function updateMissingReleaseDatesUi() {
  const el = $("#missingReleaseDatesText");
  if (!el) return;
  const missing = state.entries.filter((e) => e.category !== "youtube" && !e.release_date).length;
  el.textContent = missing > 0
    ? `📌 Şu an ${missing} kaydın genel çıkış tarihi eksik.`
    : "✅ Arşivindeki tüm kayıtların çıkış tarihi dolu!";
  const btn = $("#btnBulkFillReleaseDates");
  if (btn) btn.disabled = missing === 0;
}

async function handleBulkFillReleaseDates() {
  const btn = $("#btnBulkFillReleaseDates");
  const banner = $("#bulkReleaseResult");
  btn.disabled = true;
  btn.textContent = "⏳ İnternetten çekiliyor...";
  if (banner) banner.style.display = "none";
  try {
    const res = await api("/api/entries/fill-release-dates", {
      method: "POST",
      body: JSON.stringify({ limit: 30 }),
    });
    await actions.loadEntries();
    updateMissingReleaseDatesUi();
    const msg = res.updated > 0
      ? `✅ ${res.checked} kayıt tarandı: ${res.updated} eserin çıkış tarihi otomatik dolduruldu.${res.remaining > 0 ? ` (${res.remaining} kayıt kaldı — tekrar tıklayabilirsin)` : ""}`
      : `ℹ️ ${res.checked} kayıt tarandı ama yeni çıkış tarihi bulunamadı.`;
    if (banner) {
      banner.textContent = msg;
      banner.className = `mal-result-banner${res.updated === 0 ? " warn" : ""}`;
      banner.style.display = "block";
    }
    toast(res.updated > 0 ? `${res.updated} çıkış tarihi dolduruldu 📅` : "Yeni çıkış tarihi bulunamadı.", res.updated > 0 ? "success" : "info");
  } catch (err) {
    toast("Toplu çekme hatası: " + err.message, "error");
  } finally {
    btn.textContent = "🌐 Eksik Çıkış Tarihlerini Çek";
    updateMissingReleaseDatesUi();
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


export function bindSettingsEvents() {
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
  $("#btnBulkFillReleaseDates")?.addEventListener("click", handleBulkFillReleaseDates);
  $("#btnSeedSamples").addEventListener("click", seedSampleData);
  $("#btnLaunchWidgetSettings").addEventListener("click", launchDesktopWidget);
  $("#btnShutdownApp").addEventListener("click", shutdownServer);
}

export { loadEpisodeSettings, loadMalSyncStatus, updateMissingReleaseDatesUi, seedSampleData, launchDesktopWidget };
