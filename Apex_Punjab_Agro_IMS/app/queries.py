"""Parameterized SQL statements shared by application layers."""

STOCK_COLUMNS = """
    s_no, part_name, part_no, stock_quantity, price, with_gst_price, without_gst_price, price_gst_percent, part_images,
    location_name, location_images, updated_at
"""
DEALER_COLUMNS = "s_no, name, ph_no, address"

INSERT_STOCK = """
    INSERT INTO stock_items (part_name, part_no, stock_quantity, price, with_gst_price, without_gst_price, price_gst_percent, part_images,
                             location_name, location_images)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
GET_STOCK_BY_ID = f"SELECT {STOCK_COLUMNS} FROM stock_items WHERE s_no = ?"
GET_STOCK_BY_PART_NO = f"SELECT {STOCK_COLUMNS} FROM stock_items WHERE part_no = ?"
LIST_STOCK = f"SELECT {STOCK_COLUMNS} FROM stock_items ORDER BY s_no"
SUGGEST_STOCK = f"""
    SELECT {STOCK_COLUMNS} FROM stock_items
    WHERE part_name LIKE ? OR part_no LIKE ?
    ORDER BY part_name LIMIT ?
"""
SEARCH_STOCK_PAGE = f"""
    SELECT {STOCK_COLUMNS} FROM stock_items
    WHERE (? = '' OR part_name LIKE ? OR part_no LIKE ?)
    ORDER BY part_name, s_no
    LIMIT ? OFFSET ?
"""
COUNT_STOCK_SEARCH = """
    SELECT COUNT(*) AS total
    FROM stock_items
    WHERE (? = '' OR part_name LIKE ? OR part_no LIKE ?)
"""
UPDATE_STOCK = """
    UPDATE stock_items
    SET part_name = ?, part_no = ?, location_name = ?, stock_quantity = ?, price = ?, with_gst_price = ?, without_gst_price = ?, price_gst_percent = ?,
        updated_at = CURRENT_TIMESTAMP
    WHERE s_no = ?
"""
UPDATE_STOCK_IMAGES = """
    UPDATE stock_items SET part_images = ?, location_images = ?,
        updated_at = CURRENT_TIMESTAMP WHERE s_no = ?
"""
DELETE_STOCK_BY_ID = "DELETE FROM stock_items WHERE s_no = ?"
DELETE_STOCK_BY_PART_NO = "DELETE FROM stock_items WHERE part_no = ?"
UPSERT_STOCK_BY_PART_NO = """
    INSERT INTO stock_items (part_name, part_no, stock_quantity, price, with_gst_price, without_gst_price, price_gst_percent, location_name)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(part_no) DO UPDATE SET
        part_name = excluded.part_name,
        stock_quantity = excluded.stock_quantity,
        price = excluded.price,
        with_gst_price = excluded.with_gst_price,
        without_gst_price = excluded.without_gst_price,
        price_gst_percent = excluded.price_gst_percent,
        location_name = excluded.location_name,
        updated_at = CURRENT_TIMESTAMP
"""
INSERT_STOCK_IMAGE_HASH = """
    INSERT OR IGNORE INTO stock_image_hashes (stock_s_no, image_path, phash, dhash)
    VALUES (?, ?, ?, ?)
"""
GET_STOCK_IMAGES = "SELECT s_no, part_images FROM stock_items"
LIST_STOCK_IMAGE_HASH_PATHS = "SELECT stock_s_no, image_path FROM stock_image_hashes"
FETCH_STOCK_IMAGE_HASHES = """
    SELECT s.s_no, h.stock_s_no, s.part_name, s.part_no, s.stock_quantity,
           s.location_name, s.part_images, h.image_path, h.phash, h.dhash
    FROM stock_image_hashes AS h
    JOIN stock_items AS s ON s.s_no = h.stock_s_no
"""
DELETE_IMAGE_HASHES_BY_STOCK_ID = "DELETE FROM stock_image_hashes WHERE stock_s_no = ?"

INSERT_DEALER = "INSERT INTO dealers (name, ph_no, address) VALUES (?, ?, ?)"
GET_DEALER_BY_ID = f"SELECT {DEALER_COLUMNS} FROM dealers WHERE s_no = ?"
LIST_DEALERS = f"SELECT {DEALER_COLUMNS} FROM dealers ORDER BY name, s_no"
UPDATE_DEALER = "UPDATE dealers SET name = ?, ph_no = ?, address = ? WHERE s_no = ?"
DELETE_DEALER = "DELETE FROM dealers WHERE s_no = ?"

INSERT_ORDER = "INSERT INTO dealer_orders (dealer_s_no, status, gst_percent) VALUES (?, 'QUEUED', ?)"
GET_ORDER_BY_ID = "SELECT order_id, order_date, status, gst_percent FROM dealer_orders WHERE order_id = ?"
GET_ORDER_STATUS = "SELECT order_id, status FROM dealer_orders WHERE order_id = ?"
GET_ORDER_ITEMS_FOR_CANCEL = "SELECT stock_s_no, quantity FROM dealer_order_items WHERE order_id = ?"
RESTORE_STOCK = "UPDATE stock_items SET stock_quantity = stock_quantity + ?, updated_at = CURRENT_TIMESTAMP WHERE s_no = ?"
CANCEL_QUEUED_ORDER = "UPDATE dealer_orders SET status = 'CANCELLED' WHERE order_id = ? AND status = 'QUEUED'"
COMPLETE_QUEUED_ORDER = "UPDATE dealer_orders SET status = 'COMPLETED' WHERE order_id = ? AND status = 'QUEUED'"
INSERT_ORDER_ITEM = """
    INSERT INTO dealer_order_items (order_id, stock_s_no, quantity, unit_price)
    VALUES (?, ?, ?, ?)
