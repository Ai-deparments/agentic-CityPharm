-- Taminot Agent — схема базы (SQLite)
-- Источник требований: «Таъминот агенти: техник топшириқ», 16.10.2026, @701
--
-- Таблицы из ТЗ: suppliers, purchases, orders, order_lines,
--                supplier_events, quotes, audit_log
-- Добавлено сверх ТЗ (обосновано в docs/architecture.md, раздел 7):
--   stock_snapshots — без истории остатков нельзя посчитать дни дефицита
--   fx_rates        — курс фиксируется на дату операции, не пересчитывается
--   ingest_log      — контроль того, что данные приходят каждый день

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ─────────────────────────── справочники ───────────────────────────

-- Ключи текстовые: Billz раздаёт UUID, и брать их напрямую проще,
-- чем держать отдельную таблицу сопоставления с числовыми id.

CREATE TABLE IF NOT EXISTS stores (
    id        TEXT PRIMARY KEY,           -- shop_id из Billz
    name      TEXT NOT NULL,
    is_active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS items (
    id          TEXT PRIMARY KEY,         -- product_id из Billz
    article     TEXT,                     -- product_sku
    barcode     TEXT,
    name_raw    TEXT NOT NULL,            -- как записано в Billz
    name_key    TEXT NOT NULL,            -- нормализованное имя для сопоставления
    unit        TEXT NOT NULL,
    brand       TEXT,
    category    TEXT,
    abc_class   TEXT CHECK (abc_class IN ('A','B','C'))
);
CREATE INDEX IF NOT EXISTS idx_items_key     ON items(name_key);
CREATE INDEX IF NOT EXISTS idx_items_article ON items(article);
CREATE INDEX IF NOT EXISTS idx_items_barcode ON items(barcode);

CREATE TABLE IF NOT EXISTS suppliers (
    id                 TEXT PRIMARY KEY,  -- supplier_id из Billz
    name               TEXT NOT NULL,
    contact_person     TEXT,
    phone              TEXT,
    telegram_id        INTEGER,
    default_lead_days  INTEGER,           -- пока нет истории (<3 заказов)
    deferral_days      INTEGER DEFAULT 0, -- отсрочка оплаты
    currency           TEXT DEFAULT 'UZS',
    debt_uzs           REAL DEFAULT 0,
    is_active          INTEGER DEFAULT 1
);

-- ─────────────────────────── факты из Billz ───────────────────────────

-- Ежедневный снимок остатков.
-- КРИТИЧНО: копить с первого дня. Без истории остатков невозможно
-- определить дни, когда товара не было, а значит дневные продажи
-- будут систематически занижены (см. core/demand.py).
CREATE TABLE IF NOT EXISTS stock_snapshots (
    snapshot_date DATE    NOT NULL,
    store_id      TEXT    NOT NULL REFERENCES stores(id),
    item_id       TEXT    NOT NULL REFERENCES items(id),
    qty           REAL    NOT NULL,
    cost_price    REAL,
    sell_price    REAL,
    PRIMARY KEY (snapshot_date, store_id, item_id)
);

CREATE TABLE IF NOT EXISTS sales (
    id         INTEGER PRIMARY KEY,
    sale_date  DATE    NOT NULL,
    store_id   TEXT    NOT NULL REFERENCES stores(id),
    item_id    TEXT    NOT NULL REFERENCES items(id),
    qty        REAL    NOT NULL,
    price      REAL,
    total      REAL,          -- выручка, net_sales
    cost       REAL,          -- себестоимость проданного, sold_supply_sum
    profit     REAL,          -- прибыль, net_profit — берём у Billz, не выводим
    check_no   TEXT
);
CREATE INDEX IF NOT EXISTS idx_sales_item_date ON sales(item_id, sale_date);

CREATE TABLE IF NOT EXISTS orders (
    id            INTEGER PRIMARY KEY,
    supplier_id   TEXT    NOT NULL REFERENCES suppliers(id),
    created_at    TIMESTAMP NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','approved','rejected','sent','confirmed',
                                    'shipped','received','closed','cancelled')),
    approved_by   INTEGER,                -- users.telegram_id
    approved_at   TIMESTAMP,
    promised_date DATE,                   -- когда обещали привезти (из инвойса/накладной)
    received_date DATE,
    total_uzs     REAL NOT NULL DEFAULT 0,
    proposal_key  TEXT UNIQUE,            -- от двойного нажатия: тот же расчёт — тот же заказ
    created_by    INTEGER,                -- кто нажал «оформить», telegram_id
    note          TEXT,
    rev           INTEGER NOT NULL DEFAULT 0  -- номер правки черновика (24.11): кнопка помнит, какую версию видели
);

