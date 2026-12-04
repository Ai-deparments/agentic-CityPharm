"""Verifix (attendance), Hikvision ISAPI (attendance and cameras, on the company's network) and EZVIZ (cloud cameras) in
real mode, against fake APIs: no real key or device is needed. Their answers must fit the attendance and cctv contracts."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from agentco import contracts
from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"


def _module(tools):
    return next(iter(tools.values())).__globals__


# ------------------------------------------------------------------ Verifix

VERIFIX = "https://app.verifix.com"
DAY = "12.10.2026"


def _sheet_row(emp, staff, name, division, kind="W", begin="09:00:00", came=None, left=None):
    return {"employee_id": str(emp), "staff_id": str(staff), "employee_name": name, "job_name": "Sotuvchi",
            "division_id": "9", "division_name": division, "schedule_name": "9-18",
            "days": [{"date": DAY, "day_kind": kind, "plan_time": "480", "begin_time": f"{DAY} {begin}" if kind == "W" else None,
                      "end_time": f"{DAY} 18:00:00" if kind == "W" else None,
                      "input_time": f"{DAY} {came}" if came else None, "output_time": f"{DAY} {left}" if left else None,
                      "input_location_id": None, "output_location_id": None, "facts": []}]}


class FakeVerifix:
    """Verifix's public API: POST everywhere, paging by the `cursor` header, answers {"data": [...], "meta": {...}}."""

    def __init__(self):
        self.calls, self.tokens = [], 0
        filler = [{"employee_id": str(2000 + i), "staff_id": str(5000 + i), "employee_name": f"Filler {i}", "days": []}
                  for i in range(98)]                                     # no schedule that day: not expected
        self.sheet = [filler + [_sheet_row(101, 9101, "Karimov Aziz", "Chilonzor filiali", came="08:52:10"),
                                _sheet_row(102, 9102, "Yusupova Dilnoza", "Chilonzor filiali", came="09:24:00", left="18:05:00")],
                      [_sheet_row(103, 9103, "Aliyev Bobur", "Chilonzor filiali"),
                       _sheet_row(104, 9104, "Toshev Sardor", "Chilonzor filiali"),
                       _sheet_row(105, 9105, "Nurmatova Malika", "Yunusobod filiali", kind="R"),
                       _sheet_row(106, 9106, "Qodirov Javohir", "Yunusobod filiali", begin="14:00:00")]]
        self.tracks = [(401, {"error": "invalid_token"}), {"data": [
            {"track_id": "1", "employee_id": "101", "location_id": "1", "track_type": "I", "mark_type": "F", "track_datetime": f"{DAY} 08:52:10"},
            {"track_id": "2", "employee_id": "101", "location_id": "1", "track_type": "T", "mark_type": "F", "track_datetime": f"{DAY} 13:00:00"},
            {"track_id": "3", "employee_id": "102", "location_id": "1", "track_type": "I", "mark_type": "R", "track_datetime": f"{DAY} 09:24:00"},
            {"track_id": "4", "employee_id": "102", "location_id": "1", "track_type": "O", "mark_type": "R", "track_datetime": f"{DAY} 18:05:00"},
            {"track_id": "5", "employee_id": "300", "location_id": "2", "track_type": "I", "mark_type": "Q", "track_datetime": f"{DAY} 10:00:00"}],
            "meta": {"count": "5", "next_cursor": "-1"}}]
        self.routes = {
            "core/location$list": {"data": [
                {"location_id": "1", "name": "Chilonzor", "state": "A", "employee_ids": ["101", "102", "103", "104"]},
                {"location_id": "2", "name": "Yunusobod", "state": "A", "employee_ids": ["105", "106"]}],
                "meta": {"count": "2", "next_cursor": "77"}},
            "core/request_kind$list": {"data": [{"request_kind_id": "45", "name": "Отпуск"},
                                                {"request_kind_id": "43", "name": "Больничный"}], "meta": {"count": "2", "next_cursor": "9"}},
            "core/request$list": {"data": [
                {"request_id": "1", "request_kind_id": "45", "staff_id": "9103", "begin_time": "01.10.2026", "end_time": "20.10.2026",
                 "request_type": "M", "status": "C"},
                {"request_id": "2", "request_kind_id": "43", "staff_id": "9104", "begin_time": DAY, "end_time": DAY,
                 "request_type": "F", "status": "N"},
                {"request_id": "3", "request_kind_id": "43", "staff_id": "9102", "begin_time": f"{DAY} 08:00:00",
                 "end_time": f"{DAY} 09:20:00", "request_type": "P", "status": "C"}], "meta": {"count": "3", "next_cursor": "4"}},
            "core/employee$list": {"data": [{"employee_id": "300", "first_name": "Jasur", "last_name": "Rustamov",
                                             "passport_doc_number": "AA1234567"}], "meta": {"count": "1", "next_cursor": "1"}},
        }

    def request(self, method, url, params=None, json=None, headers=None, timeout=None, **kw):
        path = urlsplit(url).path
        headers = dict(headers or {})
        self.calls.append({"method": method, "path": path, "json": json, "headers": headers})
        if path == "/security/oauth/token":
            self.tokens += 1
            return httpx.Response(200, json={"access_token": f"tok-{self.tokens}", "token_type": "bearer", "expires_in": 10800})
        name = path.split("/b/vhr/api/v1/")[1]
        if name == "core/timesheet$export":
            page = 0 if "cursor" not in headers else 1
            assert page == 0 or headers["cursor"] == "555"
            return httpx.Response(200, json={"data": self.sheet[page],
                                             "meta": {"count": str(len(self.sheet[page])), "next_cursor": "555" if page == 0 else "-1"}})
        if name == "core/track$list":
            answer = self.tracks.pop(0) if len(self.tracks) > 1 else self.tracks[0]
            code, body = answer if isinstance(answer, tuple) else (200, answer)
            return httpx.Response(code, json=body)
        answer = self.routes[name]
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, json=body)


