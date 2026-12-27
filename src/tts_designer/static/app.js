/* tts-designer Management UI (zero-build ES module) */

function tr(key, vars) {
  return window.t ? window.t(key, vars) : key;
}

const state = {
  voices: [],
  defaultLanguage: "English",
  lastTimingsPayload: null,
  lastAudioUrl: null,
  lastGeneratedBlob: null,
  lastGeneratedText: "",
  lastGeneratedLanguage: "English",
  lastGeneratedGender: "",
  lastGeneratedFormat: "mp3",
  lastGeneratedInstructions: "",
  lastGeneratedSourceLabel: "",
  rafId: null,
  pendingDeleteVoice: null,
  editingVoiceName: null,
  pendingRefFile: null,
  pendingRefPreviewUrl: null,
  pendingAvatarFile: null,
  pendingAvatarPreviewUrl: null,
  pendingAvatarRemove: false,
  refAudioPlayer: null,
  refAudioUrl: null,
  refAudioVoice: null,
  trimEnabled: false,
  trimAudioBlob: null,
  trimDuration: 0,
  trimPeaks: null,
  trimPreviewStopAt: null,
  trimActiveHandle: null,
  dupSourceVoice: null,
  dupAudioBlob: null,
  dupPreviewUrl: null,
  dupDuration: 0,
  dupPeaks: null,
  dupPreviewStopAt: null,
  dupActiveHandle: null,
  scMeta: null,
  scAudioBlob: null,
  scPreviewUrl: null,
  scDuration: 0,
  scPeaks: null,
  scPreviewStopAt: null,
  scActiveHandle: null,
  history: [],
  activeHistoryId: null,
  profilesOpen: true,
  logOpen: true,
  resultDrawerOpen: false,
  cardMenuVoice: null,
  activeTab: "studio",
  runtimeSettings: null,
  filters: {
    query: "",
    favoriteOnly: false,
    publishedOnly: false,
    deprecatedOnly: false,
    genders: new Set(),
    modes: new Set(),
    languages: new Set(),
    tags: new Set(),
  },
  sortBy: "newest",
  playgroundMode: "design",
  page: 1,
  pageSize: 10,
  scriptsExpanded: false,
  designsExpanded: false,
  hasSavedLanguage: false,
  savedVoiceName: "",
  mediaRecorder: null,
  recordingChunks: [],
  recordingTimer: null,
  recordingSeconds: 0,
  presets: {
    scripts: [],
    voice_designs: [],
  },
  isGenerating: false,
  activeJobId: null,
  activeJobStatus: null,
  activeJobQueuePos: null,
  activeJobChunks: null,
  activeJobChunksJobId: null,
  studioChunksOpen: true,
  liveJobChunksOpen: {},
  chunkPreviewAudio: null,
  chunkPreviewKey: null,
  liveJobs: [],
  lastActiveJobCount: 0,
  lastActivityLogKey: null,
  historyTab: {
    items: [],
    total: 0,
    maxItems: 100,
    counts: { total: 0, studio: 0, api: 0, mcp: 0 },
    source: "",
    q: "",
    voice: "",
    format: "",
    timings: "",
    page: 1,
    pageSize: 20,
    playingId: null,
  },
};

const el = {
  healthDot: document.getElementById("health-dot"),
  healthText: document.getElementById("health-text"),
  ttsModelPill: document.getElementById("tts-model-pill"),
  whisperPill: document.getElementById("whisper-pill"),
  idlePill: document.getElementById("idle-pill"),
  btnUnload: document.getElementById("btn-unload"),
  btnTheme: document.getElementById("btn-theme"),

  tabBtnStudio: document.getElementById("tab-btn-studio"),
  tabBtnHistory: document.getElementById("tab-btn-history"),
  tabHistoryActiveBadge: document.getElementById("tab-history-active-badge"),
  tabBtnApi: document.getElementById("tab-btn-api"),
  tabBtnSettings: document.getElementById("tab-btn-settings"),
  panelStudio: document.getElementById("panel-studio"),
  panelHistory: document.getElementById("panel-history"),
  panelApi: document.getElementById("panel-api"),
  panelSettings: document.getElementById("panel-settings"),

  histLiveJobs: document.getElementById("hist-live-jobs"),
  histLiveJobsCounts: document.getElementById("hist-live-jobs-counts"),
  histLiveJobsList: document.getElementById("hist-live-jobs-list"),
  btnCancelCurrentJob: document.getElementById("btn-cancel-current-job"),
  histTabTotalBadge: document.getElementById("hist-tab-total-badge"),
  btnHistTabRefresh: document.getElementById("btn-hist-tab-refresh"),
  btnHistTabClear: document.getElementById("btn-hist-tab-clear"),
  btnHistTabClearLabel: document.getElementById("btn-hist-tab-clear-label"),
  histSourceTabs: document.getElementById("hist-source-tabs"),
  histTabSearch: document.getElementById("hist-tab-search"),
  histTabVoice: document.getElementById("hist-tab-voice"),
  histTabFormat: document.getElementById("hist-tab-format"),
  histTabTimings: document.getElementById("hist-tab-timings"),
  histTabPageSize: document.getElementById("hist-tab-page-size"),
  histTabPlayerBar: document.getElementById("hist-tab-player-bar"),
  histTabPlayerMeta: document.getElementById("hist-tab-player-meta"),
  histTabAudio: document.getElementById("hist-tab-audio"),
  btnHistTabPlayerClose: document.getElementById("btn-hist-tab-player-close"),
  histTabTbody: document.getElementById("hist-tab-tbody"),
  histTabPagination: document.getElementById("hist-tab-pagination"),
  btnHistPagePrev: document.getElementById("btn-hist-page-prev"),
  histTabPageInfo: document.getElementById("hist-tab-page-info"),
  btnHistPageNext: document.getElementById("btn-hist-page-next"),
  studioWorkspace: document.getElementById("studio-workspace"),
  studioColMain: document.getElementById("studio-col-main"),
  studioColRightWrap: document.getElementById("studio-col-right-wrap"),
  activityLogSection: document.getElementById("activity-log-section"),
  btnToggleLog: document.getElementById("btn-toggle-log"),
  btnToggleDrawer: document.getElementById("btn-toggle-drawer"),
  historyRailCount: document.getElementById("history-rail-count"),
  resultDrawer: document.getElementById("result-drawer"),
  btnExpandRight: document.getElementById("btn-expand-right"),

  ttsForm: document.getElementById("tts-form"),
  pgTabDesign: document.getElementById("pg-tab-design"),
  pgTabProfile: document.getElementById("pg-tab-profile"),
  pgProfileRow: document.getElementById("pg-profile-row"),
  pgDesignRow: document.getElementById("pg-design-row"),
  pgDesignGender: document.getElementById("pg-design-gender"),
  ttsInput: document.getElementById("tts-input"),
  ttsVoice: document.getElementById("tts-voice"),
  pgClonePresetField: document.getElementById("pg-clone-preset-field"),
  ttsClonePreset: document.getElementById("tts-clone-preset"),
  ttsClonePresetInherit: document.getElementById("tts-clone-preset-inherit"),
  pgPausePresetField: document.getElementById("pg-pause-preset-field"),
  ttsPausePreset: document.getElementById("tts-pause-preset"),
  ttsPausePresetInherit: document.getElementById("tts-pause-preset-inherit"),
  ttsFormat: document.getElementById("tts-format"),
  ttsLanguage: document.getElementById("tts-language"),
  ttsSpeed: document.getElementById("tts-speed"),
  pgTargetLufsField: document.getElementById("pg-target-lufs-field"),
  ttsTargetLufs: document.getElementById("tts-target-lufs"),
  ttsInstructionsField: document.getElementById("tts-instructions-field"),
  ttsInstructionsLabel: document.getElementById("tts-instructions-label"),
  ttsInstructionsDisabledNote: document.getElementById("tts-instructions-disabled-note"),
  ttsInstructions: document.getElementById("tts-instructions"),
  ttsWithTimings: document.getElementById("tts-with-timings"),
  btnGenerate: document.getElementById("btn-generate"),
  btnGenerateIcon: document.getElementById("btn-generate-icon"),
  btnGenerateLabel: document.getElementById("btn-generate-label"),

  progressPanel: document.getElementById("progress-panel"),
  stepModel: document.getElementById("step-model"),
  stepSynth: document.getElementById("step-synth"),
  stepWhisper: document.getElementById("step-whisper"),
  progressElapsed: document.getElementById("progress-elapsed"),
  progressDetail: document.getElementById("progress-detail"),
  progressPct: document.getElementById("progress-pct"),
  progressBar: document.getElementById("progress-bar"),
  progressChunks: document.getElementById("progress-chunks"),
  btnProgressChunksToggle: document.getElementById("btn-progress-chunks-toggle"),
  progressChunksCount: document.getElementById("progress-chunks-count"),
  progressChunksList: document.getElementById("progress-chunks-list"),
  cacheBadges: document.getElementById("cache-badges"),
  activityLogList: document.getElementById("activity-log-list"),

  resultCard: document.getElementById("result-card"),
  resultEmpty: document.getElementById("result-empty"),
  resultContent: document.getElementById("result-content"),
  resultMeta: document.getElementById("result-meta"),
  btnDownloadAudio: document.getElementById("btn-download-audio"),
  btnSaveAsClone: document.getElementById("btn-save-as-clone"),
  btnDownloadTimings: document.getElementById("btn-download-timings"),
  audioPlayer: document.getElementById("audio-player"),
  timingsSection: document.getElementById("timings-section"),
  timingsCount: document.getElementById("timings-count"),
  wordTokens: document.getElementById("word-tokens"),

  historyList: document.getElementById("history-list"),
  historyCount: document.getElementById("history-count"),
  voicesRailCount: document.getElementById("voices-rail-count"),
  btnClearHistory: document.getElementById("btn-clear-history"),

  apiVoiceSelect: document.getElementById("api-voice-select"),
  apiBaseMode: document.getElementById("api-base-mode"),
  apiSampleText: document.getElementById("api-sample-text"),
  apiSnippetCurl: document.getElementById("api-snippet-curl"),
  apiSnippetTimings: document.getElementById("api-snippet-timings"),
  apiSnippetPython: document.getElementById("api-snippet-python"),
  apiSnippetLifecycle: document.getElementById("api-snippet-lifecycle"),
  apiSnippetMcp: document.getElementById("api-snippet-mcp"),
  apiMcpStatusBadge: document.getElementById("api-mcp-status-badge"),
  apiSnippetCatalog: document.getElementById("api-snippet-catalog"),
  apiCatalogJson: document.getElementById("api-catalog-json"),
  apiCatLimit: document.getElementById("api-cat-limit"),
  apiCatOffset: document.getElementById("api-cat-offset"),
  apiCatSort: document.getElementById("api-cat-sort"),
  apiCatLang: document.getElementById("api-cat-lang"),
  apiCatGender: document.getElementById("api-cat-gender"),
  apiCatFav: document.getElementById("api-cat-fav"),
  apiCatPublished: document.getElementById("api-cat-published"),
  apiCatReady: document.getElementById("api-cat-ready"),
  apiCatQ: document.getElementById("api-cat-q"),

  envDeviceBadge: document.getElementById("env-device-badge"),
  settingsForm: document.getElementById("settings-form"),
  synthSettingsForm: document.getElementById("synth-settings-form"),
  setUiLang: document.getElementById("set-ui-lang"),
  setDefaultLanguage: document.getElementById("set-default-language"),
  setIdleTimeout: document.getElementById("set-idle-timeout"),
  setHistoryMax: document.getElementById("set-history-max"),
  setCustomModel: document.getElementById("set-custom-model"),
  setBaseModel: document.getElementById("set-base-model"),
  setDesignModel: document.getElementById("set-design-model"),
  setWhisperModel: document.getElementById("set-whisper-model"),
  setRecordExternalHistory: document.getElementById("set-record-external-history"),
  setMcpEnabled: document.getElementById("set-mcp-enabled"),
  setNormalizeText: document.getElementById("set-normalize-text"),
  setCloneTemperature: document.getElementById("set-clone-temperature"),
  setCloneTopP: document.getElementById("set-clone-top-p"),
  setCloneRepPenalty: document.getElementById("set-clone-rep-penalty"),
  setClonePreset: document.getElementById("set-clone-preset"),
  btnResetCloneStability: document.getElementById("btn-reset-clone-stability"),
  setTrimSilence: document.getElementById("set-trim-silence"),
  setNormalizeLoudness: document.getElementById("set-normalize-loudness"),
  setLufsGroupBox: document.getElementById("set-lufs-group-box"),
  setLufsPreset: document.getElementById("set-lufs-preset"),
  setTargetLufs: document.getElementById("set-target-lufs"),
  btnResetPostprocess: document.getElementById("btn-reset-postprocess"),
  setAutoChunk: document.getElementById("set-auto-chunk"),
  setBatchGroupBox: document.getElementById("set-batch-group-box"),
  setDynamicBatch: document.getElementById("set-dynamic-batch"),
  setChunkMaxWords: document.getElementById("set-chunk-max-words"),
  setChunkBatchSizeLabel: document.getElementById("set-chunk-batch-size-label"),
  setChunkBatchSize: document.getElementById("set-chunk-batch-size"),
  setChunkMaxBatchSize: document.getElementById("set-chunk-max-batch-size"),
  setCrossfadeMs: document.getElementById("set-crossfade-ms"),
  setSentencePauseMs: document.getElementById("set-sentence-pause-ms"),
  setParagraphPauseMs: document.getElementById("set-paragraph-pause-ms"),
  setPausePreset: document.getElementById("set-pause-preset"),
  btnResetChunking: document.getElementById("btn-reset-chunking"),
  btnSaveSettings: document.getElementById("btn-save-settings"),
  btnSaveSynthSettings: document.getElementById("btn-save-synth-settings"),
  storageRootModeBadge: document.getElementById("storage-root-mode-badge"),
  storageTotalBadge: document.getElementById("storage-total-badge"),
  storageSwitchForm: document.getElementById("storage-switch-form"),
  setDataRoot: document.getElementById("set-data-root"),
  btnSwitchDataRoot: document.getElementById("btn-switch-data-root"),
  btnResetDataRoot: document.getElementById("btn-reset-data-root"),
  modelCacheModeBadge: document.getElementById("model-cache-mode-badge"),
  modelCacheForm: document.getElementById("model-cache-form"),
  setModelCacheDir: document.getElementById("set-model-cache-dir"),
  btnSaveModelCache: document.getElementById("btn-save-model-cache"),
  btnResetModelCache: document.getElementById("btn-reset-model-cache"),
  btnUseDataRootModels: document.getElementById("btn-use-data-root-models"),
  modelCacheResolvedPath: document.getElementById("model-cache-resolved-path"),
  browserStorageBadge: document.getElementById("browser-storage-badge"),
  btnResetLocalStorage: document.getElementById("btn-reset-local-storage"),

  voicesList: document.getElementById("voices-list"),
  voiceSearch: document.getElementById("voice-search"),
  voiceSort: document.getElementById("voice-sort"),
  voicePageSize: document.getElementById("voice-page-size"),
  voicesCount: document.getElementById("voices-count"),
  btnResetFilters: document.getElementById("btn-reset-filters"),
  btnFilterFavorite: document.getElementById("btn-filter-favorite"),
  btnFilterPublished: document.getElementById("btn-filter-published"),
  btnFilterDeprecated: document.getElementById("btn-filter-deprecated"),
  btnFilterGender: document.getElementById("btn-filter-gender"),
  btnFilterMode: document.getElementById("btn-filter-mode"),
  btnFilterLang: document.getElementById("btn-filter-lang"),
  btnFilterTag: document.getElementById("btn-filter-tag"),
  popGender: document.getElementById("pop-gender"),
  popMode: document.getElementById("pop-mode"),
  popLang: document.getElementById("pop-lang"),
  popTag: document.getElementById("pop-tag"),
  voiceCardMenu: document.getElementById("voice-card-menu"),
  btnCardMenuPublish: document.getElementById("btn-card-menu-publish"),
  btnCardMenuPublishLabel: document.getElementById("btn-card-menu-publish-label"),
  btnCardMenuEdit: document.getElementById("btn-card-menu-edit"),
  btnCardMenuDuplicate: document.getElementById("btn-card-menu-duplicate"),
  btnCardMenuExport: document.getElementById("btn-card-menu-export"),
  btnCardMenuDeprecate: document.getElementById("btn-card-menu-deprecate"),
  btnCardMenuDeprecateLabel: document.getElementById("btn-card-menu-deprecate-label"),
  btnCardMenuDelete: document.getElementById("btn-card-menu-delete"),
  btnImportVoice: document.getElementById("btn-import-voice"),
  voiceImportFile: document.getElementById("voice-import-file"),
  activeFilterPills: document.getElementById("active-filter-pills"),
  voicesPagination: document.getElementById("voices-pagination"),
  btnPagePrev: document.getElementById("btn-page-prev"),
  btnPageNext: document.getElementById("btn-page-next"),
  voicesPageInfo: document.getElementById("voices-page-info"),
  btnAddVoice: document.getElementById("btn-add-voice"),
  scriptSamplesBar: document.getElementById("script-samples-bar"),
  designSamplesBar: document.getElementById("design-samples-bar"),
  scriptChips: document.getElementById("script-chips"),
  designChips: document.getElementById("design-chips"),
  btnExpandScripts: document.getElementById("btn-expand-scripts"),
  btnExpandDesigns: document.getElementById("btn-expand-designs"),
  btnManageScripts: document.getElementById("btn-manage-scripts"),
  btnManageDesigns: document.getElementById("btn-manage-designs"),
  presetsDialog: document.getElementById("presets-dialog"),
  presetsDialogTitle: document.getElementById("presets-dialog-title"),
  btnClosePresetsDialog: document.getElementById("btn-close-presets-dialog"),
  presetsList: document.getElementById("presets-list"),
  presetForm: document.getElementById("preset-form"),
  pfKind: document.getElementById("pf-kind"),
  pfId: document.getElementById("pf-id"),
  pfLabel: document.getElementById("pf-label"),
  pfScriptFields: document.getElementById("pf-script-fields"),
  pfLanguage: document.getElementById("pf-language"),
  pfText: document.getElementById("pf-text"),
  pfDesignFields: document.getElementById("pf-design-fields"),
  pfDesignLanguage: document.getElementById("pf-design-language"),
  pfGender: document.getElementById("pf-gender"),
  pfInstruct: document.getElementById("pf-instruct"),
  btnPresetFromCurrent: document.getElementById("btn-preset-from-current"),
  btnPresetReset: document.getElementById("btn-preset-reset"),
  btnPresetSave: document.getElementById("btn-preset-save"),

  voiceDialog: document.getElementById("voice-dialog"),
  voiceDialogTitle: document.getElementById("voice-dialog-title"),
  voiceForm: document.getElementById("voice-form"),
  vfDisplayName: document.getElementById("vf-display-name"),
  vfName: document.getElementById("vf-name"),
  vfAvatarFile: document.getElementById("vf-avatar-file"),
  vfAvatarPreview: document.getElementById("vf-avatar-preview"),
  vfAvatarImg: document.getElementById("vf-avatar-img"),
  vfAvatarFallback: document.getElementById("vf-avatar-fallback"),
  vfAvatarDropHint: document.getElementById("vf-avatar-drop-hint"),
  vfAvatarPath: document.getElementById("vf-avatar-path"),
  btnRemoveAvatar: document.getElementById("btn-remove-avatar"),
  vfGender: document.getElementById("vf-gender"),
  vfLanguage: document.getElementById("vf-language"),
  vfModeCustom: document.getElementById("vf-mode-custom"),
  vfModeClone: document.getElementById("vf-mode-clone"),
  vfDescription: document.getElementById("vf-description"),
  vfTags: document.getElementById("vf-tags"),
  vfCustomSection: document.getElementById("vf-custom-section"),
  vfCloneSection: document.getElementById("vf-clone-section"),
  vfSpeaker: document.getElementById("vf-speaker"),
  vfInstruct: document.getElementById("vf-instruct"),
  vfRefStatus: document.getElementById("vf-ref-status"),
  vfRefFile: document.getElementById("vf-ref-file"),
  vfRefPreview: document.getElementById("vf-ref-preview"),
  vfRefText: document.getElementById("vf-ref-text"),
  vfClonePreset: document.getElementById("vf-clone-preset"),
  vfPausePreset: document.getElementById("vf-pause-preset"),
  vfTargetLufsField: document.getElementById("vf-target-lufs-field"),
  vfTargetLufs: document.getElementById("vf-target-lufs"),
  vfRefAudioPath: document.getElementById("vf-ref-audio-path"),
  btnRecordToggle: document.getElementById("btn-record-toggle"),
  btnRefFileLabel: document.getElementById("btn-ref-file-label"),
  vfImmutableNote: document.getElementById("vf-immutable-note"),
  recDot: document.getElementById("rec-dot"),
  recLabel: document.getElementById("rec-label"),
  btnAutoTranscribe: document.getElementById("btn-auto-transcribe"),
  btnToggleTrim: document.getElementById("btn-toggle-trim"),
  vfTrimSection: document.getElementById("vf-trim-section"),
  vfTrimWaveform: document.getElementById("vf-trim-waveform"),
  vfTrimStart: document.getElementById("vf-trim-start"),
  vfTrimEnd: document.getElementById("vf-trim-end"),
  vfTrimDuration: document.getElementById("vf-trim-duration"),
  btnTrimPreview: document.getElementById("btn-trim-preview"),
  btnTrimMarkStart: document.getElementById("btn-trim-mark-start"),
  btnTrimMarkEnd: document.getElementById("btn-trim-mark-end"),
  btnCloseVoiceDialog: document.getElementById("btn-close-voice-dialog"),
  btnCancelVoiceDialog: document.getElementById("btn-cancel-voice-dialog"),
  btnSaveVoice: document.getElementById("btn-save-voice"),

  duplicateDialog: document.getElementById("duplicate-dialog"),
  dupDialogTitle: document.getElementById("dup-dialog-title"),
  duplicateForm: document.getElementById("duplicate-form"),
  dupSourceBadges: document.getElementById("dup-source-badges"),
  dupNewName: document.getElementById("dup-new-name"),
  dupIdStatus: document.getElementById("dup-id-status"),
  dupCloneSection: document.getElementById("dup-clone-section"),
  dupRefStatus: document.getElementById("dup-ref-status"),
  dupRefPreview: document.getElementById("dup-ref-preview"),
  dupEnableTrim: document.getElementById("dup-enable-trim"),
  dupTrimBox: document.getElementById("dup-trim-box"),
  dupTrimWaveform: document.getElementById("dup-trim-waveform"),
  dupTrimStart: document.getElementById("dup-trim-start"),
  dupTrimEnd: document.getElementById("dup-trim-end"),
  dupTrimDuration: document.getElementById("dup-trim-duration"),
  btnDupTrimPreview: document.getElementById("btn-dup-trim-preview"),
  btnDupTrimMarkStart: document.getElementById("btn-dup-trim-mark-start"),
  btnDupTrimMarkEnd: document.getElementById("btn-dup-trim-mark-end"),
  dupAutoTranscribe: document.getElementById("dup-auto-transcribe"),
  dupRefTextWrap: document.getElementById("dup-ref-text-wrap"),
  btnDupTranscribeNow: document.getElementById("btn-dup-transcribe-now"),
  dupRefText: document.getElementById("dup-ref-text"),
  dupCustomSection: document.getElementById("dup-custom-section"),
  dupInstruct: document.getElementById("dup-instruct"),
  btnCloseDupDialog: document.getElementById("btn-close-dup-dialog"),
  btnCancelDupDialog: document.getElementById("btn-cancel-dup-dialog"),
  btnSubmitDup: document.getElementById("btn-submit-dup"),

  saveCloneDialog: document.getElementById("save-clone-dialog"),
  scDialogTitle: document.getElementById("sc-dialog-title"),
  btnCloseScDialog: document.getElementById("btn-close-sc-dialog"),
  btnCancelScDialog: document.getElementById("btn-cancel-sc-dialog"),
  saveCloneForm: document.getElementById("save-clone-form"),
  scSourceBadges: document.getElementById("sc-source-badges"),
  scName: document.getElementById("sc-name"),
  scIdStatus: document.getElementById("sc-id-status"),
  scDisplayName: document.getElementById("sc-display-name"),
  scDescription: document.getElementById("sc-description"),
  scTags: document.getElementById("sc-tags"),
  scRefStatus: document.getElementById("sc-ref-status"),
  scRefPreview: document.getElementById("sc-ref-preview"),
  scScriptPreviewWrap: document.getElementById("sc-script-preview-wrap"),
  scScriptPreview: document.getElementById("sc-script-preview"),
  scEnableTrim: document.getElementById("sc-enable-trim"),
  scTrimBox: document.getElementById("sc-trim-box"),
  scTrimWaveform: document.getElementById("sc-trim-waveform"),
  btnScTrimPreview: document.getElementById("btn-sc-trim-preview"),
  btnScTrimMarkStart: document.getElementById("btn-sc-trim-mark-start"),
  btnScTrimMarkEnd: document.getElementById("btn-sc-trim-mark-end"),
  scTrimStart: document.getElementById("sc-trim-start"),
  scTrimEnd: document.getElementById("sc-trim-end"),
  scTrimDuration: document.getElementById("sc-trim-duration"),
  scAutoTranscribe: document.getElementById("sc-auto-transcribe"),
  scRefTextWrap: document.getElementById("sc-ref-text-wrap"),
  scRefText: document.getElementById("sc-ref-text"),
  btnScTranscribeNow: document.getElementById("btn-sc-transcribe-now"),
  btnSubmitSc: document.getElementById("btn-submit-sc"),

  deleteDialog: document.getElementById("delete-dialog"),
  deleteForm: document.getElementById("delete-form"),
  deleteDesc: document.getElementById("delete-dialog-desc"),

  toastRegion: document.getElementById("toast-region"),
  appTooltip: document.getElementById("app-tooltip"),
};

