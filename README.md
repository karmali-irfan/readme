# Remind me

A Python app that reminds you of things worth knowing about finance, world politics, bio-tech, art and innovation, and everything else. Every morning it sends one notification with today's brief.

The app is black and white. Each theme has its own color:

| Theme | Color |
|---|---|
| Finance | Blue `#4C8DFF` |
| World politics | Green `#34C759` |
| Bio-tech | Orange `#FF9F0A` |
| Art & innovation | Purple `#BF7BFF` |
| General (everything else) | Rainbow |

Each morning, Claude searches the web and picks one real, recent story per theme, with a link to its source. Without an API key, the app shows its built-in reminders instead.

It's built with [Flet](https://flet.dev), so the same Python code runs as a desktop app, in a browser, and on Android and iPhone.

## Screens

- **Splash**: shown the first time the app opens.
- **Today**: one reminder per theme, with filters at the top. "Remind me again" brings a card back tomorrow, and the bookmark saves it.
- **Saved**: everything you bookmarked.
- **Brief**: the time your morning notification arrives, which themes it includes, and a button that sends a test notification.

## Run it

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

flet run main.py                 # opens a desktop window
flet run --web main.py           # opens in your browser
```

Run the tests with `pytest`.

## Live news with Claude

The app uses the Claude API with the web search tool. Once a day it makes two calls:

1. **Research:** Claude searches the web for one important story from the last 48 hours in each theme and writes short notes. Every source comes from a page Claude actually cited.
2. **Format:** a second call turns the notes into the app's cards as strict JSON (structured outputs). The API doesn't allow web search citations and JSON output in the same request, which is why there are two calls.

The result is saved in `~/.remind_me/briefs/<date>.json`. Opening the app again, or the morning notification, reuses it, so you pay for one brief per day. The refresh button on Today fetches again on purpose. If a theme has no reliable story, or a fetch fails, that theme shows a built-in reminder instead.

**Add your key** in one of two ways:

- Set the `ANTHROPIC_API_KEY` environment variable. This is the safest option, and it wins over a saved key.
  ```bash
  export ANTHROPIC_API_KEY=sk-ant-...      # Windows: setx ANTHROPIC_API_KEY sk-ant-...
  ```
- Or paste it in the app under **Brief > Live news**. It's stored in plain text in `~/.remind_me/settings.json` on that device only.

Then try it from the terminal:

```bash
python morning_brief.py --fetch    # fetch today's news now and print it with sources
```

**Model:** `claude-sonnet-5-5` by default. To use a cheaper model, set `REMIND_ME_MODEL=claude-haiku-5-5`.

**Cost:** each brief allows up to 2 web searches per theme, so at most 10 searches. Web search costs $10 per 1,000 searches, so up to $0.10 a day. Model usage for the search results comes on top of that. You can see what you're spending in the Claude Console.

**Web search must be allowed** for your organization in the Claude Console. If it's turned off, the app says so and shows built-in reminders.

**Before you release this app to other people:** never put your API key inside the app. Anyone could pull it out and spend on your account. For a public app, make the Claude calls from a small server of your own (for example, one daily job that writes the brief), and have the app download the brief from there.

## The morning notification

If live news is on, the brief is fetched just before the notification goes out, and the notification lists today's real headlines.

**While the app is open**, it checks every 30 seconds and sends the brief at your chosen time. If your device was asleep, it still sends the brief up to 3 hours late. It never sends more than once a day.

**When the app is closed**, a computer can still send the brief if you schedule `morning_brief.py` with its built-in scheduler. Run the script every 15 minutes. It only sends at brief time, only once a day, and it uses the settings you chose in the app.

```bash
python morning_brief.py --print   # show today's brief (fetches live news if needed)
python morning_brief.py --fetch   # fetch today's live news again
python morning_brief.py --now     # send a test notification now
```

**macOS or Linux** (cron): run `crontab -e` and add this line, using your own paths:

```
*/15 * * * * cd /path/to/remind_me && /path/to/remind_me/.venv/bin/python morning_brief.py
```

On Linux, cron may not reach your desktop session. If notifications don't show, use a systemd user timer instead.

**Windows** (Task Scheduler):

```
schtasks /create /tn "Remind me" /sc minute /mo 15 /tr "C:\path\to\remind_me\.venv\Scripts\pythonw.exe C:\path\to\remind_me\morning_brief.py"
```

## Build for phones

```bash
flet build apk     # Android
flet build ipa     # iPhone (needs a Mac with Xcode)
```

`pyproject.toml` already contains the app name and settings. The app icon is `assets/icon.png`.

**Limitation on phones:** a phone only shows the morning notification while the app is open. Android and iOS don't let a plain Python app run in the background. To get the brief when the app is closed, the phone builds need a native local-notification plugin, which Flet can add as an extension.

## Change or add reminders

All reminders are in `remind_me/data/reminders.json`, grouped by theme. Each one has an `id`, a `title`, a `body` and a reading time. Each day the app shows the next reminder from every theme, so a theme only repeats after you've seen all of its reminders. To add more, add entries with new ids.

## Files

```
main.py                     the app's screens
morning_brief.py            sends the brief while the app is closed
remind_me/reminders.py      themes, colors and today's picks
remind_me/settings.py       your settings (saved in ~/.remind_me/settings.json)
remind_me/notifier.py       when to send, and sending
remind_me/ai_brief.py       live news from the Claude API (web search + structured output)
remind_me/data/reminders.json   the reminder content
assets/fonts/               Space Grotesk and Inter (SIL Open Font License)
assets/icon.png             app icon
tests/                      tests (live news is tested with a fake Claude client)
```
# readme
