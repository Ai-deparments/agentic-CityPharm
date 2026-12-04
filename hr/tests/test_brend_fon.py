"""A company's sign-in photo (deploy/kompaniyalar/<id>.yaml brend.fon → company.yaml brand.photo → GET /brand/photo):
read only from inside the company's folder, and a company without one keeps the old sign-in page (photo: False)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

from hrapp.apps.core.site import Site

ROOT = Path(__file__).resolve().parents[1]


def _kompaniya():
    spec = importlib.util.spec_from_file_location("kompaniya", ROOT / "deploy" / "kompaniya.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _yaml(folder: Path, brend: str) -> Path:
    path = folder / "acme.yaml"
    path.write_text("kompaniya: {id: acme, nomi: Acme}\n" + brend
                    + "ornatish: {foydalanuvchi: acmehr, papka: /opt/acme-hr, baza: acmehr, rol: acmehr, xizmat: acme-hr, "
                      "portlar: \"8300-8309\"}\n", encoding="utf-8")
    return path


def test_installer_reads_brend_fon_next_to_the_yaml(tmp_path):
    k = _kompaniya()
    (tmp_path / "acme").mkdir()
    (tmp_path / "acme" / "fon.webp").write_bytes(b"RIFF....WEBP")
    c = k.load(str(_yaml(tmp_path, 'brend: {rang: "#1C1C1C", fon: acme/fon.webp}\n')))
    assert c["fon_rel"] == "acme/fon.webp" and k.fon_target(c) == "brand/photo.webp"
    assert k.company_values(c, 8300, "")["brand"]["photo"] == "brand/photo.webp"

    plain = k.load(str(_yaml(tmp_path, 'brend: {rang: "#2D4BD8"}\n')))             # no photo: nothing changes
    assert plain["fon"] == "" and k.company_values(plain, 8300, "")["brand"]["photo"] == ""

    for bad in ("../fon.webp", "acme/fon.gif", "acme/yoq.webp"):
        try:
            k.load(str(_yaml(tmp_path, f'brend: {{fon: "{bad}"}}\n')))
        except k.ConfigError as e:
            assert "brend.fon" in str(e)
        else:
            raise AssertionError(f"{bad} was accepted")


def test_site_serves_the_photo_only_from_the_company_folder(tmp_path):
    company = tmp_path / "company"
    (company / "brand").mkdir(parents=True)
    (company / "brand" / "photo.webp").write_bytes(b"RIFF....WEBP")
    (tmp_path / "outside.webp").write_bytes(b"x")
    data = {"company": {"name": "Acme"}, "brand": {"name": "Acme HR", "photo": "brand/photo.webp"}}
    (company / "company.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    site = Site(company)
    assert site.photo_path() == (company / "brand" / "photo.webp").resolve() and site.brand()["photo"] is True

    data["brand"]["photo"] = "../outside.webp"
    (company / "company.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert site.photo_path() is None and site.brand()["photo"] is False

    del data["brand"]["photo"]
    (company / "company.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert site.brand()["photo"] is False and site.brand()["logo"] is False
