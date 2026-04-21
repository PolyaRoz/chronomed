import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("CHRONOMED_DB", BASE_DIR / ".runtime" / "chronomed_app.db"))


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        _migrate_legacy_diary_schema(conn)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT,
                password_hash TEXT,
                password_salt TEXT,
                name TEXT NOT NULL,
                condition TEXT NOT NULL,
                age INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            );
            """
        )
        _ensure_user_columns(conn)
        conn.executescript(
            """

            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email
                ON users(lower(email))
                WHERE email IS NOT NULL;

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user
                ON sessions(user_id);

            CREATE TABLE IF NOT EXISTS health_profiles (
                user_id INTEGER PRIMARY KEY,
                sex TEXT,
                height_cm INTEGER,
                weight_kg REAL,
                city TEXT,
                doctor_name TEXT,
                updated_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS medications (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                dosage TEXT,
                schedule TEXT,
                active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS diary_entries (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                content TEXT NOT NULL,
                pain_level INTEGER NOT NULL CHECK (pain_level BETWEEN 0 AND 10),
                mood INTEGER NOT NULL CHECK (mood BETWEEN 1 AND 5),
                energy INTEGER NOT NULL CHECK (energy BETWEEN 1 AND 5),
                sleep_hours REAL,
                medication_taken INTEGER DEFAULT 0,
                triggers TEXT DEFAULT '',
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE INDEX IF NOT EXISTS idx_diary_entries_user_created
                ON diary_entries(user_id, created_at DESC);
            """
        )


def row_to_dict(row):
    return dict(row) if row is not None else None


def _ensure_user_columns(conn):
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(users)").fetchall()
    }
    additions = {
        "email": "ALTER TABLE users ADD COLUMN email TEXT",
        "password_hash": "ALTER TABLE users ADD COLUMN password_hash TEXT",
        "password_salt": "ALTER TABLE users ADD COLUMN password_salt TEXT",
    }
    for column, statement in additions.items():
        if column not in columns:
            conn.execute(statement)


def _migrate_legacy_diary_schema(conn):
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'diary_entries'"
    ).fetchone()
    if table is None:
        return

    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(diary_entries)").fetchall()
    }
    desired = {
        "id",
        "user_id",
        "created_at",
        "content",
        "pain_level",
        "mood",
        "energy",
        "sleep_hours",
        "medication_taken",
        "triggers",
    }
    if desired.issubset(columns):
        return

    conn.execute("ALTER TABLE diary_entries RENAME TO diary_entries_legacy")
    conn.executescript(
        """
        CREATE TABLE diary_entries (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT DEFAULT (datetime('now')),
            content TEXT NOT NULL,
            pain_level INTEGER NOT NULL CHECK (pain_level BETWEEN 0 AND 10),
            mood INTEGER NOT NULL CHECK (mood BETWEEN 1 AND 5),
            energy INTEGER NOT NULL CHECK (energy BETWEEN 1 AND 5),
            sleep_hours REAL,
            medication_taken INTEGER DEFAULT 0,
            triggers TEXT DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """
    )

    legacy_rows = conn.execute("SELECT * FROM diary_entries_legacy").fetchall()
    for row in legacy_rows:
        data = dict(row)
        conn.execute(
            """
            INSERT INTO diary_entries (
                id, user_id, created_at, content, pain_level, mood,
                energy, sleep_hours, medication_taken, triggers
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("id"),
                data.get("user_id", 1),
                data.get("created_at"),
                data.get("content", ""),
                data.get("pain_level") if data.get("pain_level") is not None else 0,
                data.get("mood") if data.get("mood") is not None else 3,
                data.get("energy") if data.get("energy") is not None else 3,
                data.get("sleep_hours"),
                data.get("medication_taken", 0),
                data.get("triggers", ""),
            ),
        )
    conn.execute("DROP TABLE diary_entries_legacy")
