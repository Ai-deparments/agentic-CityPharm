#!/usr/bin/env python3
"""Kompaniya sozlamasi (deploy/kompaniyalar/<id>.yaml) → oʻrnatuvchi uchun nomlar, reja va fayllar.

Faqat standart kutubxona: serverdagi tizim python3 ida PyYAML boʻlmasa ham ishlaydi. `import yaml` boʻlsa — u
oʻqiydi; boʻlmasa — oddiy oʻzimizning oʻquvchi (format pastda). Ikkalasi bir xil natija beradi.

Format (atay sodda):
  kalit: qiymat                     qiymat: soʻz, "qoʻshtirnoqda" yoki 'tirnoqda'
  kalit: [a, b, "c"]                roʻyxat bir qatorda
  kalit: {a: 1, b: "x"}             ichki xarita bir qatorda
  kalit:                            yoki bloklab, bitta pogʻona ichkariga:
    a: 1                              ichki xarita
    - x                               yoki roʻyxat
  # izoh — qator boshida yoki qiymatdan keyin " #" bilan (rang "#…" ni qoʻshtirnoqqa oling)

Buyruqlar:
  kompaniya.py shell  K.yaml                   bash uchun  NOM='qiymat'  qatorlari (install.sh eval qiladi)
  kompaniya.py reja   K.yaml [--domen D]       nima qayerga oʻrnatilishi (Makda ham ishlaydi, hech narsani oʻzgartirmaydi)
  kompaniya.py render K.yaml SHABLON [--port N] [--domen D]          systemd/Caddy shabloni → stdout
  kompaniya.py company-yaml K.yaml --example F --port N [--public-url U] [--mavjud company.yaml]
Xato sozlama: tushunarli xabar stderr ga va chiqish kodi 2.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import sys
from pathlib import Path

MARK_PREFIX = "hrapp-installer:"
UNIT_KINDS = ("web", "bots", "scheduler")
LANGS = ("uz", "ru", "en")
LOGO_SUFFIXES = (".svg", ".png", ".webp")
PHOTO_SUFFIXES = (".webp", ".jpg", ".jpeg", ".png")  # brend.fon: the sign-in page's photo
FORBIDDEN_DIRS = {"/", "/opt", "/srv", "/usr", "/usr/local", "/etc", "/var", "/var/lib", "/home", "/root", "/tmp", "/bin",
                  "/sbin", "/boot", "/dev", "/proc", "/sys", "/run", "/lib", "/lib64", "/mnt", "/media", "/snap"}


class ConfigError(Exception):
    pass


# ------------------------------------------------------------------ oʻqish / чтение
def _strip_comment(line: str) -> str:
    quote, escaped = "", False
    for i, ch in enumerate(line):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _split_top(text: str, sep: str = ","):
    parts, buf, quote, depth = [], [], "", 0
    for ch in text:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if quote or depth:
        raise ValueError("yopilmagan tirnoq yoki qavs")
    parts.append("".join(buf))
    return parts


def _key_value(item: str):
    quote = ""
    for i, ch in enumerate(item):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == ":" and (i + 1 == len(item) or item[i + 1] in " \t"):
            return item[:i].strip(), item[i + 1:].strip()
    raise ValueError(f"«kalit: qiymat» emas: {item.strip()!r}")


def _scalar(text: str):
    text = text.strip()
    if text.startswith("[") or text.startswith("{"):
        if not (text.endswith("]") if text.startswith("[") else text.endswith("}")):
            raise ValueError(f"yopilmagan qavs: {text!r}")
        inner = text[1:-1].strip()
        items = [p.strip() for p in _split_top(inner)] if inner else []
        if text.startswith("["):
            return [_scalar(p) for p in items if p]
        out = {}
        for p in items:
            if p:
                k, v = _key_value(p)
                out[_unquote(k)] = _scalar(v)
        return out
    return _unquote(text)


def _unquote(text: str):
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return json.loads(text)
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text in ("", "~", "null"):
        return ""
    if text in ("true", "false"):
        return text == "true"
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def parse_simple(text: str) -> dict:
    data: dict = {}
    current = None                      # (key, container) of a block opened by "key:"
    for n, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw.replace("\t", "    "))
        if not line.strip():
            continue
        try:
            indent = len(line) - len(line.lstrip(" "))
            body = line.strip()
            if indent == 0:
                key, value = _key_value(body)
                if value == "":
                    data[key] = None
                    current = key
                else:
                    data[key] = _scalar(value)
                    current = None
                continue
            if current is None:
                raise ValueError("ichkariga surilgan qator, lekin ustida «kalit:» yoʻq")
            if body.startswith("- ") or body == "-":
                if data[current] is None:
                    data[current] = []
                if not isinstance(data[current], list):
                    raise ValueError("xaritada «- » qator")
                data[current].append(_scalar(body[1:].strip()))
            else:
                if data[current] is None:
                    data[current] = {}
                if not isinstance(data[current], dict):
                    raise ValueError("roʻyxatda «kalit: qiymat» qator")
                k, v = _key_value(body)
                if v == "":
                    raise ValueError("faqat bitta pogʻona ichkariga: ichki qiymatni bir qatorda yozing")
                data[current][k] = _scalar(v)
        except ValueError as e:
            hint = " (« #» dan keyingisi izoh: rangni qoʻshtirnoqqa oling — \"#2D4BD8\")" if " #" in raw else ""
            raise ConfigError(f"{n}-qator: {e}{hint}") from None
    return {k: ("" if v is None else v) for k, v in data.items()}


def read_config(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"faylni oʻqib boʻlmadi: {e.strerror}") from None
    try:
        import yaml  # type: ignore
    except ImportError:
        return parse_simple(text)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"YAML xato: {e}") from None
    if not isinstance(data, dict):
        raise ConfigError("fayl «kalit: qiymat» xaritasi boʻlishi kerak")
    return {k: ("" if v is None else v) for k, v in data.items()}


# ------------------------------------------------------------------ tekshirish / проверка
def _s(value) -> str:
    return "" if value is None else str(value).strip()


def _need(cond: bool, msg: str, errors: list) -> None:
    if not cond:
        errors.append(msg)


def _brand_file(path: Path, b: dict, key: str, suffixes: tuple, max_mb: int, errors: list, example: str) -> tuple:
    """brend.<key>: a plain file next to the yaml (relative path, no symlinks, inside its folder) → (rel, abs) or ("", "")."""
    rel = _s(b.get(key))
    if not rel:
        return "", ""
    lp = Path(rel)
    if lp.is_absolute() or ".." in lp.parts:
        errors.append(f"brend.{key}: yaml yonidagi fayl, nisbiy yoʻl (masalan {example})")
    elif lp.suffix.lower() not in suffixes:
        errors.append(f"brend.{key}: {', '.join(suffixes)} boʻlsin")
    else:
        here = path.parent.resolve()
        full = (path.parent / lp).resolve()
        chain = [path.parent / Path(*lp.parts[:i]) for i in range(1, len(lp.parts) + 1)]   # each folder, then the file
        if any(x.is_symlink() for x in chain):
            errors.append(f"brend.{key}: havola (symlink) boʻlmasin — oddiy fayl")
        elif here not in full.parents:
            errors.append(f"brend.{key}: fayl yaml papkasi ichida boʻlsin")
        elif not full.is_file():
            errors.append(f"brend.{key}: fayl yoʻq — {full}")
        elif full.stat().st_size > max_mb * 1024 * 1024:
            errors.append(f"brend.{key}: {max_mb} MB dan katta")
        else:
            return rel, str(full)
    return "", ""


def validate(path: Path, raw: dict) -> dict:
    errors: list = []
    known = {"kompaniya", "brend", "tillar", "asosiy_til", "vaqt_zonasi", "valyuta", "ornatish", "tegilmasin"}
    for k in raw:
        if k not in known:
            errors.append(f"notanish kalit «{k}» (bor: {', '.join(sorted(known))})")

    def section(name: str) -> dict:
        v = raw.get(name, {})
        if v in ("", None):
            return {}
        if not isinstance(v, dict):
            errors.append(f"«{name}» xarita boʻlishi kerak ({{...}})")
            return {}
        return v

    k, b, o = section("kompaniya"), section("brend"), section("ornatish")
    for name, sec, allowed in (("kompaniya", k, {"id", "nomi", "tavsif", "soha"}),
                               ("brend", b, {"nomi", "qisqa", "rang", "logo", "fon"}),
                               ("ornatish", o, {"foydalanuvchi", "papka", "baza", "rol", "xizmat", "portlar", "domen"})):
        for key in sec:
            if key not in allowed:
                errors.append(f"«{name}.{key}» — notanish (bor: {', '.join(sorted(allowed))})")

    cid, nomi = _s(k.get("id")), _s(k.get("nomi"))
    _need(bool(re.fullmatch(r"[a-z][a-z0-9-]{1,31}", cid)), "kompaniya.id: kichik lotin harf, raqam, «-» (2–32), masalan acme", errors)
    _need(bool(nomi) and "\n" not in nomi and len(nomi) <= 80, "kompaniya.nomi kerak (80 belgigacha)", errors)

    brand_name = _s(b.get("nomi")) or (f"{nomi} HR" if nomi else "")
    short = _s(b.get("qisqa")) or (nomi[:2].upper() if nomi else "")
    color = _s(b.get("rang")) or "#2D4BD8"
    _need(0 < len(brand_name) <= 80 and not re.search(r"[\n%@`$\\]", brand_name),
          "brend.nomi: 80 belgigacha, % @ ` $ \\ siz", errors)
    _need(1 <= len(short) <= 3 and "\n" not in short, "brend.qisqa: 1–3 belgi (logo kvadratidagi harflar)", errors)
    _need(bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", color)), "brend.rang: #RRGGBB (qoʻshtirnoqda: \"#2D4BD8\")", errors)
    logo_rel, logo_abs = _brand_file(path, b, "logo", LOGO_SUFFIXES, 2, errors, "logolar/acme.svg")
    fon_rel, fon_abs = _brand_file(path, b, "fon", PHOTO_SUFFIXES, 1, errors, "acme/fon.webp")

    langs = raw.get("tillar") or ["uz", "ru"]
    if isinstance(langs, str):
        langs = [langs]
    langs = [_s(x) for x in langs] if isinstance(langs, list) else []
    _need(bool(langs) and all(x in LANGS for x in langs) and len(set(langs)) == len(langs),
          f"tillar: {', '.join(LANGS)} dan, takrorsiz, masalan [uz, ru]", errors)
    main_lang = _s(raw.get("asosiy_til")) or (langs[0] if langs else "")
    _need(main_lang in langs, "asosiy_til «tillar» ichida boʻlsin", errors)
    tz = _s(raw.get("vaqt_zonasi")) or "Asia/Tashkent"
    if not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}|UTC", tz):
        errors.append("vaqt_zonasi: masalan Asia/Tashkent")
    else:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(tz)
        except ImportError:
            pass
        except Exception:
            errors.append(f"vaqt_zonasi: «{tz}» topilmadi")
    currency = _s(raw.get("valyuta")) or "UZS"
    _need(bool(re.fullmatch(r"[A-Z]{3}", currency)), "valyuta: 3 katta harf, masalan UZS", errors)

    user, folder = _s(o.get("foydalanuvchi")), _s(o.get("papka")).rstrip("/")
    db, role, svc = _s(o.get("baza")), _s(o.get("rol")), _s(o.get("xizmat"))
    _need(bool(re.fullmatch(r"[a-z_][a-z0-9_-]{1,31}", user)) and user not in {"root", "postgres", "caddy", "www-data"},
          "ornatish.foydalanuvchi: kichik harf, raqam, _ -, 2–32 (root/postgres/caddy emas)", errors)
    _need(bool(re.fullmatch(r"(/[A-Za-z0-9._-]+){2,}", folder)) and folder not in FORBIDDEN_DIRS
          and ".." not in folder.split("/"), "ornatish.papka: alohida toʻliq yoʻl, masalan /opt/acme-hr", errors)
    _need(bool(re.fullmatch(r"[a-z_][a-z0-9_]{1,62}", db)) and db not in {"postgres", "template0", "template1"},
          "ornatish.baza: kichik harf, raqam, _ (PostgreSQL nomi)", errors)
    _need(bool(re.fullmatch(r"[a-z_][a-z0-9_]{1,62}", role)) and role != "postgres",
          "ornatish.rol: kichik harf, raqam, _ (PostgreSQL roli)", errors)
    _need(bool(re.fullmatch(r"[a-z][a-z0-9-]{1,40}", svc)) and not svc.endswith("-"),
          "ornatish.xizmat: xizmatlar old qoʻshimchasi, kichik harf/raqam/-, masalan acme-hr", errors)
    ports = _s(o.get("portlar"))
    m = re.fullmatch(r"(\d{4,5})\s*-\s*(\d{4,5})", ports)
    first = last = 0
    if m:
        first, last = int(m.group(1)), int(m.group(2))
    _need(bool(m) and 1024 <= first <= last <= 65535 and last - first <= 100,
          "ornatish.portlar: \"8240-8249\" koʻrinishida (1024–65535, 100 tadan koʻp emas)", errors)
    domain = _s(o.get("domen"))
    if domain and not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,62}\.)+[A-Za-z]{2,}", domain):
        errors.append(f"ornatish.domen notoʻgʻri: {domain}")

    units = [f"{svc}-{kind}.service" for kind in UNIT_KINDS]
    keep = raw.get("tegilmasin") or []
    if isinstance(keep, str):
        keep = [keep]
    if not isinstance(keep, list):
        errors.append("tegilmasin: roʻyxat, masalan [boshqa-bot.service, \"boshqa-api@*\"]")
        keep = []
    keep = [_s(x) for x in keep if _s(x)]
    for pat in keep:
        if not re.fullmatch(r"[A-Za-z0-9@*?._:\\-]+", pat):
            errors.append(f"tegilmasin: «{pat}» — xizmat nomi yoki shablon boʻlsin")
        elif any(fnmatch.fnmatchcase(u, unit_pattern(pat)) for u in units):
            errors.append(f"tegilmasin «{pat}» bizning xizmatlarimizga ({', '.join(units)}) toʻgʻri keladi — xizmat nomini oʻzgartiring")

    if errors:
        raise ConfigError("\n".join(f"  - {e}" for e in errors))
    return {
        "file": str(path), "id": cid, "nomi": nomi, "tavsif": _s(k.get("tavsif")), "soha": _s(k.get("soha")) or "general",
        "brend": brand_name, "qisqa": short, "rang": color.upper(), "logo": logo_abs, "fon": fon_abs,
        "tillar": langs, "asosiy_til": main_lang, "zona": tz, "valyuta": currency,
        "user": user, "papka": folder, "baza": db, "rol": role, "xizmat": svc,
        "port_first": first, "port_last": last, "domen": domain, "tegilmasin": keep,
        "mark": f"{MARK_PREFIX}{svc} kompaniya={cid} papka={folder}", "logo_rel": logo_rel if logo_abs else "",
        "fon_rel": fon_rel if fon_abs else "", "units": [f"{svc}-{kind}" for kind in UNIT_KINDS],
    }


def unit_pattern(pat: str) -> str:
    """«rauf-web» → «rauf-web.service»; shablonlar («x@*») va qoʻshimchali nomlar oʻzgarmaydi."""
    if pat.endswith("*") or re.search(r"\.(service|socket|timer|target|path|mount|slice|scope)$", pat):
        return pat
    return pat + ".service"


def siblings_clash(c: dict) -> list:
    """Shu papkadagi boshqa kompaniyalar bilan toʻqnashuv (bir serverga ikkalasi tushishi mumkin)."""
    out = []
    here = Path(c["file"]).resolve()
    for other in sorted(here.parent.glob("*.yaml")):
        if other.resolve() == here:
            continue
        try:
            o = validate(other, read_config(other))
        except ConfigError:
            continue                    # its own errors are reported when it is installed
        name = other.name
        for key, label in (("id", "kompaniya.id"), ("user", "foydalanuvchi"), ("papka", "papka"), ("baza", "baza"),
                           ("rol", "rol"), ("xizmat", "xizmat")):
            if c[key] == o[key]:
                out.append(f"{label} «{c[key]}» {name} da ham bor")
        if c["papka"].startswith(o["papka"] + "/") or o["papka"].startswith(c["papka"] + "/"):
            out.append(f"papka {c['papka']} va {o['papka']} ({name}) bir-birining ichida")
        if c["xizmat"] != o["xizmat"] and (c["xizmat"].startswith(o["xizmat"] + "-") or o["xizmat"].startswith(c["xizmat"] + "-")):
            out.append(f"xizmat «{c['xizmat']}» va «{o['xizmat']}» ({name}) — biri ikkinchisining boshi, nomlar adashadi")
        if not (c["port_last"] < o["port_first"] or o["port_last"] < c["port_first"]):
            out.append(f"portlar {c['port_first']}-{c['port_last']} va {o['port_first']}-{o['port_last']} ({name}) ustma-ust")
    return out


def load(path_str: str) -> dict:
    path = Path(path_str)
    try:
        cfg = validate(path, read_config(path))
    except ConfigError as e:
        raise ConfigError(f"kompaniya sozlamasi {path_str}:\n{e}") from None
    clash = siblings_clash(cfg)
    if clash:
        raise ConfigError(f"kompaniya sozlamasi {path_str} boshqa kompaniya bilan toʻqnashadi:\n"
                          + "\n".join(f"  - {x}" for x in clash))
    return cfg


# ------------------------------------------------------------------ chiqarish / вывод
def cmd_shell(c: dict, _args) -> int:
    pairs = {
        "K_FILE": c["file"], "K_ID": c["id"], "K_NOMI": c["nomi"], "K_BREND": c["brend"], "K_QISQA": c["qisqa"],
        "K_RANG": c["rang"], "K_LOGO": c["logo"], "K_LOGO_DEST": logo_target(c), "K_LOGO_REL": c["logo_rel"],
        "K_FON": c["fon"], "K_FON_DEST": fon_target(c), "K_FON_REL": c["fon_rel"], "K_TILLAR": " ".join(c["tillar"]), "K_ASOSIY_TIL": c["asosiy_til"],
        "K_ZONA": c["zona"], "K_VALYUTA": c["valyuta"], "K_DOMEN": c["domen"],
        "SH_USER": c["user"], "ROOT_DIR": c["papka"], "DB": c["baza"], "ROLE": c["rol"], "XIZMAT": c["xizmat"],
        "PORT_FIRST": str(c["port_first"]), "PORT_LAST": str(c["port_last"]), "MARK": c["mark"],
    }
    for k, v in pairs.items():
        print(f"{k}={shlex.quote(v)}")
    print("UNITS=(" + " ".join(shlex.quote(u) for u in c["units"]) + ")")
    print("FOREIGN=(" + " ".join(shlex.quote(unit_pattern(p)) for p in c["tegilmasin"]) + ")")
    return 0


def render_text(c: dict, text: str, port: str = "", domen: str = "", systemd: bool = False) -> str:
    brand = c["brend"].replace("%", "%%") if systemd else c["brend"]
    values = {"MARK": c["mark"], "BREND": brand, "XIZMAT": c["xizmat"], "FOYDALANUVCHI": c["user"],
              "PAPKA": c["papka"], "BAZA": c["baza"], "PORT": port, "DOMEN": domen}
    out = re.sub(r"@([A-Z]+)@", lambda m: values.get(m.group(1), m.group(0)), text)
    left = re.findall(r"@[A-Z]+@", out)
    if left:
        raise ConfigError(f"shablonda notanish oʻrinlar: {', '.join(sorted(set(left)))}")
    for need, val in (("@PORT@", port), ("@DOMEN@", domen)):
        if need in text and not val:
            raise ConfigError(f"shablonga {need[1:-1].lower()} kerak")
    return out


def cmd_render(c: dict, args) -> int:
    tmpl = Path(args.shablon)
    sys.stdout.write(render_text(c, tmpl.read_text(encoding="utf-8"), str(args.port or ""), args.domen or "",
                                 systemd=".service" in tmpl.name or ".timer" in tmpl.name))
    return 0


def logo_target(c: dict) -> str:
    return f"brand/logo{Path(c['logo']).suffix.lower()}" if c["logo"] else ""


def fon_target(c: dict) -> str:
    """The sign-in page's photo in the company's folder (company.yaml brand.photo)."""
    return f"brand/photo{Path(c['fon']).suffix.lower()}" if c.get("fon") else ""


def company_values(c: dict, port: int, public_url: str) -> dict:
    return {
        "company": {"id": c["id"], "name": c["nomi"], "language": c["asosiy_til"], "timezone": c["zona"],
                    "currency": c["valyuta"], "description": c["tavsif"], "industry_pack": c["soha"]},
        "brand": {"name": c["brend"], "short": c["qisqa"], "logo": logo_target(c), "photo": fon_target(c), "color": c["rang"],
                  "languages": list(c["tillar"])},
        "web": {"port": int(port), "public_url": public_url},
    }


def cmd_company_yaml(c: dict, args) -> int:
    """Yangi: shablondan (oʻrinlar → JSON qiymatlar, JSON — YAML ham). Bor boʻlsa (--mavjud, PyYAML kerak): faqat
    sozlamadan keladigan kalitlar yangilanadi, odamlar/rollar/botlar va boshqasi oʻz holicha qoladi."""
    vals = company_values(c, args.port, args.public_url or "")
    if args.mavjud and Path(args.mavjud).is_file():
        import yaml  # the app's venv has it
        text = Path(args.mavjud).read_text(encoding="utf-8")
        header = []
        for line in text.splitlines():
            if line.startswith("#") or not line.strip():
                header.append(line)
            else:
                break
        data = yaml.safe_load(text) or {}
        changed = []
        for sec, fields in vals.items():
            cur = data.get(sec) if isinstance(data.get(sec), dict) else {}
            for key, val in fields.items():
                if sec == "brand" and key in ("logo", "photo") and not val:
                    continue                    # no logo / photo in the config: keep one put there by hand
                if sec == "web" and key == "public_url" and not val:
                    continue                    # no domain this time: keep the old address
                if cur.get(key) != val:
                    changed.append(f"{sec}.{key}")
                    cur[key] = val
            data[sec] = cur
        head = "\n".join(header).rstrip("\n")
        body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120)
        sys.stdout.write((head + "\n\n" if head else "") + body)
        print(", ".join(changed) if changed else "hech narsa", file=sys.stderr)
        return 0 if changed else 10             # 10: nothing to change, the installer leaves the file as it is
    text = Path(args.example).read_text(encoding="utf-8")
    flat = {"ID": vals["company"]["id"], "NAME": vals["company"]["name"], "LANGUAGE": vals["company"]["language"],
            "TIMEZONE": vals["company"]["timezone"], "CURRENCY": vals["company"]["currency"],
            "DESCRIPTION": vals["company"]["description"], "INDUSTRY_PACK": vals["company"]["industry_pack"],
            "BRAND_NAME": vals["brand"]["name"], "BRAND_SHORT": vals["brand"]["short"],
            "BRAND_LOGO": vals["brand"]["logo"], "BRAND_PHOTO": vals["brand"]["photo"], "BRAND_COLOR": vals["brand"]["color"],
            "LANGUAGES": vals["brand"]["languages"], "PORT": vals["web"]["port"],
            "PUBLIC_URL": vals["web"]["public_url"]}
    out = re.sub(r"__([A-Z_]+)__", lambda m: json.dumps(flat[m.group(1)], ensure_ascii=False)
                 if m.group(1) in flat else m.group(0), text)
    left = re.findall(r"__[A-Z_]+__", out)
    if left:
        raise ConfigError(f"company.yaml.example da notanish oʻrinlar: {', '.join(sorted(set(left)))}")
    sys.stdout.write(out)
    return 0


def _schema_check(c: dict, example: Path) -> str:
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))
    try:
        import yaml  # noqa: F401
        from hrapp.schema import CompanyConfig
    except Exception as e:  # pydantic/yaml are in the app's venv, not always in the system python
        return f"tekshirilmadi ({type(e).__name__}: ilova venv i bilan ishga tushiring)"
    import io
    import contextlib
    buf = io.StringIO()
    ns = argparse.Namespace(port=c["port_first"], public_url=f"https://{c['domen']}" if c["domen"] else "",
                            example=str(example), mavjud=None)
    with contextlib.redirect_stdout(buf):
        cmd_company_yaml(c, ns)
    try:
        CompanyConfig.model_validate(yaml.safe_load(buf.getvalue()))
    except Exception as e:
        return "XATO: " + str(e).replace("\n", " ")[:400]
    return "hrapp.schema.CompanyConfig — toʻgʻri"


def cmd_reja(c: dict, args) -> int:
    domen = args.domen or c["domen"]
    p, cdir = c["papka"], c["papka"] + "/company"
    ports = f"{c['port_first']}–{c['port_last']}"
    print(f"Kompaniya     {c['id']} — {c['nomi']}   ({c['file']})")
    print(f"Brend         «{c['brend']}», harflar {c['qisqa']}, rang {c['rang']}, logo: "
          + (f"{c['logo']} → {cdir}/{logo_target(c)}" if c["logo"] else "yoʻq (harflar)"))
    print("Kirish surati " + (f"{c['fon']} → {cdir}/{fon_target(c)}" if c["fon"] else "yoʻq (oddiy kirish sahifasi)"))
    print(f"Til/zona      {', '.join(c['tillar'])} (asosiy {c['asosiy_til']}); {c['zona']}; {c['valyuta']}")
    print(f"OS foydal.    {c['user']} (login yoʻq, home {p}, izoh «hrapp-installer {c['xizmat']} {c['id']} {p}»)")
    print(f"Papka         {p}/app (kod, pip -e), {p}/venv, {cdir} (company.yaml, .env 600), {p}/.claude")
    print(f"PostgreSQL    rol {c['rol']}, baza {c['baza']} (izoh «{c['mark']}»)")
    for u in c["units"]:
        print(f"systemd       /etc/systemd/system/{u}.service" + ("  (yoqiladi)" if u.endswith("-web") else "  (tokenlardan keyin)"))
    print(f"Caddy         /etc/caddy/sites/{c['xizmat']}.caddy: {domen or '<domen>'} → 127.0.0.1:<{ports} dan boʻshi>")
    print(f"Portlar       {ports}")
    print(f"Belgi         «{c['mark']}» (aynan shu belgisiz narsaga tegilmaydi: boshqa xizmat, kompaniya yoki papka — begona)")
    print(f"Jurnal        /var/log/{c['xizmat']}-install.log")
    print(f"Zaxira        /var/backups/{c['xizmat']}-<sana>")
    print("Tegilmasin    " + (", ".join(unit_pattern(x) for x in c["tegilmasin"]) or "—"))
    print("company.yaml  " + _schema_check(c, Path(__file__).resolve().parent / "company.yaml.example"))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kompaniya.py", description="deploy/kompaniyalar/<id>.yaml → oʻrnatuvchi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("shell", "reja", "render", "company-yaml"):
        sp = sub.add_parser(name)
        sp.add_argument("config")
        if name == "render":
            sp.add_argument("shablon")
        if name in ("render", "reja"):
            sp.add_argument("--domen", default="")
        if name in ("render", "company-yaml"):
            sp.add_argument("--port", type=int, default=0)
        if name == "company-yaml":
            sp.add_argument("--example", required=True)
            sp.add_argument("--public-url", default="")
            sp.add_argument("--mavjud", default="")
    args = ap.parse_args(argv)
    try:
        cfg = load(args.config)
        return {"shell": cmd_shell, "reja": cmd_reja, "render": cmd_render,
                "company-yaml": cmd_company_yaml}[args.cmd](cfg, args)
    except ConfigError as e:
        print(f"XATO / ОШИБКА: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
