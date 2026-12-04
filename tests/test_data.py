"""The data pages (agentco/apps/pages/services/data.py, agentco/files.py): connecting a company's systems from the web — keys tried
before they are saved, never written anywhere but .env, never sent back — and the documents the agents read, including
Word, Excel and PDF files."""

from __future__ import annotations

import io
import json
import subprocess
import threading
import zipfile

import pytest

from agentco.apps.accounts.services import Auth
from agentco.envfile import read_env, write_env
from agentco.files import FileError, read_tables, read_text
from agentco.switch import read_company
from agentco.runtime.store import scratch_url
from agentco.apps.pages.services.data import Data, DataError
from agentco.config.server import UIServer
from test_auth import GOOD, Browser
from test_permissions import company


# ------------------------------------------------------------------ files people give the agents
def xlsx(sheets, date_cells=()):
    """A minimal real .xlsx: shared strings, numbers, an inline string, a date-formatted cell, several sheets."""
    strings, shared = [], {}

    def ref(r, c):
        name = ""
        c += 1
        while c:
            c, rem = divmod(c - 1, 26)
            name = chr(65 + rem) + name
        return f"{name}{r + 1}"
    parts = {}
    for i, (name, rows) in enumerate(sheets.items(), 1):
        xml_rows = []
        for r, row in enumerate(rows):
            cells = []
            for c, v in enumerate(row):
                if v is None:
                    continue
                if isinstance(v, str):
                    if v.startswith("inline:"):
                        cells.append(f'<c r="{ref(r, c)}" t="inlineStr"><is><t>{v[7:]}</t></is></c>')
                        continue
                    idx = shared.setdefault(v, len(strings))
                    if idx == len(strings):
                        strings.append(v)
                    cells.append(f'<c r="{ref(r, c)}" t="s"><v>{idx}</v></c>')
                else:
                    style = ' s="1"' if (name, r, c) in date_cells else ""
                    cells.append(f'<c r="{ref(r, c)}"{style}><v>{v}</v></c>')
            xml_rows.append(f'<row r="{r + 1}">{"".join(cells)}</row>')
        parts[f"xl/worksheets/sheet{i}.xml"] = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                                f'<sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    parts["xl/workbook.xml"] = (f'<workbook {m} {r}><sheets>' + "".join(
        f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
    parts["xl/_rels/workbook.xml.rels"] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>' for i in range(1, len(sheets) + 1))
        + "</Relationships>")
    parts["xl/sharedStrings.xml"] = f'<sst {m}>' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>"
    parts["xl/styles.xml"] = f'<styleSheet {m}><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for name, body in parts.items():
            z.writestr(name, body)
    return buf.getvalue()


def docx(blocks):
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = ""
    for kind, value in blocks:
        if kind == "h1":
            body += f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{value}</w:t></w:r></w:p>'
        elif kind == "p":
            body += f"<w:p><w:r><w:t>{value}</w:t></w:r></w:p>"
        elif kind == "table":
            body += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row)
                                       + "</w:tr>" for row in value) + "</w:tbl>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document {w}><w:body>{body}</w:body></w:document>")
    return buf.getvalue()


def pdf(line):
    """A one-page PDF with one line of text (offsets computed, as a real writer does)."""
    stream = f"BT /F1 18 Tf 10 100 Td ({line}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 144] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_spreadsheets_are_read_sheet_by_sheet_with_dates_numbers_and_cyrillic(tmp_path):
    data = xlsx({"Qoldiq": [["Mahsulot", "Filial", "Soni", "Sana"], ["Un", "Chilonzor", 150, 45936], ["Pishloq", "inline:Yunusobod", 40.5, None]],
                 "Narx": [["Mahsulot", "Narx"], ["Un", 9500]]}, date_cells={("Qoldiq", 1, 3)})
    stock, price = read_tables(data, "ombor.xlsx")
    assert stock.name == "Qoldiq" and stock.rows[0] == ["Mahsulot", "Filial", "Soni", "Sana"]
    assert stock.rows[1] == ["Un", "Chilonzor", 150, "2025-10-06"] and stock.rows[2] == ["Pishloq", "Yunusobod", 40.5]
    assert price.rows == [["Mahsulot", "Narx"], ["Un", 9500]]
    csv_1251 = "Товар;Остаток\nМука;150\n".encode("cp1251")                 # what Excel saves Cyrillic CSV as
    [table] = read_tables(csv_1251, "qoldiq.csv")
    assert table.rows == [["Товар", "Остаток"], ["Мука", "150"]]
    f = tmp_path / "ombor.xlsx"
    f.write_bytes(data)
    assert "## Qoldiq" in read_text(f) and "Un | Chilonzor | 150 | 2025-10-06" in read_text(f)


