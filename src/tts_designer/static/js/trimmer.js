/* tts-designer UI module: trimmer.js */

import { state } from "./state.js";
import { el } from "./dom.js";
import { tr } from "./core.js";

export async function decodeAudioPeaks(blob) {
  const buf = await blob.arrayBuffer();
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const actx = new AudioCtx();
  const decoded = await actx.decodeAudioData(buf);
  await actx.close();
  const ch = decoded.getChannelData(0);
  const bars = 120;
  const step = Math.max(1, Math.floor(ch.length / bars));
  const peaks = [];
  let maxPeak = 0.01;
  for (let i = 0; i < bars; i++) {
    let pk = 0;
    const base = i * step;
    for (let j = 0; j < step && base + j < ch.length; j++) {
      const v = Math.abs(ch[base + j]);
      if (v > pk) pk = v;
    }
    if (pk > maxPeak) maxPeak = pk;
    peaks.push(pk);
  }
  return {
    peaks: peaks.map((p) => p / maxPeak),
    duration: decoded.duration,
  };
}

export function renderWaveformCanvas(
  canvas,
  { peaks, duration, start, end, currentTime, isPlaying, activeHandle = null }
) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const cs = getComputedStyle(canvas);
  const accent = cs.getPropertyValue("--accent").trim() || "#2563eb";
  const accentHover = cs.getPropertyValue("--accent-hover").trim() || "#1d4ed8";
  const muted = cs.getPropertyValue("--fg-subtle").trim() || "#94a3b8";
  const isDark = document.documentElement.dataset.theme === "dark";
  const outsideShade = isDark ? "rgba(0, 0, 0, 0.32)" : "rgba(15, 23, 42, 0.10)";
  const selShade = isDark ? "rgba(96, 165, 250, 0.22)" : "rgba(37, 99, 235, 0.16)";
  const danger = cs.getPropertyValue("--danger").trim() || "#dc2626";
  const onPrimary = cs.getPropertyValue("--on-primary").trim() || "#ffffff";

  const dur = duration || 0;
  let x1 = 0;
  let x2 = 0;
  if (dur > 0) {
    x1 = Math.max(0, Math.min(w, (start / dur) * w));
    x2 = Math.max(x1, Math.min(w, (end / dur) * w));
    ctx.fillStyle = outsideShade;
    if (x1 > 0) ctx.fillRect(0, 0, x1, h);
    if (x2 < w) ctx.fillRect(x2, 0, w - x2, h);

    ctx.fillStyle = selShade;
    ctx.fillRect(x1, 0, x2 - x1, h);
    ctx.fillStyle = accent;
    ctx.fillRect(x1, 0, Math.max(0, x2 - x1), 2);
    ctx.fillRect(x1, h - 2, Math.max(0, x2 - x1), 2);
  }

  if (peaks && peaks.length > 0) {
    const barW = w / peaks.length;
    for (let i = 0; i < peaks.length; i++) {
      const barH = Math.max(3, peaks[i] * (h - 14));
      const x = i * barW;
      const t = dur > 0 ? ((i + 0.5) / peaks.length) * dur : 0;
      const inSel = dur > 0 && t >= start && t <= end;
      ctx.fillStyle = inSel ? accent : muted;
      ctx.fillRect(x + 0.5, (h - barH) / 2, Math.max(1.5, barW - 1.5), barH);
    }
  } else {
    ctx.fillStyle = muted;
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(tr("trim.loading"), w / 2, h / 2 + 4);
  }

  if (dur > 0 && (isPlaying || currentTime > 0)) {
    const cx = Math.max(0, Math.min(w, (currentTime / dur) * w));
    ctx.fillStyle = danger;
    ctx.fillRect(cx - 1, 0, 2, h);
  }

  if (dur > 0) {
    const drawHandle = (hx, isActive) => {
      ctx.fillStyle = isActive ? accentHover : accent;
      ctx.fillRect(Math.max(0, Math.min(w - 2.5, hx - 1.25)), 0, 2.5, h);

      const gw = 12;
      const gh = 30;
      const gx = Math.max(0, Math.min(w - gw, hx - gw / 2));
      const gy = (h - gh) / 2;

      ctx.save();
      ctx.beginPath();
      ctx.roundRect(gx, gy, gw, gh, 4);
      ctx.fillStyle = isActive ? accentHover : accent;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = onPrimary;
      ctx.stroke();

      ctx.fillStyle = onPrimary;
      ctx.fillRect(gx + 3.5, gy + 8, 1.5, gh - 16);
      ctx.fillRect(gx + 7, gy + 8, 1.5, gh - 16);
      ctx.restore();
    };
    drawHandle(x1, activeHandle === "start");
    drawHandle(x2, activeHandle === "end");
  }
}

