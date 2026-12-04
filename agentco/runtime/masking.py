"""People's personal details never reach the model (the owner's decision, 2026-10-20; docs/data-and-security.md →
What the model never sees).

One `Masker` per question, shared by every agent its work is delegated to (Engine.run keeps it in the run's context).
Before anything goes to the model (Engine._turn: the system prompt, the person's message, the conversation's history,
documents, every tool's answer) it replaces:

- in a tool's answer, by the field's name (agentco/personal.py): a person's name (customer, xodim, mijoz, клиент,
  full_name, fio, responsible, …), phones, e-mails, addresses, card numbers, passport and PINFL numbers, birth dates,
  health, gender and photos — each value with a placeholder such as [CUSTOMER_3] or [PHONE_1];
- in any text: phones (Uzbek and international), e-mails, card numbers (16 digits that pass the Luhn check), passports
  (two capital letters and 7 digits) and PINFL/JSHSHIR (14 digits that begin like one), and every person's name it
  already knows — from a system's answer in this question, the staff list, company.yaml `people:` (the owner too), who
  is asking, the conversation's senders — with the Uzbek and Russian endings people add (Lolaga → [CUSTOMER_1]ga).

Not replaced: numbers and amounts, dates (but birth dates), products, branches, departments, companies and suppliers
(fields named so, and an organisation's name in a customer's field: "Agro Trade MChJ"), the company's own name, its
locations, its departments and its agents' names and personas, ids, codes and links.

One placeholder per distinct value for the whole question, numbered by first appearance per kind; `unmask` puts the
real values back in what leaves the model: the answer, the inputs of the tools it calls (a connector gets the real
phone), and so whatever notify, remember, approvals and follow-ups keep. A placeholder that maps to nothing stays as
written. The honest limit: a name that appears only in free text and was never seen in a system, a list or a
recent question is not recognised.
"""

from __future__ import annotations

import json
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from ..personal import APOSTROPHES, ORGANISATION, field_kind

PERSONS = ("EMPLOYEE", "CUSTOMER", "PERSON")
WHOLE = ("PHONE", "EMAIL", "ADDRESS", "CARD", "ID", "BIRTHDATE", "PRIVATE")   # a field's value replaced as one
NUMBERS_TOO = ("PHONE", "CARD", "ID", "BIRTHDATE")                          # a number in such a field is one too
KINDS = PERSONS + WHOLE
TOKEN = re.compile(r"\[(" + "|".join(KINDS) + r")_(\d{1,6})\]")
VALUE_KEYS = ("value", "values", "number", "text")       # a labelled field's value: {"field_code": "PHONE", "values": …}
LABEL_KEYS = ("field_code", "field_name", "code", "name", "label")

# ------------------------------------------------------------------ patterns in any text
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CARD = re.compile(r"(?<![\d\w])\d{4}(?:[ -]?\d{4}){3}(?![\d\w])")
PINFL = re.compile(r"(?<![\d\w])[1-6]\d{13}(?![\d\w])")
PASSPORT = re.compile(r"(?<![\w])[A-Z]{2} ?\d{7}(?![\w])")
PHONE = re.compile(
    r"(?<![\w+])(?:"
    r"\+?998[\s-]?\(?\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}"           # +998 90 123 45 67, 998901234567
    r"|\+\d{1,3}[\s-]?\(?\d{2,4}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}"     # +7 916 123-45-67
    r"|[78][\s-]?\(?9\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}"            # 8 916 123-45-67
    r"|\(?[2-9]\d\)?[\s-]\d{3}[\s-]\d{2}[\s-]\d{2}"                        # 90 123 45 67, (90) 123-45-67
    r"|\([2-9]\d\)\d{3}[\s-]?\d{2}[\s-]?\d{2}"                             # (90)1234567
    r")(?![\w])")
MOBILE = re.compile(r"(?<![\w+])(?:9[013-9]|33|50|55|77|88|20)\d{7}(?![\w])")   # 901234567: in free text only

# ------------------------------------------------------------------ names in any text
WORD = re.compile(r"[^\W_](?:[\w" + APOSTROPHES + r"-]*[^\W_])?")
SUFFIXES = sorted({  # endings people add to a name: Lolaga, Azizning, Ивану
    "ning", "niki", "gacha", "dagi", "dan", "da", "ga", "ka", "qa", "ni", "lar", "larga", "larni", "larning", "dek",
    "jon", "xon", "а", "у", "е", "ю", "я", "ом", "ой", "ым", "ем", "ей"}, key=len, reverse=True)