def test_word_and_pdf_documents_become_text(tmp_path):
    (tmp_path / "tatil.docx").write_bytes(docx([("h1", "Ta'til qoidalari"), ("p", "Yillik ta'til 21 ish kuni."),
                                               ("table", [["Lavozim", "Kun"], ["Oshpaz", "24"]])]))
    text = read_text(tmp_path / "tatil.docx")
    assert text.startswith("# Ta'til qoidalari") and "Yillik ta'til 21 ish kuni." in text and "Oshpaz | 24" in text
    (tmp_path / "narx.pdf").write_bytes(pdf("Paracetamol 5000 som"))
    assert "Paracetamol 5000 som" in read_text(tmp_path / "narx.pdf")


def test_damaged_huge_or_tricky_office_files_are_refused(tmp_path):
    with pytest.raises(FileError) as bad:
        read_tables(b"not a zip at all", "x.xlsx")
    assert bad.value.code == "file.bad"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:                   # a few KB that unpack to 220 MB
        z.writestr("xl/workbook.xml", b"0" * (220 * 2 ** 20))
    with pytest.raises(FileError) as big:
        read_tables(buf.getvalue(), "bomb.xlsx")
    assert big.value.code == "file.big"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><w:document xmlns:w="w">&a;</w:document>')
    (tmp_path / "trick.docx").write_bytes(buf.getvalue())
    with pytest.raises(FileError):
        read_text(tmp_path / "trick.docx")


# ------------------------------------------------------------------ the knowledge package reads them
def test_the_agents_read_word_excel_and_pdf_and_a_bad_file_says_why(tmp_path):
    import yaml
    from agentco.bundle import client_org
    from agentco.catalog import load_catalog
    from agentco.resolver import resolve
    from agentco.runtime.engine import Engine
    from agentco.runtime.llm import ScriptedLLM
    from agentco.runtime.packages import search_path
    from agentco.runtime.store import Store
    from agentco.schema import CompanyConfig
    from test_framework import MARKET, base
    client = tmp_path / "client-t"
    kdir = client / "knowledge"
    (kdir / "hr").mkdir(parents=True)
    (client / "company.yaml").write_text(yaml.safe_dump(base(packages={"knowledge": True}), sort_keys=False))
    (kdir / "hr" / "tatil.docx").write_bytes(docx([("h1", "Ta'til"), ("p", "Yillik ta'til 21 ish kuni.")]))
    (kdir / "narxlar.xlsx").write_bytes(xlsx({"Narx": [["Mahsulot", "Narx"], ["Paracetamol", 5000]]}))
    (kdir / "katalog.pdf").write_bytes(pdf("Vitamin C 12000 som"))
    (kdir / "buzuq.xlsx").write_bytes(b"broken")
    plan = resolve(load_catalog(MARKET, company_dir=client), CompanyConfig(**base(packages={"knowledge": True})))
    org = json.loads(json.dumps(client_org(plan), default=str))
    store = Store()
    engine = Engine(org, ScriptedLLM([]), store, packages_path=search_path(), company_dir=client)   # reads at start
    files = {r["path"]: r for r in store.query("SELECT * FROM knowledge_files")}
    assert files["hr/tatil.docx"]["chunks"] == 1 and files["narxlar.xlsx"]["chunks"] == 1 and files["katalog.pdf"]["chunks"] == 1
    assert files["buzuq.xlsx"]["chunks"] == 0 and files["buzuq.xlsx"]["problem"] == "file.bad"
    bodies = {r["source"]: r["body"] for r in store.query("SELECT source, body FROM knowledge_chunks")}
    assert "Paracetamol,5000" in bodies["narxlar.xlsx"] and "21 ish kuni" in bodies["hr/tatil.docx"]
    assert "Vitamin C 12000" in bodies["katalog.pdf"]
    hit = engine.hub.tools["knowledge"]["search"]("Paracetamol narx")[0]
    assert hit["source"] == "narxlar.xlsx" and hit["text"].startswith("Mahsulot,Narx")      # the row keeps its header


