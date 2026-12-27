/* tts-designer UI module: settings.js */

import { CHUNKING_DEFAULTS, CLONE_STABILITY_DEFAULTS, CLONE_STABILITY_PRESETS, LUFS_STANDARD_BANDS, PAUSE_PRESETS, POSTPROCESS_DEFAULTS, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, formatBytes, getBasePath, showToast, tr } from "./core.js";
import { refreshActivity, refreshHealth } from "./jobs.js";
import { loadVoices, stopReferenceAudio } from "./voices.js";
import { clearGenerationResult, loadPresets, renderPresetChips, syncPlaygroundClonePresetHint, syncPlaygroundLufsHint, syncPlaygroundPausePresetHint } from "./studio.js";
import { loadHistory } from "./history.js";

export function renderApiVoiceSelect() {
  const prev = el.apiVoiceSelect.value;
  el.apiVoiceSelect.textContent = "";
  const activeVoices = state.voices.filter((v) => !v.deprecated);
  for (const v of activeVoices) {
    const opt = document.createElement("option");
    opt.value = v.name;
    opt.textContent = v.display_name ? `${v.display_name} (${v.name})` : v.name;
    el.apiVoiceSelect.appendChild(opt);
  }

  if (prev && activeVoices.some((v) => v.name === prev)) {
    el.apiVoiceSelect.value = prev;
  } else if (activeVoices.length > 0) {
    el.apiVoiceSelect.value = activeVoices[0].name;
  }
}

export function getApiBaseUrl() {
  if (el.apiBaseMode.value === "docker") {
    const port = location.port || "8880";
    return `http://host.docker.internal:${port}`;
  }
  return `${location.origin}${getBasePath()}`;
}

export function buildCatalogQueryString({ includeForceReload = false } = {}) {
  const params = new URLSearchParams();
  const limit = Math.min(200, Math.max(1, Number(el.apiCatLimit?.value || 5) || 5));
  const offset = Math.max(0, Number(el.apiCatOffset?.value || 0) || 0);
  const sort = el.apiCatSort?.value || "newest";
  params.set("limit", String(limit));
  params.set("offset", String(offset));
  if (sort) params.set("sort", sort);

  const lang = el.apiCatLang?.value || "";
  const gender = el.apiCatGender?.value || "";
  const fav = el.apiCatFav?.value || "";
  const pub = el.apiCatPublished?.value || "";
  const ready = el.apiCatReady?.value || "";
  const q = el.apiCatQ?.value.trim() || "";
  if (lang) params.set("language", lang);
  if (gender) params.set("gender", gender);
  if (fav) params.set("favorite", fav);
  if (pub) params.set("published", pub);
  if (ready) params.set("ready", ready);
  if (q) params.set("q", q);
  if (includeForceReload) params.set("force_reload", "true");
  return `?${params.toString()}`;
}

export function updateCatalogCurlSnippet() {
  if (!el.apiSnippetCatalog) return;
  const baseUrl = getApiBaseUrl();
  const qs = buildCatalogQueryString();
  el.apiSnippetCatalog.textContent = `curl -sS "${baseUrl}/v1/voices${qs}"`;
}

export async function loadCatalogPreview({ forceReload = false } = {}) {
  if (!el.apiCatalogJson) return;
  if (el.apiSnippetLifecycle) {
    const baseUrl = getApiBaseUrl();
    el.apiSnippetLifecycle.textContent = `${tr("api.lifecycleStatusComment")}
curl -sS "${baseUrl}/v1/status"

${tr("api.lifecycleUnloadComment")}
curl -sS -X POST "${baseUrl}/v1/unload" \\
  -H "Content-Type: application/json" \\
  -d '{"mode": "if_idle", "grace_seconds": 5}'`;
  }

  updateCatalogCurlSnippet();
  const qs = buildCatalogQueryString({ includeForceReload: forceReload });
  try {
    const resp = await apiFetch(`v1/voices${qs}`);
    const data = await resp.json();
    el.apiCatalogJson.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    showToast(tr("api.catalogFailed", { msg: err.message }), true);
  }
}

