/* tts-designer UI module: studio.js */

import { CLONE_SIMILARITY_WARN_THRESHOLD, CLONE_STABILITY_PRESETS, PAUSE_PRESETS, STUDIO_PREFS_KEY, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, appUrl, confirmDestructiveAction, getLangShortCode, setIconButton, showToast, tr } from "./core.js";
import { clearActiveJobSession, loadActiveJobSession, refreshActivity, refreshHealth, renderProgressChunks, renderProgressPanel, saveActiveJobSession, scheduleNextPoll, stopChunkPreview, syncGenerateButtonState } from "./jobs.js";
import { renderVoiceSelect, renderVoicesList, stopReferenceAudio, syncSelectedVoiceCards } from "./voices.js";
import { loadHistory, renderHistoryList } from "./history.js";

export function getAppStorageKeys() {
  const keys = [];
  try {
    for (let i = 0; i < localStorage.length; i += 1) {
      const k = localStorage.key(i);
      if (
        k &&
        (k === "color-scheme" ||
          (k.startsWith("tts-designer:") &&
            !k.startsWith("tts-designer:locale-cache:")))
      ) {
        keys.push(k);
      }
    }
  } catch (_) {}
  return keys;
}

export function updateBrowserStorageBadge() {
  const keys = getAppStorageKeys();
  const count = keys.length;
  if (el.browserStorageBadge) {
    el.browserStorageBadge.textContent =
      count > 0 ? tr("browserPrefs.count", { count }) : tr("browserPrefs.empty");
    el.browserStorageBadge.className = count > 0 ? "mono-badge badge-ok" : "mono-badge";
  }
  if (el.btnResetLocalStorage) {
    el.btnResetLocalStorage.disabled = count === 0;
  }
}

export function saveStudioPrefs() {
  try {
    const prefs = {
      sortBy: state.sortBy,
      pageSize: state.pageSize,
      page: state.page,
      profilesOpen: state.profilesOpen,
      logOpen: state.logOpen,
      playground: {
        mode: state.playgroundMode,
        designGender: el.pgDesignGender.value,
        voice: el.ttsVoice.value || state.savedVoiceName || "",
        language: el.ttsLanguage.value,
        format: el.ttsFormat.value,
        speed: Number(el.ttsSpeed.value),
        withTimings: Boolean(el.ttsWithTimings.checked),
        scriptsExpanded: Boolean(state.scriptsExpanded),
        designsExpanded: Boolean(state.designsExpanded),
      },
      filters: {
        query: state.filters.query,
        favoriteOnly: state.filters.favoriteOnly,
        publishedOnly: state.filters.publishedOnly,
        deprecatedOnly: state.filters.deprecatedOnly,
        genders: Array.from(state.filters.genders),
        modes: Array.from(state.filters.modes),
        languages: Array.from(state.filters.languages),
        tags: Array.from(state.filters.tags),
      },
    };
    localStorage.setItem(STUDIO_PREFS_KEY, JSON.stringify(prefs));
  } catch (_) {}
  updateBrowserStorageBadge();
}

export function loadStudioPrefs() {
  try {
    const raw = localStorage.getItem(STUDIO_PREFS_KEY);
    if (!raw) return;
    const prefs = JSON.parse(raw);
    if (!prefs || typeof prefs !== "object") return;

    if (["newest", "oldest", "name_asc", "name_desc"].includes(prefs.sortBy)) {
      state.sortBy = prefs.sortBy;
    }
    if ([4, 5, 6, 7, 8, 10, 12, 15, 20, 25].includes(Number(prefs.pageSize))) {
      state.pageSize = Number(prefs.pageSize);
    }
    if (Number.isInteger(prefs.page) && prefs.page >= 1) {
      state.page = prefs.page;
    }
    if (typeof prefs.profilesOpen === "boolean") {
      state.profilesOpen = prefs.profilesOpen;
    }
    if (typeof prefs.logOpen === "boolean") {
      state.logOpen = prefs.logOpen;
    }
    if (prefs.playground && typeof prefs.playground === "object") {
      const pg = prefs.playground;
      if (pg.mode === "design" || pg.mode === "profile") {
        state.playgroundMode = pg.mode;
      }
      if (["male", "female", "neutral"].includes(pg.designGender)) {
        el.pgDesignGender.value = pg.designGender;
      }
      if (typeof pg.voice === "string") {
        state.savedVoiceName = pg.voice;
      }
      if (["English", "Korean", "Japanese", "Chinese", "Auto"].includes(pg.language)) {
        el.ttsLanguage.value = pg.language;
        state.hasSavedLanguage = true;
      }
      if (["mp3", "wav", "opus", "aac", "flac"].includes(pg.format)) {
        el.ttsFormat.value = pg.format;
      }
      const spd = Number(pg.speed);
      if (Number.isFinite(spd) && spd >= 0.5 && spd <= 2.0) {
        el.ttsSpeed.value = String(spd);
      }
      if (typeof pg.withTimings === "boolean") {
        el.ttsWithTimings.checked = pg.withTimings;
      }
      if (typeof pg.scriptsExpanded === "boolean") {
        state.scriptsExpanded = pg.scriptsExpanded;
      }
      if (typeof pg.designsExpanded === "boolean") {
        state.designsExpanded = pg.designsExpanded;
      }
    }
    if (prefs.filters && typeof prefs.filters === "object") {
      if (typeof prefs.filters.query === "string") {
        state.filters.query = prefs.filters.query;
      }
      if (typeof prefs.filters.favoriteOnly === "boolean") {
        state.filters.favoriteOnly = prefs.filters.favoriteOnly;
      }
      if (typeof prefs.filters.publishedOnly === "boolean") {
        state.filters.publishedOnly = prefs.filters.publishedOnly;
      }
      if (typeof prefs.filters.deprecatedOnly === "boolean") {
        state.filters.deprecatedOnly = prefs.filters.deprecatedOnly;
      }
      const restoreSet = (arr, target) => {
        target.clear();
        if (Array.isArray(arr)) {
          for (const item of arr) {
            if (typeof item === "string" && item) target.add(item);
          }
        }
      };
      restoreSet(prefs.filters.genders, state.filters.genders);
      restoreSet(prefs.filters.modes, state.filters.modes);
      restoreSet(prefs.filters.languages, state.filters.languages);
      restoreSet(prefs.filters.tags, state.filters.tags);
    }
  } catch (_) {}

  el.voiceSort.value = state.sortBy;
  el.voicePageSize.value = String(state.pageSize);
  el.voiceSearch.value = state.filters.query;
}