-- Каждый шаг заказа: кто, когда, по какому документу. Отсюда срок
-- поставки по этапам и ответ на «где мой заказ».
CREATE TABLE IF NOT EXISTS order_events (
    id          INTEGER PRIMARY KEY,
    order_id    INTEGER NOT NULL REFERENCES orders(id),
    ts          TIMESTAMP NOT NULL,       -- когда записали
    status      TEXT NOT NULL,
    event_date  DATE,                     -- когда случилось на деле (дата AWB, а не пересылки)
    actor       TEXT,                     -- имя человека, telegram_id или «agent»
    doc         TEXT,                     -- номер инвойса, накладной
    note        TEXT
);
CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id);

-- Когда группе последний раз напоминали о черновике и каким он тогда был
-- (jobs/zakazy.py, 24.11): повтор — только если черновик поменялся или
-- раз в неделю, а не дважды в день 26 дней подряд.
CREATE TABLE IF NOT EXISTS draft_reminders (
    order_id    INTEGER PRIMARY KEY REFERENCES orders(id),
    fingerprint TEXT NOT NULL,            -- состав и сумма на момент напоминания
    reminded_on DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS purchases (
    id            INTEGER PRIMARY KEY,
    purchase_date DATE    NOT NULL,
    supplier_id   TEXT    NOT NULL REFERENCES suppliers(id),
    item_id       TEXT    NOT NULL REFERENCES items(id),
    qty           REAL    NOT NULL,
    unit          TEXT,
    price         REAL    NOT NULL,       -- в валюте сделки
    currency      TEXT    NOT NULL DEFAULT 'UZS',
    fx_rate       REAL    NOT NULL DEFAULT 1,  -- курс НА ДАТУ СДЕЛКИ
    price_uzs     REAL    NOT NULL,       -- price * fx_rate, денормализовано
    order_id      INTEGER REFERENCES orders(id)
);
CREATE INDEX IF NOT EXISTS idx_purchases_item_date ON purchases(item_id, purchase_date);
CREATE INDEX IF NOT EXISTS idx_purchases_supplier  ON purchases(supplier_id);

-- ─────────────────────────── работа агента ───────────────────────────

CREATE TABLE IF NOT EXISTS order_lines (
    id        INTEGER PRIMARY KEY,
    order_id  INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    item_id   TEXT    NOT NULL REFERENCES items(id),
    qty       REAL NOT NULL,
    price     REAL NOT NULL,
    currency  TEXT NOT NULL DEFAULT 'UZS',
    reason    TEXT CHECK (reason IN ('risk','urgent','plan')),
    name      TEXT,                       -- как назывался товар в заявке
    item_key  TEXT,                       -- ключ склейки дублей (queries.MERGE_KEY): по нему
                                          -- остатки, продажи, «в пути» и сверка с приходом
    received_qty REAL NOT NULL DEFAULT 0  -- сколько уже пришло по приходам Billz
);

-- История поведения поставщика: опоздания, брак, изменения цены.
-- Из неё считается рейтинг (40 срок + 40 цена + 20 без брака).
CREATE TABLE IF NOT EXISTS supplier_events (
    id          INTEGER PRIMARY KEY,
    supplier_id TEXT    NOT NULL REFERENCES suppliers(id),
    order_id    INTEGER REFERENCES orders(id),
    event_date  DATE NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('late','defect','price_change','on_time')),
    days        INTEGER,                  -- на сколько опоздал
    note        TEXT
);

CREATE TABLE IF NOT EXISTS quotes (
    id          INTEGER PRIMARY KEY,
    supplier_id TEXT    NOT NULL REFERENCES suppliers(id),
    item_id     INTEGER NOT NULL REFERENCES items(id),
    asked_at    TIMESTAMP NOT NULL,
    answered_at TIMESTAMP,
    price       REAL,
    currency    TEXT DEFAULT 'UZS',
    valid_until DATE
);

CREATE TABLE IF NOT EXISTS supplier_debt (
    id          INTEGER PRIMARY KEY,
    supplier_id TEXT    NOT NULL REFERENCES suppliers(id),
    doc_no      TEXT,
    doc_date    DATE,
    due_date    DATE,
    amount_uzs  REAL NOT NULL,
    paid_uzs    REAL NOT NULL DEFAULT 0
);