# ------------------------------------------------------------------ connections
class Restarts:
    def __init__(self):
        self.count = 0

    def __call__(self, folder):
        self.count += 1
        return True


@pytest.fixture()
def demo(tmp_path):
    company(tmp_path)
    folder = tmp_path / "client-demo"
    write_env(folder / ".env", {"DATABASE_URL": scratch_url()})
    restarts = Restarts()
    return folder, Data(folder, restart=restarts), restarts


def test_connections_show_each_system_its_keys_and_who_uses_it_never_a_key(demo):
    folder, data, _ = demo
    write_env(folder / ".env", {"BILLZ_SECRET_TOKEN": "sk-very-secret-billz"})
    header, cfg = read_company(folder / "company.yaml")
    cfg["connectors"]["pos"] = {"use": "billz", "mode": "real"}
    cfg["connectors"]["stock"] = {"use": "billz", "mode": "real"}
    from agentco.switch import write_company
    write_company(folder / "company.yaml", header, cfg)
    page = data.connections("en")
    assert "sk-very-secret-billz" not in json.dumps(page)                       # whether it is set, never its value
    billz = next(s for s in page["systems"] if s["id"] == "billz")
    assert billz["state"] == "real" and billz["can_real"] and [c["id"] for c in billz["capabilities"]] == ["pos", "stock"]
    assert billz["keys"] == [{"var": "BILLZ_SECRET_TOKEN", "set": True, "label": "Integration key",
                              "where": "BILLZ → Settings → Integrations → secret token", "secret": True, "example": "", "optional": False,
                              "typed": True}]
    assert billz["agents"] > 0 and billz["departments"] and billz["docs"] == "https://docs.billz.io/"
    assert any(o["id"] == "iiko" for c in billz["capabilities"] for o in c["others"])
    attendance = next(s for s in page["systems"] if "attendance" in [c["id"] for c in s["capabilities"]])
    assert attendance["state"] == "demo" and attendance["can_real"] is False
    assert page["summary"]["real"] >= 1


def test_a_key_is_tried_before_it_is_saved_and_never_through_the_disk_or_the_command_line(demo):
    folder, data, restarts = demo
    calls = []

    def run(cmd, input=None, **kw):
        calls.append((cmd, input))
        report = {"connector": "billz", "mode": "real", "ok": True,
                  "tools": [{"capability": "pos", "tool": "list_branches", "ok": True, "rows": 2, "seconds": 0.4,
                             "sample": {"branches": [{"id": "1", "name": "Chilonzor"}]}}]}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(report) + "\n", "")
    data.run = run
    header, cfg = read_company(folder / "company.yaml")
    cfg["connectors"]["pos"] = {"use": "billz", "mode": "mock"}
    from agentco.switch import write_company
    write_company(folder / "company.yaml", header, cfg)
    report = data.check("billz", {"BILLZ_SECRET_TOKEN": "typed-key-123"}, "en")
    cmd, given = calls[-1]
    assert report["ok"] and report["tried"] and "--env-stdin" in cmd and "--real" in cmd
    assert "typed-key-123" not in " ".join(cmd) and json.loads(given) == {"BILLZ_SECRET_TOKEN": "typed-key-123"}
    assert "BILLZ_SECRET_TOKEN" not in read_env(folder / ".env")                  # tried, not saved
    saved = json.loads((folder / "run" / "connections.json").read_text())
    assert saved["billz"]["ok"] is True and "Chilonzor" not in json.dumps(saved)   # how it went, not what it said
    with pytest.raises(DataError) as injected:                                    # a line break would add a line
        data.connect("billz", {"BILLZ_SECRET_TOKEN": "abc\nDATABASE_URL=postgres://evil"}, "en")
    assert injected.value.code == "data.value_bad"
    with pytest.raises(DataError) as other:
        data.connect("billz", {"OPENAI_API_KEY": "x"}, "en")
    assert other.value.code == "data.no_key"
    done = data.connect("billz", {"BILLZ_SECRET_TOKEN": "typed-key-123"}, "en")
    assert done["restarted"] and restarts.count == 1
    assert read_env(folder / ".env")["BILLZ_SECRET_TOKEN"] == "typed-key-123"
    assert read_company(folder / "company.yaml")[1]["connectors"]["pos"] == {"use": "billz", "mode": "real"}
    import stat
    assert stat.S_IMODE((folder / ".env").stat().st_mode) == 0o600


