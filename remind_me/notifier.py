"""The morning notification: when to send it, and sending it."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from . import ai_brief
from .reminders import brief_text
from .settings import Settings

log = logging.getLogger("remind_me")

# If the device was off or asleep at brief time, still send it up to this long after.
LATE_WINDOW = timedelta(hours=3)


def is_due(settings: Settings, now: datetime) -> bool:
    """True when today's brief should go out now and hasn't been sent yet."""
    if settings.last_brief_sent == now.date().isoformat():
        return False
    scheduled = now.replace(hour=settings.brief_hour, minute=settings.brief_minute,
                            second=0, microsecond=0)
    return scheduled <= now < scheduled + LATE_WINDOW


def wants_live_fetch(settings: Settings, day: date) -> bool:
    return (settings.ai_enabled and bool(settings.themes)
            and ai_brief.api_key(settings) is not None and not ai_brief.has_cached(day))


async def ensure_live(settings: Settings, day: date) -> str | None:
    """Fetch today's live news if it's on and not fetched yet. Returns an error message or None."""
    if not wants_live_fetch(settings, day):
        return None
    try:
        await ai_brief.fetch_brief(settings, day)
        return None
    except ai_brief.BriefError as exc:
        log.warning("Live news unavailable: %s", exc)
        return str(exc)


async def send_notification(title: str, body: str) -> bool:
    """Show a system notification. Returns False if this device can't show one."""
    try:
        from desktop_notifier import DesktopNotifier
    except ImportError:
        log.warning("desktop-notifier is not installed; skipping system notification")
        return False
    try:
        await DesktopNotifier(app_name="Remind me").send(title=title, message=body)
        return True
    except Exception as exc:  # no notification service (e.g. a server, some phones)
        log.warning("Could not show notification: %s", exc)
        return False


async def send_brief(settings: Settings, now: datetime) -> tuple[str, str]:
    """Fetch live news if needed, send today's brief, mark it sent. Returns (title, body)."""
    await ensure_live(settings, now.date())
    picks, _live = ai_brief.todays_picks(settings, now.date())
    title, body = brief_text(picks)
    await send_notification(title, body)
    settings.last_brief_sent = now.date().isoformat()
    settings.save()
    return title, body
