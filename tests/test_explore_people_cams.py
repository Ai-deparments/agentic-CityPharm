"""Explore (agentco/explore.py) on Verifix, Hikvision ISAPI and EZVIZ: only their listed reads, reaching the vendor with the
connector's own call (method, path, body, headers), one device of HIKVISION_HOSTS chosen by address or branch, no
secrets, documents or pictures in what comes back. Against fake APIs: no real key or device is needed."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
ALARM_AT = int(datetime(2026, 10, 12, 4, 0, tzinfo=timezone.utc).timestamp() * 1000)     # 09:00 in Tashkent


def _module(tools):
    return next(iter(tools.values())).__globals__


CHANGES = ("$create", "$update", "$delete", "$save", "$set", "$attach", "$detach", "$edit", "$import", "$telegram_create")


# ------------------------------------------------------------------ Verifix

class FakeVerifix:
    def __init__(self):
        self.calls = []
        self.routes = {
            "core/track$list": {"data": [{"track_id": "1", "employee_id": "101", "track_type": "I",
                                          "track_datetime": "12.10.2026 08:52:10"}], "meta": {"count": "1", "next_cursor": "88"}},
            "core/employee$list": {"data": [{
                "employee_id": "101", "first_name": "Aziz", "last_name": "Karimov", "phone_number": "+998901112233",
                "birthday": "01.02.1990", "address": "Chilonzor 5-12", "tin": "123456789", "npin": "31234567890123",
                "passport_doc_series": "AA", "passport_doc_number": "1234567", "card_number": "8600123412341234",
                "status": "W", "job_id": "7", "person_familty_members": [{"name": "Karimova"}],
                "identification_photos": [{"photo_sha": "abc"}]}], "meta": {"count": "1", "next_cursor": "-1"}},
            "core/location$list": {"data": [{"location_id": "1", "name": "Chilonzor", "address": "Bunyodkor 1",
                                             "employee_ids": ["101"]}], "meta": {"count": "1", "next_cursor": "-1"}},
            "core/timesheet$export": {"data": [], "meta": {"count": "0", "next_cursor": "-1"}},
            "pro/vacation$list": {"data": [{"journal_id": "5", "vacations": [{
                "employee_name": "Karimov Aziz", "vacation_begin_date": "01.10.2026", "vacation_end_date": "14.10.2026",
                "payroll_amount": 4500000, "payroll_net_amount": 3900000, "charges": [{"charge_amount": 4500000}]}]}],
                "meta": {"count": "1", "next_cursor": "-1"}},
            "rep/currently_working_employees$list": {"data": [{"employee_id": "101", "employee_name": "Karimov Aziz"}]},
        }

    def request(self, method, url, params=None, json=None, headers=None, timeout=None, **kw):
        path = urlsplit(url).path
        self.calls.append({"method": method, "path": path, "json": json, "headers": dict(headers or {})})
        if path == "/security/oauth/token":
            return httpx.Response(200, json={"access_token": "tok-1", "expires_in": 10800})
        answer = self.routes[path.split("/b/vhr/api/v1/")[1]]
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


def test_verifix_lists_only_reads_and_reads_them_with_its_own_paging(verifix):
    fake, tools = verifix
    listed = tools["explore"]()
    ids = [e["id"] for e in listed["endpoints"]]
    assert {"employees", "marks", "timesheet", "absences", "absence_kinds", "locations", "at_work_now", "terminal_people"} <= set(ids)
    explore_list = _module(tools)["EXPLORE"]
    assert all(e["method"] == "POST" and not any(c in e["path"] for c in CHANGES) for e in explore_list)
    assert fake.calls == []                                                         # the list costs no call
    marks = tools["explore"]("marks", {"begin_datetime": "2026-10-12", "end_datetime": "2026-10-12 18:30",
                                       "employee_ids": 101, "limit": 500, "cursor": "77"})
    call = fake.calls[-1]
    assert (call["method"], call["path"]) == ("POST", "/b/vhr/api/v1/core/track$list")
    assert call["json"] == {"begin_datetime": "12.10.2026 00:00:00", "end_datetime": "12.10.2026 18:30:00", "employee_ids": [101]}
    assert call["headers"]["project_code"] == "vhr" and call["headers"]["cursor"] == "77"
    assert call["headers"]["limit"] == "50" and call["headers"]["Authorization"] == "Bearer tok-1"   # within one answer
    assert marks["data"]["meta"]["next_cursor"] == "88" and marks["data"]["data"][0]["track_type"] == "I"
    tools["explore"]("timesheet", {"period_begin_date": "12.10.2026", "period_end_date": "2026-10-12"})
    assert fake.calls[-1]["json"] == {"division_ids": [], "employee_ids": [], "period_begin_date": "12.10.2026",
                                      "period_end_date": "12.10.2026"} and fake.calls[-1]["headers"]["limit"] == "20"
    now = tools["explore"]("at_work_now", {"location_id": 1, "report_date": "2026-10-12"})
    assert now["data"]["data"][0]["employee_name"] == "Karimov Aziz"
    assert "limit" not in fake.calls[-1]["headers"] and fake.calls[-1]["json"] == {"location_id": 1, "report_date": "12.10.2026"}


def test_verifix_answers_leave_out_documents_ids_family_photos_and_pay(verifix):
    fake, tools = verifix
    people = tools["explore"]("employees", {"statuses": "W"})
    assert fake.calls[-1]["json"] == {"employee_ids": [], "statuses": ["W"], "npins": []}
    row = people["data"]["data"][0]
    assert (row["first_name"], row["last_name"], row["phone_number"], row["status"]) == ("Aziz", "Karimov", "+99890*****33", "W")   # masked
    said = json.dumps(people)
    for private in ("passport", "1234567", "31234567890123", "123456789", "8600123412341234", "01.02.1990", "Chilonzor 5-12",
                    "Karimova", "photo"):
        assert private not in said
    place = tools["explore"]("locations")["data"]["data"][0]
    assert place["address"] == "Bunyodkor 1"                                        # a place's address stays
    leave = json.dumps(tools["explore"]("vacations", {"journal_begin_date": "2026-10-01"}))
    assert "01.10.2026" in leave and "4500000" not in leave and "payroll" not in leave and "charge" not in leave


def test_verifix_refuses_what_is_not_listed_and_never_shows_its_secret(verifix, monkeypatch):
    fake, tools = verifix
    for wrong in ("core/employee$create", "employee$delete", "core/track$create"):
        assert "no endpoint" in tools["explore"](wrong, {})["error"]
    assert fake.calls == []                                                         # nothing refused was sent
    fake.routes["core/location$list"] = (403, {"error_code": "A01", "message": "no access for secret-xyz"})
    refused = tools["explore"]("locations")
    assert "role" in refused["error"] and "secret-xyz" not in refused["error"] and "client-abc" not in refused["error"]
    assert "limit must be a number" in tools["explore"]("marks", {"limit": "many"})["error"]
    monkeypatch.delenv("VERIFIX_CLIENT_SECRET")
    assert tools["explore"]()["needs"] == ["VERIFIX_CLIENT_SECRET"]


# ------------------------------------------------------------------ Hikvision

NVR_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.isapi.org/ver20/XMLSchema" size="2">
<InputProxyChannel><id>1</id><name>Kassa zali</name><sourceInputPortDescriptor><ipAddress>10.0.1.10</ipAddress>
<userName>admin</userName><password>cam-pass-7</password></sourceInputPortDescriptor></InputProxyChannel>
<InputProxyChannel><id>2</id><name>Ombor</name></InputProxyChannel>
</InputProxyChannelList>"""
TIME = ('<?xml version="1.0" encoding="UTF-8"?><Time version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
        "<timeMode>NTP</timeMode><localTime>2026-10-12T09:01:00+05:00</localTime><timeZone>CST-5:00:00</timeZone></Time>")
