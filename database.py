import os
import time
import psycopg2
from psycopg2 import pool

# ══════════════════════════════════════════
#  ⚙️  D A T A B A S E   S E T U P
# ══════════════════════════════════════════
DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

try:
    db_pool = psycopg2.pool.SimpleConnectionPool(1, 20, DATABASE_URL, sslmode="require")
    print("✅ DB pool created")
except Exception as e:
    print(f"❌ DB pool error: {e}")
    db_pool = None


def get_conn():
    if not db_pool:
        print("❌ get_conn: db_pool is None")
        return None
    try:
        return db_pool.getconn()
    except Exception as e:
        print(f"❌ get_conn: {e}")
        return None


def release(conn):
    if db_pool and conn:
        db_pool.putconn(conn)


def setup_db():
    conn = get_conn()
    if not conn:
        return
    cur = None
    try:
        cur = conn.cursor()

        # Users
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id          BIGINT  PRIMARY KEY,
                credits     INTEGER DEFAULT 0,
                daily_used  INTEGER DEFAULT 0,
                daily_reset BIGINT  DEFAULT 0,
                is_banned   INTEGER DEFAULT 0,
                refer_count INTEGER DEFAULT 0,
                referred_by BIGINT  DEFAULT NULL,
                username    TEXT    DEFAULT NULL,
                first_name  TEXT    DEFAULT NULL
            )
        """)

        # Promo codes
        cur.execute("""
            CREATE TABLE IF NOT EXISTS codes (
                code    TEXT    PRIMARY KEY,
                value   INTEGER,
                used    INTEGER DEFAULT 0,
                expiry  BIGINT  DEFAULT NULL
            )
        """)

        # Privacy lock — stealth mode
        cur.execute("""
            CREATE TABLE IF NOT EXISTS locked_data (
                query_text TEXT PRIMARY KEY
            )
        """)

        # Search audit log
        cur.execute("""
            CREATE TABLE IF NOT EXISTS search_logs (
                id         SERIAL    PRIMARY KEY,
                uid        BIGINT,
                query      TEXT,
                mode       TEXT,
                time_stamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Add new columns if upgrading existing DB
        for col_def in [
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT DEFAULT NULL",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name TEXT DEFAULT NULL",
            "ALTER TABLE codes ADD COLUMN IF NOT EXISTS expiry BIGINT DEFAULT NULL",
        ]:
            try:
                cur.execute(col_def)
            except Exception:
                pass
        conn.commit()
        print("✅ All tables ready")
    except Exception as e:
        print(f"❌ setup_db: {e}")
        conn.rollback()
    finally:
        if cur:
            cur.close()
        release(conn)


# ══════════════════════════════════════════
#  👥  U S E R   F U N C T I O N S
# ══════════════════════════════════════════

def get_user(uid):
    conn = get_conn()
    if not conn:
        return None
    cur = None
    try:
        cur = conn.cursor()
        now = int(time.time())

        cur.execute(
            "SELECT id, credits, daily_used, daily_reset, is_banned, refer_count FROM users WHERE id=%s",
            (uid,)
        )
        user = cur.fetchone()

        if not user:
            reset_ts = now + 86400
            cur.execute(
                "INSERT INTO users (id, credits, daily_used, daily_reset) VALUES (%s, 0, 0, %s) ON CONFLICT (id) DO NOTHING",
                (uid, reset_ts)
            )
            conn.commit()
            cur.execute(
                "SELECT id, credits, daily_used, daily_reset, is_banned, refer_count FROM users WHERE id=%s",
                (uid,)
            )
            user = cur.fetchone()
            return user

        # Auto daily reset
        if now > user[3]:
            cur.execute(
                "UPDATE users SET daily_used=0, daily_reset=%s WHERE id=%s",
                (now + 86400, uid)
            )
            conn.commit()
            cur.execute(
                "SELECT id, credits, daily_used, daily_reset, is_banned, refer_count FROM users WHERE id=%s",
                (uid,)
            )
            user = cur.fetchone()

        return user
    except Exception as e:
        print(f"❌ get_user: {e}")
        conn.rollback()
        return None
    finally:
        if cur:
            cur.close()
        release(conn)


def update_user(uid, field, value):
    """Safe update — only whitelisted fields."""
    allowed = ["credits", "daily_used", "is_banned", "daily_reset"]
    if field not in allowed:
        print(f"❌ update_user: field '{field}' blocked")
        return False
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute(f"UPDATE users SET {field}=%s WHERE id=%s", (value, uid))
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ update_user: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def add_credits_to_user(uid, amount):
    """Add credits to specific user. Creates user if not exists. Returns new balance."""
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO users (id, credits, daily_used, daily_reset) VALUES (%s, 0, 0, %s) ON CONFLICT (id) DO NOTHING",
            (uid, int(time.time()) + 86400)
        )
        cur.execute(
            "UPDATE users SET credits = credits + %s WHERE id=%s RETURNING credits",
            (amount, uid)
        )
        result = cur.fetchone()
        conn.commit()
        return result[0] if result else False
    except Exception as e:
        print(f"❌ add_credits_to_user: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def add_referral(new_uid, ref_id):
    """Register referral. Gives referrer +2 credits. Returns False if already referred."""
    if str(new_uid) == str(ref_id):
        return False
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE id=%s", (new_uid,))
        if cur.fetchone():
            return False   # Already exists — old user
        cur.execute("SELECT id FROM users WHERE id=%s", (ref_id,))
        if not cur.fetchone():
            return False   # Referrer doesn't exist
        cur.execute(
            "UPDATE users SET credits=credits+2, refer_count=refer_count+1 WHERE id=%s",
            (ref_id,)
        )
        reset_ts = int(time.time()) + 86400
        cur.execute(
            "INSERT INTO users (id, credits, daily_used, daily_reset, referred_by) VALUES (%s, 0, 0, %s, %s)",
            (new_uid, reset_ts, ref_id)
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ add_referral: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def redeem_code(uid, code_text):
    """
    Redeem promo code.
    Returns: int (credits) | -1 (already used) | None (invalid)
    """
    conn = get_conn()
    if not conn:
        return None
    try:
        cur = conn.cursor()
        cur.execute("SELECT value, used, expiry FROM codes WHERE code=%s FOR UPDATE", (code_text,))
        row = cur.fetchone()
        if not row:
            return None
        if row[1] == 1:
            return -1
        # Expiry check
        if row[2] is not None and int(time.time()) > row[2]:
            conn.rollback()
            return -2  # Expired
        cur.execute("UPDATE codes SET used=1 WHERE code=%s", (code_text,))
        cur.execute("UPDATE users SET credits=credits+%s WHERE id=%s", (row[0], uid))
        conn.commit()
        return row[0]
    except Exception as e:
        print(f"❌ redeem_code: {e}")
        conn.rollback()
        return None
    finally:
        if cur:
            cur.close()
        release(conn)


def give_all_credits(amount):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("UPDATE users SET credits=credits+%s", (amount,))
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ give_all_credits: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def is_banned(uid):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("SELECT is_banned FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
        return row is not None and row[0] == 1
    except Exception as e:
        print(f"❌ is_banned: {e}")
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def ban_user(uid):
    return update_user(uid, "is_banned", 1)


def unban_user(uid):
    return update_user(uid, "is_banned", 0)


def get_all_users():
    conn = get_conn()
    if not conn:
        return []
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users")
        return cur.fetchall()
    except Exception as e:
        print(f"❌ get_all_users: {e}")
        return []
    finally:
        if cur:
            cur.close()
        release(conn)


def get_all_users_detail():
    """Returns all users with id, username, first_name, credits, is_banned, refer_count"""
    conn = get_conn()
    if not conn:
        return []
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, username, first_name, credits, is_banned, refer_count "
            "FROM users ORDER BY id ASC"
        )
        return cur.fetchall()
    except Exception as e:
        print(f"❌ get_all_users_detail: {e}")
        return []
    finally:
        if cur:
            cur.close()
        release(conn)


def update_user_info(uid, username, first_name):
    """Save/update username and first_name when user interacts with bot"""
    conn = get_conn()
    if not conn:
        return
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET username=%s, first_name=%s WHERE id=%s",
            (username, first_name, uid)
        )
        conn.commit()
    except Exception as e:
        print(f"❌ update_user_info: {e}")
        conn.rollback()
    finally:
        if cur:
            cur.close()
        release(conn)


def create_code(code, value, expiry=None):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO codes (code, value, used, expiry) VALUES (%s, %s, 0, %s) ON CONFLICT (code) DO NOTHING",
            (code, value, expiry)
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception as e:
        print(f"❌ create_code: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


# ══════════════════════════════════════════
#  🔒  P R I V A C Y   L O C K
# ══════════════════════════════════════════

def is_query_locked(query_text):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM locked_data WHERE query_text=%s", (str(query_text).strip(),))
        return cur.fetchone() is not None
    except Exception as e:
        print(f"❌ is_query_locked: {e}")
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def add_lock(query_text):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO locked_data (query_text) VALUES (%s) ON CONFLICT DO NOTHING",
            (str(query_text).strip(),)
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ add_lock: {e}")
        conn.rollback()
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def remove_lock(query_text):
    conn = get_conn()
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM locked_data WHERE query_text=%s", (str(query_text).strip(),))
        conn.commit()
        return cur.rowcount > 0
    except Exception as e:
        print(f"❌ remove_lock: {e}")
        return False
    finally:
        if cur:
            cur.close()
        release(conn)


def get_locked_list():
    conn = get_conn()
    if not conn:
        return []
    try:
        cur = conn.cursor()
        cur.execute("SELECT query_text FROM locked_data ORDER BY query_text")
        return [row[0] for row in cur.fetchall()]
    except Exception as e:
        print(f"❌ get_locked_list: {e}")
        return []
    finally:
        if cur:
            cur.close()
        release(conn)


# ══════════════════════════════════════════
#  🕵️  S E A R C H   L O G S
# ══════════════════════════════════════════

def log_search(uid, query, mode):
    conn = get_conn()
    if not conn:
        return
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO search_logs (uid, query, mode) VALUES (%s, %s, %s)",
            (uid, str(query), mode)
        )
        conn.commit()
    except Exception as e:
        print(f"❌ log_search: {e}")
        conn.rollback()
    finally:
        if cur:
            cur.close()
        release(conn)


def get_today_search_count():
    """Aaj ke din ki total searches count karo."""
    conn = get_conn()
    if not conn:
        return 0
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM search_logs WHERE time_stamp >= CURRENT_DATE"
        )
        row = cur.fetchone()
        return row[0] if row else 0
    except Exception as e:
        print(f"❌ get_today_search_count: {e}")
        return 0
    finally:
        if cur:
            cur.close()
        release(conn)


def get_user_history(uid, limit=50):
    conn = get_conn()
    if not conn:
        return []
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT query, mode, time_stamp FROM search_logs WHERE uid=%s ORDER BY time_stamp DESC LIMIT %s",
            (uid, limit)
        )
        return cur.fetchall()
    except Exception as e:
        print(f"❌ get_user_history: {e}")
        return []
    finally:
        if cur:
            cur.close()
        release(conn)