export function renderApiSnippets() {
  const baseUrl = getApiBaseUrl();
  const voice = el.apiVoiceSelect.value || "vivian";
  const text = (el.apiSampleText.value || tr("api.defaultSampleText")).replace(/"/g, '\\"');

  el.apiSnippetCurl.textContent = `curl -sS -X POST "${baseUrl}/v1/audio/speech" \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-tts",
    "voice": "${voice}",
    "input": "${text}",
    "response_format": "mp3"
  }' \\
  --output speech.mp3`;

  el.apiSnippetTimings.textContent = `curl -sS -X POST "${baseUrl}/v1/audio/speech-with-timings" \\
  -H "Content-Type: application/json" \\
  -d '{
    "model": "qwen3-tts",
    "voice": "${voice}",
    "input": "${text}",
    "response_format": "mp3"
  }'`;

  el.apiSnippetPython.textContent = `import httpx

resp = httpx.post(
    "${baseUrl}/v1/audio/speech",
    json={"model": "qwen3-tts", "voice": "${voice}", "input": "${text}", "response_format": "mp3"},
    timeout=120.0,
)
resp.raise_for_status()
open("speech.mp3", "wb").write(resp.content)`;

  if (el.apiSnippetLifecycle) {
    el.apiSnippetLifecycle.textContent = `${tr("api.lifecycleStatusComment")}
curl -sS "${baseUrl}/v1/status"

${tr("api.lifecycleUnloadComment")}
curl -sS -X POST "${baseUrl}/v1/unload" \\
  -H "Content-Type: application/json" \\
  -d '{"mode": "if_idle", "grace_seconds": 5}'`;
  }

  if (el.apiSnippetMcp) {
    el.apiSnippetMcp.textContent = JSON.stringify(
      {
        mcpServers: {
          "tts-designer": {
            url: `${baseUrl}/mcp`,
          },
        },
      },
      null,
      2
    );
  }
  if (el.apiMcpStatusBadge) {
    const enabled = Boolean(state.runtimeSettings?.mcp_enabled);
    el.apiMcpStatusBadge.textContent = enabled
      ? tr("api.mcpEnabledBadge")
      : tr("api.mcpDisabledBadge");
    el.apiMcpStatusBadge.className = enabled ? "mono-badge badge-ok" : "mono-badge";
  }

  updateCatalogCurlSnippet();
}

/* ---------- Settings Tab ---------- */

export function populateModelSelect(selectEl, options, currentValue) {
  selectEl.textContent = "";
  const seen = new Set();
  for (const item of options || []) {
    const opt = document.createElement("option");
    opt.value = item.id;
    opt.textContent = item.label;
    selectEl.appendChild(opt);
    seen.add(item.id);
  }
  if (currentValue && !seen.has(currentValue)) {
    const customOpt = document.createElement("option");
    customOpt.value = currentValue;
    customOpt.textContent = tr("settings.currentOpt", { val: currentValue });
    selectEl.appendChild(customOpt);
  }
  if (currentValue) selectEl.value = currentValue;
}

export function renderStorageInfo(storage) {
  if (!storage || !el.setDataRoot) return;
  el.storageRootModeBadge.textContent = storage.is_custom_data_root
    ? tr("storage.modeCustom")
    : tr("storage.modeDefault");
  el.storageRootModeBadge.className = storage.is_custom_data_root
    ? "mono-badge badge-ok"
    : "mono-badge";
  el.storageTotalBadge.textContent = `voices ${formatBytes(storage.voices_bytes)} · history ${formatBytes(storage.history_bytes)}`;
  el.setDataRoot.value = storage.data_root || "";
  el.btnResetDataRoot.hidden = !storage.is_custom_data_root;

  if (el.setModelCacheDir) {
    el.setModelCacheDir.value = storage.model_cache_dir || "";
    const isCustomCache = Boolean(storage.is_custom_model_cache);
    el.modelCacheModeBadge.textContent = isCustomCache
      ? tr("storage.modeCustom")
      : tr("cache.osDefault");
    el.modelCacheModeBadge.className = isCustomCache ? "mono-badge badge-ok" : "mono-badge";
    el.btnResetModelCache.hidden = !isCustomCache;
    el.modelCacheResolvedPath.textContent = storage.hf_cache_dir
      ? tr("cache.resolvedPath", { path: storage.hf_cache_dir })
      : "";
  }
}

export function applyRuntimeSettingsData(data, { syncPlaygroundLang = false } = {}) {
  state.runtimeSettings = data;
  if (data.default_language) {
    state.defaultLanguage = data.default_language;
  }

  const env = data.environment || {};
  el.envDeviceBadge.textContent = env.device_label || `${env.os || "?"} (${env.arch || "?"})`;

  if (el.setDefaultLanguage && data.default_language) {
    el.setDefaultLanguage.value = data.default_language;
  }
  if (syncPlaygroundLang && state.playgroundMode === "design" && data.default_language) {
    el.ttsLanguage.value = data.default_language;
    renderPresetChips();
  }

  el.setIdleTimeout.value = String(data.idle_timeout_seconds ?? 300);
  el.setHistoryMax.value = String(data.history_max_items ?? 100);

  const presets = data.model_presets || {};
  populateModelSelect(el.setCustomModel, presets.tts_custom_voice_model, data.tts_custom_voice_model);
  populateModelSelect(el.setBaseModel, presets.tts_base_model, data.tts_base_model);
  populateModelSelect(el.setDesignModel, presets.tts_voice_design_model, data.tts_voice_design_model);
  populateModelSelect(el.setWhisperModel, presets.whisper_model, data.whisper_model);
  if (el.setRecordExternalHistory) {
    el.setRecordExternalHistory.checked = data.record_external_history !== false;
  }
  if (el.setMcpEnabled) el.setMcpEnabled.checked = Boolean(data.mcp_enabled);
  renderApiSnippets();
  if (el.setNormalizeText) el.setNormalizeText.checked = Boolean(data.normalize_text);
  if (el.setCloneTemperature) el.setCloneTemperature.value = String(data.temperature ?? 0.9);
  if (el.setCloneTopP) el.setCloneTopP.value = String(data.top_p ?? 1.0);
  if (el.setCloneRepPenalty) el.setCloneRepPenalty.value = String(data.repetition_penalty ?? 1.05);
  syncClonePresetSelect();
  syncPlaygroundClonePresetHint();
  syncPlaygroundPausePresetHint();
  syncPlaygroundLufsHint();
  if (el.setTrimSilence) el.setTrimSilence.checked = Boolean(data.trim_silence);
  if (el.setNormalizeLoudness) el.setNormalizeLoudness.checked = Boolean(data.normalize_loudness);
  if (el.setTargetLufs) el.setTargetLufs.value = String(data.target_lufs ?? -16);
  syncLufsPresetSelect();
  if (el.setAutoChunk) el.setAutoChunk.checked = data.auto_chunk !== false;
  if (el.setDynamicBatch) el.setDynamicBatch.checked = data.dynamic_batch !== false;
  if (el.setChunkMaxWords) el.setChunkMaxWords.value = String(data.chunk_max_words ?? 25);
  if (el.setChunkBatchSize) el.setChunkBatchSize.value = String(data.chunk_batch_size ?? 4);
  if (el.setChunkMaxBatchSize) {
    el.setChunkMaxBatchSize.value = data.chunk_max_batch_size != null ? String(data.chunk_max_batch_size) : "";
  }
  if (el.setCrossfadeMs) el.setCrossfadeMs.value = String(data.crossfade_ms ?? 50);
  if (el.setSentencePauseMs) el.setSentencePauseMs.value = String(data.sentence_pause_ms ?? 1000);
  if (el.setParagraphPauseMs) el.setParagraphPauseMs.value = String(data.paragraph_pause_ms ?? 2000);
  syncPausePresetSelect();
  syncChunkingInputsState();
  syncLoudnessInputsState();
  renderStorageInfo(data.storage);
}

export async function loadRuntimeSettings({ syncPlaygroundLang = false, prefetched = null } = {}) {
  try {
    const resp = await (prefetched || apiFetch("admin/settings"));
    const data = await resp.json();
    applyRuntimeSettingsData(data, { syncPlaygroundLang });
  } catch (err) {
    showToast(tr("settings.loadFailed", { msg: err.message }), true);
  }
}

export async function switchDataRoot(targetPath) {
  el.btnSwitchDataRoot.disabled = true;
  el.btnResetDataRoot.disabled = true;
  try {
    const resp = await apiFetch("admin/storage/switch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        data_root: targetPath || "",
      }),
    });
    const data = await resp.json();

    stopReferenceAudio();
    clearGenerationResult();
    state.page = 1;

    applyRuntimeSettingsData(data, { syncPlaygroundLang: true });
    await Promise.all([
      loadVoices(),
      loadPresets(),
      loadHistory(),
      refreshHealth(),
      refreshActivity(),
    ]);
    showToast(tr("storage.switched"));
  } catch (err) {
    showToast(tr("storage.switchFailed", { msg: err.message }), true);
  } finally {
    el.btnSwitchDataRoot.disabled = false;
    el.btnResetDataRoot.disabled = false;
  }
}