EVIL = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><Time>&e;</Time>'


class FakeLan:
    def __init__(self):
        self.calls = []
        self.answers = {
            ("10.0.0.6", "GET", "/ISAPI/ContentMgmt/InputProxy/channels"): NVR_CHANNELS,
            ("10.0.0.5", "GET", "/ISAPI/System/time"): TIME,
            ("10.0.0.5", "GET", "/ISAPI/AccessControl/UserInfo/Count?format=json"): {"UserInfoCount": {"userNumber": 42}},
            ("10.0.0.5", "POST", "/ISAPI/AccessControl/AcsEvent?format=json"): {"AcsEvent": {
                "searchID": "x", "responseStatusStrg": "OK", "numOfMatches": 1, "InfoList": [
                    {"major": 5, "minor": 75, "time": "2026-10-12T08:52:13+05:00", "employeeNoString": "1",
                     "name": "Karimov Aziz", "cardNo": "0012345678", "pictureURL": "http://10.0.0.5/pic/1.jpg"}]}},
            ("10.0.0.5", "POST", "/ISAPI/AccessControl/UserInfo/Search?format=json"): {"UserInfoSearch": {
                "responseStatusStrg": "OK", "numOfMatches": 1, "UserInfo": [
                    {"employeeNo": "1", "name": "Karimov Aziz", "userType": "normal", "password": "4321",
                     "faceURL": "http://10.0.0.5/face/1.jpg"}]}},
        }

    def request(self, method, url, params=None, json=None, headers=None, auth=None, timeout=None, verify=True, **kw):
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        self.calls.append({"host": parts.netloc, "method": method, "path": path, "json": json, "auth": auth})
        if parts.netloc == "10.0.0.8":
            raise httpx.ConnectError("no route to host")
        answer = self.answers.get((parts.netloc, method, path))
        if answer is None:
            return httpx.Response(404, text="<ResponseStatus><statusString>Invalid Operation</statusString></ResponseStatus>")
        if isinstance(answer, tuple):
            return httpx.Response(answer[0], text=answer[1])
        if isinstance(answer, dict):
            return httpx.Response(200, json=answer)
        return httpx.Response(200, text=answer, headers={"Content-Type": "application/xml"})


