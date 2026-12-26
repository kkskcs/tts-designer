/* Lightweight client-side i18n loader (English default, extensible via static/locales/*.json) */
(() => {
  const STORAGE_KEY = "tts-designer:lang";
  const CACHE_PREFIX = "tts-designer:locale-cache:";
  const toAppUrl = (p) => (typeof window.appUrl === "function" ? window.appUrl(p) : p);
  let currentLang = "auto";
  try {
    currentLang = localStorage.getItem(STORAGE_KEY) || "auto";
  } catch (_) {}
  let messages = {};
  let fallbackMessages = {};
  let hydratedLang = null;
  let hydratedVersion = null;

  function getAssetVersion() {
    return document.querySelector('meta[name="app-asset-version"]')?.content || "";
  }

  function revealDocument() {
    delete document.documentElement.dataset.i18nPending;
  }

  function readCachedLocale(code) {
    try {
      const raw = localStorage.getItem(`${CACHE_PREFIX}${code}`);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || parsed.v !== getAssetVersion() || !parsed.data) return null;
      return parsed.data;
    } catch {
      return null;
    }
  }

  function writeCachedLocale(code, data) {
    try {
      localStorage.setItem(
        `${CACHE_PREFIX}${code}`,
        JSON.stringify({ v: getAssetVersion(), data })
      );
    } catch (_) {}
  }

  function clearLocaleCaches() {
    try {
      const toRemove = [];
      for (let i = 0; i < localStorage.length; i += 1) {
        const k = localStorage.key(i);
        if (k && k.startsWith(CACHE_PREFIX)) toRemove.push(k);
      }
      toRemove.forEach((k) => localStorage.removeItem(k));
    } catch (_) {}
  }

  function getResolvedLang() {
    if (currentLang && currentLang !== "auto") return currentLang;
    const nav = (navigator.language || "en").slice(0, 2).toLowerCase();
    return /^[a-z]{2}$/.test(nav) ? nav : "en";
  }

  function syncLangSelect() {
    const sel = document.getElementById("set-ui-lang");
    if (sel && sel.querySelector(`option[value="${currentLang}"]`)) {
      sel.value = currentLang;
    }
  }

  async function fetchLocale(code) {
    try {
      const assetVer = getAssetVersion();
      const suffix = assetVer ? `?v=${encodeURIComponent(assetVer)}` : "";
      const res = await fetch(
        toAppUrl(`static/locales/${encodeURIComponent(code)}.json${suffix}`),
        { cache: "no-cache" }
      );
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  }

  function t(key, vars) {
    let str = messages[key] ?? fallbackMessages[key] ?? key;
    if (vars && typeof str === "string") {
      for (const [k, v] of Object.entries(vars)) {
        str = str.replaceAll(`{${k}}`, String(v));
      }
    }
    return str;
  }

  function apply(root = document) {
    root.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    });
    root.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.getAttribute("data-i18n-placeholder");
      if (key) el.setAttribute("placeholder", t(key));
    });
    root.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.getAttribute("data-i18n-title");
      if (key) el.setAttribute("title", t(key));
    });
    root.querySelectorAll("[data-i18n-tooltip]").forEach((el) => {
      const key = el.getAttribute("data-i18n-tooltip");
      if (key) el.setAttribute("data-tooltip", t(key));
    });
    root.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
      const key = el.getAttribute("data-i18n-aria-label");
      if (key) el.setAttribute("aria-label", t(key));
    });
  }

  async function loadAndApply() {
    try {
      const resolved = getResolvedLang();
      const assetVer = getAssetVersion();
      if (
        hydratedLang === resolved &&
        hydratedVersion === assetVer &&
        Object.keys(messages).length > 0
      ) {
        document.documentElement.lang = resolved;
        return;
      }
      const needFallback = Object.keys(fallbackMessages).length === 0;
      let effectiveLang = resolved;
      if (resolved === "en") {
        if (needFallback) {
          fallbackMessages = (await fetchLocale("en")) || {};
        }
        messages = fallbackMessages;
      } else if (needFallback) {
        const [enJson, target] = await Promise.all([
          fetchLocale("en"),
          fetchLocale(resolved),
        ]);
        fallbackMessages = enJson || {};
        if (target) {
          const merged = { ...fallbackMessages, ...target };
          writeCachedLocale(resolved, merged);
          messages = merged;
        } else {
          messages = fallbackMessages;
          effectiveLang = "en";
        }
      } else {
        const target = await fetchLocale(resolved);
        if (target) {
          const merged = { ...fallbackMessages, ...target };
          writeCachedLocale(resolved, merged);
          messages = merged;
        } else {
          messages = fallbackMessages;
          effectiveLang = "en";
        }
      }
      hydratedLang = resolved;
      hydratedVersion = assetVer;
      document.documentElement.lang = effectiveLang;
      apply(document);
      syncLangSelect();
    } finally {
      revealDocument();
    }
  }

  function hydrateFromCache() {
    const resolved = getResolvedLang();
    if (resolved === "en") {
      syncLangSelect();
      revealDocument();
      return;
    }
    const cached = readCachedLocale(resolved);
    if (cached) {
      messages = cached;
      hydratedLang = resolved;
      hydratedVersion = getAssetVersion();
      document.documentElement.lang = resolved;
      apply(document);
      syncLangSelect();
      revealDocument();
    }
  }

  async function setLang(lang) {
    currentLang = lang || "auto";
    try {
      if (currentLang === "auto") {
        localStorage.removeItem(STORAGE_KEY);
      } else {
        localStorage.setItem(STORAGE_KEY, currentLang);
      }
    } catch (_) {}
    await loadAndApply();
    window.dispatchEvent(
      new CustomEvent("i18n:change", {
        detail: { lang: currentLang, resolved: getResolvedLang() },
      })
    );
  }

  async function getAvailableLocales() {
    try {
      const res = await fetch(toAppUrl("admin/locales"));
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data.locales) && data.locales.length > 0) {
          return data.locales;
        }
      }
    } catch {}
    return [
      { code: "en", name: "English" },
      { code: "ko", name: "한국어" },
    ];
  }

  async function resetLang() {
    currentLang = "auto";
    hydratedLang = null;
    hydratedVersion = null;
    clearLocaleCaches();
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch (_) {}
    await loadAndApply();
    window.dispatchEvent(
      new CustomEvent("i18n:change", {
        detail: { lang: currentLang, resolved: getResolvedLang() },
      })
    );
  }

  hydrateFromCache();

  window.t = t;
  window.i18n = {
    init: loadAndApply,
    setLang,
    resetLang,
    getLang: () => currentLang,
    getResolvedLang,
    getAvailableLocales,
    t,
    apply,
  };
})();