ENDING_IN: Dict[str, List[str]] = {}                     # the endings by their last letter (a word is tried for few)
for _s in SUFFIXES:
    ENDING_IN.setdefault(_s[-1], []).append(_s)
STOP = {  # words that are never a person's name on their own
    "owner", "admin", "you", "siz", "men", "them", "unknown", "noma'lum", "неизвестно", "none", "null", "guest",
    "mehmon", "anonymous", "anonim", "аноним", "customer", "client", "mijoz", "xodim", "employee", "manager", "menejer",
    "system", "bot", "web", "test", "demo", "user", "aka", "opa", "uka", "ota", "ona", "o'g'li", "og'li", "ogli",
    "ugli", "qizi", "kizi", "угли", "кизи", "оглы", "кызы", "va", "and", "и", "the"}


def _lower(text: str) -> str:
    """Lower case and one apostrophe, character for character (so positions in the original stay valid)."""
    out = []
    for ch in text:
        low = ch.lower()
        out.append("'" if ch in APOSTROPHES else (low if len(low) == 1 else ch))
    return "".join(out)


def _words(text: str) -> Tuple[str, ...]:
    return tuple(_lower(m.group(0)) for m in WORD.finditer(text))


def luhn(digits: str) -> bool:
    d = [int(c) for c in digits][::-1]
    return (sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2])) % 10 == 0


def _pinfl(digits: str) -> bool:
    return 1 <= int(digits[1:3]) <= 31 and 1 <= int(digits[3:5]) <= 12


PATTERNS = (("EMAIL", EMAIL, None), ("CARD", CARD, lambda s: luhn(re.sub(r"\D", "", s))), ("ID", PINFL, _pinfl),
            ("ID", PASSPORT, None), ("PHONE", PHONE, None))
FREE_TEXT = (("PHONE", MOBILE, None),)


def _named(key: Any) -> bool:
    """A key that may be a person's name ({"Lola Saidova": 5}), not a field's (sana, customer_id)."""
    return isinstance(key, str) and field_kind(key) is None and (" " in key.strip() or key[:1].isupper())


def _identity(kind: str, value: str) -> str:
    """What makes two values the same one: a phone's digits (+998 90 123 45 67 = 901234567), a name's words."""
    if kind == "PHONE":
        digits = re.sub(r"\D", "", value)
        if len(digits) == 12 and digits.startswith("998"):
            return digits[3:]
        if len(digits) == 11 and digits.startswith("8"):
            return "7" + digits[1:]
        return digits
    if kind == "CARD":
        return re.sub(r"\D", "", value)
    if kind == "ID":
        return re.sub(r"\W", "", value).upper()
    if kind in PERSONS:
        return " ".join(_words(value)) or _lower(value.strip())
    return " ".join(_lower(value).split())


class _Phrases:
    """Phrases (as words) to find in a text, by their first word."""

    def __init__(self) -> None:
        self.items: Dict[Tuple[str, ...], Any] = {}
        self._index: Optional[Dict[str, List[Tuple[str, ...]]]] = None

    def add(self, phrase: Tuple[str, ...], value: Any) -> bool:
        if not phrase or phrase in self.items:
            return False
        self.items[phrase] = value
        self._index = None
        return True

    def __contains__(self, phrase: Tuple[str, ...]) -> bool:
        return phrase in self.items

    def index(self) -> Dict[str, List[Tuple[str, ...]]]:
        if self._index is None:
            index: Dict[str, List[Tuple[str, ...]]] = {}
            for phrase in self.items:
                index.setdefault(phrase[0], []).append(phrase)
            for found in index.values():
                found.sort(key=len, reverse=True)
            self._index = index
        return self._index


def _ends(word: str, name: str) -> Optional[str]:
    """The ending after `name` in `word` ("" when it is the name itself), or None when `word` is another word."""
    if word == name:
        return ""
    if len(name) >= 3 and word.startswith(name) and word[len(name):] in SUFFIXES:
        return word[len(name):]
    return None


