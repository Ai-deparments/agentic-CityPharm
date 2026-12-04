"""Hikvision (attendance terminals and video recorders on the company's own network): answers the attendance and cctv
contracts (marketplace/capabilities). Only reads.

HIKVISION_MODE=mock   the contracts' demo answers, so departments work before the devices are connected.
HIKVISION_MODE=real   ISAPI, the HTTP interface of each device, over the company's own network (the runtime runs on the
                      company's server, in the same network as the devices):
  HIKVISION_HOSTS           the devices, comma separated: 192.168.1.20, 192.168.1.21:8080, https://192.168.1.30; a branch
                            after "=" says where a device stands: 192.168.1.20=Chilonzor
  HIKVISION_USER/_PASSWORD  one device account that may read (the same on every device), sent by HTTP Digest
  HIKVISION_WORK_START      optional: when the working day begins ("09:00"); arrivals after it are late. Without it lateness
                            is not known (late_minutes null): the terminals do not hold the schedules.
  Hikvision's ISAPI guide is behind its partner portal (tpp.hikvision.com), so the endpoint and field names below come from
  community sources and the real devices' answers recorded by the open-source hikvision_next project (read 13.10.2026).
  Verify them on the first device: ./bin/agentco check hikvision --real.
  - GET  /ISAPI/System/deviceInfo                    what each device is: deviceType (NVR, DVR, IPCamera, …), deviceName
  - POST /ISAPI/AccessControl/AcsEvent?format=json   a terminal's events of the day: AcsEventCond {searchID,
         searchResultPosition, maxResults 30 (some models give fewer a page), major 5 (events), minor 0 (all of them),
         startTime/endTime with the company's offset, picEnable false} → AcsEvent {responseStatusStrg (MORE = more pages),
         InfoList [{employeeNoString, name, time, attendanceStatus}]}
  - POST /ISAPI/AccessControl/UserInfo/Search?format=json   the people registered on a terminal: UserInfoSearchCond →
         UserInfoSearch {responseStatusStrg, UserInfo [{employeeNo, name, userType}]}: who was expected
  - GET  /ISAPI/ContentMgmt/InputProxy/channels        a recorder's IP cameras (id, name)
  - GET  /ISAPI/ContentMgmt/InputProxy/channels/status whether each is online (online true/false): the least certain name
  - GET  /ISAPI/System/Video/inputs/channels            a DVR's analog cameras (resDesc "NO VIDEO" = no picture)
  - GET  /ISAPI/ContentMgmt/Storage                     the recorder's disks (hddList/hdd: status ok, error, unformatted, …)
  A device that does not answer is reported as not reachable; the others still answer. No picture or video is read,
  nothing on a device is changed, nothing is stored.
  - explore (agentco/explore.py): other reads on one device chosen by address or branch (EXPLORE below, unverified).
"""

from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as dtime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

from agentco import contracts

MODE = os.environ.get("HIKVISION_MODE", "mock")
PAGE = 30                                        # results a page: some terminals give at most 10–30 whatever is asked
MAX_EVENTS = 6000                                # a terminal's events of one day
MAX_USERS = 5000
MAX_BODY = 5 * 2 ** 20
RECORDER = ("NVR", "DVR", "HVR", "DVS", "HYBIRD", "HYBRID", "MVR")       # deviceType of recorders ("HybirdNVR" sic)
CAMERA = ("IPC", "CAMERA", "DOME", "PTZ", "ZOOM", "THERMAL", "BULLET")
DISK_FINE = {"ok", "idle", "sleep", "sleeping", "normal"}
STATUSES = {"checkIn", "checkOut", "breakOut", "breakIn", "overtimeIn", "overtimeOut"}

_kinds: Dict[str, Dict[str, Any]] = {}           # what each device turned out to be, kept while the runtime runs


class HikError(RuntimeError):
    pass


class Unsupported(HikError):
    """The device has no such function (or this account may not use it)."""


class Unreachable(HikError):
    pass


def _today() -> date:
    from agentco.runtime.clock import company_date
    return company_date()


