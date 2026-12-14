"""Unfinished visits, one JSON file each, so a patient can continue even after a restart.

These files hold patient health information. A file is removed once its PDF is saved,
or after the visit has been idle too long.
"""
import json
import logging
import os
from pathlib import Path

KEYS = ("patient", "answers", "order", "pending", "seen", "visit_id")


class Drafts:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    def save(self, session_id, session):
        path = self.folder / f"{session_id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.touch(mode=0o600)
        temporary.write_text(json.dumps({key: session.get(key) for key in KEYS}), encoding="utf-8")
        os.replace(temporary, path)  # never leaves a half-written draft behind

    def delete(self, session_id):
        (self.folder / f"{session_id}.json").unlink(missing_ok=True)

    def load(self):
        visits = {}
        for path in self.folder.glob("*.json"):
            try:
                visits[path.stem] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logging.warning("Skipping unreadable draft %s", path.name)
        return visits