"""
GET_ORDER_STOCK = "SELECT s_no, stock_quantity FROM stock_items WHERE s_no = ?"
DEDUCT_STOCK = """
    UPDATE stock_items
    SET stock_quantity = stock_quantity - ?, updated_at = CURRENT_TIMESTAMP
    WHERE s_no = ? AND stock_quantity >= ?
"""
LIST_ORDERS = """
    SELECT o.order_id, o.order_date, o.status, o.gst_percent, d.s_no AS dealer_s_no,
           d.name AS dealer_name, d.ph_no AS dealer_ph_no, d.address AS dealer_address
    FROM dealer_orders AS o
    JOIN dealers AS d ON d.s_no = o.dealer_s_no
    ORDER BY o.order_date DESC, o.order_id DESC
"""
LIST_ORDER_ITEMS = """
    SELECT i.id, i.order_id, i.stock_s_no, i.quantity, i.unit_price, s.part_name, s.part_no,
           s.location_name, s.part_images
    FROM dealer_order_items AS i
    JOIN stock_items AS s ON s.s_no = i.stock_s_no
    WHERE i.order_id = ?
    ORDER BY i.id
"""

INSERT_ZONE_IF_MISSING = """
    INSERT OR IGNORE INTO warehouse_zones
        (zone_code, label, region, x_pct, y_pct, w_pct, h_pct, color)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""
GET_ZONE_SEED_MARKER = "SELECT meta_value FROM app_metadata WHERE meta_key = 'warehouse_defaults_seeded'"
MARK_ZONE_DEFAULTS_SEEDED = "INSERT INTO app_metadata (meta_key, meta_value) VALUES ('warehouse_defaults_seeded', '1')"
LIST_WAREHOUSE_ZONES = """
    SELECT zone_id, zone_code, label, region, x_pct, y_pct, w_pct, h_pct, color
    FROM warehouse_zones ORDER BY zone_id
"""
GET_WAREHOUSE_ZONE_BY_ID = """
    SELECT zone_id, zone_code, label, region, x_pct, y_pct, w_pct, h_pct, color
    FROM warehouse_zones WHERE zone_id = ?
"""
INSERT_WAREHOUSE_ZONE = """
    INSERT INTO warehouse_zones (zone_code, label, region, x_pct, y_pct, w_pct, h_pct, color)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""
UPDATE_WAREHOUSE_ZONE = """
    UPDATE warehouse_zones
    SET zone_code = ?, label = ?, region = ?, x_pct = ?, y_pct = ?,
        w_pct = ?, h_pct = ?, color = ?
    WHERE zone_id = ?
"""
DELETE_WAREHOUSE_ZONE = "DELETE FROM warehouse_zones WHERE zone_id = ?"

DELETE_ORDER_HISTORY_ITEMS = """
    DELETE FROM dealer_order_items
    WHERE order_id IN (SELECT order_id FROM dealer_orders WHERE status IS NOT 'QUEUED')
"""
DELETE_ORDER_HISTORY = "DELETE FROM dealer_orders WHERE status IS NOT 'QUEUED'"
COUNT_ORDER_HISTORY = "SELECT COUNT(*) AS total FROM dealer_orders WHERE status IS NOT 'QUEUED'"

GET_AUTH_ACCOUNT = "SELECT role, email, password_hash, verified_at FROM auth_accounts WHERE role = ?"
LIST_AUTH_ACCOUNTS = "SELECT role, email, password_hash, verified_at FROM auth_accounts ORDER BY role"
UPSERT_AUTH_ACCOUNT = """
    INSERT INTO auth_accounts (role, email, password_hash, verified_at, updated_at)
    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(role) DO UPDATE SET
        email = excluded.email,
        password_hash = excluded.password_hash,
        verified_at = excluded.verified_at,
        updated_at = CURRENT_TIMESTAMP
"""
GET_LATEST_AUTH_OTP = """
    SELECT otp_id, role, email, otp_hash, expires_at, attempts, created_at
    FROM auth_otps WHERE role = ? AND email = ? ORDER BY otp_id DESC LIMIT 1
"""
DELETE_AUTH_OTPS_FOR_ROLE = "DELETE FROM auth_otps WHERE role = ?"
INSERT_AUTH_OTP = """
    INSERT INTO auth_otps (role, email, otp_hash, expires_at)
    VALUES (?, ?, ?, ?)
"""
INCREMENT_AUTH_OTP_ATTEMPTS = "UPDATE auth_otps SET attempts = attempts + 1 WHERE otp_id = ?"
DELETE_AUTH_OTP = "DELETE FROM auth_otps WHERE otp_id = ?"
GET_AUTH_SESSION = """
    SELECT s.token_hash, s.role, s.expires_at, a.email
    FROM auth_sessions AS s JOIN auth_accounts AS a ON a.role = s.role
    WHERE s.token_hash = ?
"""
INSERT_AUTH_SESSION = "INSERT INTO auth_sessions (token_hash, role, expires_at) VALUES (?, ?, ?)"
DELETE_AUTH_SESSION = "DELETE FROM auth_sessions WHERE token_hash = ?"
DELETE_EXPIRED_AUTH_SESSIONS = "DELETE FROM auth_sessions WHERE expires_at <= ?"
DELETE_AUTH_SESSIONS_FOR_ROLE = "DELETE FROM auth_sessions WHERE role = ?"
