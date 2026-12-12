// Pure formatting and parsing helpers of the frontend: no DOM, no state, tested with node --test
// (tests/js/). app.js imports them.

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export function duration(s) {
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

export function hours(s) {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return `${h} h ${String(m).padStart(2, "0")}`;
}

// rounded to whole seconds first, so 4:59.7 becomes 5:00 (not 4:00)
export const mmss = (s) => { const r = Math.round(s); return `${Math.floor(r / 60)}:${String(r % 60).padStart(2, "0")}`; };

// "YYYY-MM-DD" alone is read by new Date() as UTC midnight, the day before west of Greenwich: local midnight
export const asDate = (iso) => new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? `${iso}T00:00` : iso);

// "1:05:30", "45:30" or "45" (minutes) → seconds
export function parseDuration(text) {
  const parts = text.trim().split(/[:;.,]/).map((p) => (/^\d+$/.test(p) ? +p : NaN));
  if (!parts.length || parts.length > 3 || parts.some(Number.isNaN)) return null;
  const [h, m, s] = parts.length === 3 ? parts : parts.length === 2 ? [0, ...parts] : [0, parts[0], 0];
  const total = h * 3600 + m * 60 + s;
  return total > 0 ? total : null;
}

export const parseNumber = (text) => (text.trim() === "" ? null : Number(text.trim().replace(",", ".")));

// encoded polyline (Google's algorithm, precision 5), as stored by the server
export function decodePolyline(text) {
  const points = [];
  let index = 0, lat = 0, lon = 0;
  while (index < text.length) {
    const deltas = [];
    for (let k = 0; k < 2; k++) {
      let shift = 0, result = 0, byte;
      do { byte = text.charCodeAt(index++) - 63; result |= (byte & 0x1f) << shift; shift += 5; } while (byte >= 0x20);
      deltas.push(result & 1 ? ~(result >> 1) : result >> 1);
    }
    lat += deltas[0]; lon += deltas[1];
    points.push([lat / 1e5, lon / 1e5]);
  }
  return points;
}