@pytest.fixture
def lan(monkeypatch):
    fake = FakeLan()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("HIKVISION_HOSTS", "10.0.0.5=Chilonzor, 10.0.0.6=Ombor, 10.0.0.8=Yunusobod")
    monkeypatch.setenv("HIKVISION_USER", "ai-reader")
    monkeypatch.setenv("HIKVISION_PASSWORD", "dev-pass-1")
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    return fake, load_python_tools("hikvision", "tools.py", "real", MARKET)


def test_hikvision_lists_reads_and_the_devices_to_choose_from(lan):
    fake, tools = lan
    listed = tools["explore"]()
    assert listed["devices"] == [{"device": "10.0.0.5", "branch": "Chilonzor"}, {"device": "10.0.0.6", "branch": "Ombor"},
                                 {"device": "10.0.0.8", "branch": "Yunusobod"}]
    assert "community" in listed["note"] and fake.calls == []
    for e in _module(tools)["EXPLORE"]:
        assert e["method"] in ("GET", "POST") and "device" in e["params"]
        assert not any(w in e["path"].lower() for w in ("picture", "remotecontrol", "reboot", "alertstream", "/record?",
                                                        "security/users", "factoryreset", "updatefirmware"))
        assert e["method"] == "GET" or e.get("wrap")                               # a POST only for a search


def test_hikvision_reads_one_chosen_device_as_json(lan):
    fake, tools = lan
    cams = tools["explore"]("ip_cameras", {"device": "ombor"})
    assert fake.calls[-1]["host"] == "10.0.0.6" and fake.calls[-1]["method"] == "GET"
    assert fake.calls[-1]["path"] == "/ISAPI/ContentMgmt/InputProxy/channels" and isinstance(fake.calls[-1]["auth"], httpx.DigestAuth)
    channels = cams["data"]["answer"]["InputProxyChannelList"]["InputProxyChannel"]
    assert [c["name"] for c in channels] == ["Kassa zali", "Ombor"] and cams["data"]["device"] == "10.0.0.6"
    assert "cam-pass-7" not in json.dumps(cams) and channels[0]["sourceInputPortDescriptor"]["userName"] == "admin"
    clock = tools["explore"]("device_time", {"device": "10.0.0.5"})
    assert clock["data"]["answer"]["Time"]["timeMode"] == "NTP" and clock["data"]["branch"] == "Chilonzor"
    assert tools["explore"]("people_count", {"device": "Chilonzor"})["data"]["answer"]["UserInfoCount"]["userNumber"] == 42


