"""HH_TOKEN_SOURCE=rauf: rauf's sign-in is read, never renewed/revoked/written; its resume cache is read without PDn."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import httpx
import pytest

from hrapp.hh import auth
from hrapp.hh.cli import main as hh_main
from hrapp.hh.client import HhError
from hrapp.hh.rauf import RaufArchive, parse_when

ACCESS = "RAUFACCESS-1234567890abcdef"
REFRESH = "RAUFREFRESH-0987654321fedcba"


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="milliseconds")


@pytest.fixture
def rauf_db(tmp_path, clock):
    path = tmp_path / "dev.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE HhAuth (id INTEGER PRIMARY KEY, accessToken TEXT, refreshToken TEXT, expiresAt DATETIME, "
                "employerId TEXT, employerName TEXT, managerId TEXT, connectedBy TEXT, createdAt DATETIME, "
                "updatedAt DATETIME)")
    con.execute("INSERT INTO HhAuth VALUES (1, ?, ?, ?, '777', 'ACME', 'm1', 'tg1', ?, ?)",
                (ACCESS, REFRESH, iso(clock() + 3600), iso(clock() - 86400), iso(clock() - 3600)))
    con.execute("CREATE TABLE HhResume (id INTEGER PRIMARY KEY, hhId TEXT UNIQUE, title TEXT, fullName TEXT, area TEXT, "
                "age INTEGER, experience INTEGER, salary TEXT, phone TEXT, email TEXT, url TEXT, hhUpdatedAt TEXT, "
                "query TEXT, raw TEXT, savedAt DATETIME, candidateId INTEGER, quyosh INTEGER, quyoshIzoh TEXT, "
                "searchIndex TEXT, areaId TEXT, gender TEXT, manba TEXT, kompaniya INTEGER, kompaniyaIzoh TEXT)")
    rows = [("a1", "Elektrik montajchi", "Ali Valiyev", 31, 60, "8 000 000 UZS", "+998901112233", "ali@x.uz", 1),
            ("a2", "Bosh elektrik", "Vali Aliyev", 45, 200, "", "", "", 0),
            ("a3", "Buxgalter", "Sara Karimova", 27, 30, "700 USD", "", "", 0)]
    for hh_id, title, name, age, exp, sal, phone, email, solar in rows:
        con.execute("INSERT INTO HhResume (hhId, title, fullName, area, age, experience, salary, phone, email, url, "
                    "hhUpdatedAt, query, raw, savedAt, quyosh, kompaniya, searchIndex) VALUES "
                    "(?, ?, ?, 'Toshkent', ?, ?, ?, ?, ?, ?, '2026-09-20T10:00:00+0300', 'rol:1', '{\"first_name\":\"x\"}', "
                    "'2026-09-20 10:00:00', ?, 0, ?)",
                    (hh_id, title, name, age, exp, sal, phone, email, f"https://hh.uz/resume/{hh_id}", solar, name))
    con.commit()
    con.close()
    return path


@pytest.fixture
def rauf_client(make_client, rauf_db):
    return make_client(env={"HH_TOKEN_SOURCE": "rauf", "HH_RAUF_DB": str(rauf_db), "HH_RAUF_FLAGS": "quyosh"})


def test_reads_with_raufs_current_token(rauf_client, fake):
    fake.on("GET", "/me", {"is_employer": True, "employer": {"id": "777"}})
    assert rauf_client.me()["employer"]["id"] == "777"
    assert fake.requests[-1].headers["Authorization"] == f"Bearer {ACCESS}"


def test_expired_token_is_never_renewed_here(rauf_client, rauf_db, fake, clock):
    con = sqlite3.connect(rauf_db)
    con.execute("UPDATE HhAuth SET expiresAt=?", (iso(clock() - 10),))
    con.commit(); con.close()
    fake.on("POST", "/token", fake.token_answer())
    with pytest.raises(HhError) as err:
        rauf_client.me()
    assert err.value.kind == "not_connected" and "rauf" in str(err.value)
    assert not [r for r in fake.requests if r.url.path == "/token"]          # rauf's refresh token is never spent


def test_401_does_not_renew_either(rauf_client, fake):
    fake.on("GET", "/me", httpx.Response(403, json={"errors": [{"type": "oauth", "value": "token_expired"}]}))
    fake.on("POST", "/token", fake.token_answer())
    with pytest.raises(HhError) as err:
        rauf_client.me()
    assert err.value.kind == "not_connected"
    assert [r.url.path for r in fake.requests] == ["/me"]


def test_refresh_token_never_leaves_raufs_base(rauf_client):
    tok = rauf_client.tokens.load()
    assert REFRESH not in repr(tok) and "refresh_token" not in tok
    assert tok["employer"] == {"id": "777", "name": "ACME"} and tok["source"] == "rauf"


def test_nothing_is_written_to_raufs_base(rauf_client, rauf_db):
    before = rauf_db.read_bytes()
    with pytest.raises(HhError):
        rauf_client.tokens.save({"access_token": "x"})
    with pytest.raises(HhError):
        rauf_client.tokens.clear()
    with pytest.raises(HhError):
        rauf_client.revoke()
    with pytest.raises(HhError):
        auth.logout(rauf_client, revoke=True)
    with pytest.raises(HhError):
        auth.start(rauf_client.settings, 0.0)
    assert rauf_db.read_bytes() == before


def test_status_says_rauf_and_no_token(rauf_client, capsys):
    st = auth.status(rauf_client)
    assert st["connected"] and st["source"] == "rauf" and not st["renewable"] and not st["expired"]
    assert hh_main(["status"], client=rauf_client) == 0
    out = capsys.readouterr().out
    assert "rauf" in out and ACCESS not in out and REFRESH not in out


def test_unknown_source_is_a_clear_error(make_client):
    with pytest.raises(HhError) as err:
        make_client(env={"HH_TOKEN_SOURCE": "boshqa"})
    assert err.value.kind == "not_configured"


def test_missing_base_is_a_clear_error(make_client, tmp_path):
    client = make_client(env={"HH_TOKEN_SOURCE": "rauf", "HH_RAUF_DB": str(tmp_path / "yoq.db")})
    with pytest.raises(HhError) as err:
        client.me()
    assert err.value.kind == "not_configured"


def test_archive_search_has_no_personal_data(rauf_db):
    out = RaufArchive(str(rauf_db)).search("elektrik", limit=10)
    assert out["found"] == 2
    text = repr(out)
    for pdn in ("Valiyev", "Aliyev", "+998", "@x.uz", "first_name"):
        assert pdn not in text
    card = out["items"][0]
    assert set(card) == {"hh_id", "title", "city", "age", "experience_years", "salary", "hh_updated", "url", "flags"}
    assert card["flags"] == []                                                # no HH_RAUF_FLAGS: no marks read


def test_archive_filters(rauf_db):
    arc = RaufArchive(str(rauf_db), "quyosh,phone,nope,title")       # PDn, missing and non-flag columns are dropped
    assert arc.search("", experience="moreThan6")["found"] == 1
    assert arc.search("", age_to=30)["found"] == 1
    assert arc.search("", salary_has=True)["found"] == 2
    hit = arc.search("elektrik", flag="quyosh")
    assert hit["found"] == 1 and hit["items"][0]["hh_id"] == "a1" and hit["items"][0]["flags"] == ["quyosh"]
    assert "+998" not in repr(hit)
    with pytest.raises(HhError):
        arc.search("", experience="10yil")
    with pytest.raises(HhError):
        arc.search("", flag="phone")


def test_archive_stats_are_numbers_only(rauf_db):
    st = RaufArchive(str(rauf_db), "quyosh").stats()
    assert st["total"] == 3 and st["with_contacts"] == 1 and st["flags"] == {"quyosh": 1}


def test_archive_cli(rauf_client, capsys):
    assert hh_main(["arxiv", "--qidir", "buxgalter"], client=rauf_client) == 0
    out = capsys.readouterr().out
    assert '"found": 1' in out and "Karimova" not in out


def test_parse_when_forms():
    assert parse_when("2026-12-02T14:47:26.009+00:00") == parse_when("2026-12-02 14:47:26.009")
    assert parse_when(1_800_000_000_000) == 1_800_000_000.0
    assert parse_when("") is None and parse_when("bad") is None
