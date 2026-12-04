"""The company's branches — stores, offices, warehouses: company.yaml `branches:` (docs/staff.md), the one source of truth.

Each branch has an id made from its name (never changed: the staff list names a branch by it), an address, a position
(lat, lon) and a radius in metres (10–1000, 50 by default): where staff check in from, in the next step (attendance
with live location). A branch is never deleted while anyone on the staff list names it; a closed one is made inactive.

The older `company.locations` (names only: the copies of location agents are made from them) keeps working: a location
without an entry here is listed as a branch without a position (`source: locations`); giving it a position or an
address on the Staff page writes its entry here, under the same id.

A position is typed or pasted as "41.2995, 69.2401", or as a Google Maps or Yandex Maps link with the coordinates in
it (`position`). Short links (maps.app.goo.gl, yandex.uz/maps/-/…) carry none until opened: the page asks for the full
link or the numbers. Nothing is fetched from those sites (CLAUDE.md: no scraping).

Every change is written under the same company.yaml lock as people.py and groups.py (switch.locked), keeping the file's
other keys and its header comments.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

from .schema import BRANCH_ID, slug
from .switch import locked, read_company, write_company

RADIUS = (10, 1000)
DEFAULT_RADIUS = 50


class BranchError(ValueError):
    """A change that cannot be made; `code` is a setup_text.TEXT key (branch.*)."""

    def __init__(self, message: str, code: str, **values: Any):
        super().__init__(message)
        self.code, self.values = code, values


def key(value: Any) -> str:
    """For matching names as people type them: letters and digits of any alphabet, case ignored."""
    return re.sub(r"[\W_]", "", str(value or "").casefold())


def _clean(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


# ------------------------------------------------------------------ reading

def _entry(raw: Mapping[str, Any]) -> Dict[str, Any]:
    lat, lon = raw.get("lat"), raw.get("lon")
    return {"id": str(raw.get("id") or "").strip(), "name": str(raw.get("name") or raw.get("id") or "").strip(),
            "address": str(raw.get("address") or ""), "lat": float(lat) if lat is not None else None,
            "lon": float(lon) if lon is not None else None,
            "radius_m": int(raw.get("radius_m") or DEFAULT_RADIUS), "active": raw.get("active", True) is not False,
            "source": "branches"}


def listed(data: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Every branch: company.yaml `branches:` in its order, then each `company.locations` name that has no entry there
    (by id or by name) as a branch without a position. {id, name, address, lat, lon, radius_m, active, source}."""
    out = [_entry(b) for b in data.get("branches") or [] if isinstance(b, Mapping) and b.get("id")]
    ids, names = {b["id"] for b in out}, {key(b["name"]) for b in out}
    for name in (data.get("company") or {}).get("locations") or []:
        name = str(name).strip()
        bid = slug(name, "branch")
        if not name or bid in ids or key(name) in names:
            continue
        ids.add(bid)
        names.add(key(name))
        out.append({"id": bid, "name": name, "address": "", "lat": None, "lon": None, "radius_m": DEFAULT_RADIUS,
                    "active": True, "source": "locations"})
    return out


def branches(company_dir: Path) -> List[Dict[str, Any]]:
    return listed(read_company(Path(company_dir) / "company.yaml")[1])


def find(entries: List[Dict[str, Any]], value: Any) -> Optional[Dict[str, Any]]:
    """The branch a person or a file names: its id, or its name in any case and spacing."""
    text = str(value or "").strip()
    if not text:
        return None
    return next((b for b in entries if b["id"] == text), None) or \
        next((b for b in entries if key(b["name"]) == key(text) or b["id"] == slug(text, "")), None)


# ------------------------------------------------------------------ a position, typed or from a maps link

_NUMBER = r"[-+]?\d{1,3}(?:\.\d+)?"
_PAIR = re.compile(rf"^\s*({_NUMBER})\s*[,; ]\s*({_NUMBER})\s*$")
_AT = re.compile(rf"@({_NUMBER}),({_NUMBER})(?:,|$)")                 # google.com/maps/place/…/@41.29,69.24,17z
_BANG = re.compile(rf"!3d({_NUMBER})!4d({_NUMBER})")                   # google.com/maps/…/data=…!3d41.29!4d69.24
SHORT = ("maps.app.goo.gl", "goo.gl", "g.co")


