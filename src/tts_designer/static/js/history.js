/* tts-designer UI module: history.js */

import { ICONS, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, appUrl, formatHistoryTime, getSourceLabel, setIconButton, showToast, tr } from "./core.js";
import { openVoiceDialogFromHistory, renderVoiceSelect, stopReferenceAudio, syncSelectedVoiceCards } from "./voices.js";
import { buildSimilarityBadge, renderPresetChips, renderResultMeta, renderWordTokens, saveStudioPrefs, setPlaygroundMode, syncInstructionsAvailability } from "./studio.js";
import { switchTab } from "./main.js";

export function isHistoryAudioReady(item) {
  return (item?.status || "done") === "done" && Boolean(item?.audio_url);
}

export function buildHistoryStatusBadge(status) {
  const s = status || "done";
  if (s === "error") {
    return { text: tr("historyTab.statusError"), className: "history-status-error" };
  }
  if (s === "cancelled") {
    return { text: tr("historyTab.statusCancelled"), className: "history-status-cancelled" };
  }
  return { text: tr("historyTab.statusDone"), className: "" };
}

export async function loadHistory({ prefetched = null } = {}) {
  try {
    const resp = await (prefetched || apiFetch("admin/history?source=studio"));
    const data = await resp.json();
    state.history = Array.isArray(data.items) ? data.items : [];
    renderHistoryList();
    if (state.activeTab === "history") {
      loadHistoryTab();
    }
  } catch (err) {
    showToast(tr("history.loadFailed", { msg: err.message }), true);
  }
}

export async function selectHistoryItem(item, { autoplay = true } = {}) {
  if (!isHistoryAudioReady(item)) {
    openHistoryDetailDialog(item);
    return;
  }
  stopReferenceAudio();
  if (!el.audioPlayer.paused) {
    el.audioPlayer.pause();
  }

  state.activeHistoryId = item.id;
  renderHistoryList();

  try {
    const audioResp = await apiFetch(item.audio_url);
    const blob = await audioResp.blob();
    if (state.lastAudioUrl) {
      URL.revokeObjectURL(state.lastAudioUrl);
      state.lastAudioUrl = null;
    }
    state.lastAudioUrl = URL.createObjectURL(blob);
    state.lastGeneratedBlob = blob;
    state.lastGeneratedText = item.text || "";
    state.lastGeneratedLanguage = item.language || "Korean";
    state.lastGeneratedGender =
      item.gender || state.voices.find((v) => v.name === item.voice)?.gender || "";
    state.lastGeneratedFormat = item.response_format || "mp3";
    state.lastGeneratedInstructions = item.instructions || "";
    state.lastGeneratedSourceLabel = item.voice_label || item.voice || "";

    el.audioPlayer.src = state.lastAudioUrl;
    el.btnDownloadAudio.href = state.lastAudioUrl;
    el.btnDownloadAudio.download = `tts-${item.voice}.${item.response_format}`;
    el.btnSaveAsClone.hidden = false;

    if (item.has_timings) {
      try {
        const tResp = await apiFetch(`admin/history/${encodeURIComponent(item.id)}/timings`);
        const tData = await tResp.json();
        state.lastTimingsPayload = tData;
        el.btnDownloadTimings.hidden = false;
        el.timingsSection.hidden = false;
        renderWordTokens(tData.words || []);
      } catch (_) {
        state.lastTimingsPayload = null;
        el.timingsSection.hidden = true;
      }
    } else {
      state.lastTimingsPayload = null;
      el.btnDownloadTimings.hidden = true;
      el.timingsSection.hidden = true;
    }

    renderResultMeta([
      tr("result.voiceBadge", { voice: item.voice_label || item.voice }),
      `${String(item.response_format || "mp3").toUpperCase()} · ${Number(item.duration_sec || 0).toFixed(2)}s · ${item.sample_rate || 24000} Hz`,
      item.generation_time_sec != null
        ? tr("historyTab.genTimeBadge", { sec: Number(item.generation_time_sec).toFixed(1) })
        : null,
      (item.chunk_count || 1) > 1
        ? tr("historyTab.chunksBadge", { count: item.chunk_count })
        : null,
      buildSimilarityBadge(item.speaker_similarity),
    ]);

    el.resultCard.hidden = false;
    el.resultEmpty.hidden = true;
    el.resultContent.hidden = false;
    if (autoplay) {
      el.audioPlayer.play().catch(() => {});
    }
  } catch (err) {
    showToast(tr("history.playFailed", { msg: err.message }), true);
  }
}

