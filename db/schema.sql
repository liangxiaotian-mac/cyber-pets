PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS conversations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  role TEXT NOT NULL CHECK (role IN ('user', 'pet', 'system')),
  content TEXT NOT NULL,
  timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  content TEXT NOT NULL,
  type TEXT NOT NULL,
  importance REAL NOT NULL DEFAULT 0.5 CHECK (importance >= 0 AND importance <= 1),
  vector BLOB,
  decay_score REAL NOT NULL DEFAULT 1.0 CHECK (decay_score >= 0),
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_used_at DATETIME
);

CREATE TABLE IF NOT EXISTS personality (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  affection INTEGER NOT NULL DEFAULT 50 CHECK (affection BETWEEN 0 AND 100),
  extroversion INTEGER NOT NULL DEFAULT 50 CHECK (extroversion BETWEEN 0 AND 100),
  sensitivity INTEGER NOT NULL DEFAULT 50 CHECK (sensitivity BETWEEN 0 AND 100),
  tsundere INTEGER NOT NULL DEFAULT 30 CHECK (tsundere BETWEEN 0 AND 100),
  care INTEGER NOT NULL DEFAULT 50 CHECK (care BETWEEN 0 AND 100),
  independence INTEGER NOT NULL DEFAULT 50 CHECK (independence BETWEEN 0 AND 100),
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS emotion_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  state TEXT NOT NULL,
  happiness_weight REAL NOT NULL DEFAULT 0,
  calm_weight REAL NOT NULL DEFAULT 0,
  boredom_weight REAL NOT NULL DEFAULT 0,
  sadness_weight REAL NOT NULL DEFAULT 0,
  anger_weight REAL NOT NULL DEFAULT 0,
  sleepiness_weight REAL NOT NULL DEFAULT 0,
  tsundere_weight REAL NOT NULL DEFAULT 0,
  reason TEXT,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS growth_status (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  stage INTEGER NOT NULL DEFAULT 1 CHECK (stage BETWEEN 1 AND 3),
  companionship_days INTEGER NOT NULL DEFAULT 0,
  intimacy_score REAL NOT NULL DEFAULT 0,
  effective_memory_count INTEGER NOT NULL DEFAULT 0,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pet_profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  pet_name TEXT NOT NULL DEFAULT '小赛博',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT OR IGNORE INTO personality (id) VALUES (1);
INSERT OR IGNORE INTO growth_status (id) VALUES (1);
INSERT OR IGNORE INTO pet_profile (id) VALUES (1);

CREATE INDEX IF NOT EXISTS idx_conversations_timestamp ON conversations (timestamp);
CREATE INDEX IF NOT EXISTS idx_memories_type ON memories (type);
CREATE INDEX IF NOT EXISTS idx_memories_last_used_at ON memories (last_used_at);
CREATE INDEX IF NOT EXISTS idx_emotion_snapshots_created_at ON emotion_snapshots (created_at);
