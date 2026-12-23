/* Kitsune Pixel UI. Talks to Python through window.pywebview.api and gets pushed events through window.kp.onEvent. */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const icon = (name) => `<svg class="icon"><use href="#i-${name}"/></svg>`;
  const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n, digits = 1) => Number(n).toLocaleString(window.KPI18n ? KPI18n.locale() : "pt-BR", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
  const SUPPORTED = [".gif", ".webp", ".png", ".apng", ".jpg", ".jpeg", ".bmp"];
  const TIMES = [[5, "5 s"], [10, "10 s"], [15, "15 s"], [30, "30 s"], [60, "1 min"], [120, "2 min"], [300, "5 min"], [600, "10 min"]];
  const SWATCHES = ["#000000", "#ffffff", "#ff7a1a", "#ffd166", "#1b1340", "#0b3d3a", "#3b0a1e", "#1f2937"];

  const S = {
    items: [],
    previews: {},
    playlist: [],
    settings: {},
    panel: [32, 32],
    device: { state: "disconnected" },
    deviceSlots: {},
    defaults: {},
    selected: null,
    draft: null,
    draftPreview: null,
    source: null,
    playing: true,
    t0: performance.now(),
    pausedAt: 0,
    busy: false,
    paused: false,
    progress: null,
    renderSeq: 0,
    scanning: false,
    scanResults: null,
  };

  // ---------- bridge ----------

  async function call(name, ...args) {
    try {
      return await window.pywebview.api[name](...args);
    } catch (error) {
      const text = (error && (error.message || error.toString())) || "Erro desconhecido";
      toast("error", text.replace(/^Error:\s*/, ""));
      throw error;
    }
  }

  window.kp = {
    onEvent(kind, payload) {
      switch (kind) {
        case "device": {
          const was = S.device.state;
          S.device = payload;
          renderDevice();
          renderPlaylist();
          window.KPModes?.onDevice();
          if (payload.state === "connected" && was !== "connected") refreshDeviceSlots();
          if (payload.state === "reconnecting" && was === "connected") toast("info", "A conexão com a tela caiu. Tentando reconectar...");
          break;
        }
        case "scan":
          S.scanning = payload.running;
          renderScan();
          break;
        case "progress":
          setProgress(payload);
          break;
        case "slots":
          S.deviceSlots = payload.deviceSlots || {};
          renderPlaylist();
          break;
        case "toast":
          toast(payload.kind || "info", payload.text);
          break;
        case "live":
          S.live = payload;
          if (payload.paused) S.paused = true;
          renderPlaylist();
          window.KPModes?.onLive();
          break;
        case "library":
          S.items = payload.items;
          renderLibrary();
          loadPreviews();
          if (!S.selected && S.items.length) select(S.items[0].id);
          break;
        case "shared": {
          if (payload.origin === (window.KP_CLIENT || "app")) break; // our own change, already on screen
          const panel = S.panel.join("x");
          for (const item of payload.items) {
            const p = S.previews[item.id];
            if (p && p._key !== stableKey(item.params) + panel) delete S.previews[item.id];
          }
          const before = itemById(S.selected);
          S.items = payload.items;
          S.playlist = payload.playlist;
          renderLibrary();
          renderPlaylist();
          loadPreviews();
          const now = itemById(S.selected);
          if (!now) {
            S.selected = null;
            if (S.items.length) select(S.items[0].id);
          } else if (before && (before.name !== now.name || stableKey(before.params) !== stableKey(now.params))) {
            S.selected = null; // select() again so the inspector and the stage take the new values
            select(now.id);
          }
          break;
        }
        case "panel":
          S.panel = payload.panel;
          S.previews = {};
          $("#panelLabel").textContent = `${S.panel[0]} × ${S.panel[1]}`;
          sizeMatrix();
          loadPreviews();
          if (S.selected) requestRender(0);
          window.KPModes?.onPanel();
          toast("info", `A tela tem ${S.panel[0]}×${S.panel[1]} LEDs. As prévias foram refeitas para esse tamanho.`);
          break;
      }
    },
  };

  // ---------- toasts, modal, progress ----------

  function toast(kind, text, ms) {
    const box = document.createElement("div");
    box.className = `toast ${kind}`;
    const name = kind === "ok" ? "check" : kind === "error" ? "alert" : "info";
    box.innerHTML = `${icon(name)}<span>${esc(text)}</span>`;
    $("#toasts").appendChild(box);
    const life = ms || (kind === "error" ? 7000 : 4200);
    setTimeout(() => {
      box.classList.add("out");
      setTimeout(() => box.remove(), 220);
    }, life);
    box.addEventListener("click", () => box.remove());
  }

  function confirmDialog(title, text, okLabel = "Confirmar", danger = true) {
    return new Promise((resolve) => {
      $("#modalTitle").textContent = title;
      $("#modalText").textContent = text;
      const ok = $("#modalOk");
      ok.textContent = okLabel;
      ok.className = `btn ${danger ? "btn-danger" : "btn-accent"}`;
      $("#modal").hidden = false;
      const done = (value) => {
        $("#modal").hidden = true;
        ok.onclick = $("#modalCancel").onclick = null;
        document.removeEventListener("keydown", onKey, true);
        resolve(value);
      };
      const onKey = (e) => {
        if (e.key === "Escape") { e.stopPropagation(); done(false); }
        if (e.key === "Enter") { e.stopPropagation(); done(true); }
      };
      ok.onclick = () => done(true);
      $("#modalCancel").onclick = () => done(false);
      document.addEventListener("keydown", onKey, true);
      ok.focus();
    });
  }

  function setProgress(p) {
    const box = $("#topProgress");
    if (p.finished) {
      S.progress = null;
      box.hidden = true;
      renderPlaylist();
      return;
    }
    S.progress = p;
    box.hidden = false;
    $("#topProgressLabel").textContent = p.label || "Enviando...";
    const pct = p.total ? Math.round((p.done / p.total) * 100) : 0;
    $("#topProgressFill").style.width = `${Math.max(4, pct)}%`;
    $$(".slot").forEach((el) => el.classList.toggle("uploading", p.slot !== undefined && Number(el.dataset.slot) === p.slot));
  }

  function setBusy(busy) {
    S.busy = busy;
    ["#showNowBtn", "#syncBtn", "#resyncBtn"].forEach((sel) => { $(sel).disabled = busy || (sel === "#showNowBtn" && !S.selected); });
  }

  // ---------- helpers ----------

  const stableKey = (obj) => JSON.stringify(Object.keys(obj || {}).sort().reduce((acc, k) => { acc[k] = obj[k]; return acc; }, {}));
  const itemById = (id) => S.items.find((item) => item.id === id);
  const connected = () => S.device.state === "connected";
  const secondsLabel = (s) => (s >= 60 ? `${fmt(s / 60)} min` : `${s} s`);
  const timeLabel = (entry) => (entry.loops ? `${entry.loops}×` : secondsLabel(entry.time));
  const LOOPS = [1, 2, 3, 5, 10];
  /** Seconds one play of an item's animation lasts, or null for a still picture. */
  const loopSeconds = (id) => {
    const p = S.previews[id];
    if (!p || !p.durations || p.durations.length < 2) return null;
    return p.durations.reduce((a, b) => a + b, 0) / 1000;
  };

  // ---------- library ----------

  function renderLibrary() {
    const grid = $("#libraryGrid");
    const query = $("#search").value.trim().toLowerCase();
    const shown = S.items.filter((item) => !query || item.name.toLowerCase().includes(query));
    $("#libraryCount").textContent = `${S.items.length} ${S.items.length === 1 ? "item" : "itens"}`;
    grid.innerHTML = "";
    if (!shown.length) {
      grid.innerHTML = `<div class="library-empty">${S.items.length ? "Nada encontrado" : "Importe um GIF para começar"}</div>`;
      return;
    }
    for (const item of shown) {
      const card = document.createElement("div");
      card.className = "card" + (item.id === S.selected ? " selected" : "");
      card.dataset.id = item.id;
      card.draggable = true;
      const slots = S.playlist.map((entry, i) => (entry && entry.item === item.id ? i + 1 : null)).filter(Boolean);
      card.innerHTML = `
        <canvas></canvas>
        ${S.previews[item.id] ? "" : '<div class="loading"></div>'}
        <div class="card-slots">${slots.map((n) => `<span>${String(n).padStart(2, "0")}</span>`).join("")}</div>
        <div class="card-tools">
          <button type="button" data-act="dup" title="Duplicar">${icon("copy")}</button>
          <button type="button" data-act="del" class="danger" title="Excluir">${icon("trash")}</button>
        </div>
        <div class="card-name" data-i18n-skip title="${esc(item.name)}">${esc(item.name)}</div>
        <div class="card-meta">${cardMeta(item)}</div>`;
      card._canvas = $("canvas", card);
      card._frame = -1;
      grid.appendChild(card);
    }
  }

  function cardMeta(item) {
    const p = S.previews[item.id];
    if (!p) return `${item.sourceFrames || 1} quadros`;
    return `${p.durations.length} quadros · ${fmt(p._total / 1000)} s · ${fmt(p.bytes / 1024)} KB`;
  }

  function updateCard(id) {
    const card = $(`.card[data-id="${id}"]`);
    if (!card) return;
    const loading = $(".loading", card);
    if (loading && S.previews[id]) loading.remove();
    $(".card-meta", card).innerHTML = cardMeta(itemById(id) || {});
    card._frame = -1;
  }

  let previewQueue = Promise.resolve();
  /** The display's color settings changed: every preview and GIF is drawn again. */
  function refreshRenders() {
    S.previews = {};
    S.draftPreview = null;
    renderLibrary();
    loadPreviews();
    if (S.selected) requestRender(0);
    renderPlaylist();
  }

  function loadPreviews() {
    for (const item of S.items) {
      if (S.previews[item.id]) continue;
      const id = item.id;
      previewQueue = previewQueue.then(async () => {
        if (S.previews[id] || !itemById(id)) return;
        try {
          const p = await window.pywebview.api.preview(id);
          S.previews[id] = LED.decodePreview(p);
          S.previews[id]._key = stableKey(itemById(id)?.params) + S.panel.join("x");
          updateCard(id);
          renderPlaylist();
          if (id === S.selected && !S.draftPreview) {
            S.draftPreview = S.previews[id];
            onPreviewChanged();
          }
        } catch (error) {
          console.warn("preview failed", id, error);
        }
      });
    }
  }

  async function importDropped(files) {
    const list = Array.from(files).filter((f) => SUPPORTED.some((ext) => f.name.toLowerCase().endsWith(ext)));
    const skipped = files.length - list.length;
    if (skipped) toast("info", `${skipped} arquivo(s) ignorado(s): só GIF, WebP, PNG, JPG e BMP.`);
    let first = null;
    for (const file of list) {
      setProgress({ label: `Importando ${file.name}`, done: 0, total: 1 });
      try {
        const data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(reader.error);
          reader.readAsDataURL(file);
        });
        const item = await call("import_data", file.name, data);
        S.items.unshift(item);
        first = first || item;
      } catch (_) { /* toast already shown */ }
    }
    setProgress({ finished: true });
    if (first) afterImport(first, list.length);
  }

  function afterImport(first, count) {
    renderLibrary();
    loadPreviews();
    select(first.id);
    toast("ok", count > 1 ? `${count} arquivos importados` : `${first.name} importado`);
  }

  // ---------- selection and editing ----------

  async function select(id) {
    if (S.selected && S.selected !== id) await flushSave();
    const item = itemById(id);
    if (!item) return;
    S.selected = id;
    S.draft = JSON.parse(JSON.stringify(item.params));
    S.draftPreview = S.previews[id] || null;
    S.source = null;
    $$(".card").forEach((c) => c.classList.toggle("selected", c.dataset.id === id));
    $("#itemName").value = item.name;
    $("#itemName").disabled = false;
    $("#inspector").classList.remove("disabled");
    ["#showNowBtn", "#addToPlaylistBtn", "#exportBtn"].forEach((sel) => { $(sel).disabled = false; });
    setBusy(S.busy);
    $("#stageEmpty").hidden = true;
    restart();
    syncControls();
    onPreviewChanged();
    setSaveState("");
    try {
      const info = await window.pywebview.api.source_info(id);
      if (S.selected !== id) return;
      S.source = info;
      $("#cropImage").src = info.dataUrl;
      syncTrim();
    } catch (error) {
      console.warn(error);
    }
  }

  function clearSelection() {
    S.selected = null;
    S.draft = null;
    S.draftPreview = null;
    $("#itemName").value = "";
    $("#itemName").disabled = true;
    $("#inspector").classList.add("disabled");
    ["#showNowBtn", "#addToPlaylistBtn", "#exportBtn"].forEach((sel) => { $(sel).disabled = true; });
    $("#stageEmpty").hidden = false;
    $("#pills").innerHTML = "";
    $("#cropImage").removeAttribute("src");
    onPreviewChanged();
  }

  function setParam(key, value) {
    if (!S.draft) return;
    S.draft[key] = value;
    syncControls();
    requestRender();
    scheduleSave();
  }

  let renderTimer = null;
  function requestRender(delay = 90) {
    clearTimeout(renderTimer);
    renderTimer = setTimeout(doRender, delay);
  }

  async function doRender() {
    if (!S.selected) return;
    const id = S.selected;
    const params = JSON.parse(JSON.stringify(S.draft));
    const seq = ++S.renderSeq;
    $("#renderSpinner").classList.add("on");
    try {
      const p = await window.pywebview.api.render(id, params);
      if (seq !== S.renderSeq || id !== S.selected) return;
      LED.decodePreview(p);
      p._key = stableKey(params) + S.panel.join("x");
      S.draftPreview = p;
      const item = itemById(id);
      if (item && stableKey(item.params) === stableKey(params)) {
        S.previews[id] = p;
        updateCard(id);
        renderPlaylist();
      }
      onPreviewChanged(true);
    } catch (error) {
      if (seq === S.renderSeq) toast("error", String(error.message || error).replace(/^Error:\s*/, ""));
    } finally {
      if (seq === S.renderSeq) $("#renderSpinner").classList.remove("on");
    }
  }

  let saveTimer = null;
  let savePending = null;
  function scheduleSave() {
    setSaveState("editing");
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => { savePending = saveDraft(); }, 650);
  }

  async function saveDraft() {
    saveTimer = null;
    const id = S.selected;
    if (!id || !S.draft) return;
    const params = JSON.parse(JSON.stringify(S.draft));
    try {
      const item = await call("save_params", id, params);
      const index = S.items.findIndex((it) => it.id === id);
      if (index >= 0) S.items[index] = item;
      const key = stableKey(item.params) + S.panel.join("x");
      if (S.draftPreview && S.draftPreview._key === key) {
        S.previews[id] = S.draftPreview;
      } else {
        delete S.previews[id];
        loadPreviews();
      }
      updateCard(id);
      renderPlaylist();
      if (id === S.selected) setSaveState("saved");
    } catch (_) {
      setSaveState("");
    }
  }

  async function flushSave() {
    if (saveTimer) {
      clearTimeout(saveTimer);
      savePending = saveDraft();
    }
    if (savePending) await savePending;
    savePending = null;
  }

  function setSaveState(state) {
    const el = $("#saveState");
    el.className = "save-state" + (state === "saved" ? " saved" : "");
    el.innerHTML = state === "saved" ? `${icon("check")}Salvo` : state === "editing" ? "Salvando..." : "";
  }

  // ---------- controls ----------

  function syncControls() {
    const d = S.draft;
    if (!d) return;
    $$(".segmented[data-param]").forEach((seg) => {
      const value = String(d[seg.dataset.param]);
      $$("button", seg).forEach((b) => b.classList.toggle("active", b.dataset.value === value));
    });
    $$("input.slider[data-param]").forEach((input) => {
      input.value = d[input.dataset.param];
      paintSlider(input);
    });
    const outs = {
      zoom: `${fmt(d.zoom, 2)}x`,
      brightness: `${Math.round(d.brightness * 100)}%`,
      contrast: `${Math.round(d.contrast * 100)}%`,
      saturation: `${Math.round(d.saturation * 100)}%`,
      speed: `${fmt(d.speed, 2)}x`,
      gamma: d.gamma <= 1.01 ? "desligada" : fmt(d.gamma, 2),
    };
    $$("output[data-out]").forEach((out) => { out.textContent = outs[out.dataset.out] || ""; });
    const speed = $("#speedSlider");
    speed.value = Math.log2(d.speed);
    paintSlider(speed);
    $$("#speedChips button").forEach((b) => b.classList.toggle("active", Math.abs(Number(b.dataset.speed) - d.speed) < 0.001));
    $$("[data-toggle]").forEach((b) => b.classList.toggle("on", !!d[b.dataset.toggle]));
    $("#flipBtn").classList.toggle("on", !!d.flip);
    $("#cropEditor").classList.toggle("pixel", d.resample === "pixel");
    renderSwatches();
    syncTrim();
    drawCropRect();
  }

  function paintSlider(input) {
    const min = Number(input.min), max = Number(input.max);
    const pct = ((Number(input.value) - min) / (max - min || 1)) * 100;
    input.style.setProperty("--fill", `${pct}%`);
  }

  function renderSwatches() {
    const box = $("#bgSwatches");
    const current = (S.draft?.background || "#000000").toLowerCase();
    if (!box.children.length) {
      box.innerHTML = SWATCHES.map((c) => `<button type="button" class="swatch" data-color="${c}" style="background:${c}" title="${c}"></button>`).join("") +
        `<input class="hex-input" id="hexInput" maxlength="7" spellcheck="false">`;
      $$(".swatch", box).forEach((b) => b.addEventListener("click", () => setParam("background", b.dataset.color)));
      const hex = $("#hexInput");
      hex.addEventListener("change", () => {
        let v = hex.value.trim();
        if (!v.startsWith("#")) v = "#" + v;
        if (/^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(v)) setParam("background", v.toLowerCase());
        else { hex.value = S.draft.background; toast("info", "Use uma cor no formato #RRGGBB"); }
      });
      hex.addEventListener("keydown", (e) => { if (e.key === "Enter") hex.blur(); });
    }
    $$(".swatch", box).forEach((b) => b.classList.toggle("active", b.dataset.color === current));
    const hex = $("#hexInput");
    if (document.activeElement !== hex) hex.value = current.toUpperCase();
  }

  function syncTrim() {
    const total = Math.max(1, S.source?.frames || itemById(S.selected)?.sourceFrames || 1);
    const start = $("#trimStart"), end = $("#trimEnd");
    start.max = Math.max(0, total - 1);
    end.max = total;
    end.min = 1;
    const d = S.draft || {};
    const s = Math.min(d.trim_start || 0, total - 1);
    const e = d.trim_end == null ? total : Math.min(Math.max(d.trim_end, s + 1), total);
    start.value = s;
    end.value = e;
    const range = $("#trimRange");
    range.style.setProperty("--a", `${(s / total) * 100}%`);
    range.style.setProperty("--b", `${(e / total) * 100}%`);
    $("#trimOut").textContent = total <= 1 ? "imagem parada" : `${s + 1} a ${e} de ${total}`;
    start.disabled = end.disabled = total <= 1;
  }

  // crop window, same math as convert.crop_box
  function cropBox(w, h, p) {
    let ww, wh;
    if (p.fit === "fill") { ww = wh = Math.min(w, h) / p.zoom; } else { ww = w / p.zoom; wh = h / p.zoom; }
    const cx = w / 2 + p.pan_x * (w - ww) / 2;
    const cy = h / 2 + p.pan_y * (h - wh) / 2;
    return { x: cx - ww / 2, y: cy - wh / 2, w: ww, h: wh };
  }

  function fitCropImage() {
    const img = $("#cropImage");
    const body = $('.tab-body[data-body="frame"]');
    if (!img.naturalWidth || !body.clientWidth) return false;
    const maxW = body.clientWidth - 28, maxH = 240;
    const scale = Math.min(maxW / img.naturalWidth, maxH / img.naturalHeight);
    img.style.width = `${Math.round(img.naturalWidth * scale)}px`;
    img.style.height = `${Math.round(img.naturalHeight * scale)}px`;
    return true;
  }

  function drawCropRect() {
    const img = $("#cropImage");
    const rect = $("#cropRect");
    if (!S.draft || !S.source || !img.naturalWidth || !fitCropImage()) { rect.style.display = "none"; return; }
    const scale = img.clientWidth / S.source.width;
    const box = cropBox(S.source.width, S.source.height, S.draft);
    rect.style.display = "block";
    rect.style.left = `${box.x * scale}px`;
    rect.style.top = `${box.y * scale}px`;
    rect.style.width = `${box.w * scale}px`;
    rect.style.height = `${box.h * scale}px`;
  }

  function bindCropEditor() {
    const editor = $("#cropEditor");
    let drag = null;
    const clamp = (v) => Math.max(-1, Math.min(1, v));
    const round = (v, n = 1000) => Math.round(v * n) / n;
    // the crop window at zoom 1: a square for Preencher, the whole image for Caber and Esticar
    const baseSize = (w, h) => (S.draft.fit === "fill" ? [Math.min(w, h), Math.min(w, h)] : [w, h]);
    const panFor = (center, size, total) => (total - size > 0.5 ? clamp((center - total / 2) / ((total - size) / 2)) : 0);
    editor.addEventListener("pointerdown", (e) => {
      if (!S.draft || !S.source || e.button !== 0) return;
      e.preventDefault();
      editor.setPointerCapture(e.pointerId);
      const box = cropBox(S.source.width, S.source.height, S.draft);
      const corner = e.target.closest("[data-corner]");
      if (corner) {
        const c = corner.dataset.corner;
        // the opposite corner stays put while this one follows the mouse
        drag = {
          mode: "resize",
          sx: c.includes("w") ? -1 : 1,
          sy: c.includes("n") ? -1 : 1,
          fx: c.includes("w") ? box.x + box.w : box.x,
          fy: c.includes("n") ? box.y + box.h : box.y,
        };
      } else {
        drag = { mode: "move", x: e.clientX, y: e.clientY, cx: box.x + box.w / 2, cy: box.y + box.h / 2 };
      }
      editor.classList.add("dragging");
    });
    editor.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const W = S.source.width, H = S.source.height;
      const img = $("#cropImage");
      const r = img.getBoundingClientRect();
      const toSrc = W / img.clientWidth;
      if (drag.mode === "resize") {
        const [bw, bh] = baseSize(W, H);
        const px = (e.clientX - r.left) * toSrc, py = (e.clientY - r.top) * toSrc;
        const room = Math.min(1, (drag.sx > 0 ? W - drag.fx : drag.fx) / bw, (drag.sy > 0 ? H - drag.fy : drag.fy) / bh);
        const k = Math.max(1 / 8, Math.min(room, Math.max((drag.sx * (px - drag.fx)) / bw, (drag.sy * (py - drag.fy)) / bh)));
        const ww = bw * k, wh = bh * k;
        const x = drag.sx > 0 ? drag.fx : drag.fx - ww;
        const y = drag.sy > 0 ? drag.fy : drag.fy - wh;
        S.draft.zoom = round(Math.min(8, Math.max(1, 1 / k)), 100);
        S.draft.pan_x = round(panFor(x + ww / 2, ww, W));
        S.draft.pan_y = round(panFor(y + wh / 2, wh, H));
        syncControls();
      } else {
        const box = cropBox(W, H, S.draft);
        S.draft.pan_x = round(panFor(drag.cx + (e.clientX - drag.x) * toSrc, box.w, W));
        S.draft.pan_y = round(panFor(drag.cy + (e.clientY - drag.y) * toSrc, box.h, H));
        drawCropRect();
      }
      requestRender(60);
      scheduleSave();
    });
    editor.addEventListener("dblclick", () => {
      if (!S.draft) return;
      S.draft.pan_x = S.draft.pan_y = 0;
      setParam("zoom", 1);
    });
    const end = () => { drag = null; editor.classList.remove("dragging"); };
    editor.addEventListener("pointerup", end);
    editor.addEventListener("pointercancel", end);
    editor.addEventListener("wheel", (e) => {
      if (!S.draft) return;
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      setParam("zoom", Math.round(Math.max(1, Math.min(8, S.draft.zoom * factor)) * 100) / 100);
    }, { passive: false });
    $("#cropImage").addEventListener("load", drawCropRect);
    new ResizeObserver(drawCropRect).observe(editor);
  }

  function bindControls() {
    $$(".tab").forEach((tab) => tab.addEventListener("click", () => {
      $$(".tab").forEach((t) => t.classList.toggle("active", t === tab));
      $$(".tab-body").forEach((b) => { b.hidden = b.dataset.body !== tab.dataset.tab; });
      if (tab.dataset.tab === "frame") requestAnimationFrame(drawCropRect);
    }));
    $$(".segmented[data-param]").forEach((seg) => {
      $$("button", seg).forEach((b) => b.addEventListener("click", () => {
        const raw = b.dataset.value;
        const value = seg.dataset.param === "colors" && raw !== "auto" ? Number(raw) : raw;
        setParam(seg.dataset.param, value);
      }));
    });
    $$("input.slider[data-param]").forEach((input) => {
      input.addEventListener("input", () => setParam(input.dataset.param, Number(input.value)));
    });
    $("#speedSlider").addEventListener("input", (e) => setParam("speed", Math.round(2 ** Number(e.target.value) * 100) / 100));
    $$("#speedChips button").forEach((b) => b.addEventListener("click", () => setParam("speed", Number(b.dataset.speed))));
    $("#trimStart").addEventListener("input", (e) => {
      const total = Number($("#trimEnd").max);
      const end = S.draft.trim_end == null ? total : S.draft.trim_end;
      let v = Number(e.target.value);
      if (v >= end) v = end - 1;
      setParam("trim_start", Math.max(0, v));
    });
    $("#trimEnd").addEventListener("input", (e) => {
      const total = Number(e.target.max);
      let v = Number(e.target.value);
      if (v <= S.draft.trim_start) v = S.draft.trim_start + 1;
      setParam("trim_end", v >= total ? null : v);
    });
    $$("[data-toggle]").forEach((b) => b.addEventListener("click", () => setParam(b.dataset.toggle, !S.draft[b.dataset.toggle])));
    $("#rotateBtn").addEventListener("click", () => setParam("rotate", (S.draft.rotate + 90) % 360));
    $("#flipBtn").addEventListener("click", () => setParam("flip", !S.draft.flip));
    $("#subjectBtn").addEventListener("click", async () => {
      if (!S.draft || !S.selected) return;
      let found = null;
      try { found = await call("subject_frame", S.selected); } catch (_) { return; }
      if (!found) { toast("info", "O desenho já ocupa a tela toda, não tem o que aproximar"); return; }
      S.draft.fit = found.fit;
      S.draft.pan_x = found.pan_x;
      S.draft.pan_y = found.pan_y;
      setParam("zoom", found.zoom);
    });
    $("#centerBtn").addEventListener("click", () => {
      if (!S.draft) return;
      S.draft.pan_x = 0;
      S.draft.pan_y = 0;
      setParam("zoom", 1);
    });
    $("#resetBtn").addEventListener("click", () => {
      if (!S.draft) return;
      const keep = S.draft.resample;
      S.draft = { ...JSON.parse(JSON.stringify(S.defaults)), resample: keep };
      syncControls();
      requestRender(0);
      scheduleSave();
    });

    const name = $("#itemName");
    name.addEventListener("keydown", (e) => {
      if (e.key === "Enter") name.blur();
      if (e.key === "Escape") { name.value = itemById(S.selected)?.name || ""; name.blur(); }
    });
    name.addEventListener("change", async () => {
      const id = S.selected;
      const value = name.value.trim();
      if (!id) return;
      if (!value) { name.value = itemById(id)?.name || ""; return; }
      try {
        const item = await call("rename_item", id, value);
        const index = S.items.findIndex((it) => it.id === id);
        if (index >= 0) S.items[index] = { ...S.items[index], name: item.name };
        name.value = item.name;
        renderLibrary();
        renderPlaylist();
      } catch (_) { name.value = itemById(id)?.name || ""; }
    });
  }

  // ---------- stage ----------

  function onPreviewChanged(keepTime) {
    const p = S.draftPreview;
    if (!keepTime) restart();
    drawTimeline();
    const pills = $("#pills");
    if (!p) { pills.innerHTML = ""; return; }
    const parts = [
      `<span class="pill"><b>${p.durations.length}</b> quadros</span>`,
      `<span class="pill"><b>${fmt(p._total / 1000, 2)}</b> s por volta</span>`,
      `<span class="pill"><b>${fmt(p.bytes / 1024)}</b> KB</span>`,
      `<span class="pill"><b>${p.colors}</b> cores</span>`,
      `<span class="pill">envio ~<b>${fmt(p.uploadSeconds)}</b> s</span>`,
    ];
    if (p.truncated) parts.push(`<span class="pill warn">${icon("alert")}Só os primeiros 600 quadros</span>`);
    pills.innerHTML = parts.join("");
    S.stageFrame = -1;
  }

  function restart() {
    S.t0 = performance.now();
    S.pausedAt = 0;
    S.stageFrame = -1;
  }

  function currentTime(now) {
    return S.playing ? now - S.t0 : S.pausedAt;
  }

  function setPlaying(playing) {
    const now = performance.now();
    if (playing && !S.playing) S.t0 = now - S.pausedAt;
    if (!playing && S.playing) S.pausedAt = now - S.t0;
    S.playing = playing;
    $("#playIcon").setAttribute("href", playing ? "#i-pause" : "#i-play");
  }

  function stepFrame(delta) {
    const p = S.draftPreview;
    if (!p) return;
    setPlaying(false);
    const count = p.durations.length;
    const current = LED.frameAt(p, S.pausedAt);
    const next = (current + delta + count) % count;
    S.pausedAt = p.durations.slice(0, next).reduce((a, b) => a + b, 0);
    S.stageFrame = -1;
  }

  function sizeMatrix() {
    const wrap = $(".device-wrap");
    const avail = Math.max(220, Math.min(wrap.clientWidth - 20, wrap.clientHeight - 40, 620));
    document.documentElement.style.setProperty("--stage-size", `${avail}px`);
    const canvas = $("#matrix");
    const px = Math.round((avail - 36) * window.devicePixelRatio);
    const cells = S.panel[0];
    const size = Math.max(cells, Math.floor(px / cells) * cells);
    if (canvas.width !== size) {
      canvas.width = canvas.height = size;
      S.stageFrame = -1;
    }
    drawTimeline();
  }

  function drawTimeline() {
    const canvas = $("#timelineCanvas");
    const w = canvas.clientWidth * devicePixelRatio, h = canvas.clientHeight * devicePixelRatio;
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);
    const p = S.draftPreview;
    if (!p) return;
    let x = 0;
    p.durations.forEach((d, i) => {
      const fw = (d / p._total) * w;
      const rgb = p._rgb[i];
      // the average color of the frame, so the strip reads like a film
      let r = 0, g = 0, b = 0;
      const n = rgb.length / 3;
      for (let j = 0; j < rgb.length; j += 3) { r += rgb[j]; g += rgb[j + 1]; b += rgb[j + 2]; }
      ctx.fillStyle = `rgb(${r / n},${g / n},${b / n})`;
      ctx.globalAlpha = 0.55;
      ctx.fillRect(x, 0, fw, h);
      ctx.globalAlpha = 1;
      if (fw > 3 && i > 0) {
        ctx.fillStyle = "rgba(0,0,0,0.55)";
        ctx.fillRect(x, 0, Math.max(1, devicePixelRatio), h);
      }
      x += fw;
    });
  }

  function bindStage() {
    $("#playBtn").addEventListener("click", () => setPlaying(!S.playing));
    $("#prevFrame").addEventListener("click", () => stepFrame(-1));
    $("#nextFrame").addEventListener("click", () => stepFrame(1));
    const seek = (e) => {
      const p = S.draftPreview;
      if (!p) return;
      const rect = $("#timeline").getBoundingClientRect();
      const t = Math.max(0, Math.min(0.9999, (e.clientX - rect.left) / rect.width)) * p._total;
      setPlaying(false);
      S.pausedAt = t;
      S.stageFrame = -1;
    };
    let scrubbing = false;
    $("#timeline").addEventListener("pointerdown", (e) => { scrubbing = true; $("#timeline").setPointerCapture(e.pointerId); seek(e); });
    $("#timeline").addEventListener("pointermove", (e) => { if (scrubbing) seek(e); });
    $("#timeline").addEventListener("pointerup", () => { scrubbing = false; });
    new ResizeObserver(sizeMatrix).observe($(".device-wrap"));

    $("#showNowBtn").addEventListener("click", showNow);
    $("#addToPlaylistBtn").addEventListener("click", () => addToPlaylist(S.selected));
    $("#exportBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      $("#exportMenu").hidden = !$("#exportMenu").hidden;
    });
    $$("#exportMenu button").forEach((b) => b.addEventListener("click", async () => {
      $("#exportMenu").hidden = true;
      if (!S.selected) return;
      await flushSave();
      const path = await call("export_item", S.selected, Number(b.dataset.scale));
      if (path) toast("ok", `GIF salvo em ${path}`);
    }));
    document.addEventListener("click", () => { $("#exportMenu").hidden = true; });

    document.addEventListener("keydown", (e) => {
      if (e.target.closest("input, textarea") || !$("#modal").hidden) return;
      if (e.key === "Escape") closeDrawer();
      if (window.KPModes && KPModes.page !== "gifs") return;
      if (e.code === "Space") { e.preventDefault(); setPlaying(!S.playing); }
      if (e.key === "ArrowLeft") stepFrame(-1);
      if (e.key === "ArrowRight") stepFrame(1);
    });
  }

  async function showNow() {
    if (!S.selected || S.busy) return;
    if (!connected()) { openDrawer(); toast("info", "Conecte a tela primeiro"); return; }
    await flushSave();
    setBusy(true);
    try {
      const result = await call("show_now", S.selected);
      setPaused(true);
      toast("ok", `Na tela em ${fmt(result.seconds)} s. A playlist ficou pausada: clique em Enviar playlist para voltar a ela.`, 6000);
    } catch (_) { /* toast shown */ } finally {
      setBusy(false);
      setProgress({ finished: true });
    }
  }

  // ---------- playlist ----------

  const LIVE_ENTRIES = { clock: ["clock", "Relógio"], weather: ["cloud", "Clima"], pet: ["fox", "Bichinho"], sound: ["mic", "Som"], monitor: ["gauge", "Monitor"], spotify: ["music", "Spotify"], gamer: ["gamepad", "Jogo"] };

  function slotStatus(index) {
    const entry = S.playlist[index];
    const known = S.deviceSlots[String(index)];
    if (!connected()) return null;
    if (!entry) return known ? "pending" : null;
    if (entry.live) return known ? "pending" : "synced";  // its device slot has to be empty
    const p = S.previews[entry.item];
    if (!p) return "pending";
    return known === `${p.fingerprint}:${entry.time}` ? "synced" : "pending";
  }

  function renderPlaylist() {
    const box = $("#slots");
    if (!box.children.length) {
      for (let i = 0; i < 12; i++) {
        const slot = document.createElement("div");
        slot.className = "slot";
        slot.dataset.slot = i;
        box.appendChild(slot);
        bindSlotDrop(slot);
      }
    }
    let pending = 0, filled = 0;
    $$(".slot", box).forEach((slot) => {
      const i = Number(slot.dataset.slot);
      const entry = S.playlist[i];
      const live = entry && LIVE_ENTRIES[entry.live];
      const item = entry && entry.item && itemById(entry.item);
      const status = slotStatus(i);
      if (status === "pending") pending++;
      if (item || live) filled++;
      const key = live ? `live|${entry.live}|${entry.time}|${status}` : item ? `${item.id}|${item.name}|${entry.time}|${entry.loops}|${status}` : `empty|${status}`;
      if (slot._key === key) return;
      slot._key = key;
      slot.classList.toggle("filled", !!(item || live));
      slot.classList.toggle("live", !!live);
      const num = String(i + 1).padStart(2, "0");
      const dot = status ? `<span class="slot-state ${status}" title="${status === "synced" ? "Já está na tela" : "Falta enviar"}"></span>` : "";
      if (live) {
        slot.innerHTML = `
          <div class="slot-num">${num}${dot}</div>
          <div class="slot-live" draggable="true" title="Mostrado pelo app na vez dele. Com o app fechado, a tela pula esta posição.">${icon(live[0])}<small>Ao vivo</small></div>
          <div class="slot-name">${live[1]}</div>
          <button type="button" class="slot-time">${icon("clock")}${secondsLabel(entry.time)}</button>
          <button type="button" class="slot-remove" title="Tirar da playlist">${icon("x")}</button>`;
        slot._canvas = null;
        const handle = $(".slot-live", slot);
        handle.addEventListener("dragstart", (e) => {
          e.dataTransfer.setData("application/x-kp-slot", String(i));
          e.dataTransfer.effectAllowed = "move";
          slot.classList.add("dragging");
        });
        handle.addEventListener("dragend", () => slot.classList.remove("dragging"));
        $(".slot-time", slot).addEventListener("click", (e) => openTimePicker(e.currentTarget, i));
        $(".slot-remove", slot).addEventListener("click", () => setSlot(i, null));
        return;
      }
      if (!item) {
        slot.innerHTML = `<div class="slot-num">${num}${dot}</div><button type="button" class="slot-empty" title="Pôr um GIF, o relógio ou o clima aqui">${icon("plus")}</button>`;
        $(".slot-empty", slot).addEventListener("click", (e) => openAddMenu(e.currentTarget, i));
        slot._canvas = null;
        return;
      }
      slot.innerHTML = `
        <div class="slot-num">${num}${dot}</div>
        <canvas draggable="true"></canvas>
        <div class="slot-name" data-i18n-skip title="${esc(item.name)}">${esc(item.name)}</div>
        <button type="button" class="slot-time" title="${entry.loops ? `${entry.loops} ${entry.loops > 1 ? "voltas" : "volta"}, ${entry.time} s` : ""}">${icon(entry.loops ? "refresh" : "clock")}${timeLabel(entry)}</button>
        <button type="button" class="slot-remove" title="Tirar da playlist">${icon("x")}</button>`;
      slot._canvas = $("canvas", slot);
      slot._frame = -1;
      slot._canvas.addEventListener("dragstart", (e) => {
        e.dataTransfer.setData("application/x-kp-slot", String(i));
        e.dataTransfer.effectAllowed = "move";
        slot.classList.add("dragging");
      });
      slot._canvas.addEventListener("dragend", () => slot.classList.remove("dragging"));
      slot._canvas.addEventListener("click", () => select(item.id));
      $(".slot-time", slot).addEventListener("click", (e) => openTimePicker(e.currentTarget, i));
      $(".slot-remove", slot).addEventListener("click", () => setSlot(i, null));
    });

    const state = $("#syncState");
    if (!connected()) {
      state.className = "sync-state";
      state.innerHTML = `${icon("bt")}Conecte a tela para enviar`;
    } else if (S.live && (S.live.pinned || S.live.showing)) {
      state.className = "sync-state ok";
      state.innerHTML = `${icon("live")}Ao vivo${S.live.pinned ? "" : " agora"}: ${esc(S.live.label)}`;
      state.title = S.live.pinned ? "Clique em Enviar playlist para voltar a ela" : "Volta para os GIFs sozinho";
    } else if (S.paused) {
      state.className = "sync-state pending";
      state.innerHTML = `${icon("pause-circle")}Pausada: outra coisa está na tela`;
      state.title = "Clique em Enviar playlist para voltar a ela";
    } else if (pending) {
      state.className = "sync-state pending";
      state.innerHTML = `${icon("refresh")}${pending} ${pending === 1 ? "mudança" : "mudanças"} para enviar`;
    } else {
      state.className = "sync-state ok";
      state.innerHTML = filled ? `${icon("check")}Tudo na tela` : `${icon("check")}Tela sem playlist`;
    }
    $("#clearPlaylistBtn").disabled = !filled;
  }

  function setPaused(paused) {
    S.paused = paused;
    renderPlaylist();
  }

  function bindSlotDrop(slot) {
    slot.addEventListener("dragover", (e) => {
      const types = e.dataTransfer.types;
      if (types.includes("application/x-kp-item") || types.includes("application/x-kp-slot")) {
        e.preventDefault();
        slot.classList.add("drop-target");
      }
    });
    slot.addEventListener("dragleave", () => slot.classList.remove("drop-target"));
    slot.addEventListener("drop", (e) => {
      slot.classList.remove("drop-target");
      const i = Number(slot.dataset.slot);
      const itemId = e.dataTransfer.getData("application/x-kp-item");
      const from = e.dataTransfer.getData("application/x-kp-slot");
      if (itemId) {
        e.preventDefault();
        setSlot(i, { item: itemId, time: S.playlist[i]?.time || 10 });
      } else if (from !== "") {
        e.preventDefault();
        const j = Number(from);
        if (j === i) return;
        const next = S.playlist.slice();
        [next[i], next[j]] = [next[j], next[i]];
        savePlaylist(next);
      }
    });
  }

  function setSlot(index, entry) {
    const next = S.playlist.slice();
    next[index] = entry;
    savePlaylist(next);
  }

  function addToPlaylist(id, extra) {
    if (!id) return false;
    const index = S.playlist.findIndex((entry) => !entry);
    if (index < 0) { toast("info", "A playlist está cheia (12 slots). Tire um item para abrir espaço."); return false; }
    setSlot(index, { item: id, time: 10, ...(extra || {}) });
    toast("ok", `Adicionado ao slot ${index + 1}`);
    return true;
  }

  /** Puts the clock or the weather in a playlist position (the first free one without an index). */
  function addLive(kind, index) {
    if (kind === "weather" && !S.settings.weatherPlace) { toast("info", "Escolha o lugar na página Clima primeiro"); return false; }
    if (index === undefined) index = S.playlist.findIndex((entry) => !entry);
    if (index < 0) { toast("info", "A playlist está cheia (12 slots). Tire um item para abrir espaço."); return false; }
    setSlot(index, { live: kind, time: 30 });
    toast("ok", `${LIVE_ENTRIES[kind][1]} no slot ${index + 1}. Ajuste o tempo no relógio do slot.`);
    return true;
  }

  function openAddMenu(anchor, index) {
    const pop = $("#addPopover");
    const selected = S.selected && itemById(S.selected);
    const place = S.settings.weatherPlace;
    const rows = [
      ["gif", "film", "GIF selecionado", selected ? selected.name : "Selecione um na biblioteca, ou arraste um para cá", !selected],
      ["clock", "clock", "Relógio ao vivo", "O escolhido na página Relógio", false],
      ["weather", "cloud", "Clima ao vivo", place ? (place.name || place.query) : "Escolha o lugar na página Clima", !place],
      ["pet", "fox", "Bichinho ao vivo", "O da página Bichinho", false],
      ["monitor", "gauge", "Monitor ao vivo", "Uso e temperatura do aparelho", false],
      ["spotify", "music", "Spotify ao vivo", "A música que está tocando", false],
      ["gamer", "gamepad", "Jogo ao vivo", "FPS e sensores enquanto você joga", false],
    ];
    pop.innerHTML = rows.map(([kind, ic, name, sub, off]) =>
      `<button type="button" data-kind="${kind}" ${off ? "disabled" : ""}>${icon(ic)}<span><b>${name}</b><small${kind === "gif" && selected ? " data-i18n-skip" : ""}>${esc(sub)}</small></span></button>`).join("");
    pop.hidden = false;
    const rect = anchor.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(window.innerWidth - pop.offsetWidth - 8, rect.left))}px`;
    pop.style.top = `${rect.top - pop.offsetHeight - 6}px`;
    $$("button[data-kind]", pop).forEach((b) => b.addEventListener("click", () => {
      pop.hidden = true;
      if (b.dataset.kind === "gif") setSlot(index, { item: S.selected, time: S.playlist[index]?.time || 10 });
      else addLive(b.dataset.kind, index);
    }));
    setTimeout(() => document.addEventListener("pointerdown", function close(e) {
      if (!pop.contains(e.target)) { pop.hidden = true; document.removeEventListener("pointerdown", close); }
    }), 0);
  }

  async function savePlaylist(next) {
    S.playlist = next;
    renderPlaylist();
    renderLibrary();
    try {
      S.playlist = await call("set_playlist", next);
      renderPlaylist();
    } catch (_) { /* toast shown */ }
  }

  function openTimePicker(anchor, index) {
    const pop = $("#timePopover");
    const entry = S.playlist[index] || {};
    const current = entry.loops ? null : entry.time;
    const loop = entry.item ? loopSeconds(entry.item) : null;
    // an animation (scrolling text, a GIF) can be counted in plays instead of seconds
    const plays = loop ? `<div class="pop-label">Voltas <small>1 volta = ${fmt(loop)} s</small></div>` +
      LOOPS.map((n) => `<button type="button" data-loops="${n}" class="${n === entry.loops ? "active" : ""}">${n}×</button>`).join("") +
      `<div class="pop-label">Segundos</div>` : "";
    pop.innerHTML = plays + TIMES.map(([s, label]) => `<button type="button" data-s="${s}" class="${s === current ? "active" : ""}">${label}</button>`).join("") +
      `<div class="custom"><input type="number" min="1" max="3600" placeholder="segundos" value="${current && !TIMES.some(([s]) => s === current) ? current : ""}"><button type="button">OK</button></div>` +
      `<label class="all"><input type="checkbox"> Usar em todos os slots</label>`;
    const rect = anchor.getBoundingClientRect();
    pop.hidden = false;
    pop.style.left = `${Math.min(window.innerWidth - 190, rect.left)}px`;
    pop.style.top = `${rect.top - pop.offsetHeight - 6}px`;
    const apply = (seconds) => {
      pop.hidden = true;
      if (!seconds || seconds < 1) return;
      const time = Math.min(3600, Math.round(seconds));
      const seconded = (e) => { const { loops, ...rest } = e; return { ...rest, time }; };
      if ($(".all input", pop).checked) savePlaylist(S.playlist.map((e) => (e ? seconded(e) : e)));
      else setSlot(index, seconded(S.playlist[index]));
    };
    $$("button[data-s]", pop).forEach((b) => b.addEventListener("click", () => apply(Number(b.dataset.s))));
    $$("button[data-loops]", pop).forEach((b) => b.addEventListener("click", () => {
      pop.hidden = true;
      const loops = Number(b.dataset.loops);
      // "every slot" gives the plays to every animation; still pictures and live screens keep their seconds
      if ($(".all input", pop).checked) savePlaylist(S.playlist.map((e) => (e && e.item && loopSeconds(e.item) ? { ...e, loops } : e)));
      else setSlot(index, { ...S.playlist[index], loops });
    }));
    const input = $("input", pop);
    $(".custom button", pop).addEventListener("click", () => apply(Number(input.value)));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") apply(Number(input.value)); });
    setTimeout(() => document.addEventListener("pointerdown", function close(e) {
      if (!pop.contains(e.target)) { pop.hidden = true; document.removeEventListener("pointerdown", close); }
    }), 0);
  }

  async function syncPlaylist(force) {
    if (S.busy) return;
    if (!connected()) { openDrawer(); toast("info", "Conecte a tela primeiro"); return; }
    await flushSave();
    const empty = !S.playlist.some(Boolean);  // live screens alone just play: nothing on the display is erased
    if (empty) {
      const ok = await confirmDialog("Apagar a playlist da tela?", "A playlist não tem GIFs. Enviar vai apagar os GIFs guardados na tela, e eles não voltam.", "Apagar da tela", true);
      if (!ok) return;
    }
    setBusy(true);
    try {
      const r = await call("sync_playlist", !!force, empty);
      S.deviceSlots = r.deviceSlots || {};
      S.paused = false;
      const kept = r.items - r.sent;
      let text;
      if (!r.items) text = r.live ? "Playlist na tela: as telas ao vivo rodam com o app aberto" : "A tela ficou sem playlist";
      else if (!r.sent) text = "Tudo já estava na tela. A playlist voltou a tocar.";
      else text = `Playlist na tela: ${r.sent} enviado${r.sent > 1 ? "s" : ""}${kept ? `, ${kept} já estava${kept > 1 ? "m" : ""} lá` : ""}`;
      toast("ok", text);
    } catch (_) { /* toast shown */ } finally {
      setBusy(false);
      setProgress({ finished: true });
      renderPlaylist();
    }
  }

  async function refreshDeviceSlots() {
    try {
      const state = await window.pywebview.api.get_state();
      S.deviceSlots = state.deviceSlots || {};
      S.settings = state.settings;
      renderPlaylist();
      renderDevice();
    } catch (error) { console.warn(error); }
  }

  function bindPlaylist() {
    $("#syncBtn").addEventListener("click", () => syncPlaylist(false));
    $("#resyncBtn").addEventListener("click", () => syncPlaylist(true));
    $("#clearPlaylistBtn").addEventListener("click", async () => {
      const ok = await confirmDialog("Esvaziar a playlist?", "Os GIFs continuam na biblioteca. A tela só muda quando você clicar em Enviar playlist.", "Esvaziar", true);
      if (ok) savePlaylist(new Array(12).fill(null));
    });
  }

  // ---------- library events ----------

  function bindLibrary() {
    $("#search").addEventListener("input", renderLibrary);
    // ---------- the Models gallery ----------
    let modelsTimer = null;
    async function openModels() {
      $("#modelsModal").hidden = false;
      const body = $("#modelsBody");
      if (body.dataset.loading) return;  // opened again while it loads: the first call fills it
      if (!body.dataset.ready) {
        body.dataset.loading = "1";
        let list = null;
        try { list = await call("models"); } catch (_) { /* the toast says why */ } finally { delete body.dataset.loading; }
        if (!list) { $("#modelsModal").hidden = true; return; }
        const groups = [["fox", "Raposinha"], ["wolf", "Lobinho"], ["scene", "Cenas"]];
        body.innerHTML = groups.map(([g, title]) => `<h4>${title}</h4><div class="models-grid">${
          list.filter((m) => m.group === g).map((m) => `<button type="button" class="model-card" data-id="${m.id}" data-name="${m.name}" title="${m.name}"><canvas width="32" height="32"></canvas><span>${m.name}</span></button>`).join("")
        }</div>`).join("");
        body._models = list.map((m) => {
          const card = body.querySelector(`[data-id="${m.id}"]`);
          const ctx = card.querySelector("canvas").getContext("2d");
          const frames = m.preview.frames.map((b64) => {
            const raw = atob(b64), data = ctx.createImageData(32, 32);
            for (let i = 0, j = 0; i < raw.length; i += 3, j += 4) {
              data.data[j] = raw.charCodeAt(i); data.data[j + 1] = raw.charCodeAt(i + 1); data.data[j + 2] = raw.charCodeAt(i + 2); data.data[j + 3] = 255;
            }
            return data;
          });
          return { ctx, frames, durations: m.preview.durations, index: 0, next: 0 };
        });
        body.addEventListener("click", async (e) => {
          const card = e.target.closest(".model-card");
          if (!card) return;
          const item = await call("add_model", card.dataset.id);
          if (item) {
            card.classList.add("added");
            S.items = [item].concat(S.items);
            afterImport(item, 1);
          }
        });
        body.dataset.ready = "1";
        if ($("#modelsModal").hidden) return;  // closed while it loaded
      }
      // the check mark follows the library: a model counts as added while an item with its name is there
      const names = new Set(S.items.map((i) => i.name));
      body.querySelectorAll(".model-card").forEach((card) => card.classList.toggle("added", names.has(card.dataset.name)));
      const tick = () => {
        const now = performance.now();
        for (const m of body._models || []) {
          if (now >= m.next) {
            m.ctx.putImageData(m.frames[m.index], 0, 0);
            m.next = now + (m.durations[m.index] || 100);
            m.index = (m.index + 1) % m.frames.length;
          }
        }
        modelsTimer = requestAnimationFrame(tick);
      };
      cancelAnimationFrame(modelsTimer);
      tick();
    }
    const closeModels = () => { $("#modelsModal").hidden = true; cancelAnimationFrame(modelsTimer); };
    $("#modelsBtn").addEventListener("click", openModels);
    $("#modelsClose").addEventListener("click", closeModels);
    $("#modelsModal").addEventListener("click", (e) => { if (e.target.id === "modelsModal") closeModels(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#modelsModal").hidden) closeModels(); });

    $("#importBtn").addEventListener("click", async () => {
      const items = await call("import_files");
      if (items && items.length) {
        S.items = items.concat(S.items);
        afterImport(items[0], items.length);
      }
    });
    const grid = $("#libraryGrid");
    grid.addEventListener("click", async (e) => {
      const card = e.target.closest(".card");
      if (!card) return;
      const id = card.dataset.id;
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (act === "dup") {
        await flushSave();
        const copy = await call("duplicate_item", id);
        S.items.unshift(copy);
        renderLibrary();
        loadPreviews();
        select(copy.id);
      } else if (act === "del") {
        const item = itemById(id);
        const inPlaylist = S.playlist.some((entry) => entry && entry.item === id);
        const ok = await confirmDialog(`Excluir ${item.name}?`,
          (inPlaylist ? "Ele também sai da playlist. " : "") + "O arquivo vai para a lixeira do app, na pasta de dados.", "Excluir");
        if (!ok) return;
        const result = await call("delete_item", id);
        S.items = S.items.filter((it) => it.id !== id);
        delete S.previews[id];
        S.playlist = result.playlist;
        if (S.selected === id) clearSelection();
        renderLibrary();
        renderPlaylist();
      } else {
        select(id);
      }
    });
    grid.addEventListener("dragstart", (e) => {
      const card = e.target.closest(".card");
      if (!card) return;
      e.dataTransfer.setData("application/x-kp-item", card.dataset.id);
      e.dataTransfer.effectAllowed = "copy";
    });

    // files from Explorer
    let depth = 0;
    const isFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types).includes("Files");
    window.addEventListener("dragenter", (e) => { if (isFiles(e)) { depth++; $("#dropOverlay").hidden = false; } });
    window.addEventListener("dragleave", (e) => { if (isFiles(e) && --depth <= 0) { depth = 0; $("#dropOverlay").hidden = true; } });
    window.addEventListener("dragover", (e) => { if (isFiles(e)) e.preventDefault(); });
    window.addEventListener("drop", (e) => {
      if (!isFiles(e)) return;
      e.preventDefault();
      depth = 0;
      $("#dropOverlay").hidden = true;
      importDropped(e.dataTransfer.files);
    });
  }

  // ---------- device drawer ----------

  function openDrawer() {
    $("#drawer").classList.add("open");
    $("#scrim").hidden = false;
    renderDevice();
    if (!connected() && S.scanResults === null && !S.scanning) scan();
  }

  function closeDrawer() {
    $("#drawer").classList.remove("open");
    $("#settingsDrawer").classList.remove("open");
    $("#scrim").hidden = true;
  }

  // ---------- settings drawer ----------

  // ---------- browser remote ----------

  async function refreshRemote() {
    if (document.documentElement.classList.contains("remote")) return;
    let info;
    try { info = await window.pywebview.api.remote_info(); } catch (_) { return; }
    renderRemote(info);
  }

  function renderRemote(info) {
    S.remote = info;
    const on = !!(info && info.enabled && info.running);
    $("#remoteToggle").classList.toggle("on", on);
    $("#remoteCard").hidden = !on;
    $("#remoteActions").hidden = !on;
    if (!on) return;
    $("#remoteQr").innerHTML = info.qr || ""; // drawn by the app itself (segno), not user content
    $("#remoteUrl").textContent = (info.urls && info.urls[0]) || "";
    $("#remoteCode").textContent = `${info.code.slice(0, 3)} ${info.code.slice(3)}`;
    $("#remoteBrowsers").textContent = info.browsers ? `Navegadores conectados: ${info.browsers}` : "Nenhum navegador conectado";
  }

  function bindRemote() {
    $("#remoteToggle").addEventListener("click", async () => {
      const on = !$("#remoteToggle").classList.contains("on");
      try { renderRemote(await call("set_remote", on)); } catch (_) { /* toast */ }
    });
    $("#remoteNewCode").addEventListener("click", async () => {
      const ok = await confirmDialog("Gerar um código novo?", "Todos os navegadores conectados saem e precisam do código novo.", "Gerar");
      if (!ok) return;
      try { renderRemote(await call("new_remote_code")); } catch (_) { /* toast */ }
    });
    $("#remoteCopy").addEventListener("click", async () => {
      if (!S.remote || !S.remote.link) return;
      try {
        await navigator.clipboard.writeText(S.remote.link);
        toast("ok", "Link copiado. Ele já leva o código.");
      } catch (_) {
        toast("error", "Não consegui copiar o link");
      }
    });
  }

  function openSettings() {
    $("#drawer").classList.remove("open");
    $("#settingsDrawer").classList.add("open");
    $("#scrim").hidden = false;
    renderSettings();
    refreshRemote();
    window.KPModes?.onSettings?.();
  }

  /** Linux has no Windows to name: the settings and hints that mention it say "the system" there. */
  const LINUX_TEXT = {
    "#autostartLabel": "Iniciar com o sistema",
    "#startHiddenHint": "Ao iniciar com o sistema, fica só o ícone na bandeja",
    "#followMonitorHint": "Quando o sistema desliga o monitor, a tela apaga também e volta quando ele acende",
    "#pairingNote": "A tela usa Bluetooth LE, então não precisa parear no sistema. Só uma conexão por vez: feche o app iDotMatrix do celular antes de conectar.",
    "#spotifyHint": "Lê o que o Spotify deste aparelho está tocando, pelo app dele ou pelo plugin Deckify: não precisa de conta nem de login aqui. A capa vem do servidor de imagens do Spotify.",
    "#gamerRowsHint": "Escolha até 3. No PS5, a bateria é a do controle.",
    "#gamerGamesHint": "Os jogos da Steam são reconhecidos sozinhos. Aqui entram outros programas, pelo nome.",
  };
  const LINUX_PLACEHOLDERS = { "#gamerGames": "Nome do programa, separados por vírgula, ex.: retroarch" };

  /** Wayland never tells a window it was minimized, so there it stays in the taskbar: closing works like Telegram's. */
  const WAYLAND_TEXT = {
    "#minimizeTrayHint": "No Wayland o sistema não avisa o app ao minimizar, então a janela fica na barra. Use Fechar para a bandeja",
  };

  function platformTexts(app) {
    if (app.platform !== "linux") return;
    const texts = app.wayland ? { ...LINUX_TEXT, ...WAYLAND_TEXT } : LINUX_TEXT;
    for (const [sel, text] of Object.entries(texts)) {
      const el = $(sel);
      if (el && el.dataset.platformText !== text) {
        el.dataset.platformText = text;
        el.textContent = text;
      }
    }
    for (const [sel, text] of Object.entries(LINUX_PLACEHOLDERS)) {
      const el = $(sel);
      if (el && el.dataset.platformText !== text) {
        el.dataset.platformText = text;
        el.placeholder = text;
      }
    }
  }

  function renderSettings() {
    const app = S.app || {};
    const set = S.settings;
    const auto = $("#autostartToggle");
    auto.classList.toggle("on", !!app.autostart);
    auto.disabled = !app.canAutostart;
    $("#autostartHint").textContent = app.canAutostart ? "Abre sozinho quando você entra no PC" : "Só no app instalado";
    $("#startHiddenToggle").classList.toggle("on", set.startHidden !== false);
    $("#startHiddenToggle").disabled = !app.autostart;
    $("#minimizeTrayToggle").classList.toggle("on", !!set.minimizeToTray);
    $("#closeTrayToggle").classList.toggle("on", !!set.closeToTray);
    $$("#langPick button").forEach((b) => b.classList.toggle("active", b.dataset.value === (set.language || "pt-BR")));
    $("#appVersion").textContent = app.version || "";
  }

  function bindSettings() {
    bindRemote();
    $("#settingsBtn").addEventListener("click", openSettings);
    $("#settingsClose").addEventListener("click", closeDrawer);
    $("#autostartToggle").addEventListener("click", async () => {
      const on = !$("#autostartToggle").classList.contains("on");
      try { S.app = await call("set_autostart", on); } catch (_) { /* toast */ }
      renderSettings();
    });
    const pref = (id, key, fallback) => $(id).addEventListener("click", async () => {
      const on = !(S.settings[key] ?? fallback);
      try { S.settings = await call("set_setting", key, on); } catch (_) { /* toast */ }
      renderSettings();
    });
    pref("#startHiddenToggle", "startHidden", true);
    pref("#minimizeTrayToggle", "minimizeToTray", false);
    pref("#closeTrayToggle", "closeToTray", false);
    $$("#langPick button").forEach((b) => b.addEventListener("click", async () => {
      try { S.settings = await call("set_setting", "language", b.dataset.value); } catch (_) { return; }
      window.KPI18n?.use(b.dataset.value);
      renderSettings();
      window.KPModes?.onLang?.();
    }));
    $("#openDataBtn").addEventListener("click", () => call("open_data_folder").catch(() => {}));
    $("#quitBtn").addEventListener("click", async () => {
      const ok = await confirmDialog("Sair do Kitsune Pixel?", "A tela continua com a playlist. Relógio e clima ao vivo param até você abrir o app de novo.", "Sair");
      if (ok) call("quit_app").catch(() => {});
    });
  }

  function showPower(on, connected) {
    $("#powerToggle").classList.toggle("on", on);
    const btn = $("#topPower");
    btn.classList.toggle("on", on);
    btn.disabled = !connected;
    btn.title = !connected ? "Conecte a tela para ligar ou apagar" : on ? "Apagar a tela" : "Acender a tela";
  }

  function renderDevice() {
    const d = S.device;
    const remembered = S.settings.deviceAddress;
    const name = d.name || S.settings.deviceName || remembered || "Nenhuma tela";
    const states = { connected: "Conectada", connecting: "Conectando...", reconnecting: "Reconectando...", disconnected: "Desconectada" };
    $("#deviceDot").className = `status-dot ${d.state}`;
    $("#deviceChipName").textContent = remembered || d.address ? name : "Nenhuma tela";
    $("#deviceChipState").textContent = d.state === "connected" && d.info
      ? `Conectada · ${d.info.width}×${d.info.height}`
      : d.state === "disconnected" ? (remembered ? "Desconectada · clique para conectar" : "Clique para conectar") : states[d.state];
    // a narrow window shows only the dot and the icon, so the name and state go in the tooltip
    $("#deviceChip").title = `${$("#deviceChipName").textContent} · ${$("#deviceChipState").textContent}`;

    $("#deviceCard").classList.toggle("connected", d.state === "connected");
    $("#dcName").textContent = remembered || d.address ? name : "Nenhuma tela";
    $("#dcState").textContent = remembered || d.address ? states[d.state] : "Procure uma tela abaixo";
    const info = d.info || {};
    const rows = [];
    if (d.address || remembered) rows.push(["Endereço", d.address || remembered]);
    if (info.width) rows.push(["Tamanho", `${info.width} × ${info.height} LEDs`]);
    if (info.firmware) rows.push(["Firmware", info.firmware]);
    $("#dcDetails").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");

    const actions = $("#dcActions");
    actions.innerHTML = "";
    const addBtn = (label, iconName, cls, fn) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `btn ${cls}`;
      b.innerHTML = `${icon(iconName)}${label}`;
      b.addEventListener("click", fn);
      actions.appendChild(b);
      return b;
    };
    if (d.state === "connected") {
      addBtn("Desconectar", "unlink", "", () => call("disconnect"));
    } else if (remembered && d.state === "disconnected") {
      addBtn("Conectar", "bt", "btn-accent", () => connectTo(remembered, S.settings.deviceName));
    }
    if (remembered && d.state !== "connecting") {
      addBtn("Esquecer", "trash", "btn-ghost", async () => {
        const ok = await confirmDialog("Esquecer esta tela?", "O app para de conectar nela ao abrir. Os GIFs guardados na tela continuam lá.", "Esquecer");
        if (!ok) return;
        await call("forget_device");
        S.settings.deviceAddress = S.settings.deviceName = null;
        S.deviceSlots = {};
        renderDevice();
        renderPlaylist();
      });
    }

    $("#controlsSection").hidden = d.state !== "connected";
    const slider = $("#brightnessSlider");
    if (document.activeElement !== slider) slider.value = S.settings.brightness ?? 100;
    slider.disabled = d.state !== "connected";
    $("#topBright").classList.toggle("off", slider.disabled);
    $("#topBright").title = slider.disabled ? "Conecte a tela para mudar o brilho" : "Brilho da tela";
    paintSlider(slider);
    $("#brightnessOut").textContent = `${slider.value}%`;
    for (const key of ["screenContrast", "screenSaturation"]) {
      const input = $(`#${key}`);
      if (document.activeElement !== input) input.value = S.settings[key] ?? 1;
      paintSlider(input);
      $(`#${key}Out`).textContent = `${Math.round(input.value * 100)}%`;
    }
    const gammaInput = $("#ledGamma");
    if (document.activeElement !== gammaInput) gammaInput.value = S.settings.ledGamma ?? 2.2;
    paintSlider(gammaInput);
    $("#ledGammaOut").textContent = fmt(gammaInput.value, 2);
    $("#ledGammaField").hidden = S.settings.ledCorrection === false;
    showPower(info.screenOn !== false, d.state === "connected");
    $("#flipToggle").classList.toggle("on", !!S.settings.flipped);
    $("#followMonitorToggle").classList.toggle("on", S.settings.followMonitor !== false);
    $("#autoConnectToggle").classList.toggle("on", S.settings.autoConnect !== false);
    $$("#ledStyle button").forEach((b) => b.classList.toggle("active", b.dataset.value === (S.settings.ledStyle || "round")));
    renderScan();
  }

  function renderScan() {
    const list = $("#scanList");
    $("#scanBtn").disabled = S.scanning || S.device.state === "connecting";
    if (S.scanning) {
      list.innerHTML = `<div class="scanning"><span class="radar"></span>Procurando telas por perto...</div>`;
      return;
    }
    if (S.scanResults === null) return;
    if (!S.scanResults.length) {
      list.innerHTML = `<p class="hint">Nenhuma tela encontrada. Confira se ela está ligada, perto do PC e desconectada do app do celular.</p>`;
      return;
    }
    list.innerHTML = "";
    for (const dev of S.scanResults) {
      const level = dev.rssi > -60 ? 4 : dev.rssi > -70 ? 3 : dev.rssi > -80 ? 2 : 1;
      const isCurrent = S.device.address === dev.address && connected();
      const row = document.createElement("div");
      row.className = "scan-item";
      row.innerHTML = `
        <span class="bars" title="${dev.rssi} dBm">${[1, 2, 3, 4].map((n) => `<i class="${n <= level ? "on" : ""}"></i>`).join("")}</span>
        <b>${esc(dev.name)}<small>${esc(dev.address)}</small></b>
        <button type="button" class="btn ${isCurrent ? "" : "btn-accent"}" ${isCurrent || S.device.state === "connecting" ? "disabled" : ""}>${isCurrent ? "Conectada" : "Conectar"}</button>`;
      $("button", row).addEventListener("click", () => connectTo(dev.address, dev.name));
      list.appendChild(row);
    }
  }

  async function scan() {
    try {
      S.scanResults = await call("scan");
    } catch (_) {
      S.scanResults = null;
    }
    S.scanning = false;
    renderScan();
  }

  async function connectTo(address, name) {
    try {
      S.device = { ...S.device, state: "connecting", address, name };
      renderDevice();
      const snap = await call("connect", address, name);
      S.device = snap;
      S.settings.deviceAddress = address;
      S.settings.deviceName = name;
      renderDevice();
      toast("ok", `Conectado a ${name || address}`);
      refreshDeviceSlots();
    } catch (_) {
      S.device = { ...S.device, state: "disconnected" };
      renderDevice();
    }
  }

  function bindDrawer() {
    $("#deviceChip").addEventListener("click", openDrawer);
    $("#drawerClose").addEventListener("click", closeDrawer);
    $("#scrim").addEventListener("click", closeDrawer);
    $("#scanBtn").addEventListener("click", scan);
    const slider = $("#brightnessSlider");
    let brightTimer = null;
    slider.addEventListener("input", () => {
      paintSlider(slider);
      $("#brightnessOut").textContent = `${slider.value}%`;
      clearTimeout(brightTimer);
      brightTimer = setTimeout(async () => {
        try { S.settings.brightness = await call("set_brightness", Number(slider.value)); } catch (_) { /* toast */ }
      }, 220);
    });
    for (const key of ["screenContrast", "screenSaturation"]) {
      const input = $(`#${key}`);
      let timer = null;
      input.addEventListener("input", () => {
        paintSlider(input);
        $(`#${key}Out`).textContent = `${Math.round(input.value * 100)}%`;
        clearTimeout(timer);
        timer = setTimeout(async () => {
          try { S.settings = await call("set_setting", key, Number(input.value)); refreshRenders(); } catch (_) { /* toast */ }
        }, 300);
      });
      input.addEventListener("dblclick", () => { input.value = 1; input.dispatchEvent(new Event("input")); });
    }
    const gammaInput = $("#ledGamma");
    let gammaTimer = null;
    gammaInput.addEventListener("input", () => {
      paintSlider(gammaInput);
      $("#ledGammaOut").textContent = fmt(gammaInput.value, 2);
      clearTimeout(gammaTimer);
      gammaTimer = setTimeout(async () => {
        try { S.settings = await call("set_setting", "ledGamma", Number(gammaInput.value)); refreshRenders(); } catch (_) { /* toast */ }
      }, 300);
    });
    gammaInput.addEventListener("dblclick", () => { gammaInput.value = 2.2; gammaInput.dispatchEvent(new Event("input")); });
    const togglePower = async () => {
      const on = !$("#powerToggle").classList.contains("on");
      $("#topPower").disabled = true;
      try { await call("set_power", on); showPower(on, true); } catch (_) { /* toast */ }
      $("#topPower").disabled = false;
    };
    $("#powerToggle").addEventListener("click", togglePower);
    $("#topPower").addEventListener("click", togglePower);
    $("#followMonitorToggle").addEventListener("click", async () => {
      const on = !$("#followMonitorToggle").classList.contains("on");
      try { S.settings = await call("set_setting", "followMonitor", on); renderDevice(); } catch (_) { /* toast */ }
    });
    $("#flipToggle").addEventListener("click", async () => {
      const on = !$("#flipToggle").classList.contains("on");
      try { await call("set_flip", on); S.settings.flipped = on; $("#flipToggle").classList.toggle("on", on); } catch (_) { /* toast */ }
    });
    $("#syncTimeBtn").addEventListener("click", async () => {
      try { await call("sync_time"); toast("ok", "Relógio da tela acertado com o do PC"); } catch (_) { /* toast */ }
    });
    const birthday = () => ({ date: "", name: "", party: true, ...(S.settings.birthday || {}) });
    const renderBirthday = () => {
      const b = birthday();
      if (document.activeElement !== $("#bdayDate")) $("#bdayDate").value = b.date;
      if (document.activeElement !== $("#bdayName")) $("#bdayName").value = b.name;
      $("#bdayParty").classList.toggle("on", b.party !== false);
    };
    const setBirthday = async (change) => {
      try { S.settings.birthday = await call("set_birthday", change); } catch (_) { /* toast */ }
      renderBirthday();
    };
    $("#bdayDate").addEventListener("change", (e) => {
      const value = e.target.value.trim();
      const m = value.match(/^(\d{1,2})\/(\d{1,2})$/);
      const real = m && Number(m[2]) >= 1 && Number(m[2]) <= 12 && new Date(2024, Number(m[2]) - 1, Number(m[1])).getDate() === Number(m[1]);
      if (value && !real) { toast("info", "Use dia/mês, como 25/04"); renderBirthday(); return; }
      setBirthday({ date: value });
    });
    $("#bdayName").addEventListener("change", (e) => setBirthday({ name: e.target.value }));
    $("#bdayParty").addEventListener("click", () => setBirthday({ party: !$("#bdayParty").classList.contains("on") }));
    call("birthday_options").then((b) => { S.settings.birthday = b; renderBirthday(); }).catch(() => {});
    $("#autoConnectToggle").addEventListener("click", async () => {
      const on = !$("#autoConnectToggle").classList.contains("on");
      S.settings = await call("set_setting", "autoConnect", on);
      renderDevice();
    });
    $$("#ledStyle button").forEach((b) => b.addEventListener("click", async () => {
      S.settings = await call("set_setting", "ledStyle", b.dataset.value);
      S.stageFrame = -1;
      renderDevice();
    }));
  }

  // ---------- animation loop ----------

  const foxOpen = LED.foxRGB(false);
  const foxShut = LED.foxRGB(true);

  function idleFox(now, size) {
    const blink = now % 4200 > 3950;
    const src = blink ? foxShut : foxOpen;
    if (size === 16) return src;
    const scale = size / 16;
    const out = new Uint8ClampedArray(size * size * 3);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const j = (Math.floor(y / scale) * 16 + Math.floor(x / scale)) * 3;
        out.set([src[j] * 0.35, src[j + 1] * 0.35, src[j + 2] * 0.35], (y * size + x) * 3);
      }
    }
    return out;
  }

  let lastIdleKey = "";
  function tick(now) {
    if (window.KPModes && KPModes.page !== "gifs") {
      KPModes.tick(now);
      tickLogo(now);
      requestAnimationFrame(tick);
      return;
    }
    const matrix = $("#matrix");
    const style = S.settings.ledStyle || "round";
    const p = S.draftPreview;
    if (p && S.selected) {
      const t = currentTime(now);
      const f = LED.frameAt(p, t);
      if (f !== S.stageFrame) {
        S.stageFrame = f;
        LED.drawLeds(matrix, p._rgb[f], p.width, p.height, style);
        $("#frameCounter").textContent = `${f + 1} / ${p.durations.length}`;
      }
      const loop = ((t % p._total) + p._total) % p._total;
      $("#timelineHead").style.left = `${(loop / p._total) * 100}%`;
    } else {
      const blink = now % 4200 > 3950;
      const key = `${blink}|${style}|${matrix.width}|${S.panel[0]}`;
      if (key !== lastIdleKey || S.stageFrame !== -2) {
        lastIdleKey = key;
        S.stageFrame = -2;
        LED.drawLeds(matrix, idleFox(now, S.panel[0]), S.panel[0], S.panel[1], style);
        $("#frameCounter").textContent = "0 / 0";
      }
    }

    for (const card of $$("#libraryGrid .card")) {
      const preview = S.previews[card.dataset.id];
      if (!preview) continue;
      const f = LED.frameAt(preview, now);
      if (f !== card._frame) {
        card._frame = f;
        LED.drawPixels(card._canvas, preview._rgb[f], preview.width, preview.height);
      }
    }
    for (const slot of $$("#slots .slot")) {
      if (!slot._canvas) continue;
      const entry = S.playlist[Number(slot.dataset.slot)];
      const preview = entry && S.previews[entry.item];
      if (!preview) continue;
      const f = LED.frameAt(preview, now);
      if (f !== slot._frame) {
        slot._frame = f;
        LED.drawPixels(slot._canvas, preview._rgb[f], preview.width, preview.height);
      }
    }

    tickLogo(now);
    requestAnimationFrame(tick);
  }

  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  function tickLogo(now) {
    const pose = calm.matches ? "open" : LED.foxPose(now);
    for (const canvas of [$("#logo"), $("#deviceArt")]) {
      const shown = canvas.matches(":hover") ? "happy" : pose;
      if (canvas._pose === shown) continue;
      canvas._pose = shown;
      LED.drawFox(canvas, shown);
    }
  }

  // ---------- start ----------

  async function init() {
    bindControls();
    bindCropEditor();
    bindStage();
    bindPlaylist();
    bindLibrary();
    bindDrawer();
    bindSettings();
    const state = await window.pywebview.api.get_state();
    S.items = state.items;
    S.playlist = state.playlist;
    S.settings = state.settings;
    if (window.KPI18n && KPI18n.lang !== (S.settings.language || "pt-BR")) KPI18n.use(S.settings.language || "pt-BR");
    S.panel = state.panel;
    S.device = state.device;
    S.deviceSlots = state.deviceSlots || {};
    S.defaults = state.defaults;
    S.live = state.live || null;
    S.app = state.app || {};
    platformTexts(S.app);
    $("#panelLabel").textContent = `${S.panel[0]} × ${S.panel[1]}`;
    $("#inspector").classList.add("disabled");
    renderLibrary();
    renderPlaylist();
    renderDevice();
    sizeMatrix();
    loadPreviews();
    if (S.items.length) select(S.items[0].id);
    window.KPCore = {
      S, LED, call, toast, confirmDialog, openDrawer, paintSlider, setPaused, setProgress, connected, refreshRenders, addLive, addToPlaylist,
      async addItem() {
        S.items = await call("list_items");
        renderLibrary();
        loadPreviews();
      },
    };
    if (window.KPModes) {
      try { KPModes.init(); KPModes.onDevice(); } catch (error) { console.error(error); }
    }
    requestAnimationFrame(tick);
  }

  if (window.pywebview && window.pywebview.api) init();
  else window.addEventListener("pywebviewready", init, { once: true });
})();
