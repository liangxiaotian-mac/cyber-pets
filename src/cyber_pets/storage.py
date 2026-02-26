from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Tuple, Union

from .models import Personality


class SQLiteStore:
    def __init__(self, db_path: Union[str, Path], schema_path: Union[str, Path]) -> None:
        self.db_path = Path(db_path)
        self.schema_path = Path(schema_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row

    def initialize(self) -> None:
        script = self.schema_path.read_text(encoding="utf-8")
        self.conn.executescript(script)
        self.conn.commit()

    def save_message(self, role: str, content: str) -> None:
        self.conn.execute(
            "INSERT INTO conversations(role, content) VALUES (?, ?)",
            (role, content),
        )
        self.conn.commit()

    def load_personality(self) -> Personality:
        row = self.conn.execute(
            "SELECT affection, extroversion, sensitivity, tsundere, care, independence FROM personality WHERE id = 1"
        ).fetchone()
        if row is None:
            return Personality()
        return Personality(**dict(row))

    def save_personality(self, personality: Personality) -> None:
        self.conn.execute(
            """
            UPDATE personality
            SET affection = ?, extroversion = ?, sensitivity = ?, tsundere = ?, care = ?, independence = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = 1
            """,
            (
                personality.affection,
                personality.extroversion,
                personality.sensitivity,
                personality.tsundere,
                personality.care,
                personality.independence,
            ),
        )
        self.conn.commit()

    def save_emotion(self, state: str, weights: dict[str, float], reason: str = "") -> None:
        self.conn.execute(
            """
            INSERT INTO emotion_snapshots (
              state, happiness_weight, calm_weight, boredom_weight, sadness_weight,
              anger_weight, sleepiness_weight, tsundere_weight, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                state,
                weights.get("开心", 0),
                weights.get("平静", 0),
                weights.get("无聊", 0),
                weights.get("难过", 0),
                weights.get("生气", 0),
                weights.get("困", 0),
                weights.get("傲娇", 0),
                reason,
            ),
        )
        self.conn.commit()

    def load_pet_name(self) -> str:
        row = self.conn.execute("SELECT pet_name FROM pet_profile WHERE id = 1").fetchone()
        if row is None:
            return "小赛博"
        name = str(row["pet_name"]).strip()
        return name or "小赛博"

    def save_pet_name(self, name: str) -> None:
        self.conn.execute(
            """
            UPDATE pet_profile
            SET pet_name = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = 1
            """,
            (name,),
        )
        self.conn.commit()

    def load_recent_conversations(self, limit: int = 20) -> List[Tuple[str, str]]:
        rows = self.conn.execute(
            """
            SELECT role, content
            FROM conversations
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        ordered = list(reversed(rows))
        return [(str(row["role"]), str(row["content"])) for row in ordered]

    def load_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        return str(row["value"])

    def save_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET
              value = excluded.value,
              updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )
        self.conn.commit()

    def clear_memory_records(self) -> None:
        self.conn.execute("DELETE FROM conversations")
        self.conn.execute("DELETE FROM memories")
        self.conn.commit()
