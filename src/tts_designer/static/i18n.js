/* Lightweight client-side i18n loader (English default, extensible via static/locales/*.json) */
(() => {
  const STORAGE_KEY = "tts-designer:lang";
  const toAppUrl = (p) => (typeof window.appUrl === "function" ? window.appUrl(p) : p);
  let currentLang = localStorage.getItem(STORAGE_KEY) || "en";
  let messages = {};
  let fallbackMessages = {};

  function getResolvedLang() {
    if (!currentLang || currentLang === "auto") return "en";
    return currentLang;
  }

  async function fetchLocale(code) {
    try {
      const assetVer =
        document.querySelector('meta[name="app-asset-version"]')?.content || "";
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
    const resolved = getResolvedLang();
    const needFallback = Object.keys(fallbackMessages).length === 0;
    if (resolved === "en") {
      if (needFallback) {
        fallbackMessages = (await fetchLocale("en")) || {};
      }
      messages = fallbackMessages;
    } else if (needFallback) {
      const [enJson, target] = await Promise.all([fetchLocale("en"), fetchLocale(resolved)]);
      fallbackMessages = enJson || {};
      messages = target ? { ...fallbackMessages, ...target } : fallbackMessages;
    } else {
      const target = await fetchLocale(resolved);
      messages = target ? { ...fallbackMessages, ...target } : fallbackMessages;
    }
    document.documentElement.lang = resolved;
    apply(document);
  }

  async function setLang(lang) {
    currentLang = lang && lang !== "auto" ? lang : "en";
    localStorage.setItem(STORAGE_KEY, currentLang);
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
    currentLang = "en";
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
