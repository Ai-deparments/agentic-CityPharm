"""The HTTP API in public: whom an app may act for (acts_for, as_owner, approvals), never plain HTTP outside the server,
and `agentco front public` putting it on the internet over HTTPS through Caddy (agentco/public.py, on a fake machine:
nothing here installs or starts anything)."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import httpx
import pytest
import yaml

from agentco import public, service
from agentco.catalog import load_catalog
from agentco.onboard import finalize
from agentco.resolver import resolve
from agentco.runtime.http_api import HttpFront
from agentco.schema import CompanyConfig
from agentco.setup_wizard import save_company
from agentco.who import people_items, person_in

from test_fronts import AZIZ, MALIKA, MARKET, OWNER, api_for

KEY = "k" * 32
PEOPLE = [{"name": "Otabek", "telegram_id": OWNER, "owner": True},
          {"name": "Aziz Karimov", "telegram_id": AZIZ, "can_ask": "*"},
          {"name": "Malika", "telegram_id": MALIKA, "can_ask": "*"}]


@pytest.fixture(autouse=True)
def machine_state(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "STATE_DIR", tmp_path / "state")


def plan(fronts, people=PEOPLE):
    cat = load_catalog(MARKET)
    cfg, _, _ = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, cat)
    cfg["fronts"], cfg["people"] = fronts, people
    return resolve(cat, CompanyConfig(**cfg))


# ------------------------------------------------------------------ whom an app may act for

def test_names_with_spaces_and_ids_are_matched():
    aziz = {"name": "Aziz Karimov", "telegram_id": 777}
    assert people_items("Aziz Karimov, Malika") == ["Aziz Karimov", "Malika"]
    assert person_in("Aziz Karimov, Malika", aziz) and person_in(["777"], aziz) and person_in("*", aziz)
    assert not person_in("Aziz", aziz) and not person_in([], aziz)


@pytest.fixture()
def app(tmp_path):
    api, _ = api_for(tmp_path, replies=("Javob",) * 20, people=PEOPLE,
                     fronts={"app": {"type": "api", "label": "Website", "acts_for": ["Malika"]}})
    api.fronts["app"]["port"] = 0                                                   # any free port for the test
    front = HttpFront(api, "app", KEY).start()
    client = httpx.Client(base_url=front.url, headers={"Authorization": f"Bearer {KEY}"}, timeout=10)
    yield api, client
    client.close()
    front.stop()


def test_an_app_acts_only_for_the_people_the_company_listed(app):
    api, client = app
    assert client.post("/v1/ask", json={"text": "salom", "user": "Malika"}).status_code == 200
    refused = client.post("/v1/ask", json={"text": "salom", "user": "Aziz Karimov"})
    assert refused.status_code == 403 and refused.json()["error"] == "acts_for"
    assert client.get("/v1/agents", params={"user": "Aziz Karimov"}).json()["error"] == "acts_for"
    assert client.get("/v1/conversations/web-1/messages", params={"user": "Aziz Karimov"}).json()["error"] == "acts_for"
    assert client.post("/v1/ask", json={"text": "salom"}).status_code == 200            # the app itself
    owner = client.post("/v1/ask", json={"text": "salom", "user": "Otabek"})          # a leaked key: not the owner
    assert owner.status_code == 403 and "owner" in owner.json()["message"]
    api.fronts["app"]["acts_for"] = "*"                                                # everyone who may use it …
    assert client.post("/v1/ask", json={"text": "salom", "user": "Aziz Karimov"}).status_code == 200
    assert client.post("/v1/ask", json={"text": "salom", "user": "Otabek"}).json()["error"] == "acts_for"   # … but him
    api.fronts["app"]["as_owner"] = True
    assert client.post("/v1/ask", json={"text": "salom", "user": "Otabek"}).status_code == 200


def test_approvals_through_an_app_only_when_switched_on(app):
    api, client = app
    req = api.engine.store.create_approval("taminot.head", "leadership.coo", "Buy flour", 5000000, "stock")
    api.fronts["app"].update({"acts_for": "*", "as_owner": True})
    assert client.get("/v1/approvals", params={"user": "Otabek"}).json()["error"] == "approvals"
    assert client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Otabek"}).status_code == 403
    assert api.engine.store.pending_approvals()[0]["id"] == req                         # still waiting
    api.fronts["app"]["approvals"] = True
    assert client.post(f"/v1/approvals/{req}", json={"decision": "approve", "user": "Otabek"}).status_code == 200


# ------------------------------------------------------------------ never plain HTTP outside the server

@pytest.mark.parametrize("front, error", [
    ({"type": "api", "host": "0.0.0.0"}, "in plain HTTP"),
    ({"type": "api", "public_url": "http://api.client.uz"}, "must be the HTTPS address"),
    ({"type": "api", "access": "owner"}, "as_owner is off"),
    ({"acts_for": "*"}, "for API fronts only"),                                    # a Telegram front knows who writes
])
def test_the_plan_refuses_an_unsafe_api(front, error):
    p = plan({"app": front}, people=PEOPLE)
    assert any(error in e for e in p.errors), p.errors


def test_behind_an_https_proxy_the_api_may_listen_elsewhere_and_carries_its_rules():
    p = plan({"app": {"type": "api", "host": "0.0.0.0", "public_url": "https://api.client.uz/", "acts_for": "Malika, Nobody",
                      "approvals": True}})
    assert p.ok, p.errors
    assert any("acts_for 'Nobody' is not in people" in w for w in p.warnings)
    fr = p.fronts["app"]
    assert (fr["public_url"], fr["acts_for"], fr["as_owner"], fr["approvals"]) == ("https://api.client.uz", ["Malika", "Nobody"], False, True)


# ------------------------------------------------------------------ on the internet over HTTPS (a fake machine)

class Machine:
    """A Linux server as publish() sees it: records every command, keeps the Caddyfile in a test folder."""

    def __init__(self, tmp: Path, caddy=False, root=True, ufw="active", health=200, dns=("203.0.113.5",)):
        self.calls, self.caddy, self.root_user, self.ufw, self.health, self.dns = [], caddy, root, ufw, health, dns
        self.path = tmp / "etc" / "caddy" / "Caddyfile"

    def which(self, name):
        if name == "caddy":
            return "/usr/bin/caddy" if self.caddy else None
        return f"/usr/bin/{name}" if name in ("systemctl", "sudo", "ufw", "apt-get") else None

    def run(self, cmd):
        self.calls.append(cmd)
        args = cmd[1:] if cmd[0] == "sudo" else cmd
        if args[:1] == ["env"] and "install" in args:
            self.caddy = True
        if args[0] == "install":                                   # install -D -m 644 <tmp> <Caddyfile>
            Path(args[-1]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(args[-2], args[-1])
        if args[:2] == ["ufw", "status"]:
            return 0, f"Status: {self.ufw}"
        if args[0] == "journalctl":
            return 0, "acme: challenge failed: connection refused on port 80"
        return 0, ""

    def fetch(self, url):
        if isinstance(self.health, Exception):
            raise self.health
        return self.health

    def system(self, **over):
        values = dict(platform="linux", root=self.root_user, which=self.which, run=self.run,
                      resolve=lambda d: list(self.dns), fetch=self.fetch, caddyfile=self.path, wait=0.3,
                      sleep=lambda s: None)
        values.update(over)
        return public.System(**values)


def company(tmp_path, fronts=None):
    cfg, notes, qs = finalize({"company": {"name": "Demo Burger", "industry_pack": "fast-food"}}, load_catalog(MARKET))
    cfg["people"] = PEOPLE
    cfg["fronts"] = {"app": {"type": "api", "label": "Website", "port": 8300, "acts_for": "*"}} if fronts is None else fronts
    return save_company(tmp_path / "client-demo-burger", cfg, notes, qs)


def site(domain, port, body=public.API_BODY):
    """How the Caddyfile passes one domain on to a local port, with the largest body that site takes."""
    return (f"{domain} {{\n\trequest_body {{\n\t\tmax_size {body}\n\t}}\n"
            f"\treverse_proxy 127.0.0.1:{port} {{\n\t\trequest_buffers 64KiB\n\t}}\n}}")


def front_in_yaml(folder, fid="app"):
    return yaml.safe_load((folder / "company.yaml").read_text(encoding="utf-8"))["fronts"][fid]


def test_an_api_goes_on_the_internet_over_https(tmp_path):
    folder, m, said = company(tmp_path), Machine(tmp_path), []
    out = public.publish(folder, "app", "https://API.client.uz/", m.system(), say=lambda key, **kw: said.append(key))
    assert out == {"url": "https://api.client.uz", "https": True, "api": True, "log": ""}
    assert ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", "caddy"] in m.calls
    assert ["ufw", "allow", "80/tcp"] in m.calls and ["ufw", "allow", "443/tcp"] in m.calls
    assert ["systemctl", "reload", "caddy"] in m.calls
    caddy = m.path.read_text(encoding="utf-8")
    assert site("api.client.uz", 8300) in caddy and public.MARK in caddy
    assert front_in_yaml(folder)["public_url"] == "https://api.client.uz"
    assert said[:2] == ["pub.dns_ok", "pub.installing"] and "pub.firewall" in said
    org = json.loads(service.ensure_build(folder).read_text(encoding="utf-8"))
    assert org["fronts"]["app"]["public_url"] == "https://api.client.uz" and org["fronts"]["app"]["host"] == "127.0.0.1"


def test_slow_clients_and_big_bodies_stay_in_caddy():
    """Caddy waits at most 10 s for a request's headers, closes idle connections, and reads a small request whole before
    passing it on, so a client that sends slowly never holds one of our threads; a body larger than the site takes
    never reaches us. Nothing limits the time of a whole request or response: that would also cut the monitor's live
    events and answers that take minutes."""
    text = public.caddyfile({"api.client.uz": (8300, public.API_BODY), "admin.client.uz": (8200, public.WEB_BODY)})
    head = text.split("admin.client.uz {", 1)[0]
    assert "\n{\n\tservers {\n\t\ttimeouts {\n\t\t\tread_header 10s\n\t\t\tidle 2m\n" in head   # global options, before any site
    assert site("api.client.uz", 8300) in text and site("admin.client.uz", 8200, public.WEB_BODY) in text
    assert not re.search(r"^\s*(read_body|write)\b", text, re.M)


def test_without_root_every_step_goes_through_sudo(tmp_path):
    folder, m = company(tmp_path), Machine(tmp_path, root=False, caddy=True, ufw="inactive")
    public.publish(folder, "app", "api.client.uz", m.system())
    assert all(c[0] == "sudo" for c in m.calls if c[:2] != ["caddy", "validate"])   # checking the file needs no rights
    assert ["sudo", "ufw", "status"] in m.calls and not any("allow" in c for c in m.calls)   # ufw off: left alone


def test_it_stops_before_changing_anything_when_it_cannot_be_done(tmp_path):
    folder = company(tmp_path)
    cases = [(Machine(tmp_path).system(platform="darwin"), "api.client.uz", "pub.linux"),
             (Machine(tmp_path, dns=()).system(), "api.client.uz", "pub.dns"),
             (Machine(tmp_path).system(), "not a domain", "pub.domain_bad"),
             (Machine(tmp_path, root=False).system(which=lambda n: "/usr/bin/systemctl" if n == "systemctl" else None),
              "api.client.uz", "pub.root")]
    for system, domain, code in cases:
        with pytest.raises(public.PublicError) as exc:
            public.publish(folder, "app", domain, system)
        assert exc.value.code == code
    with pytest.raises(public.PublicError) as exc:
        public.publish(folder, "nope", "api.client.uz", Machine(tmp_path).system())
    assert exc.value.code == "pub.no_front"
    assert "public_url" not in front_in_yaml(folder) and not (tmp_path / "etc").exists()


def test_someone_elses_caddy_sites_are_never_overwritten(tmp_path):
    folder, m = company(tmp_path), Machine(tmp_path, caddy=True)
    m.path.parent.mkdir(parents=True)
    m.path.write_text("shop.example.uz {\n\troot * /var/www/shop\n\tfile_server\n}\n", encoding="utf-8")
    with pytest.raises(public.PublicError) as exc:
        public.publish(folder, "app", "api.client.uz", m.system())
    assert exc.value.code == "pub.caddy_foreign" and "shop.example.uz" in m.path.read_text(encoding="utf-8")
    m.path.write_text(":80 {\n\t# Set this path\n\troot * /usr/share/caddy\n\n\tfile_server\n}\n", encoding="utf-8")
    public.publish(folder, "app", "api.client.uz", m.system())                     # the package's starter page: ours
    assert "api.client.uz" in m.path.read_text(encoding="utf-8")


def test_two_apis_share_caddy_and_one_can_go_off_again(tmp_path):
    folder = company(tmp_path, {"app": {"type": "api", "port": 8300, "acts_for": "*"},
                                "crm": {"type": "api", "port": 8301, "acts_for": ["Malika"]}})
    m = Machine(tmp_path, caddy=True)
    public.publish(folder, "app", "api.client.uz", m.system())
    public.publish(folder, "crm", "crm.client.uz", m.system())
    caddy = m.path.read_text(encoding="utf-8")
    assert site("api.client.uz", 8300) in caddy and site("crm.client.uz", 8301) in caddy
    assert public.publish(folder, "app", None, m.system())["url"] == ""
    assert "api.client.uz" not in m.path.read_text(encoding="utf-8") and "crm.client.uz" in m.path.read_text(encoding="utf-8")
    assert "public_url" not in front_in_yaml(folder, "app") and front_in_yaml(folder, "crm")["public_url"] == "https://crm.client.uz"


def test_it_says_what_works_when_the_answer_does_not_come(tmp_path):
    folder = company(tmp_path)
    down = public.publish(folder, "app", "api.client.uz", Machine(tmp_path, caddy=True, health=502).system())
    assert (down["https"], down["api"]) == (True, False)                           # HTTPS works, the company is stopped
    none = public.publish(folder, "app", "api.client.uz", Machine(tmp_path, caddy=True, health=OSError("no tls")).system())
    assert (none["https"], none["api"]) == (False, False) and "challenge failed" in none["log"]


def test_doctor_checks_the_public_address(tmp_path):
    from agentco.checks import Check
    from agentco.envfile import write_env
    folder = company(tmp_path, {"app": {"type": "api", "port": 8300, "acts_for": "*", "public_url": "https://api.client.uz"}})
    write_env(folder / ".env", {"APP_API_KEY": "x" * 32, "ANTHROPIC_API_KEY": "sk-ant-dummy"})
    ok = lambda key, models: Check(True, "claude.ok")                                # noqa: E731
    for status, code in ((200, "dr.public_ok"), (502, "dr.public_down"), (OSError("refused"), "dr.public_bad")):
        def check_url(url, status=status):
            assert url == "https://api.client.uz/v1/health"
            if isinstance(status, Exception):
                raise status
            return status
        codes = [c for c, *_ in service.doctor(folder, check_claude=ok, check_url=check_url)]
        assert code in codes, codes


def test_the_setup_menu_adds_an_api_with_its_people_and_puts_it_online(tmp_path):
    from agentco.setup_wizard import edit_fronts
    from test_setup import Script, deps
    folder = company(tmp_path, fronts={})
    published = []

    def publish(folder, fid, domain, say):
        published.append((fid, domain))
        say("pub.dns_ok", domain=domain, ips="203.0.113.5")
        return {"url": f"https://{domain}", "https": True, "api": True, "log": ""}

    d, _ = deps(publish=publish)
    #         name    label      acts for                 as owner  approvals  online now  domain
    script = Script(["web", "Website", "Aziz Karimov, Malika", "",       "",        "y",        "api.client.uz"], [])
    assert edit_fronts(folder, script.console("en"), d, 3) is True
    spec = front_in_yaml(folder, "web")
    assert spec["acts_for"] == ["Aziz Karimov", "Malika"] and "as_owner" not in spec and "approvals" not in spec
    assert published == [("web", "api.client.uz")]
    assert "api.client.uz points to 203.0.113.5" in script.text and "The API is on the internet: https://api.client.uz" in script.text
    assert "DNS A record" in script.text                                           # it said what it needs first
