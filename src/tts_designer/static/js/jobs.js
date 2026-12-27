/* tts-designer UI module: jobs.js */

import { ACTIVE_JOB_STORAGE_KEY, ICONS, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, appUrl, getSourceLabel, getStageLabel, showToast, tr } from "./core.js";
import { buildSimilarityBadge } from "./studio.js";
import { loadHistory, loadHistoryTab } from "./history.js";
import { loadVoices } from "./voices.js";

let pollTimer = null;

let currentPollMs = 4000;

export function saveActiveJobSession(meta) {
  try {
    sessionStorage.setItem(ACTIVE_JOB_STORAGE_KEY, JSON.stringify(meta));
  } catch (_) {}
}

export function clearActiveJobSession() {
  try {
    sessionStorage.removeItem(ACTIVE_JOB_STORAGE_KEY);
  } catch (_) {}
}

export function loadActiveJobSession() {
  try {
    const raw = sessionStorage.getItem(ACTIVE_JOB_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && parsed.jobId ? parsed : null;
  } catch (_) {
    return null;
  }
}

export function syncGenerateButtonState() {
  if (!el.btnGenerate) return;
  if (state.isGenerating) {
    el.btnGenerate.disabled = true;
    el.btnGenerateIcon.innerHTML = ICONS.loader;
    if (el.btnGenerateLabel) el.btnGenerateLabel.textContent = tr("pg.generating");
    el.btnGenerate.dataset.tooltip = tr("pg.generating");
  } else {
    el.btnGenerate.disabled = false;
    el.btnGenerateIcon.innerHTML = ICONS.play;
    if (el.btnGenerateLabel) el.btnGenerateLabel.textContent = tr("pg.generate");
    el.btnGenerate.dataset.tooltip = "Cmd/Ctrl+Enter";
  }
}

export function setChunkPlayIcon(btn, isPlaying) {
  btn.textContent = "";
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "12");
  svg.setAttribute("height", "12");
  svg.setAttribute("fill", "currentColor");
  svg.setAttribute("aria-hidden", "true");
  if (isPlaying) {
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    rect.setAttribute("x", "6");
    rect.setAttribute("y", "6");
    rect.setAttribute("width", "12");
    rect.setAttribute("height", "12");
    rect.setAttribute("rx", "1.5");
    svg.appendChild(rect);
  } else {
    const poly = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
    poly.setAttribute("points", "6 4 20 12 6 20 6 4");
    svg.appendChild(poly);
  }
  btn.appendChild(svg);
}

export function findLiveChunk(jobId, chunkIndex) {
  if (!jobId) return null;
  if (state.activeJobChunksJobId === jobId && Array.isArray(state.activeJobChunks)) {
    const found = state.activeJobChunks.find((c) => c.index === chunkIndex);
    if (found) return found;
  }
  if (Array.isArray(state.liveJobs)) {
    const job = state.liveJobs.find((j) => j.job_id === jobId);
    if (job && Array.isArray(job.chunks)) {
      return job.chunks.find((c) => c.index === chunkIndex) || null;
    }
  }
  return null;
}

export function syncChunkPreviewButtons() {
  const rows = document.querySelectorAll(".progress-chunk-row");
  rows.forEach((row) => {
    const key = row.dataset.chunkKey || "";
    const playing = Boolean(state.chunkPreviewKey && key === state.chunkPreviewKey);
    row.classList.toggle("is-playing", playing);
    const btn = row.querySelector(".chunk-play-btn");
    if (!btn) return;
    btn.classList.toggle("is-playing", playing);
    setChunkPlayIcon(btn, playing);
    const num = Number(row.dataset.chunkIndex || 0) + 1;
    const label = playing ? tr("result.chunkStop", { num }) : tr("result.chunkPlay", { num });
    btn.dataset.tooltip = label;
    btn.setAttribute("aria-label", label);
  });
}

export function stopChunkPreview() {
  if (state.chunkPreviewAudio) {
    try {
      state.chunkPreviewAudio.pause();
      state.chunkPreviewAudio.removeAttribute("src");
    } catch (_) {}
    state.chunkPreviewAudio = null;
  }
  state.chunkPreviewKey = null;
  syncChunkPreviewButtons();
}

