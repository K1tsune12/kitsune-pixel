/* Drawing helpers: the LED panel, plain pixel thumbnails and the fox mascot. */
(function () {
  "use strict";

  const FOX = [
    "................",
    ".O............O.",
    ".OO..........OO.",
    ".OPO........OPO.",
    ".OPPOOOOOOOOPPO.",
    ".OOOOOOOOOOOOOO.",
    "OOOOOOOOOOOOOOOO",
    "OOOKKOOOOOOKKOOO",
    "OOOKKOOOOOOKKOOO",
    "WOOOOOOOOOOOOOOW",
    "WWOOOOOOOOOOOOWW",
    ".WWWOOOOOOOOWWW.",
    "..WWWWWKKWWWWW..",
    "...WWWWWWWWWW...",
    ".....WWWWWW.....",
    "................",
  ];
  const FOX_COLORS = { O: [255, 120, 30], P: [255, 110, 160], W: [255, 240, 225], K: [24, 12, 12] };

  /** The fox as RGB bytes, 16x16, optionally with closed eyes. */
  function foxRGB(blink) {
    const rows = FOX.slice();
    if (blink) {
      rows[7] = "OOOOOOOOOOOOOOOO";
      rows[8] = "OOKKKOOOOOOKKKOO";
    }
    const out = new Uint8ClampedArray(16 * 16 * 3);
    rows.forEach((row, y) => {
      for (let x = 0; x < 16; x++) {
        const c = FOX_COLORS[row[x]];
        if (c) out.set(c, (y * 16 + x) * 3);
      }
    });
    return out;
  }

  /** Decodes the base64 RGB frames of a preview once and keeps them on the object. */
  function decodePreview(preview) {
    if (!preview || preview._rgb) return preview;
    preview._rgb = preview.frames.map((b64) => {
      const bin = atob(b64);
      const arr = new Uint8ClampedArray(bin.length);
      for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
      return arr;
    });
    preview._total = preview.durations.reduce((a, b) => a + b, 0) || 1;
    return preview;
  }

  /** Which frame is visible at time t (ms) of the loop. */
  function frameAt(preview, t) {
    const total = preview._total;
    let rest = ((t % total) + total) % total;
    for (let i = 0; i < preview.durations.length; i++) {
      rest -= preview.durations[i];
      if (rest < 0) return i;
    }
    return preview.durations.length - 1;
  }

  function rgbToImageData(rgb, w, h) {
    const data = new ImageData(w, h);
    for (let i = 0, j = 0; i < w * h; i++, j += 3) {
      data.data[i * 4] = rgb[j];
      data.data[i * 4 + 1] = rgb[j + 1];
      data.data[i * 4 + 2] = rgb[j + 2];
      data.data[i * 4 + 3] = 255;
    }
    return data;
  }

  const scratch = document.createElement("canvas");
  const scratchCtx = scratch.getContext("2d");

  function toScratch(rgb, w, h) {
    if (scratch.width !== w || scratch.height !== h) {
      scratch.width = w;
      scratch.height = h;
    }
    scratchCtx.putImageData(rgbToImageData(rgb, w, h), 0, 0);
    return scratch;
  }

  /** Plain pixels, scaled with hard edges (library cards and playlist slots). */
  function drawPixels(canvas, rgb, w, h) {
    const ctx = canvas.getContext("2d");
    if (canvas.width !== w * 4) {
      canvas.width = w * 4;
      canvas.height = h * 4;
    }
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(toScratch(rgb, w, h), 0, 0, canvas.width, canvas.height);
  }

  /**
   * The big LED panel: a soft bloom of the image, then one LED per pixel. Dark pixels show as unlit LEDs, the way
   * the real panel looks.
   */
  function drawLeds(canvas, rgb, w, h, style) {
    const ctx = canvas.getContext("2d");
    const size = canvas.width;
    const cell = size / w;
    ctx.fillStyle = "#060509";
    ctx.fillRect(0, 0, size, canvas.height);
    if (!rgb) return;

    if (style === "flat") {
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(toScratch(rgb, w, h), 0, 0, size, cell * h);
      return;
    }

    const src = toScratch(rgb, w, h);
    ctx.save();
    ctx.filter = `blur(${Math.max(2, cell * 0.85)}px)`;
    ctx.globalAlpha = 0.55;
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(src, 0, 0, size, cell * h);
    ctx.restore();

    const radius = cell * 0.4;
    const square = style === "square";
    const pad = cell * 0.09;
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const j = (y * w + x) * 3;
        const r = rgb[j], g = rgb[j + 1], b = rgb[j + 2];
        const lum = Math.max(r, g, b);
        let fill;
        if (lum < 10) {
          fill = "#17141d";
        } else {
          // dim colors still light the LED a little, like the real panel
          const k = lum < 60 ? 0.55 + lum / 140 : 1;
          fill = `rgb(${Math.min(255, r * k + 14)},${Math.min(255, g * k + 14)},${Math.min(255, b * k + 14)})`;
        }
        ctx.fillStyle = fill;
        if (square) {
          ctx.fillRect(x * cell + pad, y * cell + pad, cell - pad * 2, cell - pad * 2);
        } else {
          ctx.beginPath();
          ctx.arc(x * cell + cell / 2, y * cell + cell / 2, radius, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }
  }

  window.LED = { foxRGB, decodePreview, frameAt, drawPixels, drawLeds, toScratch };
})();