export function syncClonePresetSelect() {
  if (!el.setClonePreset) return;
  const cur = {
    temperature: Number(el.setCloneTemperature?.value),
    top_p: Number(el.setCloneTopP?.value),
    repetition_penalty: Number(el.setCloneRepPenalty?.value),
  };
  const matched = Object.entries(CLONE_STABILITY_PRESETS).find(([, preset]) => (
    Math.abs(cur.temperature - preset.temperature) < 1e-6 &&
    Math.abs(cur.top_p - preset.top_p) < 1e-6 &&
    Math.abs(cur.repetition_penalty - preset.repetition_penalty) < 1e-6
  ));
  el.setClonePreset.value = matched ? matched[0] : "custom";
}

export function applyCloneStabilityPreset(key) {
  const preset = CLONE_STABILITY_PRESETS[key];
  if (!preset) return;
  if (el.setCloneTemperature) el.setCloneTemperature.value = String(preset.temperature);
  if (el.setCloneTopP) el.setCloneTopP.value = String(preset.top_p);
  if (el.setCloneRepPenalty) el.setCloneRepPenalty.value = String(preset.repetition_penalty);
  syncClonePresetSelect();
  showToast(tr("settings.clonePresetApplied"));
}

export function handleResetCloneStability() {
  if (!el.btnResetCloneStability) return;
  if (el.setNormalizeText) el.setNormalizeText.checked = CLONE_STABILITY_DEFAULTS.normalize_text;
  if (el.setCloneTemperature) el.setCloneTemperature.value = String(CLONE_STABILITY_DEFAULTS.temperature);
  if (el.setCloneTopP) el.setCloneTopP.value = String(CLONE_STABILITY_DEFAULTS.top_p);
  if (el.setCloneRepPenalty) el.setCloneRepPenalty.value = String(CLONE_STABILITY_DEFAULTS.repetition_penalty);
  syncClonePresetSelect();
  showToast(tr("settings.resetCloneStabilityDone"));
}

