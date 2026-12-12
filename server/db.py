"""SQLite user store."""
import sqlite3
import threading
import time

PLANS = ("free", "pro", "elite")


class DB:
    def __init__(self, path: str):
        self.lock = threading.Lock()
        self.cx = sqlite3.connect(path, check_same_thread=False)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, phone TEXT,
            pw_hash TEXT NOT NULL, plan TEXT NOT NULL DEFAULT 'free', is_admin INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL)""")
        self.cx.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.cx.commit()

    def get_setting(self, key, default=None):
        with self.lock:
            r = self.cx.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return r["value"] if r else default

    def set_setting(self, key, value):
        with self.lock:
            self.cx.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, str(value)))
            self.cx.commit()

    def create_user(self, email, name, phone, pw_hash, plan="free", is_admin=False):
        if plan not in PLANS:
            raise ValueError(f"plan must be one of {PLANS}")
        with self.lock:
            cur = self.cx.execute(
                "INSERT INTO users(email,name,phone,pw_hash,plan,is_admin,created_at) VALUES(?,?,?,?,?,?,?)",
                (email.lower().strip(), name.strip(), phone, pw_hash, plan, int(is_admin), int(time.time())))
            self.cx.commit()
            return cur.lastrowid

    def by_email(self, email):
        with self.lock:
            return self.cx.execute("SELECT * FROM users WHERE email=?", (email.lower().strip(),)).fetchone()

    def by_id(self, uid):
        with self.lock:
            return self.cx.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

    def set_plan(self, email, plan, is_admin=None):
        if plan not in PLANS:
            raise ValueError(f"plan must be one of {PLANS}")
        with self.lock:
            if is_admin is None:
                n = self.cx.execute("UPDATE users SET plan=? WHERE email=?", (plan, email.lower())).rowcount
            else:
                n = self.cx.execute("UPDATE users SET plan=?, is_admin=? WHERE email=?",
                                    (plan, int(is_admin), email.lower())).rowcount
            self.cx.commit()
            return n

    def set_password(self, email, pw_hash):
        with self.lock:
            n = self.cx.execute("UPDATE users SET pw_hash=? WHERE email=?", (pw_hash, email.lower())).rowcount
            self.cx.commit()
            return n

    def all(self):
        with self.lock:
            return self.cx.execute("SELECT id,email,name,plan,is_admin,created_at FROM users ORDER BY id").fetchall()
