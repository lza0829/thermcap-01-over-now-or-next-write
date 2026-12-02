from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        '''
        CREATE TABLE IF NOT EXISTS boards (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          active TEXT NOT NULL DEFAULT '否'
        );
        CREATE TABLE IF NOT EXISTS probes (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          name TEXT NOT NULL,
          celsius REAL NOT NULL,
          alive TEXT NOT NULL DEFAULT '是',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tier_state (
          board_id INTEGER PRIMARY KEY,
          tier TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS budget (
          board_id INTEGER PRIMARY KEY,
          points_left INTEGER NOT NULL,
          points_cap INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cool_state (
          board_id INTEGER PRIMARY KEY,
          remain_sec INTEGER NOT NULL,
          forced TEXT NOT NULL DEFAULT '否',
          fan TEXT NOT NULL DEFAULT '怠速'
        );
        CREATE TABLE IF NOT EXISTS rules (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          up_celsius REAL NOT NULL,
          down_celsius REAL NOT NULL,
          cool_seconds INTEGER NOT NULL,
          write_cost INTEGER NOT NULL,
          frozen TEXT NOT NULL DEFAULT '否'
        );
        CREATE TABLE IF NOT EXISTS write_log (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          result TEXT NOT NULL,
          tier_seen TEXT NOT NULL,
          budget_after INTEGER,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS load_log (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          action TEXT NOT NULL,
          delta_c REAL NOT NULL,
          result TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inflight (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          payload TEXT NOT NULL,
          state TEXT NOT NULL,
          tier_at_start TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          board_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS store_kv (
          board_id INTEGER NOT NULL,
          key TEXT NOT NULL,
          value TEXT NOT NULL,
          PRIMARY KEY(board_id, key)
        );
        CREATE TABLE IF NOT EXISTS thermal_snapshot (
          board_id INTEGER PRIMARY KEY,
          window_no INTEGER NOT NULL DEFAULT 0,
          max_c REAL NOT NULL DEFAULT 0,
          tier TEXT NOT NULL DEFAULT '全速',
          over TEXT NOT NULL DEFAULT '否',
          policy TEXT NOT NULL DEFAULT '过阈当下',
          at TEXT NOT NULL DEFAULT ''
        );
        '''
    )
    # 旧库升级：保留原有列，只补新列。
    _ensure_column(conn, "write_log", "max_seen", "REAL")
    _ensure_column(conn, "write_log", "window_no", "INTEGER")
    _ensure_column(conn, "events", "window_no", "INTEGER")
    _ensure_column(conn, "inflight", "window_no", "INTEGER")
    _ensure_column(conn, "inflight", "max_at_start", "REAL")
    _ensure_column(conn, "inflight", "probes_at_start", "TEXT")
    _ensure_column(conn, "inflight", "budget_at_start", "INTEGER")
    _ensure_column(conn, "inflight", "store_at_start", "TEXT")
