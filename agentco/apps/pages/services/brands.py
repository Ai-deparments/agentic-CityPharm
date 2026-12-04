"""Marketing → Connections → Brands (docs/marketing.md → Several brands): each brand's Instagram account, Facebook
page, ad account, tokens and competitors, added, changed and removed on the page instead of by hand in .env.

They stay where the connectors read them: `META_BRANDS` (JSON on one line) in the company's .env (mode 600; on a
two-server install `write_env` also saves it into the company's database), and each brand's token under the .env key
its `ig_token` / `ads_token` names. The page gets the ids (not secrets: Meta shows them to anyone who manages the
account) and whether each token is saved, never a token. A brand's token is one of three:

    main    the company's own META_SYSTEM_USER_TOKEN (the field left out of META_BRANDS)
    own     its own token, pasted on the page and kept as IG_TOKEN_<KEY> / META_ADS_TOKEN_<KEY>
    <VAR>   a token another brand already uses (one Business token for several ad accounts)

Only those names may be chosen, so a page can never point a brand at another secret of the company (its database
address, a bot's token) and send it to Meta. A brand's own token no brand uses any more is taken out of .env.
Two of the seller's settings are a brand's too: `seller_ai: false` keeps the AI seller from answering its customers
(their lines wait for staff; left out = it answers), and `amo_sources` are the amoCRM sources its chats come through
(a link to one of its leads is read once, GET only, for its source), so an amoCRM chat is known as this brand's.
Fields of an entry the page does not know are kept as they are. A brand's name is its history on the Marketing pages
(`marketing_days.brand`): the page says so before a name is changed.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from agentco.envfile import read_env, write_env
from agentco.setup_text import text

from .data import DataError, clean_value

MAIN = "META_SYSTEM_USER_TOKEN"
TOKEN_FIELDS = {"ig_token": "IG_TOKEN_", "ads_token": "META_ADS_TOKEN_"}
CHOOSABLE = re.compile(r"(META_SYSTEM_USER_TOKEN|IG_TOKEN_[A-Z0-9_]{1,40}|META_ADS_TOKEN(_[A-Z0-9_]{1,40})?)")
OWN = re.compile(r"(IG_TOKEN_|META_ADS_TOKEN_)[A-Z0-9_]{1,40}")       # a brand's own: taken out when nobody uses it
COMPANY_TOKENS = ("META_ADS_TOKEN",)        # saved on Data → Connections → Meta ads: any brand may choose them
KINDS = {"ig_token": re.compile(r"IG_TOKEN_[A-Z0-9_]{1,40}"),             # what each field may take besides main and
         "ads_token": re.compile(r"META_ADS_TOKEN(_[A-Z0-9_]{1,40})?")}  # its own: an Instagram token, an ads token
ID = re.compile(r"\d{5,25}")
AD_ACCOUNT = re.compile(r"(act_)?\d{5,25}")
USERNAME = re.compile(r"[A-Za-z0-9._]{1,30}")
KEY = re.compile(r"[a-z0-9_]{1,30}")
IDS = ("ig_user_id", "page_id", "ad_account_id", "business_id")
MAX_BRANDS = 30
MAX_COMPETITORS = 10
MAX_AMO_SOURCES = 10
AMO_LEAD = re.compile(r"/leads/detail/(\d{1,15})")
_LOCK = threading.Lock()                # one change at a time in this process (the page's server)


class Brands:
    def __init__(self, company_dir: Path, restart: Callable[[Path], Any]):
        self.company_dir = Path(company_dir)
        self.restart = restart

    # ---------------------------------------------------------------- reading
    def _env(self) -> Dict[str, str]:
        return read_env(self.company_dir / ".env")

    @staticmethod
    def _parse(env: Mapping[str, str]) -> Tuple[Dict[str, Dict[str, Any]], bool]:
        """META_BRANDS as {key: entry} in its order, and whether it could be read (False: not JSON, or not an object
        of objects — the connectors then see no brands, and the page refuses to write over it)."""
        raw = str(env.get("META_BRANDS") or "").strip()
        if not raw:
            return {}, True
        try:
            data = json.loads(raw)
        except ValueError:
            return {}, False
        if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
            return {}, False
        return {str(k).strip().lower(): dict(v) for k, v in data.items()}, True

    @staticmethod
    def _users(brands: Mapping[str, Mapping[str, Any]]) -> Dict[str, List[str]]:
        """Each token's .env name → the brands that use it (main included: a field left out means it)."""
        out: Dict[str, List[str]] = {}
        for key, b in brands.items():
            name = str(b.get("name") or key)
            for field in TOKEN_FIELDS:
                var = str(b.get(field) or "").strip() or MAIN
                if name not in out.setdefault(var, []):
                    out[var].append(name)
        return out

    def page(self) -> Dict[str, Any]:
        """The brands as the page shows them: their ids and competitors, and for each token its .env name, whether it is
        saved and whose it is — never its value."""
        env = self._env()
        brands, readable = self._parse(env)
        users = self._users(brands)

        def token(key: str, b: Mapping[str, Any], field: str) -> Dict[str, Any]:
            var = str(b.get(field) or "").strip() or MAIN
            name = str(b.get("name") or key)
            kind = "main" if var == MAIN else "own" if users.get(var) == [name] else "shared"
            return {"var": var, "set": bool(env.get(var)), "kind": kind}

        rows = []
        for key, b in brands.items():
            rows.append({"key": key, "name": str(b.get("name") or key), "instagram": str(b.get("instagram") or "").lstrip("@"),
                         **{f: str(b.get(f) or "") for f in IDS}, "competitors": _listed(b.get("competitors")),
                         "seller_ai": b.get("seller_ai") is not False, "amo_sources": _listed(b.get("amo_sources")),
                         "ig_token": token(key, b, "ig_token"), "ads_token": token(key, b, "ads_token")})
        tokens = [{"var": var, "set": bool(env.get(var)), "main": var == MAIN, "brands": names}
                  for var, names in users.items() if var != MAIN and CHOOSABLE.fullmatch(var)]
        tokens += [{"var": var, "set": True, "main": False, "brands": []}             # saved, no brand uses it yet
                   for var in COMPANY_TOKENS if env.get(var) and var not in users]
        return {"brands": rows, "readable": readable, "tokens": tokens,
                "main": {"var": MAIN, "set": bool(env.get(MAIN))},
                "single": {"ig_user_id": str(env.get("META_IG_USER_ID") or ""), "page_id": str(env.get("META_PAGE_ID") or ""),
                           "ad_account_id": str(env.get("META_AD_ACCOUNT_ID") or "")}}

    # ---------------------------------------------------------------- changing
    def save(self, body: Mapping[str, Any], lang: str) -> Dict[str, Any]:
        """Add a brand (`was` empty) or change the one `was` names; its own token pasted is saved under its own name.
        Returns what the audit needs: the brand's key and name, the fields changed and the token names written."""
        with _LOCK:
            key, name, before, entry, writes = self._build(body, lang)
            write_env(self.company_dir / ".env", writes)
        changed = sorted(k for k in set(before) | set(entry) if before.get(k) != entry.get(k))
        restarted = bool(self.restart(self.company_dir))
        return {"ok": True, "key": key, "name": name, "added": not before, "changed": changed,
                "tokens": sorted(k for k, v in writes.items() if k != "META_BRANDS" and v), "restarted": restarted}

    def check(self, body: Mapping[str, Any], lang: str, read: Callable[..., Dict[str, Any]]) -> Dict[str, Any]:
        """One brand checked with Meta, only reading: its ids and tokens (social:account_check), what it lacks to run
        ads (ads:readiness) and to post (social:publish_readiness). `brand` names a saved one; otherwise the fields are
        the brand as typed in its dialog, checked as if saved (`read`'s standard input, nothing written)."""
        saved = str(body.get("brand") or "").strip().lower()
        if saved and not any(body.get(f) for f in ("name", "instagram", *IDS, *TOKEN_FIELDS)):
            brands, readable = self._parse(self._env())
            if not readable:
                raise DataError(text("brands.unreadable", lang), 409, "brands.unreadable")
            if saved not in brands:
                raise DataError(text("brands.no_brand", lang, brand=saved), 404, "brands.no_brand")
            key, tried = saved, None
        else:
            key, _, _, _, writes = self._build(body, lang)
            tried = {k: v for k, v in writes.items() if v}
        ask = {"brand": key}
        return {"brand": key, "accounts": read("social:account_check", ask, tried), "ads": read("ads:readiness", ask, tried),
                "posts": read("social:publish_readiness", ask, tried), "direct": read("social:direct_readiness", ask, tried)}

    def _build(self, body: Mapping[str, Any], lang: str) -> Tuple[str, str, Dict[str, Any], Dict[str, Any], Dict[str, Optional[str]]]:
        """A brand as typed, checked: (key, name, the entry before, the entry now, what .env would get); nothing written."""
        env = self._env()
        brands, readable = self._parse(env)
        if not readable:
            raise DataError(text("brands.unreadable", lang), 409, "brands.unreadable")
        was = str(body.get("was") or "").strip().lower()
        if was and was not in brands:
            raise DataError(text("brands.no_brand", lang, brand=was), 404, "brands.no_brand")
        before = dict(brands.get(was) or {})
        if not was and len(brands) >= MAX_BRANDS:
            raise DataError(text("brands.too_many", lang, n=MAX_BRANDS), 400, "brands.too_many")
        name = _name(body.get("name"), lang)
        key = was or _new_key(name, brands)
        for other_key, other in brands.items():
            if other_key != key and str(other.get("name") or other_key).strip().lower() == name.lower():
                raise DataError(text("brands.name_taken", lang, name=name), 409, "brands.name_taken")
        entry = dict(before)                                   # fields the page does not know stay as they are
        entry["name"] = name
        _put(entry, "instagram", _username(body.get("instagram"), "instagram", lang))
        for field in IDS:
            _put(entry, field, _id(body.get(field), field, lang))
        if not entry.get("ig_user_id") and not entry.get("ad_account_id"):
            raise DataError(text("brands.need_account", lang), 400, "brands.need_account")
        rivals = _competitors(body.get("competitors"), lang)
        _put(entry, "competitors", rivals or None)
        if "seller_ai" in body:                                # left out = the AI seller answers its customers
            _put(entry, "seller_ai", None if body.get("seller_ai") is not False else False)
        if "amo_sources" in body:
            _put(entry, "amo_sources", _amo_sources(body.get("amo_sources"), env, lang) or None)
        others = {k: v for k, v in brands.items() if k != key}
        writes: Dict[str, Optional[str]] = {}
        for field, prefix in TOKEN_FIELDS.items():
            var, value = self._token(field, prefix, key, before, others, env, body.get(field), lang)
            _put(entry, field, None if var == MAIN else var)
            if value:
                writes[var] = value
        brands[key] = entry
        writes.update(self._orphans(before, brands, env))
        writes["META_BRANDS"] = _dump(brands)
        return key, name, before, entry, writes

    def remove(self, body: Mapping[str, Any], lang: str) -> Dict[str, Any]:
        """Take a brand away: the connectors and the pages stop reading it (what was kept of it stays); its own token
        goes with it when no other brand uses it."""
        with _LOCK:
            env = self._env()
            brands, readable = self._parse(env)
            if not readable:
                raise DataError(text("brands.unreadable", lang), 409, "brands.unreadable")
            key = str(body.get("key") or "").strip().lower()
            if key not in brands:
                raise DataError(text("brands.no_brand", lang, brand=key), 404, "brands.no_brand")
            before = brands.pop(key)
            writes: Dict[str, Optional[str]] = self._orphans(before, brands, env)
            writes["META_BRANDS"] = _dump(brands) if brands else None   # none left: the company's one account again
            write_env(self.company_dir / ".env", writes)
        restarted = bool(self.restart(self.company_dir))
        return {"ok": True, "key": key, "name": str(before.get("name") or key),
                "tokens_removed": sorted(k for k, v in writes.items() if v is None and k != "META_BRANDS"),
                "restarted": restarted}

    def _token(self, field: str, prefix: str, key: str, before: Mapping[str, Any],
               others: Mapping[str, Mapping[str, Any]], env: Mapping[str, str], choice: Any,
               lang: str) -> Tuple[str, str]:
        """(the .env name this brand's token is under, a value to save there or ""): main, its own (pasted, or the one it
        already has) or one another brand uses."""
        choice = choice if isinstance(choice, Mapping) else {}
        use = str(choice.get("use") or "keep").strip()
        value = clean_value(field, choice.get("value"), lang)
        current = str(before.get(field) or "").strip() or MAIN
        mine = {v for v in self._users(others) if v != MAIN and CHOOSABLE.fullmatch(v)}   # never written over
        shared = {v for v in mine if KINDS[field].fullmatch(v)}                         # of this field's kind only
        shared |= {v for v in COMPANY_TOKENS if env.get(v) and KINDS[field].fullmatch(v)}   # the second ads token
        if use == "keep":
            if value:
                raise DataError(text("brands.token_choice", lang), 400, "brands.token_choice")
            return current, ""
        if use == "main":
            return MAIN, ""
        if use == "own":
            keeps = current != MAIN and current not in mine and bool(OWN.fullmatch(current)) and current.startswith(prefix)
            own = current if keeps else prefix + key.upper()
            if own in mine:                                    # its name is another brand's: never write over that one
                own = prefix + key.upper() + "_OWN"
            if value:
                return own, value
            if env.get(own) and own == current:
                return own, ""
            raise DataError(text("brands.token_missing", lang), 400, "brands.token_missing")
        if use in shared and not value:
            return use, ""
        raise DataError(text("brands.token_choice", lang), 400, "brands.token_choice")

    def _orphans(self, before: Mapping[str, Any], brands: Mapping[str, Mapping[str, Any]],
                 env: Mapping[str, str]) -> Dict[str, Optional[str]]:
        """A brand's own tokens that no brand uses any more, to take out of .env (never main or a shared one)."""
        used = set(self._users(brands))
        gone = {str(before.get(f) or "").strip() for f in TOKEN_FIELDS} - used - {"", MAIN}
        return {var: None for var in gone if OWN.fullmatch(var) and var in env}


