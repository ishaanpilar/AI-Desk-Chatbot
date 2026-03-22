"""
memory_db.py — SQLite-backed key-value store and fact memory for Mauvi Bot.

API:
    memory = MemoryDB()
    memory.set("home_city", "Bangalore")
    memory.get("home_city")              # → "Bangalore"
    memory.remember_fact("Priya's number is +91-98765-43210")
    memory.search_facts("Priya")         # → ["Priya's number is +91-98765-43210"]
"""

import logging
import sqlite3
from pathlib import Path

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "memory.db"


class MemoryDB:
    def __init__(self, db_path: Path = DB_PATH):
        self._db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS kv_store (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS facts (
                    id    INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact  TEXT NOT NULL
                )
            """)
            conn.commit()
        logger.info(f"MemoryDB initialised at {self._db_path}")

    # -------------------------------------------------------------------------
    # Key-value store
    # -------------------------------------------------------------------------

    def set(self, key: str, value: str) -> None:
        """Upsert a key-value pair."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO kv_store (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            conn.commit()
        logger.debug(f"MemoryDB set: {key!r} = {value!r}")

    def get(self, key: str, default: str | None = None) -> str | None:
        """Return the value for key, or default if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM kv_store WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def delete(self, key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM kv_store WHERE key = ?", (key,))
            conn.commit()

    def all_kv(self) -> dict[str, str]:
        """Return all key-value pairs as a plain dict."""
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM kv_store").fetchall()
        return {r["key"]: r["value"] for r in rows}

    # -------------------------------------------------------------------------
    # Fact store
    # -------------------------------------------------------------------------

    def remember_fact(self, fact: str) -> None:
        """Append a free-text fact (deduplicates exact matches)."""
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM facts WHERE fact = ?", (fact,)
            ).fetchone()
            if not exists:
                conn.execute("INSERT INTO facts (fact) VALUES (?)", (fact,))
                conn.commit()
        logger.debug(f"MemoryDB fact stored: {fact!r}")

    def search_facts(self, query: str) -> list[str]:
        """
        Simple case-insensitive substring search across all stored facts.
        Returns a list of matching fact strings.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT fact FROM facts WHERE LOWER(fact) LIKE LOWER(?)",
                (f"%{query}%",),
            ).fetchall()
        return [r["fact"] for r in rows]

    def all_facts(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT fact FROM facts ORDER BY id").fetchall()
        return [r["fact"] for r in rows]

    def forget_fact(self, fact: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM facts WHERE fact = ?", (fact,))
            conn.commit()

    # -------------------------------------------------------------------------
    # Convenience: build a context summary for Claude
    # -------------------------------------------------------------------------

    def context_summary(self) -> str:
        """
        Returns a compact text block describing stored memory.
        Injected into Claude's system prompt so it remembers the user's details.
        """
        kv = self.all_kv()
        facts = self.all_facts()

        lines: list[str] = []
        if kv:
            lines.append("## Remembered Preferences")
            for k, v in kv.items():
                lines.append(f"- {k}: {v}")
        if facts:
            lines.append("## Remembered Facts")
            for f in facts:
                lines.append(f"- {f}")

        return "\n".join(lines) if lines else ""
