"""Вход Claude: долгий токен из файла и пауза сторожей на мёртвом входе
(scripts/claude_vhod.py, scripts/claude_vhod.sh).

25.11 истёк интерактивный вход аккаунта отдела: «Login expired · Please
run /login». Агенты замолчали, а сторож отдела поднимал специалистов ~42
раза в час. Здесь ни сети, ни настоящего claude: журнал сессий, Telegram,
проба и сам claude подменены. Токен выдуманный.
"""
import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

sys.path.insert(0, "scripts")
import claude_vhod as kv  # noqa: E402
import limit  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOXTA = "sk-ant-oat01-SOXTA" + "TOKEN" + "0000"      # выдуманный
NOW = 1_800_000_000.0
CHAT = -100777
CFG = {"chat_id": CHAT, "allow": {4242}}


def _fayl(tmp_path, mode=0o600, matn=SOXTA + "\n"):
    papka = tmp_path / "sek"
    papka.mkdir(mode=0o700, exist_ok=True)
    p = papka / "claude-oauth-token"
    p.write_text(matn)
    os.chmod(p, mode)
    return str(p)


# ═══════════════════════ токен из файла ═══════════════════════

def test_token_read_only_from_own_600_file(tmp_path):
    p = _fayl(tmp_path)
    assert kv.token(p) == SOXTA


def test_no_file_means_no_token(tmp_path):
    assert kv.token(str(tmp_path / "net")) == ""
    assert "файла нет" in kv.pochemu_net(str(tmp_path / "net"))


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o660])
def test_open_file_is_ignored(tmp_path, mode):
    p = _fayl(tmp_path, mode)
    assert kv.token(p) == ""
    assert "600" in kv.pochemu_net(p)


@pytest.mark.parametrize("matn", ["", "\n", "dva slova\n"])
def test_empty_or_strange_file_is_ignored(tmp_path, matn):
    assert kv.token(_fayl(tmp_path, matn=matn)) == ""


def test_directory_is_not_a_token(tmp_path):
    d = tmp_path / "papka"
    d.mkdir(mode=0o700)
    assert kv.token(str(d)) == ""


def test_env_gets_token_only_when_file_is_good(tmp_path):
    base = {"PATH": "/usr/bin", "HOME": "/h"}
    env = kv.okruzhenie(base, _fayl(tmp_path))
    assert env[kv.PEREMENNAYA] == SOXTA
    assert kv.PEREMENNAYA not in base          # исходное окружение не тронуто


def test_without_file_env_stays_exactly_as_before(tmp_path):
    base = {"PATH": "/usr/bin", "X": "1"}
    assert kv.okruzhenie(base, str(tmp_path / "net")) == base
    bad = _fayl(tmp_path, 0o644)
    assert kv.okruzhenie(base, bad) == base


# ═══════════════════════ claude через функцию оболочки ═══════════════════════

@pytest.fixture
def koren(tmp_path):
    """Мини-копия проекта: обёртка и поддельный claude в PATH.

    Поддельный claude записывает свой argv и то, дошёл ли до него токен
    (сравнивает сам, значение в отчёт не пишет)."""
    r = tmp_path / "root"
    (r / "scripts").mkdir(parents=True)
    for f in ("claude_vhod.sh", "claude_vhod.py"):
        shutil.copy(os.path.join(ROOT, "scripts", f), r / "scripts" / f)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    otchet = tmp_path / "otchet.txt"
    fake = bin_ / "claude"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        "{ printf 'ARGV:%s\\n' \"$*\"\n"
        "  if [ \"${CLAUDE_CODE_OAUTH_TOKEN:-}\" = '" + SOXTA + "' ]; then echo TOKEN:da;"
        " elif [ -n \"${CLAUDE_CODE_OAUTH_TOKEN:-}\" ]; then echo TOKEN:chuzhoy;"
        " else echo TOKEN:net; fi; } >> '" + str(otchet) + "'\n"
        "echo '[]'\n")
    fake.chmod(0o755)
    env = {"PATH": "{}:{}".format(bin_, os.environ["PATH"]), "HOME": str(tmp_path)}
    return {"root": r, "otchet": otchet, "env": env}


def _zvat(k, *args):
    cmd = ". '{}/scripts/claude_vhod.sh'; claude {}".format(k["root"], " ".join(args))
    return subprocess.run(["bash", "-c", cmd], env=k["env"], capture_output=True,
                          text=True, timeout=30)


