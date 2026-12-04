"""The company's own data lives beside company.yaml, never in it (agentco/companyfile.py)."""
import os
import stat

import yaml

from agentco import companyfile
from agentco.switch import read_company, write_company

PEOPLE = [{"name": "Aziz", "telegram": 111, "can_ask": ["hr"]}]


def _company(tmp_path, **extra):
    path = tmp_path / "company.yaml"
    data = {"company": {"id": "kitob", "name": "Kitob Uyi"}, "departments": {"hr": True}, **extra}
    path.write_text("# Kitob Uyi\n\n" + yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_people_groups_roles_and_branches_go_to_the_private_file(tmp_path):
    path = _company(tmp_path)
    header, data = read_company(path)
    data["people"] = PEOPLE
    data["branches"] = [{"id": "chilonzor", "name": "Chilonzor", "lat": 41.28, "lon": 69.2, "radius_m": 100}]
    write_company(path, header, data)
    public = yaml.safe_load(path.read_text())
    private = yaml.safe_load(companyfile.private_path(path).read_text())
    assert "people" not in public and "branches" not in public and public["departments"] == {"hr": True}
    assert private["people"] == PEOPLE and private["branches"][0]["id"] == "chilonzor"
    assert path.read_text().startswith("# Kitob Uyi")                    # the header stays in company.yaml
    assert read_company(path)[1]["people"] == PEOPLE                    # read back as one company


def test_the_private_file_is_for_the_owner_of_the_folder_only(tmp_path):
    path = _company(tmp_path)
    header, data = read_company(path)
    write_company(path, header, {**data, "people": PEOPLE})
    mode = stat.S_IMODE(os.stat(companyfile.private_path(path)).st_mode)
    assert mode & 0o077 == 0


def test_a_company_from_before_the_split_is_read_and_moved_on_the_next_write(tmp_path):
    path = _company(tmp_path, people=PEOPLE, groups=[{"chat": -100, "department": "hr", "status": "approved"}])
    assert companyfile.load(path)["people"] == PEOPLE                   # still read where it was
    header, data = read_company(path)
    write_company(path, header, data)
    assert "people" not in yaml.safe_load(path.read_text()) and "groups" not in yaml.safe_load(path.read_text())
    assert companyfile.load(path)["groups"][0]["chat"] == -100


def test_the_private_file_wins_over_a_section_left_in_company_yaml(tmp_path):
    path = _company(tmp_path, people=[{"name": "Old", "telegram": 1}])
    companyfile.private_path(path).write_text(yaml.safe_dump({"people": PEOPLE}))
    assert companyfile.load(path)["people"] == PEOPLE


def test_a_teams_copy_with_nothing_private_never_gets_a_private_file(tmp_path):
    path = _company(tmp_path)
    header, data = read_company(path)
    write_company(path, header, {**data, "people": []})
    assert not companyfile.private_path(path).exists()
    assert "people" not in yaml.safe_load(path.read_text())


def test_a_change_of_either_file_is_seen(tmp_path):
    path = _company(tmp_path)
    before = companyfile.mtime(path)
    priv = companyfile.private_path(path)
    priv.write_text(yaml.safe_dump({"people": PEOPLE}))
    os.utime(priv, (before[0] + 5, before[0] + 5))
    assert companyfile.mtime(path) != before
    assert companyfile.mtime(tmp_path / "missing.yaml") is None
