"""
database.py (Supabase PostgreSQL 完全対応版)
"""
import os
import json
import logging
import psycopg2
import psycopg2.extras
import streamlit as st
from datetime import datetime, date

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
#  接続 (Supabase PostgreSQL)
# ============================================================
def get_connection():
    """Streamlit Secrets または環境変数から接続情報を取得"""
    db_url = None
    if "DATABASE_URL" in st.secrets:
        db_url = st.secrets["DATABASE_URL"]
    else:
        db_url = os.environ.get("DATABASE_URL")
        
    if not db_url:
        raise ValueError("DATABASE_URL が設定されていません。.streamlit/secrets.toml を確認してください。")

    conn = psycopg2.connect(db_url, cursor_factory=psycopg2.extras.RealDictCursor)
    conn.autocommit = True
    return conn

def _rows(rows) -> list[dict]:
    return [dict(r) for r in rows] if rows else []

# ============================================================
#  DB 初期化・シードデータ挿入
# ============================================================
def init_database() -> None:
    try:
        conn = get_connection()
        _seed_data(conn)
        conn.close()
    except Exception as e:
        logger.error("init_database: %s", e)

def _seed_data(conn) -> None:
    cur = conn.cursor()
    # 初期ユーザー確認
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()['count'] == 0:
        admin_hash  = _bcrypt_hash("admin1234")
        worker_hash = _bcrypt_hash("worker1234")
        users = [
            ("admin",  admin_hash,  "管理者",    1, "admin@factory.jp"),
            ("tanaka", worker_hash, "田中 一郎", 0, "tanaka@factory.jp"),
            ("suzuki", worker_hash, "鈴木 花子", 0, "suzuki@factory.jp"),
        ]
        for u in users:
            cur.execute(
                "INSERT INTO users (username, password_hash, display_name, is_admin, email) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING", u
            )
            
    # 菌検査項目確認
    cur.execute("SELECT COUNT(*) FROM bacteria_items")
    if cur.fetchone()['count'] == 0:
        items = [
            ("一般生菌数", "CFU/g", "exponent",       "3.0×10³以下", 1),
            ("大腸菌群",   "",      "select_negative", "陰性",        2),
        ]
        for it in items:
            cur.execute(
                "INSERT INTO bacteria_items (name, unit, input_type, limit_value, sort_order) "
                "VALUES (%s, %s, %s, %s, %s)", it
            )

# ============================================================
#  bcrypt 認証
# ============================================================
def _bcrypt_hash(plain: str) -> str:
    try:
        import bcrypt
        return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    except ImportError:
        return plain

def bcrypt_verify(plain: str, hashed: str) -> bool:
    try:
        import bcrypt
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return plain == hashed

# PostgreSQL互換用ダミー定数
DB_PATH = "Supabase PostgreSQL"
BACKUP_DIR = "Supabase Cloud"

# バックアップ関数（Supabase側で自動バックアップされるためダミー互換）
def backup_database(auto: bool = False): return True, "Supabaseクラウドにて保護されています"
def list_backups(): return []
def get_backup_bytes(filename): return None
def restore_database(filename): return False, "クラウド環境のためSupabaseコンソールから復元してください"
def restore_database_from_upload(data): return False, "Supabaseコンソールをご利用ください"

# ============================================================
#  ユーザー管理
# ============================================================
def get_user_by_username(username: str) -> dict | None:
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE username=%s", (username,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception as e:
        logger.error("get_user_by_username: %s", e); return None

def get_all_users() -> list[dict]:
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM users ORDER BY is_admin DESC, id")
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception as e:
        logger.error("get_all_users: %s", e); return []

def add_user(username, password, display_name, is_admin=0, email=""):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (username, password_hash, display_name, is_admin, email) "
            "VALUES (%s, %s, %s, %s, %s)",
            (username.strip(), _bcrypt_hash(password), display_name.strip(), int(bool(is_admin)), email.strip())
        )
        conn.close()
        return True, f"ユーザー「{display_name}」を追加しました"
    except Exception as e: return False, f"追加に失敗: {e}"

def update_user(user_id, display_name, is_admin, email="", new_password=""):
    try:
        conn = get_connection(); cur = conn.cursor()
        if new_password:
            cur.execute(
                "UPDATE users SET display_name=%s, is_admin=%s, email=%s, password_hash=%s WHERE id=%s",
                (display_name.strip(), int(bool(is_admin)), email, _bcrypt_hash(new_password), user_id)
            )
        else:
            cur.execute(
                "UPDATE users SET display_name=%s, is_admin=%s, email=%s WHERE id=%s",
                (display_name.strip(), int(bool(is_admin)), email, user_id)
            )
        conn.close()
        return True, "ユーザー情報を更新しました"
    except Exception as e: return False, f"更新に失敗: {e}"

def delete_user(user_id: int, current_id: int):
    if user_id == current_id: return False, "自分自身は削除できません"
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM users WHERE id=%s", (user_id,))
        conn.close()
        return True, "ユーザーを削除しました"
    except Exception as e: return False, f"削除に失敗: {e}"