export async function resetBrowserLocalStorage() {
  const confirmed = await confirmDestructiveAction({
    title: tr("confirm.resetStorageTitle"),
    message: tr("confirm.resetStorage"),
    confirmLabel: tr("browserPrefs.resetBtn"),
  });
  if (!confirmed) return;

  for (const key of getAppStorageKeys()) {
    try {
      localStorage.removeItem(key);
    } catch (_) {}
  }

  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) meta.content = "light dark";

  state.filters.query = "";
  state.filters.favoriteOnly = false;
  state.filters.publishedOnly = false;
  state.filters.deprecatedOnly = false;
  state.filters.genders.clear();
  state.filters.modes.clear();
  state.filters.languages.clear();
  state.filters.tags.clear();
  state.sortBy = "newest";
  state.pageSize = 10;
  state.page = 1;
  state.profilesOpen = true;
  state.logOpen = true;
  state.scriptsExpanded = false;
  state.designsExpanded = false;
  state.hasSavedLanguage = false;
  state.savedVoiceName = "";

  el.voiceSort.value = state.sortBy;
  el.voicePageSize.value = String(state.pageSize);
  el.voiceSearch.value = "";
  el.pgDesignGender.value = "male";
  el.ttsLanguage.value = state.defaultLanguage || "English";
  el.ttsFormat.value = "mp3";
  el.ttsSpeed.value = "1.0";
  el.ttsWithTimings.checked = true;
  renderVoiceSelect();
  setPlaygroundMode("design", { persist: false, syncLangFromVoice: false });

  if (window.i18n?.resetLang) {
    await window.i18n.resetLang();
    if (el.setUiLang) {
      el.setUiLang.value = window.i18n.getLang();
    }
  }

  syncStudioPanels();
  syncLogPanel();
  renderVoicesList();
  renderPresetChips();
  updateBrowserStorageBadge();
  showToast(tr("browserPrefs.resetDone"));
}

export function stopSyncLoop() {
  if (state.rafId != null) {
    cancelAnimationFrame(state.rafId);
    state.rafId = null;
  }
}

export function updateActiveWord() {
  const t = el.audioPlayer.currentTime;
  const tokens = el.wordTokens.querySelectorAll(".word-token");
  for (const token of tokens) {
    const start = Number(token.dataset.start);
    const end = Number(token.dataset.end);
    const active = t >= start && t <= end + 0.05;
    token.classList.toggle("is-active", active);
  }
}

export function startSyncLoop() {
  stopSyncLoop();
  const tick = () => {
    updateActiveWord();
    if (!el.audioPlayer.paused && !el.audioPlayer.ended) {
      state.rafId = requestAnimationFrame(tick);
    }
  };
  state.rafId = requestAnimationFrame(tick);
}

export function renderResultMeta(items) {
  el.resultMeta.textContent = "";
  for (const item of items) {
    if (!item) continue;
    const badge = document.createElement("span");
    if (typeof item === "string") {
      badge.className = "mono-badge";
      badge.textContent = item;
    } else {
      badge.className = item.className ? `mono-badge ${item.className}` : "mono-badge";
      badge.textContent = item.text;
      if (item.title) badge.title = item.title;
    }
    el.resultMeta.appendChild(badge);
  }
}

