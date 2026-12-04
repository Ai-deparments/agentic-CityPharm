"""The targetologist's ads report and campaign goals (ported from the owner's marketolog team: report.py, boost.py,
creative.py; docs/marketing.md → Ads): the numbers computed in code, compared with the period before and flagged for
the ads-analysis rules; a campaign for one goal showing our post or a file (a dark ad), made paused, a radius around
the shop, Advantage+ unless the audience is narrowed, a lead form that falls back to Direct messages when the account
cannot run one yet."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from agentco import contracts
from agentco.catalog import load_catalog
from agentco.runtime import clock
from agentco.runtime.connectors import load_python_tools

MARKET = Path(__file__).resolve().parent.parent / "marketplace"
CONV = "onsite_conversion.messaging_conversation_started_7d"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def png(width: int, height: int) -> bytes:
    """A plain grey PNG of this size (an ad's picture is checked for its width)."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = b"".join(bytes([0]) + bytes([128]) * width for _ in range(height))
    return (bytes([137, 80, 78, 71, 13, 10, 26, 10]) + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


WIDE_PNG = png(600, 600)


def ads(mode="real"):
    return load_python_tools("meta-ads", "tools.py", mode, MARKET)


def soon(days=10):
    return (clock.company_date() + timedelta(days=days)).isoformat()


class Graph:
    """graph.facebook.com for one ad account (act_555), its page (111) and Instagram account (1789); records every call."""

    def __init__(self, monkeypatch, permissions=("leads_retrieval", "pages_manage_ads"), tos=True):
        self.calls, self.permissions, self.tos, self.rows, self.size = [], list(permissions), tos, {}, 0
        monkeypatch.setattr(httpx, "get", self.get)
        monkeypatch.setattr(httpx, "post", self.post)
        for k, v in {"META_SYSTEM_USER_TOKEN": "EAAsecret", "META_AD_ACCOUNT_ID": "act_555", "META_PAGE_ID": "111",
                     "META_IG_USER_ID": "1789", "COMPANY_LANGUAGE": "en"}.items():
            monkeypatch.setenv(k, v)
        for k in ("META_API_VERSION", "META_BRANDS", "META_LEADFORM_PRIVACY_URL"):
            monkeypatch.delenv(k, raising=False)

    def posted(self, path):
        return [p for m, x, p in self.calls if m == "POST" and x == path]

    def _get(self, path, p):
        fields = p.get("fields", "")
        if path == "act_555/insights":
            span = json.loads(p["time_range"])
            rows = self.rows.get((p["level"], span["since"], p.get("breakdowns", "")), [])
            if p.get("filtering"):                   # as Meta does: only the campaigns named (an account row stays)
                named = json.loads(p["filtering"])[0]["value"]
                rows = [r for r in rows if "campaign_id" not in r or r["campaign_id"] in named]
            return {"data": rows}
        if path == "111":
            return {"access_token": "PAGEtok"} if fields == "access_token" else {"leadgen_tos_accepted": self.tos}
        if path in ("178000", "178111", "178222"):
            return ({"boost_eligibility_info": {"eligible_to_boost": True}} if "boost" in fields
                    else {"media_type": "VIDEO", "media_product_type": "REELS"})
        if path == "1789/media":                     # two pages: a code is looked for through all of them
            if p.get("after") == "page2":
                return {"data": [{"id": "178222", "permalink": "https://www.instagram.com/reel/CtEsT0aBcDe/"}]}
            return {"data": [{"id": "178111", "permalink": "https://www.instagram.com/p/AAAAAAAAAAA/"}],
                    "paging": {"cursors": {"after": "page2"}}}
        return {
            "act_555": {"name": "Kora ads", "currency": "USD", "timezone_name": "Asia/Tashkent", "account_status": 1,
                        "amount_spent": "12345"},
            "act_555/campaigns": {"data": [
                {"id": "70001", "name": "Direct noyabr", "effective_status": "ACTIVE", "objective": "OUTCOME_ENGAGEMENT",
                 "daily_budget": "500", "start_time": "2026-10-20T10:00:00+0500"},
                {"id": "70002", "name": "Trafik", "effective_status": "ACTIVE", "objective": "OUTCOME_TRAFFIC",
                 "daily_budget": "300"},
                {"id": "70003", "name": "Eski", "effective_status": "PAUSED", "objective": "OUTCOME_TRAFFIC"}]},
            "act_555/adsets": {"data": [
                {"id": "80001", "name": "Direct — Chilonzor", "campaign_id": "70001", "effective_status": "ACTIVE",
                 "optimization_goal": "CONVERSATIONS", "daily_budget": "500", "learning_stage_info": {"status": "FAIL"},
                 "targeting": {"geo_locations": {"custom_locations": [{"latitude": 41.28, "longitude": 69.2, "radius": 5,
                                                                       "distance_unit": "kilometer"}]},
                               "age_min": 18, "age_max": 65, "targeting_automation": {"advantage_audience": 1},
                               "publisher_platforms": ["instagram"]}},
                {"id": "80002", "campaign_id": "70002", "effective_status": "ACTIVE", "optimization_goal": "LINK_CLICKS"},
                {"id": "80003", "campaign_id": "70003", "effective_status": "PAUSED", "optimization_goal": "LINK_CLICKS"}]},
            "1789": {"username": "kora_uz"},
            "me/permissions": {"data": [{"permission": x, "status": "granted"} for x in self.permissions]},
            "v1": {"status": {"video_status": "ready"}},
        }.get(path)

    def get(self, url, params=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(params or {})
        self.calls.append(("GET", path, p))
        body = self._get(path, p)
        return httpx.Response(200 if body is not None else 400, json=body if body is not None else {"error": {"message": f"no {path}"}})

    def post(self, url, data=None, files=None, timeout=None):
        path, p = url.split("/v25.0/", 1)[1], dict(data or {})
        if files:
            p["chunk_bytes"] = len(files["video_file_chunk"][1])
        self.calls.append(("POST", path, p))
        if path == "act_555/advideos":
            phase = p["upload_phase"]
            if phase == "start":
                self.size = int(p["file_size"])
                body = {"upload_session_id": "s1", "video_id": "v1", "start_offset": "0", "end_offset": str(self.size)}
            elif phase == "transfer":
                body = {"start_offset": str(self.size), "end_offset": str(self.size)}
            else:
                body = {"success": True}
        else:
            body = {"act_555/campaigns": {"id": "90001"}, "act_555/adsets": {"id": "90002"},
                    "act_555/adcreatives": {"id": "90003"}, "act_555/ads": {"id": "90004"},
                    "act_555/adimages": {"images": {"bytes": {"hash": "imghash"}}},
                    "111/leadgen_forms": {"id": "form1"}}.get(path, {"success": True})
        return httpx.Response(200, json=body)


def with_results(g):
    """Last week's and the week before's numbers: a Direct campaign getting tired and dearer, a traffic one with no clicks."""
    t = clock.company_date()
    now, before = (t - timedelta(days=7)).isoformat(), (t - timedelta(days=14)).isoformat()
    direct_now = {"spend": "40", "impressions": "12000", "reach": "3000", "inline_link_clicks": "60",
                  "actions": [{"action_type": CONV, "value": "20"}, {"action_type": "lead", "value": "3"}]}
    direct_before = {"spend": "30", "impressions": "10000", "reach": "5000", "inline_link_clicks": "100",
                     "actions": [{"action_type": CONV, "value": "25"}]}
    g.rows.update({
        ("campaign", now, ""): [dict(direct_now, campaign_id="70001"),
                                {"campaign_id": "70002", "spend": "10", "impressions": "2000", "reach": "1800",
                                 "inline_link_clicks": "0", "actions": []}],
        ("campaign", before, ""): [dict(direct_before, campaign_id="70001")],
        ("adset", now, ""): [dict(direct_now, adset_id="80001", campaign_id="70001")],
        ("account", now, ""): [{"spend": "50", "impressions": "14000", "reach": "4800", "inline_link_clicks": "60",
                                "actions": [{"action_type": CONV, "value": "20"}]}],
        ("account", before, ""): [direct_before],
        ("account", now, "age,gender"): [
            {"age": "25-34", "gender": "female", "spend": "30", "impressions": "8000", "reach": "2500", "inline_link_clicks": "40"},
            {"age": "18-24", "gender": "male", "spend": "20", "impressions": "6000", "reach": "2300", "inline_link_clicks": "20"}]})
    return now, before


# ------------------------------------------------------------------ the report

def test_the_report_computes_each_campaigns_result_against_the_week_before_and_flags_what_the_rules_read(monkeypatch):
    g = Graph(monkeypatch)
    now, before = with_results(g)
    out = ads()["ads_report"](breakdown="age_gender")
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    t = clock.company_date()                                         # the company's days, today's partial day left out
    assert out["period"] == {"since": now, "until": (t - timedelta(days=1)).isoformat(), "days": 7,
                             "previous": {"since": before, "until": (t - timedelta(days=8)).isoformat()}}
    assert out["as_of"].startswith(t.isoformat()) and out["account"]["status"] == "ACTIVE"
    assert [r["id"] for r in out["rows"]] == ["70001", "70002"]       # the paused one with no spend is left out
    direct, traffic = out["rows"]
    assert (direct["goal"], direct["budget"], direct["frequency"], direct["ctr_link_pct"]) == ("CONVERSATIONS", "5.00 USD / day", 4.0, 0.5)
    assert direct["result"] == {"name": "Direct/Messenger conversations started", "count": 20, "cost_per_result": 2.0}
    assert (direct["conversations"], direct["leads"]) == (20, 3)
    assert direct["previous"]["cost_per_result"] == 1.2
    assert direct["change_pct"] == {"spend": 33.3, "ctr_link_pct": -50.0, "cpm": 11.0, "frequency": 100.0,
                                    "results": -20.0, "cost_per_result": 66.7}
    assert direct["flags"] == ["frequency 4.0: 2.5–4, the warning fatigue band for a cold audience",
                               "link CTR -50.0% against the previous period",
                               "cost per result +66.7% against the previous period"]
    assert traffic["result"]["count"] == 0 and traffic["flags"] == ["10.00 USD spent, 0 link clicks in the period"]
    assert "result" not in out["totals"] and out["totals"]["change_pct"]["spend"] == 66.7     # two goals: no one result
    assert any("different goals" in n for n in out["notes"])
    seg = out["breakdown"]["segments"][0]
    assert (out["breakdown"]["by"], seg["segment"], seg["spend_share_pct"]) == ("age_gender", "25-34 · female", 60.0)
    assert "EAAsecret" not in json.dumps(out)
    assert all(m == "GET" for m, _, _ in g.calls)                    # a report never changes anything
    assert "70003" in [r["id"] for r in ads()["ads_report"](include_paused=True)["rows"]]


def test_an_ad_set_shows_its_audience_and_learning_and_the_report_reads_only_the_campaigns_named(monkeypatch):
    g = Graph(monkeypatch)
    with_results(g)
    out = ads()["ads_report"](level="adset", campaign_ids=["70001"])
    assert [r["id"] for r in out["rows"]] == ["80001"]
    row = out["rows"][0]
    assert row["campaign"] == "Direct noyabr" and row["learning"] == "FAIL"
    assert row["audience"] == ("5 km around a point · 18-65 · all genders · Advantage+ audience on · "
                               "placements: instagram (all its places)")
    assert row["flags"][0].startswith("learning limited")
    asked = [p for m, path, p in g.calls if path == "act_555/insights" and p["level"] == "adset"]
    assert json.loads(asked[0]["filtering"]) == [{"field": "campaign.id", "operator": "IN", "value": ["70001"]}]
    assert "until is before since" in ads()["ads_report"](since="2026-11-05", until="2026-11-01")["error"]


class AdGraph(Graph):
    """One ad made of our reel 178000: Meta shows it as a copy of its own (another /p/ address)."""

    def _get(self, path, p):
        if path == "act_555/ads":
            return {"data": [{"id": "60001", "name": "Reel reklama", "adset_id": "80001", "campaign_id": "70001",
                              "effective_status": "ACTIVE",
                              "creative": {"id": "cr1", "body": "Kollagen", "effective_instagram_media_id": "178999",
                                           "instagram_permalink_url": "https://www.instagram.com/p/DfzRoBkgq3m/"}}]}
        if path == "cr1":
            return {"source_instagram_media_id": "178000", "effective_instagram_media_id": "178999"}
        if path == "178000" and p.get("fields") == "permalink":
            return {"permalink": "https://www.instagram.com/reel/DfghWgBAb0B/"}
        return super()._get(path, p)


class LeadGraph(Graph):
    """A lead campaign whose one ad opens form 2150000000001320 (a choice and a written question), beside the others."""

    def _get(self, path, p):
        if path == "act_555/campaigns":
            rows = super()._get(path, p)["data"]
            return {"data": rows + [{"id": "70004", "name": "Lid forma", "status": "ACTIVE", "effective_status": "ACTIVE",
                                     "objective": "OUTCOME_LEADS", "daily_budget": "500"}]}
        if path == "act_555/adsets":
            rows = super()._get(path, p)["data"]
            return {"data": rows + [{"id": "80004", "campaign_id": "70004", "effective_status": "ACTIVE",
                                     "optimization_goal": "LEAD_GENERATION"}]}
        if path == "act_555/ads":
            return {"data": [
                {"id": "60001", "name": "Reel reklama", "adset_id": "80001", "campaign_id": "70001", "effective_status": "ACTIVE",
                 "creative": {"id": "cr1", "call_to_action": {"type": "INSTAGRAM_MESSAGE", "value": {"link": "x"}}}},
                {"id": "60004", "name": "Lid forma — ad", "adset_id": "80004", "campaign_id": "70004", "effective_status": "ACTIVE",
                 "creative": {"id": "cr4", "call_to_action": {"type": "SIGN_UP", "value": {
                     "lead_gen_form_id": "2150000000001320", "link": "http://fb.me/"}}}}]}
        if path == "2150000000001320":
            return {"id": "2150000000001320", "name": "Lid forma", "status": "ACTIVE", "questions": [
                {"type": "FULL_NAME", "key": "full_name", "label": "Full name"},
                {"type": "PHONE", "key": "phone_number", "label": "Phone number"},
                {"type": "CUSTOM", "key": "yuz_turi", "label": "Yuz teri turingiz qanday?", "options": [
                    {"key": "quruq", "value": "Quruq"}, {"key": "yog_li", "value": "Yog'li"}]},
                {"type": "CUSTOM", "key": "yoshingiz", "label": "Yoshingiz?"}]}
        if path in ("cr1", "cr4"):
            return {}
        return super()._get(path, p)


def test_a_lead_ads_row_shows_its_running_forms_questions_read_from_meta(monkeypatch):
    """2026-11-18: switching on a made lead campaign, the agents tested a new one from a summary that had lost a
    question's answers and told the person the live form lacked it. The running form is read from Meta instead."""
    g = LeadGraph(monkeypatch)
    now, _ = with_results(g)
    g.rows[("campaign", now, "")].append({"campaign_id": "70004", "spend": "3", "impressions": "900", "reach": "800",
                                          "inline_link_clicks": "5", "actions": [{"action_type": "lead", "value": "2"}]})
    tools = ads()
    tools["ads_report"].__globals__["_FORMS"].clear()
    out = tools["ads_report"]()
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    rows = {r["id"]: r for r in out["rows"]}
    form = rows["70004"]["lead_form"]
    assert (form["id"], form["name"], form["status"]) == ("2150000000001320", "Lid forma", "ACTIVE")
    assert form["questions"] == [
        {"question": "Full name", "answer": "full_name"}, {"question": "Phone number", "answer": "phone"},
        {"question": "Yuz teri turingiz qanday?", "answer": "one of the options", "options": ["Quruq", "Yog'li"]},
        {"question": "Yoshingiz?", "answer": "written"}]
    assert "lead_form" not in rows["70001"]                                  # a Direct campaign has no form
    read = [p for m, path, p in g.calls if path == "2150000000001320"]
    assert len(read) == 1 and read[0]["access_token"] == "PAGEtok" and "questions" in read[0]["fields"]
    sets = {r["id"]: r for r in tools["ads_report"](level="adset")["rows"]}
    assert sets["80004"]["lead_form"]["id"] == "2150000000001320" and "lead_form" not in sets["80001"]
    ad_rows = {r["id"]: r for r in tools["ads_report"](level="ad", include_paused=True)["rows"]}
    assert ad_rows["60004"]["lead_form"]["questions"][2]["options"] == ["Quruq", "Yog'li"]
    assert "lead_form" not in ad_rows["60001"]
    assert len([1 for m, path, p in g.calls if path == "2150000000001320"]) == 1       # a form is read once


def test_campaign_stats_shows_a_running_lead_campaigns_form_so_nobody_repeats_an_old_claim(monkeypatch):
    """2026-11-18: the CMO read campaign_stats, which had no form, and repeated «no face-type question» from the
    conversation for two hours while Meta had it."""
    g = LeadGraph(monkeypatch)
    tools = ads()
    tools["campaign_stats"].__globals__["_FORMS"].clear()
    out = tools["campaign_stats"](days=1)          # (the fake's campaigns carry effective_status only: status is None)
    assert [p for p in contracts.problems(contracts.tool("ads", "campaign_stats").returns, out) if "lead_form" in p] == []
    rows = {r["id"]: r for r in out["campaigns"]}
    assert rows["70004"]["lead_form"]["questions"][2] == {
        "question": "Yuz teri turingiz qanday?", "answer": "one of the options", "options": ["Quruq", "Yog'li"]}
    assert all("lead_form" not in rows[c] for c in ("70001", "70002", "70003"))
    asked = [p for m, path, p in g.calls if path == "act_555/ads" and "filtering" in p]    # (the other read: ads Meta keeps off)
    assert len(asked) == 1 and json.loads(asked[0]["filtering"])[0]["value"] == ["70004"]   # only the lead campaign


def test_an_ad_shows_the_post_it_was_made_from_and_an_ad_set_the_places_on_each_platform(monkeypatch):
    """The owner, 2026-11-16: the agent took Meta's copy of our reel for another post («matni boshqa postnikiga
    o'xshaydi») and saw only «instagram» where reels and story were chosen: both false alarms."""
    g = AdGraph(monkeypatch)
    now, _ = with_results(g)
    g.rows[("ad", now, "")] = [{"ad_id": "60001", "adset_id": "80001", "campaign_id": "70001", "spend": "5",
                               "impressions": "1500", "reach": "1200", "inline_link_clicks": "12",
                               "actions": [{"action_type": CONV, "value": "4"}]}]
    tools = ads()
    out = tools["ads_report"](level="ad")
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    creative = out["rows"][0]["creative"]
    assert creative["made_from_post"] == "https://www.instagram.com/reel/DfghWgBAb0B/" and creative["made_from_post_id"] == "178000"
    assert creative["instagram_post"] == "https://www.instagram.com/p/DfzRoBkgq3m/" and "copy" in creative["note"]
    tools["ads_report"](level="ad")
    assert sum(1 for _, path, _ in g.calls if path == "cr1") == 1                       # an ad's post is read once
    words = tools["ads_report"].__globals__["_audience_words"]
    assert words({"geo_locations": {"countries": ["UZ"]}, "age_min": 18, "age_max": 40, "publisher_platforms": ["instagram"],
                  "instagram_positions": ["story", "reels"]}) == "UZ · 18-40 · all genders · placements: instagram (story, reels)"
    assert words({"publisher_platforms": ["instagram", "facebook"], "facebook_positions": ["feed"]}).endswith(
        "placements: instagram (all its places); facebook (feed)")
    assert words({"geo_locations": {"countries": ["UZ"]}}).endswith("placements: automatic (Meta chooses)")


def test_an_ad_sets_interests_are_named_so_the_ones_that_brought_results_can_be_kept(monkeypatch):
    """The owner, 2026-11-19: «qiziqish ham yozishlik kerak … avvalgilarni tahlil qilgin yoqilgan qiziqishlarda» — the
    report named only how many interests an ad set had, so which ones brought leads could not be read."""
    g = Graph(monkeypatch)
    with_results(g)
    plain = g._get

    def _get(path, p):
        body = plain(path, p)
        if path == "act_555/adsets":
            t = body["data"][0]["targeting"]
            t["flexible_spec"] = [{"interests": [{"id": "6003", "name": "Hair care"}, {"id": "6004", "name": "Beauty salons"}],
                                   "behaviors": [{"id": "7001", "name": "Engaged shoppers"}]}]
            t["exclusions"] = {"interests": [{"id": "6009", "name": "Barbershops"}]}
        return body
    monkeypatch.setattr(g, "_get", _get)
    out = ads()["ads_report"](level="adset", campaign_ids=["70001"])
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    row = out["rows"][0]
    assert row["interests"] == ["Hair care", "Beauty salons", "Engaged shoppers"]
    assert ("interests: Hair care, Beauty salons, Engaged shoppers · excluded: Barbershops · Advantage+ audience on "
            "(the interests only a suggestion: Meta may go past them)") in row["audience"]
    words = ads()["ads_report"].__globals__["_audience_words"]
    many = {"flexible_spec": [{"interests": [{"id": str(i), "name": f"I{i}"} for i in range(10)]}]}
    assert "interests: I0, I1, I2, I3, I4, I5, I6, I7 (+2 more)" in words(many)


def with_regions(g, now):
    g.rows[("account", now, "region")] = [
        {"region": "Tashkent", "spend": "30", "impressions": "8000", "reach": "2500", "inline_link_clicks": "40",
         "actions": [{"action_type": CONV, "value": "6"}]},
        {"region": "Samarqand Region", "spend": "10", "impressions": "3000", "reach": "1500", "inline_link_clicks": "15",
         "actions": [{"action_type": CONV, "value": "5"}]},
        {"region": "Bukhara Region", "spend": "5", "impressions": "1500", "reach": "900", "inline_link_clicks": "4",
         "actions": [{"action_type": CONV, "value": "1"}]}]


def test_one_goals_campaigns_give_each_region_its_cost_per_result_and_the_cheapest_first(monkeypatch):
    """The owner, 2026-11-19: «Toshkentni o'ziga 10$ dan … boshqa viloyatlar ko'proq lid olib kelib berganmi?» — the
    region breakdown is read for the new ad's own goal, the cheapest regions named, a region never reached absent."""
    g = Graph(monkeypatch)
    now, _ = with_results(g)
    with_regions(g, now)
    out = ads()["ads_report"](goal="messages", breakdown="region")
    assert contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    assert out["goal"] == "messages" and out["campaign_ids"] == ["70001"]
    assert [r["id"] for r in out["rows"]] == ["70001"]                  # the traffic campaign is another goal: out
    asked = [p for m, path, p in g.calls if path == "act_555/insights" and p.get("breakdowns") == "region"]
    assert json.loads(asked[0]["filtering"]) == [{"field": "campaign.id", "operator": "IN", "value": ["70001"]}]
    split = out["breakdown"]
    assert [(c["segment"], c["results"], c["cost_per_result"]) for c in split["cheapest"]] == [
        ("Samarqand Region", 5, 2.0), ("Tashkent", 6, 5.0)]              # Bukhara: one result, too few to rank
    assert "only where the ads were shown" in split["note"] and "note_goals" not in split
    by = {s["segment"]: s for s in split["segments"]}
    assert by["Bukhara Region"]["conversations"] == 1 and by["Tashkent"]["spend_share_pct"] == 66.7


def test_a_result_meta_gives_no_split_of_is_unknown_in_each_segment_never_zero(monkeypatch):
    """Seen live 2026-11-19: Direct conversations by region came back 0 in every region with 863 in the totals."""
    g = Graph(monkeypatch)
    now, _ = with_results(g)
    with_regions(g, now)
    for row in g.rows[("account", now, "region")]:
        row["actions"] = []
    split = ads()["ads_report"](goal="messages", breakdown="region")["breakdown"]
    assert split["cheapest"] == [] and "unknown, not 0" in split["note_results"]
    assert all("result" not in s and "conversations" not in s for s in split["segments"])
    assert split["segments"][0]["spend"] == 30.0


def test_mixed_goals_give_no_region_a_cost_and_say_to_ask_for_one_goal(monkeypatch):
    g = Graph(monkeypatch)
    now, _ = with_results(g)
    with_regions(g, now)
    tools = ads()
    split = tools["ads_report"](breakdown="region")["breakdown"]
    assert split["cheapest"] == [] and "goal" in split["note_goals"]
    assert all("result" not in s for s in split["segments"]) and split["segments"][0]["conversations"] == 6
    assert tools["ads_report"](goal="lead_form") == {"error": "no campaign of this ad account optimizes for lead_form",
                                                     "unavailable": True}
    assert "unknown goal" in tools["ads_report"](goal="sales")["error"]


def test_demo_mode_answers_the_contracts_demo_report():
    out = ads("mock")["ads_report"](days=14)
    assert out["demo"] is True and contracts.problems(contracts.tool("ads", "ads_report").returns, out) == []
    t = clock.company_date()                                         # dated to the period asked, never a stale one
    assert (out["period"]["until"], out["period"]["days"]) == ((t - timedelta(days=1)).isoformat(), 14)
    assert out["as_of"].startswith(t.isoformat())


# ------------------------------------------------------------------ campaign goals

def test_a_direct_messages_campaign_around_the_shop_is_made_paused_with_advantage_audience(monkeypatch):
    g = Graph(monkeypatch)
    tools = ads()
    args = dict(name="Direct noyabr", post_id="178000", daily_budget=5, end_date=soon(), goal="messages",
                latitude=41.2856, longitude=69.2034, radius_km=5)
    preview = tools["create_campaign"](**args, dry_run=True)["preview"]
    assert preview.startswith("Create a PAUSED campaign «Direct noyabr» — goal: Instagram Direct messages")
    assert "our Instagram post 178000" in preview and "5 km around 41.2856, 69.2034" in preview
    assert "Advantage+" in preview and "placements: Instagram" in preview and "at most 55.00 USD" in preview
    assert not [c for c in g.calls if c[0] == "POST"]                  # the preview changes nothing
    made = tools["create_campaign"](**args)
    assert (made["ok"], made["status"], made["goal"], made["campaign_id"]) == (True, "PAUSED", "messages", "90001")
    camp, adset = g.posted("act_555/campaigns")[0], g.posted("act_555/adsets")[0]
    assert (camp["objective"], camp["status"]) == ("OUTCOME_ENGAGEMENT", "PAUSED")
    assert (adset["optimization_goal"], adset["destination_type"], adset["status"]) == ("CONVERSATIONS", "INSTAGRAM_DIRECT", "PAUSED")
    assert json.loads(adset["promoted_object"]) == {"page_id": "111"}
    targeting = json.loads(adset["targeting"])
    assert targeting["geo_locations"] == {"custom_locations": [{"latitude": 41.2856, "longitude": 69.2034, "radius": 5.0,
                                                                "distance_unit": "kilometer"}]}
    assert targeting["targeting_automation"] == {"advantage_audience": 1} and targeting["publisher_platforms"] == ["instagram"]
    creative = g.posted("act_555/adcreatives")[0]
    assert creative["source_instagram_media_id"] == "178000"
    assert json.loads(creative["call_to_action"]) == {"type": "INSTAGRAM_MESSAGE", "value": {    # Meta refuses MESSAGE_PAGE
        "link": "https://www.instagram.com/kora_uz/"}}                                         # on Instagram (2026-11-16)
    assert g.posted("act_555/ads")[0]["status"] == "PAUSED"


def test_a_narrowed_audience_switches_advantage_off_and_link_clicks_keep_their_link(monkeypatch):
    g = Graph(monkeypatch)
    ads()["create_campaign"]("Ayollar", "178000", 5, soon(), link="https://t.me/kora_bot", age_min=25, age_max=45,
                             gender="female", placements="instagram_and_facebook")
    targeting = json.loads(g.posted("act_555/adsets")[0]["targeting"])
    assert (targeting["age_min"], targeting["age_max"], targeting["genders"]) == (25, 45, [2])
    assert targeting["targeting_automation"] == {"advantage_audience": 0}
    assert targeting["publisher_platforms"] == ["instagram", "facebook"] and targeting["geo_locations"] == {"countries": ["UZ"]}
    assert g.posted("act_555/campaigns")[0]["objective"] == "OUTCOME_TRAFFIC"
    assert json.loads(g.posted("act_555/adcreatives")[0]["call_to_action"]) == {"type": "LEARN_MORE", "value": {"link": "https://t.me/kora_bot"}}


def test_a_lead_form_runs_only_when_the_account_can_and_otherwise_is_made_as_direct_messages(monkeypatch):
    g = Graph(monkeypatch)
    args = dict(name="Optom", post_id="178000", daily_budget=5, end_date=soon(), goal="lead_form",
                form_question="Qancha miqdorda kerak?")
    dry = ads()["create_campaign"](**args, dry_run=True)
    assert "META_LEADFORM_PRIVACY_URL" in dry["fallback"] and "made with the Direct messages goal instead" in dry["preview"]
    made = ads()["create_campaign"](**args)
    assert made["goal"] == "messages" and "META_LEADFORM_PRIVACY_URL" in made["fallback"]
    assert g.posted("act_555/adsets")[0]["optimization_goal"] == "CONVERSATIONS" and not g.posted("111/leadgen_forms")

    monkeypatch.setenv("META_LEADFORM_PRIVACY_URL", "https://example.uz/privacy")
    g.tos = False                                                       # the page has not accepted Meta's Lead Ads terms
    assert "leadgen/tos?page_id=111" in ads()["create_campaign"](**args, dry_run=True)["fallback"]
    g.permissions = ["ads_management"]
    assert "leads_retrieval" in ads()["create_campaign"](**args, dry_run=True)["fallback"]

    g.permissions, g.tos, g.calls = ["leads_retrieval", "pages_manage_ads"], True, []
    made = ads()["create_campaign"](**args)
    assert made["goal"] == "lead_form" and made["lead_form_id"] == "form1" and "fallback" not in made
    form = g.posted("111/leadgen_forms")[0]
    assert form["access_token"] == "PAGEtok" and json.loads(form["privacy_policy"])["url"] == "https://example.uz/privacy"
    assert [q["type"] for q in json.loads(form["questions"])] == ["FULL_NAME", "PHONE", "CUSTOM"]
    adset = g.posted("act_555/adsets")[0]
    assert (adset["optimization_goal"], adset["destination_type"]) == ("LEAD_GENERATION", "ON_AD")
    cta = json.loads(g.posted("act_555/adcreatives")[0]["call_to_action"])
    assert cta == {"type": "SIGN_UP", "value": {"link": "http://fb.me/", "lead_gen_form_id": "form1"}}


def test_a_lead_form_asks_its_own_questions_a_choice_of_one_answer_or_a_written_one(monkeypatch):
    """2026-11-18: «combobox, checkbox, placeholder» asked — Meta takes a choice of one answer from a list (a CUSTOM
    question with options) and a written answer; each in the preview, checked before anyone approves."""
    g = Graph(monkeypatch)
    monkeypatch.setenv("META_LEADFORM_PRIVACY_URL", "https://example.uz/privacy")
    asked = [{"question": "Yuz turingiz?", "options": ["Yog'li", "Quruq", "Aralash", "quruq"]},
             {"question": "Qaysi shahardansiz?"}]
    args = dict(name="Gold forma", post_id="178000", daily_budget=5, end_date=soon(), goal="lead_form",
                form_question="Qancha kerak?", form_questions=json.dumps(asked))      # a list as its JSON text too
    preview = ads()["create_campaign"](**args, dry_run=True)["preview"]
    assert ("the form asks: name, phone, «Qancha kerak?» (written), «Yuz turingiz?» (one of: Yog'li / Quruq / Aralash), "
            "«Qaysi shahardansiz?» (written)") in preview
    assert ads()["create_campaign"](**args)["lead_form_id"] == "form1"
    questions = json.loads(g.posted("111/leadgen_forms")[0]["questions"])
    assert questions == [
        {"type": "FULL_NAME"}, {"type": "PHONE"},
        {"type": "CUSTOM", "key": "qancha_kerak", "label": "Qancha kerak?"},
        {"type": "CUSTOM", "key": "yuz_turingiz", "label": "Yuz turingiz?",                  # the same answer once
         "options": [{"key": "yog_li", "value": "Yog'li"}, {"key": "quruq", "value": "Quruq"},
                     {"key": "aralash", "value": "Aralash"}]},
        {"type": "CUSTOM", "key": "qaysi_shahardansiz", "label": "Qaysi shahardansiz?"}]

    def refused(**changed):
        return ads()["create_campaign"](**{**args, **changed}, dry_run=True)["error"]
    assert "at least 2 answers" in refused(form_questions=[{"question": "Rang?", "options": ["Qizil"]}])
    assert "at most 10 answers" in refused(form_questions=[{"question": "Son?", "options": [str(i) for i in range(11)]}])
    assert "at most 5 questions" in refused(form_questions=[f"Savol {i}?" for i in range(5)])
    assert "at most 80 characters" in refused(form_questions=[{"question": "Uzun " * 20}])
    assert "asked twice" in refused(form_questions=["qancha kerak?"])
    assert "must be a list" in refused(form_questions="Yuz turi: yog'li, quruq")
    assert "for goal lead_form only" in refused(goal="messages")


def test_a_picture_from_the_companys_folder_runs_as_an_ad_only_uploaded_once(monkeypatch, tmp_path):
    g = Graph(monkeypatch)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "ads").mkdir()
    (tmp_path / "ads" / "aksiya.png").write_bytes(WIDE_PNG)
    tools = ads()
    preview = tools["create_campaign"]("Aksiya", media="aksiya.png", text="Chegirma 20%!", daily_budget=4, end_date=soon(),
                                       goal="reach", dry_run=True)["preview"]
    assert "the file aksiya.png (an ad only, never posted to the profile)" in preview and "goal: reach" in preview
    tools["create_campaign"]("Aksiya", media="aksiya.png", text="Chegirma 20%!", daily_budget=4, end_date=soon(), goal="reach")
    image = g.posted("act_555/adimages")[0]
    assert base64.b64decode(image["bytes"]) == WIDE_PNG
    story = json.loads(g.posted("act_555/adcreatives")[0]["object_story_spec"])
    assert story == {"page_id": "111", "instagram_user_id": "1789", "photo_data": {"image_hash": "imghash", "caption": "Chegirma 20%!"}}
    tools["create_campaign"]("Aksiya Direct", media="aksiya.png", text="Yozing!", headline="Chegirma", daily_budget=4,
                             end_date=soon(), goal="messages")
    assert len(g.posted("act_555/adimages")) == 1                       # the same file is not uploaded twice
    story = json.loads(g.posted("act_555/adcreatives")[1]["object_story_spec"])["link_data"]
    assert (story["image_hash"], story["message"], story["name"], story["call_to_action"]["type"]) == ("imghash", "Yozing!", "Chegirma", "INSTAGRAM_MESSAGE")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg makes the test video and the ad's cover")
def test_a_video_from_the_companys_folder_is_uploaded_in_parts_with_its_cover(monkeypatch, tmp_path):
    g = Graph(monkeypatch)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "videos").mkdir()
    clip = tmp_path / "videos" / "reklama.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=540x960:rate=25:duration=2",
                    "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=120)
    made = ads()["create_campaign"]("Video", media="reklama.mp4", text="Yangi!", daily_budget=4, end_date=soon(), goal="video_views")
    assert made["ok"] and made["goal"] == "video_views"
    phases = [p["upload_phase"] for p in g.posted("act_555/advideos")]
    assert phases == ["start", "transfer", "finish"] and g.posted("act_555/advideos")[1]["chunk_bytes"] == clip.stat().st_size
    assert g.posted("act_555/adimages")                                  # its cover: a frame of the video
    assert g.posted("act_555/adsets")[0]["optimization_goal"] == "THRUPLAY"
    video = json.loads(g.posted("act_555/adcreatives")[0]["object_story_spec"])["video_data"]
    assert (video["video_id"], video["image_hash"], video["message"]) == ("v1", "imghash", "Yangi!")


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg makes the test video")
def test_a_file_narrower_than_meta_shows_on_instagram_stops_before_the_approval(monkeypatch, tmp_path):
    """A client's bot, 2026-11-26: a 480×854 video was made into an ad and switched on, then Meta never showed it («media
    narrower than 500 px»). It is said in the dry run now, nothing uploaded or made, and the file is never enlarged."""
    g = Graph(monkeypatch)
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    (tmp_path / "video" / "inbox").mkdir(parents=True)
    clip = tmp_path / "video" / "inbox" / "tor.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=480x854:rate=25:duration=1",
                    "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=120)
    before = clip.read_bytes()
    args = dict(media="tor.mp4", text="Yangi!", daily_budget=3, end_date=soon(), goal="reach")
    dry = ads()["create_campaign"]("Tor", **args, dry_run=True)
    assert "tor.mp4 is 480×854 px" in dry["error"] and "narrower than 500 px" in dry["error"]
    assert "sent as a file" in dry["error"] and dry["too_narrow"] == {"file": "tor.mp4", "width": 480, "height": 854,
                                                                       "min_width": 500}
    made = ads()["create_campaign"]("Tor", **args, start=True)
    assert made["too_narrow"]["width"] == 480 and not g.posted("act_555/advideos") and not g.posted("act_555/campaigns")
    assert clip.read_bytes() == before                                              # never enlarged, never touched
    check = ads()["launch_check"]("Tor", **args)
    assert any(c["id"] == "campaign" and c["ok"] is False and "480×854" in c["error"] for c in check["checks"])
    (tmp_path / "video" / "inbox" / "keng.png").write_bytes(WIDE_PNG)                # 600 px wide: goes on
    assert "error" not in ads()["create_campaign"]("Keng", **dict(args, media="keng.png"), dry_run=True)


def test_an_ad_meta_keeps_off_is_said_with_metas_own_words_in_the_reports(monkeypatch):
    """A campaign and its ad set say ACTIVE while their only ad is WITH_ISSUES: the report and campaign_stats say which
    ad Meta does not show and why, in Meta's words (issues_info), not «Meta gives no reason»."""
    g = Graph(monkeypatch)
    off = {"id": "90009", "name": "Video ad", "adset_id": "80001", "campaign_id": "70001", "effective_status": "WITH_ISSUES",
           "issues_info": [{"level": "AD", "error_code": 2875006, "error_summary": "Media too narrow",
                            "error_message": "Your ad will not run on Instagram: media narrower than 500 pixels."}]}
    real_get = g._get

    def with_problem_ad(path, p):
        if path == "act_555/ads" and "WITH_ISSUES" in str(p.get("effective_status", "")):
            return {"data": [off]}
        return real_get(path, p)
    monkeypatch.setattr(g, "_get", with_problem_ad)
    report = ads()["ads_report"](level="campaign", days=7)
    row = next(r for r in report["rows"] if r["id"] == "70001")
    assert row["ads_not_shown"] == [{"ad": "90009", "name": "Video ad", "status": "WITH_ISSUES",
                                     "why": ["Your ad will not run on Instagram: media narrower than 500 pixels."]}]
    assert any("not shown by Meta" in f for f in row["flags"])
    assert not next(r for r in report["rows"] if r["id"] == "70002").get("ads_not_shown")
    adset = next(r for r in ads()["ads_report"](level="adset", days=7)["rows"] if r["id"] == "80001")
    assert adset["ads_not_shown"][0]["ad"] == "90009"
    stats = ads()["campaign_stats"](days=7)
    camp = next(c for c in stats["campaigns"] if c["id"] == "70001")
    assert camp["ads_not_shown"][0]["why"] == ["Your ad will not run on Instagram: media narrower than 500 pixels."]
    assert any("not shown by Meta" in w for w in camp["warnings"])


def test_what_a_campaign_cannot_be_is_refused_before_anyone_is_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPANY_DIR", str(tmp_path))
    monkeypatch.setenv("COMPANY_LANGUAGE", "en")
    (tmp_path / "ads").mkdir()
    (tmp_path / "ads" / "rasm.png").write_bytes(PNG)
    (tmp_path / ".env").write_text("SECRET=1")
    make = ads("mock")["create_campaign"]
    base = dict(name="X", daily_budget=5, end_date=soon())
    assert "goal must be one of" in make(**base, post_id="1", goal="sales")["error"]
    assert "exactly one" in make(**base, post_id="1", media="rasm.png", text="a", goal="reach")["error"]
    assert "post_id" in make(**base, goal="reach")["error"]
    assert "needs text" in make(**base, media="rasm.png", goal="reach")["error"]
    assert "there is no .env" in make(**base, media="../.env", text="a", goal="reach")["error"]   # nothing outside the folders
    assert "video_views needs a video" in make(**base, media="rasm.png", text="a", goal="video_views")["error"]
    assert "radius_km 1–80" in make(**base, post_id="1", goal="reach", latitude=41.3, longitude=69.2, radius_km=120)["error"]
    assert "both be numbers" in make(**base, post_id="1", goal="reach", latitude=41.3)["error"]
    assert "17–80" in make(**base, post_id="1", goal="reach", cities=["Tashkent"], radius_km=5)["error"]
    assert "between 13 and 65" in make(**base, post_id="1", goal="messages", age_min=10)["error"]
    assert "link" in make(**base, post_id="1")["error"]                  # link clicks (the default) need their link
    made = make(**base, post_id="1", goal="messages")
    assert made["demo"] and made["goal"] == "messages" and made["status"] == "PAUSED"


def test_placements_chosen_by_hand_leave_the_feed_out_and_a_wrong_one_is_refused(monkeypatch):
    g = Graph(monkeypatch)
    args = dict(name="Reels", post_id="178000", daily_budget=5, end_date=soon(), goal="messages")
    preview = ads()["create_campaign"](**args, instagram_positions=["reels", "stories"], dry_run=True)["preview"]
    assert "placements: Instagram (reels, story)" in preview          # «stories» is ours, «story» is Meta's
    ads()["create_campaign"](**args, instagram_positions="reels, story")
    targeting = json.loads(g.posted("act_555/adsets")[0]["targeting"])
    assert targeting["instagram_positions"] == ["reels", "story"] and targeting["publisher_platforms"] == ["instagram"]
    assert "facebook_positions" not in targeting
    both = ads()["create_campaign"]("Ikkisi", "178000", 5, soon(), link="https://t.me/x",
                                    instagram_positions=["reels"], facebook_positions=["facebook_reels", "lenta"])
    assert both["ok"]
    targeting = json.loads(g.posted("act_555/adsets")[1]["targeting"])
    assert targeting["publisher_platforms"] == ["instagram", "facebook"]
    assert targeting["facebook_positions"] == ["facebook_reels", "feed"]
    assert "is not a placement" in ads()["create_campaign"](**args, instagram_positions=["lenta2"])["error"]
    assert "ends inside Instagram" in ads()["create_campaign"](**args, facebook_positions=["feed"])["error"]


def test_several_posts_become_several_ads_in_the_one_ad_set(monkeypatch):
    g = Graph(monkeypatch)
    preview = ads()["create_campaign"]("Uchta", post_id=["178000", "178111", "178222"], daily_budget=6,
                                       end_date=soon(), goal="messages", dry_run=True)["preview"]
    assert "3 ads in one ad set" in preview and "178000, 178111, 178222" in preview
    made = ads()["create_campaign"]("Uchta", post_id="178000, 178111, 178222", daily_budget=6, end_date=soon(),
                                    goal="messages")
    assert (made["ok"], made["ads"], made["status"]) == (True, 3, "PAUSED")
    assert len(g.posted("act_555/campaigns")) == 1 and len(g.posted("act_555/adsets")) == 1
    creatives = g.posted("act_555/adcreatives")
    assert [c["source_instagram_media_id"] for c in creatives] == ["178000", "178111", "178222"]
    assert [a["name"] for a in g.posted("act_555/ads")] == ["Uchta — ad 1", "Uchta — ad 2", "Uchta — ad 3"]
    assert {a["adset_id"] for a in g.posted("act_555/ads")} == {"90002"}        # one ad set, so one budget to learn on
    assert "at most 5 ads" in ads()["create_campaign"]("Ko'p", post_id=["1", "2", "3", "4", "5", "6"], daily_budget=6,
                                                       end_date=soon(), goal="messages")["error"]


def test_a_campaign_may_be_made_with_no_end_date_but_only_when_that_is_asked_for(monkeypatch):
    g = Graph(monkeypatch)
    args = dict(name="Muddatsiz", post_id="178000", daily_budget=5, goal="messages")
    preview = ads()["create_campaign"](**args, no_end=True, dry_run=True)["preview"]
    assert "5.00 USD a day with no end date: it runs until someone pauses it" in preview
    assert ads()["create_campaign"](**args, no_end=True)["status"] == "PAUSED"
    assert "end_time" not in g.posted("act_555/adsets")[0]
    assert "end_date is required" in ads()["create_campaign"](**args)["error"]         # still the rule by default
    assert "either end_date or no_end" in ads()["create_campaign"](**args, end_date=soon(), no_end=True)["error"]


def test_a_post_given_by_its_share_code_or_link_is_found_among_our_own_posts(monkeypatch):
    g = Graph(monkeypatch)
    made = ads()["create_campaign"]("Kod", post_id="CtEsT0aBcDe", daily_budget=5, end_date=soon(), goal="messages")
    assert made["ok"] and g.posted("act_555/adcreatives")[0]["source_instagram_media_id"] == "178222"
    ads()["create_campaign"]("Havola", post_id="https://www.instagram.com/p/AAAAAAAAAAA/", daily_budget=5,
                             end_date=soon(), goal="messages")
    assert g.posted("act_555/adcreatives")[1]["source_instagram_media_id"] == "178111"
    g.calls.clear()
    gone = ads()["create_campaign"]("Yo'q", post_id="ZZZZZZZZZZZ", daily_budget=5, end_date=soon(), goal="messages")
    assert "not among this account" in gone["error"] and not g.posted("act_555/campaigns")


def test_the_targetologist_has_the_report_and_its_method():
    cat = load_catalog(MARKET)
    agents = {a.id: a for a in cat.departments["marketing"].agents}
    assert {"ads:ads_report", "ads:create_campaign", "video:watch_video"} <= set(agents["ads"].tools)
    assert "ads:ads_report" in agents["analytics"].tools and "ads:ads_report" in agents["head"].tools
    assert "ads_report" in [getattr(t, "name", t) for t in cat.connectors["meta-ads"].tools]
    library = MARKET / "packages" / "marketing-playbook" / "library"
    launch = (library / "ads-launch.md").read_text(encoding="utf-8")
    assert "| `messages` |" in launch and "`lead_form`" in launch and "radius_km" in launch and "Advantage+" in launch
    assert "ads:ads_report(level: adset" in (library / "ads-analysis.md").read_text(encoding="utf-8")
