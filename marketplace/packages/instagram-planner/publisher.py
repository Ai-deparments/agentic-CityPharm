"""Publishing at the time: every minute the due posts are claimed (each once), each is uploaded and published by the
package's worker, and the owner is told the link — or why it did not go out, with "Publish now" and "Move".
A post more than `late_minutes` late is missed, never published at a surprise hour; nothing goes out while the company
is frozen."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

TEXT = {
    "published": {"uz": "✅ {brand} · {kind} joylandi: {link}", "ru": "✅ {brand} · {kind} опубликовано: {link}",
                  "en": "✅ {brand} · {kind} published: {link}"},
    "failed": {"uz": "❌ {brand} · {kind} · {at} joylanmadi: {why}", "ru": "❌ {brand} · {kind} · {at} не опубликовано: {why}",
               "en": "❌ {brand} · {kind} · {at} was not published: {why}"},
    "missed": {"uz": "⚠️ {brand} · {kind} · {at} o'z vaqtida joylanmadi: {why}",
               "ru": "⚠️ {brand} · {kind} · {at} не вышло вовремя: {why}",
               "en": "⚠️ {brand} · {kind} · {at} did not go out on time: {why}"},
    "late": {"uz": "vaqtidan {minutes} daqiqadan ko'p o'tdi (server ishlamadi, kompaniya muzlatilgan yoki tasdiq kech keldi)",
             "ru": "прошло больше {minutes} минут (сервер не работал, компания заморожена или подтверждение пришло поздно)",
             "en": "more than {minutes} minutes passed (the server was down, the company frozen, or the approval came late)"},
    "stuck": {"uz": "yuklash yarmida to'xtadi (server qayta ishga tushdi)", "ru": "загрузка прервалась (сервер перезапустился)",
              "en": "the upload stopped halfway (the server restarted)"},
    "no_file": {"uz": "{code} videosi topilmadi: uni kontent botga qayta yuboring",
                "ru": "видео {code} не найдено: отправьте его контент-боту ещё раз",
                "en": "video {code} is not there: send it to the content bot again"},
    "now": {"uz": "Hozir joylash", "ru": "Опубликовать сейчас", "en": "Publish now"},
    "move": {"uz": "Ko'chirish", "ru": "Перенести", "en": "Move"},
}


class Publisher:
    def __init__(self, queue, inbox, upload: Callable[..., Dict[str, Any]],
                 publish_link: Optional[Callable[..., Dict[str, Any]]], tell: Callable[..., Any],
                 frozen: Callable[[], Any], late_minutes: int = 15, lang: str = "uz", tz: Any = None,
                 company_file: Optional[Callable[[str], Any]] = None):
        self.queue, self.inbox, self.upload, self.publish_link = queue, inbox, upload, publish_link
        self.company_file = company_file                   # "file:<name>": a video sent in a chat (the company's videos/)
        self.tell, self.frozen, self.late = tell, frozen, int(late_minutes)
        self.lang = lang if lang in ("uz", "ru", "en") else "en"
        self.tz = tz or ZoneInfo("Asia/Tashkent")             # the platform's default company clock

    def say(self, key: str, **kw: Any) -> str:
        return TEXT[key][self.lang].format(**kw)

    def _buttons(self, row: Dict[str, Any]) -> List[List[Dict[str, str]]]:
        return [[{"text": self.say("now"), "command": "planner_now", "arg": str(row["id"])},
                 {"text": self.say("move"), "command": "planner_move", "arg": str(row["id"])}]]

    def _where(self, row: Dict[str, Any]) -> Dict[str, Any]:
        at = row["publish_at"]
        return {"brand": row["brand"], "kind": row["kind"], "at": at.astimezone(self.tz).strftime("%d.%m %H:%M") if at else ""}

    def tick(self, now: datetime) -> List[Dict[str, Any]]:
        """The minute's work: missed and stuck posts told to the owner; the due ones claimed (none while frozen)."""
        for row in self.queue.expire(now, self.late, self.say("late", minutes=self.late)):
            self.tell(self.say("missed", why=row["error"], **self._where(row)), self._buttons(row))
        for row in self.queue.stuck(30, self.say("stuck")):
            self.tell(self.say("failed", why=row["error"], **self._where(row)), self._buttons(row))
        if self.frozen():
            return []
        return self.queue.claim(now, self.late)

    def publish(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Upload and publish one claimed post; its row and the owner say how it went."""
        if self.frozen():                                  # frozen since it was claimed: it waits (and may be missed)
            self.queue.mark(row["id"], "scheduled")
            return {"error": "frozen"}
        media = str(row["media"])
        path = self.inbox.find(media)
        if path is None and media.startswith("file:") and self.company_file is not None:
            path = self.company_file(media[5:])
        if path is not None:
            out = self.upload(row["brand"], row["kind"], path, row.get("caption") or "")
        elif media.startswith("https://") and self.publish_link is not None:
            out = self.publish_link(row["brand"], row["kind"], media, row.get("caption") or "")
        else:
            out = {"error": self.say("no_file", code=media)}
        if out.get("ok"):
            self.queue.mark(row["id"], "published", link=out.get("link") or "")
            self.tell(self.say("published", link=out.get("link") or "", **self._where(row)))
        else:
            why = str(out.get("error") or "?")[:400]
            self.queue.mark(row["id"], "failed", error=why)
            self.tell(self.say("failed", why=why, **self._where(row)), self._buttons(row))
        return out

    def again(self, post_id: Any, now: datetime) -> bool:
        return self.queue.again(post_id, now)

    def daily(self, now: datetime, keep_days: int) -> int:
        """Files of posts published a day ago, and files no post needs after `keep_days`, deleted; how many."""
        needed = self.queue.referenced_codes()
        gone = 0
        for code in self.queue.published_codes(now - timedelta(days=1)) - needed:
            if self.inbox.find(code) is not None:
                self.inbox.remove(code)
                gone += 1
        return gone + self.inbox.purge(now, keep_days, keep=needed)