def _now() -> datetime:
    from agentco.runtime.clock import company_now
    return company_now()


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _missing() -> Optional[Dict[str, Any]]:
    needs = [v for v in ("HIKVISION_HOSTS", "HIKVISION_USER", "HIKVISION_PASSWORD") if not os.environ.get(v)]
    if not needs:
        return None
    return {"error": f"Hikvision is not connected yet: {', '.join(needs)} missing in .env (the devices' addresses on the "
                     "company network and a device account that may read)", "needs": needs}


def _clean(text: str) -> str:
    password = os.environ.get("HIKVISION_PASSWORD")
    return text.replace(password, "***") if password else text


def _hosts() -> List[Tuple[str, Optional[str]]]:
    out = []
    for part in os.environ.get("HIKVISION_HOSTS", "").replace(";", ",").split(","):
        addr, _, branch = part.strip().partition("=")
        addr = addr.strip().rstrip("/")
        if addr:
            out.append((addr, branch.strip() or None))
    return out


def _work_start() -> Optional[dtime]:
    value = os.environ.get("HIKVISION_WORK_START", "").strip()
    try:
        hour, minute = value.split(":")[:2]
        return dtime(int(hour), int(minute))
    except ValueError:
        return None


def _plain(root: ET.Element) -> ET.Element:
    for el in root.iter():
        el.tag = el.tag.split("}", 1)[-1]                            # ISAPI answers in two namespaces: names only
    return root


class Device:
    """One device on the network, asked with the company's device account (HTTP Digest)."""

    def __init__(self, addr: str, branch: Optional[str]):
        import httpx
        self.addr, self.branch = addr, branch
        self.base = addr if "://" in addr else f"http://{addr}"
        self.auth = httpx.DigestAuth(os.environ.get("HIKVISION_USER", ""), os.environ.get("HIKVISION_PASSWORD", ""))
        self.name: Optional[str] = None
        self.kind: Optional[str] = None

    def ask(self, method: str, path: str, body: Any = None):
        import httpx
        try:
            r = httpx.request(method, self.base + path, json=body, auth=self.auth, timeout=httpx.Timeout(20.0, connect=5.0),
                              headers={"Accept": "application/json, application/xml"},
                              verify=False)                          # devices on the LAN carry self-signed certificates
        except httpx.HTTPError as exc:
            raise Unreachable(f"{self.addr} did not answer ({type(exc).__name__})") from None
        if r.status_code == 401:
            raise HikError(f"{self.addr} refused HIKVISION_USER / HIKVISION_PASSWORD (or the account is locked after wrong "
                           "passwords)")
        if len(r.content) > MAX_BODY:
            raise HikError(f"{self.addr} sent an answer too large to read ({path})")
        if r.status_code in (403, 404, 405, 501):                   # devices answer 403 to what they do not have
            raise Unsupported(f"{self.addr} does not give {path.split('?')[0]} (HTTP {r.status_code}: the device has no "
                              "such function, or the account may not use it)")
        if r.status_code >= 400:
            said = self._said(r)
            if "notsupport" in said.lower() or "invalid operation" in said.lower():
                raise Unsupported(f"{self.addr} has no {path.split('?')[0]} ({said})")
            raise HikError(f"{self.addr} answered {r.status_code} to {path.split('?')[0]}: {said}")
        return r

    @staticmethod
    def _said(r) -> str:
        """The device's own words for a refusal (ISAPI ResponseStatus, in JSON or XML)."""
        try:
            data = r.json()
        except ValueError:
            data = None
        parts: List[Any] = []
        if isinstance(data, dict):
            parts = [data.get(k) for k in ("statusString", "subStatusCode", "errorMsg")]
        else:
            raw = r.content or b""
            if raw.lstrip().startswith(b"<") and b"<!DOCTYPE" not in raw[:4096] and b"<!ENTITY" not in raw:
                try:
                    root = _plain(ET.fromstring(raw))
                    parts = [root.findtext(k) for k in ("statusString", "subStatusCode")]
                except ET.ParseError:
                    pass
        return _clean(" ".join(str(x) for x in parts if x) or f"HTTP {r.status_code}")[:200]

    def xml(self, path: str) -> ET.Element:
        raw = self.ask("GET", path).content
        if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
            raise HikError(f"{self.addr} sent XML with a DOCTYPE ({path})")
        try:
            return _plain(ET.fromstring(raw))
        except ET.ParseError:
            raise HikError(f"{self.addr} sent an answer that is not XML ({path})") from None

    def json(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        r = self.ask("POST", path, body)
        try:
            data = r.json()
        except ValueError:
            raise HikError(f"{self.addr} sent an answer that is not JSON ({path.split('?')[0]})") from None
        if isinstance(data, dict) and data.get("statusCode") not in (None, 1, "1") and not any(
                k in data for k in ("AcsEvent", "UserInfoSearch")):
            said = _clean(" ".join(str(data[k]) for k in ("statusString", "subStatusCode") if data.get(k)))[:200]
            if "notSupport" in said or "Invalid Operation" in said:
                raise Unsupported(f"{self.addr} has no {path.split('?')[0]} ({said})")
            raise HikError(f"{self.addr} refused {path.split('?')[0]}: {said}")
        return data if isinstance(data, dict) else {}

    def describe(self) -> str:
        """What the device is: recorder, camera or terminal (anything else is asked for attendance events)."""
        info = self.xml("/ISAPI/System/deviceInfo")
        kind_of = (info.findtext("deviceType") or "").upper()
        self.name = (info.findtext("deviceName") or "").strip() or None
        self.kind = ("recorder" if any(k in kind_of for k in RECORDER) else
                     "camera" if any(k in kind_of for k in CAMERA) else "terminal")
        _kinds[self.addr] = {"kind": self.kind, "name": self.name}
        return self.kind

    def summary(self, **more: Any) -> Dict[str, Any]:
        known = _kinds.get(self.addr) or {}
        return {"host": self.addr, "branch": self.branch, "name": self.name or known.get("name"),
                "kind": self.kind or known.get("kind"), **more}


def _devices() -> List[Device]:
    return [Device(addr, branch) for addr, branch in _hosts()]


def _each(devices: List[Device], work) -> List[Any]:
    """The same question to every device at once: one that does not answer costs its own timeout, not everyone's."""
    if not devices:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(devices))) as pool:
        return list(pool.map(work, devices))


