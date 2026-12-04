"""Тесты защиты агента: хуки проекта и дверь к ответственному.

Отвечают на один вопрос: можно ли, работая агентом, сломать что-то
в чужой боевой системе. Ответ должен быть «нет» независимо от того,
что написано в CLAUDE.md и прочитал ли это кто-нибудь.

Запуск:  pytest tests/test_agent_guards.py -v
"""
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent

HOOKS = ROOT / ".claude" / "hooks"


# ═══════════════════════ Хук guard.sh ═══════════════════════

def run_guard(command):
    """Вернуть причину блокировки или None, если команда разрешена."""
    payload = json.dumps({"tool_input": {"command": command}})
    out = subprocess.run(
        ["bash", str(HOOKS / "guard.sh")],
        input=payload, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    if not out:
        return None
    return json.loads(out).get("reason")


BLOCKED_COMMANDS = [
    "git push origin main",
    "git push --force",
    "gh pr create --fill",
    "gh pr merge 12",
    "railway up",
    "railway deploy",
    "vercel --prod",
    "curl https://crm.example.uz/rest/1/key/crm.deal.delete.json",
    "curl -X POST https://api.billz.uz/v2/supplier-order",
]


@pytest.mark.parametrize("cmd", BLOCKED_COMMANDS)
def test_guard_blocks(cmd):
    reason = run_guard(cmd)
    assert reason is not None, f"не заблокировано: {cmd}"
    assert "ЗАКОН" in reason or "Разрушительный" in reason


ALLOWED_COMMANDS = [
    "git status",
    "git diff",
    "git commit -m 'core: daily sales'",
    "git log --oneline",
    "pytest tests/ -v",
    "python3 -m py_compile src/taminot/core/demand.py",
    "curl https://crm.example.uz/rest/1/key/crm.deal.list.json",
    "curl -X POST https://api.billz.uz/v1/auth/login",
    "ls -la data/",
]


@pytest.mark.parametrize("cmd", ALLOWED_COMMANDS)
def test_guard_allows(cmd):
    assert run_guard(cmd) is None, f"ложно заблокировано: {cmd}"


# ═══════════════════════ Хук decision-tree.sh ═══════════════════════

def run_tree(prompt):
    payload = json.dumps({"prompt": prompt})
    out = subprocess.run(
        ["bash", str(HOOKS / "decision-tree.sh")],
        input=payload, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    if not out:
        return ""
    return json.loads(out)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("prompt,branch", [
    ("выгрузи продажи из учёта", "ДАННЫЕ УЧЁТА"),
    ("какие остатки по филиалам", "ДАННЫЕ УЧЁТА"),
    ("посчитай дневные продажи", "РАСЧЁТ"),
    ("какой объём заказа нужен", "РАСЧЁТ"),
    ("отправь письмо поставщику", "УХОДИТ НАРУЖУ"),
    ("задеплой на railway", "УХОДИТ НАРУЖУ"),
    ("расшифруй голосовое", "АУДИО"),
    ("сделай нормализатор имён", "ЗАДАЧА"),
])
def test_tree_picks_branch(prompt, branch):
    assert branch in run_tree(prompt), f"ветка не подобрана для: {prompt}"


def test_tree_silent_on_small_talk():
    """На бытовой фразе дерево молчит, не засоряет контекст."""
    assert run_tree("привет как дела") == ""


def test_masul_writes_journal_and_only_to_owners(tmp_path, monkeypatch):
    """Жалобы агентов не теряются: журнал пишется всегда, а личка уходит
    только хозяевам из конфига клиента (majlis.listen.owners)."""
    import json
    import sys
    sys.path.insert(0, "scripts")
    import masul as S
    monkeypatch.setattr(S, "ZHURNAL", str(tmp_path / "s.jsonl"))
    monkeypatch.setattr(S, "settings", lambda c: {"majlis": {"listen": {"owners": [100000001]}}})
    komu = []
    monkeypatch.setattr(S.tg, "send", lambda uid, text, **k: komu.append(uid) or {})
    r = S.skazat("narxchi", "qorovul молчит")
    assert komu == r["doshlo"] == [100000001]            # owners из конфига клиента
    rec = json.loads(open(tmp_path / "s.jsonl", encoding="utf-8").read())
    assert (rec["kto"], rec["text"]) == ("narxchi", "qorovul молчит")

    def net(uid, text, **k):
        raise S.tg.TelegramError("403 bot can't initiate conversation")
    monkeypatch.setattr(S.tg, "send", net)
    r = S.skazat("boshliq", "ещё раз")
    assert r["doshlo"] == [] and r["oshibki"]
    assert len(open(tmp_path / "s.jsonl", encoding="utf-8").read().splitlines()) == 2