def update_last_login(user_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE users SET last_login=CURRENT_TIMESTAMP WHERE id=%s", (user_id,))
        conn.close()
    except Exception: pass

# ============================================================
#  製品マスタ
# ============================================================
WEIGHT_OPTIONS = ["", "1kg", "2kg", "500g", "400g", "250g", "200g", "170g"]

def get_all_products(active_only: bool = True) -> list[dict]:
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM products" + (" WHERE is_active=1" if active_only else "") + " ORDER BY name, weight"
        cur.execute(sql); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception as e: logger.error("get_all_products: %s", e); return []

def get_product_display_names(products: list[dict]) -> list[str]:
    return [f"{p['name']} {(p.get('weight') or '').strip()}".strip() for p in products]

def find_product_by_display(display: str, products: list[dict]) -> dict | None:
    for p in products:
        if f"{p['name']} {(p.get('weight') or '').strip()}".strip() == display:
            return p
    return None

def add_product(name: str, weight: str = "", nominal_g: float = 0.0):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO products (name, weight, nominal_g) VALUES (%s, %s, %s)",
                    (name.strip(), weight.strip(), nominal_g))
        conn.close(); return True, f"製品「{name}」を追加しました"
    except Exception as e: return False, f"追加失敗: {e}"

def update_product(product_id: int, name: str, weight: str, ph_min: float = 10.5, ph_max: float = 12.5, nominal_g: float = 0.0):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE products SET name=%s, weight=%s, ph_min=%s, ph_max=%s, nominal_g=%s WHERE id=%s",
                    (name.strip(), weight.strip(), ph_min, ph_max, nominal_g, product_id))
        conn.close(); return True, "製品情報を更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def delete_product(product_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE products SET is_active=0 WHERE id=%s", (product_id,))
        conn.close(); return True, "製品を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

# ============================================================
#  菌検査項目マスタ
# ============================================================
def get_bacteria_items(active_only: bool = True) -> list[dict]:
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM bacteria_items" + (" WHERE is_active=1" if active_only else "") + " ORDER BY sort_order, id"
        cur.execute(sql); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def add_bacteria_item(name: str, unit: str, input_type: str, limit_value: str = ""):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT COALESCE(MAX(sort_order), 0) as m FROM bacteria_items")
        max_order = cur.fetchone()['m']
        cur.execute("INSERT INTO bacteria_items (name, unit, input_type, limit_value, sort_order) VALUES (%s, %s, %s, %s, %s)",
                    (name.strip(), unit, input_type, limit_value, max_order + 1))
        conn.close(); return True, f"項目「{name}」を追加しました"
    except Exception as e: return False, f"追加失敗: {e}"

def delete_bacteria_item(item_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE bacteria_items SET is_active=0 WHERE id=%s", (item_id,))
        conn.close(); return True, "検査項目を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

# ============================================================
#  PH 記録
# ============================================================
def save_ph_record(record_date, record_time, product_id, product_name, ph_value, ph_min, ph_max, worker_name, note, created_by):
    is_dev = 0 if ph_min <= ph_value <= ph_max else 1
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO ph_records (record_date, record_time, product_id, product_name, ph_value, is_deviation, worker_name, note, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (record_date, record_time, product_id, product_name.strip(), ph_value, is_dev, worker_name, note, created_by)
        )
        conn.close(); return True, is_dev == 1
    except Exception as e: logger.error("save_ph_record: %s", e); return False, False

def get_ph_record_by_id(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM ph_records WHERE id=%s", (record_id,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def update_ph_record(record_id, record_date, record_time, product_name, ph_value, ph_min, ph_max, worker_name, note):
    is_dev = 0 if ph_min <= ph_value <= ph_max else 1
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE ph_records SET record_date=%s, record_time=%s, product_name=%s, ph_value=%s, is_deviation=%s, worker_name=%s, note=%s WHERE id=%s",
            (record_date, record_time, product_name, ph_value, is_dev, worker_name, note, record_id)
        )
        conn.close(); return True, "PH記録を更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def delete_ph_record(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM ph_records WHERE id=%s", (record_id,))
        conn.close(); return True, "PH記録を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def get_ph_records(date_from=None, date_to=None, product_name=None, deviation_only=False, limit=1000):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM ph_records WHERE 1=1"
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        if deviation_only: sql += " AND is_deviation=1"
        sql += f" ORDER BY record_date DESC, record_time DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception as e: logger.error("get_ph_records: %s", e); return []