# ------------------------------------------------------------------ cameras

def _channel_states(dev: Device) -> Optional[Dict[str, bool]]:
    """Per IP channel id: online or not. None = the recorder did not say (unknown, not offline)."""
    try:
        root = dev.xml("/ISAPI/ContentMgmt/InputProxy/channels/status")
    except HikError:
        return None
    out: Dict[str, bool] = {}
    for el in root.iter():
        cid = el.findtext("id")
        online, detected = el.findtext("online"), el.findtext("chanDetectResult")
        if cid is None or (online is None and detected is None):
            continue
        out[cid.strip()] = online.strip().lower() == "true" if online is not None else detected.strip() == "connect"
    return out


def _disks(dev: Device) -> Optional[List[Dict[str, Any]]]:
    try:
        root = dev.xml("/ISAPI/ContentMgmt/Storage")
    except Unsupported:
        return None

    def gb(value: Optional[str]) -> Optional[float]:
        try:
            return round(int(value or "") / 1024, 1)                 # ISAPI gives MB
        except ValueError:
            return None
    return [{"name": h.findtext("hddName") or f"hdd{h.findtext('id')}", "status": (h.findtext("status") or "unknown").strip(),
             "capacity_gb": gb(h.findtext("capacity")), "free_gb": gb(h.findtext("freeSpace"))} for h in root.iter("hdd")]


def _camera(dev: Device, cid: str, name: str, state: str, now: str) -> Dict[str, Any]:
    return {"id": cid, "name": name, "branch": dev.branch, "online": state == "online", "last_seen": now if state == "online" else None,
            "status": state, "recorder": dev.name}


