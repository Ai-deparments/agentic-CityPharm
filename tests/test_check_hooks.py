"""The Connections page's Check asks every system what a running company would ask it (agentco check --real): a question
needing a brand is asked once per brand, a connector's check_sample gives real arguments for a demo sample (or a
reason to skip), its probe() checks the keys no question uses, each a row of its own. No network: the systems' calls
are faked; nothing here shows a key."""

from __future__ import annotations

import argparse
import json
import types
from pathlib import Path

from agentco import contracts
from agentco.runtime import connectors
from agentco.runtime.connectors import Tools, load_python_tools

ROOT = Path(__file__).resolve().parent.parent
MARKET = ROOT / "marketplace"


def _check(capsys, monkeypatch, cid: str, cap: str, impl: Tools) -> dict:
    from agentco import cli
    monkeypatch.setattr(connectors, "load_tools", lambda *a, **k: impl)
    args = argparse.Namespace(id=cid, real=True, json=True, marketplace=str(MARKET), company=None, capability=[cap],
                              env_stdin=False, config_stdin=False)
    monkeypatch.setattr("agentco.service.find_company", lambda *_: None)
    code = cli.cmd_check(args)
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith("{")][-1]
    return {"code": code, **json.loads(line)}


def test_a_question_that_needs_a_brand_is_asked_once_per_brand_and_the_keys_are_probed(capsys, monkeypatch):
    for var in ("META_SYSTEM_USER_TOKEN", "META_IG_USER_ID"):
        monkeypatch.setenv(var, "set-for-the-test")
    asked = []

    def fake(name):
        def tool(brand="", **kw):
            asked.append((name, brand, kw))
            if name not in ("account_days", "comments", "competitor_posts"):
                return contracts.demo("social", name)
            if not brand:
                return {"error": "this company has 2 Instagram accounts: say which brand", "brands": ["Bah", "Zarin"]}
            if brand == "Zarin" and name == "comments":
                return {"error": "Meta refused the token"}
            return contracts.demo("social", name)
        return tool
    from agentco.catalog import load_catalog, tools_for
    cat = load_catalog(MARKET)
    impl = Tools({t.name: fake(t.name) for t in tools_for(cat, cat.connectors["instagram"], "social")})
    module = types.SimpleNamespace(
        check_sample=lambda tool, args: "no competitor is followed" if tool == "competitor_posts" else args,
        probe=lambda: [{"key": "META_SYSTEM_USER_TOKEN", "ok": True, "detail": "works"},
                       {"key": "META_BRANDS", "ok": False, "detail": "Ufq has no ad account"},
                       {"key": "VIDEO_YTDLP", "ok": None, "detail": "off"}])
    impl.module = module
    report = _check(capsys, monkeypatch, "instagram", "social", impl)
    rows = report["tools"]
    days = [r for r in rows if r["tool"] == "account_days"]
    assert [r["brand"] for r in days] == ["Bah", "Zarin"] and all(r["ok"] for r in days)
    bad = [r for r in rows if r["tool"] == "comments" and r["ok"] is False]
    assert [r["brand"] for r in bad] == ["Zarin"] and "refused" in bad[0]["error"]
    skipped = [r for r in rows if r["tool"] == "competitor_posts"]
    assert skipped == [{"capability": "social", "tool": "competitor_posts", "ok": None, "unavailable": True,
                        "error": "no competitor is followed"}]
    assert not any(n == "competitor_posts" for n, _, _ in asked)        # a skipped question is never asked
    probes = {r["tool"]: r for r in rows if r.get("probe")}
    assert probes["META_SYSTEM_USER_TOKEN"]["ok"] is True and probes["META_SYSTEM_USER_TOKEN"]["note"] == "works"
    assert probes["META_BRANDS"]["ok"] is False and probes["VIDEO_YTDLP"]["ok"] is None
    assert report["code"] == 1 and report["ok"] is False                # one brand's question and one key failed