export function buildSimilarityBadge(simRaw) {
  if (simRaw === null || simRaw === undefined || simRaw === "") return null;
  const sim = Number(simRaw);
  if (!Number.isFinite(sim)) return null;
  const pct = Math.round(sim * 100);
  const isLow = sim < CLONE_SIMILARITY_WARN_THRESHOLD;
  return {
    text: isLow ? tr("result.similarityLow", { pct }) : tr("result.similarityOk", { pct }),
    className: isLow ? "badge-warn" : "badge-ok",
  };
}

export function renderWordTokens(words) {
  el.wordTokens.textContent = "";
  el.timingsCount.textContent = tr("result.wordsCount", { count: words.length });
  for (const w of words) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "word-token";
    btn.dataset.start = String(w.start);
    btn.dataset.end = String(w.end);

    const textSpan = document.createElement("span");
    textSpan.textContent = w.word;
    const timeSpan = document.createElement("span");
    timeSpan.className = "word-time";
    timeSpan.textContent = `${w.start.toFixed(2)}s`;

    btn.appendChild(textSpan);
    btn.appendChild(timeSpan);
    btn.addEventListener("click", () => {
      el.audioPlayer.currentTime = w.start;
      el.audioPlayer.play().catch(() => {});
    });
    el.wordTokens.appendChild(btn);
  }
}

export function syncPlaygroundClonePresetHint() {
  if (!el.ttsClonePresetInherit) return;
  const chosen =
    state.playgroundMode === "profile"
      ? state.voices.find((v) => v.name === el.ttsVoice.value)
      : null;
  const parentTemp =
    chosen?.sampling_preset && CLONE_STABILITY_PRESETS[chosen.sampling_preset]
      ? CLONE_STABILITY_PRESETS[chosen.sampling_preset].temperature
      : Number(state.runtimeSettings?.temperature ?? 0.9);
  const tempStr = Number.isFinite(parentTemp) ? String(Number(parentTemp.toFixed(2))) : "0.9";
  el.ttsClonePresetInherit.textContent = tr("pg.clonePresetInherit", { temp: tempStr });
}

export function syncPlaygroundPausePresetHint() {
  if (!el.ttsPausePresetInherit) return;
  const chosen =
    state.playgroundMode === "profile"
      ? state.voices.find((v) => v.name === el.ttsVoice.value)
      : null;
  const profilePause =
    chosen?.pause_preset && PAUSE_PRESETS[chosen.pause_preset]
      ? PAUSE_PRESETS[chosen.pause_preset]
      : null;
  const sent = profilePause
    ? profilePause.sentence_pause_ms
    : Number(state.runtimeSettings?.sentence_pause_ms ?? 1000);
  const para = profilePause
    ? profilePause.paragraph_pause_ms
    : Number(state.runtimeSettings?.paragraph_pause_ms ?? 2000);
  el.ttsPausePresetInherit.textContent = tr("pg.pausePresetInherit", {
    sent: Number.isFinite(sent) ? sent : 1000,
    para: Number.isFinite(para) ? para : 2000,
  });
}

export function syncPlaygroundLufsHint() {
  if (!el.ttsTargetLufs) return;
  const chosen =
    state.playgroundMode === "profile"
      ? state.voices.find((v) => v.name === el.ttsVoice.value)
      : null;
  const val =
    chosen?.target_lufs != null
      ? String(chosen.target_lufs)
      : String(state.runtimeSettings?.target_lufs ?? -16);
  el.ttsTargetLufs.placeholder = tr("pg.targetLufsInherit", { val });
}

export function syncInstructionsAvailability() {
  const isDesign = state.playgroundMode === "design";
  const chosen =
    state.playgroundMode === "profile"
      ? state.voices.find((v) => v.name === el.ttsVoice.value)
      : null;
  const isClone = Boolean(chosen && chosen.mode === "clone");
  syncPlaygroundClonePresetHint();
  syncPlaygroundPausePresetHint();
  syncPlaygroundLufsHint();
  if (el.ttsPausePreset) {
    el.ttsPausePreset.disabled = isDesign;
  }
  if (el.pgPausePresetField) {
    el.pgPausePresetField.classList.toggle("is-disabled-field", isDesign);
  }
  el.ttsInstructions.disabled = isClone;
  el.ttsInstructions.required = state.playgroundMode === "design";
  el.ttsInstructions.placeholder = isClone
    ? tr("pg.instructionsClonePlaceholder")
    : tr("pg.instructionsPlaceholder");
  if (el.ttsInstructionsField) {
    el.ttsInstructionsField.classList.toggle("is-disabled-field", isClone);
  }
  if (el.ttsInstructionsDisabledNote) {
    el.ttsInstructionsDisabledNote.hidden = !isClone;
  }
  if (el.btnManageDesigns) {
    el.btnManageDesigns.disabled = isClone;
  }
  if (el.btnExpandDesigns) {
    el.btnExpandDesigns.disabled = isClone;
  }
  for (const btn of el.designChips.querySelectorAll(".design-chip")) {
    btn.disabled = isClone;
  }
}