export function toggleChunkPreview(jobId, chunk) {
  if (!jobId || !chunk || chunk.status !== "done") return;
  const key = `${jobId}:${chunk.index}`;
  if (state.chunkPreviewKey === key && state.chunkPreviewAudio) {
    stopChunkPreview();
    return;
  }
  stopChunkPreview();
  if (el.audioPlayer && !el.audioPlayer.paused) {
    el.audioPlayer.pause();
  }
  if (el.histTabAudio && !el.histTabAudio.paused) {
    el.histTabAudio.pause();
  }
  const audioUrl = appUrl(`admin/jobs/${encodeURIComponent(jobId)}/chunks/${chunk.index}`);
  const audio = new Audio(audioUrl);
  state.chunkPreviewAudio = audio;
  state.chunkPreviewKey = key;
  syncChunkPreviewButtons();

  const cleanup = () => {
    if (state.chunkPreviewAudio !== audio) return;
    state.chunkPreviewAudio = null;
    state.chunkPreviewKey = null;
    syncChunkPreviewButtons();
  };
  audio.addEventListener("ended", cleanup);
  audio.addEventListener("error", () => {
    cleanup();
    showToast(tr("result.chunkPlayFailed"), true);
  });
  audio.play().catch(() => {
    cleanup();
    showToast(tr("result.chunkPlayFailed"), true);
  });
}

export function renderChunkRowsInto(container, jobId, chunks) {
  if (!container || !jobId || !Array.isArray(chunks)) return;
  const needsRebuild =
    container.dataset.jobId !== jobId ||
    container.children.length !== chunks.length;

  if (needsRebuild) {
    container.textContent = "";
    container.dataset.jobId = jobId;
    chunks.forEach((chunk) => {
      const row = document.createElement("div");
      row.className = "progress-chunk-row";
      row.dataset.chunkIndex = String(chunk.index);
      row.dataset.chunkKey = `${jobId}:${chunk.index}`;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary btn-icon chunk-play-btn";
      btn.addEventListener("click", () => {
        const targetJobId = container.dataset.jobId || jobId;
        const current = findLiveChunk(targetJobId, chunk.index);
        if (current) toggleChunkPreview(targetJobId, current);
      });

      const idxBadge = document.createElement("span");
      idxBadge.className = "mono-badge chunk-idx-badge";
      idxBadge.textContent = `#${chunk.index + 1}`;

      const textEl = document.createElement("span");
      textEl.className = "chunk-text";
      textEl.textContent = chunk.text || "";
      textEl.title = chunk.text || "";

      const meta = document.createElement("span");
      meta.className = "chunk-meta";

      row.append(btn, idxBadge, textEl, meta);
      container.appendChild(row);
    });
  }

  chunks.forEach((chunk, idx) => {
    const row = container.children[idx];
    if (!row) return;
    const key = `${jobId}:${chunk.index}`;
    const isDone = chunk.status === "done";
    const isRunning = chunk.status === "running";
    const isPlaying = Boolean(state.chunkPreviewKey && state.chunkPreviewKey === key);

    row.dataset.chunkKey = key;
    row.className =
      "progress-chunk-row" +
      (isRunning ? " is-running" : isDone ? " is-done" : " is-pending") +
      (isPlaying ? " is-playing" : "");

    const btn = row.querySelector(".chunk-play-btn");
    if (btn) {
      btn.disabled = !isDone;
      btn.classList.toggle("is-playing", isPlaying);
      setChunkPlayIcon(btn, isPlaying);
      const num = chunk.index + 1;
      const label = isPlaying ? tr("result.chunkStop", { num }) : tr("result.chunkPlay", { num });
      btn.dataset.tooltip = label;
      btn.setAttribute("aria-label", label);
    }

    const meta = row.querySelector(".chunk-meta");
    if (meta) {
      meta.textContent = "";
      if (isDone) {
        if (chunk.duration_sec != null) {
          const durBadge = document.createElement("span");
          durBadge.className = "mono-badge";
          durBadge.textContent = `${Number(chunk.duration_sec).toFixed(1)}s`;
          meta.appendChild(durBadge);
        }
        const simBadgeData = buildSimilarityBadge(chunk.speaker_similarity);
        if (simBadgeData) {
          const simBadge = document.createElement("span");
          simBadge.className = `mono-badge ${simBadgeData.className}`;
          simBadge.textContent = `${Math.round(Number(chunk.speaker_similarity) * 100)}%`;
          simBadge.title = simBadgeData.text;
          meta.appendChild(simBadge);
        }
      } else {
        const stBadge = document.createElement("span");
        stBadge.className = `mono-badge ${isRunning ? "chunk-status-running" : "chunk-status-pending"}`;
        stBadge.textContent = isRunning ? tr("result.chunkRunning") : tr("result.chunkPending");
        meta.appendChild(stBadge);
      }
    }
  });
}

