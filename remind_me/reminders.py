"""Reminder content, themes and the logic that picks today's brief."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DATA_FILE = Path(__file__).parent / "data" / "reminders.json"

RAINBOW = ["#FF3B30", "#FF9500", "#FFCC00", "#34C759", "#0A84FF", "#AF52DE"]


@dataclass(frozen=True)
class Theme:
    id: str
    label: str
    color: str  # a hex color, or "rainbow"

    @property
    def is_rainbow(self) -> bool:
        return self.color == "rainbow"


# Order here is the order themes appear everywhere in the app.
THEMES: list[Theme] = [
    Theme("finance", "Finance", "#4C8DFF"),          # blue
    Theme("politics", "World politics", "#34C759"),  # green
    Theme("biotech", "Bio-tech", "#FF9F0A"),         # orange
    Theme("art", "Art & innovation", "#BF7BFF"),     # purple
    Theme("general", "General", "rainbow"),          # everything else
]
THEMES_BY_ID = {t.id: t for t in THEMES}


@dataclass(frozen=True)
class Reminder:
    id: str
    theme: Theme
    title: str
    body: str
    read: str
    source_url: str | None = None   # set on live news cards
    source_name: str | None = None

    @property
    def is_live(self) -> bool:
        return self.id.startswith("live-")


def load_reminders(path: Path = DATA_FILE) -> dict[str, list[Reminder]]:
    """Load every reminder, grouped by theme id."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, list[Reminder]] = {}
    for theme in THEMES:
        out[theme.id] = [
            Reminder(r["id"], theme, r["title"], r["body"], r.get("read", "1 min"))
            for r in raw.get(theme.id, [])
        ]
    return out


_ALL: dict[str, list[Reminder]] | None = None


def all_reminders() -> dict[str, list[Reminder]]:
    global _ALL
    if _ALL is None:
        _ALL = load_reminders()
    return _ALL


def find(reminder_id: str) -> Reminder | None:
    for items in all_reminders().values():
        for r in items:
            if r.id == reminder_id:
                return r
    return None


def pick_for_day(day: date, theme_ids: list[str] | None = None) -> list[Reminder]:
    """One reminder per enabled theme for the given day.

    The pick rotates through each theme's list day by day, so every reminder
    comes round before any repeats, and the same day always gives the same brief.
    """
    enabled = theme_ids if theme_ids is not None else [t.id for t in THEMES]
    picks: list[Reminder] = []
    for offset, theme in enumerate(THEMES):
        if theme.id not in enabled:
            continue
        items = all_reminders().get(theme.id, [])
        if items:
            picks.append(items[(day.toordinal() + offset) % len(items)])
    return picks


def brief_text(picks: list[Reminder]) -> tuple[str, str]:
    """Title and body for the morning notification."""
    if not picks:
        return ("Remind me", "No themes are switched on. Open the app to pick some.")
    n = len(picks)
    title = "Good morning. Your brief is ready."
    lines = [f"{p.theme.label}: {p.title}" for p in picks]
    noun = "thing" if n == 1 else "things"
    return title, f"{n} {noun} to remember today.\n" + "\n".join(lines)


def tomorrow(today: date) -> date:
    return today + timedelta(days=1)