def _pair(text: str) -> Optional[Tuple[float, float]]:
    m = _PAIR.match(text)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _checked(lat: float, lon: float) -> Tuple[float, float]:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        raise BranchError("not a position on the map", "branch.position")
    return round(lat, 6), round(lon, 6)


def position(value: Any) -> Optional[Tuple[float, float]]:
    """(lat, lon) from what a person typed or pasted: "41.2995, 69.2401" (or with a space or a semicolon), a Google
    Maps link (…/@41.2995,69.2401,17z · ?q=41.2995,69.2401 · ?query= · !3d…!4d…), a Yandex Maps link (?ll=69.2401,41.2995
    · ?pt= · whatshere[point]= — Yandex writes the longitude first), or geo:41.2995,69.2401. None for nothing typed;
    BranchError branch.position for anything else (branch.short_link for a short link, which has no numbers in it)."""
    text = str(value or "").strip()
    if not text:
        return None
    if len(text) > 2000:
        raise BranchError("too long", "branch.position")
    found = _pair(text.replace("，", ","))
    if found:
        return _checked(*found)
    if text.lower().startswith("geo:"):
        found = _pair(unquote(text[4:]).split(";")[0].split("?")[0])
        if found:
            return _checked(*found)
        raise BranchError("unreadable geo link", "branch.position")
    url = text if "://" in text else "https://" + text
    try:
        parts = urlsplit(url)
    except ValueError:
        raise BranchError("not a link", "branch.position") from None
    host = (parts.hostname or "").lower()
    path = unquote(parts.path)
    query = parse_qs(parts.query)
    if host in SHORT or ("yandex." in host and "/maps/-/" in path):
        raise BranchError("a short link", "branch.short_link")
    if "yandex." in host or host.endswith("ya.ru"):
        for name in ("pt", "whatshere[point]", "ll"):              # the placemark, the point clicked, the centre
            for v in query.get(name, []):
                found = _pair(unquote(v).split("~")[0])
                if found:
                    return _checked(found[1], found[0])                # Yandex: longitude, latitude
        raise BranchError("no coordinates in the link", "branch.position")
    if "google." in host or host.startswith("maps."):
        whole = unquote(parts.path + "?" + parts.query + "#" + parts.fragment)
        m = _BANG.search(whole)                                         # the place itself, when the link has it
        if m:
            return _checked(float(m.group(1)), float(m.group(2)))
        for name in ("q", "query", "ll", "center", "destination", "daddr"):
            for v in query.get(name, []):
                found = _pair(unquote(v).replace("loc:", ""))
                if found:
                    return _checked(*found)
        m = _AT.search(path)
        if m:
            return _checked(float(m.group(1)), float(m.group(2)))
        raise BranchError("no coordinates in the link", "branch.position")
    raise BranchError("not a position or a maps link", "branch.position")


def radius(value: Any) -> int:
    """The radius in whole metres, RADIUS[0]–RADIUS[1]; DEFAULT_RADIUS when not given."""
    if value is None or str(value).strip() == "":
        return DEFAULT_RADIUS
    try:
        n = float(str(value).strip().replace(",", "."))
    except ValueError:
        raise BranchError("not a number", "branch.radius") from None
    if n != n or not RADIUS[0] <= n <= RADIUS[1]:
        raise BranchError("out of bounds", "branch.radius")
    return int(round(n))


# ------------------------------------------------------------------ changing

def _new_id(data: Mapping[str, Any], name: str) -> str:
    taken = {b["id"] for b in listed(data)}
    base = slug(name, "branch")[:36].strip("-") or "branch"
    bid, n = base, 2
    while bid in taken:
        bid, n = f"{base}-{n}", n + 1
    if not re.fullmatch(BRANCH_ID, bid):
        raise BranchError(f"'{bid}' cannot be a branch id", "branch.name")
    return bid