def _polozhit(k, mode=0o600):
    s = k["root"] / ".secrets"
    s.mkdir(mode=0o700, exist_ok=True)
    p = s / "claude-oauth-token"
    p.write_text(SOXTA + "\n")
    os.chmod(p, mode)


def test_shell_wrapper_passes_token_by_env_not_argv(koren):
    _polozhit(koren)
    out = _zvat(koren, "agents", "--json")
    assert out.returncode == 0 and out.stdout.strip() == "[]"
    otchet = koren["otchet"].read_text()
    assert "TOKEN:da" in otchet
    assert "ARGV:agents --json" in otchet
    assert SOXTA not in otchet                  # ни в argv
    assert SOXTA not in out.stdout + out.stderr  # ни в выводе


def test_shell_wrapper_without_file_is_plain_claude(koren):
    out = _zvat(koren, "--bg", "-n", "taminot-x", "salom")
    assert out.returncode == 0
    otchet = koren["otchet"].read_text()
    assert "TOKEN:net" in otchet and "ARGV:--bg -n taminot-x salom" in otchet


def test_shell_wrapper_ignores_open_file(koren):
    _polozhit(koren, 0o644)
    _zvat(koren, "agents", "--json")
    assert "TOKEN:net" in koren["otchet"].read_text()


def test_wrapper_keeps_exit_code(koren, tmp_path):
    _polozhit(koren)
    fake = tmp_path / "bin" / "claude"
    fake.write_text("#!/usr/bin/env bash\nexit 7\n")
    assert _zvat(koren, "stop", "abc").returncode == 7


@pytest.mark.parametrize("skript", ["start_agents.sh", "scripts/otdel_watch.sh",
                                    "scripts/navbatchi_watch.sh"])
def test_every_launcher_sources_wrapper_before_first_claude(skript):
    """Фоновые сессии берут окружение демона, а демон — того, кто его
    поднял первым: значит, обёртка нужна до первого же вызова claude."""
    txt = open(os.path.join(ROOT, skript), encoding="utf-8").read()
    kod = [l for l in txt.splitlines() if not l.lstrip().startswith("#")]
    body = "\n".join(kod)
    i = body.find(". scripts/claude_vhod.sh")
    assert i != -1, skript
    pervyy = min(j for j in (body.find("claude agents"), body.find("claude --bg"),
                             body.find("claude stop")) if j != -1)
    assert i < pervyy


# ═══════════════════════ «Спросить AI» (claude -p) ═══════════════════════

class _Proc:
    def __init__(self):
        self.stdout = iter(['{"type":"result","result":"ok","session_id":"s1"}\n'])
        self.stderr = None
        self.returncode = 0
        self.pid = 1

    def wait(self):
        return 0

    def kill(self):
        pass


def test_sprosit_gets_token_in_env_only(tmp_path, monkeypatch):
    from src.taminot.web import sprosit
    monkeypatch.setattr(kv, "TOKEN_FAYL", _fayl(tmp_path))
    monkeypatch.setitem(sys.modules, "claude_vhod", kv)
    monkeypatch.setattr(sprosit, "CWD", str(tmp_path / "sprosi"))
    monkeypatch.delenv(kv.PEREMENNAYA, raising=False)
    seen = {}

    def fake_popen(argv, **kw):
        seen["argv"], seen["env"] = argv, kw["env"]
        return _Proc()

    monkeypatch.setattr(sprosit.subprocess, "Popen", fake_popen)
    st = sprosit._zapusk({"steps": [], "korpus": [], "lang": "ru"}, "savol", None)
    assert st["answer"] == "ok"
    assert seen["env"][kv.PEREMENNAYA] == SOXTA
    assert all(SOXTA not in a for a in seen["argv"])
    assert kv.PEREMENNAYA not in os.environ     # процесс дашборда не тронут


def test_sprosit_without_file_env_unchanged(tmp_path, monkeypatch):
    from src.taminot.web import sprosit
    monkeypatch.setattr(kv, "TOKEN_FAYL", str(tmp_path / "net"))
    monkeypatch.setitem(sys.modules, "claude_vhod", kv)
    monkeypatch.delenv(kv.PEREMENNAYA, raising=False)
    base = {"PATH": "/usr/bin"}
    assert sprosit.s_tokenom(dict(base)) == base


# ═══════════════════════ проба входа ═══════════════════════

# Ответ claude 2.1.332 на неверный токен (27.11, поддельный токен), сокращён.
OTKAZ_401 = json.dumps({"type": "result", "subtype": "success", "is_error": True,
                        "api_error_status": 401, "api_error_type": "authentication_error",
                        "result": "Failed to authenticate. API Error: 401 Invalid bearer token"})
