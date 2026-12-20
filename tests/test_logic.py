from datetime import date, datetime

from remind_me.notifier import is_due
from remind_me.reminders import THEMES, all_reminders, brief_text, pick_for_day
from remind_me.settings import Settings


def test_every_theme_has_content_and_unique_ids():
    data = all_reminders()
    ids = [r.id for items in data.values() for r in items]
    assert len(ids) == len(set(ids))
    for t in THEMES:
        assert len(data[t.id]) >= 7


def test_one_pick_per_enabled_theme_in_order():
    picks = pick_for_day(date(2026, 12, 21))
    assert [p.theme.id for p in picks] == [t.id for t in THEMES]
    picks = pick_for_day(date(2026, 12, 21), ["general", "finance"])
    assert [p.theme.id for p in picks] == ["finance", "general"]


def test_picks_rotate_and_are_stable():
    d = date(2026, 12, 21)
    assert pick_for_day(d) == pick_for_day(d)
    n = len(all_reminders()["finance"])
    seen = {pick_for_day(date.fromordinal(d.toordinal() + i), ["finance"])[0].id for i in range(n)}
    assert len(seen) == n  # every finance reminder comes round before a repeat


def test_brief_text():
    title, body = brief_text(pick_for_day(date(2026, 12, 21)))
    assert "brief" in title
    assert body.startswith("5 things")
    assert "No themes" in brief_text([])[1]


def test_is_due_window_and_once_per_day():
    s = Settings(brief_hour=7, brief_minute=0)
    assert not is_due(s, datetime(2026, 12, 21, 6, 59))
    assert is_due(s, datetime(2026, 12, 21, 7, 0))
    assert is_due(s, datetime(2026, 12, 21, 9, 30))
    assert not is_due(s, datetime(2026, 12, 21, 10, 1))
    s.last_brief_sent = "2026-12-21"
    assert not is_due(s, datetime(2026, 12, 21, 7, 5))


def test_settings_round_trip_and_helpers(tmp_path):
    s = Settings()
    s.shift_time(-15)
    assert s.time_label == "6:45"
    s.toggle_theme("politics")
    s.toggle_theme("politics")
    assert s.themes == [t.id for t in THEMES]
    assert s.toggle_saved("fin-bond") is True
    s.remind_again("gen-ice", date(2026, 12, 22))
    s.save(tmp_path)
    loaded = Settings.load(tmp_path)
    assert loaded == s
    assert loaded.due_again(date(2026, 12, 22)) == ["gen-ice"]
    assert loaded.due_again(date(2026, 12, 23)) == []
    assert loaded.again == {}
