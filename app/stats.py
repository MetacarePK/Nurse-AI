"""Admin counters. Stores only a random visit id, a practice, a date and two counts: no patient data."""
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
                  "pdf_day TEXT, practice TEXT NOT NULL DEFAULT '')")
        if "practice" not in [row[1] for row in self._run("PRAGMA table_info(visits)")]:  # an older database
            self._run("ALTER TABLE visits ADD COLUMN practice TEXT NOT NULL DEFAULT ''")

    def _run(self, sql, args=()):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            return db.execute(sql, args).fetchall()

    def set_answers(self, visit_id, count, practice=""):
        self._run("INSERT INTO visits (id, day, answers, practice) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT(id) DO UPDATE SET answers = excluded.answers",
                  (visit_id, date.today().isoformat(), count, practice))

    def mark_pdf(self, visit_id):
        """Counts one PDF per visit, however many times it is saved."""
        self._run("UPDATE visits SET pdf_day = COALESCE(pdf_day, ?) WHERE id = ?",
                  (date.today().isoformat(), visit_id))

    def summary(self, practice=""):
        """The counts for one practice, or for everyone when none is given."""
        today = date.today().isoformat()
        [row] = self._run(
            "SELECT COUNT(pdf_day), COALESCE(SUM(answers), 0), "
            "COALESCE(SUM(pdf_day = ?), 0), COALESCE(SUM(CASE WHEN day = ? THEN answers END), 0) FROM visits "
            "WHERE ? IN ('', practice)",
            (today, today, practice))
        return dict(zip(("pdfs", "answers", "pdfs_today", "answers_today"), row))
