import sqlite3
import threading

from .settings import now

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy TEXT, idx TEXT, side TEXT, exchange TEXT, symbol TEXT, token INTEGER,
  expiry TEXT, qty INTEGER, entry_trigger REAL, sl_trigger REAL,
  status TEXT,                -- PENDING | OPEN | EXITING | CLOSED | CANCELLED
  entry_order_id TEXT, entry_price REAL,
  sl_order_id TEXT, sl_placed_on TEXT,
  exit_order_id TEXT, exit_price REAL, exit_reason TEXT,
  opened_on TEXT, closed_on TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, level TEXT, msg TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS paper_orders(
  id INTEGER PRIMARY KEY AUTOINCREMENT, exchange TEXT, symbol TEXT, side TEXT, qty INTEGER,
  order_type TEXT, price REAL, trigger REAL, status TEXT, avg REAL, created_on TEXT, msg TEXT
);
"""


class DB:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def x(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).lastrowid

    def get(self, key, default=None):
        r = self.q("SELECT value FROM kv WHERE key=?", (key,))
        return r[0]["value"] if r else default

    def set(self, key, value):
        self.x("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, None if value is None else str(value)))

    def log(self, level, msg):
        self.x("INSERT INTO events(ts,level,msg) VALUES(?,?,?)", (now().strftime("%Y-%m-%d %H:%M:%S"), level, msg))

    def update_pos(self, pid, **f):
        cols = ",".join(f"{k}=?" for k in f)
        self.x(f"UPDATE positions SET {cols} WHERE id=?", (*f.values(), pid))

    def positions(self, statuses=None):
        if statuses:
            ph = ",".join("?" * len(statuses))
            return self.q(f"SELECT * FROM positions WHERE status IN ({ph}) ORDER BY id", tuple(statuses))
        return self.q("SELECT * FROM positions ORDER BY id DESC LIMIT 200")
