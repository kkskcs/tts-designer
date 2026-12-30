/* tts-designer UI module: core.js */

import { ICONS, state } from "./state.js";
import { el } from "./dom.js";

let _tabSwitcher = null;

export function registerTabSwitcher(fn) {
  _tabSwitcher = typeof fn === "function" ? fn : null;
}

export function navigateToTab(tabName, opts) {
  if (_tabSwitcher) _tabSwitcher(tabName, opts);
}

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

export function tr(key, vars) {
  return window.t ? window.t(key, vars) : key;
}

export function showToast(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = isError ? "toast is-error" : "toast";
  toast.setAttribute("role", isError ? "alert" : "status");
  toast.setAttribute("aria-live", isError ? "assertive" : "polite");
  toast.textContent = message;
  const dismiss = () => toast.remove();
  toast.addEventListener("click", dismiss);
  el.toastRegion.appendChild(toast);
  setTimeout(dismiss, isError ? 7000 : 4000);
}

export function confirmDestructiveAction({
  title,
  message,
  confirmLabel = tr("common.delete"),
}) {
  return new Promise((resolve) => {
    const dialog = el.deleteDialog;
    if (!dialog) {
      resolve(false);
      return;
    }
    const prevTitle = el.deleteDialogTitle ? el.deleteDialogTitle.textContent : "";
    const prevConfirm = el.deleteConfirmLabel ? el.deleteConfirmLabel.textContent : "";
    if (el.deleteDialogTitle && title != null) {
      el.deleteDialogTitle.textContent = title;
    }
    if (el.deleteDesc) {
      el.deleteDesc.textContent = message;
    }
    if (el.deleteConfirmLabel && confirmLabel != null) {
      el.deleteConfirmLabel.textContent = confirmLabel;
    }
    dialog.returnValue = "";
    const handleClose = () => {
      dialog.removeEventListener("close", handleClose);
      const confirmed = dialog.returnValue === "confirm";
      dialog.returnValue = "";
      if (el.deleteDialogTitle) el.deleteDialogTitle.textContent = prevTitle;
      if (el.deleteConfirmLabel) el.deleteConfirmLabel.textContent = prevConfirm;
      resolve(confirmed);
    };
    dialog.addEventListener("close", handleClose);
    dialog.showModal();
  });
}

export function getBasePath() {
  return window.__TTS_BASE_PATH__ || "";
}

export function appUrl(path) {
  if (typeof window.appUrl === "function") return window.appUrl(path);
  const str = String(path == null ? "" : path);
  if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(str)) return str;
  const base = getBasePath();
  const clean = str.replace(/^\/+/, "");
  return clean ? `${base}/${clean}` : `${base}/`;
}

export function getRelativeAppPath(pathname = location.pathname) {
  const base = getBasePath();
  let p = pathname || "/";
  if (base && (p === base || p.startsWith(`${base}/`))) {
    p = p.slice(base.length) || "/";
  }
  const clean = p.replace(/\/+$/, "");
  return clean || "/";
}

export async function apiFetch(url, options = {}) {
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

export function setIconButton(btn, iconKey, tooltip, { className, pressed, pos, align } = {}) {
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

export function setupThemeToggle() {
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

export function setupDialogFallbacks() {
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

export function getStageLabel(stage) {
  return tr(`stage.${stage || "idle"}`);
}

export function getGenderLabel(g) {
  if (g === "male") return tr("gender.male");
  if (g === "female") return tr("gender.female");
  if (g === "neutral") return tr("gender.neutral");
  return "";
}

export function getModeLabel(m) {
  if (m === "custom_voice") return tr("mode.custom_voice");
  if (m === "voice_design") return tr("mode.voice_design");
  if (m === "clone") return tr("mode.clone");
  return m || "";
}

export function formatHistoryTime(isoStr) {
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

export function getSourceLabel(source) {
  if (source === "api") return tr("historyTab.sourceApi");
  if (source === "mcp") return tr("historyTab.sourceMcp");
  return tr("historyTab.sourceStudio");
}

export function formatBytes(bytes) {
  const num = Number(bytes || 0);
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  if (num < 1024 * 1024 * 1024) return `${(num / (1024 * 1024)).toFixed(1)} MB`;
  return `${(num / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function getLangShortCode(lang) {
  const map = {
    English: "EN",
    Korean: "KO",
    Japanese: "JA",
    Chinese: "ZH",
  };
  return map[lang] || String(lang || "EN").slice(0, 2).toUpperCase();
}

export function setupGlobalTooltips() {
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