def _cameras_of(dev: Device) -> Dict[str, Any]:
    now = _stamp()
    try:
        kind = dev.describe()
    except HikError as exc:
        known = _kinds.get(dev.addr) or {}
        if known.get("kind") == "terminal":
            return {"device": dev.summary(reachable=False, error=_clean(str(exc))), "cameras": []}
        name = known.get("name") or f"Device {dev.addr}"
        return {"device": dev.summary(reachable=False, error=_clean(str(exc))),
                "cameras": [dict(_camera(dev, dev.addr, name, "unreachable", now), recorder=known.get("name"))]}
    if kind == "terminal":
        return {"device": dev.summary(reachable=True), "cameras": []}
    if kind == "camera":
        return {"device": dev.summary(reachable=True), "cameras": [_camera(dev, dev.addr, dev.name or dev.addr, "online", now)]}
    cameras: List[Dict[str, Any]] = []
    notes = []
    try:
        digital = dev.xml("/ISAPI/ContentMgmt/InputProxy/channels").findall(".//InputProxyChannel")
    except Unsupported:
        digital = []
    states = _channel_states(dev) if digital else {}
    if states is None:
        notes.append("the recorder did not say which IP cameras are online")
        states = {}
    for ch in digital:
        cid = (ch.findtext("id") or "").strip()
        state = {True: "online", False: "offline"}.get(states.get(cid), "unknown")
        cameras.append(_camera(dev, f"{dev.addr}/D{cid}", (ch.findtext("name") or "").strip() or f"D{cid}", state, now))
    try:
        analog = dev.xml("/ISAPI/System/Video/inputs/channels").findall(".//VideoInputChannel")
    except Unsupported:
        analog = []
    for ch in analog:
        if (ch.findtext("videoInputEnabled") or "true").strip().lower() == "false":
            continue
        picture = (ch.findtext("resDesc") or "").strip()
        state = "offline" if picture.upper() == "NO VIDEO" else "online" if picture else "unknown"
        cid = (ch.findtext("id") or "").strip()
        cameras.append(_camera(dev, f"{dev.addr}/A{cid}", (ch.findtext("name") or "").strip() or f"A{cid}", state, now))
    disks = _disks(dev)
    return {"device": dev.summary(reachable=True, disks=disks, **({"note": "; ".join(notes)} if notes else {})),
            "cameras": cameras}


def _real_camera_status(branch=None) -> Dict[str, Any]:
    found = _each(_devices(), _cameras_of)
    if found and all(f["device"].get("kind") == "terminal" for f in found):
        return {"error": "None of the devices in HIKVISION_HOSTS is a video recorder or camera (only terminals)", "unavailable": True}
    cameras = [c for f in found for c in f["cameras"]]
    if branch:
        wanted = branch.strip().casefold()
        cameras = [c for c in cameras if wanted in (c["branch"] or "").casefold() or wanted in c["name"].casefold()]
    devices = [f["device"] for f in found if f["device"].get("kind") != "terminal"]
    troubles = [dict(d, recorder=r.get("name") or r["host"]) for r in devices for d in r.get("disks") or []
                if d["status"].lower() not in DISK_FINE]
    unknown = sum(1 for c in cameras if c["status"] == "unknown")
    return {"cameras": cameras, "offline": sum(1 for c in cameras if c["status"] in ("offline", "unreachable")), "unknown": unknown,
            "devices": devices, "disk_problems": troubles, "as_of": _stamp(),
            "note": "From the Hikvision devices themselves: last_seen = now for a camera that is online; the devices do not say "
                    "since when one is offline (null). status unreachable = the device did not answer (counted as offline); "
                    "unknown = the recorder did not say (not counted)" + ("; disk_problems = recorder disks not ok" if troubles else "")}


# ------------------------------------------------------------------ attendance

def _pages(dev: Device, path: str, wrapper: str, cond: Dict[str, Any], key: str, limit: int) -> Tuple[List[Dict[str, Any]], bool]:
    out: List[Dict[str, Any]] = []
    search = uuid.uuid4().hex
    while len(out) < limit:
        data = dev.json(path, {wrapper: dict(cond, searchID=search, searchResultPosition=len(out), maxResults=PAGE)})
        block = next((v for v in data.values() if isinstance(v, dict)), {})
        rows = block.get(key) or []
        rows = [x for x in (rows if isinstance(rows, list) else [rows]) if isinstance(x, dict)]
        out += rows
        if str(block.get("responseStatusStrg") or "").upper() != "MORE" or not rows:
            return out, True
    return out, False


