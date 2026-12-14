"""Admin counters. Stores only a random visit id, a date and two counts: no patient data."""
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


class Stats:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._run("CREATE TABLE IF NOT EXISTS visits ("
                  "id TEXT PRIMARY KEY, day TEXT NOT NULL, answers INTEGER NOT NULL DEFAULT 0, "
                  "pdf_day TEXT)")

    def _run(self, sql, args=()):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            return db.execute(sql, args).fetchall()

    def set_answers(self, visit_id, count):
        self._run("INSERT INTO visits (id, day, answers) VALUES (?, ?, ?) "
                  "ON CONFLICT(id) DO UPDATE SET answers = excluded.answers",
                  (visit_id, date.today().isoformat(), count))

    def mark_pdf(self, visit_id):
        """Counts one PDF per visit, however many times it is saved."""
        self._run("UPDATE visits SET pdf_day = COALESCE(pdf_day, ?) WHERE id = ?",
                  (date.today().isoformat(), visit_id))

    def summary(self):
        today = date.today().isoformat()
        [row] = self._run(
            "SELECT COUNT(pdf_day), COALESCE(SUM(answers), 0), "
            "COALESCE(SUM(pdf_day = ?), 0), COALESCE(SUM(CASE WHEN day = ? THEN answers END), 0) FROM visits",
            (today, today))
        return dict(zip(("pdfs", "answers", "pdfs_today", "answers_today"), row))
