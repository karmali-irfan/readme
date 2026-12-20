"""Remind me: the app.

Run it with:  flet run main.py       (desktop window)
              flet run --web main.py (in a browser)
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime

import flet as ft

from remind_me import ai_brief
from remind_me.notifier import (ensure_live, is_due, send_brief, send_notification,
                                wants_live_fetch)
from remind_me.reminders import (RAINBOW, THEMES, Reminder, Theme,
                                 brief_text, find, tomorrow)
from remind_me.settings import Settings

# ---- look ---------------------------------------------------------------
BLACK, WHITE = "#000000", "#FFFFFF"
SURFACE, LINE, LINE_SOFT = "#0F0F0F", "#333333", "#262626"
TEXT_2, TEXT_3 = "#D4D4D4", "#A3A3A3"
HEAD, BODY, BODY_SEMI, HEAD_MED = "SpaceGrotesk", "Inter", "InterSemi", "SpaceGroteskMed"
MAX_W = 480  # keeps a phone-shaped column on wide screens


def lookup(reminder_id: str) -> Reminder | None:
    """A built-in reminder or a news card from any day."""
    return find(reminder_id) or ai_brief.find_live(reminder_id)


def section_label(text: str) -> ft.Control:
    return ft.Text(text.upper(), size=12, color=TEXT_3, font_family=BODY_SEMI,
                   style=ft.TextStyle(letter_spacing=0.8))


def rainbow(begin=ft.Alignment(-1, 0), end=ft.Alignment(1, 0)) -> ft.LinearGradient:
    return ft.LinearGradient(begin=begin, end=end, colors=RAINBOW)


def theme_fill(theme: Theme, **kw) -> dict:
    """Container kwargs that paint a theme's color (rainbow is a gradient)."""
    if theme.is_rainbow:
        return {"gradient": rainbow(ft.Alignment(-1, -1), ft.Alignment(1, 1)), **kw}
    return {"bgcolor": theme.color, **kw}


def theme_text(theme: Theme, value: str, size=12, weight=ft.FontWeight.W_600,
               upper=False) -> ft.Control:
    text = ft.Text(value.upper() if upper else value, size=size, weight=weight,
                   font_family=BODY_SEMI,
                   color=WHITE if theme.is_rainbow else theme.color,
                   style=ft.TextStyle(letter_spacing=0.8 if upper else 0))
    if theme.is_rainbow:
        return ft.ShaderMask(content=text, shader=rainbow(), blend_mode=ft.BlendMode.SRC_IN)
    return text


def dot(theme: Theme | None, size=10) -> ft.Control:
    if theme is None:
        return ft.Container(width=0)
    return ft.Container(width=size, height=size, border_radius=size / 2, **theme_fill(theme))


def round_icon_button(icon, on_click, tooltip, filled=False) -> ft.Control:
    return ft.Container(
        width=44, height=44, border_radius=22,
        bgcolor=WHITE if filled else None,
        border=None if filled else ft.Border.all(1, LINE),
        alignment=ft.Alignment(0, 0),
        content=ft.Icon(icon, size=20, color=BLACK if filled else WHITE),
        on_click=on_click, tooltip=tooltip, ink=True,
    )


def pill_button(label, on_click, filled=True, height=40, size=14, expand=False) -> ft.Control:
    return ft.Container(
        height=height, padding=ft.Padding.symmetric(horizontal=18),
        border_radius=height / 2,
        bgcolor=WHITE if filled else None,
        border=None if filled else ft.Border.all(1.5, WHITE),
        alignment=ft.Alignment(0, 0), expand=expand,
        content=ft.Text(label, size=size, font_family=BODY_SEMI,
                        weight=ft.FontWeight.W_600, color=BLACK if filled else WHITE),
        on_click=on_click, ink=True,
    )