function showToast(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = isError ? "toast is-error" : "toast";
  toast.textContent = message;
  el.toastRegion.appendChild(toast);
  setTimeout(() => toast.remove(), 4000);
}

function getBasePath() {
  return window.__TTS_BASE_PATH__ || "";
}

function appUrl(path) {
  if (typeof window.appUrl === "function") return window.appUrl(path);
  const str = String(path == null ? "" : path);
  if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(str)) return str;
  const base = getBasePath();
  const clean = str.replace(/^\/+/, "");
  return clean ? `${base}/${clean}` : `${base}/`;
}

function getRelativeAppPath(pathname = location.pathname) {
  const base = getBasePath();
  let p = pathname || "/";
  if (base && (p === base || p.startsWith(`${base}/`))) {
    p = p.slice(base.length) || "/";
  }
  const clean = p.replace(/\/+$/, "");
  return clean || "/";
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(appUrl(url), options);
  if (!resp.ok) {
    let detail = tr("common.requestFailed", { status: resp.status });
    try {
      const errJson = await resp.json();
      if (errJson.detail) detail = String(errJson.detail);
    } catch (_) {}
    throw new Error(detail);
  }
  return resp;
}

/* ---------- SVG Icon Helpers ---------- */
const ICONS = {
  play: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polygon points="5 3 19 12 5 21 5 3"/></svg>`,
  stop: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="1"/></svg>`,
  loader: `<svg class="icon-spin" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>`,
  scissors: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.12" y2="15.88"/><line x1="14.47" y1="14.48" x2="20" y2="20"/><line x1="8.12" y1="8.12" x2="12" y2="12"/></svg>`,
  pencil: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/></svg>`,
  star: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
  starFilled: `<svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
  check: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
  target: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/></svg>`,
  volume: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>`,
  sparkles: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/></svg>`,
  mic: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="22"/></svg>`,
  flask: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 2v7.527a2 2 0 0 1-.211.896L4.72 20.55a1 1 0 0 0 .9 1.45h12.76a1 1 0 0 0 .9-1.45l-5.069-10.127A2 2 0 0 1 14 9.527V2"/><path d="M8.5 2h7"/><path d="M7 16h10"/></svg>`,
  speechBubble: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8"/><path d="M8 13h6"/></svg>`,
  loadLeft: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="14 17 9 12 14 7"/><line x1="9" y1="12" x2="21" y2="12"/></svg>`,
  ejectRight: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>`,
  eye: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>`,
  eyeOff: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>`,
  code: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>`,
  download: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  fileAudio: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  fileJson: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5c0 1.1.9 2 2 2h1"/><path d="M16 21h1a2 2 0 0 0 2-2v-5c0-1.1.9-2 2-2a2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1"/></svg>`,
  fileDown: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><polyline points="9 15 12 18 15 15"/></svg>`,
  userPlus: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="19" y1="8" x2="19" y2="14"/><line x1="22" y1="11" x2="16" y2="11"/></svg>`,
  copy: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
  moreVertical: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/></svg>`,
};

function setIconButton(btn, iconKey, tooltip, { className, pressed, pos, align } = {}) {
  if (className) btn.className = className;
  btn.innerHTML = ICONS[iconKey] || "";
  btn.dataset.tooltip = tooltip;
  btn.setAttribute("aria-label", tooltip);
  if (pos) btn.dataset.tooltipPos = pos;
  if (align) btn.dataset.tooltipAlign = align;
  if (pressed !== undefined) btn.setAttribute("aria-pressed", String(pressed));
  return btn;
}

/* ---------- Theme Toggle (Modern Web Guidance two-state pattern) ---------- */
function setupThemeToggle() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const sysDarkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  el.btnTheme.addEventListener("click", () => {
    const sysDark = sysDarkQuery.matches;
    let stored = null;
    try {
      stored = localStorage.getItem("color-scheme");
    } catch (_) {}
    const currentDark = stored ? stored === "dark" : sysDark;
    const target = currentDark ? "light" : "dark";
    const sysTarget = sysDark ? "dark" : "light";

    try {
      if (target === sysTarget) {
        localStorage.removeItem("color-scheme");
      } else {
        localStorage.setItem("color-scheme", target);
      }
    } catch (_) {}
    meta.content = target === sysTarget ? "light dark" : target;
    updateBrowserStorageBadge();
  });

  window.addEventListener("storage", (e) => {
    if (e.key === "color-scheme") {
      meta.content = e.newValue === "light" || e.newValue === "dark" ? e.newValue : "light dark";
    }
  });
}

/* ---------- Dialog Light-Dismiss Fallback (Safari) ---------- */
function setupDialogFallbacks() {
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = outside(e, dialog);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && outside(e, dialog)) dialog.close();
      });
    }
  }
}

/* ---------- Health & Live Activity Polling ---------- */
function getStageLabel(stage) {
  return tr(`stage.${stage || "idle"}`);
}

let pollTimer = null;
let currentPollMs = 4000;

const ACTIVE_JOB_STORAGE_KEY = "tts-designer:active-job";

function saveActiveJobSession(meta) {
  try {
    sessionStorage.setItem(ACTIVE_JOB_STORAGE_KEY, JSON.stringify(meta));
  } catch (_) {}
}

function clearActiveJobSession() {
  try {
    sessionStorage.removeItem(ACTIVE_JOB_STORAGE_KEY);
  } catch (_) {}
}

function loadActiveJobSession() {
  try {
    const raw = sessionStorage.getItem(ACTIVE_JOB_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && parsed.jobId ? parsed : null;
  } catch (_) {
    return null;
  }
}

function syncGenerateButtonState() {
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

function setChunkPlayIcon(btn, isPlaying) {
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

function findLiveChunk(jobId, chunkIndex) {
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

function syncChunkPreviewButtons() {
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

function stopChunkPreview() {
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

function toggleChunkPreview(jobId, chunk) {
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

function renderChunkRowsInto(container, jobId, chunks) {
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

function renderProgressChunks() {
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

function renderProgressPanel(data) {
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

function renderCacheBadges(cached) {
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

function renderActivityLogs(logs) {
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

function scheduleNextPoll(delayMs) {
  currentPollMs = delayMs;
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(() => {
    if (!document.hidden) refreshHealth();
    else scheduleNextPoll(4000);
  }, delayMs);
}

async function refreshActivity() {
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

async function refreshHealth() {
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
async function loadVoices({ prefetched = null } = {}) {
  try {
    const resp = await (prefetched || apiFetch("v1/voices?all=true&deprecated=all"));
    const data = await resp.json();
    state.voices = (data.voices || []).map((v, i) => ({ ...v, _idx: i }));
    renderVoiceSelect();
    renderApiVoiceSelect();
    syncHistoryVoiceOptions();
    renderDynamicFilterPopovers();
    renderVoicesList();
    renderApiSnippets();
    if (state.activeTab === "api") {
      loadCatalogPreview();
    }
  } catch (err) {
    el.voicesList?.removeAttribute("aria-busy");
    showToast(err.message, true);
  }
}

function getGenderLabel(g) {
  if (g === "male") return tr("gender.male");
  if (g === "female") return tr("gender.female");
  if (g === "neutral") return tr("gender.neutral");
  return "";
}

function getModeLabel(m) {
  if (m === "custom_voice") return tr("mode.custom_voice");
  if (m === "voice_design") return tr("mode.voice_design");
  if (m === "clone") return tr("mode.clone");
  return m || "";
}

function renderVoiceSelect(preferredName = null) {
  if (!el.ttsVoice) return;

  const targetName =
    preferredName !== null ? preferredName : el.ttsVoice.value || state.savedVoiceName;

  let triggerBtn = el.ttsVoice.querySelector(":scope > button");
  if (!triggerBtn) {
    triggerBtn = document.createElement("button");
    triggerBtn.appendChild(document.createElement("selectedcontent"));
    el.ttsVoice.prepend(triggerBtn);
  } else if (!triggerBtn.querySelector("selectedcontent")) {
    triggerBtn.appendChild(document.createElement("selectedcontent"));
  }
  el.ttsVoice.querySelectorAll("option").forEach((opt) => opt.remove());

  const activeVoices = state.voices.filter((v) => !v.deprecated);
  if (activeVoices.length === 0) {
    const emptyOpt = document.createElement("option");
    emptyOpt.value = "";
    emptyOpt.disabled = true;
    emptyOpt.textContent = tr("pg.noVoicesForMode");
    el.ttsVoice.appendChild(emptyOpt);
    el.ttsVoice.value = "";
  } else {
    for (const v of activeVoices) {
      const opt = document.createElement("option");
      opt.value = v.name;

      const mainWrap = document.createElement("span");
      mainWrap.className = "vs-opt-main";

      const titleSpan = document.createElement("span");
      titleSpan.className = "vs-opt-title";
      titleSpan.textContent = v.display_name ? `${v.display_name} (${v.name})` : v.name;
      mainWrap.appendChild(titleSpan);

      if (v.mode === "custom_voice") {
        const spkSpan = document.createElement("span");
        spkSpan.className = "vs-opt-speaker";
        spkSpan.textContent = ` · ${v.speaker || tr("mode.defaultSpeaker")}`;
        mainWrap.appendChild(spkSpan);
      }

      if (!v.ready) {
        const warnSpan = document.createElement("span");
        warnSpan.className = "vs-opt-warn";
        warnSpan.textContent = tr("voices.notReadySuffix");
        mainWrap.appendChild(warnSpan);
      }

      opt.appendChild(mainWrap);

      const mLabel = getModeLabel(v.mode);
      const gLabel = getGenderLabel(v.gender);
      if (mLabel || gLabel || v.language) {
        const sep = document.createElement("span");
        sep.className = "visually-hidden";
        sep.textContent = " · ";
        opt.appendChild(sep);

        const metaWrap = document.createElement("span");
        metaWrap.className = "vs-opt-meta";

        const badges = [];
        if (mLabel) {
          badges.push({ text: mLabel, cls: "vs-badge badge-mode" });
        }
        if (gLabel) {
          badges.push({ text: gLabel, cls: `vs-badge badge-${v.gender}` });
        }
        if (v.language) {
          badges.push({ text: v.language, cls: "vs-badge badge-lang" });
        }

        badges.forEach((b, idx) => {
          if (idx > 0) {
            const space = document.createElement("span");
            space.className = "visually-hidden";
            space.textContent = " ";
            metaWrap.appendChild(space);
          }
          const badge = document.createElement("span");
          badge.className = b.cls;
          badge.textContent = b.text;
          metaWrap.appendChild(badge);
        });

        opt.appendChild(metaWrap);
      }

      el.ttsVoice.appendChild(opt);
    }

    if (targetName && state.voices.some((v) => v.name === targetName)) {
      el.ttsVoice.value = targetName;
    } else {
      el.ttsVoice.value = state.voices[0].name;
    }
  }

  if (state.playgroundMode === "profile" && state.voices.length === 0) {
    setPlaygroundMode("design", { persist: false, syncLangFromVoice: false });
  }
  syncSelectedVoiceCards();
  syncInstructionsAvailability();
}

function hasActiveFilters() {
  return (
    state.filters.query.trim().length > 0 ||
    state.filters.favoriteOnly ||
    state.filters.publishedOnly ||
    state.filters.deprecatedOnly ||
    state.filters.genders.size > 0 ||
    state.filters.modes.size > 0 ||
    state.filters.languages.size > 0 ||
    state.filters.tags.size > 0
  );
}

const STUDIO_PREFS_KEY = "tts-designer:studio-prefs:v1";

function getAppStorageKeys() {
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

function updateBrowserStorageBadge() {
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

function saveStudioPrefs() {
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

function loadStudioPrefs() {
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

async function resetBrowserLocalStorage() {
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

function resetFilters() {
  state.filters.query = "";
  state.filters.favoriteOnly = false;
  state.filters.publishedOnly = false;
  state.filters.deprecatedOnly = false;
  state.filters.genders.clear();
  state.filters.modes.clear();
  state.filters.languages.clear();
  state.filters.tags.clear();
  state.page = 1;
  el.voiceSearch.value = "";
  saveStudioPrefs();
  renderVoicesList();
}

function _buildPopoverCheckboxes(container, group, values, selectedSet, emptyMsg) {
  container.textContent = "";
  if (values.length === 0) {
    const empty = document.createElement("div");
    empty.className = "popover-empty";
    empty.textContent = emptyMsg;
    container.appendChild(empty);
    return;
  }
  for (const val of values) {
    const label = document.createElement("label");
    label.className = "popover-item";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.dataset.filterGroup = group;
    cb.value = val;
    cb.checked = selectedSet.has(val);
    cb.addEventListener("change", () => {
      if (cb.checked) selectedSet.add(val);
      else selectedSet.delete(val);
      state.page = 1;
      saveStudioPrefs();
      renderVoicesList();
    });
    const span = document.createElement("span");
    span.textContent = group === "tag" ? `#${val}` : val;
    label.appendChild(cb);
    label.appendChild(span);
    container.appendChild(label);
  }
}

