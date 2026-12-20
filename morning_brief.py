"""Send the Remind me morning notification without opening the app.

Schedule this with your computer's scheduler so the brief arrives even when the
app is closed (see README.md). It reads the same settings as the app. If live
news is on and a Claude API key is set, it fetches today's news first.

    python morning_brief.py          # send if it's brief time and not sent yet today
    python morning_brief.py --now    # send right away (to test)
    python morning_brief.py --print  # print today's brief (fetches live news if needed)
    python morning_brief.py --fetch  # fetch today's live news again, then print it
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime

from remind_me import ai_brief
from remind_me.notifier import ensure_live, is_due, send_brief
from remind_me.reminders import brief_text
from remind_me.settings import Settings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--now", action="store_true", help="send immediately")
    parser.add_argument("--print", action="store_true", help="print the brief only")
    parser.add_argument("--fetch", action="store_true", help="fetch live news again and print it")
    args = parser.parse_args()

    settings = Settings.load()
    now = datetime.now()

    if args.fetch:
        try:
            asyncio.run(ai_brief.fetch_brief(settings, now.date()))
        except ai_brief.BriefError as exc:
            print(f"Live news: {exc}", file=sys.stderr)
            return 1
        args.print = True

    if args.print:
        error = asyncio.run(ensure_live(settings, now.date()))
        if error:
            print(f"Live news: {error}", file=sys.stderr)
        picks, live = ai_brief.todays_picks(settings, now.date())
        title, body = brief_text(picks)
        print(("[Live news from Claude]" if live else "[Built-in reminders]"))
        print(title)
        print(body)
        for p in picks:
            if p.source_url:
                print(f"  {p.theme.label} source: {p.source_url}")
        return 0

    if args.now or is_due(settings, now):
        title, body = asyncio.run(send_brief(settings, now))
        print(f"Sent: {title}\n{body}")
    else:
        print(f"Not brief time yet (set for {settings.time_label}), or already sent today.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
