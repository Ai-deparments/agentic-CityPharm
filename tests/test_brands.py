"""Marketing → Connections → Brands (agentco/apps/pages/services/brands.py): each brand's Instagram, page and ad account
ids, its competitors and its tokens typed on the page instead of in .env — kept in META_BRANDS and the tokens' own
.env keys, where the connectors read them. A token never comes back to the page, never into the audit; a brand can
only use the main token, one another brand uses, or its own (never another secret of the company); its own token goes
when no brand uses it; a META_BRANDS that cannot be read is never written over."""

from __future__ import annotations

import json

from agentco.envfile import read_env, write_env
from test_auth import site  # noqa: F401 (a fixture)
from test_business_page import signed_in

MAIN = "EAA-main-" + "m" * 20
ALFA = "IGAA-alfa-" + "a" * 20
ADS = "EAA-ads-" + "s" * 20
BETA = "IGAA-beta-" + "b" * 20
DB = "postgresql://user:pw@127.0.0.1/x"
START = {
    "alfa": {"name": "Alfa", "instagram": "alfa_official", "ig_user_id": "17841400000000001", "ig_token": "IG_TOKEN_ALFA",
             "page_id": "100000000000001", "ad_account_id": "act_200000000001", "ads_token": "META_ADS_TOKEN",
             "competitors": ["rival.one"], "keep_me": "x"},
    "gamma": {"name": "Gamma", "ig_user_id": "17841400000000003", "ad_account_id": "200000000003",
              "ads_token": "META_ADS_TOKEN"},
}


def prepare(server, brands=START):
    folder = server.company_dir
    write_env(folder / ".env", {"META_SYSTEM_USER_TOKEN": MAIN, "IG_TOKEN_ALFA": ALFA, "META_ADS_TOKEN": ADS,
                                "DATABASE_URL_X": DB,
                                **({"META_BRANDS": json.dumps(brands)} if brands is not None else {})})
    return folder


def brands_of(folder):
    return json.loads(read_env(folder / ".env")["META_BRANDS"])


def test_the_page_shows_each_brands_ids_and_whose_token_it_uses_never_a_token(site):  # noqa: F811
    server, engine, _ = site
    prepare(server)
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/marketing/brands")
    assert st == 200 and page["readable"] and [b["key"] for b in page["brands"]] == ["alfa", "gamma"]
    alfa = page["brands"][0]
    assert alfa["page_id"] == "100000000000001" and alfa["ad_account_id"] == "act_200000000001"
    assert alfa["competitors"] == ["rival.one"] and alfa["instagram"] == "alfa_official"
    assert alfa["ig_token"] == {"var": "IG_TOKEN_ALFA", "set": True, "kind": "own"}
    assert alfa["ads_token"] == {"var": "META_ADS_TOKEN", "set": True, "kind": "shared"}
    assert page["brands"][1]["ig_token"] == {"var": "META_SYSTEM_USER_TOKEN", "set": True, "kind": "main"}
    assert [t["var"] for t in page["tokens"]] == ["IG_TOKEN_ALFA", "META_ADS_TOKEN"]
    assert page["main"] == {"var": "META_SYSTEM_USER_TOKEN", "set": True}
    text = json.dumps(page)
    assert MAIN not in text and ALFA not in text and ADS not in text and DB not in text


def test_a_brand_is_added_with_its_own_token_and_a_shared_ads_token(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server)
    owner = signed_in(server, engine, "boss", "owner")
    st, out, _ = owner.call("POST", "/api/marketing/brands/save", {
        "was": "", "name": "Beta Shop", "instagram": "https://www.instagram.com/beta.uz/", "ig_user_id": "17841400000000002",
        "page_id": " 100000000000002 ", "ad_account_id": "200000000002", "competitors": "@one_rival, two.rival, one_rival",
        "ig_token": {"use": "own", "value": BETA}, "ads_token": {"use": "META_ADS_TOKEN"}})
    assert st == 200 and out["key"] == "betashop" and out["added"] and out["tokens"] == ["IG_TOKEN_BETASHOP"]
    assert out["restarted"] is False                                        # the company is not running here
    env = read_env(folder / ".env")
    assert env["IG_TOKEN_BETASHOP"] == BETA
    beta = brands_of(folder)["betashop"]
    assert beta == {"name": "Beta Shop", "instagram": "beta.uz", "ig_user_id": "17841400000000002",
                    "page_id": "100000000000002", "ad_account_id": "200000000002", "competitors": ["one_rival", "two.rival"],
                    "ig_token": "IG_TOKEN_BETASHOP", "ads_token": "META_ADS_TOKEN"}
    assert list(brands_of(folder)) == ["alfa", "gamma", "betashop"]       # the others as they were, in their order
    assert brands_of(folder)["alfa"]["keep_me"] == "x"
    rows = engine.store.audit_rows(20)
    saved = [r for r in rows if r["kind"] == "marketing.brand_saved"]
    assert saved and BETA not in json.dumps(rows, default=str) and "IG_TOKEN_BETASHOP" in json.dumps(saved, default=str)