def get_ph_stats(date_from=None, date_to=None, product_name=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT COUNT(*) total,
                       SUM(CASE WHEN is_deviation=0 THEN 1 END) pass_count,
                       SUM(CASE WHEN is_deviation=1 THEN 1 END) fail_count,
                       AVG(ph_value) avg_ph, MIN(ph_value) min_ph, MAX(ph_value) max_ph
                    FROM ph_records WHERE 1=1"""
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        cur.execute(sql, params); row = cur.fetchone(); conn.close()
        return dict(row) if row else {}
    except Exception: return {}

def get_ph_daily_avg(days=30, product_name=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT record_date, AVG(ph_value) avg_ph, COUNT(*) count, SUM(is_deviation) deviations
                 FROM ph_records WHERE record_date >= (CURRENT_DATE - INTERVAL '%s days')::text"""
        params = [days]
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        sql += " GROUP BY record_date ORDER BY record_date"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_ph_dates_for_product(product_name: str, limit: int = 60) -> list[str]:
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT DISTINCT record_date FROM ph_records WHERE product_name=%s ORDER BY record_date DESC LIMIT %s", (product_name, limit))
        rows = cur.fetchall(); conn.close()
        return [r["record_date"] for r in rows]
    except Exception: return []

# ============================================================
#  菌検査記録
# ============================================================
_5SCALE = ["（未選択）", "1.非常に良い", "2.良い", "3.普通", "4.やや悪い", "5.悪い"]
SENSORY_OPTIONS = {k: _5SCALE for k in ["color","taste","smell","bounce","texture"]}
SENSORY_LABELS = {"color":"色味","taste":"食味","smell":"におい","bounce":"弾力","texture":"食感"}
EXPONENT_PATTERN_EXAMPLES = ["ND", "陰性", "陽性", "10¹", "10²", "10³", "10⁴", "1.0×10²", "3.0×10³", "100", "300", "1000", "<10", "検査なし"]

def save_bacteria_session(record_date, product_id, product_name, results, sensory, worker_name, created_by):
    try:
        conn = get_connection(); cur = conn.cursor()
        for r in results:
            cur.execute(
                "INSERT INTO bacteria_records (record_date, product_id, product_name, item_id, item_name, result_value, is_deviation, sensory_color, sensory_taste, sensory_smell, sensory_bounce, texture_score, worker_name, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (record_date, product_id, product_name, r["item_id"], r["item_name"], r.get("result_value",""), r.get("is_deviation",0),
                 sensory.get("color",""), sensory.get("taste",""), sensory.get("smell",""), sensory.get("bounce",""), sensory.get("texture",""), worker_name, created_by)
            )
        conn.close(); return True, "菌検査記録を保存しました"
    except Exception as e: return False, f"保存失敗: {e}"

def get_bacteria_records(date_from=None, date_to=None, product_name=None, limit=500):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT record_date, product_name,
                       STRING_AGG(item_name || ': ' || COALESCE(result_value, ''), ' ／ ') AS results,
                       MAX(is_deviation) any_deviation,
                       MAX(sensory_color) sensory_color, MAX(sensory_taste) sensory_taste,
                       MAX(sensory_smell) sensory_smell, MAX(sensory_bounce) sensory_bounce,
                       MAX(texture_score) texture_score, worker_name
                 FROM bacteria_records WHERE 1=1"""
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        sql += f" GROUP BY record_date, product_name, worker_name ORDER BY record_date DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception as e: logger.error("get_bacteria_records: %s", e); return []

def get_bacteria_detail_by_date_product(record_date: str, product_name: str) -> list[dict]:
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM bacteria_records WHERE record_date=%s AND product_name=%s ORDER BY item_id", (record_date, product_name))
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def update_bacteria_record(record_id: int, result_value: str, is_deviation: int, record_date: str = None, product_name: str = None, worker_name: str = None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sets, params = ["result_value=%s", "is_deviation=%s"], [result_value, is_deviation]
        if record_date: sets.append("record_date=%s"); params.append(record_date)
        if product_name: sets.append("product_name=%s"); params.append(product_name)
        if worker_name: sets.append("worker_name=%s"); params.append(worker_name)
        params.append(record_id)
        cur.execute(f"UPDATE bacteria_records SET {','.join(sets)} WHERE id=%s", params)
        conn.close(); return True, "更新しました"
    except Exception as e: return False, f"更新に失敗: {e}"

def update_bacteria_sensory(record_date: str, product_name: str, sensory: dict):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE bacteria_records SET sensory_color=%s, sensory_taste=%s, sensory_smell=%s, sensory_bounce=%s, texture_score=%s "
            "WHERE record_date=%s AND product_name=%s",
            (sensory.get("color",""), sensory.get("taste",""), sensory.get("smell",""), sensory.get("bounce",""), sensory.get("texture",""), record_date, product_name)
        )
        conn.close(); return True, "官能評価を更新しました"
    except Exception as e: return False, f"更新に失敗: {e}"

def delete_bacteria_by_date_product(record_date, product_name):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM bacteria_records WHERE record_date=%s AND product_name=%s", (record_date, product_name))
        conn.close(); return True, "菌検査記録を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

# ============================================================
#  水質検査
# ============================================================
def save_water_record(record_date, record_time, location, dpd_value, worker_name, note, created_by, dpd_min=0.1):
    is_dev = 0 if dpd_value >= dpd_min else 1
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO water_records (record_date, record_time, location, dpd_value, is_deviation, worker_name, note, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (record_date, record_time, location, dpd_value, is_dev, worker_name, note, created_by)
        )
        conn.close(); return True, is_dev == 1
    except Exception: return False, False

def get_water_record_by_id(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM water_records WHERE id=%s", (record_id,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def update_water_record(record_id, record_date, record_time, location, dpd_value, worker_name, note, dpd_min=0.1):
    is_dev = 0 if dpd_value >= dpd_min else 1
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE water_records SET record_date=%s, record_time=%s, location=%s, dpd_value=%s, is_deviation=%s, worker_name=%s, note=%s WHERE id=%s",
            (record_date, record_time, location, dpd_value, is_dev, worker_name, note, record_id)
        )
        conn.close(); return True, "水質記録を更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def delete_water_record(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM water_records WHERE id=%s", (record_id,))
        conn.close(); return True, "水質記録を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def get_water_records(date_from=None, date_to=None, limit=1000):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM water_records WHERE 1=1"
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        sql += f" ORDER BY record_date DESC, record_time DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_water_stats(date_from=None, date_to=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT COUNT(*) total,
                       SUM(CASE WHEN is_deviation=0 THEN 1 END) pass_count,
                       SUM(CASE WHEN is_deviation=1 THEN 1 END) fail_count,
                       AVG(dpd_value) avg_dpd, MIN(dpd_value) min_dpd
                    FROM water_records WHERE 1=1"""
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        cur.execute(sql, params); row = cur.fetchone(); conn.close()
        return dict(row) if row else {}
    except Exception: return {}

