import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from .models import GameState


class Repository:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS analyses(id INTEGER PRIMARY KEY, created TEXT NOT NULL, body TEXT NOT NULL);
        ''')

    def save(self, state):
        state.validate(False)
        with self.connection:
            cur = self.connection.execute('INSERT INTO sessions(name,created,body) VALUES(?,?,?)',
                (state.deck.name, datetime.now(timezone.utc).isoformat(), json.dumps(state.to_dict(), ensure_ascii=False)))
        return cur.lastrowid

    def list_sessions(self):
        return self.connection.execute('SELECT id,name,created FROM sessions ORDER BY id DESC').fetchall()

    def load(self, session_id):
        row = self.connection.execute('SELECT body FROM sessions WHERE id=?', (session_id,)).fetchone()
        if row is None:
            raise ValueError("找不到牌局。")
        return GameState.from_dict(json.loads(row[0]))

    def save_analysis(self, body):
        with self.connection:
            self.connection.execute('INSERT INTO analyses(created,body) VALUES(?,?)',
                (datetime.now(timezone.utc).isoformat(), json.dumps(body, ensure_ascii=False)))

    def close(self):
        self.connection.close()