export function loadHistoryIntoPlayground(item) {
  let missingVoice = false;
  if (item.is_voice_design) {
    setPlaygroundMode("design", { persist: false, syncLangFromVoice: false });
    if (el.pgDesignGender) {
      el.pgDesignGender.value = item.gender || "";
    }
  } else {
    const targetVoice = String(item.voice || "").trim().toLowerCase();
    const matched = state.voices.find((v) => v.name.toLowerCase() === targetVoice);
    if (matched) {
      renderVoiceSelect();
      el.ttsVoice.value = matched.name;
      state.savedVoiceName = matched.name;
    } else {
      missingVoice = true;
    }
    setPlaygroundMode("profile", { persist: false, syncLangFromVoice: false });
  }

  if (item.language && Array.from(el.ttsLanguage.options).some((o) => o.value === item.language)) {
    el.ttsLanguage.value = item.language;
    state.hasSavedLanguage = true;
  }
  if (
    item.response_format &&
    Array.from(el.ttsFormat.options).some((o) => o.value === item.response_format)
  ) {
    el.ttsFormat.value = item.response_format;
  }
  el.ttsWithTimings.checked = Boolean(item.has_timings);
  el.ttsInput.value = item.text || "";
  el.ttsInstructions.value = item.instructions || "";

  renderPresetChips();
  syncSelectedVoiceCards();
  syncInstructionsAvailability();
  saveStudioPrefs();
  el.ttsInput.focus();

  if (missingVoice) {
    showToast(tr("history.voiceMissing", { name: item.voice }), true);
  } else {
    showToast(tr("history.loadedToStudio"));
  }
}