function renderDynamicFilterPopovers() {
  const langs = Array.from(new Set(state.voices.map((v) => v.language).filter(Boolean))).sort(
    (a, b) => (a === "Korean" ? -1 : b === "Korean" ? 1 : a.localeCompare(b))
  );
  for (const s of Array.from(state.filters.languages)) {
    if (!langs.includes(s)) state.filters.languages.delete(s);
  }
  _buildPopoverCheckboxes(el.popLang, "language", langs, state.filters.languages, tr("voices.noLangs"));

  const tags = Array.from(
    new Set(state.voices.flatMap((v) => (Array.isArray(v.tags) ? v.tags : [])).filter(Boolean))
  ).sort((a, b) => a.localeCompare(b));
  for (const s of Array.from(state.filters.tags)) {
    if (!tags.includes(s)) state.filters.tags.delete(s);
  }
  _buildPopoverCheckboxes(
    el.popTag,
    "tag",
    tags,
    state.filters.tags,
    tr("voices.noTags")
  );
}

function getFilteredVoices() {
  const rawQ = state.filters.query.trim();
  let regex = null;
  let regexInvalid = false;
  if (rawQ) {
    try {
      const slashMatch = rawQ.match(/^\/(.+)\/([gimsuy]*)$/);
      if (slashMatch) {
        const flags = slashMatch[2].includes("i") ? slashMatch[2] : `${slashMatch[2]}i`;
        regex = new RegExp(slashMatch[1], flags.replace("g", ""));
      } else {
        regex = new RegExp(rawQ, "i");
      }
    } catch (_) {
      regexInvalid = true;
    }
  }
  el.voiceSearch.classList.toggle("is-regex-error", regexInvalid);

  const qLower = rawQ.toLowerCase();
  const filtered = state.voices.filter((v) => {
    if (rawQ) {
      const tagStr = Array.isArray(v.tags) ? v.tags.join(" ") : "";
      const genderLabel = v.gender && GENDER_LABELS[v.gender] ? GENDER_LABELS[v.gender] : "";
      const hay = `${v.display_name || ""} ${v.name} ${v.description || ""} ${v.speaker || ""} ${v.language || ""} ${genderLabel} ${tagStr}`;
      if (regex) {
        if (!regex.test(hay)) return false;
      } else if (!hay.toLowerCase().includes(qLower)) {
        return false;
      }
    }
    if (state.filters.deprecatedOnly) {
      if (!v.deprecated) return false;
    } else if (v.deprecated) {
      return false;
    }
    if (state.filters.favoriteOnly && !v.favorite) {
      return false;
    }
    if (state.filters.publishedOnly && !v.published) {
      return false;
    }
    if (state.filters.genders.size > 0) {
      const g = v.gender === "male" || v.gender === "female" ? v.gender : "other";
      if (!state.filters.genders.has(g)) return false;
    }
    if (state.filters.modes.size > 0 && !state.filters.modes.has(v.mode)) {
      return false;
    }
    if (state.filters.languages.size > 0 && !state.filters.languages.has(v.language)) {
      return false;
    }
    if (state.filters.tags.size > 0) {
      const vTags = Array.isArray(v.tags) ? v.tags : [];
      if (!vTags.some((t) => state.filters.tags.has(t))) return false;
    }
    return true;
  });

  const sortBy = state.sortBy || "newest";
  return filtered.sort((a, b) => {
    if (sortBy === "name_asc") {
      return (a.display_name || a.name).localeCompare(b.display_name || b.name, "ko");
    }
    if (sortBy === "name_desc") {
      return (b.display_name || b.name).localeCompare(a.display_name || a.name, "ko");
    }
    const ta = a.created_at || "";
    const tb = b.created_at || "";
    if (ta !== tb) {
      return sortBy === "oldest" ? ta.localeCompare(tb) : tb.localeCompare(ta);
    }
    return sortBy === "oldest" ? (a._idx || 0) - (b._idx || 0) : (b._idx || 0) - (a._idx || 0);
  });
}

async function duplicateVoice(name) {
  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/duplicate`, {
      method: "POST",
    });
    const dup = await resp.json();
    state.page = 1;
    await loadVoices();
    showToast(tr("dup.copyToast", { name: dup.name }));
  } catch (err) {
    showToast(tr("dup.failed", { msg: err.message }), true);
  }
}

function syncFilterUI(shownCount, totalCount) {
  const active = hasActiveFilters();
  el.voicesCount.textContent = String(shownCount);
  if (el.voicesRailCount) el.voicesRailCount.textContent = String(totalCount);
  el.btnResetFilters.disabled = !active;
  if (el.btnFilterFavorite) {
    el.btnFilterFavorite.classList.toggle("has-selection", state.filters.favoriteOnly);
    el.btnFilterFavorite.setAttribute("aria-pressed", String(state.filters.favoriteOnly));
  }
  if (el.btnFilterPublished) {
    el.btnFilterPublished.classList.toggle("has-selection", state.filters.publishedOnly);
    el.btnFilterPublished.setAttribute("aria-pressed", String(state.filters.publishedOnly));
  }
  if (el.btnFilterDeprecated) {
    const depCount = state.voices.filter((v) => v.deprecated).length;
    el.btnFilterDeprecated.classList.toggle("has-selection", state.filters.deprecatedOnly);
    el.btnFilterDeprecated.setAttribute("aria-pressed", String(state.filters.deprecatedOnly));
    const depBadge = el.btnFilterDeprecated.querySelector(".filter-btn-badge");
    if (depBadge) {
      depBadge.hidden = depCount === 0;
      depBadge.textContent = depCount > 0 ? String(depCount) : "";
    }
  }

  const btnSpecs = [
    [el.btnFilterGender, tr("voices.filterGender"), state.filters.genders.size],
    [el.btnFilterMode, tr("voices.filterMode"), state.filters.modes.size],
    [el.btnFilterLang, tr("voices.filterLang"), state.filters.languages.size],
    [el.btnFilterTag, tr("voices.filterTag"), state.filters.tags.size],
  ];
  for (const [btn, label, count] of btnSpecs) {
    if (!btn) continue;
    btn.classList.toggle("has-selection", count > 0);
    const tip = count > 0 ? `${label} (${count})` : label;
    btn.dataset.tooltip = tip;
    btn.setAttribute("aria-label", tip);
    const badge = btn.querySelector(".filter-btn-badge");
    if (badge) {
      badge.hidden = count === 0;
      badge.textContent = count > 0 ? String(count) : "";
    }
  }

  for (const cb of document.querySelectorAll(".filter-popover input[type='checkbox']")) {
    const group = cb.dataset.filterGroup;
    const set =
      group === "gender"
        ? state.filters.genders
        : group === "mode"
          ? state.filters.modes
          : group === "language"
            ? state.filters.languages
            : state.filters.tags;
    cb.checked = set.has(cb.value);
  }

  // Render removable active filter pills
  el.activeFilterPills.textContent = "";
  const addPill = (text, onRemove) => {
    const pill = document.createElement("button");
    pill.type = "button";
    pill.className = "active-filter-pill";
    pill.textContent = `${text} ×`;
    pill.addEventListener("click", () => {
      onRemove();
      state.page = 1;
      saveStudioPrefs();
      renderVoicesList();
    });
    el.activeFilterPills.appendChild(pill);
  };

  if (state.filters.favoriteOnly) {
    addPill(tr("voices.pillFav"), () => {
      state.filters.favoriteOnly = false;
    });
  }
  if (state.filters.publishedOnly) {
    addPill(tr("voices.pillPub"), () => {
      state.filters.publishedOnly = false;
    });
  }
  if (state.filters.deprecatedOnly) {
    addPill(tr("voices.filterChipDeprecated"), () => {
      state.filters.deprecatedOnly = false;
    });
  }
  for (const g of state.filters.genders) {
    const label = getGenderLabel(g) || tr("gender.other");
    addPill(tr("voices.pillGender", { label }), () => state.filters.genders.delete(g));
  }
  for (const m of state.filters.modes) {
    addPill(tr("voices.pillMode", { label: getModeLabel(m) }), () => state.filters.modes.delete(m));
  }
  for (const l of state.filters.languages) {
    addPill(tr("voices.pillLang", { label: l }), () => state.filters.languages.delete(l));
  }
  for (const t of state.filters.tags) {
    addPill(`#${t}`, () => state.filters.tags.delete(t));
  }
}

async function toggleFavoriteVoice(name) {
  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/favorite`, {
      method: "PATCH",
    });
    const updated = await resp.json();
    const target = state.voices.find((item) => item.name === updated.name);
    if (target) target.favorite = Boolean(updated.favorite);
    renderVoicesList();
  } catch (err) {
    showToast(tr("voices.favFailed", { msg: err.message }), true);
  }
}

async function togglePublishVoice(name) {
  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/publish`, {
      method: "PATCH",
    });
    const updated = await resp.json();
    const target = state.voices.find((item) => item.name === updated.name);
    if (target) target.published = Boolean(updated.published);
    renderVoicesList();
    loadCatalogPreview();
    showToast(
      updated.published
        ? tr("voices.publishedToast", { name: updated.name })
        : tr("voices.unpublishedToast", { name: updated.name })
    );
  } catch (err) {
    showToast(tr("voices.publishFailed", { msg: err.message }), true);
  }
}

async function toggleDeprecateVoice(name) {
  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/deprecate`, {
      method: "PATCH",
    });
    const updated = await resp.json();
    const target = state.voices.find((item) => item.name === updated.name);
    if (target) target.deprecated = Boolean(updated.deprecated);
    renderVoiceSelect();
    renderApiVoiceSelect();
    renderVoicesList();
    loadCatalogPreview();
    showToast(
      updated.deprecated
        ? tr("voices.deprecatedToast", { name: updated.name })
        : tr("voices.restoredToast", { name: updated.name })
    );
  } catch (err) {
    showToast(tr("voices.deprecateFailed", { msg: err.message }), true);
  }
}

async function exportVoiceProfile(name) {
  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/export`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}.zip`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(tr("voices.exportFailed", { msg: err.message }), true);
  }
}

async function importVoiceArchive(file) {
  if (!file) return;
  if (el.btnImportVoice) el.btnImportVoice.disabled = true;
  try {
    const fd = new FormData();
    fd.append("file", file, file.name);
    const resp = await apiFetch("admin/voices/import", { method: "POST", body: fd });
    const imported = await resp.json();
    const origName = resp.headers.get("X-Original-Voice-Name");
    state.page = 1;
    await loadVoices();
    await refreshHealth();
    if (origName) {
      showToast(tr("voices.importConflict", { orig: origName, name: imported.name }));
    } else {
      showToast(tr("voices.importDone", { name: imported.name }));
    }
  } catch (err) {
    showToast(tr("voices.importFailed", { msg: err.message }), true);
  } finally {
    if (el.btnImportVoice) el.btnImportVoice.disabled = false;
    if (el.voiceImportFile) el.voiceImportFile.value = "";
  }
}

function openVoiceCardMenu(voiceName, anchorBtn) {
  const menu = el.voiceCardMenu;
  if (!menu) return;
  if (menu.matches(":popover-open") && state.cardMenuVoice === voiceName) {
    menu.hidePopover();
    return;
  }
  state.cardMenuVoice = voiceName;
  const v = state.voices.find((item) => item.name === voiceName);
  const isPublished = Boolean(v?.published);
  const isDeprecated = Boolean(v?.deprecated);
  const isReady = Boolean(v?.ready);

  if (el.btnCardMenuPublishLabel) {
    el.btnCardMenuPublishLabel.textContent = isPublished
      ? tr("voices.unpublish")
      : tr("voices.publish");
  }
  if (el.btnCardMenuPublish) {
    const cannotPublish = !isPublished && (!isReady || isDeprecated);
    el.btnCardMenuPublish.disabled = cannotPublish;
    if (cannotPublish) {
      el.btnCardMenuPublish.dataset.tooltip = isDeprecated
        ? tr("voices.publishDeprecatedLocked")
        : tr("voices.publishNeedsReady");
      el.btnCardMenuPublish.dataset.tooltipPos = "left";
    } else {
      delete el.btnCardMenuPublish.dataset.tooltip;
      delete el.btnCardMenuPublish.dataset.tooltipPos;
    }
  }
  if (el.btnCardMenuDeprecateLabel) {
    el.btnCardMenuDeprecateLabel.textContent = isDeprecated
      ? tr("voices.restore")
      : tr("voices.deprecate");
  }
  if (el.btnCardMenuDeprecate) {
    const cannotDeprecate = isPublished && !isDeprecated;
    el.btnCardMenuDeprecate.disabled = cannotDeprecate;
    if (cannotDeprecate) {
      el.btnCardMenuDeprecate.dataset.tooltip = tr("voices.deprecateLocked");
      el.btnCardMenuDeprecate.dataset.tooltipPos = "left";
    } else {
      delete el.btnCardMenuDeprecate.dataset.tooltip;
      delete el.btnCardMenuDeprecate.dataset.tooltipPos;
    }
  }
  if (el.btnCardMenuEdit) {
    el.btnCardMenuEdit.disabled = isPublished;
    if (isPublished) {
      el.btnCardMenuEdit.dataset.tooltip = tr("voices.editLocked");
      el.btnCardMenuEdit.dataset.tooltipPos = "left";
    } else {
      delete el.btnCardMenuEdit.dataset.tooltip;
      delete el.btnCardMenuEdit.dataset.tooltipPos;
    }
  }
  if (el.btnCardMenuDelete) {
    el.btnCardMenuDelete.disabled = isPublished;
    if (isPublished) {
      el.btnCardMenuDelete.dataset.tooltip = tr("voices.deleteLocked");
      el.btnCardMenuDelete.dataset.tooltipPos = "left";
    } else {
      delete el.btnCardMenuDelete.dataset.tooltip;
      delete el.btnCardMenuDelete.dataset.tooltipPos;
    }
  }

  menu.showPopover();
  const rect = anchorBtn.getBoundingClientRect();
  const menuRect = menu.getBoundingClientRect();
  const top =
    rect.bottom + 6 + menuRect.height > window.innerHeight - 12
      ? Math.max(8, rect.top - menuRect.height - 6)
      : rect.bottom + 6;
  const left = Math.max(
    8,
    Math.min(window.innerWidth - menuRect.width - 8, rect.right - menuRect.width)
  );
  menu.style.top = `${Math.round(top)}px`;
  menu.style.left = `${Math.round(left)}px`;
}

function renderVoicesList() {
  const filtered = getFilteredVoices();
  const showAll = state.pageSize <= 0;
  const totalPages = showAll ? 1 : Math.max(1, Math.ceil(filtered.length / state.pageSize));
  if (state.page > totalPages) state.page = totalPages;
  if (state.page < 1) state.page = 1;

  syncFilterUI(filtered.length, state.voices.length);
  el.voicesList.removeAttribute("aria-busy");
  el.voicesList.textContent = "";

  if (filtered.length === 0) {
    el.voicesPagination.hidden = true;
    const empty = document.createElement("div");
    empty.className = "voices-empty";
    const msg = document.createElement("span");
    msg.textContent = tr("voices.emptyFiltered");
    empty.appendChild(msg);
    if (hasActiveFilters()) {
      const btnReset = document.createElement("button");
      btnReset.type = "button";
      btnReset.className = "btn btn-secondary btn-sm";
      btnReset.textContent = tr("voices.resetFilters");
      btnReset.addEventListener("click", resetFilters);
      empty.appendChild(btnReset);
    }
    el.voicesList.appendChild(empty);
    return;
  }

  const startIdx = showAll ? 0 : (state.page - 1) * state.pageSize;
  const pageItems = showAll ? filtered : filtered.slice(startIdx, startIdx + state.pageSize);

  el.voicesPagination.hidden = showAll || totalPages <= 1;
  el.voicesPageInfo.textContent = `${state.page} / ${totalPages}`;
  el.btnPagePrev.disabled = state.page <= 1;
  el.btnPageNext.disabled = state.page >= totalPages;

  for (const v of pageItems) {
    const isSelected = state.playgroundMode === "profile" && el.ttsVoice.value === v.name;
    const card = document.createElement("article");
    card.className =
      "voice-card" +
      (isSelected ? " is-selected" : "") +
      (v.deprecated ? " is-deprecated" : "");
    card.dataset.voiceName = v.name;

    const layout = document.createElement("div");
    layout.className = "voice-card-layout";

    const avatarBox = document.createElement("div");
    avatarBox.className = v.published ? "voice-avatar is-published" : "voice-avatar";
    if (v.avatar_url) {
      const img = document.createElement("img");
      img.src = appUrl(v.avatar_url);
      img.alt = v.display_name || v.name;
      avatarBox.appendChild(img);
    } else {
      const label = (v.display_name || v.name || "?").trim();
      const initials = document.createElement("span");
      initials.textContent = label.slice(0, 2).toUpperCase();
      avatarBox.appendChild(initials);
    }
    if (v.published) {
      const ribbon = document.createElement("span");
      ribbon.className = "voice-avatar-ribbon";
      ribbon.textContent = tr("voices.publishedBadge");
      avatarBox.appendChild(ribbon);
    }

    const body = document.createElement("div");
    body.className = "voice-card-body";

    const top = document.createElement("div");
    top.className = "voice-card-top";

    const titleRow = document.createElement("div");
    titleRow.className = "voice-title-row";

    const displayName = (v.display_name || "").trim();
    if (displayName) {
      const nameEl = document.createElement("span");
      nameEl.className = "voice-name";
      nameEl.textContent = displayName;
      titleRow.appendChild(nameEl);

      const idBadge = document.createElement("span");
      idBadge.className = "mono-badge";
      idBadge.textContent = v.name;
      titleRow.appendChild(idBadge);
    } else {
      const idOnly = document.createElement("span");
      idOnly.className = "mono-badge voice-id-only";
      idOnly.textContent = v.name;
      titleRow.appendChild(idOnly);
    }

    if (v.deprecated) {
      const depBadge = document.createElement("span");
      depBadge.className = "badge badge-warn";
      depBadge.textContent = tr("voices.deprecatedBadge");
      titleRow.appendChild(depBadge);
    }

    const topActions = document.createElement("div");
    topActions.className = "voice-top-actions";

    if (v.has_ref_audio) {
      const btnPlayRef = document.createElement("button");
      btnPlayRef.type = "button";
      btnPlayRef.dataset.refVoice = v.name;
      const isPlaying = state.refAudioVoice === v.name;
      setIconButton(
        btnPlayRef,
        isPlaying ? "stop" : "volume",
        isPlaying ? tr("voices.playStop") : tr("voices.playSample"),
        {
          className: "btn btn-secondary btn-icon voice-play-btn",
          pressed: isPlaying,
        }
      );
      btnPlayRef.addEventListener("click", () => playReferenceAudio(v.name));
      topActions.appendChild(btnPlayRef);
    }

    const btnFav = document.createElement("button");
    btnFav.type = "button";
    setIconButton(
      btnFav,
      v.favorite ? "starFilled" : "star",
      v.favorite ? tr("voices.favRemove") : tr("voices.favAdd"),
      {
        className: v.favorite
          ? "btn btn-secondary btn-icon btn-favorite is-favorite"
          : "btn btn-secondary btn-icon btn-favorite",
        pressed: Boolean(v.favorite),
        align: "right",
      }
    );
    btnFav.addEventListener("click", () => toggleFavoriteVoice(v.name));
    topActions.appendChild(btnFav);

    top.appendChild(titleRow);
    top.appendChild(topActions);
    body.appendChild(top);

    const metaRow = document.createElement("div");
    metaRow.className = "voice-meta-row";

    const gLabel = getGenderLabel(v.gender);
    if (gLabel) {
      const genderBadge = document.createElement("span");
      genderBadge.className =
        v.gender === "male"
          ? "badge badge-male"
          : v.gender === "female"
            ? "badge badge-female"
            : v.gender === "neutral"
              ? "badge badge-neutral"
              : "badge";
      genderBadge.textContent = gLabel;
      metaRow.appendChild(genderBadge);
    }

    const modeBadge = document.createElement("span");
    modeBadge.className = "badge badge-mode";
    modeBadge.textContent =
      v.mode === "clone"
        ? tr("mode.clone")
        : v.mode === "voice_design"
          ? "VoiceDesign"
          : tr("mode.custom_voice");
    metaRow.appendChild(modeBadge);

    if (v.mode === "custom_voice" && v.speaker) {
      const speakerBadge = document.createElement("span");
      speakerBadge.className = "badge badge-speaker";
      speakerBadge.textContent = v.speaker;
      metaRow.appendChild(speakerBadge);
    }

    const langBadge = document.createElement("span");
    langBadge.className = "badge badge-lang";
    langBadge.textContent = v.language;
    metaRow.appendChild(langBadge);

    if (!v.ready) {
      const readyBadge = document.createElement("span");
      readyBadge.className = "badge badge-err";
      readyBadge.textContent = tr("voices.needsSetup");
      if (v.error) readyBadge.title = v.error;
      metaRow.appendChild(readyBadge);
    }

    if (Array.isArray(v.tags)) {
      for (const tag of v.tags) {
        const tagBadge = document.createElement("span");
        tagBadge.className = "tag-badge";
        tagBadge.textContent = `#${tag}`;
        metaRow.appendChild(tagBadge);
      }
    }

    body.appendChild(metaRow);

    const bottomRow = document.createElement("div");
    bottomRow.className = "voice-card-bottom";

    if (v.description || v.error) {
      const desc = document.createElement("p");
      desc.className = "muted-text voice-desc";
      desc.textContent = v.error ? `${v.description ? v.description + " · " : ""}${v.error}` : v.description;
      bottomRow.appendChild(desc);
    }

    const actions = document.createElement("div");
    actions.className = "voice-actions";

    const btnUse = document.createElement("button");
    btnUse.type = "button";
    btnUse.dataset.selectVoice = v.name;
    setIconButton(
      btnUse,
      isSelected ? "ejectRight" : "loadLeft",
      isSelected ? tr("voices.selectedTest") : tr("voices.selectTest"),
      {
        className: isSelected ? "btn btn-accent-solid btn-icon" : "btn btn-secondary btn-icon",
        pressed: isSelected,
      }
    );
    btnUse.addEventListener("click", () => {
      if (state.playgroundMode === "profile" && el.ttsVoice.value === v.name) {
        setPlaygroundMode("design");
        return;
      }
      state.savedVoiceName = v.name;
      renderVoiceSelect(v.name);
      setPlaygroundMode("profile");
      if (v.language) {
        el.ttsLanguage.value = v.language;
        state.hasSavedLanguage = true;
        renderPresetChips();
        saveStudioPrefs();
      }
      el.ttsInput.focus();
    });
    actions.appendChild(btnUse);

    const btnApi = document.createElement("button");
    btnApi.type = "button";
    setIconButton(btnApi, "code", tr("voices.viewApi"), {
      className: "btn btn-secondary btn-icon",
    });
    btnApi.addEventListener("click", () => {
      el.apiVoiceSelect.value = v.name;
      renderApiSnippets();
      switchTab("api");
    });
    actions.appendChild(btnApi);

    const btnMore = document.createElement("button");
    btnMore.type = "button";
    btnMore.setAttribute("aria-haspopup", "menu");
    setIconButton(btnMore, "moreVertical", tr("voices.more"), {
      className: "btn btn-secondary btn-icon",
      align: "right",
    });
    btnMore.addEventListener("click", () => openVoiceCardMenu(v.name, btnMore));
    actions.appendChild(btnMore);

    bottomRow.appendChild(actions);
    body.appendChild(bottomRow);
    layout.appendChild(avatarBox);
    layout.appendChild(body);
    card.appendChild(layout);
    el.voicesList.appendChild(card);
  }
}

