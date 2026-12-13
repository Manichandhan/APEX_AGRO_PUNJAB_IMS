"""SQLite connection management and schema initialization."""

from contextlib import contextmanager
import sqlite3
from typing import Iterator

from app.config import DB_PATH


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stock_items (
    s_no INTEGER PRIMARY KEY AUTOINCREMENT,
    part_name TEXT NOT NULL,
    part_no TEXT UNIQUE NOT NULL,
    stock_quantity INTEGER DEFAULT 0,
    price REAL NOT NULL DEFAULT 0,
    with_gst_price REAL NOT NULL DEFAULT 0,
    without_gst_price REAL NOT NULL DEFAULT 0,
    price_gst_percent REAL NOT NULL DEFAULT 0,
    part_images TEXT DEFAULT '[]',
    location_name TEXT,
    location_images TEXT DEFAULT '[]',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stock_items_part_name ON stock_items(part_name);
CREATE INDEX IF NOT EXISTS idx_stock_items_part_no ON stock_items(part_no);

CREATE TABLE IF NOT EXISTS dealers (
    s_no INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    ph_no TEXT,
    address TEXT
);

CREATE TABLE IF NOT EXISTS dealer_orders (
    order_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dealer_s_no INTEGER NOT NULL,
    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'QUEUED',
    gst_percent REAL NOT NULL DEFAULT 0,
    FOREIGN KEY (dealer_s_no) REFERENCES dealers(s_no)
);

CREATE TABLE IF NOT EXISTS dealer_order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    stock_s_no INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL DEFAULT 0,
    FOREIGN KEY (order_id) REFERENCES dealer_orders(order_id),
    FOREIGN KEY (stock_s_no) REFERENCES stock_items(s_no)
);

CREATE TABLE IF NOT EXISTS stock_image_hashes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stock_s_no INTEGER NOT NULL,
    image_path TEXT NOT NULL,
    phash TEXT NOT NULL CHECK (length(phash) = 16),
    dhash TEXT NOT NULL CHECK (length(dhash) = 16),
    UNIQUE (stock_s_no, image_path),
    FOREIGN KEY (stock_s_no) REFERENCES stock_items(s_no) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_stock_image_hashes_stock_s_no
    ON stock_image_hashes(stock_s_no);

CREATE TABLE IF NOT EXISTS warehouse_zones (
    zone_id INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_code TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    region TEXT NOT NULL,
    x_pct REAL NOT NULL,
    y_pct REAL NOT NULL,
    w_pct REAL NOT NULL,
    h_pct REAL NOT NULL,
    color TEXT DEFAULT '#e2e8f0'
);

CREATE TABLE IF NOT EXISTS app_metadata (
    meta_key TEXT PRIMARY KEY,
    meta_value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_accounts (
    role TEXT PRIMARY KEY CHECK (role IN ('admin', 'user')),
    email TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    verified_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS auth_otps (
    otp_id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    email TEXT NOT NULL,
    otp_hash TEXT NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_auth_otps_role_email ON auth_otps(role, email);
CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_expires_at ON auth_sessions(expires_at);
"""

DEFAULT_WAREHOUSE_ZONES = (
    ("CABIN", "Office Cabin", "CABIN", 2, 3, 18, 17, "#dbeafe"),
    ("ENTRANCE", "Front Rolling Shutter Entrance", "SOUTH", 36, 2, 29, 8, "#fde68a"),
    ("NORTH-RACK-1", "North Wall · Slotted Angle Rack A", "NORTH", 23, 14, 27, 11, "#bfdbfe"),
    ("NORTH-RACK-2", "North Wall · Slotted Angle Rack B", "NORTH", 51, 14, 27, 11, "#bfdbfe"),
    ("WEST-RACKS", "West Wall · Multi-tier Racks", "WEST", 2, 29, 14, 56, "#c7d2fe"),
    ("EAST-CRATES", "East Wall · Wooden Crates & Panels", "EAST", 84, 29, 14, 56, "#fed7aa"),
    ("CENTRAL-FLOOR", "Central Floor · Staging & Picking", "CENTRAL", 18, 29, 66, 56, "#dcfce7"),
    ("SOUTH-BULK", "Rear Bulk Bag Platform", "SOUTH", 32, 86, 36, 11, "#e9d5ff"),
)


def connect() -> sqlite3.Connection:
    """Open a configured connection to the application database."""
    connection = sqlite3.connect(DB_PATH, timeout=30.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON;")
    connection.execute("PRAGMA journal_mode = WAL;")
    return connection


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Commit work on success and roll it back if the caller raises."""
    connection = connect()
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Create missing tables and safely seed the default floor plan."""
    from app import queries

    with get_db() as connection:
        connection.executescript(SCHEMA_SQL)
        for table, column, definition in (("stock_items", "price", "REAL NOT NULL DEFAULT 0"), ("stock_items", "with_gst_price", "REAL NOT NULL DEFAULT 0"), ("stock_items", "without_gst_price", "REAL NOT NULL DEFAULT 0"), ("stock_items", "price_gst_percent", "REAL NOT NULL DEFAULT 0"), ("dealer_orders", "gst_percent", "REAL NOT NULL DEFAULT 0"), ("dealer_order_items", "unit_price", "REAL NOT NULL DEFAULT 0")):
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        connection.execute("UPDATE stock_items SET with_gst_price = price WHERE with_gst_price = 0 AND price > 0")
        connection.execute("UPDATE stock_items SET without_gst_price = with_gst_price WHERE without_gst_price = 0 AND with_gst_price > 0")
        connection.execute(
            """
            UPDATE stock_items
            SET price_gst_percent = CASE
                WHEN without_gst_price > 0
                THEN ROUND(((with_gst_price - without_gst_price) / without_gst_price) * 100, 2)
                ELSE 0
            END
            """
        )
        seeded = connection.execute(queries.GET_ZONE_SEED_MARKER).fetchone()
        if seeded is None:
            connection.executemany(queries.INSERT_ZONE_IF_MISSING, DEFAULT_WAREHOUSE_ZONES)
            connection.execute(queries.MARK_ZONE_DEFAULTS_SEEDED)


if __name__ == "__main__":
    init_db()