# ---- the app ------------------------------------------------------------
class RemindMeApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.settings = Settings.load()
        self.screen = "today" if self.settings.onboarded else "splash"
        self.filter = "all"
        self.fetching = False
        self.fetch_error: str | None = None
        self.key_field: ft.TextField | None = None

    # navigation
    def go(self, screen: str):
        self.screen = screen
        self.render()

    def render(self):
        builder = {
            "splash": self.splash, "today": self.today,
            "saved": self.saved, "brief": self.brief_settings,
        }[self.screen]
        self.page.controls.clear()
        self.page.controls.append(
            ft.Container(
                expand=True, alignment=ft.Alignment(0, -1),
                content=ft.Container(width=MAX_W, expand=True, content=builder()),
            )
        )
        self.page.update()

    def toast(self, message: str):
        self.page.show_dialog(ft.SnackBar(
            ft.Text(message, color=BLACK, font_family=BODY_SEMI),
            bgcolor=WHITE, behavior=ft.SnackBarBehavior.FLOATING,
            width=MAX_W - 48, duration=2500))

    # ---- splash ----------------------------------------------------------
    def splash(self) -> ft.Control:
        def start(_):
            self.settings.onboarded = True
            self.settings.save()
            self.go("brief")

        def skip(_):
            self.settings.onboarded = True
            self.settings.save()
            self.go("today")

        logo = ft.Container(
            width=112, height=112, border_radius=30, bgcolor=WHITE,
            alignment=ft.Alignment(0, 0),
            content=ft.Icon(ft.Icons.NOTIFICATIONS_NONE, size=60, color=BLACK))
        return ft.Container(
            padding=ft.Padding.only(left=32, right=32, bottom=48), expand=True,
            content=ft.Column(
                expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(expand=True, content=ft.Column(
                        alignment=ft.MainAxisAlignment.CENTER,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=26,
                        controls=[
                            logo,
                            ft.Text("Remind me", size=44, font_family=HEAD,
                                    weight=ft.FontWeight.BOLD, color=WHITE),
                            ft.Text("The things worth remembering,\nevery morning.",
                                    size=16, color=TEXT_2, font_family=BODY,
                                    text_align=ft.TextAlign.CENTER),
                            ft.Row([dot(t, 14) for t in THEMES], spacing=10,
                                   alignment=ft.MainAxisAlignment.CENTER),
                        ])),
                    ft.Row([pill_button("Get started", start, height=56, size=16, expand=True)]),
                    ft.TextButton(content=ft.Text("Skip for now", color=TEXT_2, font_family=BODY),
                                  on_click=skip),
                ]))

    # ---- shared card -------------------------------------------------------
    def card(self, r: Reminder) -> ft.Control:
        saved = r.id in self.settings.saved

        def toggle_save(_):
            now_saved = self.settings.toggle_saved(r.id)
            self.settings.save()
            self.toast("Saved" if now_saved else "Removed from saved")
            self.render()

        def again(_):
            self.settings.remind_again(r.id, tomorrow(date.today()))
            self.settings.save()
            self.toast("We'll remind you of this again tomorrow")

        return ft.Container(
            bgcolor=SURFACE, border=ft.Border.all(1, LINE_SOFT), border_radius=22,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            content=ft.Column(spacing=0, controls=[
                ft.Container(height=6, **theme_fill(r.theme)),
                ft.Container(
                    padding=ft.Padding.only(left=20, right=20, top=18, bottom=20),
                    content=ft.Column(spacing=10, controls=[
                        ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                            theme_text(r.theme, r.theme.label, upper=True),
                            ft.Text(r.read, size=12, color=TEXT_3, font_family=BODY),
                        ]),
                        ft.Text(r.title, size=21, font_family=HEAD,
                                weight=ft.FontWeight.BOLD, color=WHITE),
                        ft.Text(r.body, size=15, color=TEXT_2, font_family=BODY),
                        *([self.source_link(r)] if r.source_url else []),
                        ft.Container(height=2),
                        ft.Row(spacing=8, controls=[
                            pill_button("Remind me again", again),
                            ft.Container(
                                width=40, height=40, border_radius=20,
                                border=ft.Border.all(1, LINE), alignment=ft.Alignment(0, 0),
                                bgcolor=WHITE if saved else None,
                                content=ft.Icon(ft.Icons.BOOKMARK if saved else ft.Icons.BOOKMARK_BORDER,
                                                size=18, color=BLACK if saved else WHITE),
                                tooltip="Unsave" if saved else "Save",
                                on_click=toggle_save, ink=True),
                        ]),
                    ])),
            ]))

    def source_link(self, r: Reminder) -> ft.Control:
        return ft.Container(
            url=r.source_url, tooltip=r.source_url, border_radius=8, ink=True,
            padding=ft.Padding.symmetric(vertical=4),
            content=ft.Row(tight=True, spacing=6, controls=[
                ft.Icon(ft.Icons.OPEN_IN_NEW, size=14, color=TEXT_3),
                ft.Text(f"Source: {r.source_name}", size=13, color=TEXT_3, font_family=BODY,
                        style=ft.TextStyle(decoration=ft.TextDecoration.UNDERLINE,
                                           decoration_color=TEXT_3)),
            ]))

    def nav(self) -> ft.Control:
        def item(icon, label, screen):
            on = self.screen == screen
            color = WHITE if on else "#8A8A8A"
            return ft.Container(
                width=88, padding=ft.Padding.symmetric(vertical=6), border_radius=12,
                on_click=lambda _: self.go(screen), ink=True,
                content=ft.Column(spacing=3, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                  controls=[ft.Icon(icon, size=22, color=color),
                                            ft.Text(label, size=11, color=color,
                                                    font_family=BODY_SEMI if on else BODY)]))
        return ft.Container(
            border=ft.Border(top=ft.BorderSide(1, "#1F1F1F")),
            padding=ft.Padding.only(top=8, bottom=20),
            content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_AROUND, controls=[
                item(ft.Icons.WB_SUNNY_OUTLINED, "Today", "today"),
                item(ft.Icons.BOOKMARK_BORDER, "Saved", "saved"),
                item(ft.Icons.ALARM, "Brief", "brief"),
            ]))

    # ---- today -----------------------------------------------------------
    def today(self) -> ft.Control:
        now = datetime.now()
        d = now.date()
        picks, live = ai_brief.todays_picks(self.settings, d)
        due_ids = self.settings.due_again(d)
        back_again = [r for r in (lookup(i) for i in due_ids) if r and r not in picks]
        greeting = ("Good morning" if now.hour < 12
                    else "Good afternoon" if now.hour < 18 else "Good evening")

        def pick(theme_id):
            def handler(_):
                self.filter = theme_id
                self.render()
            return handler

        def chip(theme: Theme | None):
            tid = theme.id if theme else "all"
            on = self.filter == tid
            return ft.Container(
                height=38, padding=ft.Padding.symmetric(horizontal=14), border_radius=19,
                bgcolor=WHITE if on else None,
                border=ft.Border.all(1, WHITE if on else LINE),
                on_click=pick(tid), ink=True,
                content=ft.Row(tight=True, spacing=8, controls=([dot(theme)] if theme else []) + [
                    ft.Text(theme.label if theme else "All", size=13, font_family=BODY_SEMI,
                            weight=ft.FontWeight.W_600, color=BLACK if on else WHITE)]))

        shown = [r for r in picks if self.filter in ("all", r.theme.id)]
        shown_again = [r for r in back_again if self.filter in ("all", r.theme.id)]
        n = len(picks)
        if not n:
            sub = "No themes are on. Pick some in Brief."
        elif live:
            sub = "Today's news, one story per theme, found by Claude on the web."
        else:
            sub = f"{n} {'thing' if n == 1 else 'things'} to remember today, one from each theme."

        status: list[ft.Control] = []
        if self.fetching:
            status = [ft.Row(spacing=10, controls=[
                ft.ProgressRing(width=16, height=16, stroke_width=2, color=WHITE),
                ft.Text("Claude is reading today's news...", size=13, color=TEXT_2,
                        font_family=BODY)])]
        elif self.fetch_error and self.settings.ai_enabled:
            status = [ft.Text(f"{self.fetch_error} Showing built-in reminders for now.",
                              size=13, color=TEXT_3, font_family=BODY)]

        feed: list[ft.Control] = []
        if shown_again:
            feed.append(ft.Text("BACK AGAIN", size=12, color=TEXT_3, font_family=BODY_SEMI,
                                style=ft.TextStyle(letter_spacing=0.8)))
            feed += [self.card(r) for r in shown_again]
            feed.append(ft.Text("TODAY", size=12, color=TEXT_3, font_family=BODY_SEMI,
                                style=ft.TextStyle(letter_spacing=0.8)))
        feed += [self.card(r) for r in shown]
        if not feed:
            feed.append(ft.Text("Nothing here today for this theme.", color=TEXT_3,
                                font_family=BODY))

        enabled = [t for t in THEMES if t.id in self.settings.themes]
        return ft.Column(expand=True, spacing=0, controls=[
            ft.Container(padding=ft.Padding.only(left=24, right=24, top=40), content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    ft.Column(spacing=4, controls=[
                        ft.Text(f"{d:%A}, {d.day} {d:%B}".upper(), size=13, color=TEXT_3,
                                font_family=BODY, style=ft.TextStyle(letter_spacing=0.6)),
                        ft.Text(greeting, size=34, font_family=HEAD,
                                weight=ft.FontWeight.BOLD, color=WHITE),
                    ]),
                    ft.Row(spacing=8, controls=[
                        *([round_icon_button(ft.Icons.REFRESH, self.refresh_news,
                                             "Get today's news again")]
                          if self.live_available() else []),
                        round_icon_button(ft.Icons.NOTIFICATIONS_NONE, lambda _: self.go("brief"),
                                          "Morning brief settings"),
                    ]),
                ])),
            ft.Container(padding=ft.Padding.only(left=24, right=24, top=8),
                         content=ft.Column(spacing=8, controls=[
                             ft.Text(sub, size=15, color=TEXT_2, font_family=BODY), *status])),
            ft.Container(padding=ft.Padding.only(left=24, right=24, top=20, bottom=4),
                         content=ft.Row(scroll=ft.ScrollMode.HIDDEN, spacing=8,
                                        controls=[chip(None)] + [chip(t) for t in enabled])),
            ft.Container(expand=True, padding=ft.Padding.only(left=24, right=24, top=14),
                         content=ft.Column(scroll=ft.ScrollMode.AUTO, spacing=14,
                                           controls=feed + [ft.Container(height=12)])),
            self.nav(),
        ])

    # ---- saved -----------------------------------------------------------
    def saved(self) -> ft.Control:
        items = [r for r in (lookup(i) for i in self.settings.saved) if r]
        body: list[ft.Control]
        if items:
            body = [self.card(r) for r in items]
        else:
            body = [ft.Container(padding=ft.Padding.only(top=40), content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12, controls=[
                    ft.Icon(ft.Icons.BOOKMARK_BORDER, size=40, color=TEXT_3),
                    ft.Text("Nothing saved yet", size=18, font_family=HEAD,
                            weight=ft.FontWeight.BOLD, color=WHITE),
                    ft.Text("Tap the bookmark on any reminder to keep it here.",
                            size=14, color=TEXT_2, font_family=BODY,
                            text_align=ft.TextAlign.CENTER),
                ]))]
        return ft.Column(expand=True, spacing=0, controls=[
            ft.Container(padding=ft.Padding.only(left=24, right=24, top=40, bottom=16),
                         content=ft.Column(spacing=4, controls=[
                             ft.Text("Saved", size=34, font_family=HEAD,
                                     weight=ft.FontWeight.BOLD, color=WHITE),
                             ft.Text(f"{len(items)} reminder{'s' if len(items) != 1 else ''} kept",
                                     size=15, color=TEXT_2, font_family=BODY)])),
            ft.Container(expand=True, padding=ft.Padding.symmetric(horizontal=24),
                         content=ft.Column(scroll=ft.ScrollMode.AUTO, spacing=14,
                                           controls=body + [ft.Container(height=12)])),
            self.nav(),
        ])

    # ---- morning brief settings ---------------------------------------------
    def brief_settings(self) -> ft.Control:
        s = self.settings

        def shift(minutes):
            def handler(_):
                s.shift_time(minutes)
                s.save()
                self.render()
            return handler

        def toggle(theme_id):
            def handler(_):
                s.toggle_theme(theme_id)
                s.save()
                self.render()
            return handler

        async def test_send(_):
            title, body = brief_text(ai_brief.todays_picks(s, date.today())[0])
            shown = await send_notification(title, body)
            self.toast("Test notification sent" if shown
                       else "This device can't show notifications here")

        def row(t: Theme):
            on = t.id in s.themes
            label = "Everything else" if t.id == "general" else t.label
            return ft.Container(
                height=60, padding=ft.Padding.symmetric(horizontal=16), border_radius=18,
                bgcolor=SURFACE, border=ft.Border.all(1, LINE_SOFT),
                on_click=toggle(t.id), ink=True,
                content=ft.Row(spacing=14, controls=[
                    ft.Container(width=28, height=28, border_radius=9,
                                 opacity=1 if on else 0.35, **theme_fill(t)),
                    ft.Text(label, size=16, color=WHITE, font_family=BODY, expand=True),
                    ft.Switch(value=on, on_change=toggle(t.id),
                              active_color=BLACK, active_track_color=WHITE,
                              inactive_thumb_color="#8A8A8A", inactive_track_color=LINE,
                              track_outline_color={ft.ControlState.DEFAULT: "#00000000"}),
                ]))

        time_card = ft.Container(
            bgcolor=WHITE, border_radius=22, padding=ft.Padding.symmetric(horizontal=20, vertical=16),
            content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                ft.Column(spacing=0, controls=[
                    ft.Text("SEND IT AT", size=12, color="#525252", font_family=BODY_SEMI,
                            style=ft.TextStyle(letter_spacing=0.8)),
                    ft.Text(s.time_label, size=40, font_family=HEAD,
                            weight=ft.FontWeight.BOLD, color=BLACK),
                ]),
                ft.Row(spacing=8, controls=[
                    ft.Container(width=44, height=44, border_radius=22,
                                 border=ft.Border.all(1.5, BLACK), alignment=ft.Alignment(0, 0),
                                 content=ft.Icon(ft.Icons.REMOVE, color=BLACK, size=20),
                                 on_click=shift(-15), tooltip="15 minutes earlier", ink=True),
                    ft.Container(width=44, height=44, border_radius=22, bgcolor=BLACK,
                                 alignment=ft.Alignment(0, 0),
                                 content=ft.Icon(ft.Icons.ADD, color=WHITE, size=20),
                                 on_click=shift(15), tooltip="15 minutes later", ink=True),
                ]),
            ]))

        n = len(s.themes)
        return ft.Column(expand=True, spacing=0, controls=[
            ft.Container(expand=True, padding=ft.Padding.only(left=24, right=24, top=32),
                         content=ft.Column(scroll=ft.ScrollMode.AUTO, spacing=20, controls=[
                ft.Row([round_icon_button(ft.Icons.ARROW_BACK_IOS_NEW, lambda _: self.go("today"),
                                          "Back to today")]),
                ft.Column(spacing=6, controls=[
                    ft.Text("Morning brief", size=32, font_family=HEAD,
                            weight=ft.FontWeight.BOLD, color=WHITE),
                    ft.Text("One notification when you wake up, with everything you picked.",
                            size=15, color=TEXT_2, font_family=BODY),
                ]),
                time_card,
                ft.Text("THEMES IN MY BRIEF", size=12, color=TEXT_3, font_family=BODY_SEMI,
                        style=ft.TextStyle(letter_spacing=0.8)),
                ft.Column(spacing=10, controls=[row(t) for t in THEMES]),
                section_label("Live news"),
                self.live_news_panel(),
                ft.Row([pill_button("Send a test notification", test_send, filled=False,
                                    height=48, expand=True)]),
                ft.Text(f"{n} of {len(THEMES)} themes, every day at {s.time_label}",
                        size=13, color="#8A8A8A", font_family=BODY,
                        text_align=ft.TextAlign.CENTER, width=MAX_W),
                ft.Container(height=8),
            ])),
            self.nav(),
        ])

    # ---- live news with Claude -------------------------------------------------
    def live_available(self) -> bool:
        return self.settings.ai_enabled and ai_brief.api_key(self.settings) is not None

    def live_news_panel(self) -> ft.Control:
        s = self.settings
        origin = ai_brief.key_origin(s)

        def toggle_ai(_):
            s.ai_enabled = not s.ai_enabled
            s.save()
            self.render()
            if s.ai_enabled:
                self.page.run_task(self.fetch_news)

        def save_key(_):
            value = (self.key_field.value or "").strip() if self.key_field else ""
            if not value:
                self.toast("Paste your Claude API key first")
                return
            s.api_key = value
            s.save()
            self.fetch_error = None
            self.toast("Key saved on this device")
            self.render()
            self.page.run_task(self.fetch_news)

        def remove_key(_):
            s.api_key = None
            s.save()
            self.toast("Key removed from this device")
            self.render()

        switch_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12), border_radius=18,
            bgcolor=SURFACE, border=ft.Border.all(1, LINE_SOFT), on_click=toggle_ai, ink=True,
            content=ft.Row(spacing=14, controls=[
                ft.Container(width=28, height=28, border_radius=9, bgcolor=WHITE,
                             alignment=ft.Alignment(0, 0),
                             content=ft.Icon(ft.Icons.PUBLIC, size=18, color=BLACK)),
                ft.Column(spacing=2, expand=True, controls=[
                    ft.Text("Real news with Claude", size=16, color=WHITE, font_family=BODY),
                    ft.Text("Claude searches the web each morning for one story per theme.",
                            size=12, color=TEXT_3, font_family=BODY)]),
                ft.Switch(value=s.ai_enabled, on_change=toggle_ai,
                          active_color=BLACK, active_track_color=WHITE,
                          inactive_thumb_color="#8A8A8A", inactive_track_color=LINE,
                          track_outline_color={ft.ControlState.DEFAULT: "#00000000"}),
            ]))
        if not s.ai_enabled:
            return switch_row

        if origin == "env":
            key_part: list[ft.Control] = [ft.Text(
                "Using the key from the ANTHROPIC_API_KEY environment variable.",
                size=13, color=TEXT_2, font_family=BODY)]
        elif origin == "saved":
            key_part = [ft.Row(spacing=8, controls=[
                ft.Icon(ft.Icons.CHECK_CIRCLE, size=18, color=WHITE),
                ft.Text(f"Key saved on this device (...{s.api_key[-4:]})", size=13,
                        color=TEXT_2, font_family=BODY, expand=True),
                ft.TextButton(content=ft.Text("Remove", color=WHITE, font_family=BODY_SEMI),
                              on_click=remove_key)])]
        else:
            self.key_field = ft.TextField(
                password=True, can_reveal_password=True, hint_text="sk-ant-...",
                label="Claude API key", label_style=ft.TextStyle(color=TEXT_3),
                hint_style=ft.TextStyle(color="#6B6B6B"), color=WHITE, cursor_color=WHITE,
                border_color=LINE, focused_border_color=WHITE, border_radius=14,
                text_style=ft.TextStyle(font_family=BODY), on_submit=save_key)
            key_part = [
                self.key_field,
                ft.Row([pill_button("Save key", save_key, height=44, expand=True)]),
                ft.Text("Get a key at platform.claude.com. It's stored only on this device. "
                        "Each morning's brief makes a few web searches, about $0.01 each, "
                        "plus model usage.", size=12, color=TEXT_3, font_family=BODY),
            ]
        return ft.Column(spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                         controls=[switch_row, *key_part])

    async def fetch_news(self, force: bool = False):
        if self.fetching:
            return
        if not force and not wants_live_fetch(self.settings, date.today()):
            return
        self.fetching, self.fetch_error = True, None
        self.render()
        try:
            if force:
                try:
                    await ai_brief.fetch_brief(self.settings, date.today())
                except ai_brief.BriefError as exc:
                    self.fetch_error = str(exc)
            else:
                self.fetch_error = await ensure_live(self.settings, date.today())
        finally:
            self.fetching = False
        if self.fetch_error:
            self.toast(self.fetch_error)
        else:
            self.toast("Today's news is ready")
        self.render()

    async def refresh_news(self, _=None):
        await self.fetch_news(force=True)

    # ---- the morning notification while the app is open ------------------
    async def scheduler(self):
        while True:
            try:
                now = datetime.now()
                if is_due(self.settings, now):
                    await send_brief(self.settings, now)
                    self.toast("Your morning brief is ready")
                    if self.screen == "today":
                        self.render()
            except Exception as exc:  # never let the loop die
                print("scheduler:", exc)
            await asyncio.sleep(30)


def main(page: ft.Page):
    page.title = "Remind me"
    page.bgcolor = BLACK
    page.padding = 0
    page.theme_mode = ft.ThemeMode.DARK
    page.fonts = {
        HEAD: "fonts/SpaceGrotesk-Bold.ttf",
        HEAD_MED: "fonts/SpaceGrotesk-Medium.ttf",
        BODY: "fonts/Inter-Regular.ttf",
        BODY_SEMI: "fonts/Inter-SemiBold.ttf",
    }
    page.theme = ft.Theme(font_family=BODY)
    page.dark_theme = ft.Theme(font_family=BODY)
    if page.window is not None and not page.web:
        page.window.width, page.window.height = 420, 860

    app = RemindMeApp(page)
    app.render()
    page.run_task(app.scheduler)
    page.run_task(app.fetch_news)  # today's live news, if it's on and not fetched yet


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