export function renderProgressChunks() {
  if (!el.progressChunks || !el.progressChunksList || !el.progressChunksCount) return;
  const chunks = state.activeJobChunks;
  const jobId = state.activeJobChunksJobId;
  const hideForQueued = state.isGenerating && state.activeJobStatus === "queued";
  if (hideForQueued || !jobId || !Array.isArray(chunks) || chunks.length < 2) {
    el.progressChunks.hidden = true;
    el.progressChunksList.textContent = "";
    delete el.progressChunksList.dataset.jobId;
    return;
  }

  const doneCount = chunks.filter((c) => c.status === "done").length;
  el.progressChunksCount.textContent = tr("result.chunksCount", {
    done: doneCount,
    total: chunks.length,
  });
  el.progressChunks.hidden = false;
  if (el.btnProgressChunksToggle) {
    el.btnProgressChunksToggle.setAttribute("aria-expanded", String(Boolean(state.studioChunksOpen)));
  }
  el.progressChunksList.hidden = !state.studioChunksOpen;
  renderChunkRowsInto(el.progressChunksList, jobId, chunks);
}

export function renderProgressPanel(data) {
  const isBusy = Boolean(data.busy) || state.isGenerating;
  el.progressPanel.hidden = !isBusy;
  el.resultCard.hidden = isBusy && el.resultContent.hidden;
  if (el.btnCancelCurrentJob) {
    const showCancel = Boolean(state.isGenerating && state.activeJobId);
    el.btnCancelCurrentJob.hidden = !showCancel;
    if (showCancel) {
      const cancelling = state.activeJobStatus === "cancelling";
      el.btnCancelCurrentJob.disabled = cancelling;
      el.btnCancelCurrentJob.textContent = cancelling
        ? tr("result.cancelling")
        : tr("result.cancelJob");
    }
  }
  if (!isBusy) {
    stopChunkPreview();
    state.activeJobChunks = null;
    state.activeJobChunksJobId = null;
    renderProgressChunks();
    return;
  }

  if (state.isGenerating && state.activeJobStatus === "queued") {
    el.progressDetail.textContent = tr("liveJobs.queuedWaiting", {
      pos: state.activeJobQueuePos || 1,
    });
    el.progressElapsed.textContent = "-";
    el.progressBar.removeAttribute("value");
    el.progressPct.hidden = true;
    el.stepModel.className = "stage-step";
    el.stepSynth.className = "stage-step";
    el.stepWhisper.className = "stage-step";
    renderProgressChunks();
    return;
  }

  if (state.isGenerating && state.activeJobStatus === "cancelling") {
    el.progressDetail.textContent = tr("liveJobs.cancelRequested");
    return;
  }

  if (!data.busy && state.isGenerating) return;

  const stage = data.stage || "idle";
  let detailText = data.detail || getStageLabel(stage);
  if (!state.isGenerating && Array.isArray(state.liveJobs)) {
    const runningJob = state.liveJobs.find(
      (j) => j.status === "running" || j.status === "cancelling"
    );
    if (runningJob) {
      const prefix = `[${getSourceLabel(runningJob.source)} · ${runningJob.voice_label || runningJob.voice}]`;
      if (!detailText.startsWith("[")) {
        detailText = `${prefix} ${detailText}`;
      }
    }
  }
  el.progressDetail.textContent = detailText;
  el.progressElapsed.textContent =
    data.elapsed_seconds != null ? `${Number(data.elapsed_seconds).toFixed(1)}s` : "0.0s";

  if (data.progress != null) {
    el.progressBar.value = Number(data.progress);
    el.progressPct.hidden = false;
    el.progressPct.textContent = `${Math.round(Number(data.progress))}%`;
  } else {
    el.progressBar.removeAttribute("value");
    el.progressPct.hidden = true;
  }

  const sModel = ["preparing", "downloading_tts", "loading_tts", "unloading"].includes(stage);
  const sSynth = ["synthesizing", "encoding"].includes(stage);
  const sWhisper = ["downloading_whisper", "aligning_whisper", "transcribing"].includes(stage);

  el.stepModel.className = sModel ? "stage-step is-active" : sSynth || sWhisper ? "stage-step is-done" : "stage-step";
  el.stepSynth.className = sSynth ? "stage-step is-active" : sWhisper ? "stage-step is-done" : "stage-step";
  el.stepWhisper.className = sWhisper ? "stage-step is-active" : "stage-step";
}

