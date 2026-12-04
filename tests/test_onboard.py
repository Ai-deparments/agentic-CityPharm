"""Any company, fast: description or questionnaire → a company.yaml that always plans without errors."""

import json
from pathlib import Path

import pytest
import yaml

from agentco.catalog import load_catalog
from agentco.onboard import draft_from_description, finalize, questionnaire, write_client_repo
from agentco.resolver import resolve
from agentco.schema import CompanyConfig

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def cat():
    return load_catalog(ROOT / "marketplace")


PHARMACY = {
    "company": {"name": "Shifo Dorixona", "industry_pack": "retail-clothing", "language": "uz",
                "description": "12 pharmacies in Tashkent; wants stock control, purchasing and HR.",
                "locations": ["Chilonzor", "Yunusobod", "Sergeli"], "categories": ["Dori", "Vitaminlar", "Gigiyena"]},
    "departments": {"data": {"enabled": True, "agents_off": ["clearance"]}, "taminot": {"enabled": True}, "hr": {"enabled": True},
                    "moliya": {"enabled": True, "agents_off": ["hisobchi", "auditor"]}, "marketing": {"enabled": False},
                    "savdo": {"enabled": False}, "cx": {"enabled": False}, "pharmacy-lab": {"enabled": True}},
    "connectors": {"pos": {"use": "alipos", "mode": "real"}},      # no real mode yet → demo data + a question
    "reasons": ["Stock and purchasing are the pain points"], "questions": ["Do they sell online?"],
}


def test_finalize_repairs_any_draft(cat):
    cfg, notes, questions = finalize(PHARMACY, cat, "shifo")
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok, plan.errors
    assert cfg["company"]["id"] == "shifo"
    assert "Ignored unknown department 'pharmacy-lab'" in notes
    assert cfg["connectors"]["pos"]["mode"] == "mock" and any("'pos'" in q for q in questions)
    assert "Do they sell online?" in questions
    # one cashier per branch, one buyer per category — from the company's own shape, not the pack's example
    assert sorted(a for a in plan.agents if a.startswith("moliya.kassir#")) == ["moliya.kassir#chilonzor", "moliya.kassir#sergeli", "moliya.kassir#yunusobod"]
    assert sorted(a for a in plan.agents if a.startswith("taminot.category-buyer#")) == [
        "taminot.category-buyer#dori", "taminot.category-buyer#gigiyena", "taminot.category-buyer#vitaminlar"]
    assert "data.clearance" not in plan.agents and "savdo.head" not in plan.agents


def test_description_path_with_a_fake_model(cat):
    seen = {}

    def fake_ask(prompt):
        seen["prompt"] = prompt
        return "Here you go:\n" + json.dumps(PHARMACY)
    draft = draft_from_description("12 pharmacies…", cat, fake_ask)
    assert "CATALOG" in seen["prompt"] and '"taminot"' in seen["prompt"]
    cfg, _, _ = finalize(draft, cat)
    assert resolve(cat, CompanyConfig(**cfg)).ok


def test_questionnaire(cat):
    answers = iter(["Quyosh Energiya", "3", "uz", "Installs solar plants", "Toshkent, Samarqand", "", "Aziz"])
    draft = questionnaire(cat, ask=lambda _: next(answers), show=lambda _: None)
    cfg, _, _ = finalize(draft, cat)
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and cfg["company"]["industry_pack"] == "solar"
    assert cfg["people"][0] == {"name": "Aziz", "telegram_id": None, "owner": True}      # linked later, through the bot
    assert "sifat.inspector#toshkent" in plan.agents


def test_the_questionnaire_asks_only_what_cannot_wait_for_the_web_pages(cat):
    """Fast: departments come from the template, systems from its connectors (demo data until a key is added on the
    Connections page), the owner links Telegram through the bot. Branches and categories stay: agents are copied per
    branch and per category, and no page makes those copies yet."""
    asked, shown = [], []
    answers = iter(["Quyosh Energiya", "3", "uz", "Installs solar plants", "Toshkent", "Panellar", "Aziz"])

    def ask(prompt):
        asked.append(prompt)
        return next(answers)
    draft = questionnaire(cat, ask=ask, show=shown.append)
    assert asked == ["Company name: ", "Pack number [1]: ", "Language uz/ru/en [uz]: ",
                     "What does the business do and what should the AI solve? (one line): ",
                     "Branches / stores / sites, comma separated (Enter to skip): ",
                     "Product categories, comma separated (Enter to skip): ", "Owner name (Enter to skip): "]
    assert "web pages (Departments, Connections)" in shown[-1]
    cfg, _, _ = finalize(draft, cat)
    pack = cat.packs["solar"]
    on = {d for d, v in cfg["departments"].items() if (v if isinstance(v, bool) else v.get("enabled"))}
    assert on == {d for d, v in pack.departments.items() if v and not cat.departments[d].always_on}
    assert cfg["connectors"]["pos"] == {"use": "billz", "mode": "mock"} and cfg["connectors"]["jobs"] == {"use": "hh", "mode": "mock"}
    assert all(c["mode"] == cat.connectors[c["use"]].first_mode() for c in cfg["connectors"].values())   # demo, or the
    assert {c["use"] for c in cfg["connectors"].values() if c["mode"] == "real"} <= {"registry"}       # platform's own data
    assert cfg["people"] == [{"name": "Aziz", "telegram_id": None, "owner": True}]
    assert cfg["company"]["locations"] == ["Toshkent"] and cfg["company"]["categories"] == ["Panellar"]
    assert "taminot.category-buyer#panellar" in resolve(cat, CompanyConfig(**cfg)).agents


def test_a_business_no_template_fits_picks_the_general_one_listed_last(cat):
    shown = []
    answers = iter(["Kitob Uyi", "4", "uz", "Bookshop", "Toshkent", "", ""])
    draft = questionnaire(cat, ask=lambda _: next(answers), show=shown.append)
    assert shown[0].endswith("[4] Other / general business")                 # the templates first, the general one last
    cfg, _, _ = finalize(draft, cat)
    plan = resolve(cat, CompanyConfig(**cfg))
    assert plan.ok and cfg["company"]["industry_pack"] == "general"
    on = {d for d, v in cfg["departments"].items() if (v if isinstance(v, bool) else v.get("enabled"))}
    assert {"savdo", "taminot", "marketing"} <= on


def test_write_client_repo(cat, tmp_path):
    cfg, notes, questions = finalize(PHARMACY, cat, "shifo")
    target = write_client_repo(tmp_path / "client-shifo", cfg, notes, questions, git=False)
    data = yaml.safe_load((target / "company.yaml").read_text())
    assert data["company"]["name"] == "Shifo Dorixona"
    assert (target / "questions-for-client.md").exists() and (target / "knowledge").is_dir()
    assert "build/" in (target / ".gitignore").read_text()
    rules = (target / "CLAUDE.md").read_text()
    assert "client-shifo" in rules and "Never edit the platform" in rules and "docs/teams.md" in rules
    with pytest.raises(FileExistsError):
        write_client_repo(target, cfg, notes, questions, git=False)
