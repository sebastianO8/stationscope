// The printable county brief: one HTML file, black on white. A port of app/brief.py.
import { KIND } from "./engine.js";

const LEGAL = /,? (Inc|LLC)\.?(?=$| \()/g;
const MAX_TOWNS = 24, MAX_CONFIRM = 10; // keeps the largest counties to two sheets of paper

export const esc = t => String(t).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const fmt = n => n.toLocaleString("en-US");
const share = part => (part > 0.995 ? "" : ` (${Math.round(part * 100)}%)`);
const mins = v => (v >= 59.95 ? "60+" : v.toFixed(0));

function svgMap(shape, places, stations) {
  const parts = shape.type === "MultiPolygon" ? shape.coordinates : [shape.coordinates];
  const rings = parts.flat();
  const all = rings.flat();
  const west = Math.min(...all.map(p => p[0])), east = Math.max(...all.map(p => p[0]));
  const south = Math.min(...all.map(p => p[1])), north = Math.max(...all.map(p => p[1]));
  const squeeze = Math.cos(((north + south) / 2) * Math.PI / 180);
  const wide = (east - west) * squeeze, tall = north - south;
  const scale = Math.min(680 / wide, 300 / tall);
  const padX = (700 - wide * scale) / 2, height = tall * scale + 20;
  const xy = (lon, lat) => [+(padX + (lon - west) * squeeze * scale).toFixed(1), +(10 + (north - lat) * scale).toFixed(1)];

  const out = [`<svg viewBox="0 0 700 ${height.toFixed(0)}" role="img" aria-label="Map of the county: ` +
    'places beyond the cutoff, places within it, and ambulance stations">'];
  for (const ring of rings)
    out.push(`<polygon points="${ring.map(p => xy(p[0], p[1]).join(",")).join(" ")}" fill="#f6f5f0" stroke="#6b6759" stroke-width="1.3"/>`);
  for (const p of [...places].sort((a, b) => a.beyond - b.beyond || a.noBackup - b.noBackup)) {
    const [x, y] = xy(p.lon, p.lat);
    const [fill, line] = p.beyond ? ["#a3231a", "#a3231a"] : p.noBackup ? ["#f0b95a", "#8a5a00"] : ["#fff", "#8b929b"];
    const r = Math.min(Math.max(Math.sqrt(p.population) / 9, 2), 7).toFixed(1);
    out.push(`<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${line}" stroke-width=".8"/>`);
  }
  for (const s of stations) {
    const [x, y] = xy(s.longitude, s.latitude);
    if (x > 0 && x < 700 && y > 0 && y < height) {
      const look = s.evidence === "A" || s.evidence === "B" ? 'fill="#16324f" stroke="#fff"' : 'fill="#fff" stroke="#16324f" stroke-width="1.6"';
      out.push(`<rect x="${(x - 3.5).toFixed(1)}" y="${(y - 3.5).toFixed(1)}" width="7" height="7" ${look}/>`);
    }
  }

  // Town names at the middle of their residents, skipping any that would overlap.
  const towns = new Map();
  for (const p of places) {
    const t = towns.get(p.town) || { name: p.town, n: 0, far: 0, x: 0, y: 0 };
    t.n += p.population; t.far += p.population * p.beyond;
    t.x += p.lon * p.population; t.y += p.lat * p.population;
    towns.set(p.town, t);
  }
  const placed = [];
  for (const t of [...towns.values()].sort((a, b) => b.far - a.far || b.n - a.n)) {
    const short = t.name.replace(KIND, "");
    const [x, y] = xy(t.x / t.n, t.y / t.n);
    const half = short.length * 2.9;
    if (placed.every(([a, b, c]) => Math.abs(x - a) > half + b + 5 || Math.abs(y - c) > 12)) {
      placed.push([x, half, y]);
      out.push(`<text x="${x}" y="${(y - 7).toFixed(1)}" text-anchor="middle" font-size="10.5" font-family="Helvetica, Arial, sans-serif" fill="#1b1f24" stroke="#fff" stroke-width="2.6" paint-order="stroke">${esc(short)}</text>`);
    }
  }
  return out.join("") + "</svg>";
}

export function page({ text, county, headline, spread, care, settings, cutoff, shape, places, stations, towns, confirm, made }) {
  const body = towns.slice(0, MAX_TOWNS).map(t =>
    `<tr><td>${esc(t.town.replace(" (town)", ""))}</td><td class="n">${fmt(t.residents)}</td><td class="n">${fmt(t.beyond)}</td>` +
    `<td class="n">${fmt(t.single)}</td><td class="n">${mins(t.avg_min)}</td><td class="n">${mins(t.second_min)}</td>` +
    `<td class="n">${mins(t.hospital_min)}</td><td>${esc(t.nearest.replace(LEGAL, ""))}${share(t.nearest_share)}</td>` +
    '<td class="fill"></td></tr>').join("");
  const rest = towns.slice(MAX_TOWNS);
  const moreTowns = rest.length ? `<p class="small">Not shown: ${rest.length} more towns, with ${fmt(rest.reduce((n, t) => n + t.beyond, 0))} residents beyond the cutoff between them. The table of towns (CSV) has every one.</p>` : "";
  const checks = confirm.slice(0, MAX_CONFIRM).map(([name, have]) =>
    `<li><span class="box"></span><b>${esc(name)}</b><br>${esc(have)}</li>`).join("");
  const left = confirm.length - MAX_CONFIRM;
  const moreChecks = left > 0 ? `<p class="small">And ${left} more, in the table of stations (CSV).</p>` : "";
  const confirmHtml = confirm.length ? `<ul>${checks}</ul>${moreChecks}` : "<p>Every ambulance agency here has a confirmed address. Please tell us if one has moved.</p>";
  const limits = text.limits.map(([a, b]) => `<li><b>${esc(a)}</b> ${esc(b)}</li>`).join("");
  const dates = text.sources.map(([name, , when]) => `${name}, ${when}`).join("; ");
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(county)} County ambulance access brief</title><style>${text.css}</style></head><body>
<p class="small">StationScope · ${esc(county)} County ambulance access brief · made ${esc(made)}</p>
<h1>${esc(headline)}</h1>
<p>${esc(spread)}</p>
${care ? `<p class="care">${esc(care)}</p>` : ""}
${svgMap(shape, places, stations)}
<p class="small">Dots are places where people live, sized by residents. Dark red: no ambulance within ${cutoff} minutes.
Orange: only one agency within ${cutoff} minutes. White: two or more. Dark squares: ambulance stations with a confirmed or
documented address, including some in the next county. White squares: stations whose location is only inferred.</p>
<p class="small">Settings: ${esc(settings)}</p>
<h2>Town by town</h2>
<div class="scroll"><table><thead><tr><th>Town or city</th><th class="n">Residents</th><th class="n">Beyond ${cutoff} min</th>
<th class="n">One agency only</th><th class="n">Minutes to nearest</th><th class="n">Minutes to 2nd agency</th>
<th class="n">Minutes to ER</th><th>Nearest by road, for all residents or the share shown</th>
<th class="fill">Assigned provider (county to fill in)</th></tr></thead>
<tbody>${body}</tbody></table></div>${moreTowns}
<p class="small">One agency only: residents with exactly one ambulance agency within ${cutoff} minutes.
Minutes are averages over residents; a place more than 60 minutes away counts as 60. ER: hospital emergency department, New York only. The nearest agency by road is not always the one assigned.</p>
<h2>Please confirm: where are these ambulances kept?</h2>
${confirmHtml}
<h2>What this does not measure</h2>
<ul>${limits}</ul>
<h2>Data dates</h2>
<p class="small">${esc(dates)}. Road data © OpenStreetMap contributors.</p>
</body></html>`;
}
