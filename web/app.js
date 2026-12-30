// Pages and settings. The arithmetic is in engine.js, the map in map.js.
import { FAR, LEVELS, TRUST, KIND, counted, nearest, peopleBeyond, singlePeople, byArea, townTable } from "./engine.js";
import { createMap } from "./map.js";
import { page as briefPage, esc } from "./brief.js";

const CARE = { "EMT-P": "Paramedic", "EMT-CC": "Critical care", AEMT: "Advanced EMT", EMT: "Basic (EMT)" };
const FIRST_SHOWN = "Jefferson";
const $ = id => document.getElementById(id);
const num = n => Math.round(n).toLocaleString("en-US");
// Three significant figures: a modeled count is not good to the last person.
const about = n => (n >= 1000 ? num(Number(n.toPrecision(3))) : num(n));
const minutes = s => (s === FAR ? "over 60 min" : `${Math.round(s / 60)} min`);
const settings = { cutoff: 25, trust: "All located stations", neighbours: false };
const data = {};
let stateMap, countyMap, counties, county = FIRST_SHOWN, cached = null;

async function get(file, kind = "json") {
  const r = await fetch(`data/${file}`);
  if (!r.ok) throw new Error(`${file}: ${r.status}`);
  return kind === "raw" ? r : r[kind]();
}

async function driveTimes() {
  const r = await get("drive_times.bin.gz", "raw");
  let bytes = new Uint8Array(await r.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) { // some hosts unzip it on the way
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    bytes = new Uint8Array(await new Response(stream).arrayBuffer());
  }
  return new Uint16Array(bytes.buffer);
}

function current(trust = settings.trust) {
  const rows = counted(data, TRUST[trust], settings.neighbours);
  return { rows, answer: nearest(data, rows) };
}

// --- small building blocks ---------------------------------------------------
const facts = rows => rows.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");

function legend() {
  const dot = c => `<i class="dot ${c}"></i>`, ring = '<i class="ring"></i>';
  return [[dot("ember"), `No ambulance within ${settings.cutoff} min`], [dot("amber"), "Only one agency in reach"],
          [dot("covered"), "Two or more"], [dot("station"), "Ambulance station"], [ring, "Station, location inferred"]]
    .map(([mark, text]) => `<span>${mark}${text}</span>`).join("") + "<span>Dot size = residents</span>";
}

// columns: [label, value(row), text(row)?, numeric?]. Click a heading to sort.
function table(box, columns, rows) {
  let sort = null;
  const draw = () => {
    const shown = [...rows];
    if (sort) {
      const value = columns[sort[0]][1];
      shown.sort((a, b) => sort[1] * (value(a) > value(b) ? 1 : value(a) < value(b) ? -1 : 0));
    }
    const head = columns.map((c, i) => `<th class="${c[3] ? "n" : ""}" aria-sort="${sort && sort[0] === i ? (sort[1] > 0 ? "ascending" : "descending") : "none"}"><button type="button" data-i="${i}">${esc(c[0])}</button></th>`).join("");
    const body = shown.map(r => `<tr>${columns.map(c => `<td class="${c[3] ? "n" : ""}">${c[2] ? c[2](r) : esc(c[1](r))}</td>`).join("")}</tr>`).join("");
    box.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    box.querySelectorAll("th button").forEach(b => b.onclick = () => {
      const i = +b.dataset.i;
      sort = [i, sort && sort[0] === i ? -sort[1] : columns[i][3] ? -1 : 1];
      draw();
    });
  };
  draw();
}

function save(name, text, type) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

const csv = (heads, rows) => [heads, ...rows].map(r => r.map(v => {
  const t = String(v ?? "");
  return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}).join(",")).join("\n") + "\n";

