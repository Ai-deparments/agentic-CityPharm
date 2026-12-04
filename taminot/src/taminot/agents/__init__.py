"""Команда агентов снабжения: кто есть кто и кто за что отвечает.

Importers: src/taminot/agents/majlis.py, src/taminot/web/state.py,
           scripts/majlis.py, scripts/inbox.py, scripts/say.py,
           scripts/make_personas.py, scripts/make_settings.py,
           tests/test_agents_and_document.py

Как устроено с 20.10.2026. Группа пишет одному — главному агенту
(BOSHLIQ). Он сам слушает Telegram, сам отвечает, сам решает, что и у
кого заказывать, сам оформляет заявку и ведёт мажлис. Остальные четверо
— узкие специалисты: говорят, только когда их позвал главный или когда
человек обратился к ним по имени.

Почему пять, а не десять. Раньше вопрос шёл через дежурного к
коллеге — лишний перескок в минуту и лишняя сессия, которая может
умереть. Документоведа и снабженца поглотил главный, оценщика
поставщиков — контролёр цен: это одна и та же работа «у кого брать».
Про остатки в группе спрашивают главного: отдельного кладовщика нет.

Кому нечем считать, тот не молчит и не делает вид: говорит вслух, чего
не хватает (поле blocked). Закон 9 CLAUDE.md — нет расчёта, скажи
«не посчитано». С 22.10 таких нет: диспетчер поставок считает по
своим заказам.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from ..core.order import terms
from ..jobs import analyze


@dataclass(frozen=True)
class Agent:
    """Один сотрудник отдела снабжения."""
    key: str
    emoji: str
    name_uz: str           # как зовут в группе — заказчик читает на узбекском
    name_ru: str           # как объяснить ответственному и на дашборде
    role: str              # одна строка: на какой вопрос отвечает
    when: str              # когда просыпается, человеческими словами
    # Что умеет считать. None у тех, кому нечем.
    run: Optional[Callable] = None
    # Почему нечем. Пустая строка у работающих.
    blocked: str = ""
    # В мажлисе выступает каждый день или реже.
    daily: bool = True
    modules: List[str] = field(default_factory=list)
    # Короткие имена, которыми человек зовёт агента в группе. Нужны
    # потому, что настоящий username бота длинный (taminot_<ключ>_bot):
    # Telegram его подсказывает, но вслух такое не произносят. Сюда
    # кладём то, что человек напишет сам: роль по-русски, роль
    # по-узбекски. Проверять на пересечения обязательно — два агента на
    # одно слово означают молча не того адресата.
    #
    # Только имена, не темы. Когда здесь стояли «цены», «поставщики»,
    # «качество», «заказ», «склад», вопрос «Поставщики парацетамола — у
    # кого дешевле?» звал Контролёра, а «Maʼlumot bering: …» («дайте
    # справку») — Сторожа данных. Тему разбирает главный.
    aliases: List[str] = field(default_factory=list)
    # Сколько думать над ходом: `claude --effort`. Узким специалистам
    # хватает low — их работа это одна команда `ask.sh` и пересказ;
    # главному нужно medium, он решает, кому что и у кого заказать.
    # Каждая ступень вверх это секунды на каждом ходу, а человек в
    # группе ждёт у телефона.
    effort: str = "low"

    @property
    def works(self) -> bool:
        return self.run is not None and not self.blocked

    def signature(self) -> str:
        """Подпись под репликой в группе: «🧮 Ta'minotchi»."""
        return "{} {}".format(self.emoji, self.name_uz)


# ─────────────────────── те, кто умеет считать ───────────────────────

def _taminotchi(ctx: Dict):
    return analyze.morning_order(
        ctx["db"],
        *terms(ctx["cfg"]))


def _qorovul(ctx: Dict):
    return analyze.data_quality(ctx["db"])


def _tahlilchi(ctx: Dict):
    return analyze.abc_report(ctx["db"])


def _narxchi(ctx: Dict):
    """Подорожания и референтные цены — по приходам из учёта за год.

    Приходы лежат в purchases: их пишет выгрузка учёта (пока —
    демо-выгрузка ingest/demo.py, учёт City Pharm не подключён).
    """
    import os
    import subprocess
    import sys
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    out = subprocess.run([sys.executable, "scripts/postavshiki.py", "prices", os.path.abspath(ctx["db"])],
                         capture_output=True, text=True, timeout=120, cwd=root)
    return (out.stdout or out.stderr).strip()


def _kuzatuvchi(ctx: Dict):
    """Где заказы после «да» и кто опаздывает (jobs/zakazy.py).

    Зовёт мажлис: о черновиках — только тем, кому пора напомнить (24.11)."""
    from ..jobs import zakazy
    return zakazy.report(ctx["db"], ctx["cfg"], ctx.get("today"), drafts="reminder")