export function setPlaygroundMode(mode, { persist = true, syncLangFromVoice = true } = {}) {
  const next = mode === "profile" ? "profile" : "design";
  state.playgroundMode = next;
  const isDesign = next === "design";

  el.pgTabDesign.setAttribute("aria-selected", String(isDesign));
  el.pgTabDesign.setAttribute("tabindex", isDesign ? "0" : "-1");
  el.pgTabProfile.setAttribute("aria-selected", String(!isDesign));
  el.pgTabProfile.setAttribute("tabindex", !isDesign ? "0" : "-1");
  el.pgDesignRow.hidden = !isDesign;
  el.pgProfileRow.hidden = isDesign;
  el.ttsVoice.required = !isDesign;

  if (!isDesign) {
    if (!el.ttsVoice.value && state.voices.length > 0) {
      renderVoiceSelect();
    }
    const chosen = state.voices.find((v) => v.name === el.ttsVoice.value);
    if (syncLangFromVoice && chosen && chosen.language) {
      el.ttsLanguage.value = chosen.language;
      state.hasSavedLanguage = true;
      renderPresetChips();
    }
  }
  syncSelectedVoiceCards();
  syncInstructionsAvailability();
  if (persist) {
    saveStudioPrefs();
  }
}

export function clearGenerationResult() {
  stopSyncLoop();
  el.audioPlayer.pause();
  el.audioPlayer.removeAttribute("src");
  el.audioPlayer.load();
  if (state.lastAudioUrl) {
    URL.revokeObjectURL(state.lastAudioUrl);
    state.lastAudioUrl = null;
  }
  state.lastGeneratedBlob = null;
  state.lastTimingsPayload = null;
  state.activeHistoryId = null;

  el.btnDownloadAudio.removeAttribute("href");
  el.btnSaveAsClone.hidden = true;
  el.btnDownloadTimings.hidden = true;
  el.timingsSection.hidden = true;
  el.resultContent.hidden = true;
  el.resultMeta.textContent = "";
  el.wordTokens.textContent = "";
  el.timingsCount.textContent = "";
  el.resultEmpty.hidden = false;
  el.resultCard.hidden = !el.progressPanel.hidden && el.resultContent.hidden;
  renderHistoryList();
}