def get_water_daily_avg(days=30):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""
            SELECT record_date, AVG(dpd_value) avg_dpd, MIN(dpd_value) min_dpd, COUNT(*) count, SUM(is_deviation) deviations
            FROM water_records WHERE record_date >= (CURRENT_DATE - INTERVAL '%s days')::text
            GROUP BY record_date ORDER BY record_date
        """, (days,))
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

# ============================================================
#  重量検査
# ============================================================
def calc_weight_limits(nominal_g: float):
    n = nominal_g
    upper_tol = n * 0.10 if n <= 300 else (30.0 if n <= 1000 else n * 0.03)
    lower_tol = n * 0.04 if n <= 500 else (20.0 if n <= 1000 else n * 0.02)
    return n + upper_tol, n - lower_tol

def judge_weight(nominal_g: float, measured_g: float):
    upper, lower = calc_weight_limits(nominal_g)
    diff = measured_g - nominal_g
    is_dev = not (lower <= measured_g <= upper)
    return is_dev, diff, upper, lower

def save_weight_record(record_date, record_time, product_id, product_name, nominal_g, measured_g, worker_name, note, created_by):
    is_dev, diff, upper, lower = judge_weight(nominal_g, measured_g)
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO weight_records (record_date, record_time, product_id, product_name, nominal_g, measured_g, diff_g, upper_limit_g, lower_limit_g, is_deviation, worker_name, note, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (record_date, record_time, product_id, product_name.strip(), nominal_g, measured_g, diff, upper, lower, 1 if is_dev else 0, worker_name, note, created_by)
        )
        conn.close(); return True, is_dev
    except Exception: return False, False

def get_weight_record_by_id(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM weight_records WHERE id=%s", (record_id,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def update_weight_record(record_id, record_date, record_time, product_name, nominal_g, measured_g, worker_name, note):
    is_dev, diff, upper, lower = judge_weight(nominal_g, measured_g)
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE weight_records SET record_date=%s, record_time=%s, product_name=%s, nominal_g=%s, measured_g=%s, diff_g=%s, upper_limit_g=%s, lower_limit_g=%s, is_deviation=%s, worker_name=%s, note=%s WHERE id=%s",
            (record_date, record_time, product_name, nominal_g, measured_g, diff, upper, lower, 1 if is_dev else 0, worker_name, note, record_id)
        )
        conn.close(); return True, "重量記録を更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def delete_weight_record(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM weight_records WHERE id=%s", (record_id,))
        conn.close(); return True, "重量記録を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def get_weight_records(date_from=None, date_to=None, product_name=None, deviation_only=False, limit=1000):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM weight_records WHERE 1=1"
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        if deviation_only: sql += " AND is_deviation=1"
        sql += f" ORDER BY record_date DESC, record_time DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_weight_stats(date_from=None, date_to=None, product_name=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT COUNT(*) total,
                       SUM(CASE WHEN is_deviation=0 THEN 1 END) pass_count,
                       SUM(CASE WHEN is_deviation=1 THEN 1 END) fail_count,
                       AVG(measured_g) avg_measured, AVG(diff_g) avg_diff
                    FROM weight_records WHERE 1=1"""
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        cur.execute(sql, params); row = cur.fetchone(); conn.close()
        return dict(row) if row else {}
    except Exception: return {}

def get_weight_daily_avg(days=30, product_name=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = """SELECT record_date, AVG(measured_g) avg_measured, AVG(diff_g) avg_diff, COUNT(*) count, SUM(is_deviation) deviations
                 FROM weight_records WHERE record_date >= (CURRENT_DATE - INTERVAL '%s days')::text"""
        params = [days]
        if product_name: sql += " AND product_name=%s"; params.append(product_name)
        sql += " GROUP BY record_date ORDER BY record_date"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

# ============================================================
#  クレーム管理
# ============================================================
def save_complaint(receive_date, customer_name, product_id, product_name, category, content, response, status, assigned_to, created_by):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "INSERT INTO complaints (receive_date, customer_name, product_id, product_name, category, content, response, status, assigned_to, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (receive_date, customer_name.strip(), product_id, product_name, category, content.strip(), response, status, assigned_to, created_by)
        )
        conn.close(); return True, "クレームを登録しました"
    except Exception as e: return False, f"登録失敗: {e}"

