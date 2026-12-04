"""Вопрос агенту с дашборда: только читающие команды, сверка чисел, разбор потока."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))

from taminot.web import sprosit as S  # noqa: E402


def test_only_read_commands_allowed():
    rules = S.razresheno()
    assert all(r.startswith("Bash(" + S.ASK + " ") for r in rules)
    joined = " ".join(rules)
    for bad in ("sync", "document", "pochta", "test", "voice", "zakaz step", "zakaz eta", "zakaz match", "inbox"):
        assert (S.ASK + " " + bad) not in joined, bad
    assert "Bash({} sql:*)".format(S.ASK) in rules


def test_command_is_isolated():
    argv = S.komanda("вопрос", "ru")
    for flag in ("--strict-mcp-config", "--setting-sources", "--permission-mode"):
        assert flag in argv
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert argv[argv.index("--tools") + 1] == "Bash"
    assert argv[-2:] == ["--", "вопрос"]
    assert "--resume" in S.komanda("q", "ru", session="abc")


def test_numbers_from_screen_pass_invented_fail():
    screen = ["Мёртвый сток 626,9 млн, позиций 2011, Инструменты 154,9 млн"]
    assert S.chuzhie("Больше всего в инструментах — 154,9 млн из 626,9 млн.", screen) == []
    bad = S.chuzhie("Это примерно 25% всего мёртвого груза.", screen)
    assert [S.pokazat(x) for x in bad] == ["25"]


def test_tool_output_counts_as_known():
    st = {"steps": [], "korpus": [], "session": None, "answer": "", "is_error": False}
    lines = [
        {"type": "system", "subtype": "init", "session_id": "s1"},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                        "input": {"command": S.ASK + " dead"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "лежит 400 шт на 15 776 000"}]}},
        {"type": "result", "session_id": "s1", "result": "Лежит 400 шт на 15,8 млн.", "is_error": False},
    ]
    for d in lines:
        S.razobrat(json.dumps(d, ensure_ascii=False), st)
    S.razobrat("не json", st)
    assert st["session"] == "s1" and st["steps"] == ["ask.sh dead"]
    assert S.chuzhie(st["answer"], st["korpus"]) == []


def test_template_names_strangers_and_hides_answer():
    from decimal import Decimal
    t = S.shablon([Decimal("25"), Decimal("1.5")], "ru")
    assert "25" in t and "1,5" in t and "не показан" in t
    assert "koʻrsatilmadi" in S.shablon([Decimal("3")], "uz")


def test_prompt_marks_screen_data():
    p = S.zapros("Почему?", {"tip": "tovar", "title": "Клей 25 кг", "text": "15,8 млн", "razdel": "Отчёты"}, "ru")
    assert "товар — «Клей 25 кг»" in p and "<<<\n15,8 млн\n>>>" in p and p.endswith("Вопрос: Почему?")
    assert "по-узбекски" in S.sistema("uz")