function syncRefPlayButtons() {
  for (const btn of el.voicesList.querySelectorAll("button[data-ref-voice]")) {
    const isPlaying = state.refAudioVoice === btn.dataset.refVoice;
    setIconButton(
      btn,
      isPlaying ? "stop" : "volume",
      isPlaying ? tr("voices.playStop") : tr("voices.playSample"),
      {
        className: "btn btn-secondary btn-icon voice-play-btn",
        pressed: isPlaying,
      }
    );
  }
}

function stopReferenceAudio() {
  if (state.refAudioPlayer) {
    state.refAudioPlayer.pause();
    state.refAudioPlayer.currentTime = 0;
    state.refAudioPlayer = null;
  }
  if (state.refAudioUrl) {
    URL.revokeObjectURL(state.refAudioUrl);
    state.refAudioUrl = null;
  }
  state.refAudioVoice = null;
  syncRefPlayButtons();
}

async function playReferenceAudio(name) {
  if (state.refAudioVoice === name) {
    stopReferenceAudio();
    return;
  }

  if (!el.audioPlayer.paused) {
    el.audioPlayer.pause();
  }
  stopReferenceAudio();
  state.refAudioVoice = name;
  syncRefPlayButtons();

  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/ref-audio`);
    if (state.refAudioVoice !== name) return;

    const blob = await resp.blob();
    if (state.refAudioVoice !== name) return;

    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    state.refAudioPlayer = audio;
    state.refAudioUrl = url;

    audio.addEventListener("ended", () => {
      if (state.refAudioPlayer === audio) stopReferenceAudio();
    });
    audio.addEventListener("error", () => {
      if (state.refAudioPlayer === audio) stopReferenceAudio();
    });

    await audio.play();
  } catch (err) {
    if (state.refAudioVoice === name) stopReferenceAudio();
    showToast(err.message, true);
  }
}

/* ---------- TTS Generation & Word-Timing Sync ---------- */
function stopSyncLoop() {
  if (state.rafId != null) {
    cancelAnimationFrame(state.rafId);
    state.rafId = null;
  }
}

function updateActiveWord() {
  const t = el.audioPlayer.currentTime;
  const tokens = el.wordTokens.querySelectorAll(".word-token");
  for (const token of tokens) {
    const start = Number(token.dataset.start);
    const end = Number(token.dataset.end);
    const active = t >= start && t <= end + 0.05;
    token.classList.toggle("is-active", active);
  }
}

function startSyncLoop() {
  stopSyncLoop();
  const tick = () => {
    updateActiveWord();
    if (!el.audioPlayer.paused && !el.audioPlayer.ended) {
      state.rafId = requestAnimationFrame(tick);
    }
  };
  state.rafId = requestAnimationFrame(tick);
}

function renderResultMeta(items) {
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

const CLONE_SIMILARITY_WARN_THRESHOLD = 0.65;

function buildSimilarityBadge(simRaw) {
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

function renderWordTokens(words) {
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

function syncSelectedVoiceCards() {
  const isProfile = state.playgroundMode === "profile";
  const selected = isProfile ? el.ttsVoice.value : "";
  for (const card of el.voicesList.querySelectorAll(".voice-card[data-voice-name]")) {
    const isSelected = Boolean(selected && card.dataset.voiceName === selected);
    card.classList.toggle("is-selected", isSelected);
    const btn = card.querySelector("button[data-select-voice]");
    if (btn) {
      setIconButton(
        btn,
        isSelected ? "ejectRight" : "loadLeft",
        isSelected ? tr("voices.selectedTest") : tr("voices.selectTest"),
        {
          className: isSelected ? "btn btn-accent-solid btn-icon" : "btn btn-secondary btn-icon",
          pressed: isSelected,
        }
      );
    }
  }
}

function syncPlaygroundClonePresetHint() {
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

function syncPlaygroundPausePresetHint() {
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

function syncPlaygroundLufsHint() {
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

function syncInstructionsAvailability() {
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

function setPlaygroundMode(mode, { persist = true, syncLangFromVoice = true } = {}) {
  const next = mode === "profile" ? "profile" : "design";
  state.playgroundMode = next;
  const isDesign = next === "design";

  el.pgTabDesign.setAttribute("aria-selected", String(isDesign));
  el.pgTabProfile.setAttribute("aria-selected", String(!isDesign));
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

function clearGenerationResult() {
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

async function trackStudioJob(initialJob, meta, { autoplay = true } = {}) {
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
      showToast(tr("liveJobs.cancelled"));
      return;
    }

    if (job.status === "error" || !job.result) {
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

async function resumeActiveJobIfAny() {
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

async function handleGenerateSubmit(e) {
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
function syncVoiceModeSections() {
  const isClone = el.vfModeClone.checked;
  el.vfCustomSection.hidden = isClone;
  el.vfCloneSection.hidden = !isClone;
}

function resetPendingAvatar() {
  state.pendingAvatarFile = null;
  state.pendingAvatarRemove = false;
  if (state.pendingAvatarPreviewUrl) {
    URL.revokeObjectURL(state.pendingAvatarPreviewUrl);
    state.pendingAvatarPreviewUrl = null;
  }
  el.vfAvatarFile.value = "";
}

function updateAvatarPreview(url, fallbackText) {
  const label = (fallbackText || "?").trim();
  el.vfAvatarFallback.textContent = label ? label.slice(0, 2).toUpperCase() : "?";
  if (url) {
    el.vfAvatarImg.src = appUrl(url);
    el.vfAvatarImg.hidden = false;
    el.vfAvatarFallback.hidden = true;
    if (el.vfAvatarDropHint) el.vfAvatarDropHint.hidden = true;
    el.vfAvatarPreview?.classList.add("has-image");
    el.btnRemoveAvatar.hidden = false;
  } else {
    el.vfAvatarImg.hidden = true;
    el.vfAvatarImg.removeAttribute("src");
    el.vfAvatarFallback.hidden = false;
    if (el.vfAvatarDropHint) el.vfAvatarDropHint.hidden = false;
    el.vfAvatarPreview?.classList.remove("has-image");
    el.btnRemoveAvatar.hidden = true;
  }
}

async function processAvatarFile(file) {
  if (!file) throw new Error(tr("voiceModal.avatarInvalidType"));
  const mime = (file.type || "").toLowerCase();
  const extMatch = (file.name || "").toLowerCase().match(/\.([a-z0-9]+)$/);
  const ext = extMatch ? extMatch[1] : "";
  const isGif = mime === "image/gif" || ext === "gif";
  const isAllowed =
    isGif ||
    ["image/png", "image/jpeg", "image/webp"].includes(mime) ||
    ["png", "jpg", "jpeg", "webp"].includes(ext);
  if (!isAllowed) {
    throw new Error(tr("voiceModal.avatarInvalidType"));
  }

  const maxBytes = 5 * 1024 * 1024;
  if (isGif) {
    if (file.size > maxBytes) throw new Error(tr("voiceModal.avatarTooLarge"));
    return file;
  }

  let bitmap = null;
  let tempUrl = null;
  try {
    let source = null;
    let width = 0;
    let height = 0;
    if (typeof createImageBitmap === "function") {
      bitmap = await createImageBitmap(file);
      source = bitmap;
      width = bitmap.width;
      height = bitmap.height;
    } else {
      tempUrl = URL.createObjectURL(file);
      const img = await new Promise((resolve, reject) => {
        const elImg = new Image();
        elImg.onload = () => resolve(elImg);
        elImg.onerror = () => reject(new Error("decode failed"));
        elImg.src = tempUrl;
      });
      source = img;
      width = img.naturalWidth || img.width;
      height = img.naturalHeight || img.height;
    }

    if (!width || !height) {
      throw new Error("invalid image dimensions");
    }

    const side = Math.min(width, height);
    const sx = Math.floor((width - side) / 2);
    const sy = Math.floor((height - side) / 2);
    const outSize = Math.min(side, 256);

    const canvas = document.createElement("canvas");
    canvas.width = outSize;
    canvas.height = outSize;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("canvas unavailable");
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(source, sx, sy, side, side, 0, 0, outSize, outSize);

    let outBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/webp", 0.9));
    let outExt = ".webp";
    if (!outBlob || outBlob.type !== "image/webp") {
      outBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
      outExt = ".png";
    }
    if (!outBlob) throw new Error("encode failed");
    if (outBlob.size > maxBytes) {
      throw new Error(tr("voiceModal.avatarTooLarge"));
    }

    const baseName = (file.name || "avatar").replace(/\.[^.]+$/, "") || "avatar";
    return new File([outBlob], `${baseName}${outExt}`, { type: outBlob.type });
  } finally {
    if (bitmap && typeof bitmap.close === "function") bitmap.close();
    if (tempUrl) URL.revokeObjectURL(tempUrl);
  }
}

async function handleAvatarFileSelection(file) {
  if (!file) return;
  try {
    const processed = await processAvatarFile(file);
    resetPendingAvatar();
    state.pendingAvatarFile = processed;
    state.pendingAvatarPreviewUrl = URL.createObjectURL(processed);
    updateAvatarPreview(
      state.pendingAvatarPreviewUrl,
      el.vfDisplayName.value || el.vfName.value || "?"
    );
  } catch (err) {
    const msg = err?.message || String(err);
    const known =
      msg === tr("voiceModal.avatarInvalidType") || msg === tr("voiceModal.avatarTooLarge");
    showToast(known ? msg : tr("voiceModal.avatarProcessFailed", { msg }), true);
  }
}

function resetPendingRefAudio() {
  state.pendingRefFile = null;
  if (state.pendingRefPreviewUrl) {
    URL.revokeObjectURL(state.pendingRefPreviewUrl);
    state.pendingRefPreviewUrl = null;
  }
  el.vfRefFile.value = "";
  el.vfRefPreview.hidden = true;
  el.vfRefPreview.removeAttribute("src");
  el.btnAutoTranscribe.disabled = true;

  state.trimEnabled = false;
  state.trimAudioBlob = null;
  state.trimDuration = 0;
  state.trimPeaks = null;
  state.trimPreviewStopAt = null;
  el.vfTrimSection.hidden = true;
  el.btnToggleTrim.disabled = true;
  el.btnToggleTrim.setAttribute("aria-pressed", "false");
}

function setVoiceDialogMode(dialogMode) {
  const isEdit = dialogMode === "edit";
  el.voiceForm.dataset.mode = dialogMode;

  el.vfName.disabled = isEdit;
  el.vfLanguage.disabled = isEdit;
  el.vfModeClone.disabled = isEdit;
  el.vfModeCustom.disabled = isEdit;
  el.vfSpeaker.disabled = isEdit;
  el.vfRefText.disabled = isEdit;

  el.btnRefFileLabel.hidden = isEdit;
  el.btnRecordToggle.hidden = isEdit;
  el.btnAutoTranscribe.hidden = isEdit;
  el.btnToggleTrim.hidden = isEdit;

  if (isEdit) {
    el.vfImmutableNote.textContent = tr("voiceModal.immutableNote");
    el.vfImmutableNote.hidden = false;
  } else {
    el.vfImmutableNote.textContent = "";
    el.vfImmutableNote.hidden = true;
  }
}

function stopMicRecording() {
  if (state.recordingTimer) {
    clearInterval(state.recordingTimer);
    state.recordingTimer = null;
  }
  if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
    state.mediaRecorder.stop();
  }
  el.recDot.classList.remove("is-recording");
  el.recLabel.hidden = true;
  el.recLabel.textContent = "";
  el.btnRecordToggle.dataset.tooltip = tr("voiceModal.recordMic");
  el.btnRecordToggle.setAttribute("aria-label", tr("voiceModal.recordMic"));
}

async function openVoiceDialog(editName = null) {
  resetPendingRefAudio();
  resetPendingAvatar();
  stopMicRecording();
  el.voiceForm.reset();
  state.editingVoiceName = editName;

  if (editName) {
    setVoiceDialogMode("edit");
    try {
      const resp = await apiFetch(`admin/voices/${encodeURIComponent(editName)}`);
      const v = await resp.json();
      el.voiceDialogTitle.textContent = tr("voiceModal.editTitle", {
        name: v.display_name || v.name,
      });
      el.vfDisplayName.value = v.display_name || "";
      el.vfName.value = v.name;
      el.vfName.placeholder = tr("voiceModal.idPlaceholder");
      el.vfGender.value = v.gender || "";
      el.vfLanguage.value = v.language || state.defaultLanguage || "English";
      el.vfDescription.value = v.description || "";
      el.vfTags.value = Array.isArray(v.tags) ? v.tags.join(", ") : "";
      el.vfModeCustom.checked = v.mode === "custom_voice";
      el.vfModeClone.checked = v.mode !== "custom_voice";
      el.vfSpeaker.value = v.mode === "custom_voice" ? v.speaker || "Sohee" : "Sohee";
      el.vfInstruct.value = v.mode === "custom_voice" ? v.instruct || "" : "";
      el.vfRefText.value = v.ref_text || "";
      if (el.vfClonePreset) {
        el.vfClonePreset.value = v.sampling_preset || "";
      }
      if (el.vfPausePreset) {
        el.vfPausePreset.value = v.pause_preset || "";
      }
      if (el.vfTargetLufs) {
        el.vfTargetLufs.value = v.target_lufs != null ? String(v.target_lufs) : "";
      }
      el.vfRefAudioPath.value = v.ref_audio || "";
      el.vfAvatarPath.value = v.avatar || "";
      el.vfRefStatus.textContent = v.has_ref_audio
        ? tr("voiceModal.refSavedImmutable")
        : tr("voiceModal.refNone");
      updateAvatarPreview(v.avatar_url || null, v.display_name || v.name);
      if (v.has_ref_audio) {
        el.btnAutoTranscribe.disabled = false;
        el.vfRefPreview.src = appUrl(`admin/voices/${encodeURIComponent(editName)}/ref-audio?v=${Date.now()}`);
        el.vfRefPreview.hidden = false;
      }
    } catch (err) {
      showToast(err.message, true);
      return;
    }
  } else {
    setVoiceDialogMode("create");
    el.voiceDialogTitle.textContent = tr("voiceModal.addTitle");
    el.vfName.placeholder = tr("voiceModal.idPlaceholder");
    el.vfDisplayName.value = "";
    el.vfModeClone.checked = true;
    el.vfGender.value = "female";
    el.vfLanguage.value = state.defaultLanguage || "English";
    el.vfSpeaker.value = "Sohee";
    if (el.vfClonePreset) el.vfClonePreset.value = "";
    if (el.vfPausePreset) el.vfPausePreset.value = "";
    if (el.vfTargetLufs) el.vfTargetLufs.value = "";
    el.vfRefAudioPath.value = "";
    el.vfAvatarPath.value = "";
    el.vfRefStatus.textContent = tr("voiceModal.refNone");
    updateAvatarPreview(null, "?");
  }

  syncVoiceModeSections();
  syncLoudnessInputsState();
  el.voiceDialog.showModal();
}

function resetDuplicateDialogState() {
  if (state.dupPreviewUrl) {
    URL.revokeObjectURL(state.dupPreviewUrl);
    state.dupPreviewUrl = null;
  }
  state.dupSourceVoice = null;
  state.dupAudioBlob = null;
  state.dupDuration = 0;
  state.dupPeaks = null;
  state.dupPreviewStopAt = null;
  state.dupActiveHandle = null;
  el.dupRefPreview.removeAttribute("src");
  el.dupRefPreview.load();
}

const VOICE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$/;

function suggestCopyVoiceId(baseName) {
  const existing = new Set(state.voices.map((v) => v.name.toLowerCase()));
  const rawBase = String(baseName || "voice");
  let candidate = `${rawBase.slice(0, 42)}_clone`;
  let idx = 2;
  while (existing.has(candidate.toLowerCase())) {
    const suffix = `_clone_${idx}`;
    candidate = `${rawBase.slice(0, 48 - suffix.length)}${suffix}`;
    idx += 1;
  }
  return candidate;
}

function syncDupNewNameValidity() {
  const raw = el.dupNewName.value.trim();
  if (!raw) {
    el.dupNewName.setCustomValidity("");
    el.dupIdStatus.textContent = tr("dup.idRequired");
    el.dupIdStatus.className = "mono-badge badge-err";
    return;
  }
  if (!VOICE_ID_RE.test(raw)) {
    el.dupNewName.setCustomValidity("");
    el.dupIdStatus.textContent = tr("dup.idInvalid");
    el.dupIdStatus.className = "mono-badge badge-err";
    return;
  }
  if (state.voices.some((v) => v.name.toLowerCase() === raw.toLowerCase())) {
    el.dupNewName.setCustomValidity(tr("dup.idInUseValidity"));
    el.dupIdStatus.textContent = tr("dup.idInUse");
    el.dupIdStatus.className = "mono-badge badge-err";
    return;
  }
  el.dupNewName.setCustomValidity("");
  el.dupIdStatus.textContent = tr("dup.idAvailable");
  el.dupIdStatus.className = "mono-badge badge-ok";
}

async function openDuplicateVoiceDialog(sourceName) {
  resetDuplicateDialogState();
  el.duplicateForm.reset();

  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(sourceName)}`);
    const v = await resp.json();
    state.dupSourceVoice = v;

    const suggestedId = suggestCopyVoiceId(v.name);
    el.dupDialogTitle.textContent = tr("dup.titleNamed", { name: v.display_name || v.name });
    el.dupNewName.value = suggestedId;
    el.dupNewName.placeholder = tr("dup.idPlaceholder", { id: suggestedId });
    syncDupNewNameValidity();

    el.dupSourceBadges.innerHTML = "";
    const badges = [
      { cls: "mono-badge", text: tr("dup.sourceBadge", { name: v.name }) },
      { cls: "chip-badge", text: v.mode === "custom_voice" ? "CustomVoice" : tr("mode.clone") },
      { cls: "chip-badge", text: v.language || state.defaultLanguage || "English" },
    ];
    if (v.mode === "custom_voice" && v.speaker) {
      badges.push({ cls: "chip-badge", text: tr("dup.speakerBadge", { speaker: v.speaker }) });
    }
    for (const b of badges) {
      const span = document.createElement("span");
      span.className = b.cls;
      span.textContent = b.text;
      el.dupSourceBadges.appendChild(span);
    }

    el.dupEnableTrim.checked = false;
    el.dupTrimBox.hidden = true;
    el.dupAutoTranscribe.checked = true;
    el.dupRefTextWrap.hidden = true;
    el.dupRefText.value = v.ref_text || "";

    if (v.mode === "clone" && v.has_ref_audio) {
      el.dupCloneSection.hidden = false;
      el.dupCustomSection.hidden = true;
      el.dupRefStatus.textContent = tr("dup.keepOriginal");

      const refResp = await apiFetch(`admin/voices/${encodeURIComponent(sourceName)}/ref-audio`);
      const refBlob = await refResp.blob();
      state.dupAudioBlob = refBlob;
      state.dupPreviewUrl = URL.createObjectURL(refBlob);
      el.dupRefPreview.src = state.dupPreviewUrl;
    } else if (v.mode === "custom_voice") {
      el.dupCloneSection.hidden = true;
      el.dupCustomSection.hidden = false;
      el.dupInstruct.value = v.instruct || "";
    } else {
      el.dupCloneSection.hidden = true;
      el.dupCustomSection.hidden = true;
    }

    el.duplicateDialog.showModal();
    el.dupNewName.focus();
    const selStart = suggestedId.startsWith(v.name) ? v.name.length : 0;
    el.dupNewName.setSelectionRange(selStart, suggestedId.length);
  } catch (err) {
    showToast(tr("dup.loadFailed", { msg: err.message }), true);
  }
}