export function syncLufsPresetSelect() {
  if (!el.setLufsPreset || !el.setTargetLufs) return;
  const val = Number(el.setTargetLufs.value);
  const matched = LUFS_STANDARD_BANDS.find((band) => Math.abs(val - band) < 1e-6);
  el.setLufsPreset.value = matched !== undefined ? String(matched) : "custom";
}

export function handleResetPostprocess() {
  if (!el.btnResetPostprocess) return;
  if (el.setTrimSilence) el.setTrimSilence.checked = POSTPROCESS_DEFAULTS.trim_silence;
  if (el.setNormalizeLoudness) el.setNormalizeLoudness.checked = POSTPROCESS_DEFAULTS.normalize_loudness;
  if (el.setTargetLufs) el.setTargetLufs.value = String(POSTPROCESS_DEFAULTS.target_lufs);
  syncLufsPresetSelect();
  syncLoudnessInputsState();
  showToast(tr("settings.resetPostprocessDone"));
}

export function syncPausePresetSelect() {
  if (!el.setPausePreset || !el.setSentencePauseMs || !el.setParagraphPauseMs) return;
  const sent = Number(el.setSentencePauseMs.value);
  const para = Number(el.setParagraphPauseMs.value);
  const matched = Object.entries(PAUSE_PRESETS).find(([, preset]) => (
    Math.abs(sent - preset.sentence_pause_ms) < 1e-6 &&
    Math.abs(para - preset.paragraph_pause_ms) < 1e-6
  ));
  el.setPausePreset.value = matched ? matched[0] : "custom";
}

