/* Mode pages: clock, text, effects, drawing and the small tools. Uses the helpers app.js exposes on window.KPCore. */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const core = () => window.KPCore;

  const PALETTE = ["#ffffff", "#ff7a1a", "#ffb35c", "#ffd166", "#ff3b5c", "#ff6fb5", "#9d7bff", "#5b7cff",
    "#2ec5ff", "#3ddc97", "#8bd450", "#ffef5a", "#a0522d", "#808080", "#3a3a3a", "#000000"];

  const CLOCKS = [
    ["Contorno arco-íris", "Moldura colorida que gira"],
    ["Árvore de Natal", "Pinheiro ao lado da hora"],
    ["Xadrez", "Faixas xadrez em cima e embaixo"],
    ["Cor sólida", "Fundo na sua cor, números pretos"],
    ["Ampulheta", "Ampulheta ao lado da hora"],
    ["Despertador", "Relógio de sino"],
    ["Contornos", "Linhas finas em volta"],
    ["Cantos RGB", "Moldura com uma cor em cada canto"],
    ["Raposinha", "Ao vivo, desenhada pelo app"],
  ];
  const FOX_CLOCK = 8;
  const EFFECTS = [
    ["Arco-íris horizontal", "Degradê deslizando"],
    ["Pontos no escuro", "Brilhos coloridos"],
    ["Neve colorida", "Brancos sobre cor"],
    ["Arco-íris vertical", "Degradê subindo"],
    ["Diagonal", "Degradê inclinado"],
    ["Diagonal no escuro", "Faixas finas"],
    ["Confete", "Pixels coloridos piscando"],
    ["Plasma", "Ondas de cor"],
  ];
  const TEXT_MODES = ["Parado", "Rolar", "Rolar ao contrário", "Subir", "Descer", "Piscar", "Esmaecer", "Tetris", "Preencher"];
  const TEXT_COLORS = ["Branco", "Cor escolhida", "Arco-íris 1", "Arco-íris 2", "Arco-íris 3", "Arco-íris 4"];

  const M = {
    page: "gifs",
    clock: null,
    text: null,
    effect: null,
    lamp: "#ffb35c",
    textStrip: null,
    fonts: [],
    draw: { pixels: null, frames: null, cur: 0, w: 32, h: 32, tool: "pen", color: "#ff7a1a", mirror: false, grid: true, undo: [] },
    score: [0, 0],
  };

  // ---------- small helpers ----------

  const hexToRgb = (hex) => {
    const v = String(hex || "#000000").replace("#", "");
    return [parseInt(v.slice(0, 2), 16) || 0, parseInt(v.slice(2, 4), 16) || 0, parseInt(v.slice(4, 6), 16) || 0];
  };
  const rgbToHex = (r, g, b) => "#" + [r, g, b].map((v) => v.toString(16).padStart(2, "0")).join("");
  const hsv = (h, s, v) => {
    const i = Math.floor(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - f * s), t = v * (1 - (1 - f) * s);
    const [r, g, b] = [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][((i % 6) + 6) % 6];
    return [r * 255, g * 255, b * 255];
  };
  const panel = () => core().S.panel;

  // ---------- custom color picker ----------

  const RECENT_COLORS = "kp.recentColors";
  const recentColors = () => { try { return JSON.parse(localStorage.getItem(RECENT_COLORS)) || []; } catch (_) { return []; } };
  const rememberColor = (c) => localStorage.setItem(RECENT_COLORS, JSON.stringify([c, ...recentColors().filter((x) => x !== c)].slice(0, 9)));

  function hsvToHex(h, s, v) {
    const f = (n) => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
    return "#" + [f(5), f(3), f(1)].map((x) => Math.round(x * 255).toString(16).padStart(2, "0")).join("");
  }

  function hexToHsv(hex) {
    const [r, g, b] = hexToRgb(hex).map((x) => x / 255);
    const max = Math.max(r, g, b), d = max - Math.min(r, g, b);
    let h = 0;
    if (d) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [(h * 60 + 360) % 360, max ? d / max : 0, max];
  }

  /** A panel to make any color: saturation and brightness square, hue bar, eyedropper, matching colors, recents. */
  function openColorPicker(anchor, initial, onPick) {
    let pop = $("#colorPop");
    if (!pop) {
      pop = document.createElement("div");
      pop.id = "colorPop";
      pop.className = "color-pop";
      document.body.appendChild(pop);
    }
    const start = /^#[0-9a-f]{6}$/i.test(initial) ? initial.toLowerCase() : "#ff7a1a";
    let [h, s, v] = hexToHsv(start);
    const icon = (name) => `<svg class="icon"><use href="#i-${name}"/></svg>`;
    pop.innerHTML = `
      <div class="cp-head"><b>Cor personalizada</b><button type="button" class="icon-btn cp-close" title="Fechar">${icon("x")}</button></div>
      <div class="cp-sv"><i class="cp-knob"></i></div>
      <div class="cp-hue"><i class="cp-knob"></i></div>
      <div class="cp-row">
        <span class="cp-compare" title="Antes e agora"><i class="cp-old" style="background:${start}"></i><i class="cp-new"></i></span>
        <input class="hex-input cp-hex" maxlength="7" spellcheck="false">
        ${window.EyeDropper ? `<button type="button" class="icon-btn cp-drop" title="Pegar uma cor de qualquer lugar da tela">${icon("pipette")}</button>` : ""}
      </div>
      <label>Combina com</label>
      <div class="cp-chips cp-harmony"></div>
      <label>Recentes</label>
      <div class="cp-chips cp-recent"></div>
      <button type="button" class="btn btn-accent cp-use">Usar esta cor</button>`;
    const sv = $(".cp-sv", pop), hue = $(".cp-hue", pop), hex = $(".cp-hex", pop);
    const current = () => hsvToHex(h, s, v);
    const chips = (box, colors, empty) => {
      box.innerHTML = colors.length
        ? colors.map((c) => `<button type="button" class="swatch" data-color="${c}" style="background:${c}" title="${c.toUpperCase()}"></button>`).join("")
        : `<small>${empty}</small>`;
      $$("button", box).forEach((b) => b.addEventListener("click", () => { [h, s, v] = hexToHsv(b.dataset.color); paint(); }));
    };
    const paint = (fromHex) => {
      const c = current();
      sv.style.background = `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, ${hsvToHex(h, 1, 1)})`;
      $(".cp-knob", sv).style.cssText = `left:${s * 100}%; top:${(1 - v) * 100}%; background:${c}`;
      $(".cp-knob", hue).style.cssText = `left:${(h / 360) * 100}%; background:${hsvToHex(h, 1, 1)}`;
      $(".cp-new", pop).style.background = c;
      if (!fromHex) hex.value = c.toUpperCase();
      const at = (dh, ds = s, dv = v) => hsvToHex((h + dh + 360) % 360, Math.min(1, Math.max(0, ds)), Math.min(1, Math.max(0, dv)));
      // complementary, two neighbours, a triad, then lighter and darker
      chips($(".cp-harmony", pop), [at(180), at(-30), at(30), at(120), at(240), at(0, s * 0.55, Math.min(1, v + 0.25)), at(0, s, v * 0.55)], "");
    };
    const drag = (el, move) => el.addEventListener("pointerdown", (e) => {
      el.setPointerCapture(e.pointerId);
      const go = (ev) => {
        const r = el.getBoundingClientRect();
        move(Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height)));
        paint();
      };
      go(e);
      el.onpointermove = go;
      el.onpointerup = () => { el.onpointermove = null; };
    });
    drag(sv, (x, y) => { s = x; v = 1 - y; });
    drag(hue, (x) => { h = Math.min(359.9, x * 360); });
    hex.addEventListener("input", () => {
      let t = hex.value.trim();
      if (!t.startsWith("#")) t = "#" + t;
      if (/^#[0-9a-f]{6}$/i.test(t)) { [h, s, v] = hexToHsv(t.toLowerCase()); paint(true); }
    });
    const close = () => { pop.hidden = true; document.removeEventListener("pointerdown", outside, true); document.removeEventListener("keydown", keys, true); };
    const use = () => { const c = current(); rememberColor(c); close(); onPick(c); };
    const outside = (e) => { if (!pop.contains(e.target) && e.target !== anchor) close(); };
    const keys = (e) => { if (e.key === "Escape") close(); else if (e.key === "Enter") use(); };
    $(".cp-use", pop).addEventListener("click", use);
    $(".cp-close", pop).addEventListener("click", close);
    $(".cp-drop", pop)?.addEventListener("click", async () => {
      try { const r = await new window.EyeDropper().open(); [h, s, v] = hexToHsv(r.sRGBHex.toLowerCase()); paint(); } catch (_) { /* cancelled */ }
    });
    chips($(".cp-recent", pop), recentColors(), "Nenhuma ainda");
    paint();
    pop.hidden = false;
    const r = anchor.getBoundingClientRect();
    const left = Math.max(8, Math.min(window.innerWidth - pop.offsetWidth - 8, r.left - pop.offsetWidth / 2 + r.width / 2));
    const above = r.top - pop.offsetHeight - 8;
    pop.style.left = `${left}px`;
    pop.style.top = `${above >= 8 ? above : Math.min(window.innerHeight - pop.offsetHeight - 8, r.bottom + 8)}px`;
    setTimeout(() => { document.addEventListener("pointerdown", outside, true); document.addEventListener("keydown", keys, true); }, 0);
  }

  function swatches(container, getColor, setColor) {
    container.innerHTML = PALETTE.map((c) => `<button type="button" class="swatch" data-color="${c}" style="background:${c}" title="${c}"></button>`).join("") +
      `<button type="button" class="swatch custom" title="Cor personalizada"><i></i></button>` +
      `<input class="hex-input" maxlength="7" spellcheck="false" placeholder="#RRGGBB" title="Digite uma cor em hexadecimal">`;
    const hex = $(".hex-input", container);
    const custom = $(".swatch.custom", container);
    const sync = () => {
      const current = (getColor() || "").toLowerCase();
      $$(".swatch[data-color]", container).forEach((b) => b.classList.toggle("active", b.dataset.color === current));
      // a color outside the palette shows inside the rainbow button
      const own = /^#[0-9a-f]{6}$/.test(current) && !PALETTE.includes(current);
      custom.classList.toggle("active", own);
      $("i", custom).style.background = own ? current : "";
      if (document.activeElement !== hex) hex.value = (current || "").toUpperCase();
    };
    $$(".swatch[data-color]", container).forEach((b) => b.addEventListener("click", () => { setColor(b.dataset.color); sync(); }));
    custom.addEventListener("click", () => openColorPicker(custom, getColor() || "#ff7a1a", (c) => { setColor(c); sync(); }));
    hex.addEventListener("change", () => {
      let v = hex.value.trim();
      if (!v.startsWith("#")) v = "#" + v;
      if (/^#[0-9a-f]{6}$/i.test(v)) { setColor(v.toLowerCase()); sync(); } else { hex.value = (getColor() || "").toUpperCase(); }
    });
    hex.addEventListener("keydown", (e) => { if (e.key === "Enter") hex.blur(); });
    container._sync = sync;
    sync();
    return sync;
  }

  function sizeCanvas(canvas) {
    const cells = panel()[0];
    const px = Math.round(canvas.clientWidth * devicePixelRatio) || 400;
    const size = Math.max(cells, Math.floor(px / cells) * cells);
    if (canvas.width !== size) { canvas.width = canvas.height = size; canvas._dirty = true; }
  }

  async function activate(label, fn) {
    const k = core();
    if (!k.connected()) { k.openDrawer(); k.toast("info", "Conecte a tela primeiro"); return false; }
    try {
      await fn();
      k.setPaused(true);
      k.toast("ok", `${label} na tela`);
      return true;
    } catch (_) { return false; }
  }

  // ---------- tiny pixel font for the clock preview ----------

  const DIGITS = {
    0: ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    1: ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    2: ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    3: ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    4: ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    5: ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    6: ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    7: ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    8: ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    9: ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
  };
  const SMALL = {
    0: ["111", "101", "101", "101", "111"], 1: ["010", "110", "010", "010", "111"], 2: ["111", "001", "111", "100", "111"],
    3: ["111", "001", "111", "001", "111"], 4: ["101", "101", "111", "001", "001"], 5: ["111", "100", "111", "001", "111"],
    6: ["111", "100", "111", "101", "111"], 7: ["111", "001", "010", "010", "010"], 8: ["111", "101", "111", "101", "111"],
    9: ["111", "101", "111", "001", "111"], "/": ["001", "001", "010", "100", "100"],
  };

  const tr = (text) => (window.KPI18n ? KPI18n.t(text) : text);
  const dayMonth = (d) => (window.KPI18n ? KPI18n.dayMonth(d) : `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`);
  const hour24 = () => (M.clock ? M.clock.hour24 !== false : true);

  function buffer(w, h) { return new Uint8ClampedArray(w * h * 3); }
  function put(buf, w, h, x, y, c) {
    if (x < 0 || y < 0 || x >= w || y >= h) return;
    const j = (y * w + x) * 3;
    buf[j] = c[0]; buf[j + 1] = c[1]; buf[j + 2] = c[2];
  }
  function glyph(buf, w, h, rows, x, y, c, scale = 1) {
    rows.forEach((row, ry) => [...row].forEach((bit, rx) => {
      if (bit === "1") for (let sy = 0; sy < scale; sy++) for (let sx = 0; sx < scale; sx++) put(buf, w, h, x + rx * scale + sx, y + ry * scale + sy, c);
    }));
  }

  // ---------- the clock styles as the 32x32 display draws them (read from photos of the device) ----------

  const rows = (s) => s.trim().split(/\s+/);
  const F35 = {
    0: rows("111 101 101 101 111"), 1: rows("010 110 010 010 111"), 2: rows("111 001 111 100 111"),
    3: rows("111 001 111 001 111"), 4: rows("101 101 111 001 001"), 5: rows("111 100 111 001 111"),
    6: rows("111 100 111 101 111"), 7: rows("111 001 001 001 001"), 8: rows("111 101 111 101 111"),
    9: rows("111 101 111 001 111"),
  };
  const F45 = {
    0: rows("1111 1001 1001 1001 1111"), 1: rows("0010 0110 0010 0010 0111"), 2: rows("1111 0001 1111 1000 1111"),
    3: rows("1111 0001 0111 0001 1111"), 4: rows("1001 1001 1111 0001 0001"), 5: rows("1111 1000 1111 0001 1111"),
    6: rows("1111 1000 1111 1001 1111"), 7: rows("1111 0001 0010 0100 0100"), 8: rows("1111 1001 1111 1001 1111"),
    9: rows("1111 1001 1111 0001 1111"),
  };
  const F47 = {
    0: rows("1111 1001 1001 1001 1001 1001 1111"), 1: rows("0010 0110 0010 0010 0010 0010 0111"),
    2: rows("1111 0001 0001 1111 1000 1000 1111"), 3: rows("1111 0001 0001 1111 0001 0001 1111"),
    4: rows("1001 1001 1001 1001 1111 0001 0001"), 5: rows("1111 1000 1000 1111 0001 0001 1111"),
    6: rows("1111 1000 1000 1111 1001 1001 1111"), 7: rows("1111 0001 0001 0010 0100 0100 0100"),
    8: rows("1111 1001 1001 1111 1001 1001 1111"), 9: rows("1111 1001 1001 1111 0001 0001 1111"),
  };
  const F57 = {
    0: rows("01110 10001 10001 10001 10001 10001 01110"), 1: rows("00100 01100 00100 00100 00100 00100 01110"),
    2: rows("01110 10001 00001 00010 00100 01000 11111"), 3: rows("11111 00010 00100 00010 00001 10001 01110"),
    4: rows("00010 00110 01010 10010 11111 00010 00010"), 5: rows("11111 10000 11110 00001 00001 10001 01110"),
    6: rows("00110 01000 10000 11110 10001 10001 01110"), 7: rows("11111 10001 00001 00010 00100 00100 00100"),
    8: rows("01110 10001 10001 01110 10001 10001 01110"), 9: rows("01110 10001 10001 01111 00001 00010 01100"),
  };

  // pictures in 2x2 blocks; each letter is a color
  const TREE = rows("...S... ..GGG.. ..RGG.. .GGGSG. .GWGGG. GGGGGPG GOGTGGG ...T...");
  const HOURGLASS = rows("WWWWWW .W..W. .W..W. ..WW.. .WSSW. .WSSW. WWWWWW");
  const ART_COLORS = {
    S: [34, 240, 247], G: [26, 212, 176], R: [228, 20, 48], W: [240, 255, 244], P: [248, 184, 248],
    O: [224, 172, 152], T: [166, 188, 164], D: [20, 144, 236], L: [32, 232, 247], V: [200, 212, 252],
  };
  // the alarm clock frame, left half; the right half is its mirror
  const ALARM_LEFT = [
    "..DDDDDD......LL", "..DDDDDD......LL", "DDDDDDLLLLLLLLLL", "DDDDDDLLLLLLLLLL",
    "DDDDLL..........", "DDDDLL..........", "DDLL............", "DDLL............",
    "DDLL............", "..LL............",
    ...Array(16).fill(".LL............."),
    "...LL...........", "...LL...........", ".DDDDLL.........", ".DDDDLL.........",
    ".DDDD..LLLLLLLLL", ".DDDD..LLLLLLLLL",
  ];
  const ALARM = ALARM_LEFT.map((half) => half + [...half].reverse().join(""));
  // the checkered bands: blocks of 2x2 that mirror around the middle
  const CHECK_A = [0, 4, 8, 12, 18, 22, 26, 30];
  const CHECK_B = [2, 6, 10, 14, 16, 20, 24, 28];

  function art(buf, w, h, pic, x0, y0, scale) {
    pic.forEach((line, ry) => [...line].forEach((ch, rx) => {
      const c = ART_COLORS[ch];
      if (c) for (let sy = 0; sy < scale; sy++) for (let sx = 0; sx < scale; sx++) put(buf, w, h, x0 + rx * scale + sx, y0 + ry * scale + sy, c);
    }));
  }
  function block(buf, w, h, x, y, c) { for (let sy = 0; sy < 2; sy++) for (let sx = 0; sx < 2; sx++) put(buf, w, h, x + sx, y + sy, c); }

  /** Draws one of the display's own clock styles on 32x32. text is HHMM. Returns false for a style it does not know. */
  function deviceClock(buf, w, h, style, text, c, t) {
    const [h1, h2, m1, m2] = [...text];
    const digits = (font, places) => places.forEach(([d, x, y]) => glyph(buf, w, h, font[d], x, y, c, 2));
    if (style === 0) {
      for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
        if (x > 1 && y > 1 && x < 30 && y < 30) continue;
        const angle = Math.atan2(y - 15.5, x - 15.5) / (2 * Math.PI);
        put(buf, w, h, x, y, hsv(angle + t / 4000, 0.85, 1));
      }
      digits(F45, [[h1, 8, 4], [h2, 18, 4], [m1, 8, 18], [m2, 18, 18]]);
      block(buf, w, h, 4, 20, c); block(buf, w, h, 4, 24, c);
      return true;
    }
    if (style === 1 || style === 4) {
      digits(F47, [[h1, 5, 1], [h2, 14, 1]]);
      block(buf, w, h, 24, 4, c); block(buf, w, h, 24, 10, c);
      if (style === 1) { art(buf, w, h, TREE, 0, 16, 2); digits(F47, [[m1, 15, 17], [m2, 24, 17]]); }
      else { art(buf, w, h, HOURGLASS, 0, 17, 2); digits(F47, [[m1, 13, 17], [m2, 22, 17]]); }
      return true;
    }
    if (style === 2) {
      const band = (y, cols, color) => cols.forEach((x) => block(buf, w, h, x, y, color));
      band(0, CHECK_A, ART_COLORS.S); band(2, CHECK_B, ART_COLORS.S); band(4, CHECK_A, ART_COLORS.V);
      band(26, CHECK_A, ART_COLORS.V); band(28, CHECK_B, ART_COLORS.S); band(30, CHECK_A, ART_COLORS.S);
      digits(F35, [[h1, 1, 12], [h2, 8, 12], [m1, 18, 12], [m2, 25, 12]]);
      block(buf, w, h, 15, 14, c); block(buf, w, h, 15, 18, c);
      return true;
    }
    if (style === 3) {
      for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) put(buf, w, h, x, y, c);
      [[h1, 7, 1], [h2, 19, 1], [m1, 7, 17], [m2, 19, 17]].forEach(([d, x, y]) => glyph(buf, w, h, F57[d], x, y, [0, 0, 0], 2));
      return true;
    }
    if (style === 7) {
      // a frame 2 LEDs thick; each corner owns half of the two sides next to it, in its own color
      for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
        if (x > 1 && y > 1 && x < 30 && y < 30) continue;
        const corner = (y < 16 ? 0 : 3) + (x < 16 ? 0 : y < 16 ? 1 : -1);
        put(buf, w, h, x, y, hsv(corner / 4 + t / 6000, 0.85, 1));
      }
      digits(F45, [[h1, 8, 4], [h2, 18, 4], [m1, 8, 18], [m2, 18, 18]]);
      return true;
    }
    if (style === 5) {
      art(buf, w, h, ALARM, 0, 0, 1);
      digits(F35, [[h1, 10, 6], [h2, 18, 6], [m1, 10, 18], [m2, 18, 18]]);
      block(buf, w, h, 7, 20, c); block(buf, w, h, 7, 24, c);
      return true;
    }
    return false;
  }

  function clockFrame(opts, t, w, h) {
    const buf = buffer(w, h);
    const c = hexToRgb(opts.color);
    const style = opts.style;
    const now = new Date();
    let hours = now.getHours();
    if (!opts.hour24) hours = hours % 12 || 12;
    const text = String(hours).padStart(2, "0") + String(now.getMinutes()).padStart(2, "0");
    const s = w >= 32 ? 1 : 0;
    if (style === FOX_CLOCK) {
      const blink = t % 4000 > 3860;
      const fox = core().LED.foxRGB(blink);
      for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) {
        const j = (y * 16 + x) * 3;
        if (fox[j] + fox[j + 1] + fox[j + 2] > 0) put(buf, w, h, 8 + x, y, [fox[j], fox[j + 1], fox[j + 2]]);
      }
      const fy = opts.date ? 17 : 20;
      const fx = 4;
      [...text].forEach((d, i) => glyph(buf, w, h, DIGITS[d], fx + i * 6 + (i >= 2 ? 2 : 0), fy, c));
      if (Math.floor(t / 1000) % 2 === 0) { put(buf, w, h, fx + 12, fy + 2, c); put(buf, w, h, fx + 12, fy + 4, c); }
      if (opts.date) {
        const date = dayMonth(now);
        [...date].forEach((ch, i) => glyph(buf, w, h, SMALL[ch], 7 + i * 4, 26, c.map((v) => v * 0.7)));
      }
      return buf;
    }
    if (w === 32 && h === 32 && deviceClock(buf, w, h, style, text, c, t)) return buf;
    // the rest is a guess: style 6, and panels that are not 32x32
    if (style === 2) for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (((x >> 2) + (y >> 2)) % 2) put(buf, w, h, x, y, [40, 40, 52]);
    if (style === 0 || style === 6) {
      for (let i = 0; i < 2 * (w + h); i++) {
        const [x, y] = i < w ? [i, 0] : i < w + h ? [w - 1, i - w] : i < 2 * w + h ? [2 * w + h - 1 - i, h - 1] : [0, 2 * (w + h) - 1 - i];
        put(buf, w, h, x, y, style === 0 ? hsv(i / (2 * (w + h)) + t / 4000, 1, 1) : c.map((v) => v * 0.5));
      }
    }
    if (style === 7) [[0, 0], [w - 3, 0], [0, h - 3], [w - 3, h - 3]].forEach(([x0, y0], i) => {
      for (let y = 0; y < 3; y++) for (let x = 0; x < 3; x++) put(buf, w, h, x0 + x, y0 + y, hsv(i / 4 + t / 3000, 1, 1));
    });
    if (style === 1) for (let y = 0; y < 9; y++) for (let x = -y; x <= y; x++) if (Math.abs(x) <= y / 1.5) put(buf, w, h, w - 6 + x, h - 12 + y, [40, 180, 70]);
    if (style === 4) for (let y = 0; y < 8; y++) { const r = Math.abs(3.5 - y); for (let x = -r; x <= r; x++) put(buf, w, h, w - 5 + Math.round(x), h - 10 + y, y < 4 ? [200, 170, 80] : [120, 100, 40]); }
    if (style === 5) for (let a = 0; a < 20; a++) put(buf, w, h, w - 6 + Math.round(Math.cos(a / 3.2) * 3), h - 7 + Math.round(Math.sin(a / 3.2) * 3), c);
    const digitW = 5 * s + (s ? 1 : 0);
    const totalW = s ? 4 * 6 + 2 : 0;
    const x0 = Math.floor((w - totalW) / 2) + 1;
    const y0 = opts.date ? 6 : Math.floor((h - 7) / 2);
    const colorAt = (x) => (style === 0 ? hsv(x / w + t / 4000, 0.9, 1) : c);
    [...text].forEach((d, i) => {
      const x = x0 + i * digitW + (i >= 2 ? 2 : 0);
      glyph(buf, w, h, DIGITS[d], x, y0, colorAt(x));
    });
    if (Math.floor(t / 500) % 2) { put(buf, w, h, x0 + 2 * digitW, y0 + 2, c); put(buf, w, h, x0 + 2 * digitW, y0 + 4, c); }
    if (opts.date) {
      const date = dayMonth(now);
      const dx = Math.floor((w - date.length * 4) / 2) + 1;
      [...date].forEach((ch, i) => glyph(buf, w, h, SMALL[ch], dx + i * 4, y0 + 11, c.map((v) => v * 0.7)));
    }
    return buf;
  }

  // the phone interface draws the display's own clocks with this too
  window.KPClocks = { styles: CLOCKS.slice(0, FOX_CLOCK), frame: clockFrame };

  // ---------- effects preview ----------

  function effectFrame(opts, t, w, h) {
    const buf = buffer(w, h);
    const colors = opts.colors.map(hexToRgb);
    const n = colors.length;
    const mix = (pos) => {
      const p = ((pos % 1) + 1) % 1 * n;
      const i = Math.floor(p), f = p - i;
      const a = colors[i % n], b = colors[(i + 1) % n];
      return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
    };
    const seed = Math.floor(t / 140);
    const rand = (x, y, k = 0) => { const v = Math.sin(x * 12.9898 + y * 78.233 + (seed + k) * 37.719) * 43758.5453; return v - Math.floor(v); };
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let c = [0, 0, 0];
        switch (opts.style) {
          case 0: c = mix(x / w + t / 3000); break;
          case 1: if (rand(x, y) > 0.9) c = colors[Math.floor(rand(y, x, 1) * n)]; break;
          case 2: c = mix(t / 6000).map((v) => v * 0.35); if (rand(x, y) > 0.93) c = [255, 255, 255]; break;
          case 3: c = mix(y / h - t / 3000); break;
          case 4: c = mix((x + y) / (w + h) + t / 3000); break;
          case 5: if (((x - y + Math.floor(t / 80)) % 8 + 8) % 8 < 2) c = mix((x - y) / (w + h)); break;
          case 6: c = colors[Math.floor(rand(x, y) * n)]; break;
          case 7: {
            // the same waves as the plasma sample, painted with the chosen colors; 2880 ms is one seamless loop
            const ph = (t / 2880) * 2 * Math.PI, u = (x / w) * 6, v = (y / h) * 6;
            const wave = (Math.sin(u + ph) + Math.sin(v * 0.8 - ph) + Math.sin((u + v) * 0.6 + ph)
              + Math.sin(Math.hypot(u - 3, v - 3) * 1.4 - 2 * ph)) / 4;
            c = mix((wave + 1) / 2 + t / 2880);
            break;
          }
        }
        put(buf, w, h, x, y, c);
      }
    }
    return buf;
  }

  // ---------- text preview ----------

  // Measured on the 32x32 screen (2026-12-08): the device waits a fixed time per pixel, and that time grows in a
  // straight line as the speed goes down. A lap of a 240 px marquee took about 4 s at 100%, 15 s at 80% and 60 s at 5%.
  const textStepMs = (speed) => 16.7 + 2.4 * (100 - speed);
  const textLapSeconds = (speed, w) => (M.textStrip ? ((M.textStrip.width + w) * textStepMs(speed)) / 1000 : null);

  function textFrame(opts, t, w, h) {
    const buf = buffer(w, h);
    const strip = M.textStrip;
    if (!strip) return buf;
    const bits = strip._bits;
    const sw = strip.width, sh = strip.height;
    const pos = Math.floor(t / textStepMs(opts.speed));
    const y0 = Math.floor((h - sh) / 2);
    let ox = 0, oy = 0, visible = true, alpha = 1;
    switch (opts.mode) {
      case 1: ox = (pos % (sw + w)) - w; break;
      case 2: ox = sw - (pos % (sw + w)); break;
      case 3: oy = h - (pos % (sh + h)); ox = 0; break;
      case 4: oy = (pos % (sh + h)) - sh; ox = 0; break;
      case 5: visible = Math.floor(t / 500) % 2 === 0; break;
      case 6: alpha = 0.5 + 0.5 * Math.sin(t / 400); break;
      default: ox = 0;
    }
    const color = hexToRgb(opts.color);
    const bg = opts.background ? hexToRgb(opts.background) : null;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const sx = x + ox, sy = opts.mode === 3 || opts.mode === 4 ? y - oy : y - y0;
        const on = visible && sx >= 0 && sy >= 0 && sx < sw && sy < sh && bits[sy * sw + sx];
        let c = bg || [0, 0, 0];
        if (on) {
          if (opts.colorMode === 0) c = [255, 255, 255];
          else if (opts.colorMode === 1) c = color;
          else c = hsv((sx / 40 + t / (1500 + opts.colorMode * 400)) % 1, 1, 1);
          c = c.map((v) => v * alpha);
        }
        put(buf, w, h, x, y, c);
      }
    }
    return buf;
  }

  let stripTimer = null;
  function loadStrip() {
    clearTimeout(stripTimer);
    stripTimer = setTimeout(async () => {
      const text = M.text.text.trim();
      if (!text) { M.textStrip = null; return; }
      try {
        const strip = await window.pywebview.api.text_preview({ text, font: M.text.font });
        const bin = atob(strip.bits);
        strip._bits = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) strip._bits[i] = bin.charCodeAt(i);
        M.textStrip = strip;
        syncText();
      } catch (error) { console.warn(error); }
    }, 180);
  }

  // ---------- characters of the fox screens ----------

  const CLOCK_SCENES = [["classic", "Clássico"], ["sky", "Céu"], ["peek", "Espiando"], ["full", "Completo"]];
  const CLOCK_EXTRAS = [["date", "Data"], ["temp", "Temperatura"], ["none", "Nada"]];
  const WEATHER_LAYOUTS = [["scene", "Paisagem"], ["fox", "Raposa"], ["info", "Painel"]];

  async function loadCharacters(force) {
    if (M.characters && !force) return M.characters;
    try { M.characters = await window.pywebview.api.characters(); } catch (_) { M.characters = []; }
    return M.characters;
  }

  /** A grid of the characters; get() says which is chosen and set(id) picks one. Every grid is redrawn when a pet
   *  is generated or forgotten. removable: generated pets get an × to forget them. */
  async function charGrid(box, get, set, removable) {
    M.charGrids = M.charGrids || [];
    if (!M.charGrids.some((g) => g.box === box)) M.charGrids.push({ box, get, set, removable });
    const list = await loadCharacters();
    box.innerHTML = list.map((c) => `<button type="button" data-v="${c.id}" title="${c.name}${c.species ? ` · ${c.species}` : ""}"><canvas width="16" height="16"></canvas><span data-i18n-skip>${c.name}</span>${removable && c.generated ? `<i class="char-x" data-x="${c.id}" title="Apagar este bichinho">×</i>` : ""}</button>`).join("");
    $$(".char-x", box).forEach((x) => x.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        const out = await core().call("forget_pet", x.dataset.x);
        Object.assign(core().S.settings, { pets: out.pets, pet: out.pet, clock: out.clock, weatherLook: out.weatherLook });
        if (M.clock && out.clock) M.clock.character = out.clock.character;
        await refreshCharGrids();
        syncPet();
        loadPetPreview();
      } catch (_) { /* toast */ }
    }));
    list.forEach((c, i) => {
      const canvas = $$("canvas", box)[i];
      const bin = atob(c.rgb);
      const rgb = new Uint8ClampedArray(bin.length);
      for (let k = 0; k < bin.length; k++) rgb[k] = bin.charCodeAt(k);
      core().LED.drawPixels(canvas, rgb, 16, 16);
    });
    $$("button", box).forEach((b) => b.addEventListener("click", () => set(b.dataset.v)));
    box._sync = () => $$("button", box).forEach((b) => b.classList.toggle("active", b.dataset.v === get()));
    box._sync();
  }

  async function refreshCharGrids() {
    await loadCharacters(true);
    for (const g of M.charGrids || []) await charGrid(g.box, g.get, g.set, g.removable);
  }

  function chips(box, items, get, set) {
    box.innerHTML = items.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $$("button", box).forEach((b) => b.addEventListener("click", () => set(b.dataset.v)));
    box._sync = () => $$("button", box).forEach((b) => b.classList.toggle("active", b.dataset.v === get()));
    box._sync();
  }

  let clockPreviewTimer = null;
  function loadClockPreview() {
    clearTimeout(clockPreviewTimer);
    clockPreviewTimer = setTimeout(async () => {
      if (M.clock.style !== FOX_CLOCK) { M.clockPreview = null; return; }
      try {
        const p = await window.pywebview.api.live_preview("foxclock", { ...M.clock, fox: true });
        if (p && !p.error) M.clockPreview = core().LED.decodePreview(p);
      } catch (error) { console.warn(error); }
    }, 120);
  }

  // ---------- pages ----------

  function initClock() {
    const s = core().S.settings;
    M.clock = { style: 0, date: true, hour24: true, color: "#ff7a1a", character: "fox", scene: "classic", react: true, ...(s.clock || {}) };
    if (!M.clock.extra) M.clock.extra = M.clock.date ? "date" : "none";
    if (M.clock.fox) M.clock.style = FOX_CLOCK;
    charGrid($("#clockChars"), () => M.clock.character, (v) => { M.clock.character = v; syncClock(); });
    chips($("#clockScene"), CLOCK_SCENES, () => M.clock.scene, (v) => { M.clock.scene = v; syncClock(); });
    chips($("#clockExtra"), CLOCK_EXTRAS, () => M.clock.extra, (v) => {
      if (v === "temp" && !s.weatherPlace) { core().toast("info", "Escolha o lugar na página Clima para mostrar a temperatura"); }
      M.clock.extra = v;
      M.clock.date = v === "date";
      syncClock();
    });
    $("#clockReact").addEventListener("click", () => { M.clock.react = !M.clock.react; syncClock(); });
    const grid = $("#clockStyles");
    grid.innerHTML = CLOCKS.map(([name, sub], i) => `<button type="button" class="tile" data-i="${i}"><canvas width="16" height="16"></canvas><span><b>${name}</b><small>${sub}</small></span></button>`).join("");
    $$(".tile", grid).forEach((tile) => tile.addEventListener("click", () => { M.clock.style = Number(tile.dataset.i); syncClock(); }));
    $("#clockDate").addEventListener("click", () => { M.clock.date = !M.clock.date; syncClock(); });
    $("#clock24").addEventListener("click", () => { M.clock.hour24 = !M.clock.hour24; syncClock(); });
    swatches($('[data-swatches="clock"]'), () => M.clock.color, (c) => { M.clock.color = c; syncClock(); });
    $("#clockAdd").addEventListener("click", async () => {
      try {
        core().S.settings.clock = await core().call("set_clock", { ...M.clock, fox: M.clock.style === FOX_CLOCK });
        core().addLive("clock");
      } catch (_) { /* toast shown */ }
    });
    $("#clockShow").addEventListener("click", () => {
      if (M.clock.style === FOX_CLOCK) activate("Raposa com relógio", () => core().call("show_live", "foxclock", M.clock));
      else activate("Relógio", () => core().call("show_clock", M.clock));
    });
    syncClock();
  }

  /** Sizes a thumbnail so each LED covers a whole number of screen pixels, or the pixels come out uneven. */
  function crisp(canvas, leds) {
    const dpr = window.devicePixelRatio || 1;
    const k = Math.max(1, Math.round((38 * dpr) / leds));
    const size = `${(leds * k) / dpr}px`;
    if (canvas.style.width !== size) canvas.style.width = canvas.style.height = size;
  }

  function syncClock() {
    M.tileMinute = new Date().getMinutes();
    $$("#clockStyles .tile").forEach((tile) => {
      const i = Number(tile.dataset.i);
      tile.classList.toggle("active", i === M.clock.style);
      const canvas = $("canvas", tile);
      crisp(canvas, 32);
      // t = 500 ms: the colon is lit and the fox has its eyes open
      core().LED.drawPixels(canvas, clockFrame({ ...M.clock, style: i, date: false }, 500, 32, 32), 32, 32);
    });
    $("#clockDate").classList.toggle("on", M.clock.date);
    const fox = M.clock.style === FOX_CLOCK;
    $("#clockFox").hidden = !fox;
    $("#clockDate").hidden = fox;  // the fox clock says what goes under the time with its own chips
    ["#clockChars", "#clockScene", "#clockExtra"].forEach((id) => $(id)._sync?.());
    $("#clockReact").classList.toggle("on", M.clock.react !== false);
    loadClockPreview();
    $('[data-page="clock"] .hint.center').textContent = fox
      ? "A raposinha é desenhada pelo app e atualizada a cada minuto, então precisa do app aberto."
      : "Prévia aproximada. Cada estilo é desenhado pela própria tela.";
    $("#clockShow small").textContent = fox ? "Fica até você trocar" : "Pausa a playlist";
    $("#clock24").classList.toggle("on", M.clock.hour24);
    $('[data-swatches="clock"]')._sync?.();
  }

  async function initText() {
    const s = core().S.settings;
    M.text = { text: "Kitsune Pixel", font: "Rain-DRM3.otf", mode: 1, speed: 80, colorMode: 1, color: "#ff7a1a", background: null, ...(s.text || {}) };
    M.lastBg = M.text.background || "#1b1340";
    try {
      const info = await window.pywebview.api.mode_info();
      M.fonts = info.fonts;
      $("#textInput").maxLength = info.maxText;
    } catch (_) { M.fonts = []; }
    $("#fontList").innerHTML = M.fonts.map((f) => `<button type="button" data-file="${f.file}">${f.name}</button>`).join("");
    $$("#fontList button").forEach((b) => b.addEventListener("click", () => { M.text.font = b.dataset.file; syncText(); loadStrip(); }));
    $("#textModes").innerHTML = TEXT_MODES.map((name, i) => `<button type="button" data-i="${i}">${name}</button>`).join("");
    $$("#textModes button").forEach((b) => b.addEventListener("click", () => { M.text.mode = Number(b.dataset.i); syncText(); }));
    $("#textColorModes").innerHTML = TEXT_COLORS.map((name, i) => `<button type="button" data-i="${i}">${name}</button>`).join("");
    $$("#textColorModes button").forEach((b) => b.addEventListener("click", () => { M.text.colorMode = Number(b.dataset.i); syncText(); }));
    const input = $("#textInput");
    input.value = M.text.text;
    input.addEventListener("input", () => { M.text.text = input.value.replace(/\s+/g, " "); syncText(); loadStrip(); });
    const speed = $("#textSpeed");
    speed.addEventListener("input", () => { M.text.speed = Number(speed.value); syncText(); });
    swatches($('[data-swatches="text"]'), () => M.text.color, (c) => { M.text.color = c; if (M.text.colorMode !== 1) M.text.colorMode = 1; syncText(); });
    swatches($('[data-swatches="textbg"]'), () => M.text.background || M.lastBg, (c) => { M.text.background = c; M.lastBg = c; syncText(); });
    $("#textBgToggle").addEventListener("click", () => { M.text.background = M.text.background ? null : M.lastBg; syncText(); });
    $("#textSave").addEventListener("click", () => {
      if (!M.text.text.trim() || !M.textStrip) { core().toast("info", "Escreva algum texto"); return; }
      const [frames, durations] = textAnimation();
      // scrolling text plays once through in its slot; the time picker can count more plays
      saveFrames(`${tr("Texto")}: ${M.text.text.trim().slice(0, 28)}`, frames, durations, { loops: 1 });
    });
    $("#textShow").addEventListener("click", () => {
      if (!M.text.text.trim()) { core().toast("info", "Escreva algum texto"); return; }
      activate("Texto", () => core().call("show_text", M.text));
    });
    syncText();
    loadStrip();
  }

  function syncText() {
    $("#textCount").textContent = `${M.text.text.length} / ${$("#textInput").maxLength}`;
    $$("#fontList button").forEach((b) => b.classList.toggle("active", b.dataset.file === M.text.font));
    $$("#textModes button").forEach((b) => b.classList.toggle("active", Number(b.dataset.i) === M.text.mode));
    $$("#textColorModes button").forEach((b) => b.classList.toggle("active", Number(b.dataset.i) === M.text.colorMode));
    const speed = $("#textSpeed");
    speed.value = M.text.speed;
    core().paintSlider(speed);
    const lap = textLapSeconds(M.text.speed, panel()[0]);
    const scrolls = M.text.mode >= 1 && M.text.mode <= 2;
    $("#textSpeedOut").textContent = scrolls && lap ? `${M.text.speed}% · volta em ${lap < 10 ? lap.toFixed(1).replace(".", ",") : Math.round(lap)} s` : `${M.text.speed}%`;
    $("#textBgToggle").classList.toggle("on", !!M.text.background);
    $('[data-swatches="textbg"]').style.opacity = M.text.background ? 1 : 0.35;
    $('[data-swatches="text"]')._sync?.();
    $('[data-swatches="textbg"]')._sync?.();
  }

  function initEffects() {
    const s = core().S.settings;
    M.effect = { style: 0, colors: ["#ff7a1a", "#9d7bff", "#3ddc97"], ...(s.effect || {}) };
    const grid = $("#effectStyles");
    grid.innerHTML = EFFECTS.map(([name, sub], i) => `<button type="button" class="tile" data-i="${i}"><canvas width="16" height="16"></canvas><span><b>${name}</b><small>${sub}</small></span></button>`).join("");
    $$(".tile", grid).forEach((tile) => tile.addEventListener("click", () => { M.effect.style = Number(tile.dataset.i); syncEffects(); }));
    swatches($('[data-swatches="effect"]'), () => "", (c) => {
      if (M.effect.colors.length >= 7) { core().toast("info", "No máximo 7 cores"); return; }
      M.effect.colors.push(c);
      syncEffects();
    });
    // the animation the page draws goes to the display as a GIF, so the screen shows exactly the preview
    $("#effectShow").addEventListener("click", () => activate("Efeito", () => {
      const [frames, durations] = effectAnimation();
      const [w, h] = panel();
      return core().call("show_effect", M.effect, frames.map(b64), durations, w, h);
    }));
    $("#effectSave").addEventListener("click", () => {
      const [frames, durations] = effectAnimation();
      saveFrames(`${tr("Efeito")}: ${tr(EFFECTS[M.effect.style][0])}`, frames, durations);
    });
    syncEffects();
  }

  function syncEffects() {
    $$("#effectStyles .tile").forEach((tile) => {
      const i = Number(tile.dataset.i);
      tile.classList.toggle("active", i === M.effect.style);
      crisp($("canvas", tile), 16);
      core().LED.drawPixels($("canvas", tile), effectFrame({ ...M.effect, style: i }, 900, 16, 16), 16, 16);
    });
    const list = $("#effectColors");
    list.innerHTML = M.effect.colors.map((c, i) => `<span class="color-pill"><i style="background:${c}"></i>${c}<button type="button" data-i="${i}" title="Tirar"><svg class="icon"><use href="#i-x"/></svg></button></span>`).join("");
    $$("button", list).forEach((b) => b.addEventListener("click", () => {
      if (M.effect.colors.length <= 2) { core().toast("info", "O efeito precisa de pelo menos 2 cores"); return; }
      M.effect.colors.splice(Number(b.dataset.i), 1);
      syncEffects();
    }));
  }

  // ---------- saving modes as GIFs (so they can go into the playlist) ----------

  async function saveFrames(name, frames, durations, entry) {
    const [w, h] = panel();
    try {
      const item = await core().call("save_animation", name, frames.map(b64), durations, w, h);
      await core().addItem(item);
      // straight into the first free playlist slot; with a full playlist it waits in the library
      if (!core().addToPlaylist(item.id, entry)) core().toast("info", `${item.name} ficou na biblioteca. Tire um item da playlist para pôr ele.`, 6000);
    } catch (_) { /* toast shown */ }
  }

  function textAnimation() {
    const [w, h] = panel();
    const strip = M.textStrip;
    const opts = { ...M.text };
    const step = textStepMs(opts.speed);
    const frames = [], durations = [];
    const add = (t, ms) => { frames.push(textFrame(opts, t, w, h).slice()); durations.push(Math.round(ms)); };
    const travel = opts.mode === 1 || opts.mode === 2 ? strip.width + w : opts.mode === 3 || opts.mode === 4 ? strip.height + h : 0;
    if (travel) {
      // whole pixels per frame, never faster than a GIF can play (20 ms) and at most 600 frames
      const k = Math.max(1, Math.ceil(travel / 600), Math.ceil(20 / step));
      for (let p = 0; p < travel; p += k) add(p * step, k * step);
      // the display counts slot time in whole seconds: a blank pause rounds one pass up to a whole second, so
      // "1 play" ends exactly when the text has gone, instead of showing the start of the next pass
      const total = durations.reduce((a, b) => a + b, 0);
      const pad = Math.ceil(total / 1000) * 1000 - total;
      if (pad >= 20) add(travel * step, pad);
      else if (pad > 0) durations[durations.length - 1] += pad;
    } else if (opts.mode === 5) {
      add(0, 500); add(500, 500);
    } else if (opts.mode === 6) {
      for (let i = 0; i < 16; i++) add((i * 2513) / 16, 2513 / 16);
    } else if (opts.colorMode >= 2) {
      const period = 1500 + opts.colorMode * 400;
      for (let i = 0; i < 24; i++) add((i * period) / 24, period / 24);
    } else {
      add(0, 1000);
    }
    return [frames, durations];
  }

  function effectAnimation() {
    const [w, h] = panel();
    const opts = { ...M.effect, colors: [...M.effect.colors] };
    const plan = { 0: [30, 100], 3: [30, 100], 4: [30, 100], 5: [8, 80], 2: [40, 150], 7: [36, 80] }[opts.style] || [20, 140];
    const frames = [], durations = [];
    for (let i = 0; i < plan[0]; i++) { frames.push(effectFrame(opts, i * plan[1], w, h).slice()); durations.push(plan[1]); }
    return [frames, durations];
  }

  // ---------- weather ----------

  function initWeather() {
    const place = core().S.settings.weatherPlace;
    if (place) $("#weatherQuery").value = place.query || place.name;
    const search = async () => {
      const query = $("#weatherQuery").value.trim();
      if (!query) { core().toast("info", "Digite um CEP ou o nome da cidade"); return; }
      const button = $("#weatherSearch");
      button.disabled = true;
      try {
        const info = await core().call("set_weather_place", query);
        core().S.settings.weatherPlace = info.place;
        showWeather(info);
        loadWeatherPreview();
      } catch (_) { /* toast */ } finally { button.disabled = false; }
    };
    $("#weatherSearch").addEventListener("click", search);
    $("#weatherQuery").addEventListener("keydown", (e) => { if (e.key === "Enter") search(); });
    $("#weatherRefresh").addEventListener("click", async () => {
      try { showWeather(await core().call("weather_info", true)); loadWeatherPreview(); } catch (_) { /* toast */ }
    });
    $("#weatherAdd").addEventListener("click", () => {
      if (!core().S.settings.weatherPlace) { core().toast("info", "Escolha o lugar primeiro"); $("#weatherQuery").focus(); return; }
      core().addLive("weather");
    });
    $("#weatherShow").addEventListener("click", () => {
      if (!core().S.settings.weatherPlace) { core().toast("info", "Escolha o lugar primeiro"); $("#weatherQuery").focus(); return; }
      activate("Clima", () => core().call("show_live", "weather"));
    });
    const look = () => ({ character: "fox", layout: "scene", unit: "C", react: true, refresh: 10, ...(core().S.settings.weatherLook || {}) });
    const setLook = async (change) => {
      core().S.settings.weatherLook = { ...look(), ...change };
      syncWeatherLook();
      try { core().S.settings.weatherLook = await core().call("set_weather_look", change); } catch (_) { /* toast */ }
      syncWeatherLook();
      if (M.lastWeather) showWeather(M.lastWeather);
      loadWeatherPreview();
      if (M.clock && M.clock.style === FOX_CLOCK) loadClockPreview();
    };
    M.weatherLook = look;
    chips($("#weatherLayout"), WEATHER_LAYOUTS, () => look().layout, (v) => setLook({ layout: v }));
    chips($("#weatherUnit"), [["C", "Celsius (°C)"], ["F", "Fahrenheit (°F)"]], () => look().unit, (v) => setLook({ unit: v }));
    chips($("#weatherEvery"), [5, 10, 15, 30].map((m) => [m, `${m} min`]), () => String(look().refresh), (v) => setLook({ refresh: Number(v) }));
    charGrid($("#weatherChars"), () => look().character, (v) => setLook({ character: v }));
    $("#weatherReact").addEventListener("click", () => setLook({ react: !look().react }));
    syncWeatherLook();
  }

  function syncWeatherLook() {
    ["#weatherLayout", "#weatherUnit", "#weatherEvery", "#weatherChars"].forEach((id) => $(id)._sync?.());
    $("#weatherReact").classList.toggle("on", M.weatherLook().react !== false);
  }

  const WEATHER_EMOJI = { clear: "☀️", partly: "⛅", cloudy: "☁️", fog: "🌫️", rain: "🌧️", snow: "❄️", storm: "⛈️" };

  function degrees(celsius) {
    if (celsius === null || celsius === undefined) return "–";
    const f = M.weatherLook && M.weatherLook().unit === "F";
    return `${Math.round(f ? celsius * 9 / 5 + 32 : celsius)}°`;
  }

  function showWeatherDetails(w) {
    const stats = [];
    if (w.feels !== undefined && w.feels !== null) stats.push(["Sensação", degrees(w.feels)]);
    if (w.high !== undefined && w.high !== null) stats.push(["Máx. / mín.", `${degrees(w.high)} / ${degrees(w.low)}`]);
    if (w.rain !== undefined && w.rain !== null) stats.push(["Chance de chuva", `${w.rain}%`]);
    if (w.humidity !== undefined && w.humidity !== null) stats.push(["Umidade", `${w.humidity}%`]);
    if (w.wind !== undefined && w.wind !== null) stats.push(["Vento", `${w.wind} km/h`]);
    if (w.uv !== undefined && w.uv !== null) {
      const uv = Math.round(w.uv);
      const level = uv >= 8 ? "muito alto" : uv >= 6 ? "alto" : uv >= 3 ? "moderado" : "baixo";
      stats.push(["Índice UV", `${uv} · ${level}`]);
    }
    if (w.sunrise) stats.push(["Nascer do sol", w.sunrise]);
    if (w.sunset) stats.push(["Pôr do sol", w.sunset]);
    const box = $("#weatherStats");
    box.hidden = !stats.length;
    box.innerHTML = stats.map(([k, v]) => `<div class="weather-stat"><small>${k}</small><b>${v}</b></div>`).join("");
    const days = $("#weatherDays");
    const list = w.days || [];
    days.hidden = !list.length;
    const lang = window.KPI18n ? KPI18n.locale() : "pt-BR";
    days.innerHTML = list.map((d) => {
      const name = new Date(`${d.date}T12:00:00`).toLocaleDateString(lang, { weekday: "short" }).replace(".", "");
      const rain = d.rain !== null && d.rain !== undefined ? `<small>💧 ${d.rain}%</small>` : "";
      return `<div class="weather-day"><span class="emoji">${WEATHER_EMOJI[d.kind] || "☁️"}</span><b>${name}</b><small><span class="hi">${degrees(d.high)}</span> <span class="lo">${degrees(d.low)}</span></small>${rain}</div>`;
    }).join("");
  }

  function showWeather(info) {
    const card = $("#weatherCard");
    if (!info || !info.weather) { card.hidden = true; $("#weatherStats").hidden = true; $("#weatherDays").hidden = true; return; }
    const w = info.weather;
    M.lastWeather = info;
    card.hidden = false;
    $("#weatherTemp").textContent = `${degrees(w.temp)}${M.weatherLook && M.weatherLook().unit === "F" ? "F" : "C"}`;
    showWeatherDetails(w);
    $("#weatherPlace").textContent = info.place.name;
    $("#weatherLabel").textContent = `${w.label}${w.isDay ? "" : ", noite"}`;
    $("#weatherUpdated").textContent = `Atualizado às ${window.KPI18n ? KPI18n.time(new Date(w.fetched * 1000), hour24()) : ""}`;
  }

  async function loadWeatherPreview() {
    if (!core().S.settings.weatherPlace) { M.weatherPreview = null; return; }
    try { M.weatherPreview = core().LED.decodePreview(await window.pywebview.api.live_preview("weather")); } catch (error) { console.warn(error); }
  }

  async function enterWeather() {
    // every visit: weather_info fetches again when the last fetch is older than the chosen interval
    if (!core().S.settings.weatherPlace) return;
    try { showWeather(await window.pywebview.api.weather_info(false)); } catch (_) { /* offline: the card stays hidden */ }
    loadWeatherPreview();
  }

  // ---------- pet ----------

  const PET_SOURCES = [["auto", "Automático"], ["routine", "Rotina"], ["time", "Hora do dia"], ["weather", "Clima"], ["mood", "Humor"]];
  const PET_LOOKS = [["body", "Inteira"], ["face", "Só a cara"]];
  const PET_PERIODS = [["now", "Agora"], ["morning", "Manhã"], ["afternoon", "Tarde"], ["evening", "Noite"], ["night", "Madrugada"]];
  const PET_WEATHERS = [["now", "Agora"], ["clear", "Sol"], ["hot", "Calor"], ["cloudy", "Nublado"], ["rain", "Chuva"], ["storm", "Tempestade"], ["snow", "Neve"], ["cold", "Frio"]];
  const PET_MOODS = [["happy", "😊", "Feliz"], ["play", "⚽", "Brincando"], ["calm", "😌", "Tranquilo"], ["sleepy", "🥱", "Com sono"],
    ["sleep", "😴", "Dormindo"], ["love", "😍", "Apaixonado"], ["angry", "😠", "Bravo"], ["sad", "😢", "Triste"],
    ["surprised", "😮", "Surpreso"], ["party", "🥳", "Festa"], ["gaming", "🎮", "Gamer"], ["work", "💻", "Trabalhando"],
    ["coffee", "☕", "Café"], ["study", "📚", "Estudando"], ["chill", "🎧", "Relaxando"], ["workout", "💪", "Exercício"]];
  const MOOD_COLORS = { happy: "#ffc23d", play: "#ff9d3d", calm: "#3ecf9a", sleepy: "#8f8fb3", sleep: "#5b5f8a", love: "#ff5fa2",
    angry: "#ff4b4b", sad: "#5b9dff", surprised: "#ffe14d", party: "#ff7a45", gaming: "#c86bff", work: "#3d9bff", coffee: "#c98a4b",
    study: "#8c7dff", chill: "#2ec4c4", workout: "#7bd13d" };
  const DAY_LETTERS = { "pt-BR": ["S", "T", "Q", "Q", "S", "S", "D"], en: ["M", "T", "W", "T", "F", "S", "S"], es: ["L", "M", "X", "J", "V", "S", "D"] };
  const dayLetters = () => DAY_LETTERS[window.KPI18n?.lang] || DAY_LETTERS["pt-BR"];
  const DAY_NAMES = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
  const PET_BACKGROUNDS = [["none", "Nenhum"], ["ground", "Chão"], ["scene", "Paisagem"]];
  const PET_SOURCE_HINTS = {
    auto: "Vive sozinho: acorda feliz de manhã, brinca à tarde, fica tranquilo à noite e dorme de madrugada.",
    routine: "Você monta a semana: cada momento tem dias, horário e um humor. Café de manhã, trabalho nos dias úteis, jogo no fim de semana...",
    time: "Só a hora do dia. Agora segue o relógio do PC; os outros prendem um momento.",
    weather: "Só o clima: guarda-chuva na chuva, gorro no frio, óculos no sol. Agora usa o tempo do lugar da página Clima.",
    mood: "Você escolhe como ele está.",
  };

  const petOptions = () => ({ character: "fox", look: "body", source: "auto", period: "now", weather: "now", mood: "happy", background: "none",
    game: true, dress: true, surprises: false, birthday: "", routine: [], ...(core().S.settings.pet || {}) });

  // ---------- the routine editor ----------

  const toMinutes = (t) => { const [h, m] = String(t).split(":").map(Number); return h * 60 + m; };
  const TIMES = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);

  function moodAt(rules, day, minute) {
    let found = null;
    for (const r of rules) {
      const a = toMinutes(r.from), b = toMinutes(r.to);
      const hit = a < b ? r.days[day] && minute >= a && minute < b
        : a > b ? (r.days[day] && minute >= a) || (r.days[(day + 6) % 7] && minute < b) : r.days[day];
      if (hit) found = r.mood;
    }
    return found;
  }

  function renderRoutine() {
    const rules = petOptions().routine || [];
    const now = new Date(), today = (now.getDay() + 6) % 7, slotNow = now.getHours() * 2 + (now.getMinutes() >= 30 ? 1 : 0);
    let html = `<span></span>${[0, 6, 12, 18, 24, 30, 36, 42].map((h) => `<span class="hours">${h % 12 === 0 ? `${String(h / 2).padStart(2, "0")}h` : ""}</span>`).join("")}`;
    DAY_NAMES.forEach((name, day) => {
      html += `<span>${name}</span>`;
      for (let slot = 0; slot < 48; slot++) {
        const mood = moodAt(rules, day, slot * 30);
        const label = PET_MOODS.find((m) => m[0] === mood);
        html += `<i class="cell${day === today && slot === slotNow ? " now" : ""}" style="${mood ? `background:${MOOD_COLORS[mood]}` : ""}" title="${tr(name)} ${TIMES[slot]}: ${tr(label ? label[2] : "Hora do dia")}"></i>`;
      }
    });
    $("#petWeek").innerHTML = html;
    const used = [...new Set(rules.map((r) => r.mood))];
    $("#petLegend").innerHTML = used.map((m) => { const l = PET_MOODS.find((x) => x[0] === m); return `<span><i style="background:${MOOD_COLORS[m]}"></i>${l ? l[2] : m}</span>`; }).join("")
      + `<span><i style="background:var(--raised)"></i>Hora do dia</span>`;
    const box = $("#petRules");
    if (box.contains(document.activeElement) && box.children.length === rules.length) {
      $$(".rule-card", box).forEach((card, i) => card.style.setProperty("--rule", MOOD_COLORS[rules[i].mood]));
      $$(".rule-card", box).forEach((card, i) => $$(".rule-days button", card).forEach((b, j) => b.classList.toggle("on", !!rules[i].days[j])));
      return;
    }
    box.innerHTML = rules.map((r, i) => `<div class="rule-card" style="--rule:${MOOD_COLORS[r.mood]}" data-i="${i}">
        <div class="rule-days">${dayLetters().map((d, j) => `<button type="button" class="${r.days[j] ? "on" : ""}" data-day="${j}" title="${DAY_NAMES[j]}">${d}</button>`).join("")}</div>
        <div class="rule-line">
          <select class="rule-from">${TIMES.map((t) => `<option ${t === r.from ? "selected" : ""}>${t}</option>`).join("")}</select>
          <span>até</span>
          <select class="rule-to">${[...TIMES.slice(1, 48), "00:00"].map((t) => `<option ${t === r.to ? "selected" : ""}>${t}</option>`).join("")}</select>
          <select class="rule-mood">${PET_MOODS.map(([v, e, n]) => `<option value="${v}" ${v === r.mood ? "selected" : ""}>${e} ${n}</option>`).join("")}</select>
          <button type="button" class="rule-del" title="Apagar momento"><svg class="icon"><use href="#i-trash"/></svg></button>
        </div>
      </div>`).join("");
    const update = (i, change) => {
      const next = (petOptions().routine || []).map((r, j) => (j === i ? { ...r, ...change } : r));
      setPet({ routine: next });
    };
    $$(".rule-card", box).forEach((card) => {
      const i = Number(card.dataset.i);
      $$(".rule-days button", card).forEach((b) => b.addEventListener("click", () => {
        const days = [...(petOptions().routine || [])[i].days];  // the live list: this card may outlive a render
        days[Number(b.dataset.day)] = days[Number(b.dataset.day)] ? 0 : 1;
        if (!days.some(Boolean)) { core().toast("info", "Deixe pelo menos um dia marcado, ou apague o momento"); return; }
        update(i, { days });
      }));
      $(".rule-from", card).addEventListener("change", (e) => update(i, { from: e.target.value }));
      $(".rule-to", card).addEventListener("change", (e) => update(i, { to: e.target.value }));
      $(".rule-mood", card).addEventListener("change", (e) => update(i, { mood: e.target.value }));
      $(".rule-del", card).addEventListener("click", () => setPet({ routine: (petOptions().routine || []).filter((_, j) => j !== i) }));
    });
    $("#petRuleAdd").hidden = rules.length >= 16;
  }

  let petSeq = 0;
  async function setPet(change) {
    const seq = ++petSeq;
    core().S.settings.pet = { ...petOptions(), ...change };
    syncPet();
    let saved = null;
    try { saved = await core().call("set_pet", change); } catch (_) { /* toast */ }
    if (seq !== petSeq) return;  // a newer edit went out meanwhile: its answer wins
    if (saved) core().S.settings.pet = saved;
    syncPet();
    loadPetPreview();
  }

  let petPreviewTimer = null;
  function loadPetPreview() {
    clearTimeout(petPreviewTimer);
    petPreviewTimer = setTimeout(async () => {
      try { M.petPreview = core().LED.decodePreview(await window.pywebview.api.live_preview("pet")); } catch (error) { console.warn(error); }
    }, 80);
  }

  function initPet() {
    charGrid($("#petChars"), () => petOptions().character, (v) => setPet({ character: v }), true);
    chips($("#petLook"), PET_LOOKS, () => petOptions().look, (v) => setPet({ look: v }));
    chips($("#petSource"), PET_SOURCES, () => petOptions().source, (v) => setPet({ source: v }));
    $("#petRuleAdd").addEventListener("click", () => setPet({ routine: [...(petOptions().routine || []), { days: [1, 1, 1, 1, 1, 1, 1], from: "12:00", to: "13:00", mood: "happy" }] }));
    $("#petDress").addEventListener("click", () => setPet({ dress: !petOptions().dress }));
    $("#petSurprises").addEventListener("click", () => setPet({ surprises: !petOptions().surprises }));
    $("#petBirthday").addEventListener("change", (e) => {
      const value = e.target.value.trim();
      const m = value.match(/^(\d{1,2})\/(\d{1,2})$/);
      const real = m && new Date(2024, Number(m[2]) - 1, Number(m[1])).getDate() === Number(m[1]) && Number(m[2]) >= 1 && Number(m[2]) <= 12;
      if (value && !real) { core().toast("info", "Use dia/mês, como 25/04"); return; }
      setPet({ birthday: value });
    });
    core().call("pet_options").then((o) => { core().S.settings.pet = o; syncPet(); }).catch(() => {});
    chips($("#petPeriod"), PET_PERIODS, () => petOptions().period, (v) => setPet({ period: v }));
    chips($("#petWeather"), PET_WEATHERS, () => petOptions().weather, (v) => setPet({ weather: v }));
    chips($("#petBackground"), PET_BACKGROUNDS, () => petOptions().background, (v) => setPet({ background: v }));
    const moods = $("#petMood");
    moods.innerHTML = PET_MOODS.map(([v, emoji, name]) => `<button type="button" data-v="${v}"><i>${emoji}</i><span>${name}</span></button>`).join("");
    $$("button", moods).forEach((b) => b.addEventListener("click", () => setPet({ mood: b.dataset.v })));
    $("#petGame").addEventListener("click", () => setPet({ game: !petOptions().game }));
    $("#petGenerate").addEventListener("click", async () => {
      const button = $("#petGenerate");
      button.disabled = true;
      try {
        const made = await core().call("generate_pet");
        core().S.settings.pets = [made.id, ...(core().S.settings.pets || [])].slice(0, 16);
        await refreshCharGrids();
        await setPet({ character: made.id });
        $(`#petChars [data-v="${made.id}"]`)?.classList.add("fresh");
        core().toast("ok", made.species ? `Nasceu ${made.name}! (${made.species})` : `Nasceu ${made.name}!`);
      } catch (_) { /* toast */ } finally { button.disabled = false; }
    });
    $("#petAdd").addEventListener("click", () => core().addLive("pet"));
    $("#petShow").addEventListener("click", () => activate("Bichinho", () => core().call("show_live", "pet")));
    syncPet();
  }

  function syncPet() {
    const o = petOptions();
    ["#petChars", "#petLook", "#petSource", "#petPeriod", "#petWeather", "#petBackground"].forEach((id) => $(id)?._sync?.());
    $$("#petMood button").forEach((b) => b.classList.toggle("active", b.dataset.v === o.mood));
    $("#petPeriodField").hidden = o.source !== "time";
    $("#petWeatherField").hidden = o.source !== "weather";
    $("#petMoodField").hidden = o.source !== "mood";
    $("#petRoutineField").hidden = o.source !== "routine";
    if (o.source === "routine") renderRoutine();
    $("#petDress").classList.toggle("on", o.dress !== false);
    $("#petSurprises").classList.toggle("on", !!o.surprises);
    $("#petBirthdayRow").hidden = !o.surprises;
    if (document.activeElement !== $("#petBirthday")) $("#petBirthday").value = o.birthday || "";
    $("#petSourceHint").textContent = PET_SOURCE_HINTS[o.source] || "";
    $("#petGame").classList.toggle("on", o.game !== false);
  }

  function enterPet() {
    syncPet();
    loadPetPreview();
    clearInterval(M.petTimer);
    M.petTimer = setInterval(loadPetPreview, 60000);  // the hour and the weather move on
  }

  // ---------- gamer ----------

  const GAMER_THEMES = [["arcade", "Arcade neon"], ["rpg", "RPG"], ["retro", "Retrô verde"], ["cyber", "Cyber"], ["purple", "Raposa roxa"], ["ghost", "Fantasma roxo"], ["deck", "Steam Deck"], ["ps5", "PS5"], ["laptop", "Notebook"], ["desktop", "Desktop RGB"]];
  const GAMER_ROWS = [["cpu", "CPU"], ["gpu", "GPU"], ["ram", "RAM"], ["vram", "VRAM"], ["gputemp", "Temp. GPU"], ["cputemp", "Temp. CPU"], ["bat", "Bateria"]];
  const GAMER_DEVICES = [["auto", "Automático"], ["deck", "Steam Deck"], ["ps5", "PS5"], ["laptop", "Notebook"], ["desktop", "Desktop"], ["phone", "Celular"]];
  const DEVICE_NAMES = Object.fromEntries(GAMER_DEVICES);
  const GAMER_EVERY = [2, 3, 5, 10];
  const GAMER_LIMITS = { sweatBelow: [0, 25, 30, 35, 40, 50, 60, 90], fireAbove: [0, 70, 75, 80, 85, 90, 95], partyAbove: [0, 50, 60, 75, 90, 100, 120, 144] };
  const limitNow = (name) => gamerOptions()[name] ?? (M.gamerLimits || { sweatBelow: 60, fireAbove: 80, partyAbove: 100 })[name];  // not picked: what is usual on the machine
  const limitBox = (name) => $(`#gamer${name[0].toUpperCase()}${name.slice(1)}`);
  const escHtml = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function gamerOptions() {
    return { theme: "arcade", rows: ["cpu", "gpu", "gputemp"], auto: true, every: 3, games: [], mascot: false, pet: false, gamerSeconds: 20, petSeconds: 10, device: "auto", badge: false, intro: true, scene: false, extras: [], alert: true, skip: true, sweatBelow: null, fireAbove: null, partyAbove: null, ...(core().S.settings.gamer || {}) };
  }

  async function saveGamer(next) {
    try { core().S.settings.gamer = await core().call("set_gamer", next); } catch (_) { /* toast */ }
    syncGamer();
    refreshGamer();
  }

  function initGamer() {
    $("#gamerThemes").innerHTML = GAMER_THEMES.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $("#gamerRows").innerHTML = GAMER_ROWS.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $("#gamerEvery").innerHTML = GAMER_EVERY.map((s) => `<button type="button" data-v="${s}">${s} s</button>`).join("");
    $$("#gamerThemes button").forEach((b) => b.addEventListener("click", () => saveGamer({ ...gamerOptions(), theme: b.dataset.v })));
    $("#gamerExtras").innerHTML = GAMER_EXTRAS.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $$("#gamerExtras button").forEach((b) => b.addEventListener("click", () => {
      const o = gamerOptions();
      const v = b.dataset.v;
      const picked = o.extras.includes(v) ? o.extras.filter((k) => k !== v) : [...o.extras, v];
      const extras = GAMER_EXTRAS.map(([k]) => k).filter((k) => picked.includes(k));  // the rotation goes in the page's order
      saveGamer({ ...o, extras });
    }));
    $("#gamerAlert").addEventListener("click", () => saveGamer({ ...gamerOptions(), alert: !gamerOptions().alert }));
    // the same choice on this page and in the settings
    for (const id of ["#gamerDevice", "#machinePick"]) chips($(id), GAMER_DEVICES, () => gamerOptions().device, (v) => saveGamer({ device: v }));
    for (const name of ["intro", "badge"]) {
      $(`#gamer${name[0].toUpperCase()}${name.slice(1)}`).addEventListener("click", () => saveGamer({ ...gamerOptions(), [name]: !gamerOptions()[name] }));
    }
    $("#gamerIntroTest").addEventListener("click", () => activate("Abertura do jogo", () => core().call("play_intro")));
    $("#gamerSceneShow").addEventListener("click", () => activate("Raposa no aparelho", () => core().call("show_live", "scene")));
    chips($("#gamerSeconds"), [10, 20, 30, 60].map((s) => [String(s), `${s} s`]), () => String(gamerOptions().gamerSeconds), (v) => saveGamer({ ...gamerOptions(), gamerSeconds: Number(v) }));
    chips($("#gamerPetSeconds"), [5, 10, 15, 20, 30].map((s) => [String(s), `${s} s`]), () => String(gamerOptions().petSeconds), (v) => saveGamer({ ...gamerOptions(), petSeconds: Number(v) }));
    for (const [name, values] of Object.entries(GAMER_LIMITS)) {
      chips(limitBox(name), values.map((n) => [String(n), n ? String(n) : "Nunca"]), () => String(limitNow(name)), (v) => saveGamer({ ...gamerOptions(), [name]: Number(v) }));
    }
    $("#gamerMascotPick").addEventListener("click", async () => {
      try {
        const next = await core().call("pick_mascot");
        if (next) { core().S.settings.gamer = next; syncGamer(); refreshGamer(); }
      } catch (_) { /* toast */ }
    });
    $("#gamerMascotOff").addEventListener("click", () => saveGamer({ ...gamerOptions(), mascot: false }));
    $$("#gamerEvery button").forEach((b) => b.addEventListener("click", () => saveGamer({ ...gamerOptions(), every: Number(b.dataset.v) })));
    $$("#gamerRows button").forEach((b) => b.addEventListener("click", () => {
      const o = gamerOptions();
      const v = b.dataset.v;
      let rows = [...o.rows];
      if (rows.includes(v)) {
        if (rows.length === 1) { core().toast("info", "Deixe pelo menos um medidor"); return; }
        rows = rows.filter((r) => r !== v);
      } else {
        if (rows.length >= 3) { core().toast("info", "Cabem 3 medidores. Tire um antes de pôr outro."); return; }
        rows.push(v);
      }
      saveGamer({ ...o, rows });
    }));
    $("#gamerAuto").addEventListener("click", () => saveGamer({ ...gamerOptions(), auto: !gamerOptions().auto }));
    $("#gamerSkip").addEventListener("click", () => saveGamer({ ...gamerOptions(), skip: !gamerOptions().skip }));
    $("#gamerAdd").addEventListener("click", () => core().addLive("gamer"));
    const games = $("#gamerGames");
    const saveGames = () => {
      const list = games.value.split(",").map((g) => g.trim()).filter(Boolean);
      if (list.join(",") !== gamerOptions().games.join(",")) saveGamer({ ...gamerOptions(), games: list });
    };
    games.addEventListener("change", saveGames);
    games.addEventListener("keydown", (e) => { if (e.key === "Enter") { saveGames(); games.blur(); } });
    $("#gamerShow").addEventListener("click", () => activate("Raposa gamer", () => core().call("show_live", "gamer")));
    syncGamer();
  }

  function syncGamer() {
    const o = gamerOptions();
    $$("#gamerThemes button").forEach((b) => b.classList.toggle("active", b.dataset.v === o.theme));
    $$("#gamerEvery button").forEach((b) => b.classList.toggle("active", Number(b.dataset.v) === o.every));
    $$("#gamerRows button").forEach((b) => b.classList.toggle("active", o.rows.includes(b.dataset.v)));
    $("#gamerRowsOut").textContent = `${o.rows.length}/3`;
    $("#gamerAuto").classList.toggle("on", !!o.auto);
    $("#gamerSkip").classList.toggle("on", !!o.skip);
    $$("#gamerExtras button").forEach((b) => {
      const at = o.extras.indexOf(b.dataset.v);
      b.classList.toggle("active", at >= 0);
      b.dataset.order = at >= 0 ? String(at + 1) : "";
    });
    $("#gamerAlert").classList.toggle("on", !!o.alert);
    $("#gamerIntro").classList.toggle("on", !!o.intro);
    $("#gamerBadge").classList.toggle("on", !!o.badge);
    $("#gamerDevice")._sync?.();
    $("#machinePick")._sync?.();
    $("#gamerPetTimes").hidden = !o.extras.length;
    $("#gamerSeconds")._sync?.();
    $("#gamerPetSeconds")._sync?.();
    for (const name of Object.keys(GAMER_LIMITS)) limitBox(name)._sync?.();
    if (document.activeElement !== $("#gamerGames")) $("#gamerGames").value = o.games.join(", ");
  }

  function renderGamerStatus(info) {
    const o = info.options || gamerOptions();
    if (info.detected) $("#gamerDeviceHint").textContent = `Este aparelho parece ser: ${DEVICE_NAMES[info.detected] || info.detected}`;
    const box = $("#gameStatus");
    box.classList.toggle("on", !!info.game);
    if (info.game) box.innerHTML = `<i class="dot"></i><span>Jogando agora</span><b data-i18n-skip>${escHtml(info.game)}</b>`;
    else box.innerHTML = `<i class="dot"></i><span>${o.auto ? "Esperando um jogo abrir" : "Modo Game desligado"}</span>`;
    const src = (info.snap && info.snap.sources) || {};
    const row = (ok, text) => `<div class="source-row${ok ? " ok" : ""}"><i class="dot"></i><span>${text}</span></div>`;
    if (src.platform === "linux") {
      $("#gamerSources").innerHTML = [
        row(src.gamescope, src.gamescope ? "FPS: medido pelo Modo Jogo do Steam" : "FPS: só no Modo Jogo do Steam"),
        src.nvidia ? row(true, "GPU: placa NVIDIA encontrada")
          : src.amd ? row(true, "GPU: placa AMD encontrada") : row(false, "GPU: placa NVIDIA ou AMD não encontrada"),
        row(src.sensors, src.sensors ? "Temperatura da CPU: sensor do sistema" : "Temperatura da CPU: sensor não encontrado"),
      ].join("");
      return;
    }
    $("#gamerSources").innerHTML = [
      src.rtss ? row(true, "FPS: RivaTuner aberto")
        : src.presentmon ? row(true, "FPS: PresentMon medindo o jogo")
        : src.presentmonBundled ? row(true, "FPS: o PresentMon mede quando um jogo estiver aberto")
        : row(false, "FPS: abra o RivaTuner Statistics Server, que vem com o MSI Afterburner"),
      row(src.nvidia, src.nvidia ? "GPU: placa NVIDIA encontrada" : "GPU: por enquanto só placas NVIDIA"),
      src.afterburner && info.snap.cpuTemp != null ? row(true, "Temperatura da CPU: MSI Afterburner aberto")
        : src.thermalZone ? row(true, "Temperatura da CPU: sensor do Windows")
        : row(false, "Temperatura da CPU: o Windows não informa neste aparelho. Abra o MSI Afterburner"),
    ].join("");
  }

  /** The settings opened: what is picked now, and what this machine looks like. */
  async function showMachine() {
    syncGamer();
    try {
      const info = await window.pywebview.api.gamer_info();
      if (info.options) core().S.settings.gamer = info.options;
      $("#machinePick")._sync?.();
      if (info.detected) $("#machineHint").textContent = `A raposa e o bichinho jogam no aparelho escolhido. No automático: ${DEVICE_NAMES[info.detected] || info.detected}`;
    } catch (error) { console.warn(error); }
  }

  async function refreshGamer() {
    if (M.page !== "gamer" || M.gamerBusy) return;
    M.gamerBusy = true;
    try {
      const info = await window.pywebview.api.gamer_info();
      if (info.options && JSON.stringify(info.options) !== JSON.stringify(core().S.settings.gamer)) {
        core().S.settings.gamer = info.options;  // changed elsewhere (the Decky panel, a phone): show it
        syncGamer();
      }
      if (info.limits) {
        M.gamerLimits = info.limits;
        for (const name of Object.keys(GAMER_LIMITS)) limitBox(name)._sync?.();
      }
      M.gamerPreview = core().LED.decodePreview(info.preview);
      renderGamerStatus(info);
      const img = $("#gamerMascotImg");
      const on = !!(info.mascot && info.options && info.options.mascot);
      if (info.mascot && img.getAttribute("src") !== info.mascot) img.src = info.mascot;
      img.hidden = !on;
      $("#gamerMascotOff").hidden = !on;
      $("#gamerMascotPick").textContent = on ? "Trocar imagem" : "Usar uma imagem minha";
    } catch (error) { console.warn(error); } finally { M.gamerBusy = false; }
  }

  // ---------- monitor: the machine's meters without a game ----------

  const MONITOR_THEMES = GAMER_THEMES.filter(([v]) => v !== "purple" && v !== "ghost");
  const GAMER_EXTRAS = [["monitor", "Monitor"], ["clock", "Relógio"], ["weather", "Clima"], ["pet", "Bichinho"], ["scene", "Raposa no aparelho"]];

  function monitorOptions() {
    return { theme: "arcade", rows: ["cpu", "cputemp", "gputemp"], every: 3, ...(core().S.settings.monitor || {}) };
  }

  async function saveMonitor(next) {
    try { core().S.settings.monitor = await core().call("set_monitor", next); } catch (_) { /* toast */ }
    syncMonitor();
    refreshMonitor();
  }

  function initMonitor() {
    $("#monitorThemes").innerHTML = MONITOR_THEMES.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $("#monitorRows").innerHTML = GAMER_ROWS.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $("#monitorEvery").innerHTML = GAMER_EVERY.map((s) => `<button type="button" data-v="${s}">${s} s</button>`).join("");
    $$("#monitorThemes button").forEach((b) => b.addEventListener("click", () => saveMonitor({ ...monitorOptions(), theme: b.dataset.v })));
    $$("#monitorEvery button").forEach((b) => b.addEventListener("click", () => saveMonitor({ ...monitorOptions(), every: Number(b.dataset.v) })));
    $$("#monitorRows button").forEach((b) => b.addEventListener("click", () => {
      const o = monitorOptions();
      const v = b.dataset.v;
      let rows = [...o.rows];
      if (rows.includes(v)) {
        if (rows.length === 1) { core().toast("info", "Deixe pelo menos um medidor"); return; }
        rows = rows.filter((r) => r !== v);
      } else {
        if (rows.length >= 3) { core().toast("info", "Cabem 3 medidores. Tire um antes de pôr outro."); return; }
        rows.push(v);
      }
      saveMonitor({ ...o, rows });
    }));
    $("#monitorShow").addEventListener("click", () => activate("Monitor", () => core().call("show_live", "monitor")));
    $("#monitorAdd").addEventListener("click", () => core().addLive("monitor"));
    syncMonitor();
  }

  function syncMonitor() {
    const o = monitorOptions();
    $$("#monitorThemes button").forEach((b) => b.classList.toggle("active", b.dataset.v === o.theme));
    $$("#monitorEvery button").forEach((b) => b.classList.toggle("active", Number(b.dataset.v) === o.every));
    $$("#monitorRows button").forEach((b) => {
      const at = o.rows.indexOf(b.dataset.v);
      b.classList.toggle("active", at >= 0);
      b.title = at === 0 ? "Também vira o gráfico" : "";
    });
    $("#monitorRowsOut").textContent = `${o.rows.length}/3`;
  }

  function renderMonitorSources(snap) {
    const src = (snap && snap.sources) || {};
    const row = (ok, text) => `<div class="source-row${ok ? " ok" : ""}"><i class="dot"></i><span>${text}</span></div>`;
    const gpu = src.nvidia ? row(true, "GPU: placa NVIDIA encontrada")
      : src.amd ? row(true, "GPU: placa AMD encontrada") : row(false, "GPU: placa NVIDIA ou AMD não encontrada");
    let cpu;
    if (src.platform === "linux") cpu = row(src.sensors, src.sensors ? "Temperatura da CPU: sensor do sistema" : "Temperatura da CPU: sensor não encontrado");
    else if (src.afterburner && snap.cpuTemp != null) cpu = row(true, "Temperatura da CPU: MSI Afterburner aberto");
    else if (src.thermalZone) cpu = row(true, "Temperatura da CPU: sensor do Windows");
    else cpu = row(false, "Temperatura da CPU: o Windows não informa neste aparelho. Abra o MSI Afterburner");
    $("#monitorSources").innerHTML = [gpu, cpu].join("");
  }

  async function refreshMonitor() {
    if (M.page !== "monitor" || M.monitorBusy) return;
    M.monitorBusy = true;
    try {
      const info = await window.pywebview.api.monitor_info();
      if (info.options && JSON.stringify(info.options) !== JSON.stringify(core().S.settings.monitor)) {
        core().S.settings.monitor = info.options;  // changed elsewhere (the Decky panel, a phone): show it
        syncMonitor();
      }
      M.monitorPreview = core().LED.decodePreview(info.preview);
      renderMonitorSources(info.snap);
    } catch (error) { console.warn(error); } finally { M.monitorBusy = false; }
  }

  function enterMonitor() {
    syncMonitor();
    refreshMonitor();
    clearInterval(M.monitorTimer);
    M.monitorTimer = setInterval(refreshMonitor, 2000);
  }

  // ---------- Spotify: what plays now ----------

  const SPOTIFY_SCENES = [["duo", "Dupla"], ["cover", "Capa"], ["vinyl", "Vinil"]];

  function spotifyOptions() {
    return { scene: "duo", react: true, skip: false, ...(core().S.settings.spotify || {}) };
  }

  async function saveSpotify(next) {
    try { core().S.settings.spotify = await core().call("set_spotify", next); } catch (_) { /* toast */ }
    syncSpotify();
    refreshSpotify();
  }

  function initSpotify() {
    $("#spotifyScenes").innerHTML = SPOTIFY_SCENES.map(([v, name]) => `<button type="button" data-v="${v}">${name}</button>`).join("");
    $$("#spotifyScenes button").forEach((b) => b.addEventListener("click", () => saveSpotify({ ...spotifyOptions(), scene: b.dataset.v })));
    $("#spotifyReactToggle").addEventListener("click", () => saveSpotify({ ...spotifyOptions(), react: !spotifyOptions().react }));
    $("#spotifySkip").addEventListener("click", () => saveSpotify({ ...spotifyOptions(), skip: !spotifyOptions().skip }));
    $("#spotifyShow").addEventListener("click", () => activate("Spotify", () => core().call("show_live", "spotify")));
    $("#spotifyAdd").addEventListener("click", () => core().addLive("spotify"));
    syncSpotify();
  }

  function syncSpotify() {
    const o = spotifyOptions();
    $$("#spotifyScenes button").forEach((b) => b.classList.toggle("active", b.dataset.v === o.scene));
    $("#spotifyReactToggle").classList.toggle("on", o.react);
    $("#spotifySkip").classList.toggle("on", !!o.skip);
  }

  function renderSpotifyNow(info) {
    const el = $("#spotifyNow");
    const song = info.song;
    if (!info.supported) { el.textContent = "Só funciona no Windows e no Linux"; return; }
    if (!song) { el.textContent = "Nada tocando no Spotify agora"; return; }
    const parts = [song.title, song.artist, song.album].filter(Boolean).map(spotifyEsc);
    el.innerHTML = `<span data-i18n-skip>${song.playing ? "\u25B6" : "\u275A\u275A"} ${parts.join(" \u00B7 ")}</span>`;
  }

  function spotifyEsc(text) {
    return String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  async function refreshSpotify() {
    if (M.page !== "spotify" || M.spotifyBusy) return;
    M.spotifyBusy = true;
    try {
      const info = await window.pywebview.api.spotify_info();
      if (info.options && JSON.stringify(info.options) !== JSON.stringify(core().S.settings.spotify)) {
        core().S.settings.spotify = info.options;
        syncSpotify();
      }
      M.spotifyPreview = core().LED.decodePreview(info.preview);
      renderSpotifyNow(info);
    } catch (error) { console.warn(error); } finally { M.spotifyBusy = false; }
  }

  function enterSpotify() {
    syncSpotify();
    refreshSpotify();
    clearInterval(M.spotifyTimer);
    M.spotifyTimer = setInterval(refreshSpotify, 3000);
  }

  // ---------- sound: animals dancing to the music ----------

  const SOUND_SOURCES = [["system", "Som do aparelho"], ["mic", "Microfone"]];
  const SOUND_SCENES = [["solo", "Solo"], ["band", "Dupla"], ["dj", "DJ"]];
  const SOUND_THEMES = [["rgb", "RGB"], ["neon", "Neon"], ["fire", "Fogo"], ["ice", "Gelo"]];
  const SOUND_IDLE = "Toque uma música: a prévia dança com o que está tocando agora.";
  const soundOptions = () => ({ source: "system", mode: "rhythm", scene: "solo", character: "fox", friend: "wolf", theme: "rgb", sensitivity: 60, skip: false, ...(core().S.settings.sound || {}) });

  let soundSeq = 0;
  async function setSound(change) {
    const seq = ++soundSeq;
    core().S.settings.sound = { ...soundOptions(), ...change };
    syncSound();
    let saved = null;
    try { saved = await core().call("set_sound", change); } catch (_) { /* toast */ }
    if (seq !== soundSeq) return;
    if (saved) core().S.settings.sound = saved;
    M.soundPreviewAt = 0;
    syncSound();
  }

  function initSound() {
    chips($("#soundSource"), SOUND_SOURCES, () => soundOptions().source, (v) => setSound({ source: v }));
    chips($("#soundScene"), SOUND_SCENES, () => soundOptions().scene, (v) => setSound({ scene: v }));
    chips($("#soundTheme"), SOUND_THEMES, () => soundOptions().theme, (v) => setSound({ theme: v }));
    charGrid($("#soundChars"), () => soundOptions().character, (v) => setSound({ character: v }));
    charGrid($("#soundFriend"), () => soundOptions().friend, (v) => setSound({ friend: v }));
    const sens = $("#soundSens");
    sens.addEventListener("input", () => { $("#soundSensOut").textContent = sens.value + "%"; });
    sens.addEventListener("change", () => setSound({ sensitivity: Number(sens.value) }));
    $("#soundSkip").addEventListener("click", () => setSound({ skip: !soundOptions().skip }));
    $("#soundAdd").addEventListener("click", () => core().addLive("sound"));
    $("#soundShow").addEventListener("click", () => activate("Som", () => core().call("show_live", "sound")));
    core().call("sound_options").then((o) => { core().S.settings.sound = o; syncSound(); }).catch(() => {});
    syncSound();
  }

  function syncSound() {
    const o = soundOptions();
    ["#soundSource", "#soundScene", "#soundTheme", "#soundChars", "#soundFriend"].forEach((id) => $(id)?._sync?.());
    $("#soundSkip").classList.toggle("on", !!o.skip);
    $("#soundFriendField").hidden = o.scene !== "band";
    const sens = $("#soundSens");
    if (document.activeElement !== sens) sens.value = o.sensitivity;
    $("#soundSensOut").textContent = sens.value + "%";
  }

  async function refreshSound() {
    if (M.page !== "sound" || M.soundBusy) return;
    M.soundBusy = true;
    try {
      const o = soundOptions();
      const now = Date.now();
      const due = now - (M.soundPreviewAt || 0) > 2000;
      const info = await window.pywebview.api.sound_info(due);
      if (due && info.preview) { M.soundPreview = core().LED.decodePreview(info.preview); M.soundPreviewAt = now; }
      const s = info.snap || {};
      $$("#soundBars i").forEach((bar, i) => { bar.style.height = Math.max(4, Math.round(((s.bands || [])[i] || 0) * 100)) + "%"; });
      let hint = SOUND_IDLE;
      if (s.error) hint = "Não consegui ouvir: " + s.error;
      else if (s.quiet) hint = o.source === "mic" ? "Silêncio no microfone: o bichinho cochila até ouvir algo." : "Nada tocando: o bichinho cochila até a música voltar.";
      $("#soundHint").textContent = hint;
      $("#soundBpm").textContent = s.quiet || !s.bpm ? "--" : Math.round(s.bpm) + " BPM";
    } catch (error) { console.warn(error); } finally { M.soundBusy = false; }
  }

  function enterSound() {
    syncSound();
    M.soundPreviewAt = 0;
    refreshSound();
    clearInterval(M.soundTimer);
    M.soundTimer = setInterval(refreshSound, 250);
  }

  function enterGamer() {
    syncGamer();
    refreshGamer();
    clearInterval(M.gamerTimer);
    M.gamerTimer = setInterval(refreshGamer, 2000);
  }

  // ---------- drawing: frames, a timeline and onion skin ----------

  const FRAME_TIMES = [40, 60, 80, 100, 150, 200, 300, 500, 1000, 2000];
  const MAX_DRAW_FRAMES = 64;

  const newFrame = (d, ms) => ({ pixels: new Uint8ClampedArray(d.w * d.h * 3), ms: ms || 120 });

  function selectFrame(i) {
    const d = M.draw;
    d.cur = Math.max(0, Math.min(d.frames.length - 1, i));
    d.pixels = d.frames[d.cur].pixels;
    drawEditor();
    renderTimeline();
  }

  function initDraw() {
    const d = M.draw;
    const [w, h] = panel();
    d.w = w; d.h = h;
    d.frames = [newFrame(d)];
    d.cur = 0;
    d.onion = true;
    d.playing = false;
    d.pingpong = false;
    d.clip = null;
    loadDrawing();
    d.pixels = d.frames[d.cur].pixels;
    const canvas = $("#drawCanvas");
    let painting = false;
    let last = [0, 0];
    const cellAt = (e) => {
      const r = canvas.getBoundingClientRect();
      return [Math.floor(((e.clientX - r.left) / r.width) * d.w), Math.floor(((e.clientY - r.top) / r.height) * d.h)];
    };
    canvas.addEventListener("pointerdown", (e) => {
      if (d.playing) stopPlaying();
      canvas.setPointerCapture(e.pointerId);
      const [x, y] = cellAt(e);
      if (d.tool === "pick") {
        const j = (y * d.w + x) * 3;
        d.color = rgbToHex(d.pixels[j], d.pixels[j + 1], d.pixels[j + 2]);
        d.tool = "pen";
        syncDraw();
        return;
      }
      pushUndo();
      if (d.tool === "fill") { flood(x, y, d.color); }
      else { painting = true; last = [x, y]; paint(x, y); }
      drawEditor();
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!painting) return;
      const [x, y] = cellAt(e);
      // fill the cells between two pointer events, so a fast stroke stays a line
      const steps = Math.max(Math.abs(x - last[0]), Math.abs(y - last[1]));
      for (let i = 1; i <= steps; i++) paint(Math.round(last[0] + ((x - last[0]) * i) / steps), Math.round(last[1] + ((y - last[1]) * i) / steps));
      last = [x, y];
      drawEditor();
    });
    const stop = () => { if (painting) { painting = false; persist(); renderTimeline(); } };
    canvas.addEventListener("pointerup", stop);
    canvas.addEventListener("pointercancel", stop);
    $$("#drawTools [data-tool]").forEach((b) => b.addEventListener("click", () => { d.tool = b.dataset.tool; syncDraw(); }));
    $("#drawMirror").addEventListener("click", () => { d.mirror = !d.mirror; syncDraw(); });
    $("#drawGrid").addEventListener("click", () => { d.grid = !d.grid; syncDraw(); drawEditor(); });
    $("#drawUndo").addEventListener("click", undo);
    $("#drawClear").addEventListener("click", async () => {
      const ok = await core().confirmDialog("Limpar este quadro?", "Os outros quadros ficam. Dá para desfazer com Ctrl+Z.", "Limpar");
      if (!ok) return;
      pushUndo();
      d.pixels.fill(0);
      drawEditor();
      persist();
      renderTimeline();
    });
    swatches($('[data-swatches="draw"]'), () => d.color, (c) => { d.color = c; if (d.tool === "erase" || d.tool === "pick") d.tool = "pen"; syncDraw(); });

    // timeline
    $("#frameAdd").addEventListener("click", () => addFrame(false));
    $("#frameCopy").addEventListener("click", () => addFrame(true));
    $("#frameDelete").addEventListener("click", deleteFrame);
    $("#frameLeft").addEventListener("click", () => moveFrame(-1));
    $("#frameRight").addEventListener("click", () => moveFrame(1));
    $("#framePlay").addEventListener("click", () => (d.playing ? stopPlaying() : startPlaying()));
    $("#frameOnion").addEventListener("click", () => { d.onion = !d.onion; syncDraw(); drawEditor(); });
    $("#framePingpong").addEventListener("click", () => { d.pingpong = !d.pingpong; syncDraw(); persist(); });
    $("#frameTime").innerHTML = FRAME_TIMES.map((ms) => `<option value="${ms}">${ms < 1000 ? `${ms} ms` : `${ms / 1000} s`}</option>`).join("");
    $("#frameTime").addEventListener("change", () => { d.frames[d.cur].ms = Number($("#frameTime").value); persist(); renderTimeline(); });
    $("#frameTimeAll").addEventListener("click", () => {
      const ms = d.frames[d.cur].ms;
      d.frames.forEach((f) => { f.ms = ms; });
      persist();
      renderTimeline();
      core().toast("ok", "Mesmo tempo em todos os quadros");
    });

    $("#drawShow").addEventListener("click", () => {
      const out = exportFrames();
      if (out.frames.length === 1) activate("Desenho", () => core().call("show_drawing", out.frames[0], d.w, d.h));
      else activate("Animação", () => core().call("show_animation", out.frames, out.durations, d.w, d.h));
    });
    $("#drawSave").addEventListener("click", async () => {
      const stamp = window.KPI18n ? KPI18n.stamp(new Date(), hour24()) : new Date().toLocaleString("pt-BR");
      const out = exportFrames();
      try {
        const item = out.frames.length === 1
          ? await core().call("save_drawing", `${tr("Desenho")} ${stamp}`, out.frames[0], d.w, d.h)
          : await core().call("save_animation", `${tr("Animação")} ${stamp}`, out.frames, out.durations, d.w, d.h);
        core().addItem(item);
        core().toast("ok", `${item.name} salvo na biblioteca`);
      } catch (_) { /* toast shown */ }
    });
    document.addEventListener("keydown", (e) => {
      if (M.page !== "draw" || e.target.closest("input, textarea, select")) return;
      const key = e.key.toLowerCase();
      if (e.ctrlKey && key === "z") { e.preventDefault(); undo(); return; }
      if (e.ctrlKey && key === "c") { e.preventDefault(); d.clip = d.pixels.slice(); core().toast("info", "Quadro copiado. Ctrl+V cola em outro quadro"); return; }
      if (e.ctrlKey && key === "v") {
        e.preventDefault();
        if (!d.clip || d.clip.length !== d.pixels.length) return;
        pushUndo();
        d.pixels.set(d.clip);
        drawEditor(); persist(); renderTimeline();
        return;
      }
      if (e.ctrlKey && key === "d") { e.preventDefault(); addFrame(true); return; }
      if (e.shiftKey && e.key.startsWith("Arrow")) {  // nudge the whole frame one pixel
        e.preventDefault();
        const [dx, dy] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
        pushUndo();
        shiftFrame(dx, dy);
        return;
      }
      if (e.key === "ArrowLeft" || e.key === ",") { e.preventDefault(); selectFrame(d.cur - 1); return; }
      if (e.key === "ArrowRight" || e.key === ".") { e.preventDefault(); selectFrame(d.cur + 1); return; }
      if (e.key === " ") { e.preventDefault(); d.playing ? stopPlaying() : startPlaying(); return; }
      const keys = { b: "pen", e: "erase", g: "fill", i: "pick" };
      if (keys[key] && !e.ctrlKey) { d.tool = keys[key]; syncDraw(); }
      if (key === "o" && !e.ctrlKey) { d.onion = !d.onion; syncDraw(); drawEditor(); }
    });
    new ResizeObserver(drawEditor).observe(canvas);
    syncDraw();
    renderTimeline();
  }

  const b64 = (arr) => { let s = ""; for (let i = 0; i < arr.length; i++) s += String.fromCharCode(arr[i]); return btoa(s); };
  const unb64 = (text) => Uint8ClampedArray.from(atob(text), (ch) => ch.charCodeAt(0));

  /** The frames as they go to the display: ping-pong adds the way back, without repeating the two ends. */
  function exportFrames() {
    const d = M.draw;
    let list = d.frames;
    if (d.pingpong && list.length > 2) list = list.concat(list.slice(1, -1).reverse());
    return { frames: list.map((f) => b64(f.pixels)), durations: list.map((f) => f.ms) };
  }

  function loadDrawing() {
    const d = M.draw;
    try {
      const saved = JSON.parse(localStorage.getItem("kp-animation") || "null");
      if (saved && saved.w === d.w && saved.h === d.h && saved.frames?.length) {
        d.frames = saved.frames.map((f) => ({ pixels: unb64(f.data), ms: f.ms || 120 }));
        d.cur = Math.min(saved.cur || 0, d.frames.length - 1);
        d.pingpong = !!saved.pingpong;
        return;
      }
      const old = JSON.parse(localStorage.getItem("kp-drawing") || "null");  // the single drawing of older versions
      if (old && old.w === d.w && old.h === d.h) d.frames[0].pixels.set(unb64(old.data));
    } catch (_) { /* fresh canvas */ }
  }

  function persist() {
    const d = M.draw;
    try {
      localStorage.setItem("kp-animation", JSON.stringify({
        w: d.w, h: d.h, cur: d.cur, pingpong: d.pingpong,
        frames: d.frames.map((f) => ({ data: b64(f.pixels), ms: f.ms })),
      }));
    } catch (_) { /* full */ }
  }

  // undo keeps whole snapshots, so adding, deleting and moving frames undo too
  function pushUndo() {
    const d = M.draw;
    d.undo.push({ cur: d.cur, frames: d.frames.map((f) => ({ pixels: f.pixels.slice(), ms: f.ms })) });
    if (d.undo.length > 40) d.undo.shift();
  }

  function undo() {
    const d = M.draw;
    const prev = d.undo.pop();
    if (!prev) return;
    d.frames = prev.frames;
    selectFrame(prev.cur);
    persist();
  }

  function addFrame(copy) {
    const d = M.draw;
    if (d.frames.length >= MAX_DRAW_FRAMES) { core().toast("info", `No máximo ${MAX_DRAW_FRAMES} quadros`); return; }
    pushUndo();
    const base = d.frames[d.cur];
    const frame = newFrame(d, base.ms);
    if (copy) frame.pixels.set(base.pixels);
    d.frames.splice(d.cur + 1, 0, frame);
    selectFrame(d.cur + 1);
    persist();
    requestAnimationFrame(() => $("#frameStrip .frame.active")?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  }

  async function deleteFrame() {
    const d = M.draw;
    if (d.frames.length === 1) { core().toast("info", "A animação precisa de pelo menos um quadro"); return; }
    pushUndo();
    d.frames.splice(d.cur, 1);
    selectFrame(Math.min(d.cur, d.frames.length - 1));
    persist();
  }

  function moveFrame(step) {
    const d = M.draw;
    const to = d.cur + step;
    if (to < 0 || to >= d.frames.length) return;
    pushUndo();
    const [frame] = d.frames.splice(d.cur, 1);
    d.frames.splice(to, 0, frame);
    selectFrame(to);
    persist();
  }

  function shiftFrame(dx, dy) {
    const d = M.draw;
    const src = d.pixels.slice();
    d.pixels.fill(0);
    for (let y = 0; y < d.h; y++) for (let x = 0; x < d.w; x++) {
      const nx = x + dx, ny = y + dy;
      if (nx < 0 || ny < 0 || nx >= d.w || ny >= d.h) continue;
      const a = (y * d.w + x) * 3, b = (ny * d.w + nx) * 3;
      d.pixels[b] = src[a]; d.pixels[b + 1] = src[a + 1]; d.pixels[b + 2] = src[a + 2];
    }
    drawEditor(); persist(); renderTimeline();
  }

  let playTimer = null;
  function startPlaying() {
    const d = M.draw;
    if (d.frames.length < 2) { core().toast("info", "Crie mais um quadro para animar"); return; }
    d.playing = true;
    d.playDir = 1;
    const step = () => {
      if (!d.playing) return;
      let next = d.cur + d.playDir;
      if (d.pingpong) {
        if (next >= d.frames.length || next < 0) { d.playDir = -d.playDir; next = d.cur + d.playDir; }
      } else if (next >= d.frames.length) next = 0;
      selectFrame(next);
      playTimer = setTimeout(step, d.frames[d.cur].ms);
    };
    playTimer = setTimeout(step, d.frames[d.cur].ms);
    syncDraw();
    drawEditor();
  }

  function stopPlaying() {
    M.draw.playing = false;
    clearTimeout(playTimer);
    syncDraw();
    drawEditor();
  }

  /** Which frame the small LED preview shows now: the whole animation loops there, as on the display. */
  function animatedFrame(now) {
    const d = M.draw;
    if (!d.frames || d.frames.length < 2) return d.pixels;
    const list = d.pingpong && d.frames.length > 2 ? d.frames.concat(d.frames.slice(1, -1).reverse()) : d.frames;
    const total = list.reduce((sum, f) => sum + f.ms, 0);
    let t = now % total;
    for (const f of list) { if (t < f.ms) return f.pixels; t -= f.ms; }
    return list[0].pixels;
  }

  function paint(x, y) {
    const d = M.draw;
    const c = d.tool === "erase" ? [0, 0, 0] : hexToRgb(d.color);
    put(d.pixels, d.w, d.h, x, y, c);
    if (d.mirror) put(d.pixels, d.w, d.h, d.w - 1 - x, y, c);
  }

  function flood(x, y, hex) {
    const d = M.draw;
    if (x < 0 || y < 0 || x >= d.w || y >= d.h) return;
    const target = hexToRgb(hex);
    const j0 = (y * d.w + x) * 3;
    const from = [d.pixels[j0], d.pixels[j0 + 1], d.pixels[j0 + 2]];
    if (from.every((v, i) => v === target[i])) return;
    const stack = [[x, y]];
    while (stack.length) {
      const [cx, cy] = stack.pop();
      if (cx < 0 || cy < 0 || cx >= d.w || cy >= d.h) continue;
      const j = (cy * d.w + cx) * 3;
      if (d.pixels[j] !== from[0] || d.pixels[j + 1] !== from[1] || d.pixels[j + 2] !== from[2]) continue;
      d.pixels[j] = target[0]; d.pixels[j + 1] = target[1]; d.pixels[j + 2] = target[2];
      stack.push([cx + 1, cy], [cx - 1, cy], [cx, cy + 1], [cx, cy - 1]);
    }
    persist();
  }

  /** A frame as a small canvas where unlit (black) pixels are see-through, tinted for the onion skin. */
  const ghostCanvas = document.createElement("canvas");
  function ghost(pixels, w, h, tint) {
    ghostCanvas.width = w; ghostCanvas.height = h;
    const ctx = ghostCanvas.getContext("2d");
    const img = ctx.createImageData(w, h);
    for (let i = 0, j = 0; i < pixels.length; i += 3, j += 4) {
      const lit = pixels[i] + pixels[i + 1] + pixels[i + 2] > 0;
      img.data[j] = tint ? (pixels[i] + tint[0] * 2) / 3 : pixels[i];
      img.data[j + 1] = tint ? (pixels[i + 1] + tint[1] * 2) / 3 : pixels[i + 1];
      img.data[j + 2] = tint ? (pixels[i + 2] + tint[2] * 2) / 3 : pixels[i + 2];
      img.data[j + 3] = lit ? 255 : 0;
    }
    ctx.putImageData(img, 0, 0);
    return ghostCanvas;
  }

  function drawEditor() {
    const canvas = $("#drawCanvas");
    if (!canvas || !M.draw.pixels) return;
    const d = M.draw;
    const size = Math.max(d.w * 4, Math.floor((canvas.clientWidth * devicePixelRatio) / d.w) * d.w);
    if (canvas.width !== size) canvas.width = canvas.height = size;
    const ctx = canvas.getContext("2d");
    const cell = size / d.w;
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = "#050407";
    ctx.fillRect(0, 0, size, size);
    // onion skin: the frame before (red-ish) and after (blue-ish), faint, under the one being drawn
    if (d.onion && !d.playing && d.frames.length > 1) {
      const before = d.frames[d.cur - 1];
      const after = d.frames[d.cur + 1];
      ctx.globalAlpha = 0.28;
      if (after) ctx.drawImage(ghost(after.pixels, d.w, d.h, [90, 150, 255]), 0, 0, size, size);
      ctx.globalAlpha = 0.38;
      if (before) ctx.drawImage(ghost(before.pixels, d.w, d.h, [255, 110, 80]), 0, 0, size, size);
      ctx.globalAlpha = 1;
    }
    ctx.drawImage(ghost(d.pixels, d.w, d.h, null), 0, 0, size, size);
    if (d.grid) {
      ctx.strokeStyle = "rgba(255,255,255,0.07)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let i = 1; i < d.w; i++) { ctx.moveTo(Math.round(i * cell) + 0.5, 0); ctx.lineTo(Math.round(i * cell) + 0.5, size); }
      for (let i = 1; i < d.h; i++) { ctx.moveTo(0, Math.round(i * cell) + 0.5); ctx.lineTo(size, Math.round(i * cell) + 0.5); }
      ctx.stroke();
      ctx.strokeStyle = "rgba(255,122,26,0.18)";
      ctx.beginPath();
      ctx.moveTo(size / 2 + 0.5, 0); ctx.lineTo(size / 2 + 0.5, size);
      ctx.moveTo(0, size / 2 + 0.5); ctx.lineTo(size, size / 2 + 0.5);
      ctx.stroke();
    }
  }

  function renderTimeline() {
    const d = M.draw;
    const strip = $("#frameStrip");
    if (!strip || !d.frames) return;
    // keep the tiles that exist, so dragging and scrolling are not reset on every stroke
    while (strip.children.length > d.frames.length) strip.lastChild.remove();
    while (strip.children.length < d.frames.length) {
      const tile = document.createElement("button");
      tile.type = "button";
      tile.className = "frame";
      tile.draggable = true;
      tile.innerHTML = `<canvas></canvas><span class="frame-n"></span><span class="frame-ms"></span>`;
      tile.addEventListener("click", () => { if (d.playing) stopPlaying(); selectFrame(Number(tile.dataset.i)); });
      tile.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", tile.dataset.i); tile.classList.add("dragging"); });
      tile.addEventListener("dragend", () => tile.classList.remove("dragging"));
      tile.addEventListener("dragover", (e) => { e.preventDefault(); tile.classList.add("drop"); });
      tile.addEventListener("dragleave", () => tile.classList.remove("drop"));
      tile.addEventListener("drop", (e) => {
        e.preventDefault();
        tile.classList.remove("drop");
        const from = Number(e.dataTransfer.getData("text/plain"));
        const to = Number(tile.dataset.i);
        if (Number.isNaN(from) || from === to) return;
        pushUndo();
        const [frame] = d.frames.splice(from, 1);
        d.frames.splice(to, 0, frame);
        selectFrame(to);
        persist();
      });
      strip.appendChild(tile);
    }
    d.frames.forEach((f, i) => {
      const tile = strip.children[i];
      tile.dataset.i = i;
      tile.classList.toggle("active", i === d.cur);
      $(".frame-n", tile).textContent = i + 1;
      $(".frame-ms", tile).textContent = f.ms < 1000 ? `${f.ms}` : `${f.ms / 1000}s`;
      core().LED.drawPixels($("canvas", tile), f.pixels, d.w, d.h);
    });
    const total = d.frames.reduce((sum, f) => sum + f.ms, 0) * (d.pingpong && d.frames.length > 2 ? (2 * d.frames.length - 2) / d.frames.length : 1);
    $("#frameInfo").textContent = `Quadro ${d.cur + 1} de ${d.frames.length} · ${(total / 1000).toFixed(1).replace(".", ",")} s`;
    const sel = $("#frameTime");
    const ms = d.frames[d.cur].ms;
    if (![...sel.options].some((o) => Number(o.value) === ms)) sel.insertAdjacentHTML("beforeend", `<option value="${ms}">${ms} ms</option>`);
    sel.value = String(ms);
    $("#frameDelete").disabled = d.frames.length === 1;
    $("#frameLeft").disabled = d.cur === 0;
    $("#frameRight").disabled = d.cur === d.frames.length - 1;
  }

  function syncDraw() {
    const d = M.draw;
    $$("#drawTools [data-tool]").forEach((b) => b.classList.toggle("active", b.dataset.tool === d.tool));
    $("#drawMirror").classList.toggle("active", d.mirror);
    $("#drawGrid").classList.toggle("active", d.grid);
    $("#drawColorChip").style.background = d.color;
    $('[data-swatches="draw"]')._sync?.();
    $("#frameOnion").classList.toggle("active", !!d.onion);
    $("#framePingpong").classList.toggle("active", !!d.pingpong);
    $("#framePlay").classList.toggle("active", !!d.playing);
    $("#framePlay use").setAttribute("href", d.playing ? "#i-pause" : "#i-play");
  }

  // ---------- tools ----------

  function initTools() {
    const s = core().S.settings;
    M.lamp = s.lamp || "#ffb35c";
    const syncLamp = () => {
      $("#lampPreview").style.background = M.lamp;
      $("#lampPreview").style.boxShadow = `0 0 40px ${M.lamp}55, inset 0 0 30px rgba(255,255,255,0.15)`;
    };
    swatches($('[data-swatches="lamp"]'), () => M.lamp, (c) => { M.lamp = c; syncLamp(); });
    syncLamp();
    $("#lampShow").addEventListener("click", () => activate("Lâmpada", () => core().call("show_color", M.lamp)));
    $("#lampSave").addEventListener("click", () => {
      const [w, h] = panel();
      const rgb = buffer(w, h);
      const c = hexToRgb(M.lamp);
      for (let i = 0; i < w * h; i++) rgb.set(c, i * 3);
      saveFrames(`${tr("Lâmpada")} ${M.lamp.toUpperCase()}`, [rgb], [1000]);
    });
    $("#foxTimerBtn").addEventListener("click", async () => {
      const k = core();
      if (!k.connected()) { k.openDrawer(); k.toast("info", "Conecte a tela primeiro"); return; }
      const button = $("#foxTimerBtn");
      button.disabled = true;
      try {
        await k.call("show_fox_timer", Number($("#timerMin").value) || 0, Number($("#timerSec").value) || 0);
        k.setPaused(true);
        k.toast("ok", "Timer da raposinha na tela. Ele roda sozinho, pode até fechar o app.", 6000);
      } catch (_) { /* toast */ } finally {
        button.disabled = false;
        k.setProgress?.({ finished: true });
      }
    });

    $$("#timerPresets button").forEach((b) => b.addEventListener("click", () => { $("#timerMin").value = b.dataset.m; $("#timerSec").value = 0; }));
    $$("[data-timer]").forEach((b) => b.addEventListener("click", () => {
      const action = b.dataset.timer;
      const labels = { start: "Timer", pause: "Timer pausado", restart: "Timer", stop: "Timer parado" };
      activate(labels[action], () => core().call("timer", action, Number($("#timerMin").value) || 0, Number($("#timerSec").value) || 0));
    }));
    $$("[data-watch]").forEach((b) => b.addEventListener("click", () => {
      activate("Cronômetro", () => core().call("stopwatch", b.dataset.watch));
    }));

    let scoreTimer = null;
    const syncScore = (send) => {
      $$(".score-side").forEach((side) => { $("output", side).textContent = M.score[Number(side.dataset.side)]; });
      if (send && core().connected()) {
        clearTimeout(scoreTimer);
        scoreTimer = setTimeout(() => core().call("scoreboard", M.score[0], M.score[1]).then(() => core().setPaused(true)).catch(() => {}), 200);
      }
    };
    $$(".score-side button").forEach((b) => b.addEventListener("click", () => {
      const side = Number(b.closest(".score-side").dataset.side);
      M.score[side] = Math.max(0, Math.min(999, M.score[side] + Number(b.dataset.delta)));
      syncScore(M.scoreLive);
    }));
    $("#scoreShow").addEventListener("click", async () => {
      const ok = await activate("Placar", () => core().call("scoreboard", M.score[0], M.score[1]));
      if (ok) M.scoreLive = true;
    });
    $("#scoreReset").addEventListener("click", () => { M.score = [0, 0]; syncScore(M.scoreLive); });

    M.mic = 1;
    $("#micScenes").innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" data-n="${n}">Cena ${n}</button>`).join("");
    const syncMic = () => {
      $$("#micScenes button").forEach((b) => b.classList.toggle("active", Number(b.dataset.n) === M.mic));
      const sens = $("#micSens");
      core().paintSlider(sens);
      $("#micSensOut").textContent = `${sens.value}%`;
    };
    $$("#micScenes button").forEach((b) => b.addEventListener("click", () => { M.mic = Number(b.dataset.n); syncMic(); }));
    $("#micSens").addEventListener("input", syncMic);
    $("#micShow").addEventListener("click", () => activate("Ritmo da música", () => core().call("microphone", M.mic, Number($("#micSens").value))));
    syncMic();
  }

  // ---------- device drawer extras ----------

  function initDrawer() {
    const eco = () => core().S.settings.eco || { enabled: false, start: "22:00", end: "07:00", brightness: 10 };
    M.eco = { ...eco() };
    $("#ecoToggle").addEventListener("click", () => { M.eco.enabled = !M.eco.enabled; syncEco(); });
    $("#ecoBright").addEventListener("input", (e) => { M.eco.brightness = Number(e.target.value); syncEco(); });
    $("#ecoStart").addEventListener("change", (e) => { M.eco.start = e.target.value; });
    $("#ecoEnd").addEventListener("change", (e) => { M.eco.end = e.target.value; });
    $("#ecoSave").addEventListener("click", async () => {
      try {
        const saved = await core().call("set_eco", M.eco);
        core().S.settings.eco = saved;
        M.eco = { ...saved };
        syncEco();
        core().toast("ok", saved.enabled ? `Modo noturno: ${saved.brightness}% das ${saved.start} às ${saved.end}` : "Modo noturno desligado");
      } catch (_) { /* toast */ }
    });
    $("#ledCorrectionToggle").addEventListener("click", async () => {
      const on = !(core().S.settings.ledCorrection !== false);
      core().S.settings = await core().call("set_setting", "ledCorrection", on);
      core().refreshRenders();
      $("#ledGammaField").hidden = !on;
      KPModes.onDevice();
    });
    syncEco();
  }

  function syncEco() {
    $("#ecoToggle").classList.toggle("on", !!M.eco.enabled);
    if (document.activeElement !== $("#ecoStart")) $("#ecoStart").value = M.eco.start;
    if (document.activeElement !== $("#ecoEnd")) $("#ecoEnd").value = M.eco.end;
    const slider = $("#ecoBright");
    slider.value = M.eco.brightness;
    core().paintSlider(slider);
    $("#ecoBrightOut").textContent = `${M.eco.brightness}%`;
  }

  // ---------- navigation and animation ----------

  function show(page) {
    M.page = page;
    $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.nav === page));
    const gifs = page === "gifs";
    $(".layout").hidden = !gifs;
    $("#playlistBar").hidden = !gifs;
    $("#pages").hidden = gifs;
    $$(".page").forEach((p) => { p.hidden = p.dataset.page !== page; });
    if (page === "draw") requestAnimationFrame(drawEditor);
    if (page === "weather") enterWeather();
    if (page === "pet") enterPet();
    else clearInterval(M.petTimer);
    if (page === "gamer") enterGamer();
    else clearInterval(M.gamerTimer);
    if (page === "monitor") enterMonitor();
    else clearInterval(M.monitorTimer);
    if (page === "sound") enterSound();
    else clearInterval(M.soundTimer);
    if (page === "spotify") enterSpotify();
    else clearInterval(M.spotifyTimer);
    $$(".page-led").forEach((c) => { c._dirty = true; });
  }

  let lastFrame = 0;
  const KPModes = {
    get page() { return M.page; },
    init() {
      initClock();
      initText();
      initEffects();
      initDraw();
      initTools();
      initDrawer();
      initWeather();
      initPet();
      initGamer();
      initMonitor();
      initSound();
      initSpotify();
      $$("#nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.nav)));
      show("gifs");
    },
    onDevice() {
      const k = core();
      $("#ecoSection").hidden = !k.connected();
      $("#ledCorrectionToggle").classList.toggle("on", k.S.settings.ledCorrection !== false);
    },
    onLive() {},
    onLang() {
      // pieces drawn by code in the language of the moment: weekday names and the routine's day letters
      if (M.lastWeather) showWeather(M.lastWeather);
      if (petOptions().source === "routine") renderRoutine();
    },
    onPanel() {
      const [w, h] = panel();
      if (M.draw.w !== w || M.draw.h !== h) {
        M.draw.w = w; M.draw.h = h;
        M.draw.frames = [newFrame(M.draw)];
        M.draw.cur = 0;
        M.draw.pixels = M.draw.frames[0].pixels;
        M.draw.undo = [];
        drawEditor();
        renderTimeline();
      }
      loadStrip();
    },
    tick(now) {
      if (now - lastFrame < 33) return;
      lastFrame = now;
      const [w, h] = panel();
      const style = core().S.settings.ledStyle || "round";
      const canvas = $(`.page:not([hidden]) .page-led`);
      if (!canvas) return;
      sizeCanvas(canvas);
      let rgb = null;
      if (M.page === "clock" && new Date().getMinutes() !== M.tileMinute) syncClock();
      if (M.page === "clock" && M.clock.style === FOX_CLOCK && M.clockPreview) {
        const p = M.clockPreview;
        core().LED.drawLeds(canvas, p._rgb[core().LED.frameAt(p, now)], p.width, p.height, style);
        return;
      }
      if (M.page === "clock") rgb = clockFrame(M.clock, now, w, h);
      else if (M.page === "text") rgb = textFrame(M.text, now, w, h);
      else if (M.page === "effects") rgb = effectFrame(M.effect, now, w, h);
      else if (M.page === "weather" || M.page === "gamer" || M.page === "pet" || M.page === "sound" || M.page === "monitor" || M.page === "spotify") {
        const p = { weather: M.weatherPreview, pet: M.petPreview, sound: M.soundPreview, gamer: M.gamerPreview, monitor: M.monitorPreview, spotify: M.spotifyPreview }[M.page];
        if (p) core().LED.drawLeds(canvas, p._rgb[core().LED.frameAt(p, now)], p.width, p.height, style);
        else core().LED.drawLeds(canvas, null, w, h, style);
        return;
      }
      else if (M.page === "draw") {
        rgb = animatedFrame(now);
        const micro = $('[data-led="draw"]');
        sizeCanvas(micro);
        core().LED.drawLeds(micro, rgb, M.draw.w, M.draw.h, style);
        return;
      }
      if (rgb) core().LED.drawLeds(canvas, rgb, w, h, style);
    },
  };
  KPModes.onSettings = showMachine;
  window.KPModes = KPModes;
})();