export function renderCacheBadges(cached) {
  if (!cached) return;
  el.cacheBadges.textContent = "";
  const items = [
    ["CustomVoice", cached.custom_voice],
    [`Base (${tr("mode.clone")})`, cached.base],
    ["VoiceDesign", cached.voice_design],
    ["Whisper", cached.whisper],
  ];
  for (const [label, ok] of items) {
    const span = document.createElement("span");
    span.className = ok ? "mono-badge badge-ok" : "mono-badge";
    span.textContent = `${label}: ${ok ? tr("cache.cached") : tr("cache.notDownloaded")}`;
    el.cacheBadges.appendChild(span);
  }
}

export function renderActivityLogs(logs) {
  if (!Array.isArray(logs)) return;
  const key =
    logs.length === 0
      ? "empty"
      : `${logs.length}|${logs[0].time}|${logs[logs.length - 1].time}|${logs[logs.length - 1].message}`;
  if (key === state.lastActivityLogKey) return;
  state.lastActivityLogKey = key;

  el.activityLogList.textContent = "";
  if (logs.length === 0) {
    const empty = document.createElement("div");
    empty.className = "activity-empty";
    empty.textContent = tr("log.empty");
    el.activityLogList.appendChild(empty);
    return;
  }
  for (const entry of logs) {
    const row = document.createElement("div");
    row.className = "activity-row";
    const t = document.createElement("span");
    t.className = "activity-time";
    t.textContent = `[${entry.time}]`;
    const msg = document.createElement("span");
    msg.textContent = entry.message;
    row.appendChild(t);
    row.appendChild(msg);
    el.activityLogList.appendChild(row);
  }
  el.activityLogList.scrollTop = el.activityLogList.scrollHeight;
  requestAnimationFrame(() => {
    el.activityLogList.scrollTop = el.activityLogList.scrollHeight;
  });
}

export function scheduleNextPoll(delayMs) {
  currentPollMs = delayMs;
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(() => {
    if (!document.hidden) refreshHealth();
    else scheduleNextPoll(4000);
  }, delayMs);
}

export async function refreshActivity() {
  try {
    const resp = await fetch(appUrl("admin/activity"));
    if (!resp.ok) return null;
    const data = await resp.json();
    renderCacheBadges(data.cached_models);
    renderActivityLogs(data.logs);
    return data;
  } catch (_) {
    return null;
  }
}