def get_complaint_by_id(cid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM complaints WHERE id=%s", (cid,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def update_complaint(cid, receive_date, customer_name, product_name, category, content, response, status, assigned_to):
    closed = date.today().isoformat() if status == "closed" else None
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE complaints SET receive_date=%s, customer_name=%s, product_name=%s, category=%s, content=%s, response=%s, status=%s, assigned_to=%s, closed_date=%s WHERE id=%s",
            (receive_date, customer_name, product_name, category, content, response, status, assigned_to, closed, cid)
        )
        conn.close(); return True, "クレームを更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def update_complaint_status(cid: int, status: str, response: str = ""):
    closed = date.today().isoformat() if status == "closed" else None
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE complaints SET status=%s, response=%s, closed_date=%s WHERE id=%s",
                    (status, response, closed, cid))
        conn.close(); return True, "ステータスを更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def delete_complaint(cid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM complaints WHERE id=%s", (cid,))
        conn.close(); return True, "クレームを削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def get_complaints(status=None, date_from=None, date_to=None, limit=500):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM complaints WHERE 1=1"
        params = []
        if status: sql += " AND status=%s"; params.append(status)
        if date_from: sql += " AND receive_date>=%s"; params.append(date_from)
        if date_to: sql += " AND receive_date<=%s"; params.append(date_to)
        sql += f" ORDER BY receive_date DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_complaint_stats(date_from=None, date_to=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT category, COUNT(*) cnt FROM complaints WHERE 1=1"
        params = []
        if date_from: sql += " AND receive_date>=%s"; params.append(date_from)
        if date_to: sql += " AND receive_date<=%s"; params.append(date_to)
        sql += " GROUP BY category ORDER BY cnt DESC"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_monthly_complaint_counts():
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""
            SELECT TO_CHAR(TO_DATE(receive_date, 'YYYY-MM-DD'), 'YYYY-MM') month, COUNT(*) cnt
            FROM complaints WHERE receive_date >= (CURRENT_DATE - INTERVAL '12 months')::text
            GROUP BY month ORDER BY month
        """)
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

# ============================================================
#  日報（製造環境記録）
# ============================================================
def approve_daily_report(record_date: str, approver_name: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "UPDATE daily_reports SET reviewer_name=%s, approved_by=%s, approved_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE record_date=%s",
            (approver_name, approver_name, record_date)
        )
        conn.close(); return True, f"{record_date} の日報を承認しました"
    except Exception as e: return False, f"承認失敗: {e}"

def get_unapproved_daily_reports(limit: int = 30):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute(
            "SELECT id, record_date, author_name, reviewer_name, approved_at, approved_by, created_at "
            "FROM daily_reports WHERE (approved_at IS NULL OR approved_at = '') ORDER BY record_date DESC LIMIT %s",
            (limit,)
        )
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_daily_report_by_date(record_date: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM daily_reports WHERE record_date=%s", (record_date,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def save_daily_report(record_date, boil_check, boil_note, expiry_check, expiry_note, seal_check, seal_note, metal_check, metal_note, print_check, print_note, outside_check, outside_note, free_note, author_name, reviewer_name, created_by=0):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""
            INSERT INTO daily_reports
              (record_date, boil_check, boil_note, expiry_check, expiry_note, seal_check, seal_note, metal_check, metal_note, print_check, print_note, outside_check, outside_note, free_note, author_name, reviewer_name, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(record_date) DO UPDATE SET
               boil_check=EXCLUDED.boil_check, boil_note=EXCLUDED.boil_note,
               expiry_check=EXCLUDED.expiry_check, expiry_note=EXCLUDED.expiry_note,
               seal_check=EXCLUDED.seal_check, seal_note=EXCLUDED.seal_note,
               metal_check=EXCLUDED.metal_check, metal_note=EXCLUDED.metal_note,
               print_check=EXCLUDED.print_check, print_note=EXCLUDED.print_note,
               outside_check=EXCLUDED.outside_check, outside_note=EXCLUDED.outside_note,
               free_note=EXCLUDED.free_note, author_name=EXCLUDED.author_name,
               reviewer_name=EXCLUDED.reviewer_name, updated_at=CURRENT_TIMESTAMP
        """, (record_date, boil_check, boil_note, expiry_check, expiry_note, seal_check, seal_note, metal_check, metal_note, print_check, print_note, outside_check, outside_note, free_note, author_name, reviewer_name, created_by))
        conn.close(); return True, f"日報を保存しました（{record_date}）"
    except Exception as e: return False, f"保存失敗: {e}"

def get_daily_reports(date_from=None, date_to=None, limit=200):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT * FROM daily_reports WHERE 1=1"
        params = []
        if date_from: sql += " AND record_date>=%s"; params.append(date_from)
        if date_to: sql += " AND record_date<=%s"; params.append(date_to)
        sql += f" ORDER BY record_date DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_daily_report_by_id(rid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM daily_reports WHERE id=%s", (rid,))
        row = cur.fetchone(); conn.close()
        return dict(row) if row else None
    except Exception: return None

