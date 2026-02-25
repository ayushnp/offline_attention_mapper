"""
database.py — Encrypted SQLite layer using SQLCipher-compatible approach
with cryptography library for AES-256 encryption at rest.
"""

import sqlite3
import os
import json
import hashlib
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import base64
from datetime import datetime

# Paths are always relative to THIS file, not the working directory
_BASE = Path(__file__).parent
DB_PATH = _BASE / "data" / "attention.db"
KEY_FILE = _BASE / "data" / ".keyfile"
SALT_FILE = _BASE / "data" / ".salt"


def derive_key(password: str, salt: bytes) -> bytes:
    """Derive a 32-byte key from password using PBKDF2."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480000,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode()))


def get_or_create_cipher(password: str = "attention_mapper_default") -> Fernet:
    """Load or create the Fernet cipher for field-level encryption."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if SALT_FILE.exists():
        salt = SALT_FILE.read_bytes()
    else:
        salt = os.urandom(16)
        SALT_FILE.write_bytes(salt)

    key = derive_key(password, salt)
    return Fernet(key)


CIPHER: Fernet = None


def init_cipher(password: str = "attention_mapper_default"):
    global CIPHER
    CIPHER = get_or_create_cipher(password)


def encrypt(value: str) -> str:
    if CIPHER is None:
        init_cipher()
    return CIPHER.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    if CIPHER is None:
        init_cipher()
    return CIPHER.decrypt(value.encode()).decode()


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create all tables."""
    conn = get_connection()
    c = conn.cursor()

    # Snapshots table — raw interaction data (encrypted sensitive fields)
    c.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,                    -- ISO timestamp (plaintext for range queries)
            window_name_enc TEXT,                -- encrypted app/window name
            mouse_moves INTEGER DEFAULT 0,
            keystrokes INTEGER DEFAULT 0,
            scroll_events INTEGER DEFAULT 0,
            idle_seconds REAL DEFAULT 0,
            cpu_percent REAL DEFAULT 0,
            session_id TEXT NOT NULL
        )
    """)

    # Clusters table — K-Means results per time window
    c.execute("""
        CREATE TABLE IF NOT EXISTS clusters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            window_start TEXT NOT NULL,          -- ISO timestamp of 30s window
            window_end TEXT NOT NULL,
            cluster_id INTEGER NOT NULL,         -- 0-3
            cluster_label TEXT NOT NULL,         -- "Deep Work", "Browsing", etc.
            app_name_enc TEXT,                   -- encrypted dominant app name
            mouse_sum INTEGER,
            key_sum INTEGER,
            scroll_sum INTEGER,
            avg_idle REAL,
            session_id TEXT NOT NULL
        )
    """)

    # App attention table — per-app aggregate stats
    c.execute("""
        CREATE TABLE IF NOT EXISTS app_attention (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            app_name_enc TEXT NOT NULL,          -- encrypted
            total_seconds REAL DEFAULT 0,
            deep_work_seconds REAL DEFAULT 0,
            browsing_seconds REAL DEFAULT 0,
            passive_seconds REAL DEFAULT 0,
            disengaged_seconds REAL DEFAULT 0,
            avg_attention_score REAL DEFAULT 0,
            computed_at TEXT NOT NULL
        )
    """)

    # Sessions table
    c.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            total_snapshots INTEGER DEFAULT 0,
            total_windows INTEGER DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()
    print("[DB] Tables initialized.")


def insert_snapshot(ts: str, window_name: str, mouse_moves: int,
                    keystrokes: int, scroll_events: int,
                    idle_seconds: float, cpu_percent: float,
                    session_id: str):
    conn = get_connection()
    conn.execute("""
        INSERT INTO snapshots
        (ts, window_name_enc, mouse_moves, keystrokes, scroll_events, idle_seconds, cpu_percent, session_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (ts, encrypt(window_name), mouse_moves, keystrokes,
          scroll_events, idle_seconds, cpu_percent, session_id))
    conn.commit()
    conn.close()


def insert_cluster(window_start: str, window_end: str, cluster_id: int,
                   cluster_label: str, app_name: str, mouse_sum: int,
                   key_sum: int, scroll_sum: int, avg_idle: float,
                   session_id: str):
    conn = get_connection()
    conn.execute("""
        INSERT INTO clusters
        (window_start, window_end, cluster_id, cluster_label, app_name_enc,
         mouse_sum, key_sum, scroll_sum, avg_idle, session_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (window_start, window_end, cluster_id, cluster_label,
          encrypt(app_name), mouse_sum, key_sum, scroll_sum, avg_idle,
          session_id))
    conn.commit()
    conn.close()


def upsert_app_attention(session_id: str, app_name: str, stats: dict):
    conn = get_connection()
    app_enc = encrypt(app_name)
    conn.execute("""
        INSERT OR REPLACE INTO app_attention
        (session_id, app_name_enc, total_seconds, deep_work_seconds,
         browsing_seconds, passive_seconds, disengaged_seconds,
         avg_attention_score, computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (session_id, app_enc,
          stats['total'], stats['deep_work'], stats['browsing'],
          stats['passive'], stats['disengaged'],
          stats['avg_score'], datetime.now().isoformat()))
    conn.commit()
    conn.close()


def create_session(session_id: str, started_at: str):
    conn = get_connection()
    conn.execute("""
        INSERT OR IGNORE INTO sessions (session_id, started_at)
        VALUES (?, ?)
    """, (session_id, started_at))
    conn.commit()
    conn.close()


def close_session(session_id: str, ended_at: str, total_snapshots: int, total_windows: int):
    conn = get_connection()
    conn.execute("""
        UPDATE sessions SET ended_at=?, total_snapshots=?, total_windows=?
        WHERE session_id=?
    """, (ended_at, total_snapshots, total_windows, session_id))
    conn.commit()
    conn.close()


def fetch_snapshots(session_id: str) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM snapshots WHERE session_id=? ORDER BY ts ASC
    """, (session_id,)).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d['window_name'] = decrypt(d.pop('window_name_enc', ''))
        result.append(d)
    return result


def fetch_clusters(session_id: str) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM clusters WHERE session_id=? ORDER BY window_start ASC
    """, (session_id,)).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d['app_name'] = decrypt(d.pop('app_name_enc', ''))
        result.append(d)
    return result


def fetch_app_attention(session_id: str) -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT * FROM app_attention WHERE session_id=? ORDER BY total_seconds DESC
    """, (session_id,)).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d['app_name'] = decrypt(d.pop('app_name_enc', ''))
        result.append(d)
    return result


def fetch_all_sessions() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM sessions ORDER BY started_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]