def _fields(raw: Mapping[str, Any], before: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """A branch's fields as company.yaml keeps them, from what the page sent (missing ones keep `before`'s)."""
    before = before or {}
    name = _clean(raw.get("name"), 100) if "name" in raw else str(before.get("name") or "")
    if not name:
        raise BranchError("a branch needs a name", "branch.name")
    address = _clean(raw.get("address"), 200) if "address" in raw else str(before.get("address") or "")
    if "position" in raw:
        pos = position(raw.get("position"))
    elif "lat" in raw or "lon" in raw:
        pos = position(f"{raw.get('lat')}, {raw.get('lon')}") if raw.get("lat") not in (None, "") else None
    else:
        pos = (before["lat"], before["lon"]) if before.get("lat") is not None else None
    out: Dict[str, Any] = {"name": name, "address": address}
    if pos:
        out["lat"], out["lon"] = pos
    out["radius_m"] = radius(raw.get("radius_m")) if "radius_m" in raw else int(before.get("radius_m") or DEFAULT_RADIUS)
    out["active"] = bool(raw.get("active", before.get("active", True)))
    return out


def _write(path: Path, header: List[str], data: Dict[str, Any], entry: Dict[str, Any]) -> Dict[str, Any]:
    from .schema import Branch
    try:
        Branch(**entry)
    except ValueError as exc:
        raise BranchError(str(exc).splitlines()[0], "branch.invalid") from None
    write_company(path, header, data)
    return _entry(entry)


@locked
def add(company_dir: Path, fields: Mapping[str, Any]) -> Dict[str, Any]:
    """A new branch: {name, address, position (text or a maps link) or lat/lon, radius_m, active}. Its id is made from
    its name. A name already listed (a branch or a location) is refused."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    clean = _fields(fields)
    if any(key(b["name"]) == key(clean["name"]) for b in listed(data)):
        raise BranchError(f"'{clean['name']}' is listed already", "branch.taken", name=clean["name"])
    entry = {"id": _new_id(data, clean["name"]), **clean}
    if data.get("branches") is None:
        data["branches"] = []
    data["branches"].append(entry)
    return _write(path, header, data, entry)


@locked
def change(company_dir: Path, bid: str, fields: Mapping[str, Any]) -> Dict[str, Any]:
    """A branch's name, address, position, radius or active switch. Its id stays. A location without an entry gets one."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    current = next((b for b in listed(data) if b["id"] == str(bid)), None)
    if current is None:
        raise BranchError(f"no branch '{bid}'", "branch.missing")
    clean = _fields(fields, current)
    if any(b["id"] != current["id"] and key(b["name"]) == key(clean["name"]) for b in listed(data)):
        raise BranchError(f"'{clean['name']}' is listed already", "branch.taken", name=clean["name"])
    entry = next((b for b in data.get("branches") or [] if isinstance(b, dict) and str(b.get("id")) == current["id"]), None)
    if entry is None:                                      # a location: its own entry from now on, same id
        entry = {"id": current["id"]}
        if data.get("branches") is None:
            data["branches"] = []
        data["branches"].append(entry)
    for k in ("lat", "lon"):
        entry.pop(k, None)
    entry.update(clean)
    return _write(path, header, data, entry)


@locked
def remove(company_dir: Path, bid: str) -> Dict[str, Any]:
    """Forget a branch nobody on the staff list names (the caller checks that). A location stays in company.locations
    (the location agents' copies are made from it): it is refused here."""
    path = Path(company_dir) / "company.yaml"
    header, data = read_company(path)
    current = next((b for b in listed(data) if b["id"] == str(bid)), None)
    if current is None:
        raise BranchError(f"no branch '{bid}'", "branch.missing")
    if current["source"] == "locations" or any(slug(str(x), "branch") == current["id"]
                                               for x in (data.get("company") or {}).get("locations") or []):
        raise BranchError("a location of the company", "branch.location", name=current["name"])
    data["branches"] = [b for b in data.get("branches") or [] if not (isinstance(b, dict) and str(b.get("id")) == current["id"])]
    if not data["branches"]:
        data.pop("branches")
    write_company(path, header, data)
    return current
