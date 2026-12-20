"""Today's brief from real-world news, found by Claude with web search.

It makes two calls to the Claude API, once a day:

1. Research: Claude searches the web for one important, recent story per theme
   and writes short notes. Web search always attaches citations, so the source
   links come straight from the pages Claude read.
2. Format: a second call, without tools, turns those notes into the app's cards
   as strict JSON (structured outputs). Citations and JSON output can't be used
   in the same request, which is why this is a separate step.

The result is cached in briefs/YYYY-MM-DD.json, so opening the app again, or the
morning notification, never pays for a second fetch on the same day.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from .reminders import THEMES, THEMES_BY_ID, Reminder, pick_for_day
from .settings import Settings, data_dir

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_PAUSES = 4           # how many times to continue a paused search turn
SEARCHES_PER_THEME = 2   # web search cap per theme (each search costs $0.01)

# What Claude should look for in each theme.
THEME_BRIEFS = {
    "finance": "markets, central banks, the economy, major companies or personal finance",
    "politics": "world politics: international relations, elections, governments, diplomacy or conflicts",
    "biotech": "biotechnology and medicine: research results, drug approvals, genetics or health technology",
    "art": "art and innovation: exhibitions, culture, design, inventions or technology breakthroughs",
    "general": "anything else worth knowing: science, space, climate, nature, sport or a remarkable human story",
}

RESEARCH_SYSTEM = """You are the news researcher for "Remind me", an app that sends a short morning brief.
Today is {today}. Use web search to find, for each theme below, ONE real, important story published in the last 48 hours.

Rules:
- Only report what your search results say. Never invent facts, numbers, quotes or dates.
- Prefer reputable primary sources and major news outlets.
- Stay neutral: describe what happened and why it matters, without opinion or advice.
- If you find nothing recent and reliable for a theme, say so for that theme instead of guessing.

For each theme, write a section headed with the theme id, containing the headline, 2 to 3 sentences with the key facts, and why it matters."""

FORMAT_SYSTEM = """You turn research notes into cards for the "Remind me" app.
Use only facts that appear in the notes. Do not add anything.
For each theme in the notes that has a real story, write:
- title: at most 70 characters, plain and specific, no clickbait
- body: 1 to 2 sentences, at most 260 characters, saying what happened and why it matters
- source_url: the URL from the source list that best supports the story (copy it exactly), or "" if none fits
Leave out any theme where the notes say nothing reliable was found."""

CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "theme": {"type": "string", "enum": [t.id for t in THEMES]},
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "source_url": {"type": "string"},
                },
                "required": ["theme", "title", "body", "source_url"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class BriefError(Exception):
    """A fetch failed; the message is safe to show to the user."""


@dataclass
class Source:
    url: str
    title: str


# ---- key and model -------------------------------------------------------------
def api_key(settings: Settings) -> str | None:
    """The environment variable wins over a key saved in the app."""
    return os.environ.get("ANTHROPIC_API_KEY") or settings.api_key or None


def key_origin(settings: Settings) -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "env"
    return "saved" if settings.api_key else None


def model(settings: Settings) -> str:
    return os.environ.get("REMIND_ME_MODEL") or settings.ai_model or DEFAULT_MODEL


# ---- cache -----------------------------------------------------------------------
def _briefs_dir() -> Path:
    path = data_dir() / "briefs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_file(day: date) -> Path:
    return _briefs_dir() / f"{day.isoformat()}.json"


def load_cached(day: date) -> list[Reminder] | None:
    try:
        raw = json.loads(_cache_file(day).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    return [_to_reminder(day, item) for item in raw.get("items", [])
            if item.get("theme") in THEMES_BY_ID]


def has_cached(day: date) -> bool:
    return _cache_file(day).exists()


def _save_cache(day: date, items: list[dict], model_used: str) -> None:
    tmp = _cache_file(day).with_suffix(".tmp")
    tmp.write_text(json.dumps({"date": day.isoformat(), "model": model_used, "items": items},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_cache_file(day))


def find_live(reminder_id: str) -> Reminder | None:
    """Look up a news card from an earlier day (for Saved and Remind me again)."""
    m = re.fullmatch(r"live-(\d{4}-\d{2}-\d{2})-(\w+)", reminder_id)
    if not m:
        return None
    items = load_cached(date.fromisoformat(m.group(1))) or []
    return next((r for r in items if r.id == reminder_id), None)


def _read_time(text: str) -> str:
    words = len(text.split())
    return "30 sec" if words <= 40 else f"{max(1, round(words / 200))} min"


def _to_reminder(day: date, item: dict) -> Reminder:
    url = item.get("source_url") or None
    return Reminder(
        id=f"live-{day.isoformat()}-{item['theme']}",
        theme=THEMES_BY_ID[item["theme"]],
        title=item["title"],
        body=item["body"],
        read=_read_time(item["body"]),
        source_url=url,
        source_name=item.get("source_name") or (_domain(url) if url else None),
    )


def _domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# ---- the two API calls ----------------------------------------------------------------
def _collect(content) -> tuple[str, list[Source]]:
    """Text and cited sources from a response's content blocks."""
    parts: list[str] = []
    sources: dict[str, Source] = {}
    for block in content:
        if getattr(block, "type", None) != "text":
            continue
        parts.append(block.text)
        for c in getattr(block, "citations", None) or []:
            url = getattr(c, "url", None)
            if url and url not in sources:
                sources[url] = Source(url, getattr(c, "title", "") or _domain(url))
    return "".join(parts), list(sources.values())