export async function trackStudioJob(initialJob, meta, { autoplay = true } = {}) {
  let job = initialJob;
  state.isGenerating = true;
  state.activeJobId = job.job_id;
  state.activeJobStatus = job.status || "queued";
  state.activeJobQueuePos = job.queue_position ?? null;
  state.activeJobChunks = Array.isArray(job.chunks) ? job.chunks : null;
  state.activeJobChunksJobId = job.job_id;
  syncGenerateButtonState();
  saveActiveJobSession({ jobId: job.job_id, ...meta });

  setResultDrawerOpen(true);
  renderProgressPanel({
    busy: true,
    stage: job.stage || "preparing",
    detail: job.detail || tr("stage.preparing"),
    elapsed_seconds: job.elapsed_seconds ?? 0,
    progress: job.progress ?? null,
  });
  renderProgressChunks();
  scheduleNextPoll(500);

  try {
    let consecutivePollErrors = 0;

    while (job.status === "queued" || job.status === "running" || job.status === "cancelling") {
      state.activeJobStatus = job.status;
      state.activeJobQueuePos = job.queue_position ?? null;
      state.activeJobChunks = Array.isArray(job.chunks) ? job.chunks : null;
      state.activeJobChunksJobId = job.job_id;
      renderProgressChunks();
      if (job.status === "queued" || job.status === "cancelling") {
        renderProgressPanel({ busy: true, stage: job.stage || "idle", detail: job.detail });
      }
      await new Promise((resolve) => setTimeout(resolve, 800));
      try {
        const pollResp = await apiFetch(`admin/jobs/${encodeURIComponent(job.job_id)}`);
        job = await pollResp.json();
        consecutivePollErrors = 0;
      } catch (pollErr) {
        if (pollErr && /not found|404/i.test(String(pollErr.message || ""))) {
          return;
        }
        consecutivePollErrors += 1;
        if (consecutivePollErrors > 5) throw pollErr;
      }
    }

    state.activeJobStatus = job.status;
    state.activeJobQueuePos = null;

    if (job.status === "cancelled") {
      loadHistory();
      showToast(tr("liveJobs.cancelled"));
      return;
    }

    if (job.status === "error" || !job.result) {
      loadHistory();
      throw new Error(job.error || tr("common.requestFailed", { status: job.error_status || 500 }));
    }

    const res = job.result;
    const fmt = res.format || meta.fmt || "mp3";
    const audioResp = await apiFetch(`admin/jobs/${encodeURIComponent(job.job_id)}/audio`);
    const blob = await audioResp.blob();

    state.lastAudioUrl = URL.createObjectURL(blob);
    state.lastGeneratedBlob = blob;
    state.lastGeneratedText = meta.input ?? res.text ?? "";
    state.lastGeneratedLanguage = res.language || meta.language || "Korean";
    state.lastGeneratedGender = meta.isDesign
      ? meta.gender || ""
      : state.voices.find((v) => v.name === res.voice)?.gender || "";
    state.lastGeneratedFormat = fmt;
    state.lastGeneratedInstructions = meta.instructions || "";
    state.lastGeneratedSourceLabel = meta.isDesign
      ? "VoiceDesign"
      : state.voices.find((v) => v.name === res.voice)?.display_name || res.voice;
    state.activeHistoryId = res.history_id || null;

    if (meta.withTimings) {
      state.lastTimingsPayload = {
        voice: res.voice,
        language: res.language,
        duration_sec: res.duration_sec,
        sample_rate: res.sample_rate,
        text: res.text,
        words: res.words || [],
      };
      el.btnDownloadTimings.hidden = false;
      el.timingsSection.hidden = false;
      renderWordTokens(res.words || []);
    } else {
      state.lastTimingsPayload = null;
      el.btnDownloadTimings.hidden = true;
      el.timingsSection.hidden = true;
    }

    el.audioPlayer.src = state.lastAudioUrl;
    el.btnDownloadAudio.href = state.lastAudioUrl;
    el.btnDownloadAudio.download = `tts-${res.voice}.${fmt}`;
    el.btnSaveAsClone.hidden = false;
    renderResultMeta([
      tr("result.voiceBadge", { voice: res.voice }),
      `${fmt.toUpperCase()} · ${Number(res.duration_sec).toFixed(2)}s · ${res.sample_rate} Hz`,
      res.generation_time_sec != null
        ? tr("historyTab.genTimeBadge", { sec: Number(res.generation_time_sec).toFixed(1) })
        : null,
      (res.chunk_count || 1) > 1
        ? tr("historyTab.chunksBadge", { count: res.chunk_count })
        : null,
      buildSimilarityBadge(res.speaker_similarity),
    ]);

    el.resultCard.hidden = false;
    el.resultEmpty.hidden = true;
    el.resultContent.hidden = false;
    stopReferenceAudio();
    if (autoplay) {
      el.audioPlayer.play().catch(() => {});
    }
    loadHistory();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    stopChunkPreview();
    state.activeJobChunks = null;
    state.activeJobChunksJobId = null;
    renderProgressChunks();
    clearActiveJobSession();
    state.isGenerating = false;
    state.activeJobId = null;
    state.activeJobStatus = null;
    state.activeJobQueuePos = null;
    if (el.btnCancelCurrentJob) {
      el.btnCancelCurrentJob.hidden = true;
      el.btnCancelCurrentJob.disabled = false;
      el.btnCancelCurrentJob.textContent = tr("result.cancelJob");
    }
    syncGenerateButtonState();
    await refreshHealth();
    await refreshActivity();
  }
}

export async function resumeActiveJobIfAny() {
  const saved = loadActiveJobSession();
  if (!saved || !saved.jobId || state.isGenerating) return;
  try {
    const resp = await fetch(appUrl(`admin/jobs/${encodeURIComponent(saved.jobId)}`));
    if (!resp.ok) {
      clearActiveJobSession();
      return;
    }
    const job = await resp.json();
    if (job.status === "queued" || job.status === "running" || job.status === "cancelling") {
      await trackStudioJob(job, saved, { autoplay: false });
    } else {
      clearActiveJobSession();
    }
  } catch (_) {
    clearActiveJobSession();
  }
}