@pytest.fixture
def verifix(monkeypatch):
    fake = FakeVerifix()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("VERIFIX_CLIENT_ID", "client-abc")
    monkeypatch.setenv("VERIFIX_CLIENT_SECRET", "secret-xyz")
    tools = load_python_tools("verifix", "tools.py", "real", MARKET)
    monkeypatch.setattr(_module(tools)["time"], "sleep", lambda s: None)
    return fake, tools


def test_verifix_signs_in_pages_and_reads_one_day(verifix):
    fake, tools = verifix
    day = tools["attendance_day"]("2026-10-12")
    assert contracts.check_answer("attendance", "attendance_day", day) == []
    token = fake.calls[0]
    assert token["path"] == "/security/oauth/token" and token["json"] == {
        "grant_type": "client_credentials", "client_id": "client-abc", "client_secret": "secret-xyz", "scope": "read"}
    sheets = [c for c in fake.calls if c["path"].endswith("timesheet$export")]
    assert len(sheets) == 2 and sheets[0]["headers"]["limit"] == "100" and "cursor" not in sheets[0]["headers"]
    assert sheets[1]["headers"]["cursor"] == "555"                                   # meta.next_cursor of page 1
    assert sheets[0]["json"] == {"period_begin_date": DAY, "period_end_date": DAY, "division_ids": [], "employee_ids": []}
    assert all(c["headers"]["project_code"] == "vhr" for c in fake.calls if c["path"].startswith("/b/vhr/api/v1/"))
    tracks = [c for c in fake.calls if c["path"].endswith("track$list")]
    assert tracks[0]["json"] == {"begin_datetime": f"{DAY} 00:00:00", "end_datetime": f"{DAY} 23:59:59"}
    assert tracks[0]["headers"]["Authorization"] == "Bearer tok-1" and tracks[1]["headers"]["Authorization"] == "Bearer tok-2"
    assert fake.tokens == 2                                                          # a 401: one fresh token, then the call again
    people = {p["employee"]: p for p in day["people"]}
    assert set(people) == {"Karimov Aziz", "Yusupova Dilnoza", "Aliyev Bobur", "Toshev Sardor", "Nurmatova Malika",
                           "Qodirov Javohir", "Rustamov Jasur"}                       # fillers had no schedule that day
    aziz = people["Karimov Aziz"]
    assert (aziz["check_in"], aziz["check_out"], aziz["status"], aziz["late_minutes"], aziz["branch"], aziz["shift_start"]) == \
        ("08:52", None, "present", 0, "Chilonzor", "09:00")                         # out for lunch: still at work
    dilnoza = people["Yusupova Dilnoza"]
    assert (dilnoza["check_in"], dilnoza["check_out"], dilnoza["status"], dilnoza["late_minutes"]) == ("09:24", "18:05", "late", 24)
    assert people["Aliyev Bobur"]["status"] == "off" and people["Aliyev Bobur"]["reason"] == "Отпуск"
    assert people["Aliyev Bobur"]["branch"] == "Chilonzor"                           # the location he is attached to
    sardor = people["Toshev Sardor"]
    assert sardor["status"] == "absent" and "not approved" in sardor["reason"]       # a sick-leave request still waiting
    assert people["Nurmatova Malika"]["status"] == "off" and people["Nurmatova Malika"]["reason"] == "day off"
    jasur = people["Rustamov Jasur"]
    assert (jasur["status"], jasur["late_minutes"], jasur["branch"], jasur["check_in"]) == ("present", None, "Yunusobod", "10:00")
    assert "passport" not in json.dumps(day)                                         # only names are taken from employees
    assert day["summary"] == {"present": 2, "late": 1, "absent": 2, "off": 2}
    assert [p["status"] for p in day["people"]][:3] == ["late", "absent", "absent"]  # the ones to look at first
    yunusobod = tools["attendance_day"]("2026-10-12", branch="yunus")
    assert {p["employee"] for p in yunusobod["people"]} == {"Nurmatova Malika", "Qodirov Javohir", "Rustamov Jasur"}