def _offset(day: date) -> str:
    from agentco.runtime.clock import company_tz
    zone = company_tz()
    noon = datetime.combine(day, dtime(12))
    moment = noon.replace(tzinfo=zone) if zone else noon.astimezone()
    minutes = int(moment.utcoffset().total_seconds() // 60)        # type: ignore[union-attr]
    sign = "+" if minutes >= 0 else "-"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def _local(value: Any) -> Optional[datetime]:
    """A device's time ("2026-10-13T08:52:13+05:00") as the company's local time."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo:
        from agentco.runtime.clock import local
        moment = local(moment)
    return moment


def _attendance_of(dev: Device, day: date) -> Dict[str, Any]:
    try:
        kind = dev.describe()
    except HikError as exc:
        known = (_kinds.get(dev.addr) or {}).get("kind")
        return {"device": dev.summary(reachable=False, error=_clean(str(exc))), "skip": known in ("recorder", "camera")}
    if kind != "terminal":
        return {"device": dev.summary(reachable=True), "skip": True}
    offset = _offset(day)
    try:
        events, whole = _pages(dev, "/ISAPI/AccessControl/AcsEvent?format=json", "AcsEventCond",
                               {"major": 5, "minor": 0, "startTime": f"{day.isoformat()}T00:00:00{offset}",
                                "endTime": f"{day.isoformat()}T23:59:59{offset}", "picEnable": False}, "InfoList", MAX_EVENTS)
    except Unsupported as exc:
        return {"device": dev.summary(reachable=True, error=_clean(str(exc))), "skip": True}
    except HikError as exc:
        return {"device": dev.summary(reachable=False, error=_clean(str(exc)))}
    try:
        users, _ = _pages(dev, "/ISAPI/AccessControl/UserInfo/Search?format=json", "UserInfoSearchCond", {}, "UserInfo", MAX_USERS)
    except HikError:
        users = None                                                 # who was expected is not known here
    return {"device": dev.summary(reachable=True, events=len(events), people=None if users is None else len(users),
                                  **({} if whole else {"partial": "more events than were read"})),
            "events": events, "users": users}


def _real_attendance_day(day_asked=None, branch=None) -> Dict[str, Any]:
    day = date.fromisoformat(day_asked) if day_asked else _today()
    found = _each(_devices(), lambda dev: _attendance_of(dev, day))
    terminals = [f for f in found if not f.get("skip")]
    answered = [f for f in terminals if f["device"].get("reachable")]
    silent = [f["device"] for f in terminals if not f["device"].get("reachable")]
    if not answered:
        if silent:
            return {"error": "No Hikvision terminal answered: " + "; ".join(d.get("error") or d["host"] for d in silent)}
        return {"error": "None of the devices in HIKVISION_HOSTS keeps attendance events (only recorders or cameras)",
                "unavailable": True}
    people: Dict[str, Dict[str, Any]] = {}
    for f in answered:
        where = f["device"]["branch"]
        for u in f["users"] or []:
            valid = u.get("Valid") if isinstance(u.get("Valid"), dict) else {}
            if str(u.get("userType") or "normal") != "normal" or valid.get("enable") is False:
                continue                                             # visitors and blocked people are not staff
            number = str(u.get("employeeNo") or "").strip()
            if number:
                people.setdefault(number, {"name": u.get("name"), "branch": where, "seen": []})
        for e in f["events"]:
            number = str(e.get("employeeNoString") or e.get("employeeNo") or "").strip()
            moment = _local(e.get("time"))
            if not number or moment is None or moment.date() != day:
                continue                                             # a stranger, a door or an alarm: not a person's pass
            person = people.setdefault(number, {"name": None, "branch": where, "seen": []})
            person["name"] = person["name"] or e.get("name")
            person["seen"].append((moment, str(e.get("attendanceStatus") or ""), where))
    start, now = _work_start(), _now()
    begins = datetime.combine(day, start) if start else None
    rows = []
    for number, p in people.items():
        seen = sorted(p["seen"], key=lambda s: s[0])
        row: Dict[str, Any] = {"employee": p["name"] or f"#{number}", "employee_no": number,
                               "branch": seen[0][2] if seen else p["branch"], "check_in": None, "check_out": None,
                               "passes": len(seen)}
        if seen:
            marked = any(s[1] in STATUSES for s in seen)
            first = next((s for s in seen if s[1] == "checkIn"), seen[0])
            if marked:
                last = seen[-1] if seen[-1][1] in ("checkOut", "overtimeOut") else None
            else:                                                    # the terminal does not tell in from out
                last = seen[-1] if len(seen) > 1 and day < now.date() else None
            late = int((first[0] - begins).total_seconds() // 60) if begins else None
            row.update(check_in=first[0].strftime("%H:%M"), check_out=last[0].strftime("%H:%M") if last else None,
                       status="late" if late and late > 0 else "present", late_minutes=max(late, 0) if late is not None else None)
            if not marked and not last:
                row["last_pass"] = seen[-1][0].strftime("%H:%M")
        else:
            row.update(status="absent", late_minutes=None)
            if begins and day == now.date() and now < begins:
                row["shift_started"] = False
        rows.append(row)
    if branch:
        wanted = branch.strip().casefold()
        rows = [r for r in rows if wanted in (r["branch"] or "").casefold()]
    order = {"late": 0, "absent": 1, "present": 2}
    rows.sort(key=lambda r: (order[r["status"]], r["employee"]))
    count = {s: sum(1 for r in rows if r["status"] == s) for s in order}
    answer: Dict[str, Any] = {
        "date": day.isoformat(), "people": rows,
        "summary": {"present": count["present"], "late": count["late"], "absent": count["absent"]},
        "devices": [f["device"] for f in found if f["device"].get("kind") in ("terminal", None)],
        "note": "From the Hikvision terminals: check_in = first pass of the day, check_out = the last pass marked as a "
                "check-out (a terminal that does not mark in and out gives last_pass instead, and a check-out only for past "
                "days); absent = registered on a terminal but no pass that day (the terminals know no schedules, days off "
                "or leave). " + ("late = after HIKVISION_WORK_START " + start.strftime("%H:%M") if start else
                                 "Lateness is not known: set HIKVISION_WORK_START (e.g. 09:00) to count it")}
    if any(f.get("users") is None for f in answered):
        answer["note"] += ". A terminal did not list its people: who is absent may be incomplete"
    if silent:
        answer["partial"] = ("did not answer: " + ", ".join(d["host"] for d in silent) +
                             " — people who pass only there are missing")
    return answer


def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except HikError as exc:
        return {"error": _clean(str(exc))}
    except ValueError as exc:                                         # a date that is not YYYY-MM-DD
        return {"error": f"Hikvision: {exc}"}


def attendance_day(date=None, branch=None):
    """Attendance for one day (default today): each employee's arrival, departure and status (present, late, absent, off)."""
    return _answer("attendance", "attendance_day", _real_attendance_day, date, branch)


def camera_status(branch=None):
    """Every camera: online or offline, and when it was last seen."""
    return _answer("cctv", "camera_status", _real_camera_status, branch)


# ------------------------------------------------------------------ explore

# What an agent may read on one device when the questions above do not reach it (agentco/explore.py). Hikvision's ISAPI
# guide is behind its partner portal, so these names come from the same community sources as above (hikvision_next, read
# 13–14.10.2026) and are NOT verified on a device yet: a device that lacks one answers that it does not give it. Only
# GETs and the searches ISAPI does with POST (events, people, a count of events); never a PUT or DELETE (settings,
# reboots, doors, people on the device), never a picture, a video or a live stream. `device` picks one device of
# HIKVISION_HOSTS by its address or branch, nothing else can be reached.
DEVICE = "one device: its address or branch (see devices); not needed when there is one"
SEARCH = {"searchResultPosition": "0, then 30 … for the next page", "maxResults": "≤ 50 (some terminals give 10–30 a page)"}
WHEN = "YYYY-MM-DD (the whole day) or YYYY-MM-DDTHH:MM:SS, in the company's time"
EXPLORE = [
    {"id": "device_info", "method": "GET", "path": "/ISAPI/System/deviceInfo",
     "about": "what the device is: name, model, type (NVR, DVR, camera, terminal), serial number, firmware",
     "params": {"device": DEVICE}},
    {"id": "device_status", "method": "GET", "path": "/ISAPI/System/status",
     "about": "the device's health: CPU and memory use, time since it started", "params": {"device": DEVICE}},
    {"id": "device_time", "method": "GET", "path": "/ISAPI/System/time",
     "about": "the device's clock: its local time, time zone and how it is set (NTP or by hand)", "params": {"device": DEVICE}},
    {"id": "storage", "method": "GET", "path": "/ISAPI/ContentMgmt/Storage",
     "about": "a recorder's storage: disks (status ok/error/unformatted, capacity and free space in MB) and network storage",
     "params": {"device": DEVICE}},
    {"id": "disks", "method": "GET", "path": "/ISAPI/ContentMgmt/Storage/hdd", "about": "a recorder's disks only",
     "params": {"device": DEVICE}},
    {"id": "ip_cameras", "method": "GET", "path": "/ISAPI/ContentMgmt/InputProxy/channels",
     "about": "a recorder's IP cameras: channel id, name, the camera's address and protocol", "params": {"device": DEVICE}},
    {"id": "ip_camera", "method": "GET", "path": "/ISAPI/ContentMgmt/InputProxy/channels/{id}",
     "about": "one IP camera channel of a recorder", "params": {"device": DEVICE, "id": "channel id (ip_cameras)"}},
    {"id": "ip_camera_status", "method": "GET", "path": "/ISAPI/ContentMgmt/InputProxy/channels/status",
     "about": "whether each IP camera of a recorder is online (online, chanDetectResult)", "params": {"device": DEVICE}},
    {"id": "analog_cameras", "method": "GET", "path": "/ISAPI/System/Video/inputs/channels",
     "about": "a DVR's analog cameras: name, enabled, picture format (resDesc NO VIDEO = no picture)",
     "params": {"device": DEVICE}},
    {"id": "access_events", "method": "POST", "path": "/ISAPI/AccessControl/AcsEvent?format=json", "wrap": "AcsEventCond",
     "about": "a terminal's events in a period (passes by face, finger or card, door events): employeeNoString, name, "
              "time, attendanceStatus (checkIn, checkOut, breakOut, breakIn …), major/minor kind; no pictures",
     "params": {"device": DEVICE, "startTime": WHEN, "endTime": WHEN, "employeeNoString": "one person's number",
                "major": "5 = access events (default), 0 = all", "minor": "0 = every kind (default), 75 = face passed …",
                **SEARCH}},
    {"id": "access_event_count", "method": "POST", "path": "/ISAPI/AccessControl/AcsEventTotalNum?format=json",
     "wrap": "AcsEventTotalNumCond", "about": "how many events a terminal has in a period (totalNum)",
     "params": {"device": DEVICE, "startTime": WHEN, "endTime": WHEN, "employeeNoString": "one person's number",
                "major": "5 (default)", "minor": "0 (default)"}},
    {"id": "people", "method": "POST", "path": "/ISAPI/AccessControl/UserInfo/Search?format=json",
     "wrap": "UserInfoSearchCond",
     "about": "people registered on a terminal: employeeNo, name, userType (normal, visitor, blockList), validity, "
              "doors and their rights (PINs and pictures left out)",
     "params": {"device": DEVICE, "EmployeeNoList": '[{"employeeNo": "…"}] for certain people', **SEARCH}},
    {"id": "people_count", "method": "GET", "path": "/ISAPI/AccessControl/UserInfo/Count?format=json",
     "about": "how many people, faces, fingerprints and cards a terminal holds", "params": {"device": DEVICE}},
    {"id": "door_status", "method": "GET", "path": "/ISAPI/AccessControl/AcsWorkStatus?format=json",
     "about": "a terminal's state now: door lock and door sensor, card readers online, tamper, alarms",
     "params": {"device": DEVICE}},
]
HIDDEN = ("password", "passwd", "picture", "faceurl", "picurl", "cardno")   # PINs, pictures and card numbers never pass


def _hidden(data: Any) -> Any:
    if isinstance(data, list):
        return [_hidden(x) for x in data]
    if isinstance(data, dict):
        return {k: _hidden(v) for k, v in data.items() if not any(h in str(k).lower() for h in HIDDEN)}
    return data


def _tree(el: ET.Element) -> Any:
    """An ISAPI XML element as JSON: a leaf's text, or its children by name (a name that repeats = a list)."""
    children = list(el)
    if not children:
        return (el.text or "").strip()
    out: Dict[str, Any] = {}
    for child in children:
        value = _tree(child)
        if child.tag not in out:
            out[child.tag] = value
        elif isinstance(out[child.tag], list):
            out[child.tag].append(value)
        else:
            out[child.tag] = [out[child.tag], value]
    return out


def _chosen(choice: Any) -> Device:
    """The device asked for, only one of HIKVISION_HOSTS: by its address or its branch."""
    hosts = _hosts()
    names = ", ".join(f"{a} ({b})" if b else a for a, b in hosts)
    if choice in (None, ""):
        if len(hosts) == 1:
            return Device(*hosts[0])
        raise HikError(f"say which device (params.device): {names}")
    wanted = str(choice).strip().rstrip("/")
    found = [h for h in hosts if h[0] == wanted] or [h for h in hosts if h[1] and h[1].casefold() == wanted.casefold()]
    if len(found) != 1:
        raise HikError(f"device '{wanted[:60]}' is not " + ("one device" if found else "in HIKVISION_HOSTS") +
                       f": one of {names} (several at one branch: say the address)")
    return Device(*found[0])


def _isapi_time(value: Any, end: bool) -> Any:
    """A day or a moment as ISAPI takes it, with the company's offset."""
    text = str(value).strip()
    try:
        if len(text) == 10:
            day = date.fromisoformat(text)
            return f"{text}T{'23:59:59' if end else '00:00:00'}{_offset(day)}"
        if len(text) in (16, 19) and text[10] in "T ":
            moment = datetime.fromisoformat(text.replace(" ", "T"))
            return moment.strftime("%Y-%m-%dT%H:%M:%S") + _offset(moment.date())
    except ValueError:
        pass
    return text


def _search(entry: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
    """A search's condition: the wrapper ISAPI expects, a page within what one answer shows, never pictures."""
    wrap = entry["wrap"]
    cond = dict(params[wrap]) if isinstance(params.get(wrap), dict) else {k: v for k, v in params.items() if k != wrap}
    for key, end in (("startTime", False), ("endTime", True)):
        if cond.get(key):
            cond[key] = _isapi_time(cond[key], end)
    if wrap != "UserInfoSearchCond":
        cond.setdefault("major", 5)
        cond.setdefault("minor", 0)
    if wrap != "AcsEventTotalNumCond":
        cond.setdefault("searchID", uuid.uuid4().hex)
        cond.setdefault("searchResultPosition", 0)
        try:
            cond["maxResults"] = max(1, min(int(cond.get("maxResults") or PAGE), 50))
        except (TypeError, ValueError):
            raise HikError("maxResults must be a number") from None
    if wrap == "AcsEventCond":
        cond["picEnable"] = False
    return {wrap: cond}


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    rest = dict(params)
    dev = _chosen(rest.pop("device", None))
    where = {"device": dev.addr, "branch": dev.branch}
    if method == "POST":
        entry = next(e for e in EXPLORE if e["path"] == path)
        return dict(where, answer=_hidden(dev.json(path, _search(entry, rest))))
    if rest:
        path += ("&" if "?" in path else "?") + urlencode({k: str(v) for k, v in rest.items()})
    raw = dev.ask("GET", path).content
    if raw.lstrip()[:1] in (b"{", b"["):
        try:
            return dict(where, answer=_hidden(json.loads(raw)))
        except ValueError:
            raise HikError(f"{dev.addr} sent an answer that is not JSON ({path.split('?')[0]})") from None
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw:
        raise HikError(f"{dev.addr} sent XML with a DOCTYPE ({path.split('?')[0]})")
    try:
        root = _plain(ET.fromstring(raw))
    except ET.ParseError:
        raise HikError(f"{dev.addr} sent an answer that is neither JSON nor XML ({path.split('?')[0]})") from None
    return dict(where, answer=_hidden({root.tag: _tree(root)}))


def explore(endpoint=None, params=None):
    """Read what the questions above do not give, from EXPLORE only, on one device (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        answer = ex.run("Hikvision", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except HikError as exc:
        return {"error": _clean(str(exc))}
    if not endpoint and "endpoints" in answer:
        answer["devices"] = [{"device": addr, "branch": branch} for addr, branch in _hosts()]
        answer["note"] = "Endpoint names come from community sources, not yet checked on these devices"
    return answer


TOOLS = {"attendance_day": attendance_day, "camera_status": camera_status, "explore": explore}