def test_switching_systems_modes_and_demo_only_systems(demo):
    folder, data, restarts = demo
    cfg = read_company(folder / "company.yaml")[1]
    pos_before = cfg["connectors"]["pos"]["use"]
    res = data.switch("pos", "moysklad", "en")
    assert res["mode"] == "mock" and read_company(folder / "company.yaml")[1]["connectors"]["pos"] == {"use": "moysklad", "mode": "mock"}
    with pytest.raises(DataError):
        data.switch("pos", "elevenlabs", "en")                                   # does not answer sales questions
    attendance = read_company(folder / "company.yaml")[1]["connectors"]["attendance"]["use"]
    with pytest.raises(DataError) as demo_only:
        data.connect(attendance, {}, "en")
    assert demo_only.value.code == "data.demo_only"
    assert data.set_mode(attendance, "off", "en")["message"].endswith("the agents do not ask it.")
    assert read_company(folder / "company.yaml")[1]["connectors"]["attendance"]["mode"] == "off"
    with pytest.raises(DataError) as keys:
        data.set_mode("moysklad", "real", "en")                                  # no key saved yet
    assert keys.value.code == "data.keys_missing"
    assert restarts.count == 2 and pos_before != "moysklad"


def test_voice_systems_show_and_switch_like_the_ones_a_company_named(demo):
    folder, data, restarts = demo
    assert not {"speech", "tts"} & set(read_company(folder / "company.yaml")[1]["connectors"])   # company.yaml names none
    page = data.connections("en")
    voice = {s["id"]: (s["state"], s["missing"]) for s in page["systems"] if s["id"] in ("openrouter", "openrouter-tts")}
    assert voice == {"openrouter": ("keys", ["OPENROUTER_API_KEY"]), "openrouter-tts": ("keys", ["OPENROUTER_API_KEY"])}
    data.set_mode("openrouter-tts", "off", "en")                                # answers in text only: named from now on
    conns = read_company(folder / "company.yaml")[1]["connectors"]
    assert conns["tts"] == {"use": "openrouter-tts", "mode": "off"} and "speech" not in conns
    assert data.switch("speech", "groq", "en")["mode"] == "mock"                # another system, its demo until its key
    assert read_company(folder / "company.yaml")[1]["connectors"]["speech"] == {"use": "groq", "mode": "mock"}
    assert restarts.count == 2


def test_a_department_page_shows_only_its_own_systems_and_a_plans_own_choice_is_named_at_its_first_change(demo):
    folder, data, restarts = demo
    from agentco.switch import write_company
    header, cfg = read_company(folder / "company.yaml")
    cfg["departments"]["marketing"] = True
    cfg["connectors"].pop("planner", None)                                      # the pack's choice, not named
    write_company(folder / "company.yaml", header, cfg)
    page = data.connections("en", department="marketing")
    ids = {s["id"]: s for s in page["systems"]}
    assert "metricool" in ids and ids["metricool"]["state"] == "demo"           # SMM's planner: seen, so it can be connected
    assert [c["id"] for c in ids["metricool"]["capabilities"]] == ["planner"]
    caps = {c["id"] for s in page["systems"] for c in s["capabilities"]}
    assert "attendance" not in caps                                            # another department's
    assert not {"pos", "speech", "tts"} & caps                                 # shared with other departments: set on Connections
    assert {"pos", "speech"} <= {c["id"] for s in data.connections("en")["systems"] for c in s["capabilities"]}
    data.set_mode("metricool", "off", "en")
    assert read_company(folder / "company.yaml")[1]["connectors"]["planner"] == {"use": "metricool", "mode": "off"}
    assert restarts.count == 1