class Masker:
    """The placeholders of one question (see the module doc). Safe to share between the threads of its delegations."""

    def __init__(self, protected: Iterable[str] = ()):
        self._lock = threading.RLock()
        self._tokens: Dict[Tuple[str, str], str] = {}     # (person | kind, identity) → token
        self._values: Dict[str, str] = {}                 # token → the real value, as first seen
        self._next: Dict[str, int] = {}                   # kind → how many placeholders it has
        self._known = _Phrases()                          # people's names to find in any text → (value, kind)
        self._protected = _Phrases()                      # never a person here: personas, products, branches…
        self._found: Dict[str, Tuple[str, str]] = {}      # people the systems named in this question
        self.protect(*protected, words=True)

    # ---------------------------------------------------------------- what is known
    def protect(self, *phrases: Any, words: bool = False) -> None:
        """Names that are never a person's in free text (an agent's persona, a product, a branch); `words`: each of
        their words too (the company's name, its personas)."""
        with self._lock:
            for phrase in phrases:
                if not isinstance(phrase, str) or not phrase.strip():
                    continue
                found = _words(phrase)
                self._protected.add(found, True)
                if words:
                    for w in found:
                        if any(ch.isalpha() for ch in w):
                            self._protected.add((w,), True)

    def know(self, value: Any, kind: str = "PERSON") -> None:
        """A person's name, to be found in any text from now on: the whole name, and each of its words on its own
        (Saidova). Not a word that is never a name alone (aka, o'g'li), nor one that is protected."""
        if not isinstance(value, str) or kind not in PERSONS:
            return
        phrase = _words(value)
        if not phrase or sum(ch.isalpha() for ch in "".join(phrase)) < 3:
            return
        with self._lock:
            if phrase not in self._protected and not (len(phrase) == 1 and phrase[0] in STOP):
                self._known.add(phrase, (value.strip(), kind))
            if len(phrase) > 1:
                originals = [m.group(0) for m in WORD.finditer(value)]
                for word, original in zip(phrase, originals):
                    if len(word) >= 3 and word.isalpha() and word not in STOP and (word,) not in self._protected:
                        self._known.add((word,), (original, kind))

    def found(self) -> List[Tuple[str, str]]:
        """The people the systems named in this question (value, kind): the engine keeps them in mind for a while."""
        with self._lock:
            return list(self._found.values())

    def counts(self) -> Dict[str, int]:
        """How many distinct values of each kind were replaced: all the audit keeps (never a value)."""
        with self._lock:
            return {k: n for k, n in self._next.items() if n}

    def _token(self, kind: str, value: str, ident: Optional[str] = None) -> str:
        key = ("person" if kind in PERSONS else kind, ident if ident is not None else _identity(kind, value))
        with self._lock:
            token = self._tokens.get(key)
            if token is None:
                self._next[kind] = self._next.get(kind, 0) + 1
                token = f"[{kind}_{self._next[kind]}]"
                self._tokens[key] = token
                self._values[token] = value
            return token

    # ---------------------------------------------------------------- text
    def text(self, text: Any, structured: bool = False) -> Any:
        """Free text as the model may read it: the patterns, then every known name. `structured`: a value in a
        system's answer, where a bare 9-digit number is an amount or an id, not a phone."""
        if not isinstance(text, str) or not text:
            return text
        text = self._patterns(text, structured)
        return self.known(text)

    def _patterns(self, text: str, structured: bool) -> str:
        """Every pattern's matches, the first one where two overlap, numbered in the order they appear."""
        if not any(ch.isdigit() for ch in text) and "@" not in text:
            return text
        found = []
        for rank, (kind, rx, valid) in enumerate(PATTERNS if structured else PATTERNS + FREE_TEXT):
            for m in rx.finditer(text):
                if valid is None or valid(m.group(0)):
                    found.append((m.start(), rank, m.end(), kind, m.group(0)))
        if not found:
            return text
        out, last = [], 0
        for start, _, end, kind, value in sorted(found):
            if start < last:
                continue
            out += [text[last:start], self._token(kind, value)]
            last = end
        out.append(text[last:])
        return "".join(out)

    def known(self, text: Any) -> Any:
        """Every known person's name in `text` replaced, an ending kept after the placeholder (Lolaga → [CUSTOMER_1]ga);
        a protected name that is as long or longer wins (the product "Lola tort")."""
        if not isinstance(text, str) or not text:
            return text
        with self._lock:
            if not self._known.items:
                return text
            known, protected = self._known.index(), self._protected.index()
            words = list(WORD.finditer(text))
            low = [_lower(m.group(0)) for m in words]
            out: List[str] = []
            last, i = 0, 0
            while i < len(words):
                hit = self._match(words, low, i, known, text)
                if hit is not None:
                    keep = self._match(words, low, i, protected, text)
                    if keep is not None and len(keep[0]) >= len(hit[0]):
                        i += len(keep[0])
                        continue
                    phrase, ending = hit
                    end_word = words[i + len(phrase) - 1]
                    value, kind = self._known.items[phrase]
                    out.append(text[last:words[i].start()])
                    out.append(self._token(kind, value, " ".join(phrase)))
                    out.append(text[end_word.end() - len(ending):end_word.end()])
                    last = end_word.end()
                    i += len(phrase)
                    continue
                i += 1
            out.append(text[last:])
            return "".join(out)

    @staticmethod
    def _match(words: Sequence["re.Match[str]"], low: Sequence[str], i: int, index: Dict[str, List[Tuple[str, ...]]],
               text: str) -> Optional[Tuple[Tuple[str, ...], str]]:
        """The longest phrase of `index` starting at word i: (phrase, the ending of its last word)."""
        first = low[i]
        keys = [first] + [first[:-len(s)] for s in ENDING_IN.get(first[-1:], ())
                          if first.endswith(s) and len(first) - len(s) >= 3]
        found = {p for k in keys for p in index.get(k, ())}
        if not found:
            return None
        for phrase in sorted(found, key=len, reverse=True):
            n = len(phrase)
            if i + n > len(words):
                continue
            ending = ""
            for j in range(n):
                if j and not text[words[i + j - 1].end():words[i + j].start()].isspace():
                    break
                ending = _ends(low[i + j], phrase[j])
                if ending is None:
                    break
            else:
                return phrase, ending or ""
        return None

    # ---------------------------------------------------------------- a system's answer
    def data(self, value: Any, context: Optional[str] = None) -> Any:
        """A tool's answer with people's details replaced, field by field (see agentco/personal.py); text in it as
        `text`. `context`: the kind of the record or list this value is in (a customer's record: its "name")."""
        if isinstance(value, dict):
            return self._record(value, context)
        if isinstance(value, (list, tuple)):
            return [self._item(v, context) for v in value]
        if isinstance(value, str):
            return self.text(value, structured=True)
        return value

    def _item(self, value: Any, context: Optional[str]) -> Any:
        if isinstance(value, str):
            if context in PERSONS:
                return self._person(value, context)
            if context == "entity":
                self.protect(value)
                return value
        return self.data(value, context)

    def _record(self, record: Dict[str, Any], context: Optional[str]) -> Dict[str, Any]:
        label = next((record[k] for k in LABEL_KEYS if isinstance(record.get(k), str)), None)
        labelled = field_kind(label) if label and any(k in record for k in ("value", "values")) else None
        out: Dict[Any, Any] = {}
        for key, value in record.items():
            shown = self.text(key, structured=True) if _named(key) else key   # {"Lola Saidova": 5}: a name
            if labelled in WHOLE + PERSONS and key in ("value", "values"):
                if isinstance(value, (int, float)):              # a custom field's text is labelled, a figure is not
                    out[shown] = value                           # ({"name": "Telefon A15", "value": 3200000}: a product)
                else:
                    out[shown] = self._whole(value, labelled) if labelled in WHOLE else self._people(value, labelled)
                continue
            out[shown] = self._field(field_kind(key), value, context)
        return out

    def _field(self, kind: Optional[str], value: Any, context: Optional[str]) -> Any:
        if value is None or isinstance(value, bool):
            return value
        if kind in WHOLE:
            if kind == "ADDRESS" and context == "entity":        # a branch's or a supplier's address: the business's
                return value
            return self._whole(value, kind)
        if kind == "code":
            return value
        if kind in PERSONS or kind == "name":
            person = kind if kind in ("EMPLOYEE", "CUSTOMER") else (
                context if context in PERSONS else ("PERSON" if kind == "PERSON" else None))
            if person is not None:
                return self._people(value, person)
            if context == "entity":                              # a product's, a branch's name
                if isinstance(value, str):
                    self.protect(value)
                    return value
                return self.data(value, "entity")
            return self.data(value, None)
        if kind == "entity":
            if isinstance(value, str):
                self.protect(value)
                return value
            return self.data(value, "entity")
        return self.data(value, None)

    def _people(self, value: Any, kind: str) -> Any:
        if isinstance(value, str):
            return self._person(value, kind)
        if isinstance(value, (dict, list, tuple)):
            return self.data(value, kind)
        return value                                             # a number: an id or a count

    def _person(self, value: str, kind: str) -> str:
        name = value.strip()
        if not name or TOKEN.fullmatch(name) or not any(ch.isalpha() for ch in name):
            return value
        if ORGANISATION.search(name):                            # a company in a customer's field
            return self.text(value, structured=True)
        if kind == "PERSON":                                     # "candidates", "user": the staff list knows better
            with self._lock:
                kind = (self._known.items.get(_words(name)) or (None, kind))[1]
        self.know(name, kind)
        with self._lock:
            self._found.setdefault(_identity(kind, name), (name, kind))
        return self._token(kind, name)

    def _whole(self, value: Any, kind: str) -> Any:
        if isinstance(value, str):
            if not value.strip() or TOKEN.fullmatch(value.strip()):
                return value
            return self._token(kind, value)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return self._token(kind, str(value)) if kind in NUMBERS_TOO else value
        if isinstance(value, (list, tuple)):
            return [self._whole(v, kind) for v in value]
        if isinstance(value, dict):
            return {k: (self._whole(v, kind) if k in VALUE_KEYS or field_kind(k) == kind else self.data(v))
                    for k, v in value.items()}
        return value

    # ---------------------------------------------------------------- what the model reads
    def result(self, out: Any, content: str, is_error: bool, limit: int) -> str:
        """What the model reads of a tool's answer (`content` is the real text the engine made of `out`)."""
        if is_error or not isinstance(out, (dict, list, tuple)):
            return self.text(content)
        return json.dumps(self.data(out), ensure_ascii=False, default=str)[:limit]

    def system(self, blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{**b, "text": self.text(b["text"])} if isinstance(b.get("text"), str) else b for b in blocks]

    def view(self, messages: List[Dict[str, Any]], own: Set[int]) -> List[Dict[str, Any]]:
        """The model's messages: the model's own replies as it wrote them (ids in `own`), the rest masked — text in
        full, a tool's answer (masked when it came: Engine._turn) for names known since."""
        out = []
        for m in messages:
            content = m.get("content")
            if id(m) in own:
                out.append(m)
            elif isinstance(content, str):
                out.append({**m, "content": self.text(content)})
            elif isinstance(content, list):
                out.append({**m, "content": [self._block(b) for b in content]})
            else:
                out.append(m)
        return out

    def _block(self, block: Any) -> Any:
        if not isinstance(block, dict):
            return block
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            return {**block, "text": self.text(block["text"])}
        if block.get("type") == "tool_result":
            content = block.get("content")
            if isinstance(content, str):
                return {**block, "content": self._again(content)}
            if isinstance(content, list):
                return {**block, "content": [{**c, "text": self.known(c["text"])} if isinstance(c, dict) and
                                             isinstance(c.get("text"), str) else c for c in content]}
        return block

    def _again(self, content: str) -> str:
        """A tool's answer masked when it came, for the names known since: its text values (not its field names,
        codes and links, nor a product's or branch's name), in the same JSON."""
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            return self.known(content)                           # a text, or an answer cut at its length
        if not isinstance(data, (dict, list)):
            return self.known(content)
        return json.dumps(self._known_in(data), ensure_ascii=False)

    def _known_in(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.known(value)
        if isinstance(value, list):
            return [self._known_in(v) for v in value]
        if isinstance(value, dict):
            return {(self.known(k) if _named(k) else k): (v if field_kind(k) in ("code", "entity") else self._known_in(v))
                    for k, v in value.items()}
        return value

    # ---------------------------------------------------------------- on the way out
    def unmask(self, text: Any) -> Any:
        """The real values back in a text; a placeholder that maps to nothing stays as written."""
        if not isinstance(text, str) or "[" not in text:
            return text
        with self._lock:
            return TOKEN.sub(lambda m: self._values.get(m.group(0), m.group(0)), text)

    def unmask_data(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.unmask(value)
        if isinstance(value, dict):
            return {self.unmask(k): self.unmask_data(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.unmask_data(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self.unmask_data(v) for v in value)
        return value
