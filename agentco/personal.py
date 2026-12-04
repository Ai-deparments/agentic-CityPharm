"""People's personal data, recognised by the name of the field that holds it: one list for the whole platform.

`explore.redact` removes or masks these fields in what an agent explores (docs/integrations.md → Explore);
`runtime/masking.py` replaces them, and people's names, with placeholders before anything reaches the model
(docs/data-and-security.md → What the model never sees). Field names in English, Uzbek and Russian; a key is read in
lower case, camelCase split, apostrophes dropped (mas'ul = masul) and words joined with "_".
"""

from __future__ import annotations

import re
from typing import List, Optional

# ------------------------------------------------------------------ sensitive fields (explore drops them)
BIRTH = r"birth|рожден|tug'?il"
IDENTITY = r"passport|паспорт|pinfl|пинфл|jshshir|snils|снилс|inps|инпс"
STATUS = r"gender|marital|семейн|oilaviy|citizen|nationalit|гражданств|fuqarolik"
HOME = r"home_?address|address_?home|адрес_?(прожив|регистрац)|yashash_?manzil"
SALARY = r"salary|wage|payroll|оклад|зарплат|ish_?haqi"
HEALTH = r"medical|health|diagnos|disab|болезн|инвалид|sick|religio"
CARD = r"card_?(number|no|pan)|номер_?карт|karta_?raqam|\bpan\b"
PICTURE = r"photo|фото|surat|(^|_)face|face_?url|selfie"
DROP = re.compile("|".join((BIRTH, IDENTITY, STATUS, HOME, SALARY, HEALTH, CARD, PICTURE)), re.I)
PHONE = re.compile(r"phone|телефон|telefon|mobile|(^|_)tel($|_)|msisdn", re.I)
EMAIL = re.compile(r"e-?mail|почт|pochta", re.I)
EXACT_DROP = {"пол", "sex", "jinsi"}

# what masking replaces whole, by the field's name (salary is a business figure there: it goes as it is)
_KINDS = ((re.compile(BIRTH, re.I), "BIRTHDATE"), (re.compile(IDENTITY, re.I), "ID"), (re.compile(CARD, re.I), "CARD"),
          (re.compile(HOME, re.I), "ADDRESS"), (re.compile("|".join((STATUS, HEALTH, PICTURE)), re.I), "PRIVATE"))

# ------------------------------------------------------------------ fields that name a person
EMPLOYEE_WORDS = {
    "employee", "employees", "staff", "worker", "workers", "xodim", "xodimlar", "xodimi", "ishchi", "ishchilar",
    "сотрудник", "сотрудники", "работник", "работники", "cashier", "cashiers", "kassir", "kassirlar", "кассир", "кассиры",
    "courier", "couriers", "kuryer", "курьер", "driver", "drivers", "haydovchi", "водитель", "seller", "sellers",
    "sotuvchi", "sotuvchilar", "продавец", "продавцы", "manager", "managers", "menejer", "menejerlar", "менеджер",
    "менеджеры", "responsible", "masul", "ответственный", "operator", "operators", "оператор", "waiter", "ofitsiant",
    "официант", "assignee", "executor", "ijrochi", "исполнитель"}
CUSTOMER_WORDS = {
    "customer", "customers", "client", "clients", "buyer", "buyers", "mijoz", "mijozlar", "mijozi", "xaridor",
    "xaridorlar", "клиент", "клиенты", "покупатель", "покупатели", "заказчик", "patient", "patients", "bemor", "bemorlar",
    "пациент", "пациенты", "guest", "guests", "mehmon", "гость", "recipient", "получатель", "subscriber", "abonent",
    "абонент"}
PERSON_WORDS = {
    "person", "persons", "people", "user", "users", "username", "member", "members", "candidate", "candidates", "nomzod",
    "nomzodlar", "кандидат", "кандидаты", "applicant", "applicants", "author", "sender", "owner", "contact", "contacts",
    "kontakt", "контакт", "контакты", "participant", "participants", "odam", "человек", "student", "students"}
NAME_ENDINGS = {"name", "names", "fio", "фио", "ism", "ismi", "list", "royxati", "fullname"}
ALWAYS_NAMES = {   # a person's name wherever it is
    "full_name", "fullname", "first_name", "firstname", "last_name", "lastname", "middle_name", "middlename", "surname",
    "patronymic", "fio", "фио", "ф_и_о", "familiya", "familiyasi", "sharif", "sharifi", "otasining_ismi", "ism", "ismi",
    "ism_familiya", "имя", "фамилия", "отчество", "user_name", "username"}