def test_instagram_checks_a_competitor_the_company_follows(monkeypatch):
    monkeypatch.setenv("META_BRANDS", json.dumps({
        "bah": {"name": "Bahor", "instagram": "@bahor.uz", "ig_user_id": "1"},
        "zarin": {"name": "Zarin", "instagram": "zarin.uz", "ig_user_id": "2", "competitors": ["@rival.one", "rival.two"]}}))
    ig = load_python_tools("instagram", "tools.py", "real", MARKET).module
    sample = contracts.tool("social", "competitor_posts", str(MARKET)).sample
    assert ig.check_sample("competitor_posts", dict(sample)) == {**sample, "username": "rival.one", "brand": "Zarin"}
    own = ig.check_sample("competitor_posts", {**sample, "brand": "Bahor"})
    assert own["username"] == "bahor.uz" and own["brand"] == "Bahor"      # follows none: its own account
    assert ig.check_sample("post_stats", {"days": 30}) == {"days": 7, "limit": 3}          # small pieces, every brand
    assert ig.check_sample("account_check", {}) == {"main_only": True}      # each brand's ids: the Brands page


def test_amocrm_probe_checks_the_seller_keys_without_showing_them(monkeypatch):
    hook = "k" * 40
    monkeypatch.setenv("AMOCRM_URL", "https://shop.amocrm.ru")
    monkeypatch.setenv("AMOCRM_TOKEN", "token-for-the-test")
    monkeypatch.setenv("AMOCRM_HOOK_KEY", hook)
    monkeypatch.setenv("AMOCRM_ANSWER_FIELD", "555")
    monkeypatch.setenv("AMOCRM_ANSWER_BOT", "77")
    monkeypatch.setenv("AMOCRM_STAGE_ACCEPTED", "10")
    monkeypatch.setenv("AMOCRM_STAGE_THINKING", "142")
    monkeypatch.setenv("AMOCRM_STAGE_NEED", "999")
    monkeypatch.setenv("AMOCRM_TASK_USERS", "1, 2")
    amo = load_python_tools("amocrm", "tools.py", "real", MARKET).module

    def fake_get(path, params=None):
        if path == "/account":
            return {"name": "Shop", "subdomain": "shop"}
        if path == "/webhooks":
            return {"_embedded": {"webhooks": [
                {"destination": "https://other.example/hook", "settings": ["add_lead"]},
                {"destination": f"https://seller.example.uz/webhook/amocrm?key={hook}", "settings": ["add_message"]}]}}
        if path == "/contacts/custom_fields/555":
            return {"id": 555, "name": "AI javob", "type": "textarea"}
        if path == "/leads/pipelines":
            return {"_embedded": {"pipelines": [{"id": 1, "name": "Sotuv", "sort": 1, "_embedded": {"statuses": [
                {"id": 10, "name": "Qabul qilindi", "sort": 10}, {"id": 142, "name": "Won", "sort": 20}]}}]}}
        if path == "/users":
            return {"_embedded": {"users": [{"id": 1, "name": "Muborak"}, {"id": 2, "name": "Laylo"}]}}
        raise AssertionError(path)
    monkeypatch.setattr(amo, "_get", fake_get)
    rows = {r["key"]: r for r in amo.probe()}
    assert rows["AMOCRM_TOKEN"]["ok"] and "Shop" in rows["AMOCRM_TOKEN"]["detail"]
    assert rows["AMOCRM_HOOK_KEY"]["ok"] is True and "seller.example.uz/webhook/amocrm" in rows["AMOCRM_HOOK_KEY"]["detail"]
    assert rows["AMOCRM_ANSWER_FIELD"]["ok"] is True and rows["AMOCRM_ANSWER_BOT"]["ok"] is None
    assert rows["AMOCRM_STAGE_ACCEPTED"]["ok"] is True and "Sotuv" in rows["AMOCRM_STAGE_ACCEPTED"]["detail"]
    assert rows["AMOCRM_STAGE_THINKING"]["ok"] is False and rows["AMOCRM_STAGE_NEED"]["ok"] is False
    assert rows["AMOCRM_TASK_USERS"]["ok"] is True and rows["AMOCRM_TASK_USERS"]["detail"] == "«Muborak» → «Laylo»"
    assert all(hook not in json.dumps(r) and "token-for-the-test" not in json.dumps(r) for r in rows.values())

    monkeypatch.setenv("AMOCRM_HOOK_KEY", "z" * 40)                    # the webhook carries another key
    monkeypatch.setenv("AMOCRM_TASK_USERS", "1, 3")                    # a manager this account does not have
    amo._kept.clear()
    rows = {r["key"]: r for r in amo.probe()}
    assert rows["AMOCRM_HOOK_KEY"]["ok"] is False
    assert rows["AMOCRM_TASK_USERS"]["ok"] is False and rows["AMOCRM_TASK_USERS"]["detail"].endswith("ID 3")


