"""Finished downloads, kept in SQLite in the app folder."""

import sqlite3
import time
from pathlib import Path

from ..paths import HISTORY_DB


class History:
    def __init__(self, path: Path = HISTORY_DB):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written from the UI thread only (results arrive via Qt signals), so one connection is enough.
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS downloads (id INTEGER PRIMARY KEY, title TEXT, site TEXT, "
            "url TEXT, path TEXT, size INTEGER, finished_at REAL)"
        )
        self.db.commit()

    def add(self, title: str, site: str, url: str, path: str, size: int | None) -> None:
        self.db.execute(
            "INSERT INTO downloads (title, site, url, path, size, finished_at) VALUES (?,?,?,?,?,?)",
            (title, site, url, path, size or 0, time.time()),
        )
        self.db.commit()

    def search(self, text: str = "", site: str = "", limit: int = 500) -> list:
        sql, args = "SELECT * FROM downloads WHERE title LIKE ?", [f"%{text}%"]
        if site:
            sql += " AND site = ?"
            args.append(site)
        sql += " ORDER BY finished_at DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.db.execute(sql, args)]

    def delete(self, row_id: int) -> None:
        self.db.execute("DELETE FROM downloads WHERE id = ?", (row_id,))
        self.db.commit()

    def clear(self) -> None:
        self.db.execute("DELETE FROM downloads")
        self.db.commit()
