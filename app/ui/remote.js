/* Browser remote: stands in for pywebview's bridge when the interface is opened from a phone or another computer.
   Calls go to POST api/<name>; the events the app pushes arrive through Server-Sent Events. Only loaded when the
   app's remote server serves the page (it sets window.KP_REMOTE). */
(function () {
  "use strict";
  if (!window.KP_REMOTE) return;
  document.documentElement.classList.add("remote");

  // A window smaller than the app's own minimum but wider than a phone (Steam's browser on a Deck shows 854 x 494)
  // gets the desktop layout zoomed out, as it looks in the app window; phones keep their own layout (phone.css).
  const MIN_W = 1120, MIN_H = 720, PHONE_W = 760;
  function fit() {
    const root = document.documentElement, w = window.innerWidth, h = window.innerHeight;
    const zoom = w > PHONE_W && (w < MIN_W || h < MIN_H) ? Math.max(0.5, Math.min(w / MIN_W, h / MIN_H)) : 1;
    root.classList.toggle("fit", zoom < 1);
    if (zoom < 1) {
      root.style.zoom = String(zoom);
      root.style.setProperty("--vh", `${h / zoom / 100}px`);
      root.style.setProperty("--vw", `${w / zoom / 100}px`);
    } else {
      root.style.removeProperty("zoom");
      root.style.removeProperty("--vh");
      root.style.removeProperty("--vw");
    }
  }
  fit();
  window.addEventListener("resize", fit);
  // tells this browser's own changes apart from the others' in the "shared" event
  window.KP_CLIENT = "browser:" + Math.random().toString(36).slice(2, 12);

  async function post(name, args) {
    const response = await fetch(`api/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-KP": "1", "X-KP-Client": window.KP_CLIENT.slice(8) },
      body: JSON.stringify(args),
    });
    if (response.status === 401) {
      location.reload(); // signed out (a new code was made on the computer): back to the code page
      throw new Error("Entre de novo com o código");
    }
    let data = null;
    try { data = await response.json(); } catch (_) { /* not JSON */ }
    if (!response.ok) throw new Error((data && data.error) || `Erro ${response.status}`);
    return data ? data.result : null;
  }

  /** Lets the user choose files from the phone; resolves with [] when the picker is closed without a choice. */
  function pickFiles(multiple, accept) {
    return new Promise((resolve) => {
      const input = document.createElement("input");
      input.type = "file";
      input.accept = accept;
      input.multiple = multiple;
      input.style.display = "none";
      let done = false;
      const finish = (files) => { if (done) return; done = true; input.remove(); resolve(files); };
      input.addEventListener("change", () => finish([...input.files]));
      input.addEventListener("cancel", () => finish([]));
      document.body.appendChild(input);
      input.click();
    });
  }

  function readData(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }

  const IMAGES = "image/gif,image/png,image/jpeg,image/webp,image/bmp,.gif,.png,.jpg,.jpeg,.webp,.bmp";

  // the calls that open windows on the computer get a browser version
  const special = {
    async import_files() {
      const out = [];
      for (const file of await pickFiles(true, IMAGES)) out.push(await post("import_data", [file.name, await readData(file)]));
      return out;
    },
    async export_item(id, scale) {
      const gif = await post("export_data", [id, scale]);
      const link = document.createElement("a");
      link.href = `data:image/gif;base64,${gif.data}`;
      link.download = gif.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      return gif.name;
    },
    async pick_mascot() {
      const [file] = await pickFiles(false, IMAGES);
      return file ? post("set_mascot_data", [await readData(file)]) : null;
    },
  };

  window.pywebview = {
    api: new Proxy({}, { get: (_, name) => special[name] || ((...args) => post(String(name), args)) }),
  };

  const emit = (kind, payload) => { if (window.kp && window.kp.onEvent) window.kp.onEvent(kind, payload); };

  /** After the stream comes back (the phone slept, the app restarted), what happened meanwhile was missed. */
  async function catchUp() {
    try {
      const state = await post("get_state", []);
      emit("device", state.device);
      emit("slots", { deviceSlots: state.deviceSlots || {} });
      if (state.live) emit("live", state.live);
      emit("shared", { origin: null, items: state.items, playlist: state.playlist });
    } catch (error) { console.warn(error); }
  }

  function listen() {
    const source = new EventSource("events");
    let opened = false;
    source.onopen = () => {
      if (opened) catchUp();
      opened = true;
    };
    source.onerror = () => {
      // refused for good (signed out by a new code): the reload shows the code page. While the app is
      // off or out of reach the browser keeps retrying on its own.
      if (source.readyState === EventSource.CLOSED) setTimeout(() => location.reload(), 1500);
    };
    source.onmessage = (e) => {
      let event;
      try { event = JSON.parse(e.data); } catch (_) { return; }
      emit(event.kind, event.payload);
    };
  }

  // the nav scrolls sideways on a phone: keep the page just picked in view
  document.addEventListener("click", (e) => {
    const button = e.target.closest && e.target.closest("#nav button");
    if (button) button.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
  });

  const ready = () => {
    listen();
    window.dispatchEvent(new Event("pywebviewready"));
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready, { once: true });
  else ready();
})();