export async function handleGenerateSubmit(e) {
  e.preventDefault();
  if (state.isGenerating) return;
  if (!el.ttsForm.reportValidity()) return;

  const isDesign = state.playgroundMode === "design";
  const withTimings = el.ttsWithTimings.checked;
  const fmt = el.ttsFormat.value;
  const rawSpeed = Number(el.ttsSpeed.value);
  const speed = Number.isFinite(rawSpeed) ? Math.min(2.0, Math.max(0.5, rawSpeed)) : 1.0;
  const rawLufs =
    el.ttsTargetLufs && !el.ttsTargetLufs.disabled ? el.ttsTargetLufs.value.trim() : "";
  const parsedLufs = rawLufs ? Number(rawLufs) : null;
  const targetLufs = parsedLufs !== null && Number.isFinite(parsedLufs) ? parsedLufs : null;
  const payload = isDesign
    ? {
        model: "qwen3-tts",
        input: el.ttsInput.value.trim(),
        voice: "voice-design",
        gender: el.pgDesignGender.value || null,
        language: el.ttsLanguage.value || state.defaultLanguage || "English",
        response_format: fmt,
        speed,
        instructions: el.ttsInstructions.value.trim() || null,
        sampling_preset: el.ttsClonePreset?.value || null,
        target_lufs: targetLufs,
        save_history: true,
      }
    : {
        model: "qwen3-tts",
        input: el.ttsInput.value.trim(),
        voice: el.ttsVoice.value,
        response_format: fmt,
        speed,
        instructions: el.ttsInstructions.disabled ? null : el.ttsInstructions.value.trim() || null,
        language: el.ttsLanguage.value || null,
        sampling_preset: el.ttsClonePreset?.value || null,
        pause_preset: el.ttsPausePreset?.value || null,
        target_lufs: targetLufs,
        save_history: true,
      };

  state.isGenerating = true;
  state.activeJobStatus = "queued";
  syncGenerateButtonState();
  stopReferenceAudio();
  clearGenerationResult();

  try {
    const startResp = await apiFetch("admin/jobs/speech", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...payload, with_timings: withTimings }),
    });
    const initialJob = await startResp.json();
    await trackStudioJob(initialJob, {
      isDesign,
      withTimings,
      fmt,
      input: payload.input,
      language: payload.language,
      gender: payload.gender || "",
      instructions: payload.instructions || "",
    });
  } catch (err) {
    stopChunkPreview();
    state.activeJobChunks = null;
    state.activeJobChunksJobId = null;
    renderProgressChunks();
    clearActiveJobSession();
    state.isGenerating = false;
    state.activeJobId = null;
    state.activeJobStatus = null;
    state.activeJobQueuePos = null;
    syncGenerateButtonState();
    showToast(err.message, true);
    await refreshHealth();
    await refreshActivity();
  }
}

/* ---------- Voice Create / Edit Dialog & Recording ---------- */

export function syncStudioPanels() {
  el.studioWorkspace.dataset.profiles = state.profilesOpen ? "open" : "collapsed";
  if (el.studioColRightWrap) {
    el.studioColRightWrap.inert = !state.profilesOpen;
  }
  el.btnExpandRight.setAttribute("aria-expanded", String(state.profilesOpen));
  const label = state.profilesOpen ? tr("rail.collapseProfiles") : tr("rail.expandProfiles");
  el.btnExpandRight.dataset.tooltip = label;
  el.btnExpandRight.setAttribute("aria-label", label);
}

export function syncLogPanel() {
  el.studioColMain.dataset.log = state.logOpen ? "open" : "collapsed";
  el.activityLogSection.dataset.collapsed = String(!state.logOpen);
  el.btnToggleLog.setAttribute("aria-expanded", String(state.logOpen));
  const label = state.logOpen ? tr("log.collapse") : tr("log.expand");
  el.btnToggleLog.dataset.tooltip = label;
  el.btnToggleLog.setAttribute("aria-label", label);
  if (state.logOpen) {
    requestAnimationFrame(() => {
      el.activityLogList.scrollTop = el.activityLogList.scrollHeight;
    });
  }
}

export function setResultDrawerOpen(open) {
  state.resultDrawerOpen = Boolean(open);
  el.panelStudio.dataset.drawer = state.resultDrawerOpen ? "open" : "closed";
  el.btnToggleDrawer.setAttribute("aria-expanded", String(state.resultDrawerOpen));
  el.btnToggleDrawer.classList.toggle("is-active", state.resultDrawerOpen);
  const label = state.resultDrawerOpen ? tr("rail.closeDrawer") : tr("rail.openDrawer");
  el.btnToggleDrawer.dataset.tooltip = label;
  el.btnToggleDrawer.setAttribute("aria-label", label);
  el.resultDrawer.setAttribute("aria-hidden", String(!state.resultDrawerOpen));
  el.resultDrawer.inert = !state.resultDrawerOpen;
}

/* ---------- Studio Persistent History ---------- */

export async function loadPresets({ prefetched = null } = {}) {
  try {
    const resp = await (prefetched || apiFetch("admin/presets"));
    const data = await resp.json();
    state.presets = {
      scripts: Array.isArray(data.scripts) ? data.scripts : [],
      voice_designs: Array.isArray(data.voice_designs) ? data.voice_designs : [],
    };
    renderPresetChips();
    if (el.presetsDialog.open) {
      renderPresetsDialogList();
    }
  } catch (err) {
    showToast(tr("presets.loadFailed", { msg: err.message }), true);
  }
}