def test_verifix_today_before_a_late_shift_and_refusals(verifix, monkeypatch):
    fake, tools = verifix
    mod = _module(tools)
    monkeypatch.setitem(mod, "_today", lambda: date(2026, 10, 12))
    monkeypatch.setitem(mod, "_now", lambda: datetime(2026, 10, 12, 10, 0))
    day = tools["attendance_day"]()
    javohir = next(p for p in day["people"] if p["employee"] == "Qodirov Javohir")
    assert javohir["status"] == "absent" and javohir["shift_started"] is False and javohir["shift_start"] == "14:00"
    assert day["summary"]["absent_shift_not_started"] == 1 and day["date"] == "2026-10-12"
    fake.routes["core/request$list"] = (403, {"error_code": "A01", "message": "no access for secret-xyz"})
    refused = tools["attendance_day"]("2026-10-12")
    assert "role" in refused["error"] and "secret-xyz" not in refused["error"]
    assert tools["attendance_day"]("12.10.2026")["error"]                           # a date not in YYYY-MM-DD
    monkeypatch.delenv("VERIFIX_CLIENT_SECRET")
    assert tools["attendance_day"]()["needs"] == ["VERIFIX_CLIENT_SECRET"]


def test_verifix_wrong_client_never_shows_its_secret(monkeypatch):
    def refuse(method, url, **kw):
        return httpx.Response(401, json={"error": "invalid_client", "error_description": "Bad credentials secret-xyz"})
    monkeypatch.setattr(httpx, "request", refuse)
    monkeypatch.setenv("VERIFIX_CLIENT_ID", "client-abc")
    monkeypatch.setenv("VERIFIX_CLIENT_SECRET", "secret-xyz")
    answer = load_python_tools("verifix", "tools.py", "real", MARKET)["attendance_day"]("2026-10-12")
    assert "VERIFIX_CLIENT_SECRET" in answer["error"] and "secret-xyz" not in answer["error"]


# ------------------------------------------------------------------ Hikvision (ISAPI on the company's network)