export function bindWaveformHandles({
  canvas,
  audioEl,
  startInput,
  endInput,
  getDuration,
  onRangeChange,
  onRedraw,
  getActiveHandle,
  setActiveHandle,
}) {
  const HANDLE_HIT_PX = 14;
  const TOUCH_HIT_PX = 22;
  const DRAG_THRESHOLD_PX = 4;

  let dragMode = null;
  let downX = 0;
  let moved = false;
  let origStart = 0;
  let origEnd = 0;
  let dragAnchorT = 0;

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  const timeFromEvent = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const dur = getDuration() || 0;
    if (!dur || rect.width <= 0) return 0;
    const ratio = clamp((ev.clientX - rect.left) / rect.width, 0, 1);
    return ratio * dur;
  };

  const hitTest = (clientX, pointerType = "mouse") => {
    const rect = canvas.getBoundingClientRect();
    const dur = getDuration() || 0;
    if (!dur || rect.width <= 0) return "seek";
    const hitPx = pointerType === "touch" ? TOUCH_HIT_PX : HANDLE_HIT_PX;
    const px = clientX - rect.left;
    const start = Number(startInput.value) || 0;
    const end = Number(endInput.value) || 0;
    const x1Px = (start / dur) * rect.width;
    const x2Px = (end / dur) * rect.width;
    const d1 = Math.abs(px - x1Px);
    const d2 = Math.abs(px - x2Px);
    if (d1 <= hitPx || d2 <= hitPx) {
      return d1 <= d2 ? "start" : "end";
    }
    if (px > x1Px && px < x2Px) return "move";
    return "seek";
  };

  const updateHover = (clientX, pointerType = "mouse") => {
    const hit = hitTest(clientX, pointerType);
    const nextHandle = hit === "start" || hit === "end" ? hit : null;
    canvas.style.cursor =
      hit === "start" || hit === "end" ? "ew-resize" : hit === "move" ? "grab" : "pointer";
    if (getActiveHandle() !== nextHandle) {
      setActiveHandle(nextHandle);
      onRedraw();
    }
    return hit;
  };

  canvas.addEventListener("pointerleave", () => {
    if (dragMode) return;
    if (getActiveHandle() !== null) {
      setActiveHandle(null);
      onRedraw();
    }
  });

  canvas.addEventListener("pointerdown", (ev) => {
    const dur = getDuration() || 0;
    if (!dur) return;
    dragMode = hitTest(ev.clientX, ev.pointerType);
    downX = ev.clientX;
    moved = false;
    origStart = clamp(Number(startInput.value) || 0, 0, dur);
    origEnd = clamp(Number(endInput.value) || 0, origStart, dur);
    dragAnchorT = timeFromEvent(ev);
    canvas.setPointerCapture(ev.pointerId);

    if (dragMode === "start" || dragMode === "end") {
      setActiveHandle(dragMode);
      canvas.style.cursor = "ew-resize";
      onRedraw();
    } else if (dragMode === "move") {
      canvas.style.cursor = "grabbing";
    } else {
      audioEl.currentTime = dragAnchorT;
      onRedraw();
    }
  });

  canvas.addEventListener("pointermove", (ev) => {
    const dur = getDuration() || 0;
    if (!dur) return;
    if (!dragMode) {
      updateHover(ev.clientX, ev.pointerType);
      return;
    }

    if (Math.abs(ev.clientX - downX) > DRAG_THRESHOLD_PX) {
      moved = true;
    }

    const t = timeFromEvent(ev);
    const minSpan = Math.min(0.5, dur);

    if (dragMode === "start") {
      const curEnd = clamp(Number(endInput.value) || dur, minSpan, dur);
      const nextStart = clamp(t, 0, curEnd - minSpan);
      startInput.value = nextStart.toFixed(1);
      onRangeChange();
    } else if (dragMode === "end") {
      const curStart = clamp(Number(startInput.value) || 0, 0, dur - minSpan);
      const nextEnd = clamp(t, curStart + minSpan, dur);
      endInput.value = nextEnd.toFixed(1);
      onRangeChange();
    } else if (dragMode === "move") {
      if (!moved) return;
      const span = origEnd - origStart;
      const nextStart = clamp(origStart + (t - dragAnchorT), 0, Math.max(0, dur - span));
      startInput.value = nextStart.toFixed(1);
      endInput.value = (nextStart + span).toFixed(1);
      onRangeChange();
    } else {
      audioEl.currentTime = t;
      onRedraw();
    }
  });

  const endDrag = (ev) => {
    if (!dragMode) return;
    const finishedMode = dragMode;
    dragMode = null;
    if (finishedMode === "move" && !moved) {
      audioEl.currentTime = timeFromEvent(ev);
    }
    updateHover(ev.clientX);
    onRedraw();
  };

  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("lostpointercapture", endDrag);
}

export function drawTrimWaveform() {
  renderWaveformCanvas(el.vfTrimWaveform, {
    peaks: state.trimPeaks,
    duration: state.trimDuration,
    start: Number(el.vfTrimStart.value) || 0,
    end: Number(el.vfTrimEnd.value) || 0,
    currentTime: el.vfRefPreview.currentTime,
    isPlaying: !el.vfRefPreview.paused,
    activeHandle: state.trimActiveHandle,
  });
}