// --- map data ----------------------------------------------------------------
function mapState(rows, answer, name) {
  const p = data.places, limit = settings.cutoff * 60;
  const places = p.population.map((people, i) => ({
    lon: p.lon[i], lat: p.lat[i], size: Math.min(Math.max(Math.sqrt(people), 8), 70),
    group: answer.seconds[i] > limit ? "beyond" : answer.second[i] > limit ? "single" : "covered",
    lines: () => [`${p.town[i]}, ${p.county[i]} County`, `${num(people)} residents`, `Nearest ambulance: ${minutes(answer.seconds[i])}`],
  }));
  const stations = rows.map(s => ({
    lon: s.longitude, lat: s.latitude, sure: s.evidence === "A" || s.evidence === "B",
    lines: () => [s.name, s.address, `${LEVELS[s.evidence] || "Out of state"}: ${s.basis}`],
  }));
  let bounds = [-79.85, 40.48, -71.85, 45.03];
  if (name) {
    const own = places.filter((_, i) => p.county[i] === name);
    const lon = own.map(d => d.lon), lat = own.map(d => d.lat);
    const w = Math.min(...lon), e = Math.max(...lon), s = Math.min(...lat), n = Math.max(...lat);
    const px = Math.max((e - w) * 0.18, 0.06), py = Math.max((n - s) * 0.18, 0.05);
    bounds = [w - px, s - py, e + px, n + py];
  }
  return { county: name, bounds, places, stations };
}

// --- the statewide page ------------------------------------------------------
function curve() {
  const points = [];
  for (let c = 10; c <= 45; c++) points.push([c, peopleBeyond(data, cached.answer, c)]);
  const top = points[0][1] || 1;
  const x = c => 44 + ((c - 10) / 35) * 252, y = v => 160 - (v / top) * 148;
  const short = v => (v >= 1e6 ? `${+(v / 1e6).toFixed(1)}M` : v >= 1000 ? `${Math.round(v / 1000)}k` : `${v}`);
  const here = points.find(p => p[0] === settings.cutoff);
  $("curve").innerHTML = `<svg viewBox="0 0 310 196" role="img" aria-label="Residents beyond each cutoff from 10 to 45 minutes">
    ${[0, 0.5, 1].map(f => `<line x1="44" x2="296" y1="${y(top * f)}" y2="${y(top * f)}" class="grid"/><text x="38" y="${y(top * f) + 4}" text-anchor="end">${short(top * f)}</text>`).join("")}
    ${[10, 15, 20, 25, 30, 35, 40, 45].map(c => `<text x="${x(c)}" y="175" text-anchor="middle">${c}</text>`).join("")}
    <text x="170" y="192" text-anchor="middle">Cutoff (minutes)</text>
    <polyline points="${points.map(([c, v]) => `${x(c)},${y(v)}`).join(" ")}" class="line"/>
    ${here ? `<circle cx="${x(here[0])}" cy="${y(here[1])}" r="5" class="now"><title>${num(here[1])} residents at ${here[0]} minutes</title></circle>` : ""}
  </svg>`;
}

function renderState() {
  const { rows, answer } = cached, cut = settings.cutoff;
  const beyond = peopleBeyond(data, answer, cut), single = singlePeople(data, answer, cut);
  const agencies = data.agencies.filter(a => a.counts === "yes");
  const codes = new Set(rows.map(s => s.agency_code));
  const onMap = agencies.filter(a => codes.has(a.agency_code)).length;
  $("state-headline").innerHTML = `About <span class="hot">${about(beyond)}</span> New Yorkers live more than ${cut} minutes' drive from an ambulance station. Another <span class="warm">${about(single)}</span> have only one ambulance agency in reach.`;
  $("state-lede").textContent = `If that one agency's ambulances are all busy or unstaffed, the next agency is more than ${cut} minutes away. These are modeled driving times, not response times, counting ${settings.trust.toLowerCase()}${settings.neighbours ? " and neighboring states" : ""}.`;
  $("state-legend").innerHTML = legend();
  stateMap.show(mapState(rows, answer, null));
  curve();
  $("trust-facts").innerHTML = facts(Object.keys(TRUST).map(t => [t, num(peopleBeyond(data, current(t).answer, cut))]));
  $("trust-note").textContent = `Residents more than ${cut} minutes away if we count only stations with that much evidence. Change it in the settings above.`;
  $("speed-facts").innerHTML = facts([["As modeled", num(beyond)],
    ["If driving is 10% faster", num(peopleBeyond(data, answer, cut * 1.1))],
    ["If driving is 20% faster", num(peopleBeyond(data, answer, cut * 1.2))]]);
  $("map-facts").innerHTML = facts([["Public ambulance agencies", num(agencies.length)],
    ["Placed on the map", `${onMap} (${Math.round((onMap / agencies.length) * 100)}%)`],
    ["Station locations counted", num(rows.length)]]);

  const areas = byArea(data, answer, cut, i => data.places.county[i]);
  for (const r of areas) {
    const own = agencies.filter(a => a.county === r.key);
    r.agencies = own.length;
    r.solid = own.length ? own.filter(a => a.best_evidence === "A" || a.best_evidence === "B").length / own.length : 0;
    r.missing = own.filter(a => !codes.has(a.agency_code)).length;
  }
  areas.sort((a, b) => b.beyond - a.beyond || b.single - a.single);
  table($("county-table"), [
    ["County", r => r.key, r => `<a href="#county/${encodeURIComponent(r.key)}">${esc(r.key)}</a>`],
    [`None within ${cut} min`, r => r.beyond, r => num(r.beyond), true],
    ["Only one agency", r => r.single, r => num(r.single), true],
    ["Share with none", r => r.share, r => `${(r.share * 100).toFixed(1)}%`, true],
    ["Average drive (min)", r => r.avg_min, r => r.avg_min.toFixed(1), true],
    ["Ambulance agencies", r => r.agencies, null, true],
    ["Well-documented locations", r => r.solid, r => `${Math.round(r.solid * 100)}%`, true],
    ["Not on the map", r => r.missing, null, true],
  ], areas);
  $("county-csv").onclick = () => save("stationscope_counties.csv", csv(
    ["county", "beyond", "single", "share", "avg_min", "agencies", "solid", "missing"],
    areas.map(r => [r.key, r.beyond, r.single, r.share, r.avg_min, r.agencies, r.solid, r.missing])), "text/csv");
}