# ---------------------------------------------------------------- checks of what was typed
def _put(entry: Dict[str, Any], field: str, value: Any) -> None:
    if value in (None, "", []):
        entry.pop(field, None)
    else:
        entry[field] = value


def _name(value: Any, lang: str) -> str:
    name = str(value or "").strip()
    if not name or len(name) > 60 or re.search(r"[\x00-\x1f\x7f]", name):
        raise DataError(text("brands.name_bad", lang), 400, "brands.name_bad")
    return name


def _new_key(name: str, brands: Mapping[str, Any]) -> str:
    """The brand's key in META_BRANDS (what the tools' `brand=` also takes), from its name; never one taken."""
    base = re.sub(r"[^a-z0-9]+", "", name.lower())[:24] or "brand"
    key, n = base, 2
    while key in brands:
        key, n = f"{base}{n}", n + 1
    return key


def _username(value: Any, field: str, lang: str) -> str:
    user = str(value or "").strip().lstrip("@")
    if user.lower().startswith(("https://", "http://", "www.", "instagram.com/")):
        user = re.sub(r"^(https?://)?(www\.)?instagram\.com/", "", user, flags=re.I).strip("/").split("/")[0].split("?")[0]
    if user and not USERNAME.fullmatch(user):
        raise DataError(text("brands.username_bad", lang, value=user[:40]), 400, "brands.username_bad")
    return user