def test_the_video_studio_probe_reads_the_balance_and_never_shows_a_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key-for-the-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key-for-the-test")
    monkeypatch.delenv("VIDEO_YTDLP", raising=False)
    studio = load_python_tools("video-studio", "tools.py", "real", MARKET).module
    import httpx

    def fake_get(url, params=None, headers=None, timeout=None):
        request = httpx.Request("GET", url)
        if "googleapis" in url:
            assert headers == {"x-goog-api-key": "gem-key-for-the-test"} and "key" not in (params or {})
            return httpx.Response(400, json={"error": {"message": "API key not valid"}}, request=request)
        return httpx.Response(200, json={"data": {"total_credits": 10, "total_usage": 9.99}}, request=request)
    monkeypatch.setattr(httpx, "get", fake_get)
    rows = {r["key"]: r for r in studio.probe()}
    assert rows["GEMINI_API_KEY"]["ok"] is False and "not valid" in rows["GEMINI_API_KEY"]["detail"]
    assert rows["OPENROUTER_API_KEY"]["ok"] is False and "$0.01" in rows["OPENROUTER_API_KEY"]["detail"]
    assert rows["VIDEO_YTDLP"]["ok"] is None and "ffmpeg" in rows
    assert "key-for-the-test" not in json.dumps(rows)