USPEH = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok"})


def test_probe_reads_401_as_dead_login():
    assert kv.razobrat_sinov(1, OTKAZ_401, "") == "vhod"


def test_probe_reads_expired_login_text_as_dead_login():
    assert kv.razobrat_sinov(1, "", "Login expired · Please run /login") == "vhod"


def test_probe_success():
    assert kv.razobrat_sinov(0, USPEH + "\n", "") == "ok"


def test_probe_other_errors_are_unclear():
    assert kv.razobrat_sinov(1, "", "error: unknown option '--foo'") == "noaniq"
    over = json.dumps({"type": "result", "is_error": True, "api_error_status": 529,
                       "result": "Overloaded"})
    assert kv.razobrat_sinov(1, over, "") == "noaniq"


def test_probe_is_isolated_and_token_not_in_argv(tmp_path, monkeypatch):
    monkeypatch.setattr(kv, "TOKEN_FAYL", _fayl(tmp_path))
    seen = {}

    class R:
        returncode, stdout, stderr = 0, USPEH, ""

    def fake_run(argv, **kw):
        seen["argv"], seen["env"], seen["cwd"] = argv, kw["env"], kw["cwd"]
        return R()

    monkeypatch.setattr(kv.subprocess, "run", fake_run)
    assert kv.sinov() == "ok"
    assert seen["env"][kv.PEREMENNAYA] == SOXTA
    assert all(SOXTA not in a for a in seen["argv"])
    assert "--strict-mcp-config" in seen["argv"]
    i = seen["argv"].index("--setting-sources")
    assert seen["argv"][i + 1] == "local"
    assert not seen["cwd"].startswith(ROOT)     # не в папке агентов


def test_probe_timeout_is_unclear(monkeypatch):
    def fake_run(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    monkeypatch.setattr(kv.subprocess, "run", fake_run)
    assert kv.sinov() == "noaniq"


# ═══════════════════════ сторожам: пауза ═══════════════════════

def _otkaz(ts):
    return {"type": "assistant", "timestamp": ts, "isApiErrorMessage": True,
            "error": "authentication_failed",
            "message": {"model": "<synthetic>",
                        "content": [{"type": "text", "text": "Login expired · Please run /login"}]}}


def _otvet(ts):
    return {"type": "assistant", "timestamp": ts,
            "message": {"model": "claude", "content": [{"type": "text", "text": "Salom"}]}}


def _ts(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _zhurnal(home, agent, zapisi, imya="s.jsonl"):
    papka = os.path.join(home, ".claude", "projects",
                         limit._slug(limit.ROOT) + "-agents-" + agent)
    os.makedirs(papka, exist_ok=True)
    with open(os.path.join(papka, imya), "a") as f:
        for z in zapisi:
            f.write(json.dumps(z) + "\n")


class FakeTg:
    def __init__(self, padat=False):
        self.sent, self.padat = [], padat

    def shared_token(self):
        return "soxta-bot"

    def send(self, chat_id, text, **kw):
        if self.padat:
            raise RuntimeError("tarmoq yo'q")
        self.sent.append((chat_id, text))
        return {"message_id": 1}


class Proba:
    def __init__(self, *otvety):
        self.otvety, self.n = list(otvety), 0

    def __call__(self):
        self.n += 1
        return self.otvety.pop(0) if len(self.otvety) > 1 else self.otvety[0]


@pytest.fixture
def muhit(tmp_path, monkeypatch):
    home = str(tmp_path / "home")
    st = str(tmp_path / "state")
    os.makedirs(st)
    monkeypatch.setattr(limit, "STATE", st)
    monkeypatch.setattr(kv, "TOKEN_FAYL", str(tmp_path / "net-tokena"))
    return home


def _t(home, now, tg, proba):
    return kv.tekshir("citypharm", tg=tg, now=now, home=home, cfg=CFG, proba=proba)


def test_dead_login_pauses_and_tells_group_once(muhit, capsys):
    _zhurnal(muhit, "qorovul", [_otvet(_ts(NOW - 900)), _otkaz(_ts(NOW - 60))])
    tg, proba = FakeTg(), Proba("vhod")
    assert _t(muhit, NOW, tg, proba) == kv.KOD_VHOD
    assert len(tg.sent) == 1 and tg.sent[0][0] == CHAT
    txt = tg.sent[0][1]
    assert "Вход Claude" in txt and "истёк" in txt and "Claude кириши" in txt
    # Следующие круги — тишина и без пробы: пробовали только что.
    for i in range(1, 9):
        assert _t(muhit, NOW + 60 * i, tg, proba) == kv.KOD_VHOD
    assert len(tg.sent) == 1 and proba.n == 1
    out = capsys.readouterr().out
    assert out.count("агентов не поднимаю") == 1


def test_probe_again_after_ten_minutes_still_one_message(muhit):
    _zhurnal(muhit, "qorovul", [_otkaz(_ts(NOW - 60))])
    tg, proba = FakeTg(), Proba("vhod")
    _t(muhit, NOW, tg, proba)
    assert _t(muhit, NOW + kv.SINOV_RAZ_V + 1, tg, proba) == kv.KOD_VHOD
    assert proba.n == 2 and len(tg.sent) == 1


def test_new_token_file_triggers_probe_at_once_and_resumes(muhit, tmp_path, monkeypatch, capsys):
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    tg, proba = FakeTg(), Proba("vhod", "ok")
    _t(muhit, NOW, tg, proba)
    monkeypatch.setattr(kv, "TOKEN_FAYL", _fayl(tmp_path))     # техник положил токен
    assert _t(muhit, NOW + 60, tg, proba) == 0
    assert proba.n == 2
    assert "вход восстановлен" in capsys.readouterr().out
    # Агенты поднимаются; старый отказ в журнале больше не считается.
    assert _t(muhit, NOW + 120, tg, Proba("vhod")) == 0
    assert len(tg.sent) == 1


def test_agent_answer_after_failure_resumes_without_probe(muhit, capsys):
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    tg = FakeTg()
    _t(muhit, NOW, tg, Proba("vhod"))
    _zhurnal(muhit, "tahlilchi", [_otvet(_ts(NOW + 30))])
    proba = Proba("vhod")
    assert _t(muhit, NOW + 60, tg, proba) == 0
    assert proba.n == 0
    assert "вход восстановлен" in capsys.readouterr().out


def test_notice_resets_after_recovery(muhit):
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    tg = FakeTg()
    _t(muhit, NOW, tg, Proba("vhod"))
    _zhurnal(muhit, "boshliq", [_otvet(_ts(NOW + 30))])
    assert _t(muhit, NOW + 60, tg, Proba("vhod")) == 0
    # Через сутки вход умер снова — новое объявление.
    later = NOW + 86400
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(later - 60))])
    assert _t(muhit, later, tg, Proba("vhod")) == kv.KOD_VHOD
    assert len(tg.sent) == 2


