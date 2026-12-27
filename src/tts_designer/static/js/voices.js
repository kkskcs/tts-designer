/* tts-designer UI module: voices.js */

import { VOICE_ID_RE, state } from "./state.js";
import { el } from "./dom.js";
import { apiFetch, appUrl, getGenderLabel, getModeLabel, setIconButton, showToast, tr } from "./core.js";
import { refreshHealth } from "./jobs.js";
import { bindWaveformHandles, decodeAudioPeaks, drawDupWaveform, drawScWaveform, updateDupRangeBadge, updateScRangeBadge } from "./trimmer.js";
import { renderPresetChips, saveStudioPrefs, setPlaygroundMode, syncInstructionsAvailability } from "./studio.js";
import { selectHistoryItem, syncHistoryVoiceOptions } from "./history.js";
import { loadCatalogPreview, renderApiSnippets, renderApiVoiceSelect, syncLoudnessInputsState } from "./settings.js";
import { switchTab } from "./main.js";

export async function loadVoices({ prefetched = null } = {}) {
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

export function renderVoiceSelect(preferredName = null) {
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

export function hasActiveFilters() {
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

export function resetFilters() {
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

export function _buildPopoverCheckboxes(container, group, values, selectedSet, emptyMsg) {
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

export function renderDynamicFilterPopovers() {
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

export function getFilteredVoices() {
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

export async function duplicateVoice(name) {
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

export function syncFilterUI(shownCount, totalCount) {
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
  for (const l of state.filters.languages) {
    addPill(tr("voices.pillLang", { label: l }), () => state.filters.languages.delete(l));
  }
  for (const g of state.filters.genders) {
    const label = getGenderLabel(g) || tr("gender.other");
    addPill(tr("voices.pillGender", { label }), () => state.filters.genders.delete(g));
  }
  for (const m of state.filters.modes) {
    addPill(tr("voices.pillMode", { label: getModeLabel(m) }), () => state.filters.modes.delete(m));
  }
  for (const t of state.filters.tags) {
    addPill(`#${t}`, () => state.filters.tags.delete(t));
  }
  if (state.filters.deprecatedOnly) {
    addPill(tr("voices.filterChipDeprecated"), () => {
      state.filters.deprecatedOnly = false;
    });
  }
}

export async function toggleFavoriteVoice(name) {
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

export async function togglePublishVoice(name) {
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

export async function toggleDeprecateVoice(name) {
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

export async function exportVoiceProfile(name) {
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

export async function importVoiceArchive(file) {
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

let _lastCardMenuClosedAt = 0;
let _cardMenuToggleBound = false;

export function openVoiceCardMenu(voiceName, anchorBtn) {
  const menu = el.voiceCardMenu;
  if (!menu) return;
  if (!_cardMenuToggleBound) {
    _cardMenuToggleBound = true;
    menu.addEventListener("toggle", (ev) => {
      if (ev.newState === "closed") {
        _lastCardMenuClosedAt = performance.now();
      }
    });
  }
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

export function renderVoicesList() {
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
      (v.deprecated ? " is-deprecated" : "") +
      (!v.published ? " is-editable" : "");
    card.dataset.voiceName = v.name;
    card.addEventListener("click", (ev) => {
      if (performance.now() - _lastCardMenuClosedAt < 250) {
        return;
      }
      const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
      if (
        path.some(
          (node) =>
            node instanceof Element &&
            node.matches("button, a, input, select, textarea, label")
        ) ||
        (ev.target instanceof Element &&
          (!ev.target.isConnected ||
            ev.target.closest("button, a, input, select, textarea, label")))
      ) {
        return;
      }
      const sel = window.getSelection();
      if (sel && String(sel).trim()) return;
      if (v.published) {
        showToast(tr("voices.editLocked"), true);
        return;
      }
      openVoiceDialog(v.name);
    });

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

    if (v.language) {
      const langBadge = document.createElement("span");
      langBadge.className = "badge badge-lang";
      langBadge.textContent = v.language;
      titleRow.appendChild(langBadge);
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
      btnPlayRef.addEventListener("click", (ev) => {
        ev.stopPropagation();
        playReferenceAudio(v.name);
      });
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
    btnFav.addEventListener("click", (ev) => {
      ev.stopPropagation();
      toggleFavoriteVoice(v.name);
    });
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
    btnUse.addEventListener("click", (ev) => {
      ev.stopPropagation();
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
    btnApi.addEventListener("click", (ev) => {
      ev.stopPropagation();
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
    btnMore.addEventListener("click", (ev) => {
      ev.stopPropagation();
      openVoiceCardMenu(v.name, btnMore);
    });
    actions.appendChild(btnMore);

    bottomRow.appendChild(actions);
    body.appendChild(bottomRow);
    layout.appendChild(avatarBox);
    layout.appendChild(body);
    card.appendChild(layout);
    el.voicesList.appendChild(card);
  }
}

export function syncRefPlayButtons() {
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

export function stopReferenceAudio() {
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

export async function playReferenceAudio(name) {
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

export function syncSelectedVoiceCards() {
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

export function syncVoiceModeSections() {
  const isClone = el.vfModeClone.checked;
  el.vfCustomSection.hidden = isClone;
  el.vfCloneSection.hidden = !isClone;
}

export function resetPendingAvatar() {
  state.pendingAvatarFile = null;
  state.pendingAvatarRemove = false;
  if (state.pendingAvatarPreviewUrl) {
    URL.revokeObjectURL(state.pendingAvatarPreviewUrl);
    state.pendingAvatarPreviewUrl = null;
  }
  el.vfAvatarFile.value = "";
}

export function updateAvatarPreview(url, fallbackText) {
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

export async function processAvatarFile(file) {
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

export async function handleAvatarFileSelection(file) {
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

export function resetPendingRefAudio() {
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

export function setVoiceDialogMode(dialogMode) {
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

export function stopMicRecording() {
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

export async function openVoiceDialog(editName = null) {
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

export function resetDuplicateDialogState() {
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

export function suggestCopyVoiceId(baseName) {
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

export function syncDupNewNameValidity() {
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

export async function openDuplicateVoiceDialog(sourceName) {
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

export function resetSaveCloneDialogState() {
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

export function syncScNameValidity() {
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

export async function openSaveAsCloneDialog() {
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

export async function openVoiceDialogFromHistory(item) {
  await selectHistoryItem(item, { autoplay: false });
  await openSaveAsCloneDialog();
}

export function setPendingRefBlob(blob, filename) {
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

export async function toggleMicRecording() {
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

export async function handleAutoTranscribe() {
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

export async function handleSaveVoice(e) {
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

export function openDeleteDialog(name) {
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

export async function handleSubmitDuplicate(e) {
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

export function setupDuplicateDialog() {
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

export async function handleSubmitSaveClone(e) {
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

export function setupSaveCloneDialog() {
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