export function renderChipsBlock({
  barEl,
  chipsEl,
  expandBtn,
  items,
  expanded,
  activeLang,
  isDesign,
  onClickItem,
}) {
  if (!chipsEl) return;
  chipsEl.replaceChildren();
  if (barEl) {
    barEl.classList.toggle("is-expanded", expanded);
  }
  if (expandBtn) {
    expandBtn.setAttribute("aria-expanded", String(expanded));
    const tip = expanded ? tr("pg.collapseExamples") : tr("pg.expandAllExamples");
    expandBtn.dataset.tooltip = tip;
    expandBtn.setAttribute("aria-label", tip);
  }

  const makeChip = (item) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = isDesign ? "chip design-chip" : "chip";
    btn.textContent = item.label;
    btn.title = isDesign ? item.instruct : item.text;
    btn.addEventListener("click", () => onClickItem(item));
    return btn;
  };

  if (!expanded) {
    const filtered =
      activeLang === "Auto"
        ? items
        : items.filter((item) => (item.language || "English") === activeLang);
    const toShow = filtered.length > 0 ? filtered : items;
    for (const item of toShow) {
      chipsEl.appendChild(makeChip(item));
    }
    return;
  }

  const order = ["English", "Korean", "Japanese", "Chinese"];
  const grouped = new Map();
  for (const item of items) {
    const lang = item.language || "English";
    if (!grouped.has(lang)) grouped.set(lang, []);
    grouped.get(lang).push(item);
  }
  const langs = [
    ...order.filter((l) => grouped.has(l)),
    ...Array.from(grouped.keys()).filter((l) => !order.includes(l)),
  ];

  for (const lang of langs) {
    const row = document.createElement("div");
    row.className = "quick-lang-row";
    if (lang === activeLang) {
      row.classList.add("is-active-lang");
    }
    const tag = document.createElement("span");
    tag.className = "quick-lang-tag";
    tag.textContent = getLangShortCode(lang);
    row.appendChild(tag);
    for (const item of grouped.get(lang) || []) {
      row.appendChild(makeChip(item));
    }
    chipsEl.appendChild(row);
  }
}

export function renderPresetChips() {
  const activeLang = el.ttsLanguage.value || state.defaultLanguage || "English";

  renderChipsBlock({
    barEl: el.scriptSamplesBar,
    chipsEl: el.scriptChips,
    expandBtn: el.btnExpandScripts,
    items: state.presets.scripts || [],
    expanded: state.scriptsExpanded,
    activeLang,
    isDesign: false,
    onClickItem: (item) => {
      el.ttsInput.value = item.text || "";
      if ((activeLang === "Auto" || state.scriptsExpanded) && item.language && item.language !== el.ttsLanguage.value) {
        el.ttsLanguage.value = item.language;
        state.hasSavedLanguage = true;
        renderPresetChips();
        saveStudioPrefs();
      }
      el.ttsInput.focus();
    },
  });

  renderChipsBlock({
    barEl: el.designSamplesBar,
    chipsEl: el.designChips,
    expandBtn: el.btnExpandDesigns,
    items: state.presets.voice_designs || [],
    expanded: state.designsExpanded,
    activeLang,
    isDesign: true,
    onClickItem: (item) => {
      if (state.playgroundMode === "design" && item.gender !== undefined) {
        el.pgDesignGender.value = item.gender;
      }
      el.ttsInstructions.value = item.instruct || "";
      saveStudioPrefs();
      el.ttsInstructions.focus();
    },
  });

  syncInstructionsAvailability();
}

export function resetPresetForm(kind = el.pfKind.value || "scripts") {
  const targetLang =
    el.ttsLanguage.value === "Auto"
      ? state.defaultLanguage || "English"
      : el.ttsLanguage.value || state.defaultLanguage || "English";
  el.pfKind.value = kind;
  el.pfId.value = "";
  el.pfLabel.value = "";
  el.pfLanguage.value = targetLang;
  el.pfText.value = "";
  if (el.pfDesignLanguage) {
    el.pfDesignLanguage.value = targetLang === "Auto" ? "English" : targetLang;
  }
  el.pfGender.value = el.pgDesignGender.value || "male";
  el.pfInstruct.value = "";

  const isScripts = kind === "scripts";
  el.pfScriptFields.hidden = !isScripts;
  el.pfDesignFields.hidden = isScripts;
  el.pfText.required = isScripts;
  el.pfInstruct.required = !isScripts;
}

export function fillPresetFormFromCurrent() {
  const kind = el.pfKind.value || "scripts";
  const targetLang =
    el.ttsLanguage.value === "Auto"
      ? state.defaultLanguage || "English"
      : el.ttsLanguage.value || state.defaultLanguage || "English";
  if (kind === "scripts") {
    el.pfLanguage.value = targetLang;
    el.pfText.value = el.ttsInput.value.trim();
    if (!el.pfLabel.value.trim() && el.pfText.value) {
      el.pfLabel.value = el.pfText.value.slice(0, 18);
    }
  } else {
    if (el.pfDesignLanguage) {
      el.pfDesignLanguage.value = targetLang === "Auto" ? "English" : targetLang;
    }
    el.pfGender.value = el.pgDesignGender.value || "";
    el.pfInstruct.value = el.ttsInstructions.value.trim();
    if (!el.pfLabel.value.trim() && el.pfInstruct.value) {
      el.pfLabel.value = el.pfInstruct.value.slice(0, 18);
    }
  }
  if (!el.pfId.value.trim()) {
    el.pfId.value = `${kind === "scripts" ? "script" : "design"}-${Date.now().toString(36).slice(-5)}`;
  }
}