export function applyPausePreset(key) {
  const preset = PAUSE_PRESETS[key];
  if (!preset) return;
  if (el.setSentencePauseMs) el.setSentencePauseMs.value = String(preset.sentence_pause_ms);
  if (el.setParagraphPauseMs) el.setParagraphPauseMs.value = String(preset.paragraph_pause_ms);
  syncPausePresetSelect();
}

export function syncLoudnessInputsState() {
  const settingsOff = Boolean(el.setNormalizeLoudness && !el.setNormalizeLoudness.checked);
  if (el.setLufsPreset) el.setLufsPreset.disabled = settingsOff;
  if (el.setTargetLufs) el.setTargetLufs.disabled = settingsOff;
  el.setLufsGroupBox?.classList.toggle("is-disabled-group", settingsOff);

  const globalOff = !Boolean(state.runtimeSettings?.normalize_loudness);
  if (el.ttsTargetLufs) el.ttsTargetLufs.disabled = globalOff;
  el.pgTargetLufsField?.classList.toggle("is-disabled-field", globalOff);
  if (el.vfTargetLufs) el.vfTargetLufs.disabled = globalOff;
  el.vfTargetLufsField?.classList.toggle("is-disabled-field", globalOff);
}

export function syncChunkingInputsState() {
  const autoOff = Boolean(el.setAutoChunk && !el.setAutoChunk.checked);
  const dynOn = Boolean(!el.setDynamicBatch || el.setDynamicBatch.checked);
  if (el.setDynamicBatch) el.setDynamicBatch.disabled = autoOff;
  if (el.setChunkMaxWords) el.setChunkMaxWords.disabled = autoOff;
  if (el.setChunkBatchSize) el.setChunkBatchSize.disabled = autoOff;
  if (el.setChunkMaxBatchSize) {
    el.setChunkMaxBatchSize.disabled = autoOff || !dynOn;
    const recMax = state.runtimeSettings?.recommended_max_batch_size ?? 8;
    el.setChunkMaxBatchSize.placeholder = tr("settings.chunkMaxBatchSizeAuto", { n: recMax });
  }
  el.setBatchGroupBox?.classList.toggle("is-disabled-group", autoOff);
  if (el.setChunkBatchSizeLabel) {
    el.setChunkBatchSizeLabel.textContent = dynOn
      ? tr("settings.chunkBatchSizeBase")
      : tr("settings.chunkBatchSizeFixed");
  }
  if (el.setCrossfadeMs) el.setCrossfadeMs.disabled = autoOff;
  if (el.setPausePreset) el.setPausePreset.disabled = autoOff;
  if (el.setSentencePauseMs) el.setSentencePauseMs.disabled = autoOff;
  if (el.setParagraphPauseMs) el.setParagraphPauseMs.disabled = autoOff;
}

export function handleResetChunking() {
  if (!el.btnResetChunking) return;
  if (el.setAutoChunk) el.setAutoChunk.checked = CHUNKING_DEFAULTS.auto_chunk;
  if (el.setDynamicBatch) el.setDynamicBatch.checked = CHUNKING_DEFAULTS.dynamic_batch;
  if (el.setChunkMaxWords) el.setChunkMaxWords.value = String(CHUNKING_DEFAULTS.chunk_max_words);
  if (el.setChunkBatchSize) el.setChunkBatchSize.value = String(CHUNKING_DEFAULTS.chunk_batch_size);
  if (el.setChunkMaxBatchSize) el.setChunkMaxBatchSize.value = "";
  if (el.setCrossfadeMs) el.setCrossfadeMs.value = String(CHUNKING_DEFAULTS.crossfade_ms);
  if (el.setSentencePauseMs) el.setSentencePauseMs.value = String(CHUNKING_DEFAULTS.sentence_pause_ms);
  if (el.setParagraphPauseMs) el.setParagraphPauseMs.value = String(CHUNKING_DEFAULTS.paragraph_pause_ms);
  syncPausePresetSelect();
  syncChunkingInputsState();
  showToast(tr("settings.resetChunkingDone"));
}

