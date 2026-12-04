// The office's point on a map (owner 24.11): a click puts the pin, the pin drags, the circle is the geofence's radius.
// Leaflet from npm, loaded inside the effect (its own chunk, only when a form with the map opens); tiles from
// OpenStreetMap — the one request that leaves the page (which area is looked at), the hint under the map says so.
import { useEffect, useRef } from "react";
import type { Circle, Map as LeafletMap, Marker } from "leaflet";
import { cn } from "@/lib/cn";
import { TASHKENT, type GeoPoint } from "../data/geo-point";
import "./geo-map.css";

export interface GeoMapProps {
  /** The pin; null = no point yet (the map opens on Tashkent). */
  point: GeoPoint | null;
  /** The geofence's radius in km; the circle is hidden when it is not a positive number. */
  radiusKm: number | null;
  /** A click on the map or the pin dropped after a drag. */
  onPick: (point: GeoPoint) => void;
  /** Changes when the map should fly to the point (a pasted link, «Mening joyim»), not on every pick. */
  focusKey?: number;
  className?: string;
  label?: string;
}

const PIN_SIZE = 30;

export function GeoMap({ point, radiusKm, onPick, focusKey = 0, className, label }: GeoMapProps) {
  const box = useRef<HTMLDivElement | null>(null);
  const map = useRef<LeafletMap | null>(null);
  const pin = useRef<Marker | null>(null);
  const circle = useRef<Circle | null>(null);
  const leaflet = useRef<typeof import("leaflet") | null>(null);
  const pick = useRef(onPick);
  pick.current = onPick;
  const latest = useRef({ point, radiusKm });
  latest.current = { point, radiusKm };
  const drawnRadius = useRef<number | null>(null);

  // draw the pin and the circle for the current props (also right after the map is made)
  const draw = (fly: boolean) => {
    const L = leaflet.current;
    const m = map.current;
    if (!L || !m) return;
    const { point: p, radiusKm: km } = latest.current;
    if (!p) {
      pin.current?.remove();
      circle.current?.remove();
      pin.current = null;
      circle.current = null;
      return;
    }
    if (!pin.current) {
      const icon = L.divIcon({ className: "hr-geo-pin", html: "<span></span>", iconSize: [PIN_SIZE, PIN_SIZE], iconAnchor: [PIN_SIZE / 2, PIN_SIZE] });
      pin.current = L.marker(p, { draggable: true, icon, autoPan: true, keyboard: true }).addTo(m);
      pin.current.on("dragend", () => {
        const at = pin.current?.getLatLng();
        if (at) pick.current([at.lat, at.lng]);
      });
    } else {
      pin.current.setLatLng(p);
    }
    const meters = km != null && Number.isFinite(km) && km > 0 ? km * 1000 : 0;
    if (meters > 0) {
      if (!circle.current) circle.current = L.circle(p, { radius: meters, className: "hr-geo-circle", interactive: false }).addTo(m);
      else circle.current.setLatLng(p).setRadius(meters);
    } else {
      circle.current?.remove();
      circle.current = null;
    }
    const radiusChanged = drawnRadius.current !== null && drawnRadius.current !== meters;
    drawnRadius.current = meters;
    if (fly) {
      // the whole geofence in view, with a margin; a street's zoom when there is no radius
      m.setView(p, meters > 0 ? Math.min(17, Math.max(10, m.getBoundsZoom(L.latLng(p).toBounds(meters * 2.4)))) : 16);
    } else if (radiusChanged && circle.current && !m.getBounds().contains(circle.current.getBounds())) {
      m.fitBounds(circle.current.getBounds(), { padding: [16, 16], maxZoom: 17 });   // the radius grew past the view
    } else if (!m.getBounds().contains(p)) {
      m.panTo(p);
    }
  };

  useEffect(() => {
    let alive = true;
    let observer: ResizeObserver | null = null;
    (async () => {
      const [{ default: L }] = await Promise.all([import("leaflet"), import("leaflet/dist/leaflet.css")]);
      if (!alive || !box.current || map.current) return;
      leaflet.current = L;
      const start = latest.current.point;
      const m = L.map(box.current, { scrollWheelZoom: false, attributionControl: true }).setView(start ?? TASHKENT, start ? 16 : 12);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(m);
      m.attributionControl.setPrefix(false);
      m.on("click", (e) => pick.current([e.latlng.lat, e.latlng.lng]));
      // the wheel scrolls the form until the map is used: then it zooms
      m.once("click focus", () => m.scrollWheelZoom.enable());
      map.current = m;
      draw(Boolean(start));
      // a drawer slides in: the size is known only later
      observer = new ResizeObserver(() => m.invalidateSize());
      observer.observe(box.current);
    })();
    return () => {
      alive = false;
      observer?.disconnect();
      map.current?.remove();
      map.current = null;
      pin.current = null;
      circle.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => draw(false), [point?.[0], point?.[1], radiusKm]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (focusKey) draw(true);
  }, [focusKey]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div ref={box} role="application" aria-label={label} className={cn("hr-geo-map relative isolate h-[300px] w-full min-w-0 overflow-hidden rounded-[12px] border border-line bg-subtle", className)} />;
}