export function renderPresetsDialogList() {
  const kind = el.pfKind.value || "scripts";
  const items = kind === "scripts" ? state.presets.scripts : state.presets.voice_designs;
  el.presetsList.replaceChildren();

  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "muted-text";
    empty.textContent = tr("presets.empty");
    el.presetsList.appendChild(empty);
    return;
  }

  for (const item of items) {
    const card = document.createElement("div");
    card.className = "preset-item";
    card.setAttribute("role", "listitem");

    const head = document.createElement("div");
    head.className = "preset-item-head";

    const meta = document.createElement("div");
    meta.className = "preset-item-meta";
    const title = document.createElement("strong");
    title.textContent = item.label;
    const idBadge = document.createElement("span");
    idBadge.className = "mono-badge";
    idBadge.textContent = item.id;
    meta.append(title, idBadge);

    if (kind === "scripts") {
      const langBadge = document.createElement("span");
      langBadge.className = "badge badge-lang";
      langBadge.textContent = item.language;
      meta.appendChild(langBadge);
    } else {
      const langBadge = document.createElement("span");
      langBadge.className = "badge badge-lang";
      langBadge.textContent = item.language || "English";
      meta.appendChild(langBadge);
      if (item.gender) {
        const gBadge = document.createElement("span");
        gBadge.className = "badge";
        gBadge.textContent = item.gender;
        meta.appendChild(gBadge);
      }
    }

    const actions = document.createElement("div");
    actions.className = "preset-item-actions";

    const btnEdit = document.createElement("button");
    btnEdit.type = "button";
    setIconButton(btnEdit, "pencil", tr("presets.edit"), {
      className: "btn btn-secondary btn-icon",
      pos: "left",
    });
    btnEdit.addEventListener("click", () => {
      el.pfId.value = item.id;
      el.pfLabel.value = item.label;
      if (kind === "scripts") {
        el.pfLanguage.value = item.language || state.defaultLanguage || "English";
        el.pfText.value = item.text || "";
      } else {
        if (el.pfDesignLanguage) {
          el.pfDesignLanguage.value = item.language || state.defaultLanguage || "English";
        }
        el.pfGender.value = item.gender || "";
        el.pfInstruct.value = item.instruct || "";
      }
      el.pfLabel.focus();
    });

    const btnDel = document.createElement("button");
    btnDel.type = "button";
    setIconButton(btnDel, "trash", tr("presets.delete"), {
      className: "btn btn-secondary btn-icon",
      pos: "left",
    });
    btnDel.addEventListener("click", () => handleDeletePreset(kind, item.id));

    actions.append(btnEdit, btnDel);
    head.append(meta, actions);

    const preview = document.createElement("p");
    preview.className = "preset-item-text";
    preview.textContent = kind === "scripts" ? item.text : item.instruct;

    card.append(head, preview);
    el.presetsList.appendChild(card);
  }
}

export function openPresetsDialog(kind) {
  el.presetsDialogTitle.textContent =
    kind === "scripts" ? tr("presets.scriptsTitle") : tr("presets.designsTitle");
  resetPresetForm(kind);
  renderPresetsDialogList();
  el.presetsDialog.showModal();
}

export async function handleSavePreset(e) {
  e.preventDefault();
  const kind = el.pfKind.value || "scripts";
  const endpoint =
    kind === "scripts" ? "admin/presets/scripts" : "admin/presets/voice-designs";
  const body =
    kind === "scripts"
      ? {
          id: el.pfId.value.trim(),
          label: el.pfLabel.value.trim(),
          language: el.pfLanguage.value,
          text: el.pfText.value.trim(),
        }
      : {
          id: el.pfId.value.trim(),
          label: el.pfLabel.value.trim(),
          language: el.pfDesignLanguage ? el.pfDesignLanguage.value : "English",
          gender: el.pfGender.value,
          instruct: el.pfInstruct.value.trim(),
        };

  el.btnPresetSave.disabled = true;
  try {
    const resp = await apiFetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${resp.status}`);
    }
    showToast(tr("presets.saved"));
    resetPresetForm(kind);
    await loadPresets();
  } catch (err) {
    showToast(tr("common.saveFailed", { msg: err.message }), true);
  } finally {
    el.btnPresetSave.disabled = false;
  }
}

export async function handleDeletePreset(kind, id) {
  const endpoint =
    kind === "scripts"
      ? `admin/presets/scripts/${encodeURIComponent(id)}`
      : `admin/presets/voice-designs/${encodeURIComponent(id)}`;
  try {
    const resp = await apiFetch(endpoint, { method: "DELETE" });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${resp.status}`);
    }
    showToast(tr("presets.deleted", { id }));
    await loadPresets();
  } catch (err) {
    showToast(tr("common.deleteFailed", { msg: err.message }), true);
  }
}