def test_what_is_typed_is_checked_and_a_brand_never_points_at_another_secret(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server)
    owner = signed_in(server, engine, "boss", "owner")
    before = (folder / ".env").read_text(encoding="utf-8")

    def save(**body):
        body = {"was": "", "name": "Delta", "ig_user_id": "17841400000000004", **body}
        st, out, _ = owner.call("POST", "/api/marketing/brands/save?lang=en", body)
        return st, out.get("code")
    assert save(ig_user_id="1784abc") == (400, "brands.id_bad")
    assert save(ig_user_id="", ad_account_id="") == (400, "brands.need_account")
    assert save(name="alfa") == (409, "brands.name_taken")
    assert save(name="") == (400, "brands.name_bad")
    assert save(instagram="no spaces allowed") == (400, "brands.username_bad")
    assert save(ig_token={"use": "own"}) == (400, "brands.token_missing")
    assert save(ig_token={"use": "DATABASE_URL_X"}) == (400, "brands.token_choice")     # never another secret
    assert save(ig_token={"use": "META_ADS_TOKEN", "value": "x"}) == (400, "brands.token_choice")
    assert save(competitors=",".join(f"r{i}" for i in range(11))) == (400, "brands.too_many_rivals")
    assert owner.call("POST", "/api/marketing/brands/save", {"was": "nope", "name": "X", "ig_user_id": "17841400000000009"})[0] == 404
    assert (folder / ".env").read_text(encoding="utf-8") == before           # nothing written on a refusal


def test_a_brand_changed_to_the_main_token_loses_its_own_and_its_key_stays(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server)
    owner = signed_in(server, engine, "boss", "owner")
    st, out, _ = owner.call("POST", "/api/marketing/brands/save", {
        "was": "alfa", "name": "Alfa Cosmetics", "instagram": "alfa_official", "ig_user_id": "17841400000000001",
        "page_id": "", "ad_account_id": "act_200000000001", "competitors": "",
        "ig_token": {"use": "main"}, "ads_token": {"use": "own", "value": "EAA-alfa-own-" + "o" * 10}})
    assert st == 200 and out["key"] == "alfa" and not out["added"]
    alfa = brands_of(folder)["alfa"]
    assert alfa["name"] == "Alfa Cosmetics" and "page_id" not in alfa and "competitors" not in alfa and "ig_token" not in alfa
    assert alfa["ads_token"] == "META_ADS_TOKEN_ALFA" and alfa["keep_me"] == "x"
    env = read_env(folder / ".env")
    assert "IG_TOKEN_ALFA" not in env                                      # its own token: nobody uses it now
    assert env["META_ADS_TOKEN"] == ADS                                    # gamma still uses the shared one
    assert env["META_ADS_TOKEN_ALFA"].startswith("EAA-alfa-own-")
    st, out, _ = owner.call("POST", "/api/marketing/brands/save", {      # its own kept: no new value needed
        "was": "alfa", "name": "Alfa Cosmetics", "ig_user_id": "17841400000000001", "ad_account_id": "act_200000000001",
        "ig_token": {"use": "main"}, "ads_token": {"use": "own"}})
    assert st == 200 and read_env(folder / ".env")["META_ADS_TOKEN_ALFA"].startswith("EAA-alfa-own-")


def test_a_brand_removed_takes_its_own_token_and_the_last_one_leaves_the_one_account(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server)
    owner = signed_in(server, engine, "boss", "owner")
    st, out, _ = owner.call("POST", "/api/marketing/brands/remove", {"key": "alfa"})
    assert st == 200 and out["tokens_removed"] == ["IG_TOKEN_ALFA"]
    env = read_env(folder / ".env")
    assert "IG_TOKEN_ALFA" not in env and env["META_ADS_TOKEN"] == ADS and list(brands_of(folder)) == ["gamma"]
    assert owner.call("POST", "/api/marketing/brands/remove", {"key": "alfa"})[0] == 404
    assert owner.call("POST", "/api/marketing/brands/remove", {"key": "gamma"})[0] == 200
    env = read_env(folder / ".env")
    assert "META_BRANDS" not in env and env["META_SYSTEM_USER_TOKEN"] == MAIN and env["META_ADS_TOKEN"] == ADS
    assert "marketing.brand_removed" in [r["kind"] for r in engine.store.audit_rows(20)]


def test_settings_that_cannot_be_read_are_never_written_over(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server, brands=None)
    write_env(folder / ".env", {"META_BRANDS": "{not json"})
    owner = signed_in(server, engine, "boss", "owner")
    st, page, _ = owner.call("GET", "/api/marketing/brands")
    assert st == 200 and page["readable"] is False and page["brands"] == []
    st, out, _ = owner.call("POST", "/api/marketing/brands/save", {"name": "X", "ig_user_id": "17841400000000009"})
    assert st == 409 and out["code"] == "brands.unreadable"
    assert read_env(folder / ".env")["META_BRANDS"] == "{not json"