def _marketing(folder, on):
    from agentco.switch import write_company
    header, cfg = read_company(folder / "company.yaml")
    cfg["departments"]["marketing"] = on
    write_company(folder / "company.yaml", header, cfg)


def test_openai_pictures_have_a_card_of_their_own_and_connecting_it_switches_creative_to_them(demo):
    from agentco.setup_text import capability
    folder, data, restarts = demo
    _marketing(folder, True)                                                   # its agents make pictures (creative)
    before = read_company(folder / "company.yaml")[1]["connectors"].get("creative")
    assert (before or {}).get("use") != "openai-images"
    page = data.connections("en")
    openai = next(s for s in page["systems"] if s["id"] == "openai-images")
    assert openai["state"] == "unused" and openai["offer"] == [capability("creative", "en")] and openai["agents"] > 0
    assert [k["var"] for k in openai["keys"]] == ["OPENAI_API_KEY"] and openai["missing"] == ["OPENAI_API_KEY"]
    assert "openai-images" in {s["id"] for s in data.connections("en", department="marketing")["systems"]}
    calls = []

    def run(cmd, input=None, **kw):
        calls.append((cmd, input))
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"connector": "openai-images", "mode": "real", "ok": True,
                                                                "tools": []}) + "\n", "")
    data.run = run
    data.check("openai-images", {"OPENAI_API_KEY": "sk-proj-typed"}, "en")     # tried before anything uses it
    cmd, given = calls[-1]
    assert cmd[cmd.index("--capability") + 1] == "creative" and "sk-proj-typed" not in " ".join(cmd)
    assert "OPENAI_API_KEY" not in read_env(folder / ".env")
    with pytest.raises(DataError) as keys:
        data.connect("openai-images", {}, "en")
    assert keys.value.code == "data.keys_missing"
    assert read_company(folder / "company.yaml")[1]["connectors"].get("creative") == before and restarts.count == 0
    done = data.connect("openai-images", {"OPENAI_API_KEY": "sk-proj-typed"}, "en")
    assert done["restarted"] and restarts.count == 1
    assert read_env(folder / ".env")["OPENAI_API_KEY"] == "sk-proj-typed"
    assert read_company(folder / "company.yaml")[1]["connectors"]["creative"] == {"use": "openai-images", "mode": "real"}
    after = data.connections("en")
    assert "sk-proj-typed" not in json.dumps(after)
    openai = next(s for s in after["systems"] if s["id"] == "openai-images")
    assert openai["state"] == "real" and openai["offer"] == [] and [c["id"] for c in openai["capabilities"]] == ["creative"]


def test_a_system_is_offered_only_when_something_asks_what_it_answers(demo):
    folder, data, _ = demo
    _marketing(folder, False)
    if "creative" in data._asked():
        pytest.skip("another department of this pack makes pictures")
    assert "openai-images" not in {s["id"] for s in data.connections("en")["systems"]}
    with pytest.raises(DataError) as nobody:
        data.connect("openai-images", {"OPENAI_API_KEY": "sk-proj-typed"}, "en")
    assert nobody.value.code == "data.no_system" and "OPENAI_API_KEY" not in read_env(folder / ".env")


def test_a_real_check_in_demo_mode_runs_end_to_end(demo):
    folder, data, _ = demo
    attendance = read_company(folder / "company.yaml")[1]["connectors"]["attendance"]["use"]
    report = data.check(attendance, {}, "en")
    assert report["ok"] and report["mode"] == "mock" and all(t["ok"] for t in report["tools"] if t.get("ok") is not None)


