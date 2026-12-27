/* tts-designer UI module: state.js */

export const state = {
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
  lastVoicesRevision: null,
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

export const ICONS = {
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

export const ACTIVE_JOB_STORAGE_KEY = "tts-designer:active-job";

export const STUDIO_PREFS_KEY = "tts-designer:studio-prefs:v1";

export const CLONE_SIMILARITY_WARN_THRESHOLD = 0.65;

export const VOICE_ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$/;

export const TAB_PATHS = {
  studio: "",
  history: "history",
  api: "api",
  settings: "settings",
};

export const CLONE_STABILITY_PRESETS = {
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

export const CLONE_STABILITY_DEFAULTS = {
  normalize_text: true,
  ...CLONE_STABILITY_PRESETS.native,
};

export const POSTPROCESS_DEFAULTS = {
  trim_silence: false,
  normalize_loudness: true,
  target_lufs: -16.0,
};

export const LUFS_STANDARD_BANDS = [-14, -16, -19, -23];

export const PAUSE_PRESETS = {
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

export const CHUNKING_DEFAULTS = {
  auto_chunk: true,
  dynamic_batch: true,
  chunk_max_words: 25,
  chunk_batch_size: 4,
  chunk_max_batch_size: null,
  crossfade_ms: 50,
  sentence_pause_ms: 1000,
  paragraph_pause_ms: 2000,
};