async def _research(client, model_name: str, day: date, theme_ids: list[str]) -> tuple[str, list[Source]]:
    themes = "\n".join(f"- {t}: {THEME_BRIEFS[t]}" for t in theme_ids)
    messages = [{"role": "user", "content": f"Find today's stories for these themes:\n{themes}"}]
    tools = [{
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": SEARCHES_PER_THEME * len(theme_ids),
    }]
    all_content = []
    for _ in range(MAX_PAUSES + 1):
        resp = await client.messages.create(
            model=model_name,
            max_tokens=4096,
            system=RESEARCH_SYSTEM.format(today=f"{day:%A}, {day.day} {day:%B} {day.year}"),
            messages=messages,
            tools=tools,
        )
        all_content.extend(resp.content)
        if resp.stop_reason != "pause_turn":
            break
        # A long search turn was paused: send it back unchanged to let Claude continue.
        messages = messages + [{"role": "assistant", "content": resp.content}]
    return _collect(all_content)


async def _format(client, model_name: str, notes: str, sources: list[Source]) -> list[dict]:
    source_list = "\n".join(f"- {s.url} ({s.title})" for s in sources) or "(no sources)"
    resp = await client.messages.create(
        model=model_name,
        max_tokens=2048,
        system=FORMAT_SYSTEM,
        messages=[{"role": "user", "content":
                   f"<notes>\n{notes}\n</notes>\n\n<sources>\n{source_list}\n</sources>"}],
        output_config={"format": {"type": "json_schema", "schema": CARD_SCHEMA}},
    )
    if resp.stop_reason != "end_turn":
        raise BriefError("Claude couldn't finish today's brief. Try again later.")
    text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
    return json.loads(text)["items"]


def _clean(items: list[dict], sources: list[Source], theme_ids: list[str]) -> list[dict]:
    """Keep one card per requested theme, in app order, with a real cited link."""
    by_url = {s.url: s for s in sources}
    out: dict[str, dict] = {}
    for item in items:
        theme = item.get("theme")
        title, body = (item.get("title") or "").strip(), (item.get("body") or "").strip()
        if theme not in theme_ids or theme in out or not title or not body:
            continue
        url = item.get("source_url") or ""
        if url not in by_url:  # only ever link to a page Claude actually cited
            url = ""
        out[theme] = {
            "theme": theme, "title": title[:90], "body": body[:320],
            "source_url": url,
            "source_name": _domain(url) if url else "",
        }
    return [out[t] for t in theme_ids if t in out]


async def fetch_brief(settings: Settings, day: date, client=None) -> list[Reminder]:
    """Fetch today's news brief from Claude and cache it. Raises BriefError."""
    theme_ids = [t.id for t in THEMES if t.id in settings.themes]
    if not theme_ids:
        return []
    if client is None:
        key = api_key(settings)
        if not key:
            raise BriefError("Add your Claude API key in Brief to get live news.")
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=180)

    import anthropic
    model_name = model(settings)
    try:
        notes, sources = await _research(client, model_name, day, theme_ids)
        if not notes.strip():
            raise BriefError("Claude didn't find any news today. Try again later.")
        items = _clean(await _format(client, model_name, notes, sources), sources, theme_ids)
    except BriefError:
        raise
    except anthropic.AuthenticationError:
        raise BriefError("Your Claude API key was rejected. Check it in Brief.")
    except anthropic.PermissionDeniedError:
        raise BriefError("This API key isn't allowed to do that. Web search may be turned off for your organization in the Claude Console.")
    except anthropic.BadRequestError as exc:
        raise BriefError(f"The Claude API refused the request: {_short(exc)}")
    except anthropic.RateLimitError:
        raise BriefError("Rate limit reached on your Claude API key. Try again in a minute.")
    except anthropic.APIConnectionError:
        raise BriefError("Couldn't reach the Claude API. Check your internet connection.")
    except anthropic.APIError as exc:
        raise BriefError(f"The Claude API had a problem: {_short(exc)}")
    except (json.JSONDecodeError, KeyError, TypeError):
        raise BriefError("Claude's answer couldn't be read. Try again.")

    if not items:
        raise BriefError("Claude didn't find reliable news for your themes today.")
    _save_cache(day, items, model_name)
    return [_to_reminder(day, i) for i in items]


def _short(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return msg if len(msg) < 160 else msg[:157] + "..."


# ---- what the app shows -----------------------------------------------------------------
def todays_picks(settings: Settings, day: date) -> tuple[list[Reminder], bool]:
    """Cards for the day and whether they are live news.

    Live news is used when it was fetched for this day; any theme it doesn't
    cover is filled in from the built-in reminders, so the brief is never empty.
    """
    built_in = pick_for_day(day, settings.themes)
    if not settings.ai_enabled:
        return built_in, False
    live = {r.theme.id: r for r in (load_cached(day) or [])}
    if not live:
        return built_in, False
    picks = [live.get(r.theme.id, r) for r in built_in]
    return picks, True