def _info(kind, name, ns="http://www.isapi.org/ver20/XMLSchema"):
    return (f'<?xml version="1.0" encoding="UTF-8"?><DeviceInfo version="2.0" xmlns="{ns}"><deviceName>{name}</deviceName>'
            f"<model>X</model><deviceType>{kind}</deviceType></DeviceInfo>")


NVR_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema" size="4">
<InputProxyChannel><id>1</id><name>Kassa zali</name><sourceInputPortDescriptor><proxyProtocol>HIKVISION</proxyProtocol>
<ipAddress>10.0.1.10</ipAddress><srcInputPort>1</srcInputPort></sourceInputPortDescriptor></InputProxyChannel>
<InputProxyChannel><id>2</id><name>Ombor</name><sourceInputPortDescriptor><ipAddress>10.0.1.11</ipAddress></sourceInputPortDescriptor></InputProxyChannel>
</InputProxyChannelList>"""
NVR_STATUS = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelStatusList version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema">
<InputProxyChannelStatus><id>1</id><sourceInputPortDescriptor><ipAddress>10.0.1.10</ipAddress></sourceInputPortDescriptor>
<online>true</online><chanDetectResult>connect</chanDetectResult></InputProxyChannelStatus>
<InputProxyChannelStatus><id>2</id><online>false</online><chanDetectResult>netUnreachable</chanDetectResult></InputProxyChannelStatus>
</InputProxyChannelStatusList>"""
STORAGE = """<?xml version="1.0" encoding="UTF-8"?><storage version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema"><hddList>
<hdd><id>1</id><hddName>hdd1</hddName><hddType>SATA</hddType><status>ok</status><capacity>1907729</capacity><freeSpace>0</freeSpace></hdd>
<hdd><id>2</id><hddName>hdd2</hddName><status>error</status><capacity>953869</capacity><freeSpace>814080</freeSpace></hdd>
</hddList><workMode>quota</workMode></storage>"""
DVR_ANALOG = """<?xml version="1.0" encoding="UTF-8"?><VideoInputChannelList version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
<VideoInputChannel><id>1</id><inputPort>1</inputPort><videoInputEnabled>true</videoInputEnabled><name>Kirish</name><resDesc>2560*1440(4MP)P30</resDesc></VideoInputChannel>
<VideoInputChannel><id>2</id><inputPort>2</inputPort><videoInputEnabled>true</videoInputEnabled><name>Hovli</name><resDesc>NO VIDEO</resDesc></VideoInputChannel>
<VideoInputChannel><id>3</id><inputPort>3</inputPort><videoInputEnabled>false</videoInputEnabled><name>Camera 03</name><resDesc>NO VIDEO</resDesc></VideoInputChannel>
</VideoInputChannelList>"""
FORBIDDEN = ('<?xml version="1.0" encoding="UTF-8"?><ResponseStatus version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
             "<statusCode>4</statusCode><statusString>Invalid Operation</statusString><subStatusCode>notSupport</subStatusCode></ResponseStatus>")


def _event(no, at, status="checkIn", name=None):
    return {"major": 5, "minor": 75, "time": at, "employeeNoString": no, "name": name, "attendanceStatus": status, "serialNo": 1}


