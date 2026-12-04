"""Аватарки агентов для их телеграм-ботов.

Рисуем через Chrome headless, а не библиотекой: цветные эмодзи в PIL на
маке не рендерятся (Apple Color Emoji — bitmap-шрифт, Pillow его не
берёт), а Chrome в проекте уже есть — им печатается PDF заявки.

Telegram обрезает аватар в круг, поэтому ничего важного по углам.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.taminot.agents import BOSHLIQ, ROSTER  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Цвет — часть узнаваемости: в группе девять подписей, и глаз цепляется
# за кружок раньше, чем читает имя. Оттенки разведены по кругу.
COLORS = {
    "qorovul":    ("#1e3a5f", "#2d5a8c"),   # сталь — охрана
    "taminotchi": ("#14532d", "#22863a"),   # зелёный — закупка
    "tahlilchi":  ("#4c1d95", "#7c3aed"),   # фиолет — аналитика
    "skladchi":   ("#0e4f5c", "#0891b2"),   # лёд — склад
    "hujjatchi":  ("#78350f", "#b45309"),   # бумага — документы
    "narxchi":    ("#713f12", "#ca8a04"),   # золото — деньги
    "kuzatuvchi": ("#7c2d12", "#ea580c"),   # оранж — дорога
    "baholovchi": ("#831843", "#be185d"),   # магента — оценка
    "boshliq":    ("#1c1917", "#44403c"),   # графит — начальник
}

HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
  html,body{{margin:0;padding:0;width:512px;height:512px;overflow:hidden}}
  .a{{width:512px;height:512px;display:flex;flex-direction:column;
      align-items:center;justify-content:center;
      background:radial-gradient(circle at 32% 28%, {light}, {dark} 72%);
      font-family:-apple-system,"Helvetica Neue",sans-serif;color:#fff}}
  .e{{font-size:210px;line-height:1;filter:drop-shadow(0 6px 14px rgba(0,0,0,.35))}}
  .n{{margin-top:14px;font-size:44px;font-weight:700;letter-spacing:-.5px;
      text-shadow:0 2px 8px rgba(0,0,0,.4)}}
</style></head><body><div class="a">
  <div class="e">{emoji}</div><div class="n">{short}</div>
</div></body></html>"""

# Подпись под эмодзи — короткая: на кружке 40 пикселей читается только
# одно слово, полное «Yetkazib berish kuzatuvchisi» превратится в кашу.
SHORT = {
    "qorovul": "Qorovul", "taminotchi": "Ta'minot", "tahlilchi": "Tahlil",
    "skladchi": "Ombor", "hujjatchi": "Hujjat", "narxchi": "Narx",
    "kuzatuvchi": "Yetkazib", "baholovchi": "Baho", "boshliq": "Boshliq",
}


def build(out_dir: str) -> list:
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, "_tmp")
    os.makedirs(tmp, exist_ok=True)
    made = []
    agents = list(ROSTER)
    if BOSHLIQ not in agents:
        agents.append(BOSHLIQ)
    for a in agents:
        dark, light = COLORS[a.key]
        html = HTML.format(dark=dark, light=light, emoji=a.emoji,
                           short=SHORT[a.key])
        src = os.path.join(tmp, a.key + ".html")
        with open(src, "w", encoding="utf-8") as f:
            f.write(html)
        png = os.path.join(out_dir, a.key + ".png")
        subprocess.run([CHROME, "--headless", "--disable-gpu",
                        "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--screenshot=" + png, "--window-size=512,512",
                        "file://" + src],
                       check=True, capture_output=True, timeout=90)
        made.append(png)
    return made


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "assets", "avatars")
    for p in build(out):
        print("нарисован", os.path.basename(p), os.path.getsize(p), "байт")
