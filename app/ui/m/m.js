/* Kitsune Pixel for phones.
 *
 * One core (calls, pushed events, LED canvases, the options of every screen, GIFs, playlist, settings) and three
 * layouts on top of it, picked in the settings:
 *   c  "Controle remoto": a device card and a grid of big cards, the playlist on a floating button
 *   a  "Painel na mão":   the panel as the hero, a shelf of live screens and a tab bar
 *   b  "Uma tela por vez": one full screen per live screen, swiped sideways, options in a bottom sheet
 * The layout and the look (accent color, background) are this phone's choice, kept in localStorage; the LED style
 * is the app's own setting (ledStyle).
 */
(function () {
  "use strict";

  // ---------- small helpers ----------

  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function h(html) {
    const t = document.createElement("template");
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  const ICONS = {
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    paw: '<ellipse cx="12" cy="15.5" rx="4.2" ry="3.6"/><circle cx="6.3" cy="10.4" r="1.7"/><circle cx="9.6" cy="6.6" r="1.7"/><circle cx="14.4" cy="6.6" r="1.7"/><circle cx="17.7" cy="10.4" r="1.7"/>',
    rain: '<path d="M7 15a4 4 0 0 1-.6-7.96A5.5 5.5 0 0 1 17 7.5a3.75 3.75 0 0 1 .5 7.5H7Z"/><path d="M9 18l-1 2M13 18l-1 2M17 18l-1 2"/>',
    music: '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    list: '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
    sliders: '<path d="M5 7h9M18 7h1M5 17h3M12 17h7"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    sun: '<circle cx="12" cy="12" r="3.8"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    power: '<path d="M12 4v7"/><path d="M7.5 7.2a7 7 0 1 0 9 0"/>',
    bt: '<path d="m7 7.5 10 9-5 4v-17l5 4-10 9"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    send: '<path d="M20.5 3.5 10 14"/><path d="m20.5 3.5-6.5 17-4-6.5-6.5-4 17-6.5Z"/>',
    grip: '<circle cx="9" cy="7" r=".9"/><circle cx="15" cy="7" r=".9"/><circle cx="9" cy="12" r=".9"/><circle cx="15" cy="12" r=".9"/><circle cx="9" cy="17" r=".9"/><circle cx="15" cy="17" r=".9"/>',
    right: '<path d="m9.5 6 6 6-6 6"/>',
    left: '<path d="m14.5 6-6 6 6 6"/>',
    up: '<path d="m6 14.5 6-6 6 6"/>',
    down: '<path d="m6 9.5 6 6 6-6"/>',
    sparkle: '<path d="M12 4.5 13.6 10.4 19.5 12l-5.9 1.6L12 19.5l-1.6-5.9L4.5 12l5.9-1.6Z"/><path d="M18.5 3.5v3M17 5h3"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.8"/><path d="m4 17.5 5-4.5 4 3.5 3-2.5 4.5 3.5"/>',
    pencil: '<path d="M14.5 5.5 18.5 9.5 9 19H5v-4Z"/><path d="m12.5 7.5 4 4"/>',
    type: '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
    timer: '<path d="M7 3.5h10M7 20.5h10"/><path d="M8 3.5c0 4.5 8 5 8 8.5s-8 4-8 8.5M16 3.5c0 4.5-8 5-8 8.5"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    more: '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
    pin: '<path d="M9 4h6l-1 6 3 3H7l3-3-1-6Z"/><path d="M12 13v7"/>',
    upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M5 15v3.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V15"/>',
    x: '<path d="M6.5 6.5 17.5 17.5M17.5 6.5 6.5 17.5"/>',
    trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/>',
    play: '<path d="M8 5.5v13l10-6.5Z"/>',
    phone: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
    palette: '<path d="M12 4a8 8 0 1 0 0 16c1.2 0 1.6-.8 1.3-1.7-.4-1.1.3-2.3 1.5-2.3H17a3 3 0 0 0 3-3c0-5-3.6-9-8-9Z"/><circle cx="8" cy="11" r="1"/><circle cx="11" cy="7.8" r="1"/><circle cx="15" cy="8.5" r="1"/>',
    crop: '<path d="M7 3v14h14M3 7h14v14"/>',
    refresh: '<path d="M19 8a7.5 7.5 0 1 0 .5 6"/><path d="M19.5 3.5V8H15"/>',
    flip: '<path d="M12 3v18"/><path d="M8 7 4 12l4 5M16 7l4 5-4 5"/>',
    pin2: '<path d="M12 21s-6-5.6-6-10.5a6 6 0 0 1 12 0C18 15.4 12 21 12 21Z"/><circle cx="12" cy="10.5" r="2.2"/>',
    layers: '<path d="m12 4 8.5 4.5L12 13 3.5 8.5Z"/><path d="m3.5 12.5 8.5 4.5 8.5-4.5"/>',
  };
  const ic = (name, cls = "") => `<svg class="icon ${cls}" viewBox="0 0 24 24">${ICONS[name] || ""}</svg>`;

  // ---------- talking to the core ----------

  async function api(name, ...args) {
    let response;
    try {
      response = await fetch(`/api/${name}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-KP": "1", "X-KP-Client": "phone" },
        body: JSON.stringify(args),
      });
    } catch (_) { throw new Error("O app não respondeu. Tente de novo."); }
    let data = null;
    try { data = await response.json(); } catch (_) { /* not JSON */ }
    if (!response.ok) throw new Error((data && data.error) || `Erro ${response.status}`);
    return data ? data.result : null;
  }

  /** Runs a call, shows its error as a toast, and returns undefined when it failed. */
  async function tryApi(name, ...args) {
    try { return await api(name, ...args); } catch (error) {
      progress({ finished: true });  // a send that broke never says it ended
      toast(error.message, "error");
      return undefined;
    }
  }

  const S = { device: { state: "disconnected" }, live: {}, items: [], playlist: [], settings: {}, app: {}, chars: null,
    last: null, weather: null, ready: false };

  async function loadState() {
    const st = await api("get_state");
    setItems(st.items);
    Object.assign(S, { device: st.device, live: st.live || {}, playlist: st.playlist, settings: st.settings, app: st.app, ready: true });
  }

  const addItem = (item) => { if (!S.items.some((x) => x.id === item.id)) S.items.unshift(item); };
  /** Takes the library as the core has it; a picture framed anew somewhere else is drawn again. */
  function setItems(items) {
    for (const it of items) {
      const old = S.items.find((x) => x.id === it.id);
      if (old && JSON.stringify(old.params) !== JSON.stringify(it.params)) delete itemPrev[it.id];
    }
    S.items = items;
  }

  let hooks = [];  // the current page's listeners, dropped when the page changes
  const on = (kind, fn) => hooks.push({ kind, fn });

  function onEvent(kind, payload) {
    if (kind === "device") S.device = payload;
    else if (kind === "live") S.live = payload || {};
    else if (kind === "shared") {
      if (payload.items) setItems(payload.items);
      if (payload.playlist) S.playlist = payload.playlist;
    } else if (kind === "toast") toast(payload.text, payload.kind === "error" ? "error" : "");
    else if (kind === "progress") progress(payload);
    for (const hook of hooks) if (hook.kind === kind || hook.kind === "*") {
      try { hook.fn(payload, kind); } catch (error) { console.warn(error); }
    }
  }

  function listen() {
    let opened = false, source = null;
    // out of sight nothing is listened to; back in sight it opens again and the state is read anew
    const follow = () => {
      if (document.hidden) { if (source) source.close(); source = null; } else if (!source) open();
    };
    const open = () => {
      source = new EventSource("/events");
      source.onopen = async () => {
        if (opened) {
          try {
            await loadState();
            onEvent("device", S.device); onEvent("live", S.live); onEvent("shared", {});  // each page draws what it shows
          } catch (_) { /* later */ }
        }
        opened = true;
      };
      source.onmessage = (e) => {
        let event;
        try { event = JSON.parse(e.data); } catch (_) { return; }
        onEvent(event.kind, event.payload);
      };
    };
    document.addEventListener("visibilitychange", follow);
    open();
  }

  const linking = () => ["connecting", "reconnecting"].includes(S.device && S.device.state);
  const connected = () => S.device && S.device.state === "connected";

  // ---------- this phone's look ----------

  const ACCENTS = {
    fox: ["Raposa", "#ff7a1a", "#ffb35c", "255,122,26"],
    gold: ["Dourado", "#ffb21f", "#ffdc8a", "255,178,31"],
    pink: ["Rosa", "#ff5fa2", "#ffa3c9", "255,95,162"],
    violet: ["Violeta", "#9d7bff", "#cbb9ff", "157,123,255"],
    cyan: ["Ciano", "#22c7d6", "#8ce9f0", "34,199,214"],
    green: ["Verde", "#2fd08a", "#94efc4", "47,208,138"],
  };
  const LAYOUT_NAMES = { c: "Controle remoto", a: "Painel na mão", b: "Uma tela por vez" };
  const P = Object.assign({ layout: "c", accent: "fox", bg: "violet", cards: "big", order: [], hidden: [] }, (() => {
    try { return JSON.parse(localStorage.getItem("kpm") || "{}"); } catch (_) { return {}; }
  })());

  function applyLook() {
    const [, a, b, rgb] = ACCENTS[P.accent] || ACCENTS.fox;
    const root = document.documentElement.style;
    root.setProperty("--accent", a);
    root.setProperty("--accent-2", b);
    root.setProperty("--accent-rgb", rgb);
    document.documentElement.classList.toggle("bg-black", P.bg === "black");
    document.documentElement.classList.toggle("small-cards", P.cards === "small");
  }
  function savePrefs() {
    localStorage.setItem("kpm", JSON.stringify(P));
    applyLook();
  }

  // ---------- LED canvases ----------

  const anims = new Map();
  const seen = new IntersectionObserver((entries) => entries.forEach((e) => {
    const a = anims.get(e.target);
    if (a) a.visible = e.isIntersecting;
  }));
  const masks = new Map();
  const scratch = document.createElement("canvas");
  const scratchCtx = scratch.getContext("2d");

  function ledStyle() { return S.settings.ledStyle || "round"; }

  /** A dark sheet with a hole per LED, laid over the pixels: cheap enough to animate many thumbnails at once. */
  function mask(size, w, h, style) {
    const key = `${size}:${w}:${h}:${style}`;
    if (masks.has(key)) return masks.get(key);
    const m = document.createElement("canvas");
    m.width = size;
    m.height = Math.round(size * h / w);
    const ctx = m.getContext("2d");
    ctx.fillStyle = "#060509";
    ctx.fillRect(0, 0, m.width, m.height);
    ctx.globalCompositeOperation = "destination-out";
    const cell = size / w;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      ctx.beginPath();
      if (style === "square") ctx.rect(x * cell + cell * .1, y * cell + cell * .1, cell * .8, cell * .8);
      else ctx.arc(x * cell + cell / 2, y * cell + cell / 2, cell * .45, 0, Math.PI * 2);
      ctx.fill();
    }
    if (masks.size > 24) masks.delete(masks.keys().next().value);
    masks.set(key, m);
    return m;
  }

  function quickLeds(canvas, rgb, w, h, style) {
    const ctx = canvas.getContext("2d");
    if (scratch.width !== w || scratch.height !== h) { scratch.width = w; scratch.height = h; }
    const data = scratchCtx.createImageData(w, h);
    for (let i = 0, j = 0; i < w * h; i++, j += 3) {
      data.data[i * 4] = rgb[j]; data.data[i * 4 + 1] = rgb[j + 1]; data.data[i * 4 + 2] = rgb[j + 2]; data.data[i * 4 + 3] = 255;
    }
    scratchCtx.putImageData(data, 0, 0);
    ctx.imageSmoothingEnabled = false;
    if (style === "flat") { ctx.drawImage(scratch, 0, 0, canvas.width, canvas.height); return; }
    ctx.fillStyle = "#17141d";  // unlit LEDs
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = "lighten";
    ctx.drawImage(scratch, 0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = "source-over";
    ctx.drawImage(mask(canvas.width, w, h, style), 0, 0);
  }

  function pixels(canvas, rgb, w, h) {
    if (canvas.width !== w) { canvas.width = w; canvas.height = h; }
    const ctx = canvas.getContext("2d");
    const data = ctx.createImageData(w, h);
    for (let i = 0, j = 0; i < w * h; i++, j += 3) {
      const r = rgb[j], g = rgb[j + 1], b = rgb[j + 2];
      data.data[i * 4] = r; data.data[i * 4 + 1] = g; data.data[i * 4 + 2] = b; data.data[i * 4 + 3] = r + g + b ? 255 : 0;
    }
    ctx.putImageData(data, 0, 0);
  }

  const b64rgb = (b64) => { const bin = atob(b64); const a = new Uint8ClampedArray(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return a; };

  /** Shows a preview ({width, height, frames, durations}) on a canvas as LEDs, animated while it is on screen. */
  function paint(canvas, preview, big) {
    if (!canvas) return;
    if (!preview) { anims.delete(canvas); blank(canvas); return; }
    LED.decodePreview(preview);
    let a = anims.get(canvas);
    if (!a) { a = { visible: true }; anims.set(canvas, a); seen.observe(canvas); }
    Object.assign(a, { p: preview, big: !!big, last: -1, style: null });
  }
  function blank(canvas) {
    const size = fit(canvas);
    if (!size) return;
    quickLeds(canvas, new Uint8ClampedArray(32 * 32 * 3), 32, 32, ledStyle());
  }
  function fit(canvas) {
    const css = canvas.clientWidth;
    if (!css) return 0;
    const want = Math.round(css * Math.min(2, window.devicePixelRatio || 1));
    if (canvas.width !== want) { canvas.width = want; canvas.height = want; }
    return want;
  }
  function tick(t) {
    for (const [canvas, a] of anims) {
      if (!canvas.isConnected) { anims.delete(canvas); seen.unobserve(canvas); continue; }
      if (!a.visible) continue;
      const p = a.p, i = p._rgb.length > 1 ? LED.frameAt(p, t) : 0;
      const before = canvas.width, size = fit(canvas);
      if (!size) continue;
      const style = ledStyle();
      if (i === a.last && size === before && style === a.style) continue;
      a.last = i; a.style = style;
      if (a.big && style !== "flat") LED.drawLeds(canvas, p._rgb[i], p.width, p.height, style);
      else quickLeds(canvas, p._rgb[i], p.width, p.height, style);
    }
    setTimeout(() => requestAnimationFrame(tick), 30);  // the LED pictures change a few times a second, not 60
  }
  requestAnimationFrame(tick);

  const FOX_PREVIEW = (() => {
    const rgb = new Uint8ClampedArray(32 * 32 * 3), fox = LED.foxRGB(false);
    for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) for (let k = 0; k < 2; k++) for (let l = 0; l < 2; l++)
      rgb.set(fox.subarray((y * 16 + x) * 3, (y * 16 + x) * 3 + 3), (((y * 2 + k) * 32) + x * 2 + l) * 3);
    return { width: 32, height: 32, frames: [""], durations: [1000], _rgb: [rgb], _total: 1000 };
  })();

  // previews, asked once and kept
  const itemPrev = {};
  const itemPreview = (id) => (itemPrev[id] = itemPrev[id] || api("preview", id).catch(() => null));
  const liveCache = {};
  function livePreview(kind, options, maxAge = 25000) {
    if (options) return api("live_preview", kind, options).catch(() => null);
    const c = liveCache[kind];
    if (c && Date.now() - c.t < maxAge) return c.p;
    const p = api("live_preview", kind).catch(() => { delete liveCache[kind]; return null; });
    liveCache[kind] = { t: Date.now(), p };
    return p;
  }
  /** Repeats fn until the page changes, resting while the app is out of sight. */
  function every(ms, fn) {
    const timer = setInterval(() => { if (!document.hidden) fn(); }, ms);
    const back = () => { if (!document.hidden) fn(); };
    const stop = () => { clearInterval(timer); document.removeEventListener("visibilitychange", back); };
    document.addEventListener("visibilitychange", back);
    on("leave", stop);
    return stop;
  }
  const dropLive = () => { for (const k in liveCache) delete liveCache[k]; };

  // ---------- toasts, sheets ----------

  /** Keeps the messages just above the buttons at the bottom of what is open, whatever the layout: never over them. */
  function placeToasts() {
    const tall = window.innerHeight;
    let top = tall;
    if (sheets.length) top = tall - sheets[sheets.length - 1].el.offsetHeight;
    else for (const el of $$(".tabnav, .fab, .actions, .selbar, .story .ctrl > *")) {
      const r = el.getBoundingClientRect();
      if (r.width && r.right > 1 && r.left < window.innerWidth - 1 && r.bottom > tall * 0.6 && r.top < tall) top = Math.min(top, r.top);
    }
    $("#toasts").style.bottom = `${Math.round(tall - top) + 12}px`;
  }
  window.addEventListener("resize", placeToasts);

  function toast(text, kind = "", ms = 3200) {
    if (!text) return null;
    // the same message again takes the place of the one still up, so tapping twice does not pile them
    $$("#toasts .toast").forEach((x) => { if (x !== progressEl && x.textContent === text) x.remove(); });
    const el = h(`<div class="toast ${kind}">${esc(text)}</div>`);
    $("#toasts").append(el);
    placeToasts();
    if (ms) setTimeout(() => el.remove(), ms);
    return el;
  }
  let progressEl = null;
  function progress(p) {
    if (p.finished) { if (progressEl) progressEl.remove(); progressEl = null; return; }
    if (!progressEl) {
      progressEl = h(`<div class="toast"><span></span><div class="pbar"><i></i></div></div>`);
      $("#toasts").append(progressEl);
      placeToasts();
    }
    $("span", progressEl).textContent = p.label || "Enviando";
    $("i", progressEl).style.width = `${Math.round(100 * (p.done || 0) / Math.max(1, p.total || 1))}%`;
  }

  let sheets = [];
  /** A bottom sheet; the back button closes it. Returns { el, close }. */
  function sheet(title, body, opts = {}) {
    const back = h(`<div class="backdrop"></div>`);
    const el = h(`<div class="sheet"><div class="handle"></div>${title ? `<h3>${esc(title)}</h3>` : ""}</div>`);
    if (typeof body === "string") el.append(h(`<div class="body">${body}</div>`)); else if (body) el.append(body);
    document.body.append(back, el);
    const entry = { el, back, onClose: opts.onClose };
    sheets.push(entry);
    placeToasts();
    history.pushState({ sheet: sheets.length }, "");
    back.addEventListener("click", () => history.back());
    let startY = null;
    $(".handle", el).addEventListener("touchstart", (e) => { startY = e.touches[0].clientY; }, { passive: true });
    el.addEventListener("touchend", (e) => {
      if (startY !== null && e.changedTouches[0].clientY - startY > 60) history.back();
      startY = null;
    });
    return { el, close: () => { if (sheets.includes(entry)) history.back(); } };
  }
  function dropSheet() {
    const entry = sheets.pop();
    if (!entry) return;
    entry.el.remove();
    entry.back.remove();
    placeToasts();
    if (entry.onClose) entry.onClose();
  }
  window.addEventListener("popstate", () => { if (sheets.length) dropSheet(); });

  function confirmSheet(title, text, yes, danger) {
    return new Promise((resolve) => {
      let answered = false;
      const body = h(`<div><div class="body"><p class="muted" style="margin:6px 0 0">${esc(text)}</p></div>
        <div class="row-btns"><button class="btn ghost" data-no>Cancelar</button><button class="btn ${danger ? "bad" : "main"}" data-yes>${esc(yes)}</button></div></div>`);
      const s = sheet(title, body, { onClose: () => { if (!answered) resolve(false); } });
      $("[data-no]", body).onclick = () => s.close();
      $("[data-yes]", body).onclick = () => { answered = true; resolve(true); s.close(); };
    });
  }

  function askText(title, value, placeholder, okLabel = "Salvar") {
    return new Promise((resolve) => {
      let answered = false;
      const body = h(`<div><div class="body"><input class="field" maxlength="60" placeholder="${esc(placeholder || "")}" value="${esc(value || "")}"></div>
        <div class="row-btns"><button class="btn ghost" data-no>Cancelar</button><button class="btn main" data-yes>${esc(okLabel)}</button></div></div>`);
      const s = sheet(title, body, { onClose: () => { if (!answered) resolve(null); } });
      const input = $("input", body);
      setTimeout(() => input.focus(), 250);
      const ok = () => { answered = true; resolve(input.value.trim()); s.close(); };
      $("[data-yes]", body).onclick = ok;
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") ok(); });
      $("[data-no]", body).onclick = () => s.close();
    });
  }

  // ---------- shared widgets ----------

  function chipsRow(list, get, set, cls = "chips") {
    const box = h(`<div class="${cls}"></div>`);
    const draw = () => {
      box.innerHTML = list.map(([v, label, color]) => `<button class="chip ${v === get() ? "on" : ""}" data-v="${esc(v)}">${color ? `<i class="sw" style="background:${color}"></i>` : ""}${esc(label)}</button>`).join("");
    };
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-v]");
      if (!b) return;
      await set(b.dataset.v);
      draw();
    });
    draw();
    box.redraw = draw;
    return box;
  }
  function seg(list, get, set) {
    const box = h(`<div class="seg"></div>`);
    const draw = () => { box.innerHTML = list.map(([v, label]) => `<button class="${v === get() ? "on" : ""}" data-v="${esc(v)}">${esc(label)}</button>`).join(""); };
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-v]");
      if (!b) return;
      await set(b.dataset.v);
      draw();
    });
    draw();
    return box;
  }
  function toggle(label, sub, get, set) {
    const b = h(`<button class="toggle ${get() ? "on" : ""}"><span>${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span><i></i></button>`);
    b.onclick = async () => { await set(!get()); b.classList.toggle("on", !!get()); };
    return b;
  }
  function section(title, content, note) {
    const el = h(`<div class="sec"><div class="cap">${esc(title)}${note ? `<small>${esc(note)}</small>` : ""}</div></div>`);
    if (content) el.append(content);
    return el;
  }

  async function characters() {
    if (!S.chars) S.chars = await api("characters").catch(() => []);
    return S.chars;
  }
  function charPicker(get, set) {
    const box = h(`<div class="chars"></div>`);
    characters().then((list) => {
      box.innerHTML = list.map((c) => `<button data-v="${esc(c.id)}" class="${c.id === get() ? "on" : ""}"><canvas class="px"></canvas><span class="name">${esc(c.name)}</span></button>`).join("")
        + `<button data-new title="Um bichinho novo">${ic("sparkle")}<span class="name">Novo</span></button>`;
      $$("button[data-v]", box).forEach((b, i) => pixels($("canvas", b), b64rgb(list[i].rgb), 16, 16));
    });
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.new !== undefined) {
        const pet = await tryApi("generate_pet");
        if (!pet) return;
        S.chars = null;
        await set(pet.id);
        const fresh = charPicker(get, set);
        box.replaceWith(fresh);
        toast(`Nasceu ${pet.name}!`);
        return;
      }
      $$("button", box).forEach((x) => x.classList.toggle("on", x === b));
      await set(b.dataset.v);
    });
    return box;
  }

  function brightnessSlider(onLabel) {
    const value = S.settings.brightness ?? 100;
    const input = h(`<input type="range" min="5" max="100" step="1" value="${value}">`);
    const paintFill = () => input.style.setProperty("--fill", `${(input.value - 5) / 95 * 100}%`);
    paintFill();
    let timer = null;
    input.addEventListener("input", () => {
      if (!connected()) {  // nothing to dim: it goes back to where it was
        input.value = S.settings.brightness ?? 100;
        toast("Conecte a tela primeiro");
      }
      paintFill();
      S.settings.brightness = Number(input.value);
      if (onLabel) onLabel(input.value);
      clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!connected()) return;
        const v = await tryApi("set_brightness", Number(input.value));
        if (v !== undefined) S.settings.brightness = v;
      }, 250);
    });
    return input;
  }

  /** The brightness with a step of 1 on each side; holding a button keeps going. */
  function brightnessBar(style = "") {
    const bar = h(`<div class="a-bright" style="${style}"><button class="step" data-by="-1" aria-label="Menos brilho">−</button><button class="step" data-by="1" aria-label="Mais brilho">+</button><span></span></div>`);
    const say = (v) => { $("span", bar).textContent = `${v}%`; };
    const slider = brightnessSlider(say);
    bar.insertBefore(slider, $("[data-by='1']", bar));
    say(slider.value);
    $$(".step", bar).forEach((b) => {
      let timer = null;
      const stop = () => { clearTimeout(timer); timer = null; };
      const step = (wait) => {
        slider.value = Number(slider.value) + Number(b.dataset.by);
        slider.dispatchEvent(new Event("input"));
        timer = setTimeout(() => { if (b.isConnected) step(90); }, wait);
      };
      b.addEventListener("pointerdown", (e) => { e.preventDefault(); stop(); step(450); });
      for (const end of ["pointerup", "pointerleave", "pointercancel"]) b.addEventListener(end, stop);
      b.addEventListener("contextmenu", (e) => e.preventDefault());
    });
    return bar;
  }
  function brightnessSheet(onClose) {
    const body = h(`<div><div class="body"></div></div>`);
    $(".body", body).append(brightnessBar("margin:8px 0 0"));
    sheet("Brilho", body, { onClose });
  }

  async function togglePower(button) {
    if (!connected()) { askConnect(); return; }
    const on = !(S.device.info && S.device.info.screenOn === false);
    const v = await tryApi("set_power", !on);
    if (v === undefined) return;
    S.device.info = { ...(S.device.info || {}), screenOn: v };
    if (button) button.classList.toggle("on", v);
    toast(v ? "Tela ligada" : "Tela desligada");
  }

  /** The dot, the display's name and its state; short: the green dot alone says it is connected. */
  function deviceLine(short) {
    const name = S.device.name || S.settings.deviceName || "Tela";
    const line = (dot, text) => `<i class="dot ${dot}"></i><span>${esc(text)}</span>`;
    if (connected()) return line("ok", short ? name : `${name} · conectada`);
    if (linking()) return line("wait", short ? "Conectando…" : `Conectando em ${name}…`);
    if (!S.settings.deviceAddress) return line("", "Toque pra achar a tela");
    return line("", short ? "Desconectada" : `${name} · desconectada`);
  }

  // ---------- connecting ----------

  async function connectSaved() {
    const address = S.settings.deviceAddress;
    if (!address) { scanSheet(); return; }
    const t = toast("Conectando…", "", 0);
    try { S.device = await api("connect", address, S.settings.deviceName); onEvent("device", S.device); toast("Conectada!"); }
    catch (error) { toast(error.message, "error"); }
    finally { t.remove(); }
  }
  function askConnect() {
    toast("Conecte a tela primeiro");
    if (S.device.state !== "connecting" && S.device.state !== "reconnecting") connectSaved();
  }
  function scanSheet() {
    const body = h(`<div><div class="body stack" data-list><p class="muted">Procurando telas por perto…</p></div></div>`);
    const s = sheet("Telas por perto", body);
    (async () => {
      const found = await tryApi("scan");
      const list = $("[data-list]", body);
      if (!found) { list.innerHTML = `<p class="muted">Não deu pra procurar. O Bluetooth está ligado?</p>`; return; }
      if (!found.length) { list.innerHTML = `<p class="muted">Nenhuma tela achada. Ela está ligada e longe de outro aparelho conectado?</p>`; return; }
      list.innerHTML = found.map((d) => `<button class="list-row" data-a="${esc(d.address)}" data-n="${esc(d.name || "")}">${ic("bt")}<span class="t">${esc(d.name || "Tela")}<small>${esc(d.address)} · sinal ${d.rssi ?? "?"}</small></span>${ic("right", "s")}</button>`).join("");
      list.onclick = async (e) => {
        const b = e.target.closest("[data-a]");
        if (!b) return;
        s.close();
        const t = toast("Conectando…", "", 0);
        try {
          S.device = await api("connect", b.dataset.a, b.dataset.n || null);
          S.settings.deviceAddress = b.dataset.a; S.settings.deviceName = b.dataset.n;
          onEvent("device", S.device);
          toast("Conectada!");
        } catch (error) { toast(error.message, "error"); } finally { t.remove(); }
      };
    })();
  }

  // ---------- the live screens and their options ----------

  const SCREENS = {
    clock: { name: "Relógio", icon: "clock", entry: "clock", glow: "255,122,26", show: "Mostrar relógio" },
    pet: { name: "Bichinho", icon: "paw", entry: "pet", glow: "255,95,162", show: "Mostrar bichinho" },
    weather: { name: "Clima", icon: "rain", entry: "weather", glow: "90,140,255", show: "Mostrar clima" },
    spotify: { name: "Spotify", icon: "music", entry: "spotify", glow: "30,215,96", show: "Mostrar Spotify" },
    scene: { name: "Raposa gamer", icon: "phone", entry: "scene", glow: "190,90,255", show: "Mostrar raposa gamer" },
  };
  const SCREEN_IDS = Object.keys(SCREENS);
  /** Every screen in this phone's order, and the ones its first page shows. */
  const orderedScreens = () => [...P.order.filter((id) => SCREENS[id]), ...SCREEN_IDS.filter((id) => !P.order.includes(id))];
  const homeScreens = () => orderedScreens().filter((id) => !P.hidden.includes(id));

  const CLOCK_SCENES = [["classic", "Clássico"], ["sky", "Céu"], ["peek", "Espiando"], ["full", "Completo"]];
  const CLOCK_EXTRAS = [["date", "Data"], ["temp", "Temperatura"], ["none", "Nada"]];
  const CLOCK_COLORS = ["#ff7a1a", "#ffffff", "#ffc23d", "#ff5fa2", "#9d7bff", "#5b9dff", "#3ddc97", "#ff4b4b"];
  const WEATHER_LAYOUTS = [["scene", "Paisagem"], ["fox", "Raposa"], ["info", "Painel"]];
  const PET_SOURCES = [["auto", "Automático"], ["routine", "Rotina"], ["time", "Hora do dia"], ["weather", "Clima"], ["mood", "Humor"]];
  const PET_LOOKS = [["body", "Inteira"], ["face", "Só a cara"]];
  const PET_PERIODS = [["now", "Agora"], ["morning", "Manhã"], ["afternoon", "Tarde"], ["evening", "Noite"], ["night", "Madrugada"]];
  const PET_WEATHERS = [["now", "Agora"], ["clear", "Sol"], ["hot", "Calor"], ["cloudy", "Nublado"], ["rain", "Chuva"], ["storm", "Tempestade"], ["snow", "Neve"], ["cold", "Frio"]];
  const PET_MOODS = [["happy", "Feliz", "#ffc23d"], ["play", "Brincando", "#ff9d3d"], ["calm", "Tranquilo", "#3ecf9a"], ["sleepy", "Com sono", "#8f8fb3"],
    ["sleep", "Dormindo", "#5b5f8a"], ["love", "Apaixonado", "#ff5fa2"], ["angry", "Bravo", "#ff4b4b"], ["sad", "Triste", "#5b9dff"],
    ["surprised", "Surpreso", "#ffe14d"], ["party", "Festa", "#ff7a45"], ["gaming", "Gamer", "#c86bff"], ["work", "Trabalhando", "#3d9bff"],
    ["coffee", "Café", "#c98a4b"], ["study", "Estudando", "#8c7dff"], ["chill", "Relaxando", "#2ec4c4"], ["workout", "Exercício", "#7bd13d"]];
  const PET_BACKGROUNDS = [["none", "Nenhum"], ["ground", "Chão"], ["scene", "Paisagem"]];
  const SPOTIFY_SCENES = [["duo", "Dupla"], ["cover", "Capa"], ["vinyl", "Vinil"]];
  const label = (list, v) => (list.find((x) => x[0] === v) || [v, v])[1];

  // where each screen's options are kept, the call that saves them and the screen that shows them
  const KEPT = { clock: ["clock", "set_clock", "foxclock"], pet: ["pet", "set_pet", "pet"], weather: ["weatherLook", "set_weather_look", "weather"], spotify: ["spotify", "set_spotify", "spotify"], scene: ["gamer", "set_gamer", "scene"] };
  let draft = null;  // {id, value, touched}: options being adjusted, not saved yet
  const setting = (id) => (draft && draft.id === id && draft.value) || S.settings[KEPT[id][0]];
  /** Changes some options of a screen: in the draft while there is one, or saved right away. */
  async function keep(id, part) {
    if (draft && draft.id === id) { draft.value = { ...OPTIONS[id](), ...part }; draft.touched = true; return; }
    // what is chosen counts at once and is saved in order, so a quick second tap does not undo the first
    const [name, call] = KEPT[id], before = S.settings[name], sent = { ...OPTIONS[id](), ...part }, value = { ...(before || {}), ...sent };
    S.settings[name] = value;
    saving = saving.then(async () => {
      const r = await tryApi(call, sent);
      if (S.settings[name] === value) S.settings[name] = r || before;
    });
    await saving;
  }
  let saving = Promise.resolve();
  const clockOpts = () => ({ style: 0, date: true, hour24: true, color: "#ff7a1a", fox: true, character: "fox", scene: "classic", extra: "date", react: true, ...(setting("clock") || {}) });
  // where the user plays: the fox and the pet hold the same machine
  const MACHINES = [["auto", "Automático"], ["phone", "Celular"], ["deck", "Steam Deck"], ["ps5", "PS5"], ["laptop", "Notebook"], ["desktop", "Desktop"]];
  const MACHINE_ON = { phone: "Jogando no celular", deck: "Jogando no Steam Deck", ps5: "Jogando no PS5", laptop: "Jogando no notebook", desktop: "Jogando no desktop" };
  const machinePick = () => (setting("scene") || {}).device || "auto";
  const machine = () => (machinePick() === "auto" ? "phone" : machinePick());  // this interface is the phone's
  const setMachine = async (device) => { await keep("scene", { device }); dropLive(); };
  const ROUTINE = [  // the week the core starts with
    { days: [1, 1, 1, 1, 1, 0, 0], from: "08:00", to: "10:00", mood: "coffee" }, { days: [1, 1, 1, 1, 1, 0, 0], from: "10:00", to: "22:00", mood: "work" },
    { days: [0, 0, 0, 0, 0, 1, 1], from: "10:00", to: "00:00", mood: "gaming" }, { days: [1, 1, 1, 1, 1, 1, 1], from: "00:00", to: "07:00", mood: "sleep" }];
  const petOpts = () => ({ character: "fox", look: "body", source: "auto", period: "now", weather: "now", mood: "happy", background: "none", dress: true, surprises: false, routine: ROUTINE, ...(setting("pet") || {}) });
  const lookOpts = () => ({ character: "fox", layout: "scene", unit: "C", react: true, refresh: 15, ...(setting("weather") || {}) });
  const spotifyOpts = () => ({ scene: "duo", react: true, skip: false, ...(setting("spotify") || {}) });

  const OPTIONS = { clock: clockOpts, pet: petOpts, weather: lookOpts, spotify: spotifyOpts, scene: () => ({ device: machinePick() }) };

  /** One of the display's own clocks, drawn like the panel does. */
  function panelClock(o) {
    const times = [...Array(8)].map((_, i) => i * 500 + 500);
    return { width: 32, height: 32, frames: times.map(() => ""), durations: times.map(() => 500), _total: 4000,
      _rgb: times.map((t) => window.KPClocks.frame({ ...o, date: false }, t, 32, 32)) };
  }
  const clockPreview = () => (clockOpts().fox === false ? Promise.resolve(panelClock(clockOpts())) : livePreview("foxclock"));

  /** The weather for the cards. The core decides when to fetch it again; here it is asked every few minutes. */
  let weatherAt = 0;
  async function weatherNow() {
    if (S.weather && Date.now() - weatherAt < 300000) return S.weather;
    weatherAt = Date.now();
    S.weather = await api("weather_info", false).catch(() => S.weather);
    return S.weather;
  }

  /** The preview of a live screen as it is set now, or as it is being adjusted. */
  async function screenPreview(id) {
    if (id === "clock" && clockOpts().fox === false) return panelClock(clockOpts());
    if (draft && draft.id === id && draft.value) return livePreview(KEPT[id][2], draft.value);
    if (id === "clock") return livePreview("foxclock");
    return livePreview(id);
  }

  /** A short line about how a screen is set, for cards and tiles. */
  function screenNote(id, plain) {
    if (!plain && showingScreen() === id) return "No painel agora";
    if (id === "clock") { const o = clockOpts(); return o.fox === false ? window.KPClocks.styles[o.style][0] : `${label(CLOCK_SCENES, o.scene)} · ${label(CLOCK_EXTRAS, o.extra)}`; }
    if (id === "pet") { const o = petOpts(); return o.source === "mood" ? label(PET_MOODS, o.mood) : label(PET_SOURCES, o.source); }
    if (id === "weather") {
      const w = S.weather;
      if (!S.settings.weatherPlace) return "Escolha o lugar";
      return w && w.weather && w.weather.temp !== undefined ? `${Math.round(w.weather.temp)}° · ${S.settings.weatherPlace.name}` : S.settings.weatherPlace.name;
    }
    if (id === "spotify") return label(SPOTIFY_SCENES, spotifyOpts().scene);
    if (id === "scene") return MACHINE_ON[machine()] || "Jogando";
    return "";
  }

  function showingScreen() {
    const k = S.live.pinned || S.live.showing;
    if (k === "foxclock" || k === "clock") return "clock";
    return SCREENS[k] ? k : null;
  }

  // ---------- the pet's week ----------

  const DAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
  const minutes = (t) => { const [a, b] = String(t).split(":").map(Number); return a * 60 + b; };
  const moodColor = (m) => (PET_MOODS.find((x) => x[0] === m) || [])[2] || "transparent";
  /** The mood of the last moment that covers a minute of a day (0 is Monday), as the core sees it. */
  function moodAt(rules, day, minute) {
    let found = null;
    for (const r of rules) {
      const a = minutes(r.from), b = minutes(r.to);
      const hit = a < b ? r.days[day] && minute >= a && minute < b
        : a > b ? (r.days[day] && minute >= a) || (r.days[(day + 6) % 7] && minute < b) : r.days[day];
      if (hit) found = r.mood;
    }
    return found;
  }
  function daysLabel(days) {
    const on = days.map((d, i) => (d ? i : -1)).filter((i) => i >= 0), key = days.join("");
    if (key === "1111111") return "Todos os dias";
    if (key === "1111100") return "Seg a sex";
    if (key === "0000011") return "Fim de semana";
    return on.map((i) => DAYS[i]).join(", ");
  }

  /** The week in colors and its moments; a tap on one opens it. */
  function routineEditor(get, set) {
    const box = h(`<div class="sec routine"><div class="cap">A semana dele</div><div class="week"></div><div class="stack" data-rules></div><button class="btn ghost" data-new>${ic("plus", "s")}Novo momento</button><p class="hint">Fora desses horários ele segue a hora do dia. Se dois momentos se cruzam, vale o de baixo.</p></div>`);
    const draw = () => {
      const rules = get() || [], today = (new Date().getDay() + 6) % 7;
      $(".week", box).innerHTML = DAYS.map((name, day) => {
        const stops = [];
        for (let i = 0; i < 48; i++) stops.push(`${moodColor(moodAt(rules, day, i * 30))} ${(i / 48) * 100}% ${((i + 1) / 48) * 100}%`);
        return `<span class="${day === today ? "today" : ""}">${name}</span><i style="background-image:linear-gradient(90deg,${stops.join(",")})"></i>`;
      }).join("") + `<span></span><small><b>0h</b><b>6h</b><b>12h</b><b>18h</b><b>24h</b></small>`;
      $("[data-rules]", box).innerHTML = rules.map((r, i) => `<button class="list-row" data-i="${i}"><i class="sw" style="background:${moodColor(r.mood)}"></i><span class="t">${esc(label(PET_MOODS, r.mood))}<small>${daysLabel(r.days)} · ${r.from === r.to ? "o dia todo" : `${r.from} às ${r.to}`}</small></span>${ic("right", "s")}</button>`).join("");
      $("[data-new]", box).classList.toggle("hidden", rules.length >= 16);
    };
    const open = (index) => {
      const rules = get() || [], isNew = index === rules.length;
      const r = isNew ? { days: [1, 1, 1, 1, 1, 1, 1], from: "12:00", to: "13:00", mood: "happy" } : { ...rules[index], days: [...rules[index].days] };
      const body = h(`<div></div>`);
      const days = h(`<div class="days">${DAYS.map((n, i) => `<button data-d="${i}" class="${r.days[i] ? "on" : ""}">${n}</button>`).join("")}</div>`);
      days.onclick = (e) => { const b = e.target.closest("[data-d]"); if (!b) return; const i = Number(b.dataset.d); r.days[i] = r.days[i] ? 0 : 1; b.classList.toggle("on", !!r.days[i]); };
      const hours = h(`<div class="hours2"><label>Das<input class="field" type="time" value="${r.from}" data-from></label><label>Até<input class="field" type="time" value="${r.to}" data-to></label></div>`);
      const act = h(`<div class="row-btns">${isNew ? "" : `<button class="btn ghost" data-del>${ic("trash", "s")}Apagar</button>`}<button class="btn main" data-ok>${ic("check", "s")}Pronto</button></div>`);
      body.append(section("Dias", days), section("Horário", hours), section("Como ele fica", chipsRow(PET_MOODS, () => r.mood, (v) => { r.mood = v; })), act);
      const s = sheet(isNew ? "Novo momento" : "Mudar momento", body);
      const put = async (next) => { await set(next); draw(); s.close(); };
      $("[data-ok]", act).onclick = () => {
        if (!r.days.some(Boolean)) { toast("Marque pelo menos um dia"); return; }
        r.from = $("[data-from]", hours).value || r.from;
        r.to = $("[data-to]", hours).value || r.to;
        const next = rules.slice();
        next[index] = r;
        put(next);
      };
      if (!isNew) $("[data-del]", act).onclick = () => put(rules.filter((_, i) => i !== index));
    };
    $("[data-rules]", box).onclick = (e) => { const b = e.target.closest("[data-i]"); if (b) open(Number(b.dataset.i)); };
    $("[data-new]", box).onclick = () => open((get() || []).length);
    draw();
    return box;
  }

  /** The options of a live screen. changed() runs after each change (to redraw a preview). */
  function screenOptions(id, changed) {
    const box = h(`<div></div>`);
    const after = () => { dropLive(); if (changed) changed(); };
    if (id === "clock") {
      const save = async (part) => {
        await keep("clock", part);
        after();
      };
      const draw = () => {
        box.innerHTML = "";
        const o = clockOpts(), fox = o.fox !== false;
        box.append(section("Tipo de relógio", seg([["fox", "Com bichinho"], ["panel", "Sem bichinho"]], () => (fox ? "fox" : "panel"), async (v) => { await save({ fox: v === "fox" }); draw(); })));
        if (fox) {
          box.append(section("Quem", charPicker(() => clockOpts().character, (v) => save({ character: v }))));
          const scenes = h(`<div class="scenes"></div>`);
          scenes.innerHTML = CLOCK_SCENES.map(([v, n]) => `<button data-v="${v}" class="${v === o.scene ? "on" : ""}"><canvas class="led"></canvas>${n}</button>`).join("");
          CLOCK_SCENES.forEach(([v], i) => livePreview("foxclock", { ...o, scene: v }).then((p) => paint($$("canvas", scenes)[i], p)));
          scenes.onclick = async (e) => {
            const b = e.target.closest("[data-v]");
            if (!b) return;
            $$("button", scenes).forEach((x) => x.classList.toggle("on", x === b));
            await save({ scene: b.dataset.v });
          };
          box.append(section("Cena", scenes));
          box.append(section("Embaixo da hora", chipsRow(CLOCK_EXTRAS, () => clockOpts().extra, (v) => {
            if (v === "temp" && !S.settings.weatherPlace) toast("Escolha o lugar na página Clima pra ver a temperatura");
            return save({ extra: v, date: v === "date" });
          })));
          box.append(h(`<div class="sec stack"></div>`));
          box.lastChild.append(toggle("24 horas", "", () => clockOpts().hour24, (v) => save({ hour24: v })),
            toggle("Reage ao clima", "Guarda-chuva na chuva, gorro no frio", () => clockOpts().react, (v) => save({ react: v })));
        } else {
          const faces = h(`<div class="scenes faces"></div>`);
          faces.innerHTML = window.KPClocks.styles.map(([n], i) => `<button data-v="${i}" class="${i === o.style ? "on" : ""}"><canvas class="led"></canvas>${esc(n)}</button>`).join("");
          const drawFaces = () => $$("canvas", faces).forEach((c, i) => paint(c, panelClock({ ...clockOpts(), style: i })));
          faces.onclick = async (e) => {
            const b = e.target.closest("[data-v]");
            if (!b) return;
            $$("button", faces).forEach((x) => x.classList.toggle("on", x === b));
            await save({ style: Number(b.dataset.v) });
          };
          box.append(section("Modelo", faces));
          requestAnimationFrame(drawFaces);
          const sw = h(`<div class="swatches"></div>`);
          sw.innerHTML = CLOCK_COLORS.map((c) => `<button data-c="${c}" style="background:${c}" class="${c === o.color ? "on" : ""}"></button>`).join("");
          sw.onclick = async (e) => { const b = e.target.closest("[data-c]"); if (!b) return; $$("button", sw).forEach((x) => x.classList.toggle("on", x === b)); await save({ color: b.dataset.c }); drawFaces(); };
          box.append(section("Cor", sw));
          box.append(h(`<div class="sec stack"></div>`));
          box.lastChild.append(toggle("Data", "", () => clockOpts().date, (v) => save({ date: v, extra: v ? "date" : "none" })),
            toggle("24 horas", "", () => clockOpts().hour24, async (v) => { await save({ hour24: v }); drawFaces(); }));
          box.append(h(`<p class="hint" style="padding:0 20px">São os relógios que já vêm no painel. A prévia é aproximada.</p>`));
        }
      };
      draw();
    } else if (id === "pet") {
      const save = async (part) => {
        await keep("pet", part);
        after();
      };
      const sub = h(`<div></div>`);
      const drawSub = () => {
        sub.innerHTML = "";
        const o = petOpts();
        if (o.source === "time") sub.append(section("Momento", chipsRow(PET_PERIODS, () => petOpts().period, (v) => save({ period: v }))));
        if (o.source === "weather") sub.append(section("Tempo", chipsRow(PET_WEATHERS, () => petOpts().weather, (v) => save({ weather: v }))));
        if (o.source === "mood") sub.append(section("Humor", chipsRow(PET_MOODS, () => petOpts().mood, (v) => save({ mood: v }))));
        if (o.source === "routine") sub.append(routineEditor(() => petOpts().routine, (routine) => save({ routine })));
        if (o.source === "auto") sub.append(h(`<p class="hint" style="padding:0 20px">Vive sozinho: feliz de manhã, brincando à tarde, tranquilo à noite e dormindo de madrugada.</p>`));
      };
      box.append(section("Quem", charPicker(() => petOpts().character, (v) => save({ character: v }))));
      box.append(section("Visual", seg(PET_LOOKS, () => petOpts().look, (v) => save({ look: v }))));
      box.append(section("O que guia o humor", chipsRow(PET_SOURCES, () => petOpts().source, async (v) => { await save({ source: v }); drawSub(); })));
      box.append(sub);
      drawSub();
      box.append(section("Fundo", chipsRow(PET_BACKGROUNDS, () => petOpts().background, (v) => save({ background: v }))));
      const t = h(`<div class="sec stack"></div>`);
      t.append(toggle("Veste o clima", "Guarda-chuva, gorro, óculos de sol", () => petOpts().dress, (v) => save({ dress: v })),
        toggle("Surpresas", "De vez em quando ele apronta alguma", () => petOpts().surprises, (v) => save({ surprises: v })));
      box.append(t);
    } else if (id === "weather") {
      const save = async (part) => {
        await keep("weather", part);
        after();
      };
      const place = h(`<button class="list-row">${ic("pin2")}<span class="t"><span data-name></span><small data-sub></small></span><span class="muted" style="font-size:13px">trocar</span></button>`);
      const drawPlace = () => {
        const p = S.settings.weatherPlace, w = S.weather && S.weather.weather;
        $("[data-name]", place).textContent = p ? p.name : "Escolher lugar";
        $("[data-sub]", place).textContent = p ? (w && w.temp !== undefined ? `${Math.round(w.temp)}° agora` : "") : "CEP ou nome da cidade";
      };
      drawPlace();
      weatherNow().then(drawPlace);
      place.onclick = async () => {
        const q = await askText("Lugar do clima", (S.settings.weatherPlace || {}).query || "", "CEP ou cidade, ex: Curitiba", "Buscar");
        if (!q) return;
        const t = toast("Buscando…", "", 0);
        const r = await tryApi("set_weather_place", q);
        t.remove();
        if (!r) return;
        S.settings.weatherPlace = r.place;
        S.weather = r;
        drawPlace();
        after();
      };
      box.append(section("Lugar", place));
      const chars = section("Quem aparece", charPicker(() => lookOpts().character, (v) => save({ character: v })));
      const showChars = () => chars.classList.toggle("hidden", lookOpts().layout === "info");
      box.append(section("Visual", seg(WEATHER_LAYOUTS, () => lookOpts().layout, async (v) => { await save({ layout: v }); showChars(); })));
      box.append(chars);
      showChars();
      box.append(section("Unidade", seg([["C", "Celsius"], ["F", "Fahrenheit"]], () => lookOpts().unit, (v) => save({ unit: v }))));
      box.append(section("Atualizar a cada", chipsRow([[5, "5 min"], [10, "10 min"], [15, "15 min"], [30, "30 min"]].map(([v, n]) => [String(v), n]), () => String(lookOpts().refresh), (v) => save({ refresh: Number(v) }))));
      const t = h(`<div class="sec stack"></div>`);
      t.append(toggle("O bichinho reage", "Se molha, sente frio, curte o sol", () => lookOpts().react, (v) => save({ react: v })));
      box.append(t);
    } else if (id === "spotify") {
      const save = async (part) => {
        await keep("spotify", part);
        after();
      };
      const song = h(`<div class="sec"></div>`);
      const phone = window.KPAndroid && window.KPAndroid.song ? window.KPAndroid : null;
      // on the phone Android answers by itself: asking the core draws the whole screen again, and that holds the display
      const look = async () => {
        if (!phone) return api("spotify_info");
        if (!phone.musicAllowed()) return { ask: true };
        const raw = phone.song();
        return { supported: true, song: raw ? JSON.parse(raw) : null };
      };
      let last = null;
      const drawSong = async () => {
        let info;
        try { info = await look(); } catch { return; }
        const now = info.ask ? "ask" : info.song ? [info.song.title, info.song.artist, info.song.playing].join("\n") : "none";
        if (now === last) return;
        const first = last === null;
        last = now;
        if (info.ask) {
          song.innerHTML = `<button class="list-row">${ic("music")}<span class="t">Deixar ler o Spotify<small>Ligue o Kitsune Pixel na tela que abrir. Só a música é lida, nenhuma notificação.</small></span>${ic("right", "s")}</button>`;
          $("button", song).onclick = () => phone.askMusic();
        } else if (!info.supported) song.innerHTML = `<p class="hint" style="margin:0">Aqui a música tocando não é lida: a tela mostra o aviso de abrir o Spotify.</p>`;
        else if (info.song) song.innerHTML = `<div class="list-row">${ic("music")}<span class="t">${esc(info.song.title || "")}<small>${esc(info.song.artist || "")}${info.song.playing ? "" : " · pausada"}</small></span></div>`;
        else song.innerHTML = `<p class="hint" style="margin:0">Nada tocando no Spotify agora.</p>`;
        // the core looks every 2 s: the preview is drawn once it knows the new song
        if (!first) setTimeout(() => { if (box.isConnected) after(); }, 2500);
      };
      drawSong();
      const stop = every(phone ? 2000 : 10000, () => { if (box.isConnected) drawSong(); else stop(); });  // its sheet closed
      box.append(song);
      box.append(section("Cena", seg(SPOTIFY_SCENES, () => spotifyOpts().scene, (v) => save({ scene: v }))));
      const t = h(`<div class="sec stack"></div>`);
      t.append(toggle("Os bichinhos ouvem junto", "Fones e dancinha no ritmo", () => spotifyOpts().react, (v) => save({ react: v })),
        toggle("Pular quando nada toca", "Na playlist, ele some se o Spotify estiver fechado", () => spotifyOpts().skip, (v) => save({ skip: v })));
      box.append(t);
    } else if (id === "scene") {
      box.append(section("Onde você joga", chipsRow(MACHINES, machinePick, async (v) => { await setMachine(v); after(); })));
      box.append(h(`<p class="hint" style="padding:0 20px">Ela joga sozinha no aparelho escolhido. Com o Spotify tocando, os fones acendem no ritmo.</p>`));
    }
    return box;
  }

  async function showScreen(id, button) {
    if (!connected()) { askConnect(); return false; }
    if (id === "weather" && !S.settings.weatherPlace) { toast("Escolha o lugar primeiro"); return false; }
    if (button) button.setAttribute("disabled", "");
    try {
      if (id === "clock" && clockOpts().fox === false) { await api("show_clock", clockOpts()); S.last = { label: "Relógio", clock: true }; }
      else { S.live = await api("show_live", id === "clock" ? "foxclock" : id); S.last = null; }
      toast(`${SCREENS[id].name} no painel`);
      onEvent("live", S.live);
      return true;
    } catch (error) { toast(error.message, "error"); return false; }
    finally { if (button) button.removeAttribute("disabled"); }
  }

  async function addToPlaylist(entries) {
    const slots = S.playlist.slice(), before = S.playlist;
    let added = 0;
    for (const entry of entries) {
      const i = slots.findIndex((x) => !x);
      if (i < 0) break;
      slots[i] = entry;
      added++;
    }
    if (!added) { toast("A playlist está cheia (12 lugares)"); return; }
    S.playlist = slots;  // at once: a second tap adds to this one
    const r = await tryApi("set_playlist", slots);
    if (S.playlist === slots) S.playlist = r || before;
    if (!r) return;
    toast(added === 1 ? "Foi pra playlist" : `${added} foram pra playlist`);
    if (added < entries.length) toast(`${entries.length - added} não couberam: a playlist tem 12 lugares`);
  }

  // ---------- pages shared by every layout ----------

  function bar(title, right = "") {
    const el = h(`<div class="bar"><button class="round" data-back>${ic("left", "s")}</button><h2>${esc(title)}</h2>${right}</div>`);
    $("[data-back]", el).onclick = goBack;
    if (P.layout === "a" && ["playlist", "gifs", "settings"].includes(route().name)) $("[data-back]", el).remove();
    return el;
  }

  function screenPage(id) {
    const sc = SCREENS[id];
    const page = h(`<div class="page"></div>`);
    page.append(bar(sc.name));
    const hero = h(`<div class="hero"><div class="ledframe"><canvas class="led"></canvas></div></div>`);
    page.append(hero);
    const canvas = $("canvas", hero);
    const refresh = async () => paint(canvas, await screenPreview(id), true);
    refresh();
    page.append(screenOptions(id, refresh));
    const act = h(`<div class="actions"><button class="btn ghost" data-add>${ic("plus", "s")}Playlist</button><button class="btn main" data-show>${ic("send", "s")}${esc(sc.show)}</button></div>`);
    $("[data-add]", act).onclick = () => addToPlaylist([{ live: sc.entry, time: 15 }]);
    $("[data-show]", act).onclick = (e) => showScreen(id, e.currentTarget);
    page.append(act);
    every(30000, refresh);
    return page;
  }

  // GIFs
  let importNow = false;
  function gifsPage() {
    const page = h(`<div class="page"></div>`);
    page.append(bar("GIFs", `<button class="round accent" data-imp>${ic("upload", "s")}</button>`));
    const state = { tab: "lib", sel: new Set() };
    const tabs = h(`<div class="tabs"></div>`);
    const grid = h(`<div class="lib"></div>`);
    const selbar = h(`<div class="selbar hidden"><span></span><button class="btn ghost" data-trash>${ic("trash", "s")}</button><button class="btn ghost" data-pl>${ic("list", "s")}Playlist</button><button class="btn main" data-done>${ic("check", "s")}</button></div>`);
    page.append(tabs, grid, selbar);
    const input = h(`<input type="file" multiple accept="image/gif,image/png,image/jpeg,image/webp,image/bmp,.gif,.png,.jpg,.jpeg,.webp,.bmp" hidden>`);
    page.append(input);
    $("[data-imp]", page).onclick = () => input.click();
    if (importNow) setTimeout(() => input.click(), 60);  // came here from an Importar button
    importNow = false;
    // some galleries give a name without its ending, and the core goes by it
    const ENDINGS = { "image/gif": ".gif", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/bmp": ".bmp" };
    const fullName = (file) => (/\.(gif|png|apng|jpe?g|webp|bmp)$/i.test(file.name) ? file.name : `${file.name.replace(/\.\w{2,5}$/, "") || "Imagem"}${ENDINGS[file.type] || ""}`);
    input.onchange = async () => {
      const files = [...input.files], added = [];
      input.value = "";
      for (const file of files) {
        if (/^image\/(heic|heif|avif)/.test(file.type) || /\.(heic|heif|avif)$/i.test(file.name)) {
          toast(`${file.name}: esse formato de foto não abre aqui. Salve como JPEG e tente de novo.`, "error", 6000);
          continue;
        }
        const t = toast(`Importando ${file.name}…`, "", 0);
        const data = await new Promise((resolve) => { const r = new FileReader(); r.onload = () => resolve(r.result); r.onerror = () => resolve(null); r.readAsDataURL(file); });
        const item = data && await tryApi("import_data", fullName(file), data);
        t.remove();
        if (!data) toast(`Não consegui abrir ${file.name}`);
        if (item) { addItem(item); added.push(item); }
      }
      state.tab = "lib";
      draw();
      if (added.length === 1) itemSheet(added[0].id, draw);  // ready to be adjusted and sent
      else if (added.length) toast(`${added.length} imagens na biblioteca`);
    };

    const drawTabs = () => {
      tabs.innerHTML = `<button class="chip ${state.tab === "lib" ? "on" : ""}" data-t="lib">Biblioteca · ${S.items.length}</button><button class="chip ${state.tab === "models" ? "on" : ""}" data-t="models">Modelos</button>`;
    };
    tabs.onclick = (e) => { const b = e.target.closest("[data-t]"); if (!b) return; state.tab = b.dataset.t; state.sel.clear(); draw(); };

    const drawSel = () => {
      selbar.classList.toggle("hidden", !state.sel.size);
      $("span", selbar).textContent = `${state.sel.size} escolhido${state.sel.size > 1 ? "s" : ""}`;
      $$(".g", grid).forEach((g) => g.classList.toggle("sel", state.sel.has(g.dataset.id)));
    };
    $("[data-done]", selbar).onclick = () => { state.sel.clear(); drawSel(); };
    $("[data-pl]", selbar).onclick = async () => { await addToPlaylist([...state.sel].map((id) => ({ item: id, time: 10 }))); state.sel.clear(); drawSel(); };
    $("[data-trash]", selbar).onclick = async () => {
      const n = state.sel.size;
      if (!await confirmSheet(`Apagar ${n} GIF${n > 1 ? "s" : ""}?`, "Saem da biblioteca deste celular e da playlist. Não dá pra desfazer.", "Apagar", true)) return;
      for (const id of state.sel) {
        const r = await tryApi("delete_item", id);
        if (r) { S.items = S.items.filter((x) => x.id !== id); S.playlist = r.playlist; }
      }
      state.sel.clear();
      draw();
    };

    async function drawModels() {
      grid.innerHTML = `<p class="muted" style="grid-column:1/-1">Carregando modelos…</p>`;
      const list = await api("models").catch(() => []);
      if (state.tab !== "models") return;
      grid.innerHTML = list.map((m) => `<button class="g" data-m="${esc(m.id)}"><canvas class="led"></canvas><small>${esc(m.name)}</small></button>`).join("");
      $$("canvas", grid).forEach((c, i) => paint(c, list[i].preview));
    }

    function draw() {
      drawTabs();
      if (state.tab === "models") { drawModels(); drawSel(); return; }
      grid.innerHTML = S.items.map((it) => `<button class="g" data-id="${esc(it.id)}"><canvas class="led"></canvas><small>${esc(it.name)}</small></button>`).join("")
        + `<button class="g" data-new><span class="imp">${ic("plus")}</span><small>Importar</small></button>`;
      $$(".g[data-id]", grid).forEach((g) => itemPreview(g.dataset.id).then((p) => paint($("canvas", g), p)));
      drawSel();
    }

    let pressTimer = null, pressed = false;
    grid.addEventListener("pointerdown", (e) => {
      const g = e.target.closest(".g[data-id]");
      pressed = false;
      if (!g) return;
      pressTimer = setTimeout(() => { pressed = true; state.sel.add(g.dataset.id); drawSel(); navigator.vibrate && navigator.vibrate(15); }, 450);
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach((k) => grid.addEventListener(k, () => clearTimeout(pressTimer)));
    grid.addEventListener("scroll", () => clearTimeout(pressTimer));
    grid.addEventListener("click", async (e) => {
      if (pressed) { pressed = false; return; }
      const m = e.target.closest("[data-m]");
      if (m) {
        const item = await tryApi("add_model", m.dataset.m);
        if (item) { addItem(item); toast(`${item.name} foi pra biblioteca`); drawTabs(); }
        return;
      }
      if (e.target.closest("[data-new]")) { input.click(); return; }
      const g = e.target.closest(".g[data-id]");
      if (!g) return;
      if (state.sel.size) {
        state.sel.has(g.dataset.id) ? state.sel.delete(g.dataset.id) : state.sel.add(g.dataset.id);
        drawSel();
        return;
      }
      itemSheet(g.dataset.id, draw);
    });
    on("shared", draw);
    draw();
    return page;
  }

  const FITS = [["fill", "Preencher"], ["fit", "Caber"], ["stretch", "Esticar"]];

  let framing = false;
  /** Zoom and framing of a picture, right on its LED preview: a finger drags it, two zoom. Saved only by Salvar. */
  async function frameSheet(item, onSaved) {
    if (framing) return;  // a double tap opens it once
    framing = true;
    const info = await tryApi("source_info", item.id);
    framing = false;
    if (!info) return;
    const W = info.width, H = info.height, p = { ...item.params };
    const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
    let touched = false;
    const body = h(`<div>
      <div class="peek"><div class="ledframe framing"><canvas class="led"></canvas></div><p class="muted">Arraste pra enquadrar, use dois dedos pra dar zoom</p></div>
      <div class="sec"><div class="cap">Tamanho</div><div class="a-bright" style="margin:0"><button class="step" data-by="-0.1" aria-label="Menor">−</button><input type="range" min="1" max="8" step="0.05"><button class="step" data-by="0.1" aria-label="Maior">+</button><span></span></div></div>
    </div>`);
    const canvas = $("canvas", body), slider = $("input", body);

    // a long animation takes the core over a second: under the finger the first frame is drawn right here, and the core
    // draws the real thing once the finger rests, one picture at a time
    const still = new Image(), tiny = h(`<canvas width="32" height="32"></canvas>`), ctx = tiny.getContext("2d", { willReadFrequently: true });
    still.src = info.dataUrl;
    const sketch = () => {
      if (!still.naturalWidth || p.follow) return;
      const v = view(p.zoom), k = still.naturalWidth / W, x = W / 2 + p.pan_x * (W - v.w) / 2 - v.w / 2, y = H / 2 + p.pan_y * (H - v.h) / 2 - v.h / 2;
      const s = 32 / Math.max(v.w, v.h), [tw, th] = p.fit === "fit" ? [v.w * s, v.h * s] : [32, 32];
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.fillStyle = p.background || "#000";
      ctx.fillRect(0, 0, 32, 32);
      ctx.translate(16, 16);
      if (p.flip) ctx.scale(-1, 1);
      ctx.rotate(p.rotate * Math.PI / 180);
      ctx.imageSmoothingEnabled = p.resample !== "pixel";
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(still, x * k, y * k, v.w * k, v.h * k, -tw / 2, -th / 2, tw, th);
      const px = ctx.getImageData(0, 0, 32, 32).data, rgb = new Uint8ClampedArray(32 * 32 * 3);
      for (let i = 0; i < 1024; i++) rgb.set(px.subarray(i * 4, i * 4 + 3), i * 3);
      paint(canvas, { width: 32, height: 32, frames: [""], durations: [1000], _rgb: [rgb], _total: 1000 }, true);
    };
    let drawing = false, again = false, wait = null;
    const draw = async () => {
      wait = null;
      if (drawing) { again = true; return; }
      drawing = true;
      do {
        again = false;
        const r = await api("render", item.id, p).catch(() => null);
        if (r && !again && !wait) paint(canvas, r, true);  // not over a newer change
      } while (again && canvas.isConnected);
      drawing = false;
    };
    const sync = () => {
      slider.value = p.zoom;
      slider.style.setProperty("--fill", `${(p.zoom - 1) / 7 * 100}%`);
      $(".a-bright span", body).textContent = `${p.zoom.toFixed(1).replace(".", ",")}x`;
      const v = view(p.zoom), room = W - v.w > 1 || H - v.h > 1;
      $(".peek p", body).textContent = room ? "Arraste pra enquadrar, use dois dedos pra dar zoom" : "Aparece inteiro: aumente pra poder arrastar";
    };
    const change = (part) => {
      Object.assign(p, part);
      touched = true;
      sync();
      sketch();
      clearTimeout(wait);
      wait = setTimeout(draw, 220);
    };

    // the part of the picture that is shown, same math as convert.crop_box, and how much of it one screen pixel is
    const view = (zoom) => {
      const side = Math.min(W, H) / zoom;
      const w = p.fit === "fill" ? side : W / zoom, t = p.fit === "fill" ? side : H / zoom, css = canvas.clientWidth || 1;
      const u = p.fit === "fit" ? [Math.max(w, t) / css, Math.max(w, t) / css] : [w / css, t / css];
      return { w, h: t, u };
    };
    const pan = (center, size, total) => (total - size > 0.5 ? Math.round(clamp((center - total / 2) / ((total - size) / 2), -1, 1) * 1000) / 1000 : 0);
    /** A point of the preview, from its middle, before the turn and the mirror. */
    const unturn = ([x, y]) => {
      if (p.flip) x = -x;
      for (let i = 0; i < p.rotate / 90; i++) [x, y] = [y, -x];
      return [x, y];
    };
    const fingers = new Map();
    const grip = () => {
      const r = canvas.getBoundingClientRect(), at = [...fingers.values()].slice(0, 2);
      const mid = [0, 1].map((k) => at.reduce((a, f) => a + f[k], 0) / at.length);
      return { at: unturn([mid[0] - r.left - r.width / 2, mid[1] - r.top - r.height / 2]),
        apart: at.length > 1 ? Math.hypot(at[0][0] - at[1][0], at[0][1] - at[1][1]) : 0 };
    };
    let held = null, zoomTo = p.zoom;
    const hold = () => { held = fingers.size ? grip() : null; zoomTo = p.zoom; };
    canvas.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      try { canvas.setPointerCapture(e.pointerId); } catch (_) { /* the finger is already up */ }
      fingers.set(e.pointerId, [e.clientX, e.clientY]);
      hold();
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!fingers.has(e.pointerId)) return;
      fingers.set(e.pointerId, [e.clientX, e.clientY]);
      const now = grip(), a = view(p.zoom);
      if (held.apart && now.apart) zoomTo = clamp(zoomTo * now.apart / held.apart, 1, 8);
      const zoom = Math.round(zoomTo * 100) / 100, b = view(zoom);
      // what was under the fingers stays under them
      const cx = W / 2 + p.pan_x * (W - a.w) / 2 + held.at[0] * a.u[0] - now.at[0] * b.u[0];
      const cy = H / 2 + p.pan_y * (H - a.h) / 2 + held.at[1] * a.u[1] - now.at[1] * b.u[1];
      held = now;
      if (p.follow) { p.follow = false; follow.classList.remove("on"); }  // framed by hand from here on
      change({ zoom, pan_x: pan(cx, b.w, W), pan_y: pan(cy, b.h, H) });
    });
    for (const end of ["pointerup", "pointercancel"]) canvas.addEventListener(end, (e) => { fingers.delete(e.pointerId); hold(); });

    slider.addEventListener("input", () => change({ zoom: Number(slider.value) }));
    $$(".step", body).forEach((b) => { b.onclick = () => change({ zoom: Math.round(clamp(p.zoom + Number(b.dataset.by), 1, 8) * 100) / 100 }); });

    const fits = section("Na telinha", seg(FITS, () => p.fit, (v) => change({ fit: v })));
    const follow = toggle("Seguir o desenho", "O enquadramento anda junto com ele", () => p.follow, (v) => change({ follow: v }));
    const tools = h(`<div class="chips"><button class="chip" data-find>${ic("search", "xs")}Achar o desenho</button><button class="chip" data-turn>${ic("refresh", "xs")}Girar</button><button class="chip" data-flip>${ic("flip", "xs")}Espelhar</button><button class="chip" data-reset>${ic("x", "xs")}Sem ajuste</button></div>`);
    const extra = section("Ajudas", tools);
    if (info.frames > 1) { follow.style.marginTop = "10px"; extra.append(follow); }
    body.append(fits, extra);
    const redrawFits = () => $$(".seg button", fits).forEach((b) => b.classList.toggle("on", b.dataset.v === p.fit));
    $("[data-find]", tools).onclick = async () => {
      const found = await api("subject_frame", item.id).catch(() => null);
      if (!found) { toast("O desenho já ocupa a tela toda"); return; }
      change(found); redrawFits();
    };
    $("[data-turn]", tools).onclick = () => change({ rotate: (p.rotate + 90) % 360 });
    $("[data-flip]", tools).onclick = () => change({ flip: !p.flip });
    $("[data-reset]", tools).onclick = () => {
      change({ fit: "fill", zoom: 1, pan_x: 0, pan_y: 0, rotate: 0, flip: false, follow: false });
      redrawFits(); follow.classList.remove("on");
    };

    const done = h(`<div class="row-btns keep"><button class="btn main">${ic("check", "s")}Salvar</button></div>`);
    $("button", done).onclick = async (e) => {
      const button = e.currentTarget;
      if (touched) {
        button.setAttribute("disabled", "");
        const r = await tryApi("save_params", item.id, p);
        button.removeAttribute("disabled");
        if (!r) return;
        for (const x of [item, S.items.find((y) => y.id === item.id)]) if (x) Object.assign(x, r);
        delete itemPrev[item.id];
        touched = false;
        toast(S.playlist.some((x) => x && x.item === item.id) ? "Salvo! Envie a playlist de novo pra mudar no painel" : "Enquadramento salvo");
        onSaved();
      }
      s.close();
    };
    body.append(done);
    const s = sheet("Enquadrar", body, { onClose: () => { if (touched) toast("Nada mudou: faltou tocar em Salvar"); } });
    sync();
    draw();
  }

  function itemSheet(id, redraw) {
    const item = S.items.find((x) => x.id === id);
    if (!item) return;
    const body = h(`<div>
      <div class="body"><div class="ledframe" style="max-width:300px;margin:8px auto 0"><canvas class="led"></canvas></div><p class="muted" data-info style="text-align:center;margin:10px 0 0"></p></div>
      <div class="row-btns"><button class="btn ghost" data-frame>${ic("crop", "s")}Tamanho e enquadramento</button></div>
      <div class="row-btns" style="padding-top:10px"><button class="btn ghost" data-pl>${ic("plus", "s")}Playlist</button><button class="btn main" data-show>${ic("send", "s")}Mostrar agora</button></div>
      <div class="row-btns" style="padding-top:10px"><button class="btn ghost small" data-ren>${ic("pencil", "s")}Renomear</button><button class="btn bad small" data-del>${ic("trash", "s")}Apagar</button></div>
    </div>`);
    const s = sheet(item.name, body);
    const show = () => itemPreview(id).then((p) => {
      paint($("canvas", body), p, true);
      if (p) $("[data-info]", body).textContent = `${p.frames.length} quadro${p.frames.length > 1 ? "s" : ""} · ${(p.bytes / 1024).toFixed(1)} KB · uns ${p.uploadSeconds} s pra enviar`;
    });
    show();
    $("[data-frame]", body).onclick = () => frameSheet(item, () => { show(); redraw && redraw(); });
    $("[data-pl]", body).onclick = () => { addToPlaylist([{ item: id, time: 10 }]); s.close(); };
    $("[data-show]", body).onclick = async (e) => {
      if (!connected()) { askConnect(); return; }
      e.currentTarget.setAttribute("disabled", "");
      s.close();
      const r = await tryApi("show_now", id);
      if (r) { S.last = { item: id }; toast(`${item.name} no painel`); onEvent("live", S.live); }
    };
    $("[data-ren]", body).onclick = async () => {
      const name = await askText("Novo nome", item.name, "Nome do GIF");
      if (!name) return;
      const r = await tryApi("rename_item", id, name);
      if (r) { Object.assign(item, r); s.close(); redraw && redraw(); }
    };
    $("[data-del]", body).onclick = async () => {
      if (!await confirmSheet(`Apagar ${item.name}?`, "Sai da biblioteca deste celular e da playlist. Não dá pra desfazer.", "Apagar", true)) return;
      const r = await tryApi("delete_item", id);
      if (!r) return;
      S.items = S.items.filter((x) => x.id !== id);
      S.playlist = r.playlist;
      s.close();
      redraw && redraw();
    };
  }

  // playlist
  const TIMES = [5, 10, 15, 30, 60, 300];
  const timeLabel = (e) => (e.loops ? `${e.loops}×` : e.time >= 60 ? `${e.time / 60} min` : `${e.time} s`);
  function entryName(e) {
    if (e.live) return (SCREENS[e.live] || { name: { sound: "Som", monitor: "Monitor", gamer: "Raposa gamer" }[e.live] || e.live }).name;
    const it = S.items.find((x) => x.id === e.item);
    return it ? it.name : "GIF";
  }
  function entryPreview(e) {
    if (e.live) return e.live === "clock" ? clockPreview() : livePreview(e.live);
    return itemPreview(e.item);
  }
  function cycleSeconds() {
    let total = 0;
    for (const e of S.playlist) if (e) total += e.time || 10;
    return total;
  }
  const fmtSeconds = (s) => (s >= 60 ? `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ""}` : `${s} s`);

  function playlistPage() {
    const page = h(`<div class="page"></div>`);
    page.append(bar("Playlist", `<button class="round accent" data-add>${ic("plus", "s")}</button>`));
    const head = h(`<div style="padding:0 22px 8px" class="muted"></div>`);
    const cycle = h(`<div class="cycle"></div>`);
    const list = h(`<div class="slots"></div>`);
    const act = h(`<div class="actions"><button class="btn ghost" data-same>${ic("clock", "s")}Mesmo tempo</button><button class="btn main" data-send>${ic("upload", "s")}Enviar pra tela</button></div>`);
    page.append(head, cycle, list, act);

    const save = async (slots) => {
      const before = S.playlist;
      S.playlist = slots;
      draw();
      const r = await tryApi("set_playlist", slots);
      if (S.playlist === slots) S.playlist = r || before;
      draw();
    };

    function draw() {
      const n = S.playlist.filter(Boolean).length;
      head.textContent = `${n} de 12 lugares · volta de ${fmtSeconds(cycleSeconds())}`;
      cycle.innerHTML = S.playlist.map((e) => `<i class="${e ? (e.live ? "l" : "g") : ""}"></i>`).join("");
      list.innerHTML = S.playlist.map((e, i) => (e
        ? `<div class="slot" data-i="${i}"><span class="n">${i + 1}</span><canvas class="led"></canvas><div class="t"><b>${esc(entryName(e))}${e.live ? ` <span class="badge live">AO VIVO</span>` : ""}</b><small>${e.live ? "Tela ao vivo" : "GIF"}</small></div><button class="time" data-time>${timeLabel(e)}</button><span class="grip" data-grip>${ic("grip", "s")}</span></div>`
        : `<button class="slot empty" data-i="${i}">${ic("plus", "s")}Lugar ${i + 1} livre</button>`)).join("");
      $$(".slot[data-i]", list).forEach((el) => {
        const e = S.playlist[Number(el.dataset.i)];
        if (e) entryPreview(e).then((p) => paint($("canvas", el), p || FOX_PREVIEW));
      });
    }

    list.addEventListener("click", (ev) => {
      const el = ev.target.closest("[data-i]");
      if (!el || dragging) return;
      const i = Number(el.dataset.i), e = S.playlist[i];
      if (!e) { addSheet(i); return; }
      if (ev.target.closest("[data-time]")) {
        const next = TIMES[(TIMES.indexOf(e.time) + 1) % TIMES.length] || 10;
        const slots = S.playlist.slice();
        slots[i] = { ...e, time: next };
        delete slots[i].loops;
        save(slots);
        return;
      }
      if (ev.target.closest("[data-grip]")) return;
      slotSheet(i);
    });

    function slotSheet(i) {
      const e = S.playlist[i];
      const body = h(`<div></div>`);
      body.append(section("Tempo na tela", chipsRow(TIMES.map((t) => [String(t), t >= 60 ? `${t / 60} min` : `${t} s`]), () => String(e.loops ? "" : e.time), async (v) => {
        const slots = S.playlist.slice(); slots[i] = { ...e, time: Number(v) }; delete slots[i].loops; await save(slots); s.close();
      })));
      const btns = h(`<div class="row-btns"><button class="btn ghost small" data-up>${ic("up", "s")}Subir</button><button class="btn ghost small" data-down>${ic("down", "s")}Descer</button><button class="btn bad small" data-rm>${ic("x", "s")}Tirar</button></div>`);
      body.append(btns);
      const s = sheet(`${i + 1}. ${entryName(e)}`, body);
      const move = async (d) => {
        const j = i + d;
        if (j < 0 || j > 11) return;
        const slots = S.playlist.slice();
        [slots[i], slots[j]] = [slots[j], slots[i]];
        await save(slots); s.close();
      };
      $("[data-up]", btns).onclick = () => move(-1);
      $("[data-down]", btns).onclick = () => move(1);
      $("[data-rm]", btns).onclick = async () => { const slots = S.playlist.slice(); slots[i] = null; await save(slots); s.close(); };
    }

    function addSheet(at) {
      const body = h(`<div><div class="sec"><div class="cap">Telas ao vivo</div><div class="chips" data-live></div></div><div class="sec"><div class="cap">GIFs</div></div><div class="lib" data-gifs></div></div>`);
      $("[data-live]", body).innerHTML = SCREEN_IDS.map((id) => `<button class="chip" data-live="${id}">${ic(SCREENS[id].icon, "xs")}${SCREENS[id].name}</button>`).join("");
      $("[data-gifs]", body).innerHTML = S.items.map((it) => `<button class="g" data-id="${esc(it.id)}"><canvas class="led"></canvas><small>${esc(it.name)}</small></button>`).join("") || `<p class="muted" style="grid-column:1/-1">Nenhum GIF ainda.</p>`;
      $$("[data-gifs] .g", body).forEach((g) => itemPreview(g.dataset.id).then((p) => paint($("canvas", g), p)));
      const s = sheet(`Lugar ${at + 1}`, body);
      body.onclick = async (ev) => {
        const b = ev.target.closest("[data-live],[data-id]");
        if (!b || b.matches(".chips")) return;
        const slots = S.playlist.slice();
        slots[at] = b.dataset.live ? { live: b.dataset.live, time: 15 } : { item: b.dataset.id, time: 10 };
        await save(slots);
        s.close();
      };
    }

    $("[data-add]", page).onclick = () => {
      const i = S.playlist.findIndex((x) => !x);
      if (i < 0) toast("A playlist está cheia (12 lugares)"); else addSheet(i);
    };
    $("[data-same]", act).onclick = async () => {
      const body = h(`<div></div>`);
      const s = sheet("Mesmo tempo pra todos", body);
      body.append(section("Cada um fica", chipsRow(TIMES.map((t) => [String(t), t >= 60 ? `${t / 60} min` : `${t} s`]), () => "", async (v) => {
        await save(S.playlist.map((e) => (e ? (({ loops, ...rest }) => ({ ...rest, time: Number(v) }))(e) : null)));
        s.close();
      })));
    };
    $("[data-send]", act).onclick = async (ev) => {
      if (!connected()) { askConnect(); return; }
      if (!S.playlist.some(Boolean)) { toast("A playlist está vazia"); return; }
      // only GIFs are written to the panel: live screens alone replace nothing, so there is nothing to confirm
      if (S.playlist.some((e) => e && e.item) && !await confirmSheet("Enviar a playlist?", "Os GIFs desta playlist vão pros lugares guardados na tela, no lugar dos que estão lá.", "Enviar")) return;
      ev.currentTarget && ev.currentTarget.setAttribute("disabled", "");
      const r = await tryApi("sync_playlist");
      $("[data-send]", act).removeAttribute("disabled");
      if (r) toast("Playlist na tela!");
    };

    // drag by the grip to reorder
    let dragging = null;
    list.addEventListener("pointerdown", (ev) => {
      const grip = ev.target.closest("[data-grip]");
      if (!grip) return;
      const el = grip.closest(".slot");
      const from = Number(el.dataset.i);
      const rows = $$(".slot", list);
      const step = rows[1] ? rows[1].getBoundingClientRect().top - rows[0].getBoundingClientRect().top : 80;
      dragging = { el, from, y0: ev.clientY, to: from, step };
      el.classList.add("dragging");
      grip.setPointerCapture(ev.pointerId);
    });
    list.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      const dy = ev.clientY - dragging.y0;
      dragging.el.style.transform = `translateY(${dy}px)`;
      dragging.to = Math.max(0, Math.min(11, dragging.from + Math.round(dy / dragging.step)));
    });
    const drop = async () => {
      if (!dragging) return;
      const { from, to, el } = dragging;
      el.style.transform = "";
      el.classList.remove("dragging");
      setTimeout(() => { dragging = null; }, 0);
      if (from === to) return;
      const slots = S.playlist.slice();
      const [moved] = slots.splice(from, 1);
      slots.splice(to, 0, moved);
      await save(slots);
    };
    list.addEventListener("pointerup", drop);
    list.addEventListener("pointercancel", () => { if (dragging) { dragging.to = dragging.from; drop(); } });

    on("shared", draw);
    draw();
    return page;
  }

  // text and timer
  const TEXT_MODES = ["Parado", "Rolar", "Rolar ao contrário", "Subir", "Descer", "Piscar", "Esmaecer", "Tetris", "Preencher"];
  function textPage() {
    const page = h(`<div class="page"></div>`);
    page.append(bar("Texto"));
    const o = { text: "", mode: 1, speed: 80, colorMode: 1, color: "#ff7a1a", ...(S.settings.text || {}) };
    const area = h(`<div class="sec"><textarea class="field" maxlength="120" placeholder="O que vai passar na tela?"></textarea></div>`);
    $("textarea", area).value = o.text || "";
    $("textarea", area).oninput = (e) => { o.text = e.target.value; };
    page.append(area);
    page.append(section("Movimento", chipsRow(TEXT_MODES.map((n, i) => [String(i), n]), () => String(o.mode), (v) => { o.mode = Number(v); })));
    const sw = h(`<div class="swatches"></div>`);
    const colors = [...CLOCK_COLORS, "rainbow"];
    sw.innerHTML = colors.map((c) => `<button data-c="${c}" style="background:${c === "rainbow" ? "conic-gradient(red,orange,yellow,lime,cyan,blue,magenta,red)" : c}" class="${(c === "rainbow" ? o.colorMode === 2 : o.colorMode === 1 && o.color === c) ? "on" : ""}"></button>`).join("");
    sw.onclick = (e) => {
      const b = e.target.closest("[data-c]");
      if (!b) return;
      $$("button", sw).forEach((x) => x.classList.toggle("on", x === b));
      if (b.dataset.c === "rainbow") o.colorMode = 2; else { o.colorMode = 1; o.color = b.dataset.c; }
    };
    page.append(section("Cor", sw));
    const speed = h(`<input type="range" min="5" max="100" value="${o.speed}">`);
    speed.style.setProperty("--fill", `${(o.speed - 5) / 95 * 100}%`);
    speed.oninput = () => { o.speed = Number(speed.value); speed.style.setProperty("--fill", `${(o.speed - 5) / 95 * 100}%`); };
    page.append(section("Velocidade", speed));
    const act = h(`<div class="actions"><button class="btn main" data-show>${ic("send", "s")}Mostrar texto</button></div>`);
    $("[data-show]", act).onclick = async (e) => {
      if (!o.text.trim()) { toast("Escreva algum texto"); return; }
      if (!connected()) { askConnect(); return; }
      e.currentTarget.setAttribute("disabled", "");
      const r = await tryApi("show_text", o);
      $("[data-show]", act).removeAttribute("disabled");
      if (r === undefined) return;
      S.settings.text = { ...o };
      S.last = { label: "Texto" };
      toast("Texto no painel");
    };
    page.append(act);
    return page;
  }

  function timerPage() {
    const page = h(`<div class="page"></div>`);
    page.append(bar("Timer"));
    let minutes = 5;
    const big = h(`<div style="text-align:center;padding:26px 0 6px;font-size:64px;font-weight:700;letter-spacing:2px">5:00</div>`);
    const drawBig = () => { big.textContent = `${minutes}:00`; };
    page.append(big, h(`<p class="hint" style="text-align:center;margin:0">A raposa segura o relógio e comemora quando acaba.</p>`));
    page.append(section("Minutos", chipsRow([1, 2, 3, 5, 10, 15, 20, 25, 30, 45, 60].map((m) => [String(m), `${m}`]), () => String(minutes), (v) => { minutes = Number(v); drawBig(); })));
    const act = h(`<div class="actions"><button class="btn main" data-go>${ic("play", "s")}Começar</button></div>`);
    $("[data-go]", act).onclick = async (e) => {
      if (!connected()) { askConnect(); return; }
      e.currentTarget.setAttribute("disabled", "");
      const r = await tryApi("show_fox_timer", minutes, 0);
      $("[data-go]", act).removeAttribute("disabled");
      if (r === undefined) return;
      S.last = { label: "Timer" };
      toast(`Timer de ${minutes} min no painel`);
    };
    page.append(act);
    return page;
  }

  // settings
  function settingsPage() {
    const page = h(`<div class="page"></div>`);
    page.append(bar("Ajustes"));
    const part = {};  // built below, put in order at the end

    const lay = h(`<div class="layouts"></div>`);
    const MOCKS = {
      c: `<i style="left:6px;right:6px;top:8px;height:16px"></i><i style="left:6px;width:18px;top:28px;height:20px"></i><i style="right:6px;width:18px;top:28px;height:20px"></i><i style="left:6px;width:18px;top:52px;height:20px"></i><i style="right:6px;width:18px;top:52px;height:20px"></i><i style="left:14px;right:14px;bottom:5px;height:7px;border-radius:4px"></i>`,
      a: `<i style="left:8px;right:8px;top:8px;height:38px"></i><i style="left:8px;right:20px;top:50px;height:5px"></i><i style="left:8px;width:12px;top:60px;height:14px"></i><i style="left:23px;width:12px;top:60px;height:14px"></i><i style="left:38px;width:12px;top:60px;height:14px"></i><i style="left:0;right:0;bottom:0;height:9px;border-radius:0"></i>`,
      b: `<i style="left:6px;right:6px;top:5px;height:2px"></i><i style="left:6px;right:6px;top:14px;height:40px"></i><i style="left:14px;right:14px;top:60px;height:5px"></i><i style="left:19px;width:16px;bottom:8px;height:16px;border-radius:50%"></i>`,
    };
    const drawLay = () => {
      lay.innerHTML = ["c", "a", "b"].map((k) => `<button data-l="${k}" class="${P.layout === k ? "on" : ""}"><span class="mock">${MOCKS[k]}</span>${LAYOUT_NAMES[k]}</button>`).join("");
    };
    drawLay();
    lay.onclick = (e) => {
      const b = e.target.closest("[data-l]");
      if (!b) return;
      P.layout = b.dataset.l;
      savePrefs();
      drawLay();
      toast(`Interface: ${LAYOUT_NAMES[P.layout]}`);
      render();
    };
    part.layout = section("Interface", lay);

    const sw = h(`<div class="swatches"></div>`);
    sw.innerHTML = Object.entries(ACCENTS).map(([k, [n, c]]) => `<button data-a="${k}" title="${n}" style="background:${c}" class="${P.accent === k ? "on" : ""}"></button>`).join("");
    sw.onclick = (e) => {
      const b = e.target.closest("[data-a]");
      if (!b) return;
      P.accent = b.dataset.a;
      savePrefs();
      $$("button", sw).forEach((x) => x.classList.toggle("on", x === b));
    };
    part.accent = section("Cor de destaque", sw);
    part.back = section("Fundo", seg([["violet", "Violeta"], ["black", "Preto"]], () => P.bg, (v) => { P.bg = v; savePrefs(); }));
    part.cards = section("Cartões do início", seg([["big", "Grandes"], ["small", "Compactos"]], () => P.cards, (v) => { P.cards = v; savePrefs(); }));

    const order = h(`<div class="order"></div>`);
    const drawOrder = () => {
      order.innerHTML = orderedScreens().map((id, i) => `<div class="list-row ${P.hidden.includes(id) ? "off" : ""}" data-id="${id}">${ic(SCREENS[id].icon)}<span class="t">${SCREENS[id].name}</span>
        <button class="round" data-up ${i ? "" : "disabled style='opacity:.3'"}>${ic("up", "s")}</button><button class="round ${P.hidden.includes(id) ? "" : "on"}" data-eye>${ic(P.hidden.includes(id) ? "x" : "check", "s")}</button></div>`).join("");
    };
    drawOrder();
    order.onclick = (e) => {
      const row = e.target.closest("[data-id]"), id = row && row.dataset.id;
      if (!id) return;
      if (e.target.closest("[data-up]")) {
        const list = orderedScreens(), i = list.indexOf(id);
        if (i > 0) [list[i - 1], list[i]] = [list[i], list[i - 1]];
        P.order = list;
      } else if (e.target.closest("[data-eye]")) {
        if (P.hidden.includes(id)) P.hidden = P.hidden.filter((x) => x !== id);
        else if (homeScreens().length > 1) P.hidden = [...P.hidden, id];
        else { toast("Deixe pelo menos uma tela"); return; }
      } else return;
      savePrefs();
      drawOrder();
    };
    part.machine = section("Onde você joga", chipsRow(MACHINES, machinePick, setMachine), "a raposa e o bichinho jogam nele");
    part.order = section("Telas do início", order, "ordem e quais aparecem");
    part.leds = section("LEDs das prévias", seg([["round", "Redondos"], ["square", "Quadrados"], ["flat", "Lisos"]], () => ledStyle(), async (v) => {
      const r = await tryApi("set_setting", "ledStyle", v);
      if (r) S.settings = r;
    }));

    const conn = h(`<div class="stack"></div>`);
    const drawConn = () => {
      conn.innerHTML = `<div class="list-row">${ic("bt")}<span class="t"><span class="status-line" style="color:var(--text);font-size:15px">${deviceLine()}</span><small>${esc(S.device.address || S.settings.deviceAddress || "")}${S.device.info && S.device.info.firmware ? ` · firmware ${esc(S.device.info.firmware)}` : ""}</small></span></div>
        <div class="row-btns" style="padding:0"><button class="btn ghost small" data-scan>${ic("search", "s")}Procurar telas</button>${connected()
          ? `<button class="btn ghost small" data-off>Desconectar</button>` : S.settings.deviceAddress ? `<button class="btn main small" data-on>${ic("bt", "s")}Conectar</button>` : ""}</div>`;
      const q = (s) => $(s, conn);
      q("[data-scan]").onclick = scanSheet;
      if (q("[data-off]")) q("[data-off]").onclick = async () => { const r = await tryApi("disconnect"); if (r) { S.device = r; drawConn(); } };
      if (q("[data-on]")) q("[data-on]").onclick = connectSaved;
    };
    drawConn();
    on("device", drawConn);
    part.conn = section("Conexão", conn);

    const panel = h(`<div class="stack"></div>`);
    panel.append(toggle("Virar a imagem", "Pra tela montada de cabeça pra baixo", () => !!S.settings.flipped, async (v) => {
      if (!connected()) { askConnect(); return; }
      const r = await tryApi("set_flip", v);
      if (r !== undefined) S.settings.flipped = r;
    }));
    const clockBtn = h(`<button class="list-row">${ic("clock")}<span class="t">Acertar a hora da tela<small>Com a hora deste celular</small></span></button>`);
    clockBtn.onclick = async () => { if (!connected()) { askConnect(); return; } if (await tryApi("sync_time")) toast("Hora acertada"); };
    panel.append(clockBtn);
    part.panel = section("", panel);

    if (window.KPAndroid) {
      const phone = h(`<div class="stack"></div>`);
      const row = (icon, title, sub, fn) => { const b = h(`<button class="list-row">${ic(icon)}<span class="t">${esc(title)}<small>${esc(sub)}</small></span>${ic("right", "s")}</button>`); b.onclick = fn; return b; };
      phone.append(
        row("power", "Rodar sem restrição de bateria", "Pra tela não cair quando o celular dorme", () => window.KPAndroid.battery()),
        row("refresh", "Início automático (Xiaomi)", "Deixa o app voltar sozinho depois de reiniciar", () => window.KPAndroid.autostart()),
        row("phone", "Configurações do app", "Permissões e notificações", () => window.KPAndroid.appSettings()),
      );
      part.phone = section("", phone);
    }

    const more = h(`<div class="stack"></div>`);
    const full = h(`<button class="list-row">${ic("layers")}<span class="t">Abrir a tela completa<small>A interface do PC, com efeitos, desenho e o resto</small></span>${ic("right", "s")}</button>`);
    full.onclick = () => { location.href = "/"; };
    more.append(full);
    part.more = section("", more);
    const group = (title, ...parts) => page.append(h(`<h3 class="group">${title}</h3>`), ...parts.filter(Boolean));
    page.append(part.conn);  // nothing works without it
    group("Painel", part.panel, part.machine);
    if (part.phone) group("Este celular", part.phone);
    group("Aparência", part.layout, part.accent, part.back, part.order, P.layout === "c" ? part.cards : null, part.leds);
    group("Mais", part.more);
    page.append(h(`<p class="hint" style="text-align:center;padding:18px 0 0">Kitsune Pixel ${esc(S.app.version || "")}</p>`));
    return page;
  }

  // ---------- what the panel shows now ----------

  function nowLabel() {
    const l = S.live || {};
    if (!connected()) return S.device.state === "connecting" || S.device.state === "reconnecting" ? "Conectando…" : "Tela desconectada";
    if (l.label) return l.label;
    if (!l.paused) return "Playlist";
    const it = S.last && S.last.item && S.items.find((x) => x.id === S.last.item);
    return it ? it.name : (S.last && S.last.label) || "Playlist pausada";
  }
  async function nowPreview() {
    const l = S.live || {};
    const k = l.pinned || l.showing;
    if (k === "clock") return clockPreview();
    if (k && ["foxclock", "weather", "pet", "spotify", "gamer", "sound", "scene", "monitor"].includes(k)) return livePreview(k);
    if (l.paused) return S.last && S.last.item ? itemPreview(S.last.item) : S.last && S.last.clock ? clockPreview() : null;
    const first = S.playlist.find(Boolean);
    return first ? entryPreview(first) : null;
  }
  async function backToPlaylist() {
    if (!connected()) { askConnect(); return; }
    if (!S.playlist.some(Boolean)) { toast("A playlist está vazia"); return; }
    if (await tryApi("sync_playlist")) toast("Voltou pra playlist");
  }

  // ---------- layout C: remote control ----------

  function homeC() {
    const page = h(`<div class="page"></div>`);
    const top = h(`<div class="c-top"><div class="brand"><canvas></canvas><b>KITSUNE PIXEL</b></div><button class="round" data-set>${ic("sliders", "s")}</button></div>`);
    LED.drawFox($("canvas", top));
    $("[data-set]", top).onclick = () => go("settings");
    const card = h(`<div class="devcard"><div class="mini"><canvas class="led"></canvas></div><div class="info"><span class="status-line" data-st></span><b data-now></b><div class="bright">${ic("sun", "s")}<span data-pct></span></div><button class="btn main link hidden" data-link>${ic("bt", "s")}Conectar</button></div>
      <div class="btns"><button class="round accent" data-pow>${ic("power", "s")}</button><button class="round" data-pin>${ic("list", "s")}</button></div></div>`);
    const slider = brightnessSlider((v) => { $("[data-pct]", card).textContent = `${v}%`; });
    $(".bright", card).insertBefore(slider, $("[data-pct]", card));
    $("[data-pct]", card).textContent = `${slider.value}%`;
    // no room for the steps on this card: the number opens them
    $("[data-pct]", card).onclick = () => brightnessSheet(render);
    $("[data-pow]", card).onclick = (e) => togglePower(e.currentTarget);
    $("[data-pin]", card).onclick = backToPlaylist;
    $("[data-link]", card).onclick = connectSaved;
    const grid = h(`<div class="grid2"></div>`);
    const ids = homeScreens();
    grid.innerHTML = ids.map((id) => `<button class="card" data-s="${id}"><canvas class="led"></canvas><b>${ic(SCREENS[id].icon, "s")}${SCREENS[id].name}</b><small></small></button>`).join("");
    grid.onclick = (e) => { const b = e.target.closest("[data-s]"); if (b) go(`screen/${b.dataset.s}`); };
    const small = h(`<div class="small4"><button data-g="gifs">${ic("image")}GIFs</button><button data-g="text">${ic("type")}Texto</button><button data-g="timer">${ic("timer")}Timer</button><button data-g="full">${ic("layers")}Mais</button></div>`);
    small.onclick = (e) => { const b = e.target.closest("[data-g]"); if (!b) return; if (b.dataset.g === "full") location.href = "/"; else go(b.dataset.g); };
    const fab = h(`<button class="fab"><span class="pics"></span>Playlist<small></small></button>`);
    fab.onclick = () => go("playlist");
    page.append(top, card, grid, small, h(`<div class="fab-space"></div>`), h(`<div class="fab-fade"></div>`), fab);

    async function draw() {
      $("[data-st]", card).innerHTML = deviceLine(true);
      $(".bright", card).classList.toggle("hidden", !connected());
      $("[data-link]", card).classList.toggle("hidden", connected() || linking());
      $("[data-now]", card).textContent = nowLabel();
      $("[data-pow]", card).classList.toggle("on", connected() && !(S.device.info && S.device.info.screenOn === false));
      const showing = showingScreen();
      $$(".card", grid).forEach((c) => { c.classList.toggle("on", c.dataset.s === showing); $("small", c).textContent = screenNote(c.dataset.s); });
      const filled = S.playlist.filter(Boolean);
      $("small", fab).textContent = `${filled.length} de 12`;
      const pics = $(".pics", fab);
      pics.innerHTML = filled.slice(0, 3).map(() => `<canvas></canvas>`).join("");
      filled.slice(0, 3).forEach((e, i) => entryPreview(e).then((p) => paint($$("canvas", pics)[i], p || FOX_PREVIEW)));
      paint($(".mini canvas", card), (await nowPreview()) || FOX_PREVIEW);
    }
    const drawCards = () => ids.forEach((id, i) => screenPreview(id).then((p) => paint($$("canvas", grid)[i], p || FOX_PREVIEW)));
    draw();
    drawCards();
    weatherNow().then(draw);
    on("*", (_, kind) => { if (kind !== "progress") draw(); });
    every(30000, () => { draw(); drawCards(); });
    return page;
  }

  // ---------- layout A: panel in hand ----------

  function homeA() {
    const page = h(`<div class="page"></div>`);
    const top = h(`<div class="a-top"><canvas width="64" height="64" style="width:34px;height:34px"></canvas><div><b style="display:block;font-size:14px;font-weight:700;letter-spacing:2.6px">KITSUNE PIXEL</b><span class="status-line" data-st></span></div><button class="round accent" data-pow>${ic("power", "s")}</button></div>`);
    LED.drawFox($("canvas", top));
    $("[data-pow]", top).onclick = (e) => togglePower(e.currentTarget);
    const hero = h(`<div class="a-hero"><div class="ledframe"><canvas class="led"></canvas></div></div>`);
    const now = h(`<div class="a-now"><div><span class="cap">No painel agora</span><b data-now></b></div><button class="chip" data-pin>${ic("list", "xs")}Playlist</button></div>`);
    $("[data-pin]", now).onclick = () => (connected() ? backToPlaylist() : connectSaved());
    const bright = brightnessBar();
    const shelf = h(`<div class="shelf"><div class="cap">Telas ao vivo</div><div class="tiles"></div></div>`);
    const tiles = $(".tiles", shelf);
    const ids = homeScreens();
    tiles.innerHTML = ids.map((id) => `<button class="tile" data-s="${id}"><canvas class="led"></canvas><b>${SCREENS[id].name}</b><small></small></button>`).join("");
    const shelf2 = h(`<div class="shelf"><div class="cap">Mais</div><div class="tiles">
      <button class="tile" data-g="text"><div class="ic">${ic("type", "l")}</div><b>Texto</b><small>Frases rolando</small></button>
      <button class="tile" data-g="timer"><div class="ic">${ic("timer", "l")}</div><b>Timer</b><small>A raposa conta</small></button>
      <button class="tile" data-g="full"><div class="ic">${ic("layers", "l")}</div><b>Tela completa</b><small>Efeitos, desenho</small></button></div></div>`);
    shelf.onclick = (e) => { const b = e.target.closest("[data-s]"); if (b) go(`screen/${b.dataset.s}`); };
    shelf2.onclick = (e) => { const b = e.target.closest("[data-g]"); if (!b) return; if (b.dataset.g === "full") location.href = "/"; else go(b.dataset.g); };
    page.append(top, hero, now, bright, shelf, shelf2);

    async function draw() {
      $("[data-st]", top).innerHTML = deviceLine();
      $("[data-now]", now).textContent = nowLabel();
      $("[data-pin]", now).innerHTML = connected() ? `${ic("list", "xs")}Playlist` : `${ic("bt", "xs")}Conectar`;
      $("[data-pin]", now).classList.toggle("on", !connected());
      $("[data-pin]", now).classList.toggle("hidden", linking());
      $("[data-pow]", top).classList.toggle("on", connected() && !(S.device.info && S.device.info.screenOn === false));
      const showing = showingScreen();
      $$(".tile[data-s]", tiles).forEach((t) => { t.classList.toggle("on", t.dataset.s === showing); $("small", t).textContent = screenNote(t.dataset.s); });
      paint($("canvas", hero), (await nowPreview()) || FOX_PREVIEW, true);
    }
    const drawTiles = () => ids.forEach((id, i) => screenPreview(id).then((p) => paint($$("canvas", tiles)[i], p || FOX_PREVIEW)));
    draw();
    drawTiles();
    weatherNow().then(draw);
    on("*", (_, kind) => { if (kind !== "progress") draw(); });
    every(30000, () => { draw(); drawTiles(); });
    return page;
  }

  function tabNav() {
    const r = route().name;
    const nav = h(`<nav class="tabnav">${[["", "sparkle", "Painel"], ["playlist", "list", "Playlist"], ["gifs", "grid", "GIFs"], ["settings", "sliders", "Ajustes"]]
      .map(([k, icon, n]) => `<button data-k="${k}" class="${r === k ? "on" : ""}"><span class="pill">${ic(icon, "s")}</span>${n}</button>`).join("")}</nav>`);
    nav.onclick = (e) => {
      const b = e.target.closest("[data-k]");
      if (!b || b.dataset.k === r) return;
      location.replace(`#/${b.dataset.k}`);
    };
    return nav;
  }

  // ---------- layout B: one screen at a time ----------

  function homeB(focus) {
    const STORIES = [...homeScreens(), "gifs", "playlist"];
    if (SCREENS[focus] && !STORIES.includes(focus)) STORIES.unshift(focus);
    const page = h(`<div class="page" style="padding:0"></div>`);
    const chrome = h(`<div class="b-chrome"><div class="ticks">${STORIES.map(() => "<i></i>").join("")}</div>
      <div class="b-top"><canvas style="width:30px;height:30px"></canvas><div class="who"><b style="display:block;font-size:13px;font-weight:700;letter-spacing:2.2px">KITSUNE PIXEL</b><span class="status-line" data-st></span></div>
      <button class="round" data-sun>${ic("sun", "s")}</button><button class="round accent" data-pow>${ic("power", "s")}</button><button class="round" data-set>${ic("sliders", "s")}</button></div></div>`);
    LED.drawFox($("canvas", chrome));
    $("[data-pow]", chrome).onclick = (e) => togglePower(e.currentTarget);
    $("[data-set]", chrome).onclick = () => go("settings");
    $(".who", chrome).onclick = () => { if (!connected() && !linking()) connectSaved(); };
    $("[data-sun]", chrome).onclick = () => brightnessSheet();
    const track = h(`<div class="stories"></div>`);
    const list = h(`<button class="fab b-list">${ic("list", "s")}Playlist<small></small></button>`);
    list.onclick = () => go("playlist");
    page.append(track, chrome, list);

    const stories = STORIES.map((id) => {
      if (SCREENS[id]) {
        const sc = SCREENS[id];
        const el = h(`<section class="story" data-s="${id}">
          <div class="glow" style="background:radial-gradient(420px 420px at 50% 34%, rgba(${sc.glow},.24), transparent 70%)"></div>
          <div class="stage"><div class="ledframe"><canvas class="led"></canvas></div></div>
          <div class="title"><small data-sub></small><h2>${esc(sc.name)}</h2></div>
          <div class="opts" data-opts></div>
          <div class="ctrl"><div class="side"><button class="round" data-add>${ic("plus")}</button>Adicionar à playlist</div>
            <button class="bigbtn" data-show>${ic("send")}</button>
            <div class="side"><button class="round" data-edit>${ic("sliders")}</button>Ajustar</div></div></section>`);
        const canvas = $("canvas", el);
        el.refresh = async () => {
          paint(canvas, (await screenPreview(id)) || FOX_PREVIEW, true);
          $("[data-sub]", el).textContent = showingScreen() === id ? "Tela ao vivo · no painel agora" : "Tela ao vivo";
          $("[data-opts]", el).innerHTML = `<span class="chip">${esc(screenNote(id, true))}</span>`;
        };
        $("[data-add]", el).onclick = () => addToPlaylist([{ live: sc.entry, time: 15 }]);
        $("[data-show]", el).onclick = (e) => showScreen(id, e.currentTarget);
        $("[data-edit]", el).onclick = () => {
          draft = { id, value: null, touched: false };
          const body = h(`<div><div class="peek"><div class="ledframe"><canvas class="led"></canvas></div></div></div>`);
          const peek = async () => paint($(".peek canvas", body), (await screenPreview(id)) || FOX_PREVIEW);
          body.append(screenOptions(id, peek));
          peek();
          // nothing goes to the display from here: it is saved, seen on the story, and sent from there
          const done = h(`<div class="row-btns keep"><button class="btn main">${ic("check", "s")}Salvar</button></div>`);
          $("button", done).onclick = async (e) => {
            const mine = draft, button = e.currentTarget;
            if (mine.value) {
              button.setAttribute("disabled", "");
              const r = await tryApi(KEPT[id][1], mine.value);
              button.removeAttribute("disabled");
              if (!r) return;
              S.settings[KEPT[id][0]] = r;
              mine.touched = false;
            }
            s.close();
          };
          body.append(done);
          const s = sheet(`Ajustar ${sc.name}`, body, { onClose: () => {
            if (draft && draft.touched) toast("Nada mudou: faltou tocar em Salvar");
            draft = null;
            dropLive();
            el.refresh();
          } });
        };
        return el;
      }
      if (id === "gifs") {
        const el = h(`<section class="story"><div class="glow" style="background:radial-gradient(420px 380px at 50% 30%, rgba(157,123,255,.2), transparent 70%)"></div>
          <div class="list"><div class="title" style="padding:0 0 14px"><small>Biblioteca</small><h2>GIFs</h2></div><div class="film" data-film style="padding:0 4px"></div></div>
          <div class="ctrl"><div class="side"><button class="round" data-imp>${ic("upload")}</button>Importar</div><button class="bigbtn" data-open>${ic("grid")}</button><div class="side"><button class="round" data-text>${ic("type")}</button>Texto</div></div></section>`);
        el.refresh = () => {
          const film = $("[data-film]", el);
          film.innerHTML = S.items.slice(0, 12).map((it) => `<button data-id="${esc(it.id)}"><canvas class="led"></canvas>${esc(it.name)}</button>`).join("");
          $$("button", film).forEach((b) => itemPreview(b.dataset.id).then((p) => paint($("canvas", b), p)));
        };
        $("[data-film]", el).onclick = (e) => { const b = e.target.closest("[data-id]"); if (b) itemSheet(b.dataset.id, el.refresh); };
        $("[data-open]", el).onclick = () => go("gifs");
        $("[data-imp]", el).onclick = () => { importNow = true; go("gifs"); };
        $("[data-text]", el).onclick = () => go("text");
        return el;
      }
      const el = h(`<section class="story"><div class="glow" style="background:radial-gradient(420px 380px at 50% 30%, rgba(255,90,140,.18), transparent 70%)"></div>
        <div class="list"><div class="title" style="padding:0 0 14px"><small data-sub></small><h2>Playlist</h2></div><div class="film" data-film style="padding:0 4px"></div></div>
        <div class="ctrl"><div class="side"><button class="round" data-back>${ic("list")}</button>Voltar a ela</div><button class="bigbtn" data-open>${ic("pencil")}</button><div class="side"><button class="round" data-timer>${ic("timer")}</button>Timer</div></div></section>`);
      el.refresh = () => {
        $("[data-sub]", el).textContent = `${S.playlist.filter(Boolean).length} de 12 · volta de ${fmtSeconds(cycleSeconds())}`;
        const film = $("[data-film]", el);
        film.innerHTML = S.playlist.map((e, i) => (e ? `<button class="${e.live ? "live" : ""}" data-i="${i}"><canvas class="led"></canvas>${timeLabel(e)}</button>` : `<button data-i="${i}"><span class="add">${ic("plus", "s")}</span>livre</button>`)).join("");
        $$("button", film).forEach((b) => { const e = S.playlist[Number(b.dataset.i)]; if (e) entryPreview(e).then((p) => paint($("canvas", b), p || FOX_PREVIEW)); });
      };
      $("[data-film]", el).onclick = () => go("playlist");
      $("[data-open]", el).onclick = () => go("playlist");
      $("[data-back]", el).onclick = backToPlaylist;
      $("[data-timer]", el).onclick = () => go("timer");
      return el;
    });
    track.append(...stories);

    let index = Math.max(0, STORIES.indexOf(focus || P.story));
    const ticks = $$(".ticks i", chrome);
    const drawTicks = () => {
      ticks.forEach((t, i) => { t.className = i === index ? "on" : i < index ? "done" : ""; });
      list.classList.toggle("hidden", STORIES[index] === "playlist");
    };
    track.addEventListener("scroll", () => {
      const i = Math.round(track.scrollLeft / track.clientWidth);
      if (i !== index) { index = i; P.story = STORIES[i]; savePrefs(); drawTicks(); }
    }, { passive: true });
    requestAnimationFrame(() => { track.scrollLeft = index * track.clientWidth; drawTicks(); });

    const draw = () => {
      $("[data-st]", chrome).innerHTML = deviceLine(true);
      $("[data-pow]", chrome).classList.toggle("on", connected() && !(S.device.info && S.device.info.screenOn === false));
      $("small", list).textContent = `${S.playlist.filter(Boolean).length} de 12`;
      stories.forEach((s) => s.refresh());
    };
    draw();
    weatherNow().then(draw);
    on("*", (_, kind) => { if (kind !== "progress") draw(); });
    every(30000, draw);
    return page;
  }

  // ---------- routing ----------

  const LAYOUTS = { c: homeC, a: homeA, b: homeB };
  function route() {
    const [name = "", arg] = location.hash.replace(/^#\/?/, "").split("/");
    return { name, arg };
  }
  function go(path) { location.hash = `#/${path}`; }
  function goBack() { if (history.length > 1 && location.hash.length > 2) history.back(); else location.replace("#/"); }

  function render() {
    while (sheets.length) dropSheet();
    for (const hook of hooks) if (hook.kind === "leave") hook.fn();
    hooks = [];
    const app = $("#app");
    app.innerHTML = "";
    const { name, arg } = route();
    let page;
    if (!S.ready) page = h(`<div class="page" style="align-items:center;justify-content:center"><p class="muted">Acordando a raposa…</p></div>`);
    else if (name === "screen" && SCREENS[arg]) page = P.layout === "b" ? homeB(arg) : screenPage(arg);
    else if (name === "gifs") page = gifsPage();
    else if (name === "playlist") page = playlistPage();
    else if (name === "settings") page = settingsPage();
    else if (name === "text") page = textPage();
    else if (name === "timer") page = timerPage();
    else page = (LAYOUTS[P.layout] || homeC)();
    app.append(page);
    const tabs = P.layout === "a" && ["", "playlist", "gifs", "settings"].includes(name);
    document.body.classList.toggle("has-tabnav", tabs);
    if (tabs) app.append(h(`<div class="tabnav-space"></div>`), tabNav());
    window.scrollTo(0, 0);
    requestAnimationFrame(placeToasts);
  }
  window.addEventListener("hashchange", render);

  async function start() {
    applyLook();
    render();
    for (let i = 0; ; i++) {
      try { await loadState(); break; } catch (error) { await sleep(Math.min(4000, 500 + i * 500)); }
    }
    render();
    listen();
  }
  window.KPM = { S, P, api, render };  // for debugging over the WebView inspector
  start();
})();