def test_hikvision_searches_post_their_condition_and_never_bring_pictures_pins_or_cards(lan):
    fake, tools = lan
    events = tools["explore"]("access_events", {"device": "Chilonzor", "startTime": "2026-10-12", "endTime": "2026-10-12",
                                                "maxResults": 500, "picEnable": True})
    call = fake.calls[-1]
    assert (call["host"], call["method"], call["path"]) == ("10.0.0.5", "POST", "/ISAPI/AccessControl/AcsEvent?format=json")
    cond = call["json"]["AcsEventCond"]
    assert (cond["startTime"], cond["endTime"], cond["major"], cond["minor"], cond["maxResults"], cond["picEnable"]) == \
        ("2026-10-12T00:00:00+05:00", "2026-10-12T23:59:59+05:00", 5, 0, 50, False)
    assert cond["searchResultPosition"] == 0 and cond["searchID"]
    said = json.dumps(events)
    assert "Karimov Aziz" in said and "pic" not in said.lower() and "0012345678" not in said
    people = tools["explore"]("people", {"device": "Chilonzor", "UserInfoSearchCond": {"searchResultPosition": 30,
                                                                                         "maxResults": 10}})
    assert fake.calls[-1]["json"]["UserInfoSearchCond"]["searchResultPosition"] == 30
    assert "major" not in fake.calls[-1]["json"]["UserInfoSearchCond"]
    said = json.dumps(people)
    assert "Karimov Aziz" in said and "4321" not in said and "face" not in said.lower()


def test_hikvision_reaches_only_its_own_devices_and_only_listed_reads(lan, monkeypatch):
    fake, tools = lan
    assert "say which device" in tools["explore"]("device_info")["error"]          # three devices: which one
    for elsewhere in ("10.0.0.99", "http://evil.example", "Toshkent", "10.0.0.5/ISAPI"):
        assert "not in HIKVISION_HOSTS" in tools["explore"]("device_info", {"device": elsewhere})["error"]
    assert "no endpoint" in tools["explore"]("open_door", {"device": "Chilonzor"})["error"]
    assert "not a plain value" in tools["explore"]("ip_camera", {"device": "Ombor", "id": "1/picture"})["error"]
    assert fake.calls == []                                                         # nothing refused was sent
    off = tools["explore"]("device_info", {"device": "Yunusobod"})
    assert "did not answer" in off["error"] and "dev-pass-1" not in off["error"]
    missing = tools["explore"]("storage", {"device": "Ombor"})
    assert "does not give" in missing["error"]                                     # a device without that function
    fake.answers[("10.0.0.5", "GET", "/ISAPI/System/time")] = EVIL
    assert "DOCTYPE" in tools["explore"]("device_time", {"device": "Chilonzor"})["error"]
    fake.answers[("10.0.0.5", "GET", "/ISAPI/System/time")] = (401, "Unauthorized dev-pass-1")
    refused = tools["explore"]("device_time", {"device": "Chilonzor"})
    assert "HIKVISION_PASSWORD" in refused["error"] and "dev-pass-1" not in refused["error"]
    monkeypatch.setenv("HIKVISION_HOSTS", "10.0.0.6=Ombor")
    assert tools["explore"]("ip_cameras")["data"]["device"] == "10.0.0.6"           # one device: no need to say
    monkeypatch.delenv("HIKVISION_PASSWORD")
    assert tools["explore"]()["needs"] == ["HIKVISION_PASSWORD"]


# ------------------------------------------------------------------ EZVIZ

class FakeEzviz:
    def __init__(self):
        self.calls = []

    def request(self, method, url, data=None, headers=None, timeout=None, **kw):
        parts = urlsplit(url)
        self.calls.append({"method": method, "host": parts.netloc, "path": parts.path, "data": dict(data or {})})
        if parts.path == "/api/lapp/token/get":
            if data["appSecret"] != "app-secret-1":
                return httpx.Response(200, json={"code": "10030", "msg": f"appkey and appSecret mismatched {data['appSecret']}"})
            return httpx.Response(200, json={"code": "200", "data": {"accessToken": "at.token1", "expireTime": 4102444800000,
                                                                      "areaDomain": "https://isgpopen.ezvizlife.com"}})
        if parts.path == "/api/lapp/alarm/list":
            return httpx.Response(200, json={"code": "200", "msg": "ok", "page": {"total": 1, "page": 0, "size": 50}, "data": [
                {"alarmId": "a1", "alarmName": "Ombor", "alarmType": 10002, "alarmTime": ALARM_AT, "deviceSerial": "NVR1",
                 "channelNo": 2, "isChecked": 0, "alarmPicUrl": "https://img.example/alarm.jpg"}]})
        if parts.path == "/api/lapp/device/status/get":
            return httpx.Response(200, json={"code": "200", "msg": "ok", "data": {"diskNum": 1, "diskState": "0---------------",
                                                                                    "cloudStatus": -2}})
        return httpx.Response(200, json={"code": "20002", "msg": "The device does not exist."})


