"""SQLite storage for registered Entropy users and default-model usage.

One row per user, looked up by the unified `ent-` key (stored hashed).
Available models live on the user row, attached to their email/keys —
there is no global model list anymore.

Demo-stage note: provider keys are stored in plain text in this local DB.
Encrypt them / move to a real backend before any public deployment.
"""

import hashlib
import json
import sqlite3
from pathlib import Path

# Repo root (parent of this package) — same location as before the package move.
DB_PATH = Path(__file__).resolve().parent.parent / "entropy.db"


def _hash_key(ent_key):
    return hashlib.sha256(ent_key.encode()).hexdigest()


def _connect(db_path=None):
    conn = sqlite3.connect(str(db_path or DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=None):
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                ent_key_hash TEXT PRIMARY KEY,
                email TEXT,
                provider TEXT,
                provider_api_key TEXT,
                tavily_api_key TEXT,
                groq_api_key TEXT,
                available_models TEXT,
                byok_models TEXT,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ent_key_hash TEXT,
                model TEXT,
                provider TEXT,
                kind TEXT,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                created_at TEXT
            )
            """
        )
        # Migrate pre-existing DBs (usage table created before these columns).
        existing = {
            row["name"] for row in conn.execute("PRAGMA table_info(usage)")
        }
        for column, ddl in (
            ("provider", "ALTER TABLE usage ADD COLUMN provider TEXT"),
            ("kind", "ALTER TABLE usage ADD COLUMN kind TEXT"),
            ("prompt_tokens",
             "ALTER TABLE usage ADD COLUMN prompt_tokens INTEGER DEFAULT 0"),
            ("completion_tokens",
             "ALTER TABLE usage ADD COLUMN completion_tokens INTEGER DEFAULT 0"),
        ):
            if column not in existing:
                conn.execute(ddl)


def save_user(user, db_path=None):
    """Insert a user dict (see entropy.key_manager.Key_Manager for the shape)."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO users (
                ent_key_hash, email, provider, provider_api_key,
                tavily_api_key, groq_api_key, available_models, byok_models,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
            """,
            (
                _hash_key(user["entropy_unified_key"]),
                user.get("email"),
                user.get("provider"),
                user.get("provider_api_key"),
                user.get("tavily_api_key"),
                user.get("groq_api_key"),
                json.dumps(user.get("available_models", [])),
                json.dumps(user.get("byok_models", [])),
                # created_at filled by SQL default expression below if NULL
            ),
        )


def get_user(ent_key, db_path=None):
    """Return the user row for an `ent-` key as a dict, or None."""
    if not ent_key:
        return None
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE ent_key_hash = ?",
            (_hash_key(ent_key),),
        ).fetchone()
    if row is None:
        return None
    user = dict(row)
    user["available_models"] = json.loads(user["available_models"] or "[]")
    user["byok_models"] = json.loads(user["byok_models"] or "[]")
    return user


def record_usage(ent_key, model, db_path=None, prompt_tokens=0,
                 completion_tokens=0, kind="byok", provider=None):
    """Log one successful call (usage/cost basis + rate-limit counting).

    kind is "default" for Entropy's built-in models, "byok" otherwise.
    Token counts are the cost basis; per-provider pricing is not assumed.
    """
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO usage (ent_key_hash, model, provider, kind, "
            "prompt_tokens, completion_tokens, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, datetime('now'))",
            (_hash_key(ent_key), model, provider, kind,
             int(prompt_tokens or 0), int(completion_tokens or 0)),
        )


def count_usage(ent_key, model, since_iso, db_path=None, kind=None):
    """Count calls for this user since a DB-format timestamp.

    model=None counts all models (daily quota); kind="default" counts
    only built-in default-model calls (per-model rate limits).
    """
    init_db(db_path)
    clauses = ["ent_key_hash = ?", "created_at >= ?"]
    params = [_hash_key(ent_key), since_iso]
    if model is not None:
        clauses.append("model = ?")
        params.append(model)
    if kind is not None:
        clauses.append("kind = ?")
        params.append(kind)
    with _connect(db_path) as conn:
        row = conn.execute(
            f"SELECT COUNT(*) AS n FROM usage WHERE {' AND '.join(clauses)}",
            params,
        ).fetchone()
    return row["n"]


def usage_summary(ent_key, db_path=None):
    """Aggregate usage for one ent- key (feeds GET /usage)."""
    init_db(db_path)
    with _connect(db_path) as conn:
        totals = conn.execute(
            "SELECT COUNT(*) AS requests, "
            "COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
            "COALESCE(SUM(completion_tokens), 0) AS completion_tokens "
            "FROM usage WHERE ent_key_hash = ?",
            (_hash_key(ent_key),),
        ).fetchone()
        by_model = conn.execute(
            "SELECT model, COUNT(*) AS requests, "
            "COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens, "
            "COALESCE(SUM(completion_tokens), 0) AS completion_tokens "
            "FROM usage WHERE ent_key_hash = ? GROUP BY model ORDER BY model",
            (_hash_key(ent_key),),
        ).fetchall()
    return {
        "requests": totals["requests"],
        "prompt_tokens": totals["prompt_tokens"],
        "completion_tokens": totals["completion_tokens"],
        "total_tokens": totals["prompt_tokens"] + totals["completion_tokens"],
        "by_model": [dict(row) for row in by_model],
    }
