// The calculations. A port of app/engine.py, with no web-page code.
// `data.seconds` is one long table: a row per station, a column per place.

export const FAR = 65535; // "more than 60 minutes, or no road"
export const MAX_SHOWN = 60;
export const LEVELS = { A: "Confirmed", B: "Documented", C: "Inferred" };
export const TRUST = {
  "All located stations": ["A", "B", "C"],
  "Confirmed and documented": ["A", "B"],
  "Confirmed only": ["A"],
};
export const KIND = / (town|city|village|borough)$/;

export function counted(data, levels, neighbours) {
  const allowed = new Set(levels);
  if (neighbours) allowed.add("X");
  return data.stations.filter(s => s.role === "transport" && allowed.has(s.evidence));
}

// Nearest station for every place, and the nearest one run by a different agency.
export function nearest(data, stations) {
  const n = data.places.population.length;
  const sec = new Uint16Array(n).fill(FAR), second = new Uint16Array(n).fill(FAR);
  const station = new Array(n).fill(null), owner = new Array(n).fill(null);
  for (const s of stations) {
    const start = s.row * n;
    for (let i = 0; i < n; i++) {
      const t = data.seconds[start + i];
      if (t < sec[i]) {
        if (owner[i] !== s.owner) second[i] = sec[i];
        sec[i] = t; station[i] = s; owner[i] = s.owner;
      } else if (t < second[i] && owner[i] !== s.owner) {
        second[i] = t;
      }
    }
  }
  return { seconds: sec, second, station };
}

export function peopleBeyond(data, answer, cutoff) {
  let total = 0;
  const limit = cutoff * 60;
  for (let i = 0; i < answer.seconds.length; i++)
    if (answer.seconds[i] > limit) total += data.places.population[i];
  return total;
}

export function singlePeople(data, answer, cutoff) {
  let total = 0;
  const limit = cutoff * 60;
  for (let i = 0; i < answer.seconds.length; i++)
    if (answer.seconds[i] <= limit && answer.second[i] > limit) total += data.places.population[i];
  return total;
}

const minutesShown = s => (s === FAR ? MAX_SHOWN : s / 60);
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// Group places by county or town: residents, gaps, and average drive.
export function byArea(data, answer, cutoff, keyOf) {
  const p = data.places, groups = new Map(), limit = cutoff * 60;
  for (let i = 0; i < p.population.length; i++) {
    const key = keyOf(i);
    if (key === null) continue;
    let g = groups.get(key);
    if (!g) groups.set(key, g = { key, residents: 0, beyond: 0, single: 0, _w: 0, _2: 0, _h: 0, who: new Map() });
    const people = p.population[i];
    g.residents += people;
    if (answer.seconds[i] > limit) g.beyond += people;
    else if (answer.second[i] > limit) g.single += people;
    g._w += minutesShown(answer.seconds[i]) * people;
    g._2 += minutesShown(answer.second[i]) * people;
    g._h += (p.hospital[i] === null ? MAX_SHOWN : Math.min(p.hospital[i], FAR / 60)) * people;
  }
  return [...groups.values()].sort((a, b) => byText(a.key, b.key)).map(g => ({
    ...g, share: g.beyond / g.residents, avg_min: g._w / g.residents,
    second_min: g._2 / g.residents, hospital_min: g._h / g.residents,
  }));
}

export function townTable(data, answer, cutoff, county) {
  const p = data.places;
  const rows = byArea(data, answer, cutoff, i => (p.county[i] === county ? p.town[i] : null));
  const by = new Map(rows.map(r => [r.key, r]));
  for (let i = 0; i < p.population.length; i++) {
    if (p.county[i] !== county) continue;
    const s = answer.station[i];
    const who = !s ? "None within 60 minutes" : s.county === county ? s.name : `${s.name} (${s.county})`;
    const g = by.get(p.town[i]);
    g.who.set(who, (g.who.get(who) || 0) + p.population[i]);
  }
  for (const g of rows) {
    const [name, people] = [...g.who].sort((a, b) => a[1] - b[1] || byText(a[0], b[0])).pop();
    g.nearest = name;
    g.nearest_share = people / g.residents;
    g.town = g.key.replace(KIND, " ($1)");
  }
  return rows.sort((a, b) => b.beyond - a.beyond || b.single - a.single || b.avg_min - a.avg_min);
}