function resetSaveCloneDialogState() {
  if (state.scPreviewUrl) {
    URL.revokeObjectURL(state.scPreviewUrl);
    state.scPreviewUrl = null;
  }
  state.scMeta = null;
  state.scAudioBlob = null;
  state.scDuration = 0;
  state.scPeaks = null;
  state.scPreviewStopAt = null;
  state.scActiveHandle = null;
  el.scRefPreview.removeAttribute("src");
  el.scRefPreview.load();
}

function syncScNameValidity() {
  const raw = el.scName.value.trim();
  if (!raw) {
    el.scName.setCustomValidity("");
    el.scIdStatus.textContent = tr("dup.idRequired");
    el.scIdStatus.className = "mono-badge badge-err";
    return;
  }
  if (!VOICE_ID_RE.test(raw)) {
    el.scName.setCustomValidity("");
    el.scIdStatus.textContent = tr("dup.idInvalid");
    el.scIdStatus.className = "mono-badge badge-err";
    return;
  }
  if (state.voices.some((v) => v.name.toLowerCase() === raw.toLowerCase())) {
    el.scName.setCustomValidity(tr("dup.idInUseValidity"));
    el.scIdStatus.textContent = tr("dup.idInUse");
    el.scIdStatus.className = "mono-badge badge-err";
    return;
  }
  el.scName.setCustomValidity("");
  el.scIdStatus.textContent = tr("dup.idAvailable");
  el.scIdStatus.className = "mono-badge badge-ok";
}

async function openSaveAsCloneDialog() {
  if (!state.lastGeneratedBlob) return;
  resetSaveCloneDialogState();
  el.saveCloneForm.reset();

  const meta = {
    gender: state.lastGeneratedGender || "",
    language: state.lastGeneratedLanguage || state.defaultLanguage || "English",
    text: state.lastGeneratedText || "",
    format: state.lastGeneratedFormat || "mp3",
    instructions: state.lastGeneratedInstructions || "",
    sourceLabel: state.lastGeneratedSourceLabel || "",
  };
  state.scMeta = meta;
  state.scAudioBlob = state.lastGeneratedBlob;

  el.scSourceBadges.innerHTML = "";
  const badges = [
    { cls: "chip-badge", text: tr("mode.clone") },
    { cls: "chip-badge", text: getGenderLabel(meta.gender) || tr("gender.unspecified") },
    { cls: "chip-badge", text: meta.language },
  ];
  if (meta.sourceLabel) {
    badges.push({ cls: "mono-badge", text: tr("sc.sourceBadge", { source: meta.sourceLabel }) });
  }
  for (const b of badges) {
    const span = document.createElement("span");
    span.className = b.cls;
    span.textContent = b.text;
    el.scSourceBadges.appendChild(span);
  }

  el.scName.value = "";
  el.scDisplayName.value = "";
  el.scDescription.value = meta.instructions || "";
  el.scTags.value = "";
  syncScNameValidity();

  el.scRefStatus.textContent = tr("dup.keepOriginal");
  el.scScriptPreview.value = meta.text;
  el.scScriptPreviewWrap.hidden = false;
  el.scEnableTrim.checked = false;
  el.scTrimBox.hidden = true;
  el.scAutoTranscribe.checked = true;
  el.scRefTextWrap.hidden = true;
  el.scRefText.value = meta.text;

  state.scPreviewUrl = URL.createObjectURL(state.scAudioBlob);
  el.scRefPreview.src = state.scPreviewUrl;

  el.saveCloneDialog.showModal();
  el.scName.focus();
}

async function openVoiceDialogFromHistory(item) {
  await selectHistoryItem(item, { autoplay: false });
  await openSaveAsCloneDialog();
}

function setPendingRefBlob(blob, filename) {
  resetPendingRefAudio();
  state.pendingRefFile = new File([blob], filename, { type: blob.type || "audio/webm" });
  state.trimAudioBlob = blob;
  state.pendingRefPreviewUrl = URL.createObjectURL(blob);
  el.vfRefPreview.src = state.pendingRefPreviewUrl;
  el.vfRefPreview.hidden = false;
  el.vfRefStatus.textContent = tr("voiceModal.refPending", { filename });
  el.btnAutoTranscribe.disabled = false;
  el.btnToggleTrim.disabled = false;
}

async function toggleMicRecording() {
  if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
    stopMicRecording();
    return;
  }

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast(tr("voiceModal.micUnsupported"), true);
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.recordingChunks = [];
    const recorder = new MediaRecorder(stream);
    state.mediaRecorder = recorder;

    recorder.addEventListener("dataavailable", (ev) => {
      if (ev.data.size > 0) state.recordingChunks.push(ev.data);
    });

    recorder.addEventListener("stop", () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(state.recordingChunks, { type: recorder.mimeType || "audio/webm" });
      setPendingRefBlob(blob, "mic-recording.webm");
    });

    recorder.start();
    state.recordingSeconds = 0;
    el.recDot.classList.add("is-recording");
    el.recLabel.hidden = false;
    el.recLabel.textContent = "0s";
    el.btnRecordToggle.dataset.tooltip = tr("voiceModal.stopRecord");
    el.btnRecordToggle.setAttribute("aria-label", tr("voiceModal.stopRecord"));
    state.recordingTimer = setInterval(() => {
      state.recordingSeconds += 1;
      el.recLabel.textContent = `${state.recordingSeconds}s`;
    }, 1000);
  } catch (err) {
    showToast(tr("voiceModal.micFailed", { msg: err.message }), true);
  }
}

async function handleAutoTranscribe() {
  el.btnAutoTranscribe.disabled = true;
  setIconButton(el.btnAutoTranscribe, "loader", tr("voiceModal.transcribing"));

  try {
    let audioBlob = state.pendingRefFile || state.trimAudioBlob;
    let filename = state.pendingRefFile ? state.pendingRefFile.name : "ref.wav";

    if (!audioBlob && el.vfName.value.trim()) {
      const refResp = await apiFetch(
        `admin/voices/${encodeURIComponent(el.vfName.value.trim())}/ref-audio`
      );
      audioBlob = await refResp.blob();
    }
    if (!audioBlob) {
      throw new Error(tr("voiceModal.transcribeNeedAudio"));
    }

    const fd = new FormData();
    fd.append("file", audioBlob, filename);
    if (el.vfLanguage.value) fd.append("language", el.vfLanguage.value);
    if (state.trimEnabled) {
      fd.append("start_sec", String(Number(el.vfTrimStart.value)));
      fd.append("end_sec", String(Number(el.vfTrimEnd.value)));
    }

    const resp = await apiFetch("admin/transcribe", { method: "POST", body: fd });
    const data = await resp.json();
    el.vfRefText.value = data.text || "";
    showToast(tr("voiceModal.transcribeDone", { dur: data.duration_sec.toFixed(1) }));
  } catch (err) {
    showToast(err.message, true);
  } finally {
    el.btnAutoTranscribe.disabled = false;
    setIconButton(el.btnAutoTranscribe, "sparkles", tr("voiceModal.transcribe"));
  }
}