def test_a_name_with_an_apostrophe_is_kept_in_env_and_read_back(site):  # noqa: F811
    server, engine, _ = site
    folder = prepare(server, brands=None)
    owner = signed_in(server, engine, "boss", "owner")
    st, out, _ = owner.call("POST", "/api/marketing/brands/save", {"name": "L'Atelier", "ig_user_id": "17841400000000005"})
    assert st == 200 and out["key"] == "latelier"
    assert brands_of(folder)["latelier"]["name"] == "L'Atelier"
    page = owner.call("GET", "/api/marketing/brands")[1]
    assert page["brands"][0]["name"] == "L'Atelier"


def test_seeing_the_brands_is_not_changing_them(site):  # noqa: F811
    server, engine, _ = site
    prepare(server)
    viewer = signed_in(server, engine, "watcher", "viewer")
    assert viewer.call("GET", "/api/marketing/brands")[0] == 403
    engine.store.execute("INSERT INTO web_role_permissions (role_id, permission) SELECT id, 'marketing.view' "
                         "FROM web_roles WHERE key = 'viewer'")
    assert viewer.call("GET", "/api/marketing/brands")[0] == 200
    assert viewer.call("POST", "/api/marketing/brands/save", {"name": "X", "ig_user_id": "17841400000000009"})[0] == 403
    assert viewer.call("POST", "/api/marketing/brands/remove", {"key": "alfa"})[0] == 403


def test_a_brand_is_checked_saved_or_as_typed_and_checking_writes_nothing(tmp_path):
    """The Brands page's check: a saved brand by its key alone; a brand as typed in its dialog checked as if saved, its
    pasted token given only to the check's own process (agentco read's standard input), .env untouched."""
    import pytest
    from agentco.apps.pages.services.brands import Brands
    from agentco.apps.pages.services.data import DataError
    write_env(tmp_path / ".env", {"META_SYSTEM_USER_TOKEN": MAIN, "IG_TOKEN_ALFA": ALFA, "META_ADS_TOKEN": ADS,
                                  "META_BRANDS": json.dumps(START)})
    before = (tmp_path / ".env").read_bytes()
    asked = []

    def read(what, args=None, tried=None):
        asked.append((what, args, tried))
        return {"mode": "real", "brands": []}
    brands = Brands(tmp_path, restart=lambda folder: False)
    out = brands.check({"brand": "alfa"}, "en", read)
    assert [a[0] for a in asked] == ["social:account_check", "ads:readiness", "social:publish_readiness",
                                     "social:direct_readiness"]
    assert all(a[1] == {"brand": "alfa"} and a[2] is None for a in asked) and out["brand"] == "alfa"
    asked.clear()
    brands.check({"was": "", "name": "Beta Shop", "ig_user_id": "17841400000000002",
                  "ig_token": {"use": "own", "value": BETA}, "ads_token": {"use": "main"}}, "en", read)
    what, args, tried = asked[0]
    assert args == {"brand": "betashop"} and tried["IG_TOKEN_BETASHOP"] == BETA
    assert json.loads(tried["META_BRANDS"])["betashop"]["ig_token"] == "IG_TOKEN_BETASHOP"
    assert (tmp_path / ".env").read_bytes() == before                                   # checked, never written
    with pytest.raises(DataError):
        brands.check({"brand": "nobody"}, "en", read)
    with pytest.raises(DataError):                                                     # never another secret
        brands.check({"was": "", "name": "X", "ig_user_id": "17841400000000004", "ig_token": {"use": "DATABASE_URL"}}, "en", read)


def test_the_second_ads_token_saved_on_connections_is_offered_to_every_brand(tmp_path):
    """META_ADS_TOKEN is typed on Data → Connections → Meta ads; a brand chooses it as its ads token even before any
    brand uses it. Nothing else of the company's can be chosen."""
    import pytest
    from agentco.apps.pages.services.brands import Brands
    from agentco.apps.pages.services.data import DataError
    write_env(tmp_path / ".env", {"META_SYSTEM_USER_TOKEN": MAIN, "META_ADS_TOKEN": ADS, "DATABASE_URL": DB})
    brands = Brands(tmp_path, restart=lambda f: False)
    assert {"var": "META_ADS_TOKEN", "set": True, "main": False, "brands": []} in brands.page()["tokens"]
    luma = {"was": "", "name": "Luma", "ig_user_id": "17841400000000001", "ad_account_id": "123456789",
             "ig_token": {"use": "main"}, "ads_token": {"use": "META_ADS_TOKEN"}}
    brands.save(luma, "en")
    assert brands_of(tmp_path)["luma"]["ads_token"] == "META_ADS_TOKEN"
    assert [t["brands"] for t in brands.page()["tokens"] if t["var"] == "META_ADS_TOKEN"] == [["Luma"]]
    with pytest.raises(DataError):
        brands.save({**luma, "was": "luma", "ads_token": {"use": "DATABASE_URL"}}, "en")
    with pytest.raises(DataError):                                     # an ads token is never a brand's Instagram token
        brands.save({**luma, "was": "luma", "ig_token": {"use": "META_ADS_TOKEN"}}, "en")
    assert read_env(tmp_path / ".env")["META_ADS_TOKEN"] == ADS                       # chosen, never written over