# ─────────────────────── реестр ───────────────────────

ROSTER: List[Agent] = [
    Agent(
        key="qorovul", emoji="🛡", name_uz="Maʼlumot qorovuli",
        name_ru="Сторож данных",
        role="Можно ли сегодня вообще доверять цифрам",
        when="каждый день 08:30",
        # ASCII-апостроф — так имя чаще набирают с телефона
        aliases=["qorovul", "сторож", "storozh", "ma'lumot qorovuli"],
        run=_qorovul, modules=["ingest/svezhest.py", "db/queries.py"],
    ),
    Agent(
        key="tahlilchi", emoji="📊", name_uz="Tahlilchi",
        name_ru="Аналитик",
        role="Кто приносит деньги, а кто их проедает",
        when="1-е число и по запросу",
        aliases=["tahlilchi", "тахлилчи", "аналитик", "analitik"],
        run=_tahlilchi, modules=["core/abc.py"],
    ),
    Agent(
        key="narxchi", emoji="💰", name_uz="Narx nazoratchisi",
        name_ru="Контролёр цен и поставщиков",
        role="Где переплатили и у какого поставщика брать",
        when="понедельник 08:15 и по запросу главного",
        aliases=["narxchi", "нархчи", "nazoratchi", "контролёр", "контролер",
                 # от Оценщика поставщиков, которого больше нет
                 "baholovchi", "бахоловчи", "оценщик", "ocenshik"],
        run=_narxchi, daily=False,
        modules=["core/overpay.py", "core/rating.py"],
    ),
    Agent(
        key="kuzatuvchi", emoji="🚚", name_uz="Yetkazib berish kuzatuvchisi",
        name_ru="Диспетчер поставок",
        role="Где мои заказы и кто опаздывает",
        when="каждый день 09:00",
        aliases=["kuzatuvchi", "кузатувчи", "диспетчер", "dispetcher"],
        # Заказы — свои (db/orders.py): дата «да» в группе и приход в
        # учёте дают срок поставки, которого учёт сам не даёт. Права
        # на утверждение (core/lifecycle.py, db/orders.py) в модули не
        # входят нарочно: правило «кто вправе сказать да» агент не правит.
        run=_kuzatuvchi, daily=False,
        modules=["core/leadtime.py", "core/supplier.py", "jobs/zakazy.py"],
    ),
]

BY_KEY: Dict[str, Agent] = {a.key: a for a in ROSTER}

# Главный агент. Ключ остался `boshliq`, потому что за ним закреплены
# бот в группе, кнопка «Тасдиқлаш» и имя сессии — переименование
# сломало бы всё это ради слова.
#
# Слушает группу сам: висит на `ask.sh inbox`. Разбудить живую сессию
# `claude --bg` снаружи нечем — ни resume, ни команды «напиши в неё», —
# поэтому слушатель обязан быть сессией, а раз так, пусть это будет
# тот, кто и отвечает. Отдельный дежурный-пересыльщик стоил человеку
# лишней минуты на каждом вопросе.
#
# Модули — это то, что он вправе править сам: расчёт заказа (бывший
# Снабженец), бланк заявки (бывший Документовед), входящие и мажлис.
BOSHLIQ = Agent(
    key="boshliq", emoji="👔", name_uz="Boshliq",
    name_ru="Главный агент снабжения",
    role="Отвечает группе, решает что и у кого заказать, оформляет "
         "заявку, ведёт мажлис",
    when="всегда на связи, мажлис каждый день",
    aliases=["boshliq", "бошлик", "начальник", "nachalnik", "boss", "босс",
             "главный", "glavniy",
             # от Снабженца
             "taminotchi", "снабженец", "snabzhenec",
             # от Документоведа
             "hujjatchi", "хужжатчи", "документовед", "dokumentoved",
             # от Кладовщика — про остатки в группе спрашивают главного
             "skladchi", "складчи", "кладовщик", "kladovshik"],
    run=_taminotchi, effort="medium",
    modules=["core/demand.py", "core/coverage.py", "core/order.py",
             "core/urgent.py", "render/document.py", "core/propis.py",
             "agents/majlis.py", "scripts/inbox.py"],
)


# Кого в отделе больше нет, хотя их боты ещё живут в реестре и в
# группе. Убрать бота из группы — действие наружу, его делает человек;
# до тех пор код должен знать эти ключи, а не падать на них.
RETIRED = ("taminotchi", "skladchi", "hujjatchi", "baholovchi", "navbatchi")


def working() -> List[Agent]:
    return [a for a in ROSTER if a.works]


def waiting() -> List[Agent]:
    """Кто готов, но ждёт данных."""
    return [a for a in ROSTER if a.blocked]
