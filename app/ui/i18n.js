/*
 * Interface language. The app is written in Portuguese; for English or Spanish this swaps every Portuguese text
 * node and title/placeholder/aria-label as it reaches the page, using the tables in i18n-data.js. Text set later by
 * the app (toasts, labels, errors from Python) goes through the same observer, so nothing else needs to know.
 */
(() => {
  "use strict";

  const ATTRS = ["title", "placeholder", "aria-label"];
  const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "svg", "symbol", "use"]);
  const originals = new WeakMap(); // text node -> Portuguese text; element -> { attr: Portuguese text }
  const written = new WeakMap(); // what we put there, to tell our own writes from the app's
  let lang = "pt-BR";
  let table = null;
  let observer = null;

  function lookup(text) {
    if (!table) return null;
    const key = text.replace(/\s+/g, " ").trim();
    if (!key) return null;
    const hit = table.strings[key];
    if (hit !== undefined) return hit;
    for (const [re, out] of table.compiled) {
      const m = key.match(re);
      if (m) return out.replace(/\$(\d)/g, (_, i) => {
        const part = m[Number(i)] ?? "";
        return table.strings[part.trim()] ?? part;
      });
    }
    return null;
  }

  /** Translates one string from code (window titles, canvas text and the like). */
  function t(text) {
    return lookup(String(text)) ?? text;
  }

  function skipped(node) {
    for (let el = node.nodeType === 1 ? node : node.parentElement; el; el = el.parentElement) {
      if (SKIP.has(el.tagName) || el.hasAttribute("data-i18n-skip")) return true;
    }
    return false;
  }

  function translateText(node) {
    const current = node.nodeValue;
    if (written.get(node) !== current) originals.set(node, current); // the app changed it: new source text
    const source = originals.get(node);
    if (source === undefined) return;
    let next = source;
    if (table) {
      const hit = lookup(source);
      if (hit !== null) {
        const lead = source.match(/^\s*/)[0];
        const tail = source.match(/\s*$/)[0];
        next = lead + hit + tail;
      }
    }
    if (next !== current) {
      written.set(node, next);
      node.nodeValue = next;
    } else {
      written.set(node, current);
    }
  }

  function translateAttrs(el) {
    let saved = originals.get(el);
    for (const attr of ATTRS) {
      const current = el.getAttribute(attr);
      if (current === null) continue;
      const mine = written.get(el)?.[attr];
      if (!saved) { saved = {}; originals.set(el, saved); }
      if (mine !== current) saved[attr] = current;
      const source = saved[attr];
      const next = (table && lookup(source)) ?? source;
      const marks = written.get(el) || {};
      marks[attr] = next;
      written.set(el, marks);
      if (next !== current) el.setAttribute(attr, next);
    }
  }

  function walk(root) {
    if (root.nodeType === 3) {
      if (!skipped(root)) translateText(root);
      return;
    }
    if (root.nodeType !== 1 || skipped(root)) return;
    translateAttrs(root);
    const it = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.nodeType === 1 && (SKIP.has(n.tagName) || n.hasAttribute("data-i18n-skip"))
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
    });
    for (let n = it.nextNode(); n; n = it.nextNode()) {
      if (n.nodeType === 3) translateText(n);
      else translateAttrs(n);
    }
  }

  function observe() {
    if (observer) return;
    observer = new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === "characterData") { if (!skipped(r.target)) translateText(r.target); }
        else if (r.type === "attributes") { if (!skipped(r.target)) translateAttrs(r.target); }
        else r.addedNodes.forEach(walk);
      }
    });
    observer.observe(document.documentElement, {
      subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS,
    });
  }

  function use(next) {
    const data = window.KP_I18N || {};
    lang = data[next] ? next : "pt-BR";
    const raw = data[lang];
    table = raw ? {
      strings: raw.strings || {},
      compiled: (raw.patterns || []).map(([re, out]) => [new RegExp(re), out]),
    } : null;
    document.documentElement.lang = lang;
    try { localStorage.setItem("kpLang", lang); } catch (_) { /* private storage off */ }
    walk(document.body);
    observe();
  }

  // dates and times as each language writes them: 08/12 in Portuguese and Spanish, 12/08 in English
  const LOCALES = { "pt-BR": "pt-BR", en: "en-US", es: "es-ES" };
  const pad = (n) => String(n).padStart(2, "0");
  const locale = () => LOCALES[lang] || "pt-BR";
  const dayMonth = (d) => (lang === "en" ? `${pad(d.getMonth() + 1)}/${pad(d.getDate())}` : `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`);
  const time = (d, hour24 = true) => d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", hour12: !hour24 });
  const stamp = (d, hour24 = true) => `${dayMonth(d)} ${time(d, hour24)}`;

  window.KPI18n = { use, t, locale, dayMonth, time, stamp, get lang() { return lang; } };

  // the last language, at once, so the page does not flash Portuguese while the settings load
  let saved = null;
  try { saved = localStorage.getItem("kpLang"); } catch (_) { /* ignore */ }
  use(saved || "pt-BR");
})();
