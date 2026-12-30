// A small map drawn on a canvas: no map library and nothing loaded from elsewhere.
// Drag to move, scroll or pinch to zoom, point at or tap a dot to read it.

const SQUEEZE = Math.cos((42.9 * Math.PI) / 180); // a degree of longitude is shorter than one of latitude
export const COLOURS = {
  page: "#0a0e1a", land: "#141c31", border: "#33405f", focus: "#c9d6ee", text: "#dfe6f3",
  ember: "#ff7d4d", amber: "#e8b93e", covered: "#46598a", station: "#a9d4ff",
};
const ROADS = { 1: ["#3b4a70", 1.6], 2: ["#2a3656", 1.1], 3: ["#1e2843", 0.7] };
const X = lon => lon * SQUEEZE, Y = lat => -lat;

export function createMap(box, basemap) {
  const canvas = document.createElement("canvas");
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  const buttons = document.createElement("div");
  buttons.className = "zoom";
  buttons.innerHTML = '<button type="button" aria-label="Zoom in">+</button>' +
    '<button type="button" aria-label="Zoom out">−</button>';
  box.append(canvas, tip, buttons);
  const ctx = canvas.getContext("2d");
  let view = null, state = null, home = null, width = 0, height = 0, queued = false, touched = false;

  const toScreen = (lon, lat) => [(X(lon) - view.x) * view.k + width / 2, (Y(lat) - view.y) * view.k + height / 2];
  const redraw = () => { if (!queued) { queued = true; requestAnimationFrame(draw); } };

  function fit() {
    if (!width || !home) return;
    const [w, s, e, n] = home;
    view = { x: (X(w) + X(e)) / 2, y: (Y(s) + Y(n)) / 2,
             k: 0.94 * Math.min(width / (X(e) - X(w)), height / (Y(s) - Y(n))) };
  }

  function path(ring) {
    ring.forEach((p, i) => {
      const [x, y] = toScreen(p[0], p[1]);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    });
  }

  function rings(feature) {
    const g = feature.geometry;
    return (g.type === "MultiPolygon" ? g.coordinates : [g.coordinates]).flat();
  }

  function draw() {
    queued = false;
    if (!state || !view) return;
    const ratio = window.devicePixelRatio || 1;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.fillStyle = COLOURS.page;
    ctx.fillRect(0, 0, width, height);

    ctx.fillStyle = COLOURS.land;
    ctx.strokeStyle = COLOURS.border;
    ctx.lineWidth = 1;
    for (const f of basemap.counties.features) {
      ctx.beginPath();
      for (const ring of rings(f)) { path(ring); ctx.closePath(); }
      ctx.fill();
      ctx.stroke();
    }
    const near = state.county !== null, zoomed = view.k > 300;
    for (const level of [3, 2, 1]) {
      if (level === 3 && !zoomed) continue;
      ctx.beginPath();
      for (const [c, line] of basemap.roads) if (c === level) path(line);
      [ctx.strokeStyle, ctx.lineWidth] = ROADS[level];
      ctx.stroke();
    }
    if (near) {
      ctx.strokeStyle = COLOURS.focus;
      ctx.lineWidth = 2;
      for (const f of basemap.counties.features) {
        if (f.properties.county !== state.county) continue;
        ctx.beginPath();
        for (const ring of rings(f)) { path(ring); ctx.closePath(); }
        ctx.stroke();
      }
    }

    const metres = view.k / 111000; // pixels per metre
    const dots = which => {
      for (const d of state.places) {
        if (d.group !== which) continue;
        const [x, y] = toScreen(d.lon, d.lat);
        const least = which === "covered" ? 1 : 2.4;
        const r = Math.min(Math.max(d.size * (zoomed ? 9 : 26) * metres, least), zoomed ? 22 : 10);
        d.screen = [x, y, r];
        ctx.beginPath();
        ctx.arc(x, y, r, 0, 7);
        ctx.fill();
      }
    };
    ctx.fillStyle = COLOURS.covered + "90";
    dots("covered");
    const radius = zoomed ? 5 : 1.8;
    for (const s of state.stations) {
      const [x, y] = toScreen(s.lon, s.lat);
      s.screen = [x, y, radius];
      const sure = s.sure;
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, 7);
      ctx.fillStyle = sure ? COLOURS.station : COLOURS.page;
      ctx.fill();
      ctx.lineWidth = zoomed ? 2 : 0.7;
      ctx.strokeStyle = sure ? COLOURS.page : COLOURS.station;
      ctx.stroke();
    }
    ctx.fillStyle = COLOURS.amber + "c0";
    dots("single");
    ctx.fillStyle = COLOURS.ember;
    dots("beyond");

    const kinds = zoomed ? ["city", "town", "village"] : ["city"];
    const placed = [];
    ctx.font = `${zoomed ? 12 : 13}px system-ui, sans-serif`;
    ctx.textAlign = "center";
    ctx.lineJoin = "round";
    for (const [name, kind, , lon, lat] of basemap.labels) { // biggest first
      if (!kinds.includes(kind)) continue;
      const [x, y] = toScreen(lon, lat);
      if (x < 0 || x > width || y < 14 || y > height) continue;
      const half = ctx.measureText(name).width / 2;
      if (placed.some(([a, b, h]) => Math.abs(x - a) < half + h + 8 && Math.abs(y - b) < 18)) continue;
      placed.push([x, y, half]);
      ctx.lineWidth = 3;
      ctx.strokeStyle = COLOURS.page;
      ctx.strokeText(name, x, y - 9);
      ctx.fillStyle = COLOURS.text;
      ctx.fillText(name, x, y - 9);
    }
  }

  function hover(px, py) {
    let best = null, gap = 8;
    for (const d of [...state.stations, ...state.places]) {
      if (!d.screen) continue;
      const dist = Math.hypot(d.screen[0] - px, d.screen[1] - py) - d.screen[2];
      if (dist < gap) { gap = dist; best = d; }
    }
    tip.hidden = !best;
    if (!best) return;
    tip.replaceChildren(...best.lines().map((text, i) => {
      const line = document.createElement(i ? "span" : "b");
      line.textContent = text;
      return line;
    }));
    tip.style.left = `${Math.max(0, Math.min(px + 12, width - tip.offsetWidth))}px`;
    tip.style.top = `${Math.max(0, Math.min(py + 12, height - tip.offsetHeight))}px`;
  }

  function zoom(factor, px = width / 2, py = height / 2) {
    touched = true;
    const k = Math.min(Math.max(view.k * factor, 40), 9000);
    view.x += (px - width / 2) * (1 / view.k - 1 / k);
    view.y += (py - height / 2) * (1 / view.k - 1 / k);
    view.k = k;
    tip.hidden = true;
    redraw();
  }

  const fingers = new Map();
  const spot = ev => { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  canvas.addEventListener("pointerdown", ev => {
    fingers.set(ev.pointerId, spot(ev));
    canvas.setPointerCapture(ev.pointerId);
    hover(...spot(ev));
  });
  canvas.addEventListener("pointermove", ev => {
    const at = spot(ev), was = fingers.get(ev.pointerId);
    if (!was) { if (ev.pointerType === "mouse") hover(...at); return; }
    if (fingers.size === 1) {
      touched = true;
      view.x -= (at[0] - was[0]) / view.k;
      view.y -= (at[1] - was[1]) / view.k;
      if (Math.hypot(at[0] - was[0], at[1] - was[1]) > 1) tip.hidden = true;
      redraw();
    } else if (fingers.size === 2) {
      const other = [...fingers].find(([id]) => id !== ev.pointerId)[1];
      const before = Math.hypot(was[0] - other[0], was[1] - other[1]);
      if (before) zoom(Math.hypot(at[0] - other[0], at[1] - other[1]) / before,
                       (at[0] + other[0]) / 2, (at[1] + other[1]) / 2);
    }
    fingers.set(ev.pointerId, at);
  });
  for (const end of ["pointerup", "pointercancel"])
    canvas.addEventListener(end, ev => fingers.delete(ev.pointerId));
  canvas.addEventListener("pointerleave", ev => { if (ev.pointerType === "mouse") tip.hidden = true; });
  canvas.addEventListener("wheel", ev => {
    ev.preventDefault();
    zoom(Math.exp(-ev.deltaY * 0.0022), ...spot(ev));
  }, { passive: false });
  buttons.children[0].onclick = () => zoom(1.5);
  buttons.children[1].onclick = () => zoom(1 / 1.5);

  new ResizeObserver(() => {
    width = box.clientWidth;
    height = box.clientHeight;
    if (!width) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    if (!touched || !view) fit(); // keep the visitor's own zoom
    redraw();
  }).observe(box);

  return {
    // next: { county, bounds: [west, south, east, north], places, stations }
    show(next) {
      const moved = !state || next.county !== state.county;
      state = next;
      home = next.bounds;
      tip.hidden = true;
      if (moved) touched = false;
      if (moved || !view) fit();
      redraw();
    },
  };
}