async function handleSaveVoice(e) {
  e.preventDefault();
  if (!el.voiceForm.reportValidity()) return;

  const name = el.vfName.value.trim();
  const mode = el.vfModeClone.checked ? "clone" : "custom_voice";
  if (!state.editingVoiceName && state.voices.some((v) => v.name.toLowerCase() === name.toLowerCase())) {
    showToast(tr("voiceModal.idExists", { name }), true);
    el.vfName.focus();
    return;
  }
  if (!state.editingVoiceName && mode === "clone" && state.trimEnabled) {
    const s = Number(el.vfTrimStart.value);
    const endVal = Number(el.vfTrimEnd.value);
    if (!(endVal - s >= 0.5)) {
      showToast(tr("voiceModal.trimMin"), true);
      return;
    }
  }
  el.btnSaveVoice.disabled = true;

  try {
    let refAudioPath = el.vfRefAudioPath.value.trim() || null;

    const instructVal = mode === "custom_voice" ? el.vfInstruct.value.trim() || null : null;
    const speakerVal = mode === "custom_voice" ? el.vfSpeaker.value : null;
    const usesRefAudio = mode === "clone";
    const parsedTags = el.vfTags.value
      .split(",")
      .map((s) => s.trim().replace(/^#/, ""))
      .filter(Boolean);

    const rawVfLufs = el.vfTargetLufs?.value?.trim();
    const parsedVfLufs = rawVfLufs ? Number(rawVfLufs) : null;
    const payload = {
      name,
      display_name: el.vfDisplayName.value.trim(),
      mode,
      gender: el.vfGender.value || null,
      language: el.vfLanguage.value,
      description: el.vfDescription.value.trim(),
      tags: parsedTags,
      speaker: speakerVal,
      instruct: instructVal,
      ref_audio: usesRefAudio ? refAudioPath : null,
      ref_text: usesRefAudio ? el.vfRefText.value.trim() || null : null,
      sampling_preset: el.vfClonePreset?.value || null,
      pause_preset: el.vfPausePreset?.value || null,
      target_lufs: parsedVfLufs !== null && Number.isFinite(parsedVfLufs) ? parsedVfLufs : null,
      avatar: state.pendingAvatarRemove ? null : el.vfAvatarPath.value.trim() || null,
    };

    const wasSelectedInPlayground =
      state.editingVoiceName && el.ttsVoice.value === state.editingVoiceName;

    const trimUploadFile =
      state.pendingRefFile ||
      (state.trimEnabled && state.trimAudioBlob
        ? new File([state.trimAudioBlob], "ref.wav", { type: state.trimAudioBlob.type || "audio/wav" })
        : null);

    if (state.editingVoiceName) {
      await apiFetch(`admin/voices/${encodeURIComponent(state.editingVoiceName)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      if (usesRefAudio && trimUploadFile) {
        const fd = new FormData();
        fd.append("file", trimUploadFile, trimUploadFile.name);
        fd.append("auto_transcribe", "false");
        if (state.trimEnabled) {
          fd.append("start_sec", String(Number(el.vfTrimStart.value)));
          fd.append("end_sec", String(Number(el.vfTrimEnd.value)));
        }
        const upResp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/ref-audio`, {
          method: "POST",
          body: fd,
        });
        const upData = await upResp.json();
        payload.ref_audio = upData.ref_audio;
      }

      await apiFetch("admin/voices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }

    if (state.pendingAvatarFile) {
      const avFd = new FormData();
      avFd.append("file", state.pendingAvatarFile, state.pendingAvatarFile.name);
      await apiFetch(`admin/voices/${encodeURIComponent(name)}/avatar`, {
        method: "POST",
        body: avFd,
      });
    } else if (state.pendingAvatarRemove) {
      await apiFetch(`admin/voices/${encodeURIComponent(name)}/avatar`, {
        method: "DELETE",
      }).catch(() => {});
    }

    el.voiceDialog.close();
    showToast(tr("voiceModal.saved", { name }));
    await loadVoices();
    if (wasSelectedInPlayground) {
      el.ttsVoice.value = name;
    }
    await refreshHealth();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    el.btnSaveVoice.disabled = false;
  }
}

/* ---------- Delete Voice Dialog ---------- */
function openDeleteDialog(name) {
  state.pendingDeleteVoice = name;
  el.deleteDesc.textContent = tr("delete.confirm", { name });
  el.deleteDialog.showModal();
}

el.deleteDialog.addEventListener("close", async () => {
  const action = el.deleteDialog.returnValue;
  el.deleteDialog.returnValue = "";
  const target = state.pendingDeleteVoice;
  state.pendingDeleteVoice = null;

  if (action !== "confirm" || !target) return;
  try {
    await apiFetch(`admin/voices/${encodeURIComponent(target)}`, {
      method: "DELETE",
    });
    showToast(tr("delete.done", { name: target }));
    await loadVoices();
  } catch (err) {
    showToast(err.message, true);
  }
});

/* ---------- Tab Switching & Studio Collapse ---------- */
const TAB_PATHS = {
  studio: "",
  history: "history",
  api: "api",
  settings: "settings",
};

function tabFromLocation() {
  const path = getRelativeAppPath(location.pathname);
  if (path === "/history") return "history";
  if (path === "/api") return "api";
  if (path === "/settings") return "settings";
  if (path === "/studio" || path === "/") {
    const hash = (location.hash || "").replace(/^#/, "");
    if (["history", "api", "settings"].includes(hash)) return hash;
    return "studio";
  }
  return "studio";
}

function switchTab(tabName, { push = true } = {}) {
  const valid = ["studio", "history", "api", "settings"].includes(tabName) ? tabName : "studio";
  state.activeTab = valid;
  document.body.dataset.activeTab = valid;
  if (valid !== "studio" && state.resultDrawerOpen) {
    setResultDrawerOpen(false);
  }
  if (valid !== "history" && el.histTabAudio && !el.histTabAudio.paused) {
    el.histTabAudio.pause();
  }

  const tabs = [
    ["studio", el.tabBtnStudio, el.panelStudio],
    ["history", el.tabBtnHistory, el.panelHistory],
    ["api", el.tabBtnApi, el.panelApi],
    ["settings", el.tabBtnSettings, el.panelSettings],
  ];
  for (const [key, btn, panel] of tabs) {
    if (!btn || !panel) continue;
    const active = key === valid;
    btn.setAttribute("aria-selected", String(active));
    panel.hidden = !active;
  }

  const targetPath = appUrl(TAB_PATHS[valid]);
  if (push && location.pathname !== targetPath) {
    history.pushState({ tab: valid }, "", targetPath);
  } else if (!push && (location.pathname !== targetPath || location.hash)) {
    history.replaceState({ tab: valid }, "", targetPath);
  }

  if (valid === "studio") {
    syncGenerateButtonState();
  } else if (valid === "history") {
    syncHistoryVoiceOptions();
    loadLiveJobs();
    loadHistoryTab();
  } else if (valid === "api") {
    renderApiSnippets();
    loadCatalogPreview();
  } else if (valid === "settings") {
    loadRuntimeSettings();
    refreshActivity();
  }
}

function syncStudioPanels() {
  el.studioWorkspace.dataset.profiles = state.profilesOpen ? "open" : "collapsed";
  if (el.studioColRightWrap) {
    el.studioColRightWrap.inert = !state.profilesOpen;
  }
  el.btnExpandRight.setAttribute("aria-expanded", String(state.profilesOpen));
  const label = state.profilesOpen ? tr("rail.collapseProfiles") : tr("rail.expandProfiles");
  el.btnExpandRight.dataset.tooltip = label;
  el.btnExpandRight.setAttribute("aria-label", label);
}

function syncLogPanel() {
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

function setResultDrawerOpen(open) {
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
async function loadHistory({ prefetched = null } = {}) {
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

function formatHistoryTime(isoStr) {
  try {
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return "";
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    const ss = String(d.getSeconds()).padStart(2, "0");
    return `${mm}-${dd} ${hh}:${mi}:${ss}`;
  } catch (_) {
    return "";
  }
}

async function selectHistoryItem(item, { autoplay = true } = {}) {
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

function loadHistoryIntoPlayground(item) {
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

async function deleteHistoryItem(itemId) {
  try {
    await apiFetch(`admin/history/${encodeURIComponent(itemId)}`, { method: "DELETE" });
    if (state.activeHistoryId === itemId) state.activeHistoryId = null;
    await loadHistory();
  } catch (err) {
    showToast(err.message, true);
  }
}

async function clearAllHistory() {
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
function syncHistoryVoiceOptions() {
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

function getSourceLabel(source) {
  if (source === "api") return tr("historyTab.sourceApi");
  if (source === "mcp") return tr("historyTab.sourceMcp");
  return tr("historyTab.sourceStudio");
}

function closeHistoryTabPlayer() {
  if (el.histTabAudio) {
    el.histTabAudio.pause();
    el.histTabAudio.removeAttribute("src");
    el.histTabAudio.load();
  }
  if (el.histTabPlayerBar) el.histTabPlayerBar.hidden = true;
  state.historyTab.playingId = null;
  renderHistoryTab();
}

function playHistoryTabItem(item) {
  if (!el.histTabAudio || !el.histTabPlayerBar || !el.histTabPlayerMeta) return;
  state.historyTab.playingId = item.id;
  el.histTabPlayerBar.hidden = false;
  el.histTabPlayerMeta.textContent = `[${getSourceLabel(item.source)}] ${item.voice_label || item.voice} · ${formatHistoryTime(item.created_at) || "-"} · ${Number(item.duration_sec || 0).toFixed(1)}s`;
  el.histTabAudio.src = appUrl(item.audio_url);
  el.histTabAudio.play().catch(() => {});
  renderHistoryTab();
}

async function downloadHistoryTimings(item) {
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

async function deleteHistoryTabItem(itemId) {
  try {
    await apiFetch(`admin/history/${encodeURIComponent(itemId)}`, { method: "DELETE" });
    if (state.activeHistoryId === itemId) state.activeHistoryId = null;
    if (state.historyTab.playingId === itemId) closeHistoryTabPlayer();
    await Promise.all([loadHistoryTab(), loadHistory()]);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function clearHistoryTab() {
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

function createLiveJobRow(job) {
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

function patchLiveJobRow(row, job) {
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

function renderLiveJobs(runningCount = 0, queuedCount = 0) {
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

async function loadLiveJobs() {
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

async function cancelJobById(jobId) {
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

async function loadHistoryTab() {
  const ht = state.historyTab;
  const params = new URLSearchParams();
  params.set("limit", String(ht.pageSize));
  params.set("offset", String((ht.page - 1) * ht.pageSize));
  if (ht.source) params.set("source", ht.source);
  if (ht.q.trim()) params.set("q", ht.q.trim());
  if (ht.voice) params.set("voice", ht.voice);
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

function renderHistoryTab() {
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
      btn.classList.toggle("is-active", src === ht.source);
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
      const row = document.createElement("tr");
      if (item.id === ht.playingId) row.classList.add("is-playing");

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
      tdText.appendChild(previewBtn);
      row.appendChild(tdText);

      const tdAudio = document.createElement("td");
      tdAudio.className = "history-audio-cell";
      const audioMeta = document.createElement("div");
      audioMeta.className = "history-audio-meta";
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
      btnPlay.addEventListener("click", () => playHistoryTabItem(item));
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
      btnPin.addEventListener("click", () => openVoiceDialogFromHistory(item));
      actions.appendChild(btnPin);

      const linkDownload = document.createElement("a");
      linkDownload.className = "btn btn-secondary btn-icon";
      linkDownload.href = appUrl(item.audio_url);
      linkDownload.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
      linkDownload.innerHTML = ICONS.fileAudio;
      linkDownload.dataset.tooltip = tr("result.downloadAudio");
      linkDownload.setAttribute("aria-label", tr("result.downloadAudio"));
      actions.appendChild(linkDownload);

      const btnDownTimings = document.createElement("button");
      btnDownTimings.type = "button";
      setIconButton(btnDownTimings, "fileJson", tr("result.downloadTimings"), {
        className: "btn btn-secondary btn-icon",
      });
      btnDownTimings.disabled = !item.has_timings;
      btnDownTimings.addEventListener("click", () => {
        if (item.has_timings) downloadHistoryTimings(item);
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

function _bindHistoryDetailControls() {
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

async function openHistoryDetailDialog(item) {
  const dialog = document.getElementById("history-detail-dialog");
  if (!dialog) return;
  _bindHistoryDetailControls();
  _historyDetailOpener =
    document.activeElement instanceof HTMLElement ? document.activeElement : null;
  _historyDetailItem = item;

  const badgesEl = document.getElementById("hd-badges");
  const audioEl = document.getElementById("hd-audio");
  const metaGrid = document.getElementById("hd-meta-grid");
  const textEl = document.getElementById("hd-text");
  const instructSec = document.getElementById("hd-instruct-section");
  const instructEl = document.getElementById("hd-instruct");
  const paramsEl = document.getElementById("hd-params");
  const timingsSec = document.getElementById("hd-timings-section");
  const timingsWords = document.getElementById("hd-timings-words");
  const dlLink = document.getElementById("btn-hd-download");
  const timingsDlBtn = document.getElementById("btn-hd-timings-dl");

  if (badgesEl) {
    badgesEl.textContent = "";
    const srcKey = ["studio", "api", "mcp"].includes(item.source) ? item.source : "studio";
    const srcBadge = document.createElement("span");
    srcBadge.className = `mono-badge source-badge-${srcKey}`;
    srcBadge.textContent = getSourceLabel(srcKey);
    badgesEl.appendChild(srcBadge);

    if (item.has_timings) {
      const timBadge = document.createElement("span");
      timBadge.className = "badge badge-accent";
      timBadge.textContent = tr("historyTab.timingsBadge");
      badgesEl.appendChild(timBadge);
    }
  }

  if (audioEl) {
    audioEl.src = appUrl(item.audio_url);
    audioEl.load();
  }

  if (metaGrid) {
    metaGrid.textContent = "";
    const simBadgeInfo = buildSimilarityBadge(item.speaker_similarity);
    const metaRows = [
      [tr("historyDetail.metaTime"), formatHistoryTime(item.created_at) || "-"],
      [tr("historyDetail.metaSource"), getSourceLabel(item.source || "studio")],
      [tr("historyDetail.metaVoice"), item.voice_label || item.voice || "-"],
      [tr("historyDetail.metaLang"), item.language || "-"],
      [tr("historyDetail.metaDuration"), `${Number(item.duration_sec || 0).toFixed(2)}s`],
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
    dlLink.href = appUrl(item.audio_url);
    dlLink.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
  }
  if (timingsDlBtn) {
    timingsDlBtn.hidden = !item.has_timings;
  }

  if (timingsSec && timingsWords) {
    if (!item.has_timings) {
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

function renderHistoryList() {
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
    const row = document.createElement("article");
    row.className = item.id === state.activeHistoryId ? "history-item is-active" : "history-item";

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

    const durBadge = document.createElement("span");
    durBadge.className = "mono-badge";
    durBadge.textContent = `${String(item.response_format || "mp3").toUpperCase()} · ${Number(item.duration_sec || 0).toFixed(1)}s`;
    durBadge.dataset.tooltip = tr("historyDetail.metaDuration");

    const results = document.createElement("div");
    results.className = "history-item-results";
    results.appendChild(durBadge);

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
    btnPlay.addEventListener("click", () => selectHistoryItem(item, { autoplay: true }));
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
    btnPin.addEventListener("click", () => openVoiceDialogFromHistory(item));
    actions.appendChild(btnPin);

    const linkDownload = document.createElement("a");
    linkDownload.className = "btn btn-secondary btn-icon";
    linkDownload.href = appUrl(item.audio_url);
    linkDownload.download = `tts-${item.voice}-${item.id}.${item.response_format || "mp3"}`;
    linkDownload.innerHTML = ICONS.fileAudio;
    linkDownload.dataset.tooltip = tr("result.downloadAudio");
    linkDownload.setAttribute("aria-label", tr("result.downloadAudio"));
    actions.appendChild(linkDownload);

    const btnDownTimings = document.createElement("button");
    btnDownTimings.type = "button";
    setIconButton(btnDownTimings, "fileJson", tr("result.downloadTimings"), {
      className: "btn btn-secondary btn-icon",
    });
    btnDownTimings.disabled = !item.has_timings;
    btnDownTimings.addEventListener("click", () => {
      if (item.has_timings) downloadHistoryTimings(item);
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
    el.historyList.appendChild(row);
  }
}

/* ---------- API Tab ---------- */
function renderApiVoiceSelect() {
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

function getApiBaseUrl() {
  if (el.apiBaseMode.value === "docker") {
    const port = location.port || "8880";
    return `http://host.docker.internal:${port}`;
  }
  return `${location.origin}${getBasePath()}`;
}

function buildCatalogQueryString({ includeForceReload = false } = {}) {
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

function updateCatalogCurlSnippet() {
  if (!el.apiSnippetCatalog) return;
  const baseUrl = getApiBaseUrl();
  const qs = buildCatalogQueryString();
  el.apiSnippetCatalog.textContent = `curl -sS "${baseUrl}/v1/voices${qs}"`;
}

async function loadCatalogPreview({ forceReload = false } = {}) {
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

function renderApiSnippets() {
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
function populateModelSelect(selectEl, options, currentValue) {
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

function formatBytes(bytes) {
  const num = Number(bytes || 0);
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  if (num < 1024 * 1024 * 1024) return `${(num / (1024 * 1024)).toFixed(1)} MB`;
  return `${(num / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function renderStorageInfo(storage) {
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

function applyRuntimeSettingsData(data, { syncPlaygroundLang = false } = {}) {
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

async function loadRuntimeSettings({ syncPlaygroundLang = false, prefetched = null } = {}) {
  try {
    const resp = await (prefetched || apiFetch("admin/settings"));
    const data = await resp.json();
    applyRuntimeSettingsData(data, { syncPlaygroundLang });
  } catch (err) {
    showToast(tr("settings.loadFailed", { msg: err.message }), true);
  }
}

async function switchDataRoot(targetPath) {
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

const CLONE_STABILITY_PRESETS = {
  expressive: {
    temperature: 1.15,
    top_p: 1.0,
    repetition_penalty: 1.05,
  },
  native: {
    temperature: 0.9,
    top_p: 1.0,
    repetition_penalty: 1.05,
  },
  balanced: {
    temperature: 0.8,
    top_p: 0.95,
    repetition_penalty: 1.1,
  },
  stable: {
    temperature: 0.7,
    top_p: 0.9,
    repetition_penalty: 1.15,
  },
  strict: {
    temperature: 0.4,
    top_p: 0.8,
    repetition_penalty: 1.22,
  },
};

const CLONE_STABILITY_DEFAULTS = {
  normalize_text: true,
  ...CLONE_STABILITY_PRESETS.native,
};

function syncClonePresetSelect() {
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

function applyCloneStabilityPreset(key) {
  const preset = CLONE_STABILITY_PRESETS[key];
  if (!preset) return;
  if (el.setCloneTemperature) el.setCloneTemperature.value = String(preset.temperature);
  if (el.setCloneTopP) el.setCloneTopP.value = String(preset.top_p);
  if (el.setCloneRepPenalty) el.setCloneRepPenalty.value = String(preset.repetition_penalty);
  syncClonePresetSelect();
  showToast(tr("settings.clonePresetApplied"));
}

function handleResetCloneStability() {
  if (!el.btnResetCloneStability) return;
  if (el.setNormalizeText) el.setNormalizeText.checked = CLONE_STABILITY_DEFAULTS.normalize_text;
  if (el.setCloneTemperature) el.setCloneTemperature.value = String(CLONE_STABILITY_DEFAULTS.temperature);
  if (el.setCloneTopP) el.setCloneTopP.value = String(CLONE_STABILITY_DEFAULTS.top_p);
  if (el.setCloneRepPenalty) el.setCloneRepPenalty.value = String(CLONE_STABILITY_DEFAULTS.repetition_penalty);
  syncClonePresetSelect();
  showToast(tr("settings.resetCloneStabilityDone"));
}

const POSTPROCESS_DEFAULTS = {
  trim_silence: false,
  normalize_loudness: true,
  target_lufs: -16.0,
};

const LUFS_STANDARD_BANDS = [-14, -16, -19, -23];

function syncLufsPresetSelect() {
  if (!el.setLufsPreset || !el.setTargetLufs) return;
  const val = Number(el.setTargetLufs.value);
  const matched = LUFS_STANDARD_BANDS.find((band) => Math.abs(val - band) < 1e-6);
  el.setLufsPreset.value = matched !== undefined ? String(matched) : "custom";
}

function handleResetPostprocess() {
  if (!el.btnResetPostprocess) return;
  if (el.setTrimSilence) el.setTrimSilence.checked = POSTPROCESS_DEFAULTS.trim_silence;
  if (el.setNormalizeLoudness) el.setNormalizeLoudness.checked = POSTPROCESS_DEFAULTS.normalize_loudness;
  if (el.setTargetLufs) el.setTargetLufs.value = String(POSTPROCESS_DEFAULTS.target_lufs);
  syncLufsPresetSelect();
  syncLoudnessInputsState();
  showToast(tr("settings.resetPostprocessDone"));
}

const PAUSE_PRESETS = {
  "4xs": { sentence_pause_ms: 100, paragraph_pause_ms: 200 },
  "3xs": { sentence_pause_ms: 200, paragraph_pause_ms: 400 },
  "2xs": { sentence_pause_ms: 400, paragraph_pause_ms: 800 },
  xs: { sentence_pause_ms: 600, paragraph_pause_ms: 1200 },
  s: { sentence_pause_ms: 800, paragraph_pause_ms: 1600 },
  m: { sentence_pause_ms: 1000, paragraph_pause_ms: 2000 },
  l: { sentence_pause_ms: 1200, paragraph_pause_ms: 2400 },
  xl: { sentence_pause_ms: 1500, paragraph_pause_ms: 3000 },
  "2xl": { sentence_pause_ms: 1800, paragraph_pause_ms: 3600 },
  "3xl": { sentence_pause_ms: 2100, paragraph_pause_ms: 4200 },
  "4xl": { sentence_pause_ms: 2400, paragraph_pause_ms: 4800 },
};

const CHUNKING_DEFAULTS = {
  auto_chunk: true,
  dynamic_batch: true,
  chunk_max_words: 25,
  chunk_batch_size: 4,
  chunk_max_batch_size: null,
  crossfade_ms: 50,
  sentence_pause_ms: 1000,
  paragraph_pause_ms: 2000,
};

function syncPausePresetSelect() {
  if (!el.setPausePreset || !el.setSentencePauseMs || !el.setParagraphPauseMs) return;
  const sent = Number(el.setSentencePauseMs.value);
  const para = Number(el.setParagraphPauseMs.value);
  const matched = Object.entries(PAUSE_PRESETS).find(([, preset]) => (
    Math.abs(sent - preset.sentence_pause_ms) < 1e-6 &&
    Math.abs(para - preset.paragraph_pause_ms) < 1e-6
  ));
  el.setPausePreset.value = matched ? matched[0] : "custom";
}

function applyPausePreset(key) {
  const preset = PAUSE_PRESETS[key];
  if (!preset) return;
  if (el.setSentencePauseMs) el.setSentencePauseMs.value = String(preset.sentence_pause_ms);
  if (el.setParagraphPauseMs) el.setParagraphPauseMs.value = String(preset.paragraph_pause_ms);
  syncPausePresetSelect();
}

function syncLoudnessInputsState() {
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

function syncChunkingInputsState() {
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

function handleResetChunking() {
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

async function handleSaveRuntimeSettings(e) {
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

async function handleSaveSynthSettings(e) {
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

async function saveModelCacheDir(value) {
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
async function loadPresets({ prefetched = null } = {}) {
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

function getLangShortCode(lang) {
  const map = {
    English: "EN",
    Korean: "KO",
    Japanese: "JA",
    Chinese: "ZH",
  };
  return map[lang] || String(lang || "EN").slice(0, 2).toUpperCase();
}

function renderChipsBlock({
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

function renderPresetChips() {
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

function resetPresetForm(kind = el.pfKind.value || "scripts") {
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

function fillPresetFormFromCurrent() {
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

function renderPresetsDialogList() {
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

function openPresetsDialog(kind) {
  el.presetsDialogTitle.textContent =
    kind === "scripts" ? tr("presets.scriptsTitle") : tr("presets.designsTitle");
  resetPresetForm(kind);
  renderPresetsDialogList();
  el.presetsDialog.showModal();
}

async function handleSavePreset(e) {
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

async function handleDeletePreset(kind, id) {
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

function setupGlobalTooltips() {
  const tip = el.appTooltip;
  if (!tip) return;
  let activeTarget = null;

  const hideTooltip = () => {
    activeTarget = null;
    tip.classList.remove("is-visible");
    if (typeof tip.hidePopover === "function") {
      try {
        if (tip.matches(":popover-open")) tip.hidePopover();
      } catch (_) {}
    } else {
      tip.hidden = true;
    }
  };

  const showTooltip = (target) => {
    const text = target?.dataset?.tooltip;
    if (!text || target.disabled) {
      hideTooltip();
      return;
    }
    activeTarget = target;
    tip.textContent = text;
    tip.classList.remove("is-visible");

    if (typeof tip.showPopover === "function") {
      try {
        if (!tip.matches(":popover-open")) tip.showPopover();
      } catch (_) {}
    } else {
      tip.hidden = false;
    }

    const r = target.getBoundingClientRect();
    const tr = tip.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const gap = 8;

    let pos = target.dataset.tooltipPos || "top";
    const align = target.dataset.tooltipAlign || "center";

    if (pos === "top" && r.top - gap - tr.height < 8 && r.bottom + gap + tr.height <= vh - 8) {
      pos = "bottom";
    } else if (pos === "bottom" && r.bottom + gap + tr.height > vh - 8 && r.top - gap - tr.height >= 8) {
      pos = "top";
    } else if (pos === "left" && r.left - gap - tr.width < 8 && r.right + gap + tr.width <= vw - 8) {
      pos = "right";
    } else if (pos === "right" && r.right + gap + tr.width > vw - 8 && r.left - gap - tr.width >= 8) {
      pos = "left";
    }

    let top = 0;
    let left = 0;
    if (pos === "left") {
      left = r.left - gap - tr.width;
      top = r.top + (r.height - tr.height) / 2;
    } else if (pos === "right") {
      left = r.right + gap;
      top = r.top + (r.height - tr.height) / 2;
    } else {
      top = pos === "bottom" ? r.bottom + gap : r.top - gap - tr.height;
      left = align === "right" ? r.right - tr.width : r.left + (r.width - tr.width) / 2;
    }

    left = Math.max(8, Math.min(vw - tr.width - 8, left));
    top = Math.max(8, Math.min(vh - tr.height - 8, top));

    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(top)}px`;
    tip.classList.add("is-visible");
  };

  document.addEventListener("mouseover", (ev) => {
    const target = ev.target instanceof Element ? ev.target.closest("[data-tooltip]") : null;
    if (!target) {
      if (activeTarget) hideTooltip();
      return;
    }
    if (target !== activeTarget) showTooltip(target);
  });

  document.addEventListener("mouseout", (ev) => {
    if (!activeTarget) return;
    const related = ev.relatedTarget instanceof Node ? ev.relatedTarget : null;
    if (!related || !activeTarget.contains(related)) {
      hideTooltip();
    }
  });

  document.addEventListener("focusin", (ev) => {
    const target = ev.target instanceof Element ? ev.target.closest("[data-tooltip]") : null;
    if (target && (target.matches(":focus-visible") || target.matches(":focus"))) {
      showTooltip(target);
    }
  });

  document.addEventListener("focusout", hideTooltip);
  document.addEventListener("pointerdown", (ev) => {
    const helpBtn = ev.target instanceof Element ? ev.target.closest(".help-tip-btn") : null;
    if (helpBtn && helpBtn === activeTarget) return;
    hideTooltip();
  }, true);
  document.addEventListener("click", (ev) => {
    const helpBtn = ev.target instanceof Element ? ev.target.closest(".help-tip-btn[data-tooltip]") : null;
    if (!helpBtn) return;
    if (activeTarget === helpBtn && tip.classList.contains("is-visible")) {
      hideTooltip();
    } else {
      showTooltip(helpBtn);
    }
  });
  window.addEventListener("scroll", hideTooltip, true);
  window.addEventListener("resize", hideTooltip);
}

/* ---------- Event Wiring ---------- */
async function initI18nUI() {
  if (!window.i18n) return;
  const sel = el.setUiLang;
  if (sel) {
    sel.value = window.i18n.getLang();
    window.i18n.getAvailableLocales().then((locales) => {
      sel.textContent = "";
      const autoOpt = document.createElement("option");
      autoOpt.value = "auto";
      autoOpt.setAttribute("data-i18n", "settings.uiLangAuto");
      autoOpt.textContent = tr("settings.uiLangAuto");
      sel.appendChild(autoOpt);
      for (const loc of locales) {
        const opt = document.createElement("option");
        opt.value = loc.code;
        opt.textContent = loc.name;
        sel.appendChild(opt);
      }
      sel.value = window.i18n.getLang();
    });

    sel.addEventListener("change", async () => {
      await window.i18n.setLang(sel.value);
      updateBrowserStorageBadge();
    });
  }

  await window.i18n.init();

  window.addEventListener("i18n:change", () => {
    syncStudioPanels();
    syncLogPanel();
    setResultDrawerOpen(state.resultDrawerOpen);
    renderVoiceSelect();
    renderApiVoiceSelect();
    syncHistoryVoiceOptions();
    renderDynamicFilterPopovers();
    renderVoicesList();
    renderHistoryList();
    renderHistoryTab();
    renderPresetChips();
    syncPlaygroundClonePresetHint();
    syncPlaygroundPausePresetHint();
    syncPlaygroundLufsHint();
    renderApiSnippets();
    if (state.runtimeSettings) {
      applyRuntimeSettingsData(state.runtimeSettings);
    }
    updateBrowserStorageBadge();
    if (state.lastActivityLogKey === "empty") state.lastActivityLogKey = null;
    refreshHealth();
    refreshActivity();
  });
}

async function init() {
  switchTab(tabFromLocation(), { push: false });
  const voicesReq = apiFetch("v1/voices?all=true&deprecated=all");
  const settingsReq = apiFetch("admin/settings");
  const presetsReq = apiFetch("admin/presets");
  const historyReq = apiFetch("admin/history?source=studio");
  voicesReq.catch(() => {});
  settingsReq.catch(() => {});
  presetsReq.catch(() => {});
  historyReq.catch(() => {});

  const i18nReady = initI18nUI();
  setupThemeToggle();
  setupDialogFallbacks();
  setupGlobalTooltips();

  el.ttsSpeed.addEventListener("change", saveStudioPrefs);

  const submitOnShortcut = (e) => {
    if (e.isComposing) return;
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      el.ttsForm.requestSubmit();
    }
  };
  el.ttsInput.addEventListener("keydown", submitOnShortcut);
  el.ttsInstructions.addEventListener("keydown", submitOnShortcut);

  el.ttsForm.addEventListener("submit", handleGenerateSubmit);

  el.audioPlayer.addEventListener("play", () => {
    stopChunkPreview();
    stopReferenceAudio();
    startSyncLoop();
  });
  el.histTabAudio?.addEventListener("play", stopChunkPreview);
  el.btnProgressChunksToggle?.addEventListener("click", () => {
    state.studioChunksOpen = !state.studioChunksOpen;
    renderProgressChunks();
  });
  el.audioPlayer.addEventListener("pause", () => {
    stopSyncLoop();
    updateActiveWord();
  });
  el.audioPlayer.addEventListener("ended", () => {
    stopSyncLoop();
    updateActiveWord();
  });
  el.audioPlayer.addEventListener("seeked", updateActiveWord);

  el.btnDownloadTimings.addEventListener("click", () => {
    if (!state.lastTimingsPayload) return;
    const blob = new Blob([JSON.stringify(state.lastTimingsPayload, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `timings-${state.lastTimingsPayload.voice}.json`;
    a.click();
    URL.revokeObjectURL(url);
  });

  el.btnUnload.addEventListener("click", async () => {
    try {
      const resp = await apiFetch("admin/unload", { method: "POST" });
      const data = await resp.json();
      showToast(data.unloaded ? tr("status.unloaded") : tr("status.noModelLoaded"));
      refreshHealth();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  el.btnAddVoice.addEventListener("click", () => openVoiceDialog(null));
  el.btnSaveAsClone.addEventListener("click", () => openSaveAsCloneDialog());
  el.btnCloseVoiceDialog.addEventListener("click", () => el.voiceDialog.close());
  el.btnCancelVoiceDialog.addEventListener("click", () => el.voiceDialog.close());
  el.voiceDialog.addEventListener("close", () => {
    stopMicRecording();
    el.vfRefPreview.pause();
    state.trimPreviewStopAt = null;
  });

  el.tabBtnStudio.addEventListener("click", () => switchTab("studio"));
  el.tabBtnHistory?.addEventListener("click", () => switchTab("history"));
  el.tabBtnApi.addEventListener("click", () => switchTab("api"));
  el.tabBtnSettings.addEventListener("click", () => switchTab("settings"));

  el.btnCancelCurrentJob?.addEventListener("click", () => {
    if (state.activeJobId) cancelJobById(state.activeJobId);
  });
  el.btnHistTabRefresh?.addEventListener("click", () => {
    loadLiveJobs();
    loadHistoryTab();
  });
  el.btnHistTabClear?.addEventListener("click", clearHistoryTab);
  el.btnHistTabPlayerClose?.addEventListener("click", closeHistoryTabPlayer);
  el.histSourceTabs?.addEventListener("click", (ev) => {
    const btn = ev.target instanceof Element ? ev.target.closest(".source-pill") : null;
    if (!btn) return;
    state.historyTab.source = btn.dataset.source || "";
    state.historyTab.page = 1;
    loadHistoryTab();
  });
  let histSearchTimer = null;
  el.histTabSearch?.addEventListener("input", () => {
    state.historyTab.q = el.histTabSearch.value;
    state.historyTab.page = 1;
    clearTimeout(histSearchTimer);
    histSearchTimer = setTimeout(() => loadHistoryTab(), 200);
  });
  for (const ctrl of [el.histTabVoice, el.histTabFormat, el.histTabTimings]) {
    ctrl?.addEventListener("change", () => {
      state.historyTab.voice = el.histTabVoice?.value || "";
      state.historyTab.format = el.histTabFormat?.value || "";
      state.historyTab.timings = el.histTabTimings?.value || "";
      state.historyTab.page = 1;
      loadHistoryTab();
    });
  }
  el.histTabPageSize?.addEventListener("change", () => {
    state.historyTab.pageSize = Number(el.histTabPageSize.value) || 20;
    state.historyTab.page = 1;
    loadHistoryTab();
  });
  el.btnHistPagePrev?.addEventListener("click", () => {
    if (state.historyTab.page > 1) {
      state.historyTab.page -= 1;
      loadHistoryTab();
    }
  });
  el.btnHistPageNext?.addEventListener("click", () => {
    const totalPages = Math.max(1, Math.ceil(state.historyTab.total / state.historyTab.pageSize));
    if (state.historyTab.page < totalPages) {
      state.historyTab.page += 1;
      loadHistoryTab();
    }
  });

  el.btnToggleDrawer.addEventListener("click", () => setResultDrawerOpen(!state.resultDrawerOpen));
  document.getElementById("btn-mobile-drawer-close")?.addEventListener("click", () => setResultDrawerOpen(false));
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && state.resultDrawerOpen && !document.querySelector("dialog[open]")) {
      setResultDrawerOpen(false);
    }
  });
  setResultDrawerOpen(false);

  loadStudioPrefs();
  syncLogPanel();

  el.btnToggleLog.addEventListener("click", () => {
    state.logOpen = !state.logOpen;
    saveStudioPrefs();
    syncLogPanel();
  });

  el.btnExpandRight.addEventListener("click", () => {
    state.profilesOpen = !state.profilesOpen;
    saveStudioPrefs();
    syncStudioPanels();
  });
  syncStudioPanels();

  el.btnClearHistory.addEventListener("click", clearAllHistory);

  el.apiVoiceSelect.addEventListener("change", renderApiSnippets);
  el.apiBaseMode.addEventListener("change", renderApiSnippets);
  el.apiSampleText.addEventListener("input", renderApiSnippets);
  for (const ctrl of [el.apiCatLimit, el.apiCatOffset, el.apiCatSort, el.apiCatLang, el.apiCatGender, el.apiCatFav, el.apiCatPublished, el.apiCatReady]) {
    ctrl?.addEventListener("change", () => {
      if (ctrl !== el.apiCatOffset && el.apiCatOffset) el.apiCatOffset.value = "0";
      loadCatalogPreview();
    });
  }
  el.apiCatQ?.addEventListener("input", () => {
    if (el.apiCatOffset) el.apiCatOffset.value = "0";
    loadCatalogPreview();
  });
  for (const btn of document.querySelectorAll("[data-copy-target]")) {
    btn.addEventListener("click", async () => {
      const targetEl = document.getElementById(btn.dataset.copyTarget);
      if (!targetEl) return;
      await navigator.clipboard.writeText(targetEl.textContent || "");
      showToast(tr("common.copied"));
    });
  }

  el.settingsForm.addEventListener("submit", handleSaveRuntimeSettings);
  el.synthSettingsForm?.addEventListener("submit", handleSaveSynthSettings);
  el.btnResetCloneStability?.addEventListener("click", handleResetCloneStability);
  el.btnResetPostprocess?.addEventListener("click", handleResetPostprocess);
  el.btnResetChunking?.addEventListener("click", handleResetChunking);
  el.setAutoChunk?.addEventListener("change", syncChunkingInputsState);
  el.setDynamicBatch?.addEventListener("change", syncChunkingInputsState);
  el.setNormalizeLoudness?.addEventListener("change", syncLoudnessInputsState);
  el.setPausePreset?.addEventListener("change", () => {
    applyPausePreset(el.setPausePreset.value);
  });
  for (const ctrl of [el.setSentencePauseMs, el.setParagraphPauseMs]) {
    ctrl?.addEventListener("change", syncPausePresetSelect);
    ctrl?.addEventListener("input", syncPausePresetSelect);
  }
  el.setLufsPreset?.addEventListener("change", () => {
    const chosen = Number(el.setLufsPreset.value);
    if (Number.isFinite(chosen) && el.setTargetLufs) {
      el.setTargetLufs.value = String(chosen);
    }
    syncLufsPresetSelect();
  });
  el.setTargetLufs?.addEventListener("input", syncLufsPresetSelect);
  el.setTargetLufs?.addEventListener("change", syncLufsPresetSelect);
  el.setClonePreset?.addEventListener("change", () => {
    applyCloneStabilityPreset(el.setClonePreset.value);
  });
  for (const ctrl of [
    el.setCloneTemperature,
    el.setCloneTopP,
    el.setCloneRepPenalty,
  ]) {
    ctrl?.addEventListener("change", syncClonePresetSelect);
    ctrl?.addEventListener("input", syncClonePresetSelect);
  }
  el.storageSwitchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    switchDataRoot(el.setDataRoot.value.trim());
  });
  el.btnResetDataRoot.addEventListener("click", () => {
    el.setDataRoot.value = "";
    el.setDataRoot.focus();
    showToast(tr("storage.resetFilled"));
  });
  el.modelCacheForm.addEventListener("submit", (e) => {
    e.preventDefault();
    saveModelCacheDir(el.setModelCacheDir.value);
  });
  el.btnUseDataRootModels.addEventListener("click", () => {
    el.setModelCacheDir.value = "{data_root}/models";
    el.setModelCacheDir.focus();
    showToast(tr("cache.templateFilled"));
  });
  el.btnResetModelCache.addEventListener("click", () => {
    el.setModelCacheDir.value = "";
    el.setModelCacheDir.focus();
    showToast(tr("cache.resetFilled"));
  });
  el.btnResetLocalStorage?.addEventListener("click", resetBrowserLocalStorage);

  el.pgTabDesign.addEventListener("click", () => setPlaygroundMode("design"));
  el.pgTabProfile.addEventListener("click", () => setPlaygroundMode("profile"));
  el.pgDesignGender.addEventListener("change", saveStudioPrefs);
  el.ttsVoice.addEventListener("change", () => {
    state.savedVoiceName = el.ttsVoice.value || "";
    const chosen = state.voices.find((v) => v.name === el.ttsVoice.value);
    if (chosen && chosen.language) {
      el.ttsLanguage.value = chosen.language;
      state.hasSavedLanguage = true;
      renderPresetChips();
    }
    syncSelectedVoiceCards();
    syncInstructionsAvailability();
    saveStudioPrefs();
  });
  el.ttsLanguage.addEventListener("change", () => {
    state.hasSavedLanguage = true;
    renderPresetChips();
    saveStudioPrefs();
  });
  el.ttsFormat.addEventListener("change", saveStudioPrefs);
  el.ttsWithTimings.addEventListener("change", saveStudioPrefs);
  setPlaygroundMode(state.playgroundMode, { persist: false, syncLangFromVoice: false });

  el.btnExpandScripts?.addEventListener("click", () => {
    state.scriptsExpanded = !state.scriptsExpanded;
    renderPresetChips();
    saveStudioPrefs();
  });
  el.btnExpandDesigns?.addEventListener("click", () => {
    state.designsExpanded = !state.designsExpanded;
    renderPresetChips();
    saveStudioPrefs();
  });

  el.btnManageScripts.addEventListener("click", () => openPresetsDialog("scripts"));
  el.btnManageDesigns.addEventListener("click", () => openPresetsDialog("voice_designs"));
  el.btnClosePresetsDialog.addEventListener("click", () => el.presetsDialog.close());
  el.btnPresetReset.addEventListener("click", () => resetPresetForm());
  el.btnPresetFromCurrent.addEventListener("click", fillPresetFormFromCurrent);
  el.presetForm.addEventListener("submit", handleSavePreset);

  el.vfModeCustom.addEventListener("change", syncVoiceModeSections);
  el.vfModeClone.addEventListener("change", syncVoiceModeSections);

  const syncAvatarFallback = () => {
    if (!state.pendingAvatarFile && el.vfAvatarImg.hidden) {
      updateAvatarPreview(null, el.vfDisplayName.value || el.vfName.value || "?");
    }
  };
  el.vfDisplayName.addEventListener("input", syncAvatarFallback);
  el.vfName.addEventListener("input", syncAvatarFallback);
  el.vfAvatarFile.addEventListener("change", () => {
    const file = el.vfAvatarFile.files?.[0];
    if (file) handleAvatarFileSelection(file);
  });
  if (el.vfAvatarPreview) {
    el.vfAvatarPreview.addEventListener("click", () => {
      el.vfAvatarFile.click();
    });
    el.vfAvatarPreview.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        el.vfAvatarFile.click();
      }
    });
    el.vfAvatarPreview.addEventListener("dragenter", (e) => {
      e.preventDefault();
      el.vfAvatarPreview.classList.add("is-dragover");
    });
    el.vfAvatarPreview.addEventListener("dragover", (e) => {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
      el.vfAvatarPreview.classList.add("is-dragover");
    });
    el.vfAvatarPreview.addEventListener("dragleave", (e) => {
      if (!el.vfAvatarPreview.contains(e.relatedTarget)) {
        el.vfAvatarPreview.classList.remove("is-dragover");
      }
    });
    el.vfAvatarPreview.addEventListener("drop", (e) => {
      e.preventDefault();
      el.vfAvatarPreview.classList.remove("is-dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file) handleAvatarFileSelection(file);
    });
  }
  el.btnRemoveAvatar.addEventListener("click", () => {
    resetPendingAvatar();
    state.pendingAvatarRemove = true;
    el.vfAvatarPath.value = "";
    updateAvatarPreview(null, el.vfDisplayName.value || el.vfName.value || "?");
  });

  setupInlineTrimmer();
  setupDuplicateDialog();
  setupSaveCloneDialog();

  el.voiceSearch.addEventListener("input", () => {
    state.filters.query = el.voiceSearch.value;
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  el.voiceSort.addEventListener("change", () => {
    state.sortBy = el.voiceSort.value || "newest";
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  el.voicePageSize.addEventListener("change", () => {
    const val = Number(el.voicePageSize.value);
    state.pageSize = Number.isFinite(val) ? val : 8;
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  el.btnResetFilters.addEventListener("click", resetFilters);
  el.btnFilterFavorite.addEventListener("click", () => {
    state.filters.favoriteOnly = !state.filters.favoriteOnly;
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  el.btnFilterPublished?.addEventListener("click", () => {
    state.filters.publishedOnly = !state.filters.publishedOnly;
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  el.btnFilterDeprecated?.addEventListener("click", () => {
    state.filters.deprecatedOnly = !state.filters.deprecatedOnly;
    state.page = 1;
    saveStudioPrefs();
    renderVoicesList();
  });
  for (const cb of document.querySelectorAll(".filter-popover input[type='checkbox']")) {
    cb.addEventListener("change", () => {
      const group = cb.dataset.filterGroup;
      const set = group === "gender" ? state.filters.genders : state.filters.modes;
      if (cb.checked) set.add(cb.value);
      else set.delete(cb.value);
      state.page = 1;
      saveStudioPrefs();
      renderVoicesList();
    });
  }

  // Position filter popovers right below their trigger buttons
  for (const [btn, pop] of [
    [el.btnFilterGender, el.popGender],
    [el.btnFilterMode, el.popMode],
    [el.btnFilterLang, el.popLang],
    [el.btnFilterTag, el.popTag],
  ]) {
    pop.addEventListener("beforetoggle", (ev) => {
      if (ev.newState === "open") {
        const r = btn.getBoundingClientRect();
        pop.style.top = `${Math.round(r.bottom + 6)}px`;
        pop.style.left = `${Math.max(8, Math.min(window.innerWidth - 200, Math.round(r.left)))}px`;
      }
    });
  }

  el.voicesList.addEventListener("scroll", () => {
    if (el.voiceCardMenu?.matches(":popover-open")) el.voiceCardMenu.hidePopover();
  });
  el.btnCardMenuPublish?.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) togglePublishVoice(target);
  });
  el.btnCardMenuEdit.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) openVoiceDialog(target);
  });
  el.btnCardMenuDuplicate.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) openDuplicateVoiceDialog(target);
  });
  el.btnCardMenuExport?.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) exportVoiceProfile(target);
  });
  el.btnCardMenuDeprecate?.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) toggleDeprecateVoice(target);
  });
  el.btnCardMenuDelete.addEventListener("click", () => {
    const target = state.cardMenuVoice;
    el.voiceCardMenu.hidePopover();
    if (target) openDeleteDialog(target);
  });
  el.btnImportVoice?.addEventListener("click", () => el.voiceImportFile?.click());
  el.voiceImportFile?.addEventListener("change", () => {
    const file = el.voiceImportFile.files?.[0];
    if (file) importVoiceArchive(file);
  });

  el.btnPagePrev.addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      saveStudioPrefs();
      renderVoicesList();
    }
  });
  el.btnPageNext.addEventListener("click", () => {
    state.page += 1;
    saveStudioPrefs();
    renderVoicesList();
  });

  el.vfRefFile.addEventListener("change", () => {
    const file = el.vfRefFile.files?.[0];
    if (file) setPendingRefBlob(file, file.name);
  });
  el.btnRecordToggle.addEventListener("click", toggleMicRecording);
  el.btnAutoTranscribe.addEventListener("click", handleAutoTranscribe);
  el.voiceForm.addEventListener("submit", handleSaveVoice);

  window.addEventListener("popstate", () => {
    switchTab(tabFromLocation(), { push: false });
  });
  updateBrowserStorageBadge();

  await i18nReady;
  if (el.setUiLang && window.i18n) {
    el.setUiLang.value = window.i18n.getLang();
  }
  syncStudioPanels();
  syncLogPanel();
  setResultDrawerOpen(state.resultDrawerOpen);
  updateBrowserStorageBadge();
  loadVoices({ prefetched: voicesReq });
  loadRuntimeSettings({ syncPlaygroundLang: !state.hasSavedLanguage, prefetched: settingsReq });
  loadPresets({ prefetched: presetsReq });
  loadHistory({ prefetched: historyReq });
  refreshHealth();
  refreshActivity();
  resumeActiveJobIfAny();
}

/* ---------- Shared Waveform Helpers & Inline Trimmers ---------- */
async function decodeAudioPeaks(blob) {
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

function renderWaveformCanvas(
  canvas,
  { peaks, duration, start, end, currentTime, isPlaying, activeHandle = null }
) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const dur = duration || 0;
  let x1 = 0;
  let x2 = 0;
  if (dur > 0) {
    x1 = Math.max(0, Math.min(w, (start / dur) * w));
    x2 = Math.max(x1, Math.min(w, (end / dur) * w));
    ctx.fillStyle = "rgba(15, 23, 42, 0.10)";
    if (x1 > 0) ctx.fillRect(0, 0, x1, h);
    if (x2 < w) ctx.fillRect(x2, 0, w - x2, h);

    ctx.fillStyle = "rgba(37, 99, 235, 0.16)";
    ctx.fillRect(x1, 0, x2 - x1, h);
    ctx.fillStyle = "#2563eb";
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
      ctx.fillStyle = inSel ? "#2563eb" : "#94a3b8";
      ctx.fillRect(x + 0.5, (h - barH) / 2, Math.max(1.5, barW - 1.5), barH);
    }
  } else {
    ctx.fillStyle = "#94a3b8";
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(tr("trim.loading"), w / 2, h / 2 + 4);
  }

  if (dur > 0 && (isPlaying || currentTime > 0)) {
    const cx = Math.max(0, Math.min(w, (currentTime / dur) * w));
    ctx.fillStyle = "#dc2626";
    ctx.fillRect(cx - 1, 0, 2, h);
  }

  if (dur > 0) {
    const drawHandle = (hx, isActive) => {
      ctx.fillStyle = isActive ? "#1d4ed8" : "#2563eb";
      ctx.fillRect(Math.max(0, Math.min(w - 2.5, hx - 1.25)), 0, 2.5, h);

      const gw = 12;
      const gh = 30;
      const gx = Math.max(0, Math.min(w - gw, hx - gw / 2));
      const gy = (h - gh) / 2;

      ctx.save();
      ctx.beginPath();
      ctx.roundRect(gx, gy, gw, gh, 4);
      ctx.fillStyle = isActive ? "#1d4ed8" : "#2563eb";
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = "#ffffff";
      ctx.stroke();

      ctx.fillStyle = "#ffffff";
      ctx.fillRect(gx + 3.5, gy + 8, 1.5, gh - 16);
      ctx.fillRect(gx + 7, gy + 8, 1.5, gh - 16);
      ctx.restore();
    };
    drawHandle(x1, activeHandle === "start");
    drawHandle(x2, activeHandle === "end");
  }
}

function bindWaveformHandles({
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

  const hitTest = (clientX) => {
    const rect = canvas.getBoundingClientRect();
    const dur = getDuration() || 0;
    if (!dur || rect.width <= 0) return "seek";
    const px = clientX - rect.left;
    const start = Number(startInput.value) || 0;
    const end = Number(endInput.value) || 0;
    const x1Px = (start / dur) * rect.width;
    const x2Px = (end / dur) * rect.width;
    const d1 = Math.abs(px - x1Px);
    const d2 = Math.abs(px - x2Px);
    if (d1 <= HANDLE_HIT_PX || d2 <= HANDLE_HIT_PX) {
      return d1 <= d2 ? "start" : "end";
    }
    if (px > x1Px && px < x2Px) return "move";
    return "seek";
  };

  const updateHover = (clientX) => {
    const hit = hitTest(clientX);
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
    dragMode = hitTest(ev.clientX);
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
      updateHover(ev.clientX);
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
}

function drawTrimWaveform() {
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

function updateTrimRangeBadge() {
  const s = Math.max(0, Number(el.vfTrimStart.value) || 0);
  const e = Math.max(0, Number(el.vfTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.vfTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.vfTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawTrimWaveform();
}

async function loadTrimAudioBlob(blob) {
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

async function toggleInlineTrimmer(forceState = null) {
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

function setupInlineTrimmer() {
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
function drawDupWaveform() {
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

function updateDupRangeBadge() {
  const s = Math.max(0, Number(el.dupTrimStart.value) || 0);
  const e = Math.max(0, Number(el.dupTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.dupTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.dupTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawDupWaveform();
}

async function handleSubmitDuplicate(e) {
  e.preventDefault();
  if (!el.duplicateForm.reportValidity()) return;

  const src = state.dupSourceVoice;
  if (!src) return;
  const newName = el.dupNewName.value.trim();

  if (state.voices.some((v) => v.name.toLowerCase() === newName.toLowerCase())) {
    showToast(tr("voiceModal.idExists", { name: newName }), true);
    el.dupNewName.focus();
    return;
  }

  const body = { new_name: newName };
  const trimEnabled = src.mode === "clone" && src.has_ref_audio && el.dupEnableTrim.checked;
  if (trimEnabled) {
    const s = Number(el.dupTrimStart.value);
    const endVal = Number(el.dupTrimEnd.value);
    if (!(endVal - s >= 0.5)) {
      showToast(tr("voiceModal.trimMin"), true);
      return;
    }
    body.start_sec = s;
    body.end_sec = endVal;
    if (el.dupAutoTranscribe.checked) {
      body.auto_transcribe = true;
    } else {
      body.auto_transcribe = false;
      body.ref_text = el.dupRefText.value.trim() || null;
    }
  } else if (src.mode === "custom_voice") {
    body.instruct = el.dupInstruct.value.trim();
  }

  el.btnSubmitDup.disabled = true;
  setIconButton(el.btnSubmitDup, "loader", tr("dup.submitting"));
  if (trimEnabled && body.auto_transcribe) {
    showToast(tr("dup.transcribingDup"));
  }

  try {
    const resp = await apiFetch(`admin/voices/${encodeURIComponent(src.name)}/duplicate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const created = await resp.json();
    el.duplicateDialog.close();
    if (trimEnabled && body.auto_transcribe && created.ref_text) {
      showToast(tr("dup.doneWithText", { name: created.name, text: created.ref_text }));
    } else {
      showToast(tr("dup.done", { name: created.name }));
    }
    await loadVoices();
    await refreshHealth();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    el.btnSubmitDup.disabled = false;
    setIconButton(el.btnSubmitDup, "check", tr("dup.submit"));
  }
}

function setupDuplicateDialog() {
  el.btnCloseDupDialog.addEventListener("click", () => el.duplicateDialog.close());
  el.btnCancelDupDialog.addEventListener("click", () => el.duplicateDialog.close());
  el.duplicateDialog.addEventListener("close", () => {
    el.dupRefPreview.pause();
    resetDuplicateDialogState();
  });

  el.dupEnableTrim.addEventListener("change", async () => {
    const enabled = el.dupEnableTrim.checked;
    el.dupTrimBox.hidden = !enabled;
    el.dupRefStatus.textContent = enabled ? tr("dup.trimmed") : tr("dup.keepOriginal");
    if (!enabled) return;

    if (state.dupAudioBlob && !state.dupPeaks) {
      try {
        const { peaks, duration } = await decodeAudioPeaks(state.dupAudioBlob);
        state.dupPeaks = peaks;
        state.dupDuration = duration;
        el.dupTrimStart.value = "0.0";
        el.dupTrimEnd.value = Math.min(duration, 12.0).toFixed(1);
        updateDupRangeBadge();
      } catch (_) {
        drawDupWaveform();
      }
    } else {
      drawDupWaveform();
    }
  });

  el.dupAutoTranscribe.addEventListener("change", () => {
    el.dupRefTextWrap.hidden = el.dupAutoTranscribe.checked;
  });

  el.btnDupTranscribeNow.addEventListener("click", async () => {
    if (!state.dupAudioBlob || !state.dupSourceVoice) return;
    el.btnDupTranscribeNow.disabled = true;
    setIconButton(el.btnDupTranscribeNow, "loader", tr("voiceModal.transcribing"));
    try {
      const fd = new FormData();
      fd.append("file", state.dupAudioBlob, "ref.wav");
      if (state.dupSourceVoice.language) fd.append("language", state.dupSourceVoice.language);
      fd.append("start_sec", String(Number(el.dupTrimStart.value)));
      fd.append("end_sec", String(Number(el.dupTrimEnd.value)));
      const resp = await apiFetch("admin/transcribe", { method: "POST", body: fd });
      const data = await resp.json();
      el.dupRefText.value = data.text || "";
      showToast(tr("voiceModal.transcribeDone", { dur: data.duration_sec.toFixed(1) }));
    } catch (err) {
      showToast(err.message, true);
    } finally {
      el.btnDupTranscribeNow.disabled = false;
      setIconButton(el.btnDupTranscribeNow, "sparkles", tr("dup.transcribeNow"));
    }
  });

  el.dupRefPreview.addEventListener("timeupdate", () => {
    if (state.dupPreviewStopAt != null && el.dupRefPreview.currentTime >= state.dupPreviewStopAt) {
      el.dupRefPreview.pause();
      state.dupPreviewStopAt = null;
    }
    if (el.dupEnableTrim.checked) drawDupWaveform();
  });

  el.dupRefPreview.addEventListener("seeked", () => {
    if (el.dupEnableTrim.checked) drawDupWaveform();
  });

  el.dupTrimStart.addEventListener("input", updateDupRangeBadge);
  el.dupTrimEnd.addEventListener("input", updateDupRangeBadge);

  el.btnDupTrimMarkStart.addEventListener("click", () => {
    el.dupTrimStart.value = el.dupRefPreview.currentTime.toFixed(1);
    updateDupRangeBadge();
  });
  el.btnDupTrimMarkEnd.addEventListener("click", () => {
    el.dupTrimEnd.value = el.dupRefPreview.currentTime.toFixed(1);
    updateDupRangeBadge();
  });

  el.btnDupTrimPreview.addEventListener("click", () => {
    const s = Math.max(0, Number(el.dupTrimStart.value) || 0);
    const e = Math.max(s + 0.5, Number(el.dupTrimEnd.value) || s + 0.5);
    state.dupPreviewStopAt = e;
    el.dupRefPreview.currentTime = s;
    el.dupRefPreview.play().catch(() => {});
  });

  bindWaveformHandles({
    canvas: el.dupTrimWaveform,
    audioEl: el.dupRefPreview,
    startInput: el.dupTrimStart,
    endInput: el.dupTrimEnd,
    getDuration: () => state.dupDuration,
    onRangeChange: updateDupRangeBadge,
    onRedraw: drawDupWaveform,
    getActiveHandle: () => state.dupActiveHandle,
    setActiveHandle: (h) => {
      state.dupActiveHandle = h;
    },
  });

  el.dupNewName.addEventListener("input", syncDupNewNameValidity);
  el.duplicateForm.addEventListener("submit", handleSubmitDuplicate);
}

/* ---------- Dedicated Save-as-Clone Modal (#save-clone-dialog) ---------- */
function drawScWaveform() {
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

function updateScRangeBadge() {
  const s = Math.max(0, Number(el.scTrimStart.value) || 0);
  const e = Math.max(0, Number(el.scTrimEnd.value) || 0);
  const span = Math.max(0, e - s);
  const hint = span >= 7.0 && span <= 12.0 ? tr("trim.optimal") : "";
  el.scTrimDuration.textContent = `${span.toFixed(1)}s${hint}`;
  el.scTrimDuration.className =
    span >= 0.5 && span <= 60.0 ? "mono-badge badge-ok" : "mono-badge badge-err";
  drawScWaveform();
}

async function handleSubmitSaveClone(e) {
  e.preventDefault();
  if (!el.saveCloneForm.reportValidity()) return;

  const meta = state.scMeta;
  const blob = state.scAudioBlob;
  if (!meta || !blob) return;

  const name = el.scName.value.trim();
  if (state.voices.some((v) => v.name.toLowerCase() === name.toLowerCase())) {
    showToast(tr("voiceModal.idExists", { name }), true);
    el.scName.focus();
    return;
  }

  const trimEnabled = el.scEnableTrim.checked;
  let startSec = 0;
  let endSec = 0;
  if (trimEnabled) {
    startSec = Number(el.scTrimStart.value);
    endSec = Number(el.scTrimEnd.value);
    if (!(endSec - startSec >= 0.5)) {
      showToast(tr("voiceModal.trimMin"), true);
      return;
    }
  }

  el.btnSubmitSc.disabled = true;
  setIconButton(el.btnSubmitSc, "loader", tr("sc.submitting"));
  if (trimEnabled && el.scAutoTranscribe.checked) {
    showToast(tr("sc.transcribingSave"));
  }

  try {
    const fd = new FormData();
    fd.append("file", blob, `generated.${meta.format || "mp3"}`);
    if (trimEnabled) {
      fd.append("start_sec", String(startSec));
      fd.append("end_sec", String(endSec));
      fd.append("auto_transcribe", el.scAutoTranscribe.checked ? "true" : "false");
      if (meta.language) fd.append("language", meta.language);
    } else {
      fd.append("auto_transcribe", "false");
    }

    const upResp = await apiFetch(`admin/voices/${encodeURIComponent(name)}/ref-audio`, {
      method: "POST",
      body: fd,
    });
    const upData = await upResp.json();

    const finalRefText = trimEnabled
      ? el.scAutoTranscribe.checked
        ? upData.transcript || meta.text || null
        : el.scRefText.value.trim() || null
      : meta.text || null;

    const parsedTags = el.scTags.value
      .split(",")
      .map((s) => s.trim().replace(/^#/, ""))
      .filter(Boolean);

    const payload = {
      name,
      display_name: el.scDisplayName.value.trim(),
      mode: "clone",
      gender: meta.gender || null,
      language: meta.language || state.defaultLanguage || "English",
      description: el.scDescription.value.trim(),
      tags: parsedTags,
      speaker: null,
      instruct: null,
      ref_audio: upData.ref_audio,
      ref_text: finalRefText,
      avatar: null,
    };

    await apiFetch("admin/voices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    el.saveCloneDialog.close();
    showToast(tr("sc.saved", { name }));
    await loadVoices();
    await refreshHealth();
  } catch (err) {
    showToast(err.message, true);
  } finally {
    el.btnSubmitSc.disabled = false;
    setIconButton(el.btnSubmitSc, "check", tr("sc.submit"));
  }
}

function setupSaveCloneDialog() {
  el.btnCloseScDialog.addEventListener("click", () => el.saveCloneDialog.close());
  el.btnCancelScDialog.addEventListener("click", () => el.saveCloneDialog.close());
  el.saveCloneDialog.addEventListener("close", () => {
    el.scRefPreview.pause();
    resetSaveCloneDialogState();
  });

  el.scEnableTrim.addEventListener("change", async () => {
    const enabled = el.scEnableTrim.checked;
    el.scTrimBox.hidden = !enabled;
    el.scScriptPreviewWrap.hidden = enabled;
    el.scRefStatus.textContent = enabled ? tr("dup.trimmed") : tr("dup.keepOriginal");
    if (!enabled) return;

    if (state.scAudioBlob && !state.scPeaks) {
      try {
        const { peaks, duration } = await decodeAudioPeaks(state.scAudioBlob);
        state.scPeaks = peaks;
        state.scDuration = duration;
        el.scTrimStart.value = "0.0";
        el.scTrimEnd.value = Math.min(duration, 12.0).toFixed(1);
        updateScRangeBadge();
      } catch (_) {
        drawScWaveform();
      }
    } else {
      drawScWaveform();
    }
  });

  el.scAutoTranscribe.addEventListener("change", () => {
    el.scRefTextWrap.hidden = el.scAutoTranscribe.checked;
  });

  el.btnScTranscribeNow.addEventListener("click", async () => {
    if (!state.scAudioBlob || !state.scMeta) return;
    el.btnScTranscribeNow.disabled = true;
    setIconButton(el.btnScTranscribeNow, "loader", tr("voiceModal.transcribing"));
    try {
      const fd = new FormData();
      fd.append("file", state.scAudioBlob, `generated.${state.scMeta.format || "mp3"}`);
      if (state.scMeta.language) fd.append("language", state.scMeta.language);
      fd.append("start_sec", String(Number(el.scTrimStart.value)));
      fd.append("end_sec", String(Number(el.scTrimEnd.value)));
      const resp = await apiFetch("admin/transcribe", { method: "POST", body: fd });
      const data = await resp.json();
      el.scRefText.value = data.text || "";
      showToast(tr("voiceModal.transcribeDone", { dur: data.duration_sec.toFixed(1) }));
    } catch (err) {
      showToast(err.message, true);
    } finally {
      el.btnScTranscribeNow.disabled = false;
      setIconButton(el.btnScTranscribeNow, "sparkles", tr("dup.transcribeNow"));
    }
  });

  el.scRefPreview.addEventListener("timeupdate", () => {
    if (state.scPreviewStopAt != null && el.scRefPreview.currentTime >= state.scPreviewStopAt) {
      el.scRefPreview.pause();
      state.scPreviewStopAt = null;
    }
    if (el.scEnableTrim.checked) drawScWaveform();
  });

  el.scRefPreview.addEventListener("seeked", () => {
    if (el.scEnableTrim.checked) drawScWaveform();
  });

  el.scTrimStart.addEventListener("input", updateScRangeBadge);
  el.scTrimEnd.addEventListener("input", updateScRangeBadge);

  el.btnScTrimMarkStart.addEventListener("click", () => {
    el.scTrimStart.value = el.scRefPreview.currentTime.toFixed(1);
    updateScRangeBadge();
  });
  el.btnScTrimMarkEnd.addEventListener("click", () => {
    el.scTrimEnd.value = el.scRefPreview.currentTime.toFixed(1);
    updateScRangeBadge();
  });

  el.btnScTrimPreview.addEventListener("click", () => {
    const s = Math.max(0, Number(el.scTrimStart.value) || 0);
    const e = Math.max(s + 0.5, Number(el.scTrimEnd.value) || s + 0.5);
    state.scPreviewStopAt = e;
    el.scRefPreview.currentTime = s;
    el.scRefPreview.play().catch(() => {});
  });

  bindWaveformHandles({
    canvas: el.scTrimWaveform,
    audioEl: el.scRefPreview,
    startInput: el.scTrimStart,
    endInput: el.scTrimEnd,
    getDuration: () => state.scDuration,
    onRangeChange: updateScRangeBadge,
    onRedraw: drawScWaveform,
    getActiveHandle: () => state.scActiveHandle,
    setActiveHandle: (h) => {
      state.scActiveHandle = h;
    },
  });

  el.scName.addEventListener("input", syncScNameValidity);
  el.saveCloneForm.addEventListener("submit", handleSubmitSaveClone);
}

init();