export async function deleteHistoryItem(itemId) {
  try {
    await apiFetch(`admin/history/${encodeURIComponent(itemId)}`, { method: "DELETE" });
    if (state.activeHistoryId === itemId) state.activeHistoryId = null;
    await loadHistory();
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function clearAllHistory() {
  if (!state.history.length) return;
  try {
    await apiFetch("admin/history?source=studio", { method: "DELETE" });
    state.activeHistoryId = null;
    await loadHistory();
    showToast(tr("history.cleared"));
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ---------- Dedicated History Tab (/history) ---------- */

export function syncHistoryVoiceOptions() {
  if (!el.histTabVoice) return;
  const current = state.historyTab.voice || "";
  el.histTabVoice.textContent = "";
  const allOpt = document.createElement("option");
  allOpt.value = "";
  allOpt.textContent = tr("historyTab.allVoices");
  el.histTabVoice.appendChild(allOpt);

  const vdOpt = document.createElement("option");
  vdOpt.value = "voice-design";
  vdOpt.textContent = "VoiceDesign";
  el.histTabVoice.appendChild(vdOpt);

  const seen = new Set(["voice-design"]);
  for (const v of state.voices) {
    const key = String(v.name || "").toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    const opt = document.createElement("option");
    opt.value = v.name;
    opt.textContent = v.display_name ? `${v.display_name} (${v.name})` : v.name;
    el.histTabVoice.appendChild(opt);
  }
  el.histTabVoice.value = current;
}

export function closeHistoryTabPlayer() {
  if (el.histTabAudio) {
    el.histTabAudio.pause();
    el.histTabAudio.removeAttribute("src");
    el.histTabAudio.load();
  }
  if (el.histTabPlayerBar) el.histTabPlayerBar.hidden = true;
  state.historyTab.playingId = null;
  renderHistoryTab();
}

export function playHistoryTabItem(item) {
  if (!isHistoryAudioReady(item)) {
    openHistoryDetailDialog(item);
    return;
  }
  if (!el.histTabAudio || !el.histTabPlayerBar || !el.histTabPlayerMeta) return;
  state.historyTab.playingId = item.id;
  el.histTabPlayerBar.hidden = false;
  el.histTabPlayerMeta.textContent = `[${getSourceLabel(item.source)}] ${item.voice_label || item.voice} · ${formatHistoryTime(item.created_at) || "-"} · ${Number(item.duration_sec || 0).toFixed(1)}s`;
  el.histTabAudio.src = appUrl(item.audio_url);
  el.histTabAudio.play().catch(() => {});
  renderHistoryTab();
}

export async function downloadHistoryTimings(item) {
  try {
    const resp = await apiFetch(`admin/history/${encodeURIComponent(item.id)}/timings`);
    const tData = await resp.json();
    const blob = new Blob([JSON.stringify(tData, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `timings-${item.voice}-${item.id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(tr("result.timingsSaveFailed", { msg: err.message }), true);
  }
}

export async function deleteHistoryTabItem(itemId) {
  try {
    await apiFetch(`admin/history/${encodeURIComponent(itemId)}`, { method: "DELETE" });
    if (state.activeHistoryId === itemId) state.activeHistoryId = null;
    if (state.historyTab.playingId === itemId) closeHistoryTabPlayer();
    await Promise.all([loadHistoryTab(), loadHistory()]);
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function clearHistoryTab() {
  const src = state.historyTab.source;
  const count = src ? Number(state.historyTab.counts[src] || 0) : Number(state.historyTab.counts.total || 0);
  if (count <= 0) return;
  try {
    const query = src ? `?source=${encodeURIComponent(src)}` : "";
    await apiFetch(`admin/history${query}`, { method: "DELETE" });
    if (src === "" || src === "studio") state.activeHistoryId = null;
    closeHistoryTabPlayer();
    await Promise.all([loadHistoryTab(), loadHistory()]);
    showToast(src ? tr("historyTab.clearedSource", { source: getSourceLabel(src) }) : tr("history.cleared"));
  } catch (err) {
    showToast(err.message, true);
  }
}

export async function loadHistoryTab() {
  const ht = state.historyTab;
  const params = new URLSearchParams();
  params.set("limit", String(ht.pageSize));
  params.set("offset", String((ht.page - 1) * ht.pageSize));
  if (ht.source) params.set("source", ht.source);
  if (ht.q.trim()) params.set("q", ht.q.trim());
  if (ht.voice) params.set("voice", ht.voice);
  if (ht.status) params.set("status", ht.status);
  if (ht.format) params.set("response_format", ht.format);
  if (ht.timings === "true" || ht.timings === "false") {
    params.set("has_timings", ht.timings);
  }

  try {
    const resp = await apiFetch(`admin/history?${params.toString()}`);
    const data = await resp.json();
    ht.items = Array.isArray(data.items) ? data.items : [];
    ht.total = Number(data.total || 0);
    ht.maxItems = Number(data.max_items || 100);
    ht.counts = data.counts || { total: ht.total, studio: 0, api: 0, mcp: 0 };
    const totalPages = Math.max(1, Math.ceil(ht.total / ht.pageSize));
    if (ht.page > totalPages && ht.total > 0) {
      ht.page = totalPages;
      return loadHistoryTab();
    }
    renderHistoryTab();
  } catch (err) {
    showToast(tr("history.loadFailed", { msg: err.message }), true);
  }
}

export function renderHistoryTab() {
  const ht = state.historyTab;
  if (el.histTabTotalBadge) {
    el.histTabTotalBadge.textContent = tr("historyTab.capacityBadge", {
      total: ht.counts.total ?? ht.total,
      max: ht.maxItems,
    });
  }
  if (el.histSourceTabs) {
    for (const btn of el.histSourceTabs.querySelectorAll(".source-pill")) {
      const src = btn.dataset.source || "";
      const active = src === ht.source;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
      const countEl = btn.querySelector("[data-source-count]");
      if (countEl) {
        countEl.textContent = String(src ? ht.counts[src] ?? 0 : ht.counts.total ?? 0);
      }
    }
  }
  if (el.btnHistTabClear && el.btnHistTabClearLabel) {
    const activeCount = ht.source ? Number(ht.counts[ht.source] || 0) : Number(ht.counts.total || 0);
    el.btnHistTabClear.disabled = activeCount <= 0;
    el.btnHistTabClearLabel.textContent = ht.source
      ? tr("historyTab.clearSource", { source: getSourceLabel(ht.source) })
      : tr("historyTab.clearAll");
  }
  if (!el.histTabTbody) return;
  el.histTabTbody.textContent = "";

  if (ht.items.length === 0) {
    const trRow = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 8;
    td.className = "activity-empty";
    td.textContent = tr("historyTab.emptyFiltered");
    trRow.appendChild(td);
    el.histTabTbody.appendChild(trRow);
  } else {
    for (const item of ht.items) {
      const ready = isHistoryAudioReady(item);
      const itemStatus = item.status || "done";
      const row = document.createElement("tr");
      if (item.id === ht.playingId) row.classList.add("is-playing");
      if (itemStatus === "error") row.classList.add("is-error");
      if (itemStatus === "cancelled") row.classList.add("is-cancelled");

      const tdTime = document.createElement("td");
      tdTime.className = "history-time-cell";
      tdTime.textContent = formatHistoryTime(item.created_at) || "-";
      row.appendChild(tdTime);

      const tdSource = document.createElement("td");
      tdSource.className = "history-source-cell";
      const srcBadge = document.createElement("span");
      const srcKey = ["studio", "api", "mcp"].includes(item.source) ? item.source : "studio";
      srcBadge.className = `mono-badge source-badge-${srcKey}`;
      srcBadge.textContent = getSourceLabel(srcKey);
      tdSource.appendChild(srcBadge);
      row.appendChild(tdSource);

      const tdVoice = document.createElement("td");
      tdVoice.className = "history-voice-cell";
      const voiceBadge = document.createElement("span");
      voiceBadge.className = item.is_voice_design ? "badge badge-accent" : "badge";
      voiceBadge.textContent = item.voice_label || item.voice;
      tdVoice.appendChild(voiceBadge);
      row.appendChild(tdVoice);

      const tdText = document.createElement("td");
      tdText.className = "history-text-cell";
      const previewBtn = document.createElement("button");
      previewBtn.type = "button";
      previewBtn.className = "history-text-preview-btn";
      previewBtn.title = tr("historyTab.viewDetails");
      previewBtn.addEventListener("click", () => openHistoryDetailDialog(item));
      const previewText = document.createElement("span");
      previewText.className = "history-text-preview";
      previewText.textContent = String(item.text || "").replace(/\s+/g, " ").trim();
      previewBtn.appendChild(previewText);
      if (!ready && item.error) {
        const errLine = document.createElement("span");
        errLine.className = "history-error-preview";
        errLine.textContent = String(item.error);
        previewBtn.appendChild(errLine);
      }
      tdText.appendChild(previewBtn);
      row.appendChild(tdText);

      const tdAudio = document.createElement("td");
      tdAudio.className = "history-audio-cell";
      const audioMeta = document.createElement("div");
      audioMeta.className = "history-audio-meta";
      if (ready) {
        const fmtBadge = document.createElement("span");
        fmtBadge.className = "mono-badge";
        fmtBadge.textContent = `${String(item.response_format || "mp3").toUpperCase()} · ${Number(item.duration_sec || 0).toFixed(1)}s`;
        audioMeta.appendChild(fmtBadge);
        if ((item.chunk_count || 1) > 1) {
          const chunkBadge = document.createElement("span");
          chunkBadge.className = "mono-badge";
          chunkBadge.textContent = tr("historyTab.chunksBadge", { count: item.chunk_count });
          audioMeta.appendChild(chunkBadge);
        }
        if (item.has_timings) {
          const timBadge = document.createElement("span");
          timBadge.className = "badge badge-accent";
          timBadge.textContent = tr("historyTab.timingsBadge");
          audioMeta.appendChild(timBadge);
        }
      } else {
        const statusInfo = buildHistoryStatusBadge(itemStatus);
        const statusBadge = document.createElement("span");
        statusBadge.className = `mono-badge ${statusInfo.className}`;
        statusBadge.textContent = statusInfo.text;
        audioMeta.appendChild(statusBadge);
        const fmtBadge = document.createElement("span");
        fmtBadge.className = "mono-badge";
        fmtBadge.textContent = String(item.response_format || "mp3").toUpperCase();
        audioMeta.appendChild(fmtBadge);
      }
      tdAudio.appendChild(audioMeta);
      row.appendChild(tdAudio);

      const tdGenTime = document.createElement("td");
      tdGenTime.className = "history-gentime-cell";
      tdGenTime.textContent =
        item.generation_time_sec != null
          ? `${Number(item.generation_time_sec).toFixed(1)}s`
          : "-";
      row.appendChild(tdGenTime);

      const tdSim = document.createElement("td");
      tdSim.className = "history-sim-cell";
      const simBadgeInfo = buildSimilarityBadge(item.speaker_similarity);
      if (simBadgeInfo) {
        const simBadge = document.createElement("span");
        simBadge.className = `mono-badge ${simBadgeInfo.className}`;
        simBadge.textContent = simBadgeInfo.text;
        tdSim.appendChild(simBadge);
      } else {
        tdSim.textContent = "-";
      }
      row.appendChild(tdSim);

      const tdActions = document.createElement("td");
      tdActions.className = "history-actions-cell";
      const actions = document.createElement("div");
      actions.className = "history-item-actions";

      const btnPlay = document.createElement("button");
      btnPlay.type = "button";
      setIconButton(btnPlay, "play", tr("historyTab.playInline"), {
        className: "btn btn-secondary btn-icon",
      });
      btnPlay.disabled = !ready;
      btnPlay.addEventListener("click", () => {
        if (ready) playHistoryTabItem(item);
      });
      actions.appendChild(btnPlay);

      const btnDetail = document.createElement("button");
      btnDetail.type = "button";
      setIconButton(btnDetail, "eye", tr("historyTab.viewDetails"), {
        className: "btn btn-secondary btn-icon",
      });
      btnDetail.addEventListener("click", () => openHistoryDetailDialog(item));
      actions.appendChild(btnDetail);

      const btnRetest = document.createElement("button");
      btnRetest.type = "button";
      setIconButton(btnRetest, "loadLeft", tr("history.loadToStudio"), {
        className: "btn btn-secondary btn-icon",
      });
      btnRetest.addEventListener("click", () => {
        loadHistoryIntoPlayground(item);
        switchTab("studio");
      });
      actions.appendChild(btnRetest);

      const btnPin = document.createElement("button");
      btnPin.type = "button";
      setIconButton(btnPin, "userPlus", tr("result.saveAsClone"), {
        className: "btn btn-secondary btn-icon",
      });
      btnPin.disabled = !ready;
      btnPin.addEventListener("click", () => {
        if (ready) openVoiceDialogFromHistory(item);
      });
      actions.appendChild(btnPin);

      if (ready) {
        const linkDownload = document.createElement("a");
        linkDownload.className = "btn btn-secondary btn-icon";
        linkDownload.href = appUrl(item.audio_url);
        linkDownload.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
        linkDownload.innerHTML = ICONS.fileAudio;
        linkDownload.dataset.tooltip = tr("result.downloadAudio");
        linkDownload.setAttribute("aria-label", tr("result.downloadAudio"));
        actions.appendChild(linkDownload);
      } else {
        const btnDownloadDisabled = document.createElement("button");
        btnDownloadDisabled.type = "button";
        setIconButton(btnDownloadDisabled, "fileAudio", tr("result.downloadAudio"), {
          className: "btn btn-secondary btn-icon",
        });
        btnDownloadDisabled.disabled = true;
        actions.appendChild(btnDownloadDisabled);
      }

      const btnDownTimings = document.createElement("button");
      btnDownTimings.type = "button";
      setIconButton(btnDownTimings, "fileJson", tr("result.downloadTimings"), {
        className: "btn btn-secondary btn-icon",
      });
      btnDownTimings.disabled = !(ready && item.has_timings);
      btnDownTimings.addEventListener("click", () => {
        if (ready && item.has_timings) downloadHistoryTimings(item);
      });
      actions.appendChild(btnDownTimings);

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      setIconButton(btnDel, "trash", tr("history.delete"), {
        className: "btn btn-secondary btn-icon",
      });
      btnDel.addEventListener("click", () => deleteHistoryTabItem(item.id));
      actions.appendChild(btnDel);

      tdActions.appendChild(actions);
      row.appendChild(tdActions);
      el.histTabTbody.appendChild(row);
    }
  }

  if (el.histTabPagination && el.histTabPageInfo && el.btnHistPagePrev && el.btnHistPageNext) {
    const totalPages = Math.max(1, Math.ceil(ht.total / ht.pageSize));
    el.histTabPagination.hidden = ht.total <= ht.pageSize;
    el.histTabPageInfo.textContent = `${ht.page} / ${totalPages}`;
    el.btnHistPagePrev.disabled = ht.page <= 1;
    el.btnHistPageNext.disabled = ht.page >= totalPages;
  }
}

let _historyDetailItem = null;

let _historyDetailOpener = null;

let _historyDetailBound = false;

export function _bindHistoryDetailControls() {
  if (_historyDetailBound) return;
  const dialog = document.getElementById("history-detail-dialog");
  if (!dialog) return;
  _historyDetailBound = true;

  const audioEl = document.getElementById("hd-audio");
  const btnClose = document.getElementById("btn-close-history-detail");
  const btnCopyText = document.getElementById("btn-hd-copy-text");
  const btnCopyInstruct = document.getElementById("btn-hd-copy-instruct");
  const btnRetest = document.getElementById("btn-hd-retest");
  const btnClone = document.getElementById("btn-hd-clone");
  const btnTimingsDl = document.getElementById("btn-hd-timings-dl");
  const btnDelete = document.getElementById("btn-hd-delete");

  dialog.addEventListener("close", () => {
    if (audioEl) {
      audioEl.pause();
    }
    const opener = _historyDetailOpener;
    _historyDetailOpener = null;
    if (opener instanceof HTMLElement && opener.isConnected) {
      opener.focus();
    }
  });
  if (btnClose) {
    btnClose.addEventListener("click", () => dialog.close());
  }
  if (btnCopyText) {
    btnCopyText.addEventListener("click", async () => {
      if (!_historyDetailItem?.text) return;
      await navigator.clipboard.writeText(_historyDetailItem.text);
      showToast(tr("historyDetail.copied"));
    });
  }
  if (btnCopyInstruct) {
    btnCopyInstruct.addEventListener("click", async () => {
      if (!_historyDetailItem?.instructions) return;
      await navigator.clipboard.writeText(_historyDetailItem.instructions);
      showToast(tr("historyDetail.copied"));
    });
  }
  if (btnRetest) {
    btnRetest.addEventListener("click", () => {
      if (!_historyDetailItem) return;
      const item = _historyDetailItem;
      dialog.close();
      loadHistoryIntoPlayground(item);
      switchTab("studio");
    });
  }
  if (btnClone) {
    btnClone.addEventListener("click", () => {
      if (!_historyDetailItem) return;
      const item = _historyDetailItem;
      dialog.close();
      openVoiceDialogFromHistory(item);
    });
  }
  if (btnTimingsDl) {
    btnTimingsDl.addEventListener("click", () => {
      if (_historyDetailItem) {
        downloadHistoryTimings(_historyDetailItem);
      }
    });
  }
  if (btnDelete) {
    btnDelete.addEventListener("click", async () => {
      if (!_historyDetailItem) return;
      const item = _historyDetailItem;
      dialog.close();
      if (state.activeTab === "history") {
        await deleteHistoryTabItem(item.id);
      } else {
        await deleteHistoryItem(item.id);
      }
    });
  }
}

export async function openHistoryDetailDialog(item) {
  const dialog = document.getElementById("history-detail-dialog");
  if (!dialog) return;
  _bindHistoryDetailControls();
  _historyDetailOpener =
    document.activeElement instanceof HTMLElement ? document.activeElement : null;
  _historyDetailItem = item;

  const badgesEl = document.getElementById("hd-badges");
  const playerWrap = document.getElementById("hd-player-wrap");
  const errorBanner = document.getElementById("hd-error-banner");
  const audioEl = document.getElementById("hd-audio");
  const metaGrid = document.getElementById("hd-meta-grid");
  const textEl = document.getElementById("hd-text");
  const instructSec = document.getElementById("hd-instruct-section");
  const instructEl = document.getElementById("hd-instruct");
  const paramsEl = document.getElementById("hd-params");
  const timingsSec = document.getElementById("hd-timings-section");
  const timingsWords = document.getElementById("hd-timings-words");
  const dlLink = document.getElementById("btn-hd-download");
  const cloneBtn = document.getElementById("btn-hd-clone");
  const timingsDlBtn = document.getElementById("btn-hd-timings-dl");

  const ready = isHistoryAudioReady(item);
  const itemStatus = item.status || "done";
  const statusInfo = buildHistoryStatusBadge(itemStatus);

  if (badgesEl) {
    badgesEl.textContent = "";
    if (!ready) {
      const stBadge = document.createElement("span");
      stBadge.className = `mono-badge ${statusInfo.className}`;
      stBadge.textContent = statusInfo.text;
      badgesEl.appendChild(stBadge);
    }
    const srcKey = ["studio", "api", "mcp"].includes(item.source) ? item.source : "studio";
    const srcBadge = document.createElement("span");
    srcBadge.className = `mono-badge source-badge-${srcKey}`;
    srcBadge.textContent = getSourceLabel(srcKey);
    badgesEl.appendChild(srcBadge);

    if (ready && item.has_timings) {
      const timBadge = document.createElement("span");
      timBadge.className = "badge badge-accent";
      timBadge.textContent = tr("historyTab.timingsBadge");
      badgesEl.appendChild(timBadge);
    }
  }

  if (playerWrap) {
    playerWrap.hidden = !ready;
  }
  if (errorBanner) {
    const showErr = !ready && Boolean(item.error);
    errorBanner.hidden = !showErr;
    errorBanner.classList.toggle("is-cancelled", itemStatus === "cancelled");
    errorBanner.textContent = "";
    if (showErr) {
      const titleEl = document.createElement("strong");
      titleEl.className = "history-detail-error-title";
      titleEl.textContent = tr(
        itemStatus === "cancelled" ? "historyDetail.cancelledTitle" : "historyDetail.errorTitle"
      );
      const msgEl = document.createElement("p");
      msgEl.className = "history-detail-error-msg";
      msgEl.textContent = String(item.error);
      errorBanner.append(titleEl, msgEl);
    }
  }

  if (audioEl) {
    if (ready) {
      audioEl.src = appUrl(item.audio_url);
      audioEl.load();
    } else {
      audioEl.pause();
      audioEl.removeAttribute("src");
      audioEl.load();
    }
  }

  if (metaGrid) {
    metaGrid.textContent = "";
    const simBadgeInfo = buildSimilarityBadge(item.speaker_similarity);
    const metaRows = [
      [tr("historyDetail.metaTime"), formatHistoryTime(item.created_at) || "-"],
      [tr("historyDetail.metaStatus"), statusInfo.text],
      [tr("historyDetail.metaSource"), getSourceLabel(item.source || "studio")],
      [tr("historyDetail.metaVoice"), item.voice_label || item.voice || "-"],
      [tr("historyDetail.metaLang"), item.language || "-"],
      [
        tr("historyDetail.metaDuration"),
        ready ? `${Number(item.duration_sec || 0).toFixed(2)}s` : "-",
      ],
      [
        tr("historyDetail.metaGenTime"),
        item.generation_time_sec != null ? `${Number(item.generation_time_sec).toFixed(2)}s` : "-",
      ],
      [tr("historyDetail.metaChunks"), String(item.chunk_count || 1)],
      [
        tr("historyDetail.metaFormat"),
        `${String(item.response_format || "mp3").toUpperCase()} · ${Number(item.sample_rate || 24000)} Hz`,
      ],
      [tr("historyDetail.metaSimilarity"), simBadgeInfo ? simBadgeInfo.text : "-"],
    ];
    for (const [label, val] of metaRows) {
      const card = document.createElement("div");
      card.className = "history-meta-card";
      const lbl = document.createElement("span");
      lbl.className = "history-meta-label";
      lbl.textContent = label;
      const v = document.createElement("span");
      v.className = "history-meta-value";
      v.textContent = val;
      card.append(lbl, v);
      metaGrid.appendChild(card);
    }
  }

  if (textEl) textEl.textContent = item.text || "";
  if (instructSec && instructEl) {
    const hasInstruct = Boolean(item.instructions && item.instructions.trim());
    instructSec.hidden = !hasInstruct;
    instructEl.textContent = hasInstruct ? item.instructions : "";
  }

  if (paramsEl) {
    paramsEl.textContent = "";
    const rp = item.request_params;
    if (rp && typeof rp === "object" && Object.keys(rp).length > 0) {
      const paramSpecs = [
        ["model_id", "historyDetail.paramModel"],
        ["speed", "historyDetail.paramSpeed", (v) => `${Number(v).toFixed(2)}x`],
        ["sampling_preset", "historyDetail.paramSampling"],
        ["temperature", "historyDetail.paramTemp"],
        ["top_p", "historyDetail.paramTopP"],
        ["repetition_penalty", "historyDetail.paramRepPenalty"],
        ["pause_preset", "historyDetail.paramPause"],
        ["sentence_pause_ms", "historyDetail.paramSentPause", (v) => `${v} ms`],
        ["paragraph_pause_ms", "historyDetail.paramParaPause", (v) => `${v} ms`],
        ["normalize_text", "historyDetail.paramNormText", (v) => (v ? "ON" : "OFF")],
        ["trim_silence", "historyDetail.paramTrim", (v) => (v ? "ON" : "OFF")],
        ["normalize_loudness", "historyDetail.paramLoudnorm", (v) => (v ? "ON" : "OFF")],
        ["target_lufs", "historyDetail.paramTargetLufs", (v) => `${Number(v).toFixed(1)} LUFS`],
        ["auto_chunk", "historyDetail.paramAutoChunk", (v) => (v ? "ON" : "OFF")],
        ["dynamic_batch", "historyDetail.paramDynamicBatch", (v) => (v ? "ON" : "OFF")],
        ["chunk_max_words", "historyDetail.paramChunkWords"],
        ["chunk_batch_size", "historyDetail.paramBatchSize"],
        ["crossfade_ms", "historyDetail.paramCrossfade", (v) => `${v} ms`],
        ["whisper_language", "historyDetail.paramWhisperLang"],
      ];
      for (const [key, i18nKey, fmt] of paramSpecs) {
        if (rp[key] === undefined || rp[key] === null || rp[key] === "") continue;
        const chip = document.createElement("div");
        chip.className = "history-param-chip";
        const kEl = document.createElement("span");
        kEl.className = "history-param-key";
        kEl.textContent = tr(i18nKey);
        const vEl = document.createElement("span");
        vEl.className = "history-param-val";
        vEl.textContent = fmt ? fmt(rp[key]) : String(rp[key]);
        chip.append(kEl, vEl);
        paramsEl.appendChild(chip);
      }
    } else {
      const empty = document.createElement("div");
      empty.className = "muted-text";
      empty.textContent = tr("historyDetail.paramsEmpty");
      paramsEl.appendChild(empty);
    }
  }

  if (dlLink) {
    dlLink.hidden = !ready;
    if (ready) {
      dlLink.href = appUrl(item.audio_url);
      dlLink.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
    } else {
      dlLink.removeAttribute("href");
    }
  }
  if (cloneBtn) {
    cloneBtn.hidden = !ready;
  }
  if (timingsDlBtn) {
    timingsDlBtn.hidden = !(ready && item.has_timings);
  }

  if (timingsSec && timingsWords) {
    if (!ready || !item.has_timings) {
      timingsSec.hidden = true;
      timingsWords.textContent = "";
    } else {
      timingsSec.hidden = false;
      timingsWords.textContent = tr("historyDetail.timingsLoading");
      dialog.showModal();
      try {
        const res = await fetch(appUrl(`/admin/history/${encodeURIComponent(item.id)}/timings`));
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const payload = await res.json();
        if (_historyDetailItem?.id !== item.id) return;
        const words = Array.isArray(payload.words) ? payload.words : [];
        timingsWords.textContent = "";
        for (const w of words) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "history-word-chip";
          const wordSpan = document.createElement("span");
          wordSpan.textContent = w.word || "";
          const timeSpan = document.createElement("span");
          timeSpan.className = "history-word-chip-time";
          timeSpan.textContent = `${Number(w.start || 0).toFixed(2)}s`;
          btn.append(wordSpan, timeSpan);
          btn.addEventListener("click", () => {
            if (!audioEl) return;
            audioEl.currentTime = Math.max(0, Number(w.start || 0));
            audioEl.play().catch(() => {});
          });
          timingsWords.appendChild(btn);
        }
      } catch {
        if (_historyDetailItem?.id === item.id) {
          timingsWords.textContent = tr("historyDetail.timingsFailed");
        }
      }
      return;
    }
  }

  dialog.showModal();
}

export function renderHistoryList() {
  el.historyCount.textContent = String(state.history.length);
  if (el.historyRailCount) el.historyRailCount.textContent = String(state.history.length);
  el.historyList.textContent = "";
  if (state.history.length === 0) {
    const empty = document.createElement("div");
    empty.className = "activity-empty";
    empty.textContent = tr("history.empty");
    el.historyList.appendChild(empty);
    return;
  }

  for (const item of state.history) {
    const ready = isHistoryAudioReady(item);
    const itemStatus = item.status || "done";
    const row = document.createElement("article");
    row.className = item.id === state.activeHistoryId ? "history-item is-active" : "history-item";
    if (itemStatus === "error") row.classList.add("is-error");
    if (itemStatus === "cancelled") row.classList.add("is-cancelled");

    const head = document.createElement("div");
    head.className = "history-item-head";

    const meta = document.createElement("div");
    meta.className = "history-item-meta";

    const timeBadge = document.createElement("span");
    timeBadge.className = "history-time-badge";
    timeBadge.textContent = formatHistoryTime(item.created_at) || "-";
    meta.appendChild(timeBadge);

    const voiceBadge = document.createElement("span");
    voiceBadge.className = item.is_voice_design ? "badge badge-accent" : "badge";
    voiceBadge.textContent = item.voice_label || item.voice;
    meta.appendChild(voiceBadge);

    const results = document.createElement("div");
    results.className = "history-item-results";
    if (ready) {
      const durBadge = document.createElement("span");
      durBadge.className = "mono-badge";
      durBadge.textContent = `${String(item.response_format || "mp3").toUpperCase()} · ${Number(item.duration_sec || 0).toFixed(1)}s`;
      durBadge.dataset.tooltip = tr("historyDetail.metaDuration");
      results.appendChild(durBadge);
    } else {
      const statusInfo = buildHistoryStatusBadge(itemStatus);
      const statusBadge = document.createElement("span");
      statusBadge.className = `mono-badge ${statusInfo.className}`;
      statusBadge.textContent = statusInfo.text;
      results.appendChild(statusBadge);
    }

    if (item.generation_time_sec != null) {
      const genBadge = document.createElement("span");
      genBadge.className = "mono-badge";
      genBadge.textContent = tr("historyTab.genTimeBadge", {
        sec: Number(item.generation_time_sec).toFixed(1),
      });
      genBadge.dataset.tooltip = tr("historyDetail.metaGenTime");
      results.appendChild(genBadge);
    }

    if ((item.chunk_count || 1) > 1) {
      const chunkBadge = document.createElement("span");
      chunkBadge.className = "mono-badge";
      chunkBadge.textContent = tr("historyTab.chunksBadge", { count: item.chunk_count });
      results.appendChild(chunkBadge);
    }

    const simBadgeInfo = buildSimilarityBadge(item.speaker_similarity);
    if (simBadgeInfo) {
      const simBadge = document.createElement("span");
      simBadge.className = `mono-badge ${simBadgeInfo.className}`;
      simBadge.textContent = simBadgeInfo.text;
      results.appendChild(simBadge);
    }

    const actions = document.createElement("div");
    actions.className = "history-item-actions";

    const btnPlay = document.createElement("button");
    btnPlay.type = "button";
    setIconButton(btnPlay, "play", tr("history.playLoad"), {
      className: "btn btn-secondary btn-icon",
    });
    btnPlay.disabled = !ready;
    btnPlay.addEventListener("click", () => {
      if (ready) selectHistoryItem(item, { autoplay: true });
    });
    actions.appendChild(btnPlay);

    const btnDetail = document.createElement("button");
    btnDetail.type = "button";
    setIconButton(btnDetail, "eye", tr("historyTab.viewDetails"), {
      className: "btn btn-secondary btn-icon",
    });
    btnDetail.addEventListener("click", () => openHistoryDetailDialog(item));
    actions.appendChild(btnDetail);

    const btnRetest = document.createElement("button");
    btnRetest.type = "button";
    setIconButton(btnRetest, "loadLeft", tr("history.loadToStudio"), {
      className: "btn btn-secondary btn-icon",
    });
    btnRetest.addEventListener("click", () => loadHistoryIntoPlayground(item));
    actions.appendChild(btnRetest);

    const btnPin = document.createElement("button");
    btnPin.type = "button";
    setIconButton(btnPin, "userPlus", tr("result.saveAsClone"), {
      className: "btn btn-secondary btn-icon",
    });
    btnPin.disabled = !ready;
    btnPin.addEventListener("click", () => {
      if (ready) openVoiceDialogFromHistory(item);
    });
    actions.appendChild(btnPin);

    if (ready) {
      const linkDownload = document.createElement("a");
      linkDownload.className = "btn btn-secondary btn-icon";
      linkDownload.href = appUrl(item.audio_url);
      linkDownload.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
      linkDownload.innerHTML = ICONS.fileAudio;
      linkDownload.dataset.tooltip = tr("result.downloadAudio");
      linkDownload.setAttribute("aria-label", tr("result.downloadAudio"));
      actions.appendChild(linkDownload);
    } else {
      const btnDownloadDisabled = document.createElement("button");
      btnDownloadDisabled.type = "button";
      setIconButton(btnDownloadDisabled, "fileAudio", tr("result.downloadAudio"), {
        className: "btn btn-secondary btn-icon",
      });
      btnDownloadDisabled.disabled = true;
      actions.appendChild(btnDownloadDisabled);
    }

    const btnDownTimings = document.createElement("button");
    btnDownTimings.type = "button";
    setIconButton(btnDownTimings, "fileJson", tr("result.downloadTimings"), {
      className: "btn btn-secondary btn-icon",
    });
    btnDownTimings.disabled = !(ready && item.has_timings);
    btnDownTimings.addEventListener("click", () => {
      if (ready && item.has_timings) downloadHistoryTimings(item);
    });
    actions.appendChild(btnDownTimings);

    const btnDel = document.createElement("button");
    btnDel.type = "button";
    setIconButton(btnDel, "trash", tr("history.delete"), {
      className: "btn btn-secondary btn-icon",
      align: "right",
    });
    btnDel.addEventListener("click", () => deleteHistoryItem(item.id));
    actions.appendChild(btnDel);

    head.append(meta, actions);

    const sub = document.createElement("div");
    sub.className = "history-item-sub";
    sub.appendChild(results);

    const text = document.createElement("p");
    text.className = "history-item-text";
    text.textContent = item.text;

    row.append(head, sub, text);
    if (!ready && item.error) {
      const errEl = document.createElement("p");
      errEl.className = "history-item-error";
      errEl.textContent = item.error;
      row.appendChild(errEl);
    }
    el.historyList.appendChild(row);
  }
}

/* ---------- API Tab ---------- */
