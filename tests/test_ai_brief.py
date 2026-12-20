"""Tests for live news, using a fake Claude client (no network, no key needed)."""

import asyncio
import json
from datetime import date
from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest

from remind_me import ai_brief
from remind_me.settings import Settings

DAY = date(2026, 12, 21)


def text(t, cites=()):
    return NS(type="text", text=t, citations=[NS(url=u, title=ti) for u, ti in cites])


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeClient:
    def __init__(self, responses):
        self.messages = FakeMessages(responses)


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("REMIND_ME_MODEL", raising=False)


def research_then_format(cards):
    paused = NS(stop_reason="pause_turn", content=[
        NS(type="server_tool_use", id="s1", name="web_search", input={"query": "markets"}),
        text("finance: ", [("https://www.reuters.com/markets/a", "Reuters")]),
    ])
    done = NS(stop_reason="end_turn", content=[
        text("politics: summit ends", [("https://apnews.com/b", "AP News")]),
    ])
    formatted = NS(stop_reason="end_turn", content=[text(json.dumps({"items": cards}))])
    return [paused, done, formatted]


def test_fetch_builds_cached_cards_with_cited_sources_only():
    cards = [
        {"theme": "politics", "title": "Summit ends", "body": "Leaders agreed X.", "source_url": "https://apnews.com/b"},
        {"theme": "finance", "title": "Markets rise", "body": "Stocks rose.", "source_url": "https://made-up.example/x"},
        {"theme": "finance", "title": "Duplicate", "body": "Ignored.", "source_url": ""},
        {"theme": "art", "title": "Not requested", "body": "Ignored.", "source_url": ""},
    ]
    client = FakeClient(research_then_format(cards))
    s = Settings(themes=["finance", "politics"])
    got = asyncio.run(ai_brief.fetch_brief(s, DAY, client=client))

    # app theme order, one per theme, uncited link dropped
    assert [r.theme.id for r in got] == ["finance", "politics"]
    assert got[0].source_url is None
    assert got[1].source_url == "https://apnews.com/b" and got[1].source_name == "apnews.com"
    assert got[1].id == "live-2026-12-21-politics" and got[1].is_live

    calls = client.messages.calls
    assert len(calls) == 3  # research, continued after pause_turn, format
    assert calls[0]["tools"][0]["type"] == "web_search_20250305"
    assert calls[0]["tools"][0]["max_uses"] == 4
    assert calls[1]["messages"][-1]["role"] == "assistant"  # paused turn sent back
    assert calls[2]["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in calls[2]
    assert "https://apnews.com/b" in calls[2]["messages"][0]["content"]

    # cached, so the brief and lookups work without another call
    assert ai_brief.has_cached(DAY)
    assert ai_brief.find_live("live-2026-12-21-politics").title == "Summit ends"


def test_todays_picks_mixes_live_and_built_in():
    s = Settings()
    picks, live = ai_brief.todays_picks(s, DAY)
    assert not live and len(picks) == 5
    client = FakeClient(research_then_format([
        {"theme": "politics", "title": "Summit ends", "body": "Leaders agreed X.", "source_url": "https://apnews.com/b"}]))
    asyncio.run(ai_brief.fetch_brief(s, DAY, client=client))
    picks, live = ai_brief.todays_picks(s, DAY)
    assert live and [p.theme.id for p in picks] == ["finance", "politics", "biotech", "art", "general"]
    assert picks[1].is_live and not picks[0].is_live
    s.ai_enabled = False
    assert not ai_brief.todays_picks(s, DAY)[1]


def test_no_key_and_rejected_key_give_friendly_errors():
    with pytest.raises(ai_brief.BriefError, match="API key"):
        asyncio.run(ai_brief.fetch_brief(Settings(), DAY))
    resp = httpx.Response(401, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    client = FakeClient([anthropic.AuthenticationError("bad key", response=resp, body=None)])
    with pytest.raises(ai_brief.BriefError, match="rejected"):
        asyncio.run(ai_brief.fetch_brief(Settings(), DAY, client=client))
    assert not ai_brief.has_cached(DAY)


def test_key_and_model_resolution(monkeypatch):
    s = Settings(api_key="sk-saved")
    assert ai_brief.api_key(s) == "sk-saved" and ai_brief.key_origin(s) == "saved"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-env")
    assert ai_brief.api_key(s) == "sk-env" and ai_brief.key_origin(s) == "env"
    assert ai_brief.model(s) == "claude-sonnet-5-5"
    monkeypatch.setenv("REMIND_ME_MODEL", "claude-haiku-5-5")
    assert ai_brief.model(s) == "claude-haiku-5-5"
