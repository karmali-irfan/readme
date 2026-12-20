"""User settings, saved as a small JSON file.

The app and the standalone morning_brief.py read the same file, so a scheduled
notification always matches what was chosen in the app.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from .reminders import THEMES


def data_dir() -> Path:
    # Flet sets this on phones and in packaged apps; fall back to the home folder.
    base = os.environ.get("FLET_APP_STORAGE_DATA")
    path = Path(base) if base else Path.home() / ".remind_me"
    path.mkdir(parents=True, exist_ok=True)
    return path


SETTINGS_FILE = "settings.json"


@dataclass
class Settings:
    onboarded: bool = False
    brief_hour: int = 7
    brief_minute: int = 0
    themes: list[str] = field(default_factory=lambda: [t.id for t in THEMES])
    saved: list[str] = field(default_factory=list)
    # reminder id -> ISO date it should come back on
    again: dict[str, str] = field(default_factory=dict)
    last_brief_sent: str | None = None  # ISO date
    # Live news from Claude. The ANTHROPIC_API_KEY environment variable, if set,
    # is used instead of api_key, which is stored in plain text in this file.
    ai_enabled: bool = True
    api_key: str | None = None
    ai_model: str = "claude-sonnet-5-5"

    # ---- persistence -------------------------------------------------
    @classmethod
    def load(cls, folder: Path | None = None) -> "Settings":
        path = (folder or data_dir()) / SETTINGS_FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return cls()
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        s = cls(**known)
        s.brief_hour = max(0, min(23, int(s.brief_hour)))
        s.brief_minute = max(0, min(59, int(s.brief_minute)))
        valid = {t.id for t in THEMES}
        s.themes = [t for t in s.themes if t in valid]
        return s

    def save(self, folder: Path | None = None) -> None:
        path = (folder or data_dir()) / SETTINGS_FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)

    # ---- helpers -----------------------------------------------------
    @property
    def time_label(self) -> str:
        return f"{self.brief_hour}:{self.brief_minute:02d}"

    def shift_time(self, minutes: int) -> None:
        total = (self.brief_hour * 60 + self.brief_minute + minutes) % (24 * 60)
        self.brief_hour, self.brief_minute = divmod(total, 60)

    def toggle_theme(self, theme_id: str) -> None:
        if theme_id in self.themes:
            self.themes.remove(theme_id)
        else:
            # keep the app's theme order
            order = [t.id for t in THEMES]
            self.themes = sorted(self.themes + [theme_id], key=order.index)

    def toggle_saved(self, reminder_id: str) -> bool:
        if reminder_id in self.saved:
            self.saved.remove(reminder_id)
            return False
        self.saved.insert(0, reminder_id)
        return True

    def remind_again(self, reminder_id: str, on: date) -> None:
        self.again[reminder_id] = on.isoformat()

    def due_again(self, today: date) -> list[str]:
        """Ids due today. Entries from earlier days are dropped."""
        iso = today.isoformat()
        self.again = {k: v for k, v in self.again.items() if v >= iso}
        return [k for k, v in self.again.items() if v == iso]