class FakeLan:
    """Hikvision devices on the company network: answers by (host, method, path); a host that is off raises ConnectError."""

    def __init__(self):
        self.calls = []
        self.events = [
            {"AcsEvent": {"searchID": "x", "responseStatusStrg": "MORE", "numOfMatches": 3, "totalMatches": 6, "InfoList": [
                _event("1", "2026-10-12T08:52:13+05:00", name="Karimov Aziz"),
                {"major": 5, "minor": 76, "time": "2026-10-12T08:55:00+05:00"},              # a face it did not know
                _event("2", "2026-10-12T09:24:40+05:00", name="Yusupova Dilnoza")]}},
            {"AcsEvent": {"searchID": "x", "responseStatusStrg": "OK", "numOfMatches": 4, "totalMatches": 6, "InfoList": [
                _event("1", "2026-10-12T13:01:00+05:00", "breakOut"), _event("1", "2026-10-12T13:40:00+05:00", "breakIn"),
                _event("4", "2026-10-12T04:10:00Z", "undefined", "Saidov Olim"),            # a device on UTC
                _event("2", "2026-10-12T18:05:00+05:00", "checkOut")]}}]
        self.users = [
            {"UserInfoSearch": {"responseStatusStrg": "MORE", "numOfMatches": 2, "UserInfo": [
                {"employeeNo": "1", "name": "Karimov Aziz", "userType": "normal"},
                {"employeeNo": "2", "name": "Yusupova Dilnoza", "userType": "normal"}]}},
            {"UserInfoSearch": {"responseStatusStrg": "OK", "numOfMatches": 2, "UserInfo": [
                {"employeeNo": "3", "name": "Aliyev Bobur", "userType": "normal", "Valid": {"enable": True}},
                {"employeeNo": "9", "name": "Mehmon", "userType": "visitor"}]}}]
        self.devices = {
            "10.0.0.5": {("GET", "/ISAPI/System/deviceInfo"): _info("ACS", "Kirish terminali")},
            "10.0.0.6": {("GET", "/ISAPI/System/deviceInfo"): _info("NVR", "Ombor NVR"),
                         ("GET", "/ISAPI/ContentMgmt/InputProxy/channels"): NVR_CHANNELS,
                         ("GET", "/ISAPI/ContentMgmt/InputProxy/channels/status"): NVR_STATUS,
                         ("GET", "/ISAPI/System/Video/inputs/channels"): (403, FORBIDDEN),
                         ("GET", "/ISAPI/ContentMgmt/Storage"): STORAGE},
            "10.0.0.7": {("GET", "/ISAPI/System/deviceInfo"): _info("DVR", "Embedded Net DVR", "http://www.hikvision.com/ver20/XMLSchema"),
                         ("GET", "/ISAPI/ContentMgmt/InputProxy/channels"):
                             '<InputProxyChannelList version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema" size="2"/>',
                         ("GET", "/ISAPI/System/Video/inputs/channels"): DVR_ANALOG,
                         ("GET", "/ISAPI/ContentMgmt/Storage"): (403, FORBIDDEN)},
            "10.0.0.9": {("GET", "/ISAPI/System/deviceInfo"): _info("IPCamera", "yard")},
        }

    def request(self, method, url, params=None, json=None, headers=None, auth=None, timeout=None, verify=True, **kw):
        parts = urlsplit(url)
        host, path = parts.netloc, parts.path + (f"?{parts.query}" if parts.query else "")
        self.calls.append({"host": host, "method": method, "path": path, "json": json, "auth": auth})
        if host == "10.0.0.8":
            raise httpx.ConnectError("no route to host")
        if path == "/ISAPI/AccessControl/AcsEvent?format=json":
            return httpx.Response(200, json=self.events[min(json["AcsEventCond"]["searchResultPosition"] // 3, 1)])
        if path == "/ISAPI/AccessControl/UserInfo/Search?format=json":
            return httpx.Response(200, json=self.users[min(json["UserInfoSearchCond"]["searchResultPosition"] // 2, 1)])
        answer = self.devices[host].get((method, path), (404, FORBIDDEN))
        code, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(code, text=body, headers={"Content-Type": "application/xml"})


@pytest.fixture
def lan(monkeypatch):
    fake = FakeLan()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("HIKVISION_HOSTS", "10.0.0.5=Chilonzor, 10.0.0.6=Ombor, 10.0.0.7, 10.0.0.8=Yunusobod, 10.0.0.9")
    monkeypatch.setenv("HIKVISION_USER", "ai-reader")
    monkeypatch.setenv("HIKVISION_PASSWORD", "dev-pass-1")
    monkeypatch.setenv("HIKVISION_WORK_START", "09:00")
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    return fake, load_python_tools("hikvision", "tools.py", "real", MARKET)


def test_hikvision_cameras_from_recorders_cameras_and_a_device_that_is_off(lan):
    fake, tools = lan
    answer = tools["camera_status"]()
    assert contracts.check_answer("cctv", "camera_status", answer) == []
    cams = {c["id"]: c for c in answer["cameras"]}
    assert set(cams) == {"10.0.0.6/D1", "10.0.0.6/D2", "10.0.0.7/A1", "10.0.0.7/A2", "10.0.0.8", "10.0.0.9"}   # A3 is switched off
    assert (cams["10.0.0.6/D1"]["name"], cams["10.0.0.6/D1"]["online"], cams["10.0.0.6/D1"]["branch"]) == ("Kassa zali", True, "Ombor")
    assert cams["10.0.0.6/D1"]["last_seen"].endswith("+05:00") and cams["10.0.0.6/D2"]["last_seen"] is None
    assert cams["10.0.0.6/D2"]["status"] == "offline" and cams["10.0.0.7/A2"]["status"] == "offline"          # NO VIDEO
    assert cams["10.0.0.7/A1"]["online"] and cams["10.0.0.9"]["name"] == "yard" and cams["10.0.0.9"]["online"]
    assert cams["10.0.0.8"]["status"] == "unreachable" and cams["10.0.0.8"]["branch"] == "Yunusobod"
    assert answer["offline"] == 3 and answer["unknown"] == 0
    assert [(d["name"], d["status"]) for d in answer["disk_problems"]] == [("hdd2", "error")]
    nvr = next(d for d in answer["devices"] if d["host"] == "10.0.0.6")
    assert nvr["disks"][0] == {"name": "hdd1", "status": "ok", "capacity_gb": 1863.0, "free_gb": 0.0}
    assert "10.0.0.5" not in {d["host"] for d in answer["devices"]}                 # a terminal is not a camera
    assert all(isinstance(c["auth"], httpx.DigestAuth) for c in fake.calls)
    assert not any("picture" in c["path"].lower() for c in fake.calls)              # never a picture or video
    assert {c["id"] for c in tools["camera_status"]("ombor")["cameras"]} == {"10.0.0.6/D1", "10.0.0.6/D2"}
    fake.devices["10.0.0.6"][("GET", "/ISAPI/ContentMgmt/InputProxy/channels/status")] = (403, FORBIDDEN)
    unsure = tools["camera_status"]("ombor")
    assert [c["status"] for c in unsure["cameras"]] == ["unknown", "unknown"] and unsure["offline"] == 0 and unsure["unknown"] == 2
    assert contracts.check_answer("cctv", "camera_status", unsure) == []


def test_hikvision_attendance_from_terminal_events_in_the_company_time(lan, monkeypatch):
    fake, tools = lan
    day = tools["attendance_day"]("2026-10-12")
    assert contracts.check_answer("attendance", "attendance_day", day) == []
    search = [c for c in fake.calls if c["path"].startswith("/ISAPI/AccessControl/AcsEvent")]
    assert {c["host"] for c in search} == {"10.0.0.5"}                              # only the terminal is asked
    cond = search[0]["json"]["AcsEventCond"]
    assert (cond["startTime"], cond["endTime"], cond["major"], cond["minor"], cond["picEnable"]) == \
        ("2026-10-12T00:00:00+05:00", "2026-10-12T23:59:59+05:00", 5, 0, False)
    assert search[1]["json"]["AcsEventCond"]["searchResultPosition"] == 3 and \
        search[1]["json"]["AcsEventCond"]["searchID"] == cond["searchID"]          # the next page of the same search
    people = {p["employee"]: p for p in day["people"]}
    aziz = people["Karimov Aziz"]
    assert (aziz["check_in"], aziz["check_out"], aziz["status"], aziz["late_minutes"], aziz["branch"]) == \
        ("08:52", None, "present", 0, "Chilonzor")                                   # back from lunch: still in
    dilnoza = people["Yusupova Dilnoza"]
    assert (dilnoza["check_in"], dilnoza["check_out"], dilnoza["status"], dilnoza["late_minutes"]) == ("09:24", "18:05", "late", 24)
    olim = people["Saidov Olim"]
    assert (olim["check_in"], olim["check_out"], olim["last_pass"]) == ("09:10", None, "09:10")   # UTC on the device, Tashkent here
    assert people["Aliyev Bobur"]["status"] == "absent" and "Mehmon" not in people        # visitors are not staff
    assert day["summary"] == {"present": 1, "late": 2, "absent": 1}
    assert "10.0.0.8" in day["partial"]                                              # the device that did not answer
    assert "dev-pass-1" not in json.dumps(day)
    monkeypatch.delenv("HIKVISION_WORK_START")
    unknown_lateness = tools["attendance_day"]("2026-10-12")
    assert {p["late_minutes"] for p in unknown_lateness["people"]} == {None}
    assert "HIKVISION_WORK_START" in unknown_lateness["note"]
    assert {p["employee"] for p in tools["attendance_day"]("2026-10-12", "chilon")["people"]} == set(people)


def test_hikvision_refusals_name_the_problem_never_the_password(lan, monkeypatch):
    fake, tools = lan
    for routes in fake.devices.values():
        routes[("GET", "/ISAPI/System/deviceInfo")] = (401, "<ResponseStatus><statusString>Unauthorized dev-pass-1</statusString></ResponseStatus>")
    refused = tools["attendance_day"]("2026-10-12")
    assert "No Hikvision terminal answered" in refused["error"] and "HIKVISION_PASSWORD" in refused["error"]
    assert "dev-pass-1" not in refused["error"]
    monkeypatch.setenv("HIKVISION_HOSTS", "10.0.0.6, 10.0.0.9")                     # cameras only: no attendance here
    fake.devices["10.0.0.6"][("GET", "/ISAPI/System/deviceInfo")] = _info("NVR", "Ombor NVR")
    fake.devices["10.0.0.9"][("GET", "/ISAPI/System/deviceInfo")] = _info("IPCamera", "yard")
    nothing = tools["attendance_day"]("2026-10-12")
    assert nothing["unavailable"] and nothing["error"]
    monkeypatch.setenv("HIKVISION_HOSTS", "10.0.0.5")
    fake.devices["10.0.0.5"][("GET", "/ISAPI/System/deviceInfo")] = _info("ACS", "Kirish terminali")
    assert tools["camera_status"]()["unavailable"]
    monkeypatch.delenv("HIKVISION_PASSWORD")
    assert tools["camera_status"]()["needs"] == ["HIKVISION_PASSWORD"]


# ------------------------------------------------------------------ EZVIZ (cloud)

class FakeEzviz:
    """EZVIZ Open Platform: form-encoded POSTs, {"code": "200", "msg", "data", "page"}; the token names the region."""

    def __init__(self):
        self.calls, self.tokens = [], 0
        first = [{"deviceSerial": "NVR1", "channelNo": n, "channelName": f"Ombor {n}", "status": 1, "isShared": "0",
                  "picUrl": "https://img.example/pic.jpg"} for n in range(1, 51)]
        first[4]["status"] = 0
        self.channels = [first, [{"deviceSerial": "NVR1", "channelNo": 51, "channelName": "Ombor 51", "status": -1},
                                 {"deviceSerial": "C6N7", "channelNo": 1, "channelName": "", "status": 1}]]
        self.devices = [{"deviceSerial": "NVR1", "deviceName": "Ombor NVR", "status": 1},
                        {"deviceSerial": "C6N7", "deviceName": "Kassa", "status": 1},
                        {"deviceSerial": "BC1", "deviceName": "Darvoza", "status": 0}]          # no channel listed
        self.expire_once = True

    def request(self, method, url, data=None, headers=None, timeout=None, **kw):
        parts = urlsplit(url)
        self.calls.append({"method": method, "host": parts.netloc, "path": parts.path, "data": dict(data or {}), "query": parts.query})
        if parts.path == "/api/lapp/token/get":
            assert parts.netloc == "open.ezvizlife.com"
            if data["appSecret"] != "app-secret-1":
                return httpx.Response(200, json={"code": "10030", "msg": f"appkey and appSecret mismatched {data['appSecret']}"})
            self.tokens += 1
            return httpx.Response(200, json={"code": "200", "msg": "Operating succeeded!", "data": {
                "accessToken": f"at.token{self.tokens}", "expireTime": 4102444800000, "areaDomain": "https://isgpopen.ezvizlife.com"}})
        assert parts.netloc == "isgpopen.ezvizlife.com"                              # the account's region
        if self.expire_once:
            self.expire_once = False
            return httpx.Response(200, json={"code": "10002", "msg": "accessToken expired"})
        page = int(data["pageStart"])
        if parts.path == "/api/lapp/camera/list":
            rows = self.channels[page] if page < 2 else []
            return httpx.Response(200, json={"code": "200", "msg": "ok", "data": rows, "page": {"total": 52, "page": page, "size": 50}})
        if parts.path == "/api/lapp/device/list":
            return httpx.Response(200, json={"code": "200", "msg": "ok", "data": self.devices if page == 0 else [],
                                             "page": {"total": 3, "page": page, "size": 50}})
        return httpx.Response(200, json={"code": "20002", "msg": "The device does not exist."})


def test_ezviz_cameras_from_the_regional_cloud(monkeypatch):
    fake = FakeEzviz()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("EZVIZ_APP_KEY", "app-key-1")
    monkeypatch.setenv("EZVIZ_APP_SECRET", "app-secret-1")
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    tools = load_python_tools("ezviz", "tools.py", "real", MARKET)
    answer = tools["camera_status"]()
    assert contracts.check_answer("cctv", "camera_status", answer) == []
    assert fake.calls[0]["data"] == {"appKey": "app-key-1", "appSecret": "app-secret-1"} and fake.tokens == 2   # 10002: a new token
    lists = [c for c in fake.calls if c["path"] == "/api/lapp/camera/list"]
    assert [c["data"]["pageStart"] for c in lists] == [0, 0, 1] and all(c["data"]["pageSize"] == 50 for c in lists)
    assert lists[-1]["data"]["accessToken"] == "at.token2" and not any("token" in c["query"].lower() for c in fake.calls)
    cams = {c["id"]: c for c in answer["cameras"]}
    assert len(cams) == 53                                                           # 51 + 1 channels, 1 device without one
    assert cams["NVR1/1"]["online"] and cams["NVR1/1"]["device"] == "Ombor NVR" and cams["NVR1/1"]["last_seen"].endswith("+05:00")
    assert cams["NVR1/5"]["status"] == "offline" and cams["NVR1/5"]["last_seen"] is None
    assert cams["NVR1/51"]["status"] == "unknown" and not cams["NVR1/51"]["online"]
    assert cams["C6N7/1"]["name"] == "Kassa" and cams["BC1"]["status"] == "offline"
    assert (answer["offline"], answer["unknown"]) == (2, 1)
    assert "pic" not in json.dumps(answer)                                           # pictures never pass through
    assert {c["id"] for c in tools["camera_status"]("kassa")["cameras"]} == {"C6N7/1"}


def test_ezviz_refusals_never_show_the_secret(monkeypatch):
    fake = FakeEzviz()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("EZVIZ_APP_KEY", "app-key-1")
    monkeypatch.setenv("EZVIZ_APP_SECRET", "wrong-secret-9")
    tools = load_python_tools("ezviz", "tools.py", "real", MARKET)
    wrong = tools["camera_status"]()
    assert "10030" in wrong["error"] and "EZVIZ_APP_SECRET" in wrong["error"] and "wrong-secret-9" not in wrong["error"]
    monkeypatch.delenv("EZVIZ_APP_KEY")
    assert tools["camera_status"]()["needs"] == ["EZVIZ_APP_KEY"]


@pytest.mark.parametrize("connector", ["verifix", "hikvision", "ezviz"])
def test_demo_mode_still_answers_the_contracts(connector):
    tools = load_python_tools(connector, "tools.py", "mock", MARKET)
    for name, cap in (("attendance_day", "attendance"), ("camera_status", "cctv")):
        if name in tools:
            answer = tools[name]()
            assert answer["demo"] and contracts.check_answer(cap, name, answer) == []
