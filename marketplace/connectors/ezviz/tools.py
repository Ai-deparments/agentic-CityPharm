"""EZVIZ (cloud cameras): answers the cctv contract (marketplace/capabilities). Only reads.

EZVIZ_MODE=mock   the contract's demo answer, so departments work before the cameras are connected.
EZVIZ_MODE=real   the EZVIZ Open Platform's official HTTP API (open.ezvizlife.com; its English documents "Get Access Token"
                  and "query" in the doc center, open.ys7.com/help/en, read 13.10.2026) with the company's application:
                  EZVIZ_APP_KEY + EZVIZ_APP_SECRET (the cameras must be on the EZVIZ account that owns the application).
                  Check it with ./bin/agentco check ezviz --real on the first client.
  - token: POST https://open.ezvizlife.com/api/lapp/token/get (form: appKey, appSecret) → data.accessToken, expireTime
    (ms) and areaDomain, the account's regional API address: every later call goes there (the token works only in that
    region). Kept in memory until it ends; code 10002 (token expired) takes a new one.
  - POST {areaDomain}/api/lapp/camera/list (form: accessToken, pageStart from 0, pageSize ≤ 50): every camera channel
    (deviceSerial, channelNo, channelName, status 1 online / 0 offline / -1 not reported)
  - POST {areaDomain}/api/lapp/device/list (same paging): the devices (deviceSerial, deviceName, status), for the names of
    recorders and for devices without channels.
  Every answer carries code "200" or an error code with msg. Pictures (picUrl) are never passed on. Nothing is stored.
  The unofficial mobile-app API is never used.
  - explore (agentco/explore.py): the Open Platform's other reads (EXPLORE below): devices, channels, status, alarms.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from agentco import contracts

MODE = os.environ.get("EZVIZ_MODE", "mock")
BASE = os.environ.get("EZVIZ_URL", "https://open.ezvizlife.com").rstrip("/")
PAGE = 50                                       # the largest page EZVIZ gives
MAX_PAGES = 40
TOKEN_EXPIRED = "10002"


class EzvizError(RuntimeError):
    pass


_session: Dict[str, Any] = {"token": None, "until": 0.0, "area": None}
_lock = threading.Lock()


def _stamp() -> str:
    from agentco.runtime.clock import company_stamp
    return company_stamp()


def _missing() -> Optional[Dict[str, Any]]:
    needs = [v for v in ("EZVIZ_APP_KEY", "EZVIZ_APP_SECRET") if not os.environ.get(v)]
    if not needs:
        return None
    return {"error": f"EZVIZ is not connected yet: {', '.join(needs)} (open.ezvizlife.com → your application) missing in .env",
            "needs": needs}


def _clean(text: str) -> str:
    """An error never carries the app key, the secret or the token."""
    for secret in (os.environ.get("EZVIZ_APP_SECRET"), os.environ.get("EZVIZ_APP_KEY"), _session.get("token")):
        if secret:
            text = text.replace(secret, "***")
    return text


def _post(url: str, form: Dict[str, Any]) -> Dict[str, Any]:
    import httpx
    r = None
    for attempt in range(4):
        try:
            r = httpx.request("POST", url, data=form, headers={"Accept": "application/json"}, timeout=30)
        except httpx.HTTPError as exc:
            raise EzvizError(f"EZVIZ did not answer ({type(exc).__name__})") from None
        if r.status_code != 429 or attempt == 3:
            break
        time.sleep(2 ** attempt)
    if r.status_code >= 400:
        raise EzvizError(f"EZVIZ answered HTTP {r.status_code}")
    try:
        body = r.json()
    except ValueError:
        raise EzvizError("EZVIZ sent an answer that is not JSON") from None
    return body if isinstance(body, dict) else {}


def _said(body: Dict[str, Any]) -> str:
    return _clean(f"{body.get('code')} {body.get('msg') or ''}".strip())[:200]


def _token() -> None:
    body = _post(BASE + "/api/lapp/token/get", {"appKey": os.environ.get("EZVIZ_APP_KEY", ""),
                                                 "appSecret": os.environ.get("EZVIZ_APP_SECRET", "")})
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    if str(body.get("code")) != "200" or not data.get("accessToken"):
        raise EzvizError(f"EZVIZ refused the application ({_said(body)}): check EZVIZ_APP_KEY and EZVIZ_APP_SECRET")
    area = str(data.get("areaDomain") or "").rstrip("/")
    try:
        until = int(data.get("expireTime")) / 1000 - 300
    except (TypeError, ValueError):
        until = time.time() + 3600
    _session.update(token=str(data["accessToken"]), until=until,
                    area=area if area.startswith("https://") else BASE)        # the account's region; never plain http


def _call(path: str, form: Dict[str, Any]) -> Dict[str, Any]:
    with _lock:
        if not _session["token"] or time.time() > _session["until"]:
            _token()
        body = _post(_session["area"] + path, dict(form, accessToken=_session["token"]))
        if str(body.get("code")) == TOKEN_EXPIRED:                  # ended early: a new token, once
            _session.update(token=None)
            _token()
            body = _post(_session["area"] + path, dict(form, accessToken=_session["token"]))
    if str(body.get("code")) != "200":
        raise EzvizError(f"EZVIZ refused {path} ({_said(body)})")
    return body


def _pages(path: str) -> Tuple[List[Dict[str, Any]], bool]:
    out: List[Dict[str, Any]] = []
    for page in range(MAX_PAGES):
        body = _call(path, {"pageStart": page, "pageSize": PAGE})
        rows = [x for x in body.get("data") or [] if isinstance(x, dict)]
        out += rows
        try:
            total = int((body.get("page") or {}).get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        if not rows or len(rows) < PAGE or (total and len(out) >= total):
            return out, True
    return out, False


def _state(value: Any) -> str:
    return {"1": "online", "0": "offline"}.get(str(value), "unknown")


def _real_camera_status(branch=None) -> Dict[str, Any]:
    channels, whole = _pages("/api/lapp/camera/list")
    devices, devices_whole = _pages("/api/lapp/device/list")
    names = {str(d.get("deviceSerial")): d.get("deviceName") for d in devices}
    now = _stamp()
    cameras = []
    for ch in channels:
        serial = str(ch.get("deviceSerial") or "")
        state = _state(ch.get("status"))
        cameras.append({"id": f"{serial}/{ch.get('channelNo')}", "name": ch.get("channelName") or names.get(serial) or serial,
                        "branch": None, "online": state == "online", "last_seen": now if state == "online" else None,
                        "status": state, "device": names.get(serial)})
    with_channels = {str(ch.get("deviceSerial")) for ch in channels}
    for d in devices:                                                # a device that lists no channel is a camera itself
        serial = str(d.get("deviceSerial") or "")
        if serial and serial not in with_channels:
            state = _state(d.get("status"))
            cameras.append({"id": serial, "name": d.get("deviceName") or serial, "branch": None, "online": state == "online",
                            "last_seen": now if state == "online" else None, "status": state, "device": d.get("deviceName")})
    if branch:
        wanted = branch.strip().casefold()
        cameras = [c for c in cameras if wanted in str(c["name"]).casefold() or wanted in str(c["device"] or "").casefold()]
    answer: Dict[str, Any] = {
        "cameras": cameras, "offline": sum(1 for c in cameras if c["status"] == "offline"),
        "unknown": sum(1 for c in cameras if c["status"] == "unknown"), "as_of": now,
        "note": "From the EZVIZ cloud: last_seen = now for a camera that is online; EZVIZ does not say since when one is "
                "offline (null). status unknown = the device did not report it (not counted as offline). EZVIZ has no "
                "branches: a branch is found in the camera's or device's name"}
    if not (whole and devices_whole):
        answer["partial"] = f"EZVIZ has more cameras than were read ({MAX_PAGES * PAGE})"
    return answer


def _answer(capability: str, tool: str, real, *args: Any) -> Any:
    if MODE == "mock":
        return contracts.demo(capability, tool)
    if _missing():
        return _missing()
    try:
        return real(*args)
    except EzvizError as exc:
        return {"error": _clean(str(exc))}


def camera_status(branch=None):
    """Every camera: online or offline, and when it was last seen."""
    return _answer("cctv", "camera_status", _real_camera_status, branch)


# What an agent may read when camera_status does not reach it (agentco/explore.py): the Open Platform's reads from its
# English documents "query", "alarm message", "device switch" and "upgrade" (open.ys7.com/help/en, read 14.10.2026), all
# POST with a form as EZVIZ does every call. Never a setting (…/set, arming, encryption), PTZ, a capture, an upgrade, a
# deletion or a live address. Pictures (picUrl, alarmPicUrl) are left out; EZVIZ's millisecond times are shown in the
# company's time.
SERIAL = "a device's serial number (deviceSerial, from devices)"
PAGES = {"pageStart": "page from 0", "pageSize": "≤ 50 (default 10)"}
MOMENT = "YYYY-MM-DD (the whole day) or YYYY-MM-DD HH:MM, in the company's time; only the last 7 days"
EXPLORE = [
    {"id": "devices", "method": "POST", "path": "/api/lapp/device/list",
     "about": "the account's devices: deviceSerial, deviceName, deviceType, status 1 online / 0 offline, defence (armed), "
              "firmware", "params": PAGES},
    {"id": "device", "method": "POST", "path": "/api/lapp/device/info",
     "about": "one device: name, model, online, armed, encrypted (version=utc adds its time zone)",
     "params": {"deviceSerial": SERIAL, "version": "utc to include the time zone"}},
    {"id": "cameras", "method": "POST", "path": "/api/lapp/camera/list",
     "about": "every camera channel: deviceSerial, channelNo, channelName, status, shared, video level", "params": PAGES},
    {"id": "device_cameras", "method": "POST", "path": "/api/lapp/device/camera/list",
     "about": "the channels of one device (an NVR's cameras): name, status 1 online / 0 offline / -1 not reported, related IPC",
     "params": {"deviceSerial": SERIAL}},
    {"id": "device_status", "method": "POST", "path": "/api/lapp/device/status/get",
     "about": "one device's state: SD/NVR disks (diskNum, diskState 0 normal / 1 bad / 2 unformatted / 3 formatting per "
              "disk), cloud storage, privacy mode, battery, signal",
     "params": {"deviceSerial": SERIAL, "channel": "channel number (default 1)"}},
    {"id": "device_capacity", "method": "POST", "path": "/api/lapp/device/capacity",
     "about": "what one device can do (its capability set: PTZ, talk, disks, detection …)",
     "params": {"deviceSerial": SERIAL, "channelNo": "channel number"}},
    {"id": "device_version", "method": "POST", "path": "/api/lapp/device/version/info",
     "about": "one device's firmware: currentVersion and latestVersion", "params": {"deviceSerial": SERIAL}},
    {"id": "alarms", "method": "POST", "path": "/api/lapp/alarm/list",
     "about": "alarms of every device (motion, line crossing, intrusion, video loss, …): alarmName, alarmType, alarmTime, "
              "deviceSerial, channelNo, isChecked; all of them by default (status 2), read or not",
     "params": {"startTime": MOMENT, "endTime": MOMENT, "alarmType": "-1 all (default), 10002 motion, 10013 line crossing, "
                "10014 intrusion, 10012 video loss …", "status": "2 all (default), 1 read, 0 unread", **PAGES},
     "form": {"status": 2}},
    {"id": "device_alarms", "method": "POST", "path": "/api/lapp/alarm/device/list",
     "about": "one device's alarms, as alarms", "form": {"status": 2},
     "params": {"deviceSerial": SERIAL, "startTime": MOMENT, "endTime": MOMENT, "alarmType": "-1 all (default)",
                "status": "2 all (default), 1 read, 0 unread", **PAGES}},
    {"id": "arming_schedule", "method": "POST", "path": "/api/lapp/device/defence/plan/get",
     "about": "when one device arms its motion detection by itself (its schedule)",
     "params": {"deviceSerial": SERIAL, "channelNo": "channel number (none = the device itself)"}},
]


def _ms(name: str, value: Any) -> Any:
    """EZVIZ's milliseconds from a day or a moment in the company's time (a number is passed as it is)."""
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    from agentco.runtime.clock import company_tz
    try:
        moment = datetime.fromisoformat(text.replace("T", " "))
    except ValueError:
        raise EzvizError(f"{name}: a day YYYY-MM-DD or a moment YYYY-MM-DD HH:MM") from None
    if len(text) == 10 and name == "endTime":
        moment = moment.replace(hour=23, minute=59, second=59)
    zone = company_tz()
    return int((moment.replace(tzinfo=zone) if zone else moment.astimezone()).timestamp() * 1000)


def _shown(data: Any) -> Any:
    """An answer without pictures, its millisecond times (alarmTime …) in the company's time."""
    if isinstance(data, list):
        return [_shown(x) for x in data]
    if not isinstance(data, dict):
        return data
    out = {}
    for key, value in data.items():
        if "picurl" in key.lower() or "picture" in key.lower():
            continue
        if key.endswith("Time") and isinstance(value, int) and value > 10 ** 11:
            from agentco.runtime.clock import local
            value = local(datetime.fromtimestamp(value / 1000, timezone.utc)).strftime("%Y-%m-%d %H:%M:%S")
        out[key] = _shown(value)
    return out


def _explore_fetch(method: str, path: str, params: Dict[str, Any]) -> Any:
    entry = next(e for e in EXPLORE if e["path"] == path)
    form = dict(entry.get("form") or {})
    for key, value in params.items():
        if isinstance(value, (dict, list)) or key == "accessToken":
            raise EzvizError(f"{key}: one plain value")
        form[key] = _ms(key, value) if key in ("startTime", "endTime") else value
    if "pageSize" in form:
        try:
            form["pageSize"] = max(1, min(int(form["pageSize"]), PAGE))
        except (TypeError, ValueError):
            raise EzvizError("pageSize must be a number") from None
    body = _call(path, form)
    return _shown({k: body[k] for k in ("data", "page") if k in body})


def explore(endpoint=None, params=None):
    """Read what camera_status does not give, from EXPLORE only (agentco/explore.py)."""
    from agentco import explore as ex
    if MODE != "mock" and _missing():
        return _missing()
    try:
        return ex.run("EZVIZ", EXPLORE, _explore_fetch, endpoint, params, MODE)
    except EzvizError as exc:
        return {"error": _clean(str(exc))}


TOOLS = {"camera_status": camera_status, "explore": explore}