export function updateTrimRangeBadge() {
  const s = Math.max(0, Number(el.vfTrimStart.value) || 0);
  const e = Math.max(0, Number(el.vfTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.vfTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.vfTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawTrimWaveform();
}

export async function loadTrimAudioBlob(blob) {
  state.trimAudioBlob = blob;
  state.trimPeaks = null;
  state.trimDuration = 0;

  if (!state.pendingRefPreviewUrl) {
    state.pendingRefPreviewUrl = URL.createObjectURL(blob);
    el.vfRefPreview.src = state.pendingRefPreviewUrl;
    el.vfRefPreview.hidden = false;
  }

  try {
    const { peaks, duration } = await decodeAudioPeaks(blob);
    state.trimPeaks = peaks;
    state.trimDuration = duration;
    el.vfTrimStart.value = "0.0";
    el.vfTrimEnd.value = Math.min(duration, 12.0).toFixed(1);
    updateTrimRangeBadge();
  } catch (_) {
    drawTrimWaveform();
  }
}

export async function toggleInlineTrimmer(forceState = null) {
  const next = forceState !== null ? Boolean(forceState) : !state.trimEnabled;
  state.trimEnabled = next;
  el.vfTrimSection.hidden = !next;
  el.btnToggleTrim.setAttribute("aria-pressed", String(next));
  if (!next) return;

  if (state.trimAudioBlob && !state.trimPeaks) {
    await loadTrimAudioBlob(state.trimAudioBlob);
  } else {
    drawTrimWaveform();
  }
}

export function setupInlineTrimmer() {
  el.btnToggleTrim.addEventListener("click", () => toggleInlineTrimmer());

  el.vfRefPreview.addEventListener("timeupdate", () => {
    if (state.trimPreviewStopAt != null && el.vfRefPreview.currentTime >= state.trimPreviewStopAt) {
      el.vfRefPreview.pause();
      state.trimPreviewStopAt = null;
    }
    if (state.trimEnabled) drawTrimWaveform();
  });

  el.vfRefPreview.addEventListener("seeked", () => {
    if (state.trimEnabled) drawTrimWaveform();
  });

  el.vfTrimStart.addEventListener("input", updateTrimRangeBadge);
  el.vfTrimEnd.addEventListener("input", updateTrimRangeBadge);

  el.btnTrimMarkStart.addEventListener("click", () => {
    el.vfTrimStart.value = el.vfRefPreview.currentTime.toFixed(1);
    updateTrimRangeBadge();
  });
  el.btnTrimMarkEnd.addEventListener("click", () => {
    el.vfTrimEnd.value = el.vfRefPreview.currentTime.toFixed(1);
    updateTrimRangeBadge();
  });

  el.btnTrimPreview.addEventListener("click", () => {
    const s = Math.max(0, Number(el.vfTrimStart.value) || 0);
    const e = Math.max(s + 0.5, Number(el.vfTrimEnd.value) || s + 0.5);
    state.trimPreviewStopAt = e;
    el.vfRefPreview.currentTime = s;
    el.vfRefPreview.play().catch(() => {});
  });

  bindWaveformHandles({
    canvas: el.vfTrimWaveform,
    audioEl: el.vfRefPreview,
    startInput: el.vfTrimStart,
    endInput: el.vfTrimEnd,
    getDuration: () => state.trimDuration,
    onRangeChange: updateTrimRangeBadge,
    onRedraw: drawTrimWaveform,
    getActiveHandle: () => state.trimActiveHandle,
    setActiveHandle: (h) => {
      state.trimActiveHandle = h;
    },
  });
}

/* ---------- Dedicated Duplicate Voice Modal (#duplicate-dialog) ---------- */

export function drawDupWaveform() {
  renderWaveformCanvas(el.dupTrimWaveform, {
    peaks: state.dupPeaks,
    duration: state.dupDuration,
    start: Number(el.dupTrimStart.value) || 0,
    end: Number(el.dupTrimEnd.value) || 0,
    currentTime: el.dupRefPreview.currentTime,
    isPlaying: !el.dupRefPreview.paused,
    activeHandle: state.dupActiveHandle,
  });
}

export function updateDupRangeBadge() {
  const s = Math.max(0, Number(el.dupTrimStart.value) || 0);
  const e = Math.max(0, Number(el.dupTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.dupTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.dupTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawDupWaveform();
}

export function drawScWaveform() {
  renderWaveformCanvas(el.scTrimWaveform, {
    peaks: state.scPeaks,
    duration: state.scDuration,
    start: Number(el.scTrimStart.value) || 0,
    end: Number(el.scTrimEnd.value) || 0,
    currentTime: el.scRefPreview.currentTime,
    isPlaying: !el.scRefPreview.paused,
    activeHandle: state.scActiveHandle,
  });
}

export function updateScRangeBadge() {
  const s = Math.max(0, Number(el.scTrimStart.value) || 0);
  const e = Math.max(0, Number(el.scTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.scTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.scTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawScWaveform();
}