export async function refreshHealth() {
  try {
    const resp = await fetch(appUrl("health"));
    if (!resp.ok) throw new Error("unhealthy");
    const data = await resp.json();

    el.healthDot.className = data.busy ? "dot is-busy" : "dot is-ok";
    const queueNote =
      data.queued_requests > 0 ? tr("status.queue", { count: data.queued_requests }) : "";
    el.healthText.textContent =
      (data.busy ? getStageLabel(data.stage) : tr("status.ok")) + queueNote;

    const shortTts = data.loaded_tts_model
      ? data.loaded_tts_model.split("/").pop()
      : tr("status.idle");
    el.ttsModelPill.textContent = tr("status.ttsPrefix", { model: shortTts });
    el.whisperPill.textContent = tr("status.whisperPrefix", {
      state: data.whisper_loaded ? tr("status.loaded") : tr("status.idle"),
    });

    let idleText = tr("status.idle");
    if (data.unload_pending) {
      idleText =
        data.unload_in_seconds != null
          ? tr("status.unloadPendingSec", { sec: Math.ceil(data.unload_in_seconds) })
          : tr("status.unloadPending");
    } else if (data.idle_seconds != null) {
      idleText = `${Math.round(data.idle_seconds)}s / ${Math.round(data.idle_timeout_seconds)}s`;
    }
    el.idlePill.textContent = data.unload_pending
      ? idleText
      : tr("status.idlePrefix", { text: idleText });

    renderProgressPanel(data);
    if (typeof data.voices_revision === "number") {
      if (state.lastVoicesRevision !== null && data.voices_revision !== state.lastVoicesRevision) {
        await loadVoices();
      }
      state.lastVoicesRevision = data.voices_revision;
    }
    const hasActive = Boolean(data.busy) || Number(data.queued_requests || 0) > 0;
    if (hasActive || state.liveJobs.length > 0) {
      await loadLiveJobs();
    }
    if (data.busy || currentPollMs < 1500) {
      await refreshActivity();
    }
    scheduleNextPoll(hasActive ? 750 : 4000);
  } catch (_) {
    el.healthDot.className = "dot is-err";
    el.healthText.textContent = tr("status.disconnected");
    scheduleNextPoll(4000);
  }
}

/* ---------- Voice Profiles ---------- */

export function createLiveJobRow(job) {
  const row = document.createElement("div");
  row.dataset.jobId = job.job_id;

  const top = document.createElement("div");
  top.className = "live-job-row-top";

  const main = document.createElement("div");
  main.className = "live-job-main";

  const meta = document.createElement("div");
  meta.className = "live-job-meta";

  const statusBadge = document.createElement("span");
  const srcBadge = document.createElement("span");
  const voiceBadge = document.createElement("span");
  voiceBadge.className = "badge";
  const fmtBadge = document.createElement("span");
  fmtBadge.className = "mono-badge";
  meta.append(statusBadge, srcBadge, voiceBadge, fmtBadge);

  const textEl = document.createElement("div");
  textEl.className = "live-job-text";

  const detailEl = document.createElement("div");
  detailEl.className = "live-job-detail";

  main.append(meta, textEl, detailEl);

  const actions = document.createElement("div");
  actions.className = "live-job-actions";
  const btnCancel = document.createElement("button");
  btnCancel.type = "button";
  btnCancel.className = "btn btn-danger-outline btn-xs";
  btnCancel.addEventListener("click", () => cancelJobById(job.job_id));
  actions.appendChild(btnCancel);

  top.append(main, actions);

  const chunksWrap = document.createElement("div");
  chunksWrap.className = "live-job-chunks";
  chunksWrap.hidden = true;

  const chunksListEl = document.createElement("div");
  chunksListEl.className = "progress-chunks-list";
  chunksListEl.id = `live-job-chunks-${job.job_id}`;
  chunksListEl.hidden = true;

  const toggleBtn = document.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.className = "progress-chunks-toggle";
  toggleBtn.setAttribute("aria-expanded", "false");
  toggleBtn.setAttribute("aria-controls", chunksListEl.id);

  const toggleLeft = document.createElement("span");
  toggleLeft.className = "progress-chunks-toggle-left";

  const chevron = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  chevron.setAttribute("class", "progress-chunks-chevron");
  chevron.setAttribute("viewBox", "0 0 24 24");
  chevron.setAttribute("width", "14");
  chevron.setAttribute("height", "14");
  chevron.setAttribute("fill", "none");
  chevron.setAttribute("stroke", "currentColor");
  chevron.setAttribute("stroke-width", "2");
  chevron.setAttribute("stroke-linecap", "round");
  chevron.setAttribute("stroke-linejoin", "round");
  chevron.setAttribute("aria-hidden", "true");
  const poly = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  poly.setAttribute("points", "6 9 12 15 18 9");
  chevron.appendChild(poly);

  const titleSpan = document.createElement("span");
  titleSpan.className = "progress-chunks-title";
  toggleLeft.append(chevron, titleSpan);

  const countBadge = document.createElement("span");
  countBadge.className = "mono-badge";

  toggleBtn.append(toggleLeft, countBadge);
  toggleBtn.addEventListener("click", () => {
    const nextOpen = !Boolean(state.liveJobChunksOpen[job.job_id]);
    state.liveJobChunksOpen[job.job_id] = nextOpen;
    toggleBtn.setAttribute("aria-expanded", String(nextOpen));
    chunksListEl.hidden = !nextOpen;
  });

  chunksWrap.append(toggleBtn, chunksListEl);
  row.append(top, chunksWrap);

  row._refs = {
    statusBadge,
    srcBadge,
    voiceBadge,
    fmtBadge,
    textEl,
    detailEl,
    btnCancel,
    chunksWrap,
    toggleBtn,
    titleSpan,
    countBadge,
    chunksListEl,
  };
  return row;
}