@pytest.fixture
def ezviz(monkeypatch):
    fake = FakeEzviz()
    monkeypatch.setattr(httpx, "request", fake.request)
    monkeypatch.setenv("EZVIZ_APP_KEY", "app-key-1")
    monkeypatch.setenv("EZVIZ_APP_SECRET", "app-secret-1")
    monkeypatch.setenv("COMPANY_TIMEZONE", "Asia/Tashkent")
    return fake, load_python_tools("ezviz", "tools.py", "real", MARKET)


def test_ezviz_lists_reads_and_reads_alarms_in_the_company_time_without_pictures(ezviz):
    fake, tools = ezviz
    listed = [e["id"] for e in tools["explore"]()["endpoints"]]
    assert {"devices", "device", "cameras", "device_status", "alarms", "device_alarms"} <= set(listed)
    for e in _module(tools)["EXPLORE"]:
        assert e["method"] == "POST" and e["path"].startswith("/api/lapp/")
        assert not any(w in e["path"] for w in ("/set", "/ptz", "/preset", "/capture", "/upgrade", "/delete", "/add",
                                                 "/update", "/encrypt", "/live", "/off", "/on"))
    alarms = tools["explore"]("alarms", {"startTime": "2026-10-12", "endTime": "2026-10-12", "pageSize": 200})
    call = fake.calls[-1]
    assert (call["method"], call["host"], call["path"]) == ("POST", "isgpopen.ezvizlife.com", "/api/lapp/alarm/list")
    start = int(datetime(2026, 10, 11, 19, 0, tzinfo=timezone.utc).timestamp() * 1000)   # 00:00 in Tashkent
    assert call["data"] == {"status": 2, "startTime": start, "endTime": start + 86399000, "pageSize": 50,
                            "accessToken": "at.token1"}
    row = alarms["data"]["data"][0]
    assert row["alarmTime"] == "2026-10-12 09:00:00" and row["alarmName"] == "Ombor" and alarms["data"]["page"]["total"] == 1
    assert "pic" not in json.dumps(alarms).lower() and "code" not in alarms["data"]
    status = tools["explore"]("device_status", {"deviceSerial": "NVR1"})
    assert fake.calls[-1]["data"] == {"deviceSerial": "NVR1", "accessToken": "at.token1"}
    assert status["data"]["data"]["diskState"].startswith("0")


def test_ezviz_refuses_what_is_not_listed_and_never_shows_its_secret(ezviz, monkeypatch):
    fake, tools = ezviz
    for wrong in ("ptz_start", "device_delete", "capture"):
        assert "no endpoint" in tools["explore"](wrong, {"deviceSerial": "NVR1"})["error"]
    assert fake.calls == []
    assert "plain value" in tools["explore"]("device", {"deviceSerial": ["NVR1", "C6N7"]})["error"]
    assert "plain value" in tools["explore"]("device", {"deviceSerial": "NVR1", "accessToken": "x"})["error"]
    assert "YYYY-MM-DD" in tools["explore"]("alarms", {"startTime": "yesterday"})["error"]
    gone = tools["explore"]("device", {"deviceSerial": "XYZ"})
    assert "20002" in gone["error"] and "at.token1" not in gone["error"]
    monkeypatch.setenv("EZVIZ_APP_SECRET", "wrong-secret-9")
    monkeypatch.setitem(_module(tools)["_session"], "token", None)
    wrong = tools["explore"]("devices")
    assert "10030" in wrong["error"] and "wrong-secret-9" not in wrong["error"]
    monkeypatch.delenv("EZVIZ_APP_KEY")
    assert tools["explore"]()["needs"] == ["EZVIZ_APP_KEY"]


@pytest.mark.parametrize("connector", ["verifix", "hikvision", "ezviz"])
def test_demo_mode_has_nothing_to_explore(connector, monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "request", lambda *a, **kw: calls.append(a) or httpx.Response(500))
    tools = load_python_tools(connector, "tools.py", "mock", MARKET)
    first = _module(tools)["EXPLORE"][0]["id"]
    assert "demo mode" in tools["explore"]()["error"] and "demo mode" in tools["explore"](first, {})["error"]
    assert calls == []