def test_working_probe_at_first_failure_does_not_pause(muhit):
    """Токен уже положили, а в журнале ещё старый отказ: сторож поднимает
    агентов как обычно и группе ничего не пишет."""
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    tg = FakeTg()
    assert _t(muhit, NOW, tg, Proba("ok")) == 0
    assert tg.sent == []


def test_probe_ok_but_agents_fail_again_pauses(muhit, capsys):
    """Проба проходит мимо демона, а сессии — через демон со старым
    окружением: подъём по кругу не помог бы."""
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    tg = FakeTg()
    assert _t(muhit, NOW, tg, Proba("ok")) == 0          # подняли
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW + 90))])   # и снова отказ
    proba = Proba("ok")
    assert _t(muhit, NOW + 120, tg, proba) == kv.KOD_VHOD
    assert "демона" in capsys.readouterr().out
    assert len(tg.sent) == 1
    # Дальше по времени не пробуем — ждём человека.
    assert _t(muhit, NOW + 120 + 3 * kv.SINOV_RAZ_V, tg, proba) == kv.KOD_VHOD
    assert proba.n == 1


def test_failed_notice_is_retried_next_round(muhit):
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    proba = Proba("vhod")
    assert _t(muhit, NOW, FakeTg(padat=True), proba) == kv.KOD_VHOD
    tg = FakeTg()
    assert _t(muhit, NOW + 60, tg, proba) == kv.KOD_VHOD
    assert len(tg.sent) == 1 and proba.n == 1


def test_normal_answers_and_rate_limit_are_not_login_failures(muhit):
    _zhurnal(muhit, "boshliq", [_otvet(_ts(NOW - 60))])
    tg, proba = FakeTg(), Proba("vhod")
    assert _t(muhit, NOW, tg, proba) == 0
    _zhurnal(muhit, "boshliq", [{"type": "assistant", "timestamp": _ts(NOW - 30),
                                 "error": "rate_limit", "apiError": "usage_limit_reached"}])
    assert _t(muhit, NOW, tg, proba) == 0
    assert proba.n == 0 and tg.sent == []