export function patchLiveJobRow(row, job) {
  const refs = row._refs;
  row.className =
    job.status === "cancelling"
      ? "live-job-row is-cancelling"
      : job.status === "running"
        ? "live-job-row is-running"
        : "live-job-row is-queued";

  const statusCls =
    job.status === "cancelling"
      ? "live-job-status-cancelling"
      : job.status === "running"
        ? "live-job-status-running"
        : "live-job-status-queued";
  refs.statusBadge.className = `mono-badge ${statusCls}`;
  if (job.status === "cancelling") {
    refs.statusBadge.textContent = tr("liveJobs.cancelling");
  } else if (job.status === "running") {
    refs.statusBadge.textContent = tr("liveJobs.running");
  } else {
    refs.statusBadge.textContent = tr("liveJobs.queuedPos", { pos: job.queue_position || 1 });
  }

  const srcKey = ["studio", "api", "mcp"].includes(job.source) ? job.source : "studio";
  refs.srcBadge.className = `mono-badge source-badge-${srcKey}`;
  refs.srcBadge.textContent = getSourceLabel(srcKey);

  refs.voiceBadge.textContent = job.voice_label || job.voice || "-";

  if (job.response_format) {
    refs.fmtBadge.hidden = false;
    refs.fmtBadge.textContent = String(job.response_format).toUpperCase();
  } else {
    refs.fmtBadge.hidden = true;
  }

  refs.textEl.textContent = job.text_preview || tr("liveJobs.noPreview");

  if (job.status === "running" || job.status === "cancelling") {
    const detailParts = [];
    if (job.detail) detailParts.push(job.detail);
    if (job.progress != null) detailParts.push(`${Math.round(Number(job.progress))}%`);
    if (job.elapsed_seconds != null) detailParts.push(`${Number(job.elapsed_seconds).toFixed(1)}s`);
    refs.detailEl.hidden = detailParts.length === 0;
    refs.detailEl.textContent = detailParts.join(" · ");
  } else {
    refs.detailEl.hidden = true;
    refs.detailEl.textContent = "";
  }

  refs.btnCancel.disabled = job.status === "cancelling";
  refs.btnCancel.textContent =
    job.status === "cancelling" ? tr("result.cancelling") : tr("liveJobs.cancel");

  const hasChunks =
    (job.status === "running" || job.status === "cancelling") &&
    Array.isArray(job.chunks) &&
    job.chunks.length >= 2;
  if (!hasChunks) {
    refs.chunksWrap.hidden = true;
    refs.chunksListEl.hidden = true;
    refs.chunksListEl.textContent = "";
    delete refs.chunksListEl.dataset.jobId;
    return;
  }

  const isOpen = Boolean(state.liveJobChunksOpen[job.job_id]);
  const doneCount = job.chunks.filter((c) => c.status === "done").length;
  refs.chunksWrap.hidden = false;
  refs.titleSpan.textContent = tr("result.chunksTitle");
  refs.countBadge.textContent = tr("result.chunksCount", {
    done: doneCount,
    total: job.chunks.length,
  });
  refs.toggleBtn.setAttribute("aria-expanded", String(isOpen));
  refs.chunksListEl.hidden = !isOpen;
  renderChunkRowsInto(refs.chunksListEl, job.job_id, job.chunks);
}

