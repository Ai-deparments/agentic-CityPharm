// The office's point from what a person pastes (owner 24.11): "41.2756, 69.2034", a Google Maps or a Yandex Maps link.
// Parsed here, in the page: no geocoder, no request anywhere — the text of an address never leaves the company.

export type GeoPoint = [lat: number, lon: number];

export type PointParse = { ok: true; point: GeoPoint } | { ok: false; reason: "empty" | "short" | "invalid" };

const NUM = String.raw`(-?\d{1,3}(?:\.\d+)?)`;
const PLAIN = new RegExp(String.raw`^\(?\s*${NUM}\s*[,;\s]\s*${NUM}\s*\)?$`);
// Google: …/@lat,lon,17z · ?q=lat,lon (query, destination, daddr, ll, center) · …!3dLAT!4dLON
const G_3D = new RegExp(String.raw`!3d${NUM}!4d${NUM}`);
const G_Q = new RegExp(String.raw`[?&](?:q|query|destination|daddr|ll|center)=(?:loc:)?${NUM}\s*,\s*${NUM}`);
const G_AT = new RegExp(String.raw`@${NUM},${NUM}`);
// Yandex: ll=LON,LAT · pt=LON,LAT · whatshere[point]=LON,LAT (longitude first) · rtext=LAT,LON~LAT,LON (the last one)
// the pin (pt, whatshere) before the view's centre (ll)
const Y_PIN = new RegExp(String.raw`[?&](?:pt|whatshere\[point\])=${NUM},${NUM}`);
const Y_LL = new RegExp(String.raw`[?&]ll=${NUM},${NUM}`);
const Y_RT = /[?&]rtext=([^&\s#]+)/;
// Short links hold no point until they are opened, and opening one is a request to Google or Yandex: we do not make it.
const SHORT = /^https?:\/\/(?:maps\.app\.goo\.gl|goo\.gl\/maps|g\.co\/kgs|(?:[a-z]+\.)?yandex\.[a-z]+\/maps\/-\/)/i;

const inRange = (lat: number, lon: number) =>
  Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && !(lat === 0 && lon === 0);

function pair(match: RegExpExecArray | null, lonFirst = false): GeoPoint | null {
  if (!match) return null;
  const a = Number(match[1]);
  const b = Number(match[2]);
  const [lat, lon] = lonFirst ? [b, a] : [a, b];
  return inRange(lat, lon) ? [lat, lon] : null;
}

function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

/** Coordinates or a maps link → the point; `short` for a short link (open it and copy the full one). */
export function parseGeoPoint(text: string): PointParse {
  const raw = text.trim();
  if (!raw) return { ok: false, reason: "empty" };
  const plain = pair(PLAIN.exec(raw));
  if (plain) return { ok: true, point: plain };
  const url = decoded(raw);
  const low = url.toLowerCase();
  if (low.includes("yandex.") || low.includes("ya.ru")) {
    const route = Y_RT.exec(url);
    if (route) {
      const last = route[1].split("~").filter(Boolean).pop() ?? "";
      const point = pair(new RegExp(String.raw`^${NUM},${NUM}$`).exec(last));
      if (point) return { ok: true, point };
    }
    const point = pair(Y_PIN.exec(url), true) ?? pair(Y_LL.exec(url), true);
    if (point) return { ok: true, point };
  }
  if (low.includes("google.") || low.includes("goo.gl") || low.includes("maps.app")) {
    for (const rx of [G_3D, G_Q, G_AT]) {
      const point = pair(rx.exec(url));
      if (point) return { ok: true, point };
    }
  }
  if (SHORT.test(raw)) return { ok: false, reason: "short" };
  return { ok: false, reason: "invalid" };
}

/** The point as the text field shows it: "41.275600, 69.203400" trimmed to what matters (6 digits ≈ 10 cm). */
export function formatGeoPoint([lat, lon]: GeoPoint): string {
  const six = (n: number) => String(Number(n.toFixed(6)));
  return `${six(lat)}, ${six(lon)}`;
}

/** Tashkent — where the map opens when the office has no point yet. */
export const TASHKENT: GeoPoint = [41.3111, 69.2797];
