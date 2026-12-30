/* tts-designer UI module: main.js */

import { TAB_PATHS, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, appUrl, getRelativeAppPath, registerTabSwitcher, setupDialogFallbacks, setupGlobalTooltips, setupThemeToggle, showToast, tr, updateBrowserStorageBadge } from "./core.js";
import { cancelJobById, loadLiveJobs, refreshActivity, refreshHealth, renderProgressChunks, stopChunkPreview, syncGenerateButtonState } from "./jobs.js";
import { setupInlineTrimmer } from "./trimmer.js";
import { exportVoiceProfile, handleAutoTranscribe, handleAvatarFileSelection, handleSaveVoice, importVoiceArchive, loadVoices, openDeleteDialog, openDuplicateVoiceDialog, openSaveAsCloneDialog, openVoiceDialog, renderDynamicFilterPopovers, renderVoiceSelect, renderVoicesList, resetFilters, resetPendingAvatar, setPendingRefBlob, setupDuplicateDialog, setupSaveCloneDialog, stopMicRecording, stopReferenceAudio, syncSelectedVoiceCards, syncVoiceModeSections, toggleDeprecateVoice, toggleMicRecording, togglePublishVoice, updateAvatarPreview } from "./voices.js";
import { fillPresetFormFromCurrent, handleGenerateSubmit, handleSavePreset, loadPresets, loadStudioPrefs, openPresetsDialog, renderPresetChips, resetBrowserLocalStorage, resetPresetForm, resumeActiveJobIfAny, saveStudioPrefs, setPlaygroundMode, setResultDrawerOpen, startSyncLoop, stopSyncLoop, syncInstructionsAvailability, syncLogPanel, syncPlaygroundClonePresetHint, syncPlaygroundLufsHint, syncPlaygroundPausePresetHint, syncStudioPanels, updateActiveWord } from "./studio.js";
import { clearAllHistory, clearHistoryTab, closeHistoryTabPlayer, loadHistory, loadHistoryTab, renderHistoryList, renderHistoryTab, syncHistoryVoiceOptions } from "./history.js";
import { applyCloneStabilityPreset, applyPausePreset, applyRuntimeSettingsData, handleResetChunking, handleResetCloneStability, handleResetPostprocess, handleSaveRuntimeSettings, handleSaveSynthSettings, loadCatalogPreview, loadRuntimeSettings, renderApiSnippets, renderApiVoiceSelect, saveModelCacheDir, switchDataRoot, syncChunkingInputsState, syncClonePresetSelect, syncLoudnessInputsState, syncLufsPresetSelect, syncPausePresetSelect } from "./settings.js";

export function tabFromLocation() {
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

export function switchTab(tabName, { push = true } = {}) {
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
    btn.setAttribute("tabindex", active ? "0" : "-1");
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
    if (state.lastVoicesRevision !== null) {
      loadVoices();
    }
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

export async function initI18nUI() {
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

export async function init() {
  registerTabSwitcher(switchTab);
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

  for (const tablist of document.querySelectorAll('[role="tablist"]')) {
    tablist.addEventListener("keydown", (ev) => {
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      const idx = tabs.indexOf(document.activeElement);
      if (idx === -1) return;
      let next = idx;
      if (ev.key === "ArrowRight") next = (idx + 1) % tabs.length;
      else if (ev.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
      else if (ev.key === "Home") next = 0;
      else if (ev.key === "End") next = tabs.length - 1;
      else return;
      ev.preventDefault();
      tabs[next].focus();
      tabs[next].click();
    });
  }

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
  for (const ctrl of [el.histTabVoice, el.histTabStatus, el.histTabFormat, el.histTabTimings]) {
    ctrl?.addEventListener("change", () => {
      state.historyTab.voice = el.histTabVoice?.value || "";
      state.historyTab.status = el.histTabStatus?.value || "";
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
  el.historyList?.addEventListener("scroll", () => {
    if (el.historyRowMenu?.matches(":popover-open")) el.historyRowMenu.hidePopover();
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
  el.btnRefreshVoices?.addEventListener("click", async () => {
    await loadVoices();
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
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      refreshHealth();
    }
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

init();
