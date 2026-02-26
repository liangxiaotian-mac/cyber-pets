from __future__ import annotations

import sqlite3
from pathlib import Path

from .models import Personality


class SQLiteStore:
    def __init__(self, db_path: str | Path, schema_path: str | Path) -> None:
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