def test_meta_ads_asks_a_read_again_when_meta_fails_but_never_sends_a_write_twice(monkeypatch):
    import httpx
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "token-for-the-test")
    ads = load_python_tools("meta-ads", "tools.py", "real", MARKET).module
    monkeypatch.setattr(ads.time, "sleep", lambda s: None)
    answers = [502, 503, 200]
    calls = {"get": 0, "post": 0}

    def fake_get(url, params=None, timeout=None):
        calls["get"] += 1
        code = answers.pop(0)
        return httpx.Response(code, json={"id": "1"} if code == 200 else {}, request=httpx.Request("GET", url))

    def fake_post(url, data=None, timeout=None):
        calls["post"] += 1
        return httpx.Response(502, json={}, request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    assert ads._call("GET", "act_1") == {"id": "1"} and calls["get"] == 3
    try:
        ads._call("POST", "act_1/campaigns", name="x")
    except ads.MetaError as exc:
        assert "502" in str(exc)
    assert calls["post"] == 1


def test_meta_ads_probe_asks_meta_about_every_token_the_ads_use_never_showing_one(monkeypatch):
    import httpx
    good, short = "EAA" + "g" * 40, "EAA" + "s" * 30
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", good)
    monkeypatch.setenv("META_ADS_TOKEN", good)
    monkeypatch.setenv("META_ADS_TOKEN_BAHOR", short)
    monkeypatch.setenv("META_BRANDS", json.dumps({
        "bahor": {"name": "Bahor", "ad_account_id": "1", "ads_token": "META_ADS_TOKEN_BAHOR"},
        "zarin": {"name": "Zarin", "ad_account_id": "2"}, "ufq": {"name": "Ufq", "ig_user_id": "3"}}))
    ads = load_python_tools("meta-ads", "tools.py", "real", MARKET).module

    def fake_get(url, params=None, timeout=None):
        request = httpx.Request("GET", url)
        if params["access_token"] == short:
            return httpx.Response(400, json={"error": {"message": "The access token could not be decrypted"}}, request=request)
        return httpx.Response(200, json={"id": "9", "name": "Company app"}, request=request)
    monkeypatch.setattr(httpx, "get", fake_get)
    rows = {r["key"]: r for r in ads.probe()}
    assert rows["META_ADS_TOKEN_BAHOR"]["ok"] is False and "could not be decrypted" in rows["META_ADS_TOKEN_BAHOR"]["detail"]
    assert "used by Bahor" in rows["META_ADS_TOKEN_BAHOR"]["detail"]
    assert rows["META_SYSTEM_USER_TOKEN"]["ok"] is True and "used by Zarin" in rows["META_SYSTEM_USER_TOKEN"]["detail"]
    assert rows["META_ADS_TOKEN"]["ok"] is True                                      # saved, no brand uses it yet
    assert good not in json.dumps(rows) and short not in json.dumps(rows)


def test_a_brand_whose_instagram_the_company_token_cannot_reach_still_has_its_competitors_checked(monkeypatch):
    """Business discovery reads public numbers: when a brand's own account is not one the company's token reaches
    (an Instagram-login brand without a linked page), another brand's account looks its competitors up, as the
    agents' competitor_posts does; the check says through which."""
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAA" + "c" * 30)
    monkeypatch.setenv("IG_TOKEN_AGE", "IGAA" + "a" * 30)
    monkeypatch.setenv("META_BRANDS", json.dumps({
        "bah": {"name": "Bahor", "instagram": "bahor_uz", "ig_user_id": "111"},
        "age": {"name": "nafiss", "instagram": "nafiss_uz", "ig_user_id": "222", "ig_token": "IG_TOKEN_AGE",
                "competitors": ["missha.official", "nobody_here"]}}))
    ig = load_python_tools("instagram", "tools.py", "real", MARKET).module

    def fake_call(method, path, **params):
        fields = str(params.get("fields") or "")
        if fields.startswith("business_discovery"):
            if path == "222":
                raise ig.MetaError("Unsupported get request. Object with ID '222' does not exist, cannot be loaded due to missing permissions")
            user = fields.split("(")[1].split(")")[0]
            return {"business_discovery": {"username": user}} if user != "nobody_here" else {}
        return {}
    monkeypatch.setattr(ig, "_call", fake_call)
    monkeypatch.setattr(ig, "_token_check", lambda cid, var: ig._check(cid, True, var=var))
    age = next(b for b in ig.account_check(brand="nafiss")["brands"])
    rivals = next(c for c in age["checks"] if c["id"] == "competitors")
    assert rivals == {"id": "competitors", "ok": False, "found": ["missha.official"], "missing": ["nobody_here"],
                      "via": "bahor_uz"}


def test_metas_call_limit_is_not_known_never_a_failure_of_the_brand(monkeypatch):
    """Meta refusing for its call limit of the hour ((#4) Application request limit reached) says nothing of a brand:
    its lines are not known (ok null, `limited`), never red, and its competitors are not "not found"."""
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", "EAA" + "c" * 30)
    monkeypatch.setenv("META_BRANDS", json.dumps({"bah": {"name": "Bahor", "instagram": "bahor_uz", "ig_user_id": "111",
                                                            "page_id": "9", "competitors": ["clio_official"]}}))
    ig = load_python_tools("instagram", "tools.py", "real", MARKET).module

    def limited(method, path, **params):
        raise ig.MetaError("(#4) Application request limit reached")
    monkeypatch.setattr(ig, "_call", limited)
    rows = {c["id"]: c for c in ig.account_check(brand="Bahor")["brands"][0]["checks"]}
    for cid in ("ig_token", "ig_account", "page_ig", "competitors"):
        assert rows[cid]["ok"] is None and rows[cid]["limited"] is True, cid
    assert "missing" not in rows["competitors"]
    ads = load_python_tools("meta-ads", "tools.py", "real", MARKET).module
    assert ads._limited("the token's permissions could not be read ((#4) Application request limit reached)")
    assert not ads._limited("(#100) Tried accessing nonexisting field")


def test_direct_is_checked_both_ways_without_sending_anything(monkeypatch):
    """Instagram Direct for each brand, both ways the AI seller can use: the brand card's Instagram-login token
    ("Generate access token") as the account itself, and the company's Meta app (the main token) through the brand's
    page and its page token; and the company's app secret, verify token and webhook. Nothing is ever posted."""
    import httpx
    ig_tok, fb_tok, page_tok, secret = "IGAA" + "i" * 30, "EAA" + "f" * 30, "EAA" + "p" * 30, "s" * 32
    monkeypatch.setenv("IG_TOKEN_ALFA", ig_tok)
    monkeypatch.setenv("META_SYSTEM_USER_TOKEN", fb_tok)
    monkeypatch.setenv("META_APP_SECRET", secret)
    monkeypatch.setenv("SELLER_IG_VERIFY_TOKEN", "word")
    monkeypatch.delenv("COMPANY_DIR", raising=False)
    monkeypatch.setenv("META_BRANDS", json.dumps({
        "alfa": {"name": "Alfa", "ig_user_id": "111", "page_id": "900", "ig_token": "IG_TOKEN_ALFA"},
        "beta": {"name": "Beta", "ig_user_id": "222"}}))                                # the main token and no page
    ig = load_python_tools("instagram", "tools.py", "real", MARKET).module
    calls = []

    def fake_call(method, path, **params):
        token = ig._env("META_SYSTEM_USER_TOKEN")
        calls.append((method, path))
        assert method == "GET"                                                      # it only reads
        if path == "111/conversations":
            return {"data": []} if token == ig_tok else {"data": [{"id": "c1"}, {"id": "c2"}]}
        if path == "111/subscribed_apps":
            return {"data": [{"subscribed_fields": ["comments"]}]}                  # the card's account: not messages
        if path == "me/permissions":
            return {"data": [{"permission": p, "status": "granted"} for p in ("instagram_manage_messages", "pages_manage_metadata")]}
        if path == "me/accounts":                                                   # the main token's user: Messages
            return {"data": [{"id": "900", "name": "Alfa page", "tasks": ["ANALYZE", "MESSAGING"]}]}
        if path == "900":
            return {"access_token": page_tok}
        if path == "900/subscribed_apps":
            assert token == page_tok                                                # with the page's own token
            return {"data": [{"subscribed_fields": ["messages", "feed"]}]}
        if path == "debug_token":
            return {"data": {"app_id": "777", "application": "Company app"}}
        raise AssertionError(path)
    monkeypatch.setattr(ig, "_call", fake_call)
    monkeypatch.setattr(httpx, "get", lambda url, params=None, timeout=None: httpx.Response(
        200, json={"access_token": "app|token"}, request=httpx.Request("GET", url)))
    out = {b["brand"]: b for b in ig.direct_readiness()["brands"]}
    alfa = {c["id"]: c for c in out["Alfa"]["checks"]}
    assert alfa["card_dm_read"]["conversations"] == "0" and alfa["card_dm_webhook"]["ok"] is False
    assert alfa["meta_dm_read"]["conversations"] == "2" and alfa["meta_dm_webhook"]["ok"] is True
    assert alfa["meta_page_role"]["ok"] is True and alfa["meta_page_role"]["tasks"] == ["ANALYZE", "MESSAGING"]
    assert alfa["app_secret"] == {"id": "app_secret", "ok": True, "app": "Company app", "matches": "meta_app"}
    assert alfa["verify_token"]["ok"] is True and alfa["webhook_url"]["ok"] is None     # no public address here
    assert out["Alfa"]["ready"] is True and out["Alfa"]["ways"] == ["meta"]             # the Meta app's way works
    beta = {c["id"]: c for c in out["Beta"]["checks"]}
    assert beta["meta_dm_page"]["ok"] is False and "meta_dm_page" in out["Beta"]["missing"]
    assert not any(p.startswith("222") for _, p in calls)
    assert "app|token" not in json.dumps(out) and secret not in json.dumps(out)


def test_posts_say_each_format_and_a_creator_account_gets_no_story(monkeypatch):
    monkeypatch.setenv("IG_TOKEN_ALFA", "IGAA" + "i" * 30)
    monkeypatch.setenv("META_BRANDS", json.dumps({"alfa": {"name": "Alfa", "ig_user_id": "111", "ig_token": "IG_TOKEN_ALFA"}}))
    monkeypatch.delenv("HIGGSFIELD_KEY_ID", raising=False)
    ig = load_python_tools("instagram", "tools.py", "real", MARKET).module

    def fake_call(method, path, **params):
        if path == "111":
            return {"username": "alfa"}
        if path == "111/content_publishing_limit":
            return {"data": [{"quota_usage": 2, "config": {"quota_total": 100}}]}
        if path == "me":
            return {"account_type": "MEDIA_CREATOR"}
        raise AssertionError(path)
    monkeypatch.setattr(ig, "_call", fake_call)
    alfa = ig.publish_readiness()["brands"][0]
    assert alfa["ready"] is True and alfa["goals"]["photo"] == {"ok": True, "why": []}
    assert alfa["goals"]["story"] == {"ok": False, "why": ["account_type"]}                # a creator's: no Story
    assert {c["id"]: c for c in alfa["checks"]}["media_link"]["ok"] is None              # never blocking