def test_token_never_printed_by_check_or_status(muhit, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kv, "TOKEN_FAYL", _fayl(tmp_path))
    _zhurnal(muhit, "boshliq", [_otkaz(_ts(NOW - 60))])
    _t(muhit, NOW, FakeTg(), Proba("vhod"))

    class R:
        returncode = 0
        stdout = json.dumps({"loggedIn": True, "authMethod": "oauth_token",
                             "loginExpiresAt": None})
        stderr = ""
    monkeypatch.setattr(kv.subprocess, "run", lambda *a, **k: R())
    kv.holat()
    out = capsys.readouterr()
    assert SOXTA not in out.out + out.err
    assert "oauth_token" in out.out
    for f in os.listdir(limit.STATE):
        assert SOXTA not in open(os.path.join(limit.STATE, f)).read()


# ═══════════════════════ сторожа целиком (--once) ═══════════════════════

@pytest.fixture
def storozh(tmp_path):
    """Копия сторожей с заглушками: limit.py (лимита нет), claude_vhod.py
    (код из файла kod), start_agents.sh (пишет, кого поднимали), claude
    (`agents --json` — никого нет)."""
    r = tmp_path / "root"
    (r / "scripts").mkdir(parents=True)
    for f in ("otdel_watch.sh", "navbatchi_watch.sh", "claude_vhod.sh"):
        shutil.copy(os.path.join(ROOT, "scripts", f), r / "scripts" / f)
    (r / "scripts" / "limit.py").write_text("import sys; sys.exit(0)\n")
    (r / "kod").write_text("11")
    (r / "scripts" / "claude_vhod.py").write_text(
        "import sys; sys.exit(int(open('{}').read()))\n".format(r / "kod"))
    pkg = r / "src" / "taminot" / "agents"
    pkg.mkdir(parents=True)
    (r / "src" / "__init__.py").write_text("")
    (r / "src" / "taminot" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text(
        "class A:\n    def __init__(s, k): s.key = k\nROSTER = [A('qorovul'), A('tahlilchi')]\n")
    sa = r / "start_agents.sh"
    sa.write_text("#!/usr/bin/env bash\necho \"$@\" >> '{}'\n".format(r / "podnyal"))
    sa.chmod(0o755)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    c = bin_ / "claude"
    c.write_text("#!/usr/bin/env bash\necho '[]'\n")
    c.chmod(0o755)
    env = {"PATH": "{}:{}".format(bin_, os.environ["PATH"]), "HOME": str(tmp_path),
           "OTDEL_WATCH_GAP": "1", "NAVBATCHI_WATCH_GAP": "1"}
    return {"root": r, "env": env}


def _krug(s, skript):
    return subprocess.run(["bash", str(s["root"] / "scripts" / skript), "--once"],
                          env=s["env"], capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("skript", ["otdel_watch.sh", "navbatchi_watch.sh"])
def test_watcher_does_not_restart_on_dead_login(storozh, skript):
    out = _krug(storozh, skript)
    assert out.returncode == 0
    assert not (storozh["root"] / "podnyal").exists()
    assert "вход Claude истёк" in out.stdout


@pytest.mark.parametrize("skript", ["otdel_watch.sh", "navbatchi_watch.sh"])
def test_watcher_restarts_as_usual_when_login_alive(storozh, skript):
    (storozh["root"] / "kod").write_text("0")
    out = _krug(storozh, skript)
    assert out.returncode == 0
    assert (storozh["root"] / "podnyal").exists(), out.stdout + out.stderr


# ═══════════════════════ агенту токен не прочитать ═══════════════════════

def test_agent_settings_deny_token_paths():
    sys.path.insert(0, ROOT)
    import make_settings
    cfg = make_settings.obshie()
    deny = cfg["permissions"]["deny"]
    koren = make_settings.ROOT
    # Абсолютный путь — с двумя слешами, иначе запрет не действует.
    assert "Read(//{}/.secrets/**)".format(koren.lstrip("/")) in deny
    assert "Read(//proc/**)" in deny
    for pravilo in ("Bash(*.secrets*)", "Bash(*oauth-token*)", "Bash(*/proc/*)",
                    "Bash(*environ*)", "Bash(env:*)", "Bash(printenv:*)",
                    "Bash(grep*-r*)", "Bash(grep*-R*)"):
        assert pravilo in deny, pravilo
    assert not any("oauth" in a.lower() or ".secrets" in a
                   for a in cfg["permissions"]["allow"])


def test_token_file_is_gitignored():
    txt = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read()
    assert ".secrets/" in txt.splitlines()