// --- the county page ---------------------------------------------------------
const upperFirst = t => t.slice(0, 1).toUpperCase() + t.slice(1);

function whyOffMap(a) {
  if (a.best_evidence === "P") return "only a possible match so far, not counted";
  if (LEVELS[a.best_evidence]) return `location is “${LEVELS[a.best_evidence]}”, left out by your settings`;
  const listed = a.registry_street ? `the state lists ${a.registry_street}, ${a.city}` : "no address listed";
  return `no street address found; ${listed}`;
}

function renderCounty() {
  const { rows, answer } = cached, cut = settings.cutoff, p = data.places;
  $("county-pick").value = county;
  const own = p.population.map((_, i) => i).filter(i => p.county[i] === county);
  const people = own.reduce((n, i) => n + p.population[i], 0);
  const beyond = {};
  for (const c of [cut, 20, 25, 30]) beyond[c] = own.reduce((n, i) => n + (answer.seconds[i] > c * 60 ? p.population[i] : 0), 0);
  const towns = townTable(data, answer, cut, county);

  const agencies = data.agencies.filter(a => a.county === county);
  const mine = agencies.filter(a => a.counts === "yes");
  const usedCodes = new Set(rows.map(s => s.agency_code));
  const byCode = new Map(data.agencies.map(a => [a.agency_code, a]));
  const sites = rows.filter(s => s.county === county).map(s => ({
    ...s, level: LEVELS[s.evidence] || "Out of state",
    care: CARE[byCode.get(s.agency_code)?.level_of_care] || "Not listed", note: byCode.get(s.agency_code)?.note || "",
  }));
  const unknown = data.stations.filter(s => s.county === county && s.evidence === "P" && !s.agency_code);
  const offMap = mine.filter(a => !usedCodes.has(a.agency_code));
  const weak = mine.filter(a => a.best_evidence !== "A" && a.best_evidence !== "B").length;

  let headline, spread;
  const others = [20, 25, 30].filter(c => c !== cut);
  if (beyond[cut]) {
    headline = `About ${about(beyond[cut])} of ${county} County's ${num(people)} residents live more than ${cut} modeled minutes' drive from an ambulance station`;
    spread = "At other cutoffs: " + others.map(c => `${beyond[c] ? `about ${about(beyond[c])}` : "none"} at ${c} minutes`).join(", ") + ".";
  } else {
    headline = `Every populated place in ${county} County is within ${cut} modeled minutes' drive of an ambulance station`;
    spread = "That does not prove every call is covered. Residents beyond other cutoffs: " + others.map(c => `${about(beyond[c])} at ${c} minutes`).join(", ") + ".";
  }
  const single = towns.reduce((n, t) => n + t.single, 0);
  if (single) spread += ` ${beyond[cut] ? "Another" : "About"} ${about(single)} have only one ambulance agency within ${cut} minutes, so they depend on that one being free.`;
  const care = weak * 3 > mine.length ? `Treat this number with care: for ${weak} of the ${mine.length} ambulance agencies here, the location is inferred or missing.` : "";

  $("county-headline").textContent = headline;
  $("county-lede").textContent = spread;
  $("county-care").textContent = care;
  $("county-care").hidden = !care;
  $("county-legend").innerHTML = legend();
  countyMap.show(mapState(rows, answer, county));

  // the printable version
  const firstSite = new Map(), leftOut = new Map();
  for (const s of rows) if (!firstSite.has(s.agency_code)) firstSite.set(s.agency_code, s.address);
  for (const s of data.stations) if (LEVELS[s.evidence] && !leftOut.has(s.agency_code)) leftOut.set(s.agency_code, s.address);
  const confirm = mine.filter(a => a.question).map(a => [a.agency_name,
    (firstSite.has(a.agency_code) ? `We used ${firstSite.get(a.agency_code)}. ` : "") + a.question]);
  confirm.push(...offMap.filter(a => !a.question).map(a => [a.agency_name, leftOut.has(a.agency_code)
    ? `We have ${leftOut.get(a.agency_code)}, not counted in this version of the brief.` : upperFirst(whyOffMap(a))]));
  const asked = new Set(confirm.map(c => c[0]));
  for (const level of ["C", "B"]) { // weakest first
    confirm.push(...sites.filter(s => s.evidence === level && !asked.has(s.name)).map(s => [s.name, `We used ${s.address} (${LEVELS[level].toLowerCase()}: ${s.basis})`]));
    if (level === "C") confirm.push(...unknown.map(s => [s.name, `A public map shows a station at ${s.address}, but no agency on the state list matches. Is it open, and who runs it? Not counted.`]));
  }
  const used = `${cut}-minute cutoff; ${settings.trust.toLowerCase()}; neighboring states ${settings.neighbours ? "counted" : "not counted"}`;
  const slug = county.toLowerCase().replace(/\W+/g, "_").replace(/^_+|_+$/g, "");
  $("brief-button").onclick = () => save(`stationscope_${slug}_brief.html`, briefPage({
    text: data.brief, county, headline, spread, care, settings: used, cutoff: cut, towns, confirm,
    shape: data.basemap.counties.features.find(f => f.properties.county === county).geometry,
    places: own.map(i => ({ lon: p.lon[i], lat: p.lat[i], population: p.population[i], town: p.town[i].replace(KIND, ""),
                            beyond: answer.seconds[i] > cut * 60, noBackup: answer.second[i] > cut * 60 })),
    stations: rows, made: new Date().toLocaleDateString("en-CA"),
  }), "text/html");

  table($("town-table"), [
    ["Town or city", r => r.town],
    ["Residents", r => r.residents, r => num(r.residents), true],
    [`Beyond ${cut} min`, r => r.beyond, r => num(r.beyond), true],
    ["One agency only", r => r.single, r => num(r.single), true],
    ["Nearest (min)", r => r.avg_min, r => r.avg_min.toFixed(0), true],
    ["Second agency (min)", r => r.second_min, r => r.second_min.toFixed(0), true],
    ["Hospital ER (min)", r => r.hospital_min, r => r.hospital_min.toFixed(0), true],
    ["Nearest by road for the most residents", r => r.nearest],
    ["Share of residents", r => r.nearest_share, r => `${Math.round(r.nearest_share * 100)}%`, true],
  ], towns);

  table($("site-table"), [
    ["Agency", r => r.name],
    ["Location is", r => r.level],
    ["Address used", r => r.address],
    ["How we know", r => r.basis],
    ["Source", r => r.source_url, r => (/^https?:/.test(r.source_url) ? `<a href="${esc(r.source_url)}" target="_blank" rel="noopener">Open</a>` : "")],
    ["Ambulances", r => r.ambulances],
    ["Highest level of care", r => r.care],
    ["Research note", r => r.note],
  ], sites);

  const list = items => `<ul>${items.map(t => `<li>${esc(t)}</li>`).join("")}</ul>`;
  let more = offMap.length
    ? `<p><b>Not on the map: ${offMap.length}.</b> People near these may be closer to an ambulance than shown.</p>` + list(offMap.map(a => `${a.agency_name}: ${whyOffMap(a)}`))
    : "<p>Every public ambulance agency the state lists in this county is on the map.</p>";
  if (unknown.length) more += `<p><b>Mapped, but not counted: ${unknown.length}.</b> Public maps show these ambulance stations, but no agency on the state's list matches. Some may have closed. Someone local will know.</p>` + list(unknown.map(s => `${s.name}, ${s.address}`));
  const apart = agencies.filter(a => a.counts !== "yes" && a.service_type === "Ambulance");
  if (apart.length) more += "<p><b>Licensed as ambulance services, but not counted:</b></p>" + list(apart.map(a => `${a.agency_name}: ${a.why_not}`));
  $("off-map").innerHTML = more;

  const helpers = agencies.filter(a => a.service_type !== "Ambulance");
  $("helpers").innerHTML = !helpers.length ? "<p>The state lists none in this county.</p>" :
    `<p>${helpers.length === 1 ? "1 more agency here can treat a patient but cannot drive one to a hospital, so it does not shorten any time on this page." : `${helpers.length} more agencies here can treat a patient but cannot drive one to a hospital, so they do not shorten any time on this page.`}</p>` +
    `<details><summary>Show the first-responder agencies</summary>${list(helpers.map(a => `${a.agency_name} (${a.city})`))}</details>`;
  $("limits").innerHTML = data.brief.limits.map(([a, b]) => `<li><b>${esc(a)}</b> ${esc(b)}</li>`).join("");

  $("towns-csv").onclick = () => save(`stationscope_${slug}_towns.csv`, csv(
    ["town", "residents", "beyond", "single", "avg_min", "second_min", "hospital_min", "nearest", "nearest_share"],
    towns.map(t => [t.town, t.residents, t.beyond, t.single, t.avg_min, t.second_min, t.hospital_min, t.nearest, t.nearest_share])), "text/csv");
  $("stations-csv").onclick = () => save(`stationscope_${slug}_stations.csv`, csv(
    ["name", "location_is", "address", "how_we_know", "source", "ambulances", "level_of_care", "research_note"],
    [...sites, ...unknown.map(s => ({ ...s, level: "Not counted" }))].map(s => [s.name, s.level, s.address, s.basis, s.source_url, s.ambulances, s.care, s.note])), "text/csv");
}