# ------------------------------------------------------------------ documents on the page
def test_documents_list_what_was_read_and_what_an_agent_would_find(demo):
    folder, data, _ = demo
    from agentco.runtime.store import Store
    store = Store(read_env(folder / ".env")["DATABASE_URL"])
    store.execute("CREATE TABLE IF NOT EXISTS knowledge_chunks (id BIGSERIAL PRIMARY KEY, source TEXT NOT NULL, title TEXT, body TEXT, "
                  "tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(body, ''))) STORED)")
    store.execute("CREATE TABLE IF NOT EXISTS knowledge_files (path TEXT PRIMARY KEY, mtime DOUBLE PRECISION, chunks INTEGER, problem TEXT)")
    kdir = folder / "knowledge"
    (kdir / "hr").mkdir(parents=True)
    read_file, new_file, bad_file = kdir / "hr" / "tatil.md", kdir / "narx.csv", kdir / "buzuq.pdf"
    read_file.write_text("# Ta'til\n\nYillik ta'til 21 ish kuni.")
    new_file.write_text("Mahsulot,Narx\nUn,9500\n")
    bad_file.write_bytes(b"x")
    store.execute("INSERT INTO knowledge_files VALUES (%s, %s, 1, NULL), (%s, %s, 0, 'file.bad')",
                  ("hr/tatil.md", read_file.stat().st_mtime, "buzuq.pdf", bad_file.stat().st_mtime))
    store.execute("INSERT INTO knowledge_chunks (source, title, body) VALUES ('hr/tatil.md', 'Ta''til', 'Yillik ta''til 21 ish kuni.')")
    page = data.documents("en")
    states = {d["path"]: (d["state"], d["department"]) for d in page["documents"]}
    assert states == {"hr/tatil.md": ("read", "hr"), "narx.csv": ("waiting", ""), "buzuq.pdf": ("problem", "")}
    assert next(d for d in page["documents"] if d["path"] == "buzuq.pdf")["problem"].startswith("This file could not be read")
    found = data.search("ta'til necha kun", "hr", "en")
    assert found["results"][0]["source"] == "hr/tatil.md" and found["results"][0]["used"]
    assert data.search("ta'til necha kun", "taminot", "en")["results"] == []       # HR's file: not for supply's agents
    assert data.search("??", "", "en") == {"results": [], "query": ""}
    store.close()


def test_the_data_pages_are_closed_to_roles_without_the_permission(tmp_path):
    api, engine, _ = company(tmp_path)
    folder = tmp_path / "client-demo"
    auth = Auth(engine.store)
    auth.accounts.create("egasi", GOOD, roles=["owner"])
    auth.accounts.create("korish", GOOD + "v", roles=["viewer"])
    server = UIServer(folder, 0, token="k" * 20, auth=auth, data=Data(folder, restart=lambda f: False))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        viewer, owner = Browser(server), Browser(server)
        viewer.call("POST", "/api/auth/login", {"login": "korish", "password": GOOD + "v"})
        owner.call("POST", "/api/auth/login", {"login": "egasi", "password": GOOD})
        assert viewer.call("GET", "/api/data/connections")[1]["code"] == "auth.forbidden"
        assert viewer.call("GET", "/api/data/documents")[1]["code"] == "auth.forbidden"
        assert viewer.call("POST", "/api/data/connections/mode", {"connector": "x", "mode": "off"})[1]["code"] == "auth.forbidden"
        assert owner.call("GET", "/api/data/connections")[0] == 200
        status, body, _ = owner.call("POST", "/api/data/documents/upload?name=qoidalar.md&dept=hr", raw="# Qoidalar\n\nIsh 9:00 da.",
                                     ctype="application/octet-stream")
        assert status == 200 and (folder / "knowledge" / "hr" / "qoidalar.md").exists()
        assert owner.call("POST", "/api/data/documents/upload?name=../../x.md", raw="x", ctype="application/octet-stream")[0] == 400
        assert owner.call("GET", "/api/data/nope")[0] == 404
        attendance = read_company(folder / "company.yaml")[1]["connectors"]["attendance"]["use"]
        assert owner.call("POST", "/api/data/connections/mode", {"connector": attendance, "mode": "off"})[0] == 200
        assert owner.call("POST", "/api/data/documents/delete", {"path": "hr/qoidalar.md"})[0] == 200
        changes = [(r["kind"], json.loads(r["detail"])) for r in
                   engine.store.query("SELECT kind, detail FROM audit WHERE agent='web' AND kind LIKE 'data.%%' ORDER BY id")]
        assert [(kind, d["user"], d.get("path") or d.get("connector")) for kind, d in changes] == [   # who changed what;
            ("data.document_added", "egasi", "hr/qoidalar.md"), ("data.mode", "egasi", attendance),    # refused ones: not
            ("data.document_deleted", "egasi", "hr/qoidalar.md")]
    finally:
        server.shutdown()
        server.server_close()