def _id(value: Any, field: str, lang: str) -> str:
    v = re.sub(r"\s+", "", str(value or ""))
    if v and not (AD_ACCOUNT if field == "ad_account_id" else ID).fullmatch(v):
        raise DataError(text("brands.id_bad", lang, field=text("brands.f." + field, lang)), 400, "brands.id_bad")
    return v


def _listed(value: Any) -> List[str]:
    items = value if isinstance(value, list) else str(value or "").split(",")
    return [u for u in (str(x).strip().lstrip("@") for x in items) if u]


def _competitors(value: Any, lang: str) -> List[str]:
    items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
    out: List[str] = []
    for item in items:
        user = _username(item, "competitors", lang)
        if user and user.lower() not in [u.lower() for u in out]:
            out.append(user)
    if len(out) > MAX_COMPETITORS:
        raise DataError(text("brands.too_many_rivals", lang, n=MAX_COMPETITORS), 400, "brands.too_many_rivals")
    return out


def _amo_sources(value: Any, env: Mapping[str, str], lang: str) -> List[str]:
    """amoCRM source ids as typed, or a link to a lead that came to this brand (…/leads/detail/<id>): read once, GET
    only, for the source its chat came through."""
    from agentco.apps.seller import channels as ch
    items = value if isinstance(value, list) else re.split(r"[,\s]+", str(value or ""))
    out: List[str] = []
    for item in (str(x).strip() for x in items):
        if not item:
            continue
        lead = AMO_LEAD.search(item)
        if lead:
            source = ch.amo_source(env, lead_id=lead.group(1))
            if not source:
                raise DataError(text("brands.amo_lead", lang), 400, "brands.amo_lead")
            item = source
        if not re.fullmatch(r"\d{1,15}", item):
            raise DataError(text("brands.amo_bad", lang, value=item[:60]), 400, "brands.amo_bad")
        if item not in out:
            out.append(item)
    if len(out) > MAX_AMO_SOURCES:
        raise DataError(text("brands.amo_bad", lang, value=", ".join(out)[:60]), 400, "brands.amo_bad")
    return out


def _dump(brands: Mapping[str, Any]) -> str:
    """META_BRANDS on one line. An apostrophe in a name is written as \\u0027: .env quotes a value that has both kinds
    of quote marks badly, and JSON reads it back the same."""
    return json.dumps(brands, ensure_ascii=False, separators=(",", ":")).replace("'", "\\u0027")