export async function handleSaveRuntimeSettings(e) {
  e.preventDefault();
  el.btnSaveSettings.disabled = true;
  try {
    const payload = {
      default_language: el.setDefaultLanguage ? el.setDefaultLanguage.value : undefined,
      tts_custom_voice_model: el.setCustomModel.value,
      tts_base_model: el.setBaseModel.value,
      tts_voice_design_model: el.setDesignModel.value,
      whisper_model: el.setWhisperModel.value,
      record_external_history: el.setRecordExternalHistory
        ? Boolean(el.setRecordExternalHistory.checked)
        : undefined,
      mcp_enabled: el.setMcpEnabled ? Boolean(el.setMcpEnabled.checked) : undefined,
      idle_timeout_seconds: Number(el.setIdleTimeout.value),
      history_max_items: Number(el.setHistoryMax.value),
    };
    const resp = await apiFetch("admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    applyRuntimeSettingsData(data, { syncPlaygroundLang: true });
    showToast(tr("settings.saved"));
    await refreshHealth();
    await refreshActivity();
    await loadHistory();
  } catch (err) {
    showToast(tr("settings.saveFailed", { msg: err.message }), true);
  } finally {
    el.btnSaveSettings.disabled = false;
  }
}

export async function handleSaveSynthSettings(e) {
  e.preventDefault();
  if (el.btnSaveSynthSettings) el.btnSaveSynthSettings.disabled = true;
  try {
    const payload = {
      normalize_text: el.setNormalizeText ? Boolean(el.setNormalizeText.checked) : undefined,
      temperature: el.setCloneTemperature ? Number(el.setCloneTemperature.value) : undefined,
      top_p: el.setCloneTopP ? Number(el.setCloneTopP.value) : undefined,
      repetition_penalty: el.setCloneRepPenalty ? Number(el.setCloneRepPenalty.value) : undefined,
      trim_silence: el.setTrimSilence ? Boolean(el.setTrimSilence.checked) : undefined,
      normalize_loudness: el.setNormalizeLoudness ? Boolean(el.setNormalizeLoudness.checked) : undefined,
      target_lufs: el.setTargetLufs ? Number(el.setTargetLufs.value) : undefined,
      auto_chunk: el.setAutoChunk ? Boolean(el.setAutoChunk.checked) : undefined,
      dynamic_batch: el.setDynamicBatch ? Boolean(el.setDynamicBatch.checked) : undefined,
      chunk_max_words: el.setChunkMaxWords ? Number(el.setChunkMaxWords.value) : undefined,
      chunk_batch_size: el.setChunkBatchSize ? Number(el.setChunkBatchSize.value) : undefined,
      chunk_max_batch_size: el.setChunkMaxBatchSize
        ? (el.setChunkMaxBatchSize.value.trim() === "" ? null : Number(el.setChunkMaxBatchSize.value))
        : undefined,
      crossfade_ms: el.setCrossfadeMs ? Number(el.setCrossfadeMs.value) : undefined,
      sentence_pause_ms: el.setSentencePauseMs ? Number(el.setSentencePauseMs.value) : undefined,
      paragraph_pause_ms: el.setParagraphPauseMs ? Number(el.setParagraphPauseMs.value) : undefined,
    };
    const resp = await apiFetch("admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    applyRuntimeSettingsData(data);
    showToast(tr("settings.saved"));
  } catch (err) {
    showToast(tr("settings.saveFailed", { msg: err.message }), true);
  } finally {
    if (el.btnSaveSynthSettings) el.btnSaveSynthSettings.disabled = false;
  }
}

export async function saveModelCacheDir(value) {
  el.btnSaveModelCache.disabled = true;
  el.btnResetModelCache.disabled = true;
  try {
    const resp = await apiFetch("admin/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model_cache_dir: String(value || "").trim() }),
    });
    const data = await resp.json();
    applyRuntimeSettingsData(data);
    await Promise.all([refreshHealth(), refreshActivity()]);
    showToast(tr("cache.applied"));
  } catch (err) {
    showToast(tr("cache.failed", { msg: err.message }), true);
  } finally {
    el.btnSaveModelCache.disabled = false;
    el.btnResetModelCache.disabled = false;
  }
}

/* ---------- Presets Management ---------- */