// --- routing and settings ----------------------------------------------------
function route() {
  const [name, arg] = location.hash.slice(1).split("/");
  const view = ["county", "method"].includes(name) ? name : "state";
  if (view === "county" && arg) {
    const asked = decodeURIComponent(arg).trim().toLowerCase();
    const match = counties.find(c => c.toLowerCase() === asked);
    if (match) county = match;
    $("county-missing").hidden = !!match;
    $("county-missing").textContent = match ? "" : `There is no New York county called “${decodeURIComponent(arg)}”. Pick one from the list.`;
  }
  for (const id of ["state", "county", "method"]) $(`page-${id}`).hidden = id !== view;
  document.querySelectorAll("nav a").forEach(a => a.toggleAttribute("aria-current", a.dataset.page === view));
  $("settings").hidden = view === "method";
  if (view === "state") renderState();
  if (view === "county") renderCounty();
}

function update() {
  settings.cutoff = +$("cutoff").value;
  settings.trust = $("trust").value;
  settings.neighbours = $("neighbours").checked;
  $("cutoff-shown").textContent = `${settings.cutoff} min`;
  cached = current();
  route();
}

async function start() {
  const files = ["stations.json", "agencies.json", "places.json", "basemap.json", "brief.json"];
  [data.stations, data.agencies, data.places, data.basemap, data.brief] = await Promise.all(files.map(f => get(f)));
  [data.seconds, $("page-method").innerHTML] = await Promise.all([driveTimes(), get("method.html", "text")]);
  counties = [...new Set(data.places.county)].sort();
  $("county-pick").innerHTML = counties.map(c => `<option>${esc(c)}</option>`).join("");
  $("county-pick").onchange = e => { location.hash = `county/${encodeURIComponent(e.target.value)}`; };
  stateMap = createMap($("state-map"), data.basemap);
  countyMap = createMap($("county-map"), data.basemap);
  for (const id of ["cutoff", "trust", "neighbours"]) $(id).addEventListener("change", update);
  $("cutoff").addEventListener("input", e => { $("cutoff-shown").textContent = `${e.target.value} min`; });
  window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); });
  $("loading").hidden = true;
  update();
}

start().catch(error => {
  console.error(error);
  $("loading").hidden = false;
  $("loading").textContent = "The data could not be loaded. Reload the page, or try a newer browser.";
});