export function renderLiveJobs(runningCount = 0, queuedCount = 0) {
  const jobs = Array.isArray(state.liveJobs) ? state.liveJobs : [];
  const totalActive = jobs.length;

  if (el.tabHistoryActiveBadge) {
    el.tabHistoryActiveBadge.hidden = totalActive <= 0;
    el.tabHistoryActiveBadge.textContent = String(totalActive);
  }

  if (!el.histLiveJobs || !el.histLiveJobsList) return;
  el.histLiveJobs.hidden = totalActive <= 0;
  if (el.histLiveJobsCounts) {
    el.histLiveJobsCounts.textContent = tr("liveJobs.counts", {
      running: runningCount,
      queued: queuedCount,
    });
  }

  const activeIds = new Set(jobs.map((j) => j.job_id));
  Object.keys(state.liveJobChunksOpen).forEach((jid) => {
    if (!activeIds.has(jid)) delete state.liveJobChunksOpen[jid];
  });

  const existingById = new Map();
  Array.from(el.histLiveJobsList.children).forEach((child) => {
    const jid = child.dataset?.jobId;
    if (jid && activeIds.has(jid)) {
      existingById.set(jid, child);
    } else {
      child.remove();
    }
  });

  jobs.forEach((job, idx) => {
    let row = existingById.get(job.job_id);
    if (!row) {
      row = createLiveJobRow(job);
    }
    patchLiveJobRow(row, job);
    const currentAtIdx = el.histLiveJobsList.children[idx];
    if (currentAtIdx !== row) {
      el.histLiveJobsList.insertBefore(row, currentAtIdx || null);
    }
  });
}

export async function loadLiveJobs() {
  try {
    const resp = await fetch(appUrl("admin/jobs"));
    if (!resp.ok) return;
    const data = await resp.json();
    const active = Array.isArray(data.active) ? data.active : [];
    const prevCount = state.lastActiveJobCount;
    state.liveJobs = active;
    state.lastActiveJobCount = active.length;
    renderLiveJobs(Number(data.running_count || 0), Number(data.queued_count || 0));

    if (state.isGenerating && state.activeJobId) {
      const ownJob = active.find((j) => j.job_id === state.activeJobId);
      if (ownJob && Array.isArray(ownJob.chunks) && ownJob.chunks.length >= 2) {
        state.activeJobChunks = ownJob.chunks;
        state.activeJobChunksJobId = ownJob.job_id;
        renderProgressChunks();
      }
    } else {
      const runningJob = active.find(
        (j) => j.status === "running" || j.status === "cancelling"
      );
      if (runningJob && Array.isArray(runningJob.chunks) && runningJob.chunks.length >= 2) {
        state.activeJobChunks = runningJob.chunks;
        state.activeJobChunksJobId = runningJob.job_id;
      } else {
        if (state.chunkPreviewAudio) stopChunkPreview();
        state.activeJobChunks = null;
        state.activeJobChunksJobId = null;
      }
      renderProgressChunks();
    }

    if (prevCount > 0 && active.length < prevCount) {
      loadHistory();
      if (state.activeTab === "history") {
        loadHistoryTab();
      }
    }
  } catch (_) {}
}

export async function cancelJobById(jobId) {
  if (!jobId) return;
  try {
    const resp = await apiFetch(`admin/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    });
    const updated = await resp.json();
    if (updated.status === "cancelling") {
      showToast(tr("liveJobs.cancelRequested"));
    } else if (updated.status === "cancelled") {
      showToast(tr("liveJobs.cancelled"));
    }
    await loadLiveJobs();
    await refreshHealth();
  } catch (err) {
    showToast(err.message, true);
  }
}