CONTEXT_NAMES = {"name", "names", "display_name", "nickname"}   # a person's name inside a person's record
ADDRESS_WORDS = {"address", "addresses", "adres", "adress", "manzil", "manzili", "street", "kocha", "kochasi", "улица",
                 "адрес", "адреса", "apartment", "kvartira", "квартира"}
# fields whose value is an identifier, a code or a link: never read as text
CODE_WORDS = {"id", "ids", "uuid", "guid", "sku", "barcode", "barcodes", "shtrixkod", "штрихкод", "ean", "gtin",
              "artikul", "article", "артикул", "code", "kod", "код", "hash", "url", "urls", "link", "links", "href",
              "slug", "number", "no", "num", "nomer", "номер", "raqam", "raqami", "inn", "stir", "tin"}
# things, not people: their names are products, branches and companies (never masked)
ENTITY_WORDS = {
    "product", "products", "item", "items", "goods", "tovar", "tovarlar", "mahsulot", "mahsulotlar", "товар", "товары",
    "branch", "branches", "filial", "filiallar", "филиал", "филиалы", "shop", "shops", "store", "stores", "dokon",
    "dokonlar", "магазин", "магазины", "warehouse", "warehouses", "ombor", "omborlar", "склад", "склады", "supplier",
    "suppliers", "vendor", "vendors", "поставщик", "поставщики", "company", "companies", "kompaniya", "organization",
    "organisation", "organizations", "tashkilot", "организация", "category", "categories", "kategoriya", "категория",
    "brand", "brands", "department", "departments", "bolim", "отдел", "restaurant", "cafe", "terminal", "counterparty",
    "kontragent", "контрагент", "nomenclature", "номенклатура", "menu", "dish", "taom", "employer", "pipeline", "stage",
    "segment", "campaign", "location", "locations"}
ENTITY_ENDINGS = {"name", "names", "nomi", "title", "list"}
# an organisation's name in a customer's field: a company, not a person
ORGANISATION = re.compile(r"(?<!\w)(mchj|mas'?uliyati\s+cheklangan|ooo|ооо|llc|ltd|inc|gmbh|aj|ао|оао|зао|пао|xk|qk|"
                          r"chk|xususiy\s+korxona|korxona|kompaniya|company|group|trade)(?!\w)", re.I)

APOSTROPHES = "'ʻʼ’‘`´"


def key_words(key: object) -> List[str]:
    """A field's name as words: customerName → [customer, name]; Mas'ul-shaxs → [masul, shaxs]."""
    text = re.sub(r"(?<=[a-zа-яё0-9])(?=[A-ZА-ЯЁ])", "_", str(key).strip())
    text = text.lower()
    for a in APOSTROPHES:
        text = text.replace(a, "")
    return [w for w in re.split(r"[^\w]+|_", text) if w]


def person_kind(words: List[str]) -> Optional[str]:
    """EMPLOYEE, CUSTOMER or PERSON when the field names a person or people ("top_customers", "responsible_user",
    "xodim"), not their id or count ("customer_id", "employee_count")."""
    kind = next((k for w in words for k, group in (("EMPLOYEE", EMPLOYEE_WORDS), ("CUSTOMER", CUSTOMER_WORDS),
                                                   ("PERSON", PERSON_WORDS)) if w in group), None)
    if kind is None:
        return None
    last = words[-1]
    if last in EMPLOYEE_WORDS or last in CUSTOMER_WORDS or last in PERSON_WORDS or last in NAME_ENDINGS:
        return kind
    return None


def field_kind(key: object) -> Optional[str]:
    """What a field holds, for masking: PHONE, EMAIL, BIRTHDATE, ID, CARD, ADDRESS, PRIVATE (a value replaced whole);
    EMPLOYEE, CUSTOMER, PERSON (a person, or a list or record of them); "name" (a person's name inside a person's
    record, else a thing's); "code" (an id, code or link: never read); "entity" (a product, branch, supplier…); None."""
    words = key_words(key)
    if not words:
        return None
    joined = "_".join(words)
    if joined in EXACT_DROP:
        return "PRIVATE"
    if PHONE.search(joined):
        return "PHONE"
    if EMAIL.search(joined) or EMAIL.search(joined.replace("_", "")):
        return "EMAIL"
    for rx, kind in _KINDS:
        if rx.search(joined):
            return kind
    if any(w in ADDRESS_WORDS for w in words):
        return "ADDRESS"
    if words[-1] in CODE_WORDS:
        return "code"
    if joined in ALWAYS_NAMES:
        return "PERSON"
    kind = person_kind(words)
    if kind:
        return kind
    if joined in CONTEXT_NAMES:
        return "name"
    if words[-1] in ENTITY_WORDS or (words[-1] in ENTITY_ENDINGS and any(w in ENTITY_WORDS for w in words)):
        return "entity"
    return None