def delete_daily_report(rid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM daily_reports WHERE id=%s", (rid,))
        conn.close(); return True, "日報を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

# ============================================================
#  社内共有
# ============================================================
def save_shared_post(category, title, customer, product_name, incident_dt, location, summary, photos, created_by=0):
    try:
        p = [None]*4; pn = [""]*4
        for i, (data, name) in enumerate(photos[:4]):
            p[i]  = psycopg2.Binary(data) if data else None
            pn[i] = name or ""
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""
            INSERT INTO shared_posts
              (category,title,customer,product_name,incident_dt,location,summary,photo1,photo2,photo3,photo4,photo1_name,photo2_name,photo3_name,photo4_name,created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
        """, (category, title, customer, product_name, incident_dt, location, summary, p[0], p[1], p[2], p[3], pn[0], pn[1], pn[2], pn[3], created_by))
        new_id = cur.fetchone()['id']; conn.close()
        return True, f"共有情報を登録しました（ID:{new_id}）"
    except Exception as e: return False, f"登録失敗: {e}"

def update_shared_post(pid, category, title, customer, product_name, incident_dt, location, summary, photos):
    try:
        p = [None]*4; pn = [""]*4
        for i, (data, name) in enumerate(photos[:4]):
            p[i]  = psycopg2.Binary(data) if data else None
            pn[i] = name or ""
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""
            UPDATE shared_posts SET
               category=%s,title=%s,customer=%s,product_name=%s,incident_dt=%s,location=%s,summary=%s,
               photo1=%s,photo2=%s,photo3=%s,photo4=%s,photo1_name=%s,photo2_name=%s,photo3_name=%s,photo4_name=%s,
               updated_at=CURRENT_TIMESTAMP
            WHERE id=%s
        """, (category, title, customer, product_name, incident_dt, location, summary, p[0], p[1], p[2], p[3], pn[0], pn[1], pn[2], pn[3], pid))
        conn.close(); return True, "更新しました"
    except Exception as e: return False, f"更新失敗: {e}"

def get_shared_posts(date_from=None, date_to=None, category=None, limit=100):
    try:
        conn = get_connection(); cur = conn.cursor()
        sql = "SELECT id,category,title,customer,product_name,incident_dt,location,summary,created_at FROM shared_posts WHERE 1=1"
        params = []
        if date_from: sql += " AND created_at::date>=%s"; params.append(date_from)
        if date_to: sql += " AND created_at::date<=%s"; params.append(date_to)
        if category and category != "全て": sql += " AND category=%s"; params.append(category)
        sql += f" ORDER BY created_at DESC LIMIT {limit}"
        cur.execute(sql, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_shared_post_by_id(pid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM shared_posts WHERE id=%s", (pid,))
        row = cur.fetchone(); conn.close()
        if not row: return None
        d = dict(row)
        for i in range(1, 5):
            k = f"photo{i}"
            if d.get(k): d[k] = bytes(d[k])
        return d
    except Exception: return None

def delete_shared_post(pid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM shared_posts WHERE id=%s", (pid,))
        conn.close(); return True, "共有情報を削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def get_share_members():
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM share_members WHERE is_active=1 ORDER BY sort_order, id")
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def save_share_member(last_name: str, sort_order: int = 99):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO share_members (last_name, sort_order) VALUES (%s, %s) ON CONFLICT DO NOTHING", (last_name.strip(), sort_order))
        conn.close(); return True, f"「{last_name}」を登録しました"
    except Exception as e: return False, f"登録失敗: {e}"

def delete_share_member(mid: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM share_members WHERE id=%s", (mid,))
        conn.close(); return True, "メンバーを削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def confirm_shared_post(post_id: int, member_name: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO share_confirmations (post_id, member_name) VALUES (%s, %s) ON CONFLICT DO NOTHING", (post_id, member_name))
        conn.close(); return True, f"「{member_name}」が確認済みとして記録しました"
    except Exception as e: return False, f"記録失敗: {e}"

def get_share_confirmations(post_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT member_name FROM share_confirmations WHERE post_id=%s ORDER BY confirmed_at", (post_id,))
        rows = cur.fetchall(); conn.close()
        return [r['member_name'] for r in rows]
    except Exception: return []

# ============================================================
#  インポート関数
# ============================================================
def import_ph_records(rows, created_by=0):
    ok_cnt, ng_cnt, errors = 0, 0, []
    for i, row in enumerate(rows, 1):
        try:
            ph = float(row.get("ph_value", 0))
            pname = str(row.get("product_name", "")).strip()
            if not pname: raise ValueError("製品名が空")
            is_dev = 0 if 10.5 <= ph <= 12.5 else 1
            conn = get_connection(); cur = conn.cursor()
            cur.execute(
                "INSERT INTO ph_records (record_date, record_time, product_name, ph_value, is_deviation, worker_name, note, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (str(row.get("record_date","")), str(row.get("record_time","")), pname, ph, is_dev, str(row.get("worker_name","")), str(row.get("note","")), created_by)
            )
            conn.close(); ok_cnt += 1
        except Exception as e: ng_cnt += 1; errors.append(f"行{i}: {e}")
    return ok_cnt, ng_cnt, errors

def import_bacteria_records(rows, created_by=0):
    ok_cnt, ng_cnt, errors = 0, 0, []
    for i, row in enumerate(rows, 1):
        try:
            pname = str(row.get("product_name","")).strip()
            iname = str(row.get("item_name","")).strip()
            if not pname or not iname: raise ValueError("製品名または項目名が空")
            conn = get_connection(); cur = conn.cursor()
            cur.execute("SELECT id FROM bacteria_items WHERE name=%s", (iname,))
            item_row = cur.fetchone(); item_id = item_row['id'] if item_row else 0
            cur.execute(
                "INSERT INTO bacteria_records (record_date, product_name, item_id, item_name, result_value, worker_name, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (str(row.get("record_date","")), pname, item_id, iname, str(row.get("result_value","")), str(row.get("worker_name","")), created_by)
            )
            conn.close(); ok_cnt += 1
        except Exception as e: ng_cnt += 1; errors.append(f"行{i}: {e}")
    return ok_cnt, ng_cnt, errors

def import_water_records(rows, created_by=0):
    ok_cnt, ng_cnt, errors = 0, 0, []
    for i, row in enumerate(rows, 1):
        try:
            dpd = float(row.get("dpd_value", 0))
            loc = str(row.get("location","")).strip()
            if not loc: raise ValueError("場所が空")
            is_dev = 0 if dpd >= 0.1 else 1
            conn = get_connection(); cur = conn.cursor()
            cur.execute(
                "INSERT INTO water_records (record_date, record_time, location, dpd_value, is_deviation, worker_name, note, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (str(row.get("record_date","")), str(row.get("record_time","")), loc, dpd, is_dev, str(row.get("worker_name","")), str(row.get("note","")), created_by)
            )
            conn.close(); ok_cnt += 1
        except Exception as e: ng_cnt += 1; errors.append(f"行{i}: {e}")
    return ok_cnt, ng_cnt, errors

def import_complaints(rows, created_by=0):
    ok_cnt, ng_cnt, errors = 0, 0, []
    for i, row in enumerate(rows, 1):
        try:
            cust = str(row.get("customer_name","")).strip()
            cont = str(row.get("content","")).strip()
            if not cust or not cont: raise ValueError("顧客名または内容が空")
            conn = get_connection(); cur = conn.cursor()
            cur.execute(
                "INSERT INTO complaints (receive_date, customer_name, product_name, category, content, response, status, assigned_to, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (str(row.get("receive_date","")), cust, str(row.get("product_name","")), str(row.get("category","その他")), cont, str(row.get("response","")), str(row.get("status","open")), str(row.get("assigned_to","")), created_by)
            )
            conn.close(); ok_cnt += 1
        except Exception as e: ng_cnt += 1; errors.append(f"行{i}: {e}")
    return ok_cnt, ng_cnt, errors

# ============================================================
#  殺菌工程記録
# ============================================================
def save_sterilization_record(mfg_date, start_time, end_time, result, author, min_temp1, max_temp1, avg_temp1, summary_rows, reviewer=""):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM sterilization_records WHERE mfg_date=%s AND start_time=%s AND end_time=%s", (mfg_date, start_time, end_time))
        cur.execute(
            "INSERT INTO sterilization_records (mfg_date, start_time, end_time, result, author, reviewer, min_temp1, max_temp1, avg_temp1, summary_json) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (mfg_date, start_time, end_time, result, author, reviewer, min_temp1, max_temp1, avg_temp1, json.dumps(summary_rows, ensure_ascii=False))
        )
        conn.close(); return True, "保存しました"
    except Exception as e: return False, f"保存失敗: {e}"

def get_sterilization_records(limit=800):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT id, mfg_date, start_time, end_time, result, author, reviewer, min_temp1, max_temp1, avg_temp1, created_at FROM sterilization_records ORDER BY mfg_date DESC, start_time DESC LIMIT %s", (limit,))
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_sterilization_detail(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM sterilization_records WHERE id=%s", (record_id,))
        row = cur.fetchone(); conn.close()
        if not row: return None
        d = dict(row)
        d["summary_rows"] = json.loads(d.get("summary_json") or "[]")
        return d
    except Exception: return None

def delete_sterilization_record(record_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM sterilization_records WHERE id=%s", (record_id,))
        conn.close(); return True, "削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def update_sterilization_reviewer(record_id: int, reviewer: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE sterilization_records SET reviewer=%s WHERE id=%s", (reviewer, record_id))
        conn.close(); return True, f"確認者「{reviewer}」を記録しました"
    except Exception as e: return False, f"更新失敗: {e}"

# ============================================================
#  発注管理
# ============================================================
def _next_po_number(cur) -> str:
    prefix = "PO-" + datetime.now().strftime("%Y%m") + "-"
    cur.execute("SELECT po_number FROM purchase_orders WHERE po_number LIKE %s ORDER BY po_number DESC LIMIT 1", (prefix + "%",))
    row = cur.fetchone()
    seq = int(row['po_number'].split("-")[-1]) + 1 if row else 1
    return f"{prefix}{seq:03d}"

def save_purchase_order(order_date, supplier, category, delivery_date, payment_terms, person_in_charge, items, status="発注中", note="", tax_rate=0.10, created_by="", po_id=None):
    try:
        conn = get_connection(); cur = conn.cursor()
        subtotal = round(sum(float(it.get("unit_price",0)) * float(it.get("quantity",1)) for it in items), 0)
        total    = round(subtotal * (1 + tax_rate), 0)
        
        if po_id:
            cur.execute(
                "UPDATE purchase_orders SET order_date=%s, supplier=%s, category=%s, delivery_date=%s, payment_terms=%s, person_in_charge=%s, status=%s, note=%s, subtotal=%s, tax_rate=%s, total=%s, updated_at=CURRENT_TIMESTAMP, created_by=%s WHERE id=%s",
                (order_date, supplier, category, delivery_date, payment_terms, person_in_charge, status, note, subtotal, tax_rate, total, created_by, po_id)
            )
            cur.execute("DELETE FROM purchase_order_items WHERE po_id=%s", (po_id,))
            new_id = po_id
            cur.execute("SELECT po_number FROM purchase_orders WHERE id=%s", (po_id,))
            po_num = cur.fetchone()['po_number']
        else:
            po_num = _next_po_number(cur)
            cur.execute(
                "INSERT INTO purchase_orders (po_number, order_date, supplier, category, delivery_date, payment_terms, person_in_charge, status, note, subtotal, tax_rate, total, created_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (po_num, order_date, supplier, category, delivery_date, payment_terms, person_in_charge, status, note, subtotal, tax_rate, total, created_by)
            )
            new_id = cur.fetchone()['id']

        for it in items:
            up, qt = float(it.get("unit_price",0)), float(it.get("quantity",1))
            cur.execute(
                "INSERT INTO purchase_order_items (po_id, item_name, description, unit_price, quantity, unit, subtotal) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (new_id, it.get("item_name",""), it.get("description",""), up, qt, it.get("unit","個"), round(up*qt, 0))
            )
        conn.close(); return True, f"発注書 {po_num} を保存しました", new_id
    except Exception as e: return False, f"保存失敗: {e}", -1

def get_purchase_orders(status=None, limit=500):
    try:
        conn = get_connection(); cur = conn.cursor()
        q = "SELECT * FROM purchase_orders"
        params = []
        if status: q += " WHERE status=%s"; params.append(status)
        q += f" ORDER BY order_date DESC, po_number DESC LIMIT {limit}"
        cur.execute(q, params); rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

def get_purchase_order_detail(po_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM purchase_orders WHERE id=%s", (po_id,))
        po = cur.fetchone()
        if not po: return None
        d = dict(po)
        cur.execute("SELECT * FROM purchase_order_items WHERE po_id=%s ORDER BY id", (po_id,))
        d["items"] = _rows(cur.fetchall())
        cur.execute("SELECT * FROM po_issue_history WHERE po_id=%s ORDER BY issued_at DESC", (po_id,))
        d["history"] = _rows(cur.fetchall())
        conn.close(); return d
    except Exception: return None

def record_po_issue(po_id: int, issued_by: str, fmt: str = "PDF"):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO po_issue_history (po_id, issued_by, format) VALUES (%s, %s, %s)", (po_id, issued_by, fmt))
        cur.execute("UPDATE purchase_orders SET issued_at=CURRENT_TIMESTAMP, status='発注済' WHERE id=%s AND status='発注中'", (po_id,))
        conn.close(); return True
    except Exception: return False

def delete_purchase_order(po_id: int):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("DELETE FROM purchase_order_items WHERE po_id=%s", (po_id,))
        cur.execute("DELETE FROM po_issue_history WHERE po_id=%s", (po_id,))
        cur.execute("DELETE FROM purchase_orders WHERE id=%s", (po_id,))
        conn.close(); return True, "削除しました"
    except Exception as e: return False, f"削除失敗: {e}"

def update_po_status(po_id: int, status: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("UPDATE purchase_orders SET status=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s", (status, po_id))
        conn.close(); return True
    except Exception: return False

def get_po_suppliers():
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT DISTINCT supplier FROM purchase_orders ORDER BY supplier")
        rows = cur.fetchall(); conn.close()
        return [r['supplier'] for r in rows]
    except Exception: return []

# ============================================================
#  日報コメント
# ============================================================
def add_daily_comment(record_date, author, comment, role="staff"):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("INSERT INTO daily_report_comments (record_date, author, role, comment) VALUES (%s, %s, %s, %s)",
                    (record_date, author, role, comment.strip()))
        conn.close(); return True, "コメントを追加しました"
    except Exception as e: return False, f"追加失敗: {e}"

def get_daily_comments(record_date: str):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT * FROM daily_report_comments WHERE record_date=%s ORDER BY created_at ASC", (record_date,))
        rows = cur.fetchall(); conn.close()
        return _rows(rows)
    except Exception: return []

# ============================================================
#  日報コメント（追加機能）
# ============================================================
def add_daily_comment(record_date: str, author: str, comment: str, role: str = "staff"):
    """日報へのコメント・申し送りを保存"""
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO daily_report_comments (record_date, author, role, comment) VALUES (%s, %s, %s, %s)",
            (record_date, author, role, comment.strip())
        )
        conn.close()
        return True, "コメントを追加しました"
    except Exception as e:
        return False, f"コメント保存失敗: {e}"

def get_daily_comments(record_date: str) -> list[dict]:
    """指定日の日報コメント一覧を取得"""
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM daily_report_comments WHERE record_date=%s ORDER BY created_at ASC",
            (record_date,)
        )
        rows = cur.fetchall()
        conn.close()
        return _rows(rows)
    except Exception:
        return []