-- Срок оплаты долга поставщику (просьба 26.10: срок, напоминание за
-- несколько дней, история оплат). В учёте сроков нет — назначает человек
-- в дашборде (db/sroki.py). Поставщик — по имени, как на странице долгов:
-- карточки OX одного поставщика там склеены по имени. Действующий срок у
-- поставщика один: новый закрывает прежний (zamenyon).
CREATE TABLE IF NOT EXISTS dolg_sroki (
    id          INTEGER PRIMARY KEY,
    supplier    TEXT NOT NULL,
    srok        DATE NOT NULL,
    summa       REAL NOT NULL,           -- сколько заплатить к сроку
    dolg_pri    REAL,                    -- долг в день назначения
    primechanie TEXT NOT NULL DEFAULT '',
    kto         TEXT NOT NULL,
    sozdano     TEXT NOT NULL,           -- ISO, с временем
    status      TEXT NOT NULL DEFAULT 'aktiv',   -- aktiv | zamenyon | snyat | oplachen
    zakryto     TEXT,
    kto_zakryl  TEXT,
    napomnili   TEXT,                    -- о какой стадии напомнили: skoro | prosrochen
    napomnili_v TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS dolg_sroki_aktiv ON dolg_sroki(supplier) WHERE status = 'aktiv';

-- ─────────────────────────── доступ и служебное ───────────────────────────

-- Только люди из этой таблицы могут общаться с ботом.
-- view_prices отделён от права подтверждать: кладовщику закупочные
-- цены и маржа не нужны. В ТЗ этого разделения нет — вопрос к заказчику.
CREATE TABLE IF NOT EXISTS users (
    telegram_id       INTEGER PRIMARY KEY,
    name              TEXT NOT NULL,
    role              TEXT NOT NULL CHECK (role IN ('director','supply','storekeeper','accountant')),
    approve_limit_uzs REAL NOT NULL DEFAULT 0,
    view_prices       INTEGER NOT NULL DEFAULT 0,
    is_active         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS settings (
    client TEXT NOT NULL,
    key    TEXT NOT NULL,
    value  TEXT NOT NULL,
    PRIMARY KEY (client, key)
);

CREATE TABLE IF NOT EXISTS fx_rates (
    rate_date DATE NOT NULL,
    currency  TEXT NOT NULL,
    rate      REAL NOT NULL,
    PRIMARY KEY (rate_date, currency)
);

CREATE TABLE IF NOT EXISTS ingest_log (
    id          INTEGER PRIMARY KEY,
    file_name   TEXT NOT NULL,
    kind        TEXT,                     -- stock | sales | purchases | suppliers
    received_at TIMESTAMP NOT NULL,
    rows_ok     INTEGER DEFAULT 0,
    rows_failed INTEGER DEFAULT 0,
    status      TEXT NOT NULL CHECK (status IN ('ok','partial','failed')),
    error       TEXT
);

-- Журнал действий. Только на запись: изменение и удаление
-- запрещены триггерами (требование ТЗ — записи не удаляются).
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY,
    ts          TIMESTAMP NOT NULL,
    actor       INTEGER,                  -- telegram_id, NULL = сам агент
    action      TEXT NOT NULL,
    order_id    INTEGER,
    amount_uzs  REAL,
    before_json TEXT,
    after_json  TEXT
);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

-- Заказы поставщикам как их хранит Billz (/v2/supplier-order). Отдельно от
-- orders: там наши заявки, здесь — чужая история, только чтение.
CREATE TABLE IF NOT EXISTS billz_supplier_orders (
    id            TEXT PRIMARY KEY,
    supplier_id   TEXT,
    supplier_name TEXT,
    name          TEXT,
    created_at    TEXT,
    accepted_at   TEXT,
    payment_date  TEXT,
    qty           REAL,
    accepted_qty  REAL,
    supply_sum    REAL,     -- закупочная сумма заказа
    paid          REAL,     -- сколько отмечено оплаченным в Billz
    returned      REAL,     -- сумма возврата поставщику товаром
    type          TEXT,     -- supplier_order | returned_supplier_order (сам возврат)
    original_id   TEXT,     -- у возврата: исходный заказ
    refunded      REAL      -- деньги, которые поставщик вернул нам (returned_payments)
);

-- Что агент прогнозировал: дневные продажи товара на дату расчёта.
-- Через неделю сверяем с тем, что продали на деле: так видно, врёт
-- ли прогноз и в какую сторону. Пишется утренним расчётом.
CREATE TABLE IF NOT EXISTS forecast_log (
    calc_date DATE NOT NULL,
    item_id   TEXT NOT NULL,              -- ключ склейки, как в утреннем расчёте
    daily     REAL NOT NULL,
    stock     REAL,
    PRIMARY KEY (calc_date, item_id)
);

