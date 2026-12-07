#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import sys
import time
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

import httpx
from PIL import Image, ImageChops, ImageDraw
from rich.color import Color
from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Checkbox, Footer, Input, ListItem, ListView, Static

try:
    from textual.app import SystemCommand
except ImportError:
    SystemCommand = None

VERSION = "0.3 beta"
GITHUB_REPO = "xl15kot/PyBotGram"
SESSION_FILE = "pybotgram_session.json"
HISTORY_DIR = Path("pybotgram_history")
CACHE_DIR = Path("pybotgram_cache")
BLACKLIST_FILE = "pybotgram_blacklist.json"
MAX_MSGS = 200

HISTORY_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

DIM = "#7f91a4"
ACCENT = "#5eb5f7"
PALETTE = ["#e17076", "#faa774", "#a695e7", "#7bc862", "#6ec9cb", "#65aadd", "#ee7aae"]

ICONS = {
    "photo": ("\U0001F4F7", "[Photo]"), "sticker": ("\U0001F3AD", "[Sticker]"),
    "document": ("\U0001F4C4", "[Doc]"), "video": ("\U0001F3AC", "[Video]"),
    "audio": ("\U0001F3B5", "[Audio]"), "voice": ("\U0001F3A4", "[Voice]"),
    "animation": ("\U0001F39E", "[GIF]"), "video_note": ("\U0001F3A5", "[Note]"),
    "media": ("\U0001F4E6", "[Media]"), "reply": ("\u21A9", "<-"),
}

KINDS = {
    "photo": "sendPhoto", "document": "sendDocument", "video": "sendVideo",
    "audio": "sendAudio", "voice": "sendVoice", "sticker": "sendSticker",
    "animation": "sendAnimation",
}

ALL_PERMS = {k: True for k in (
    "can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos",
    "can_send_videos", "can_send_video_notes", "can_send_voice_notes", "can_send_polls",
    "can_send_other_messages", "can_add_web_page_previews")}

ALIASES = {
    "h": "help", "b": "back", "q": "quit", "exit": "quit", "wq": "quit", "i": "info",
    "f": "find", "msg": "mes", "bl": "blocklist", "s": "sticker", "p": "photo",
    "d": "document", "v": "video", "a": "audio",
}

HELP = [
    ("click message", "Select it to reply (Esc cancels)"),
    ("/r text", "Reply to last incoming message"),
    ("/fwd @user", "Forward last / selected message"),
    ("/del", "Delete selected / last sent message"),
    ("/mes @user text", "Send to username / ID"),
    ("/send path [cap]", "Auto-detect type and send"),
    ("/p /d /v /a path [cap]", "Photo / document / video / audio"),
    ("/voice path", "Voice message"),
    ("/s path|file_id", "Sticker"),
    ("/info", "Chat info"),
    ("/find text", "Search history"),
    ("/clear  /clearall", "Clear this chat / everything"),
    ("/block [@user]", "Blacklist (no arg = current private chat)"),
    ("/unblock @user", "Remove from blacklist"),
    ("/blocklist", "Show blacklist"),
    ("/ban /unban @user", "Group moderation"),
    ("/kick /mute /unmute", "Group moderation"),
    ("/me", "Bot info"),
    ("/update", "Update from GitHub"),
    ("/emoji", "Toggle emoji icons"),
    ("/logout", "Forget token and quit"),
    ("//text", "Send a message starting with /"),
    ("/q", "Quit"),
]
HELP_KEYS = [
    ("Ctrl+P", "Command palette"), ("Alt+\u2191/\u2193", "Previous / next chat"),
    ("Ctrl+B", "Toggle sidebar"), ("Esc", "Cancel reply / close chat"),
    ("PgUp/PgDn", "Scroll messages"), ("Ctrl+Q", "Quit"),
]

def detect_emoji_support() -> bool:
    lang = (os.environ.get("LANG", "") + os.environ.get("LC_ALL", "")).upper()
    return "UTF-8" in lang or "UTF8" in lang or os.name == "nt" or bool(os.environ.get("WT_SESSION"))


def vt(s: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", s))


def pal(k) -> str:
    n = k if isinstance(k, int) else zlib.crc32(str(k).encode())
    return PALETTE[abs(n) % len(PALETTE)]


def chat_name(c: dict) -> str:
    if c.get("title"):
        return c["title"]
    n = " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x)
    if n:
        return n
    return f"@{c['username']}" if c.get("username") else f"User_{c.get('id', '?')}"


def day_label(ts: int) -> str:
    d = datetime.fromtimestamp(ts).date()
    delta = (datetime.now().date() - d).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    return d.strftime("%d %b %Y")


def img_text(data: bytes, cols: int, rows: int, circle: bool = False) -> Text:
    im = Image.open(io.BytesIO(data))
    im.load()
    im = im.convert("RGBA")
    if circle:
        w, h = im.size
        s = min(w, h)
        im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
        im = im.resize((cols, rows * 2), Image.LANCZOS)
        big = Image.new("L", (cols * 8, rows * 16), 0)
        ImageDraw.Draw(big).ellipse((0, 0, cols * 8 - 1, rows * 16 - 1), fill=255)
        mask = big.resize((cols, rows * 2), Image.LANCZOS)
        im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    else:
        w, h = im.size
        k = min(cols / w, rows * 2 / h)
        nw, nh = max(1, round(w * k)), max(2, round(h * k))
        nh += nh % 2
        im = im.resize((nw, nh), Image.LANCZOS)
    px = im.load()
    W, H = im.size
    out = Text(no_wrap=True, overflow="crop")
    for y in range(0, H, 2):
        if y:
            out.append("\n")
        for x in range(W):
            r1, g1, b1, a1 = px[x, y]
            r2, g2, b2, a2 = px[x, y + 1] if y + 1 < H else (0, 0, 0, 0)
            top, bot = a1 >= 100, a2 >= 100
            if top and bot:
                out.append("\u2580", Style(color=Color.from_rgb(r1, g1, b1), bgcolor=Color.from_rgb(r2, g2, b2)))
            elif top:
                out.append("\u2580", Style(color=Color.from_rgb(r1, g1, b1)))
            elif bot:
                out.append("\u2584", Style(color=Color.from_rgb(r2, g2, b2)))
            else:
                out.append(" ")
    return out


def initials(name: str, cols: int, rows: int, key) -> Text:
    ch = (name.strip().lstrip("@")[:1] or "?").upper()
    lines = [(ch.center(cols) if r == rows // 2 else " " * cols) for r in range(rows)]
    return Text("\n".join(lines), style=Style(color="white", bgcolor=pal(key), bold=True), no_wrap=True)

class ApiError(Exception):
    pass

class Api:
    def __init__(self, token: str):
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}/"
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(40, connect=10), follow_redirects=True)

    @staticmethod
    def _unwrap(r: httpx.Response):
        try:
            d = r.json()
        except Exception:
            raise ApiError(f"HTTP {r.status_code}")
        if not d.get("ok"):
            raise ApiError(d.get("description") or "API error")
        return d["result"]

    async def __call__(self, method: str, **p):
        p = {k: v for k, v in p.items() if v is not None}
        return self._unwrap(await self.http.post(self.base + method, json=p))

    async def upload(self, method: str, data: dict, files: dict):
        return self._unwrap(await self.http.post(self.base + method, data=data, files=files, timeout=300))

    async def download(self, file_id: str) -> bytes:
        f = await self("getFile", file_id=file_id)
        r = await self.http.get(f"https://api.telegram.org/file/bot{self.token}/{f['file_path']}")
        r.raise_for_status()
        return r.content

    async def close(self):
        await self.http.aclose()

class AvatarW(Static):
    def __init__(self, aid, name, cols, rows, **kw):
        super().__init__(**kw)
        self.aid, self.nm, self.cols, self.rows = aid, name, cols, rows
        self.styles.width, self.styles.height = cols, rows

    def on_mount(self):
        self.refresh_av()

    def set(self, aid, name):
        self.aid, self.nm = aid, name
        self.refresh_av()

    def refresh_av(self):
        self.update(self.app.avatar(self.aid, self.nm, self.cols, self.rows))


class Bubble(Vertical):
    def __init__(self, entry: dict, show_name: bool):
        out = entry.get("type") == "out"
        super().__init__(classes="bubble " + ("out" if out else "in"))
        self.e, self.show_name, self.out, self.img = entry, show_name, out, None

    def compose(self) -> ComposeResult:
        e = self.e
        if self.show_name:
            yield Static(Text(e["from"], style=f"bold {pal(e.get('user_id', 0))}", no_wrap=True), classes="bpart")
        if e.get("reply"):
            yield Static(Text("\u2503 " + e["reply"], style=f"italic {DIM}", no_wrap=True, overflow="ellipsis"),
                         classes="bpart bquote")
        if e.get("img_id") or e.get("local"):
            self.img = Static(Text("loading image\u2026", style=DIM), classes="bpart")
            yield self.img
        body = Text(e.get("text", ""))
        meta = e.get("time", "")[:5] + (" edited" if e.get("edited") else "") + (" \u2713" if self.out else "")
        body.append(("  " if body.plain else "") + meta, style=DIM)
        yield Static(body, classes="bpart")

    def on_mount(self):
        if self.img is not None:
            self.run_worker(self.load_img(), exclusive=False)

    async def load_img(self):
        try:
            data = await self.app.image_bytes(self.e)
            small = self.e.get("media_type") == "sticker"
            t = await asyncio.to_thread(img_text, data, 20 if small else 34, 10 if small else 16) if data else None
            box = self.app.query_one("#msgs")
            at_bottom = box.scroll_y >= box.max_scroll_y - 2
            if t is None:
                await self.img.remove()
                return
            self.img.update(t)
            if at_bottom:
                box.call_after_refresh(box.scroll_end, animate=False)
        except Exception:
            pass

    def on_click(self):
        self.app.set_reply(self.e)


class ChatItem(ListItem):
    def __init__(self, cid: int):
        super().__init__()
        self.cid = cid

    def compose(self) -> ComposeResult:
        a = self.app
        i = a.chats[self.cid]
        name = i.get("name", "?")
        shown = ("\u26D4 " if i.get("user_id") in a.blacklist else "") + name
        n = i.get("unread", 0)
        yield Horizontal(
            AvatarW(self.cid, name, 6, 3),
            Vertical(
                Static(Text(shown, style="bold", no_wrap=True, overflow="ellipsis"), classes="ci-name"),
                Static(Text(i.get("last", ""), style=DIM, no_wrap=True, overflow="ellipsis"), classes="ci-last"),
                classes="ci-info"),
            Vertical(
                Static(Text(i.get("time", ""), style=DIM), classes="ci-time"),
                Static(Text(f" {n} ", style="bold white on #5288c1") if n else Text(""), classes="ci-badge"),
                classes="ci-meta"),
            classes="ci")

class TextModal(ModalScreen):
    BINDINGS = [Binding("escape", "close", show=False), Binding("enter", "close", show=False),
                Binding("q", "close", show=False)]

    def __init__(self, title: str, body: Text):
        super().__init__()
        self.t, self.b = title, body

    def compose(self) -> ComposeResult:
        with Vertical(id="mbox"):
            yield Static(Text(self.t, style=f"bold {ACCENT}"), id="mtitle")
            with VerticalScroll(id="mscroll"):
                yield Static(self.b)
            yield Static(Text("Esc to close", style=DIM))

    def action_close(self):
        self.dismiss()


class Confirm(ModalScreen[bool]):
    BINDINGS = [Binding("y", "yes", show=False), Binding("enter", "yes", show=False),
                Binding("n", "no", show=False), Binding("escape", "no", show=False)]

    def __init__(self, q: str):
        super().__init__()
        self.q = q

    def compose(self) -> ComposeResult:
        with Vertical(id="mbox"):
            yield Static(Text(self.q, style="bold"))
            yield Static(Text("y / Enter - yes     n / Esc - no", style=DIM))

    def action_yes(self):
        self.dismiss(True)

    def action_no(self):
        self.dismiss(False)


LOGO = (
    "\u2554\u2550\u2557\u252c \u252c\u2554\u2557 \u250c\u2500\u2510\u250c\u252c\u2510\u2554\u2550\u2557\u252c\u2500\u2510\u250c\u2500\u2510\u250c\u252c\u2510\n"
    "\u2560\u2550\u255d\u2514\u252c\u2518\u2560\u2569\u2557\u2502 \u2502 \u2502 \u2551 \u2566\u251c\u252c\u2518\u251c\u2500\u2524\u2502\u2502\u2502\n"
    "\u2569   \u2534 \u255a\u2550\u255d\u2514\u2500\u2518 \u2534 \u255a\u2550\u255d\u2534\u2514\u2500\u2534 \u2534\u2534 \u2534"
)


class LoginScreen(ModalScreen):
    def __init__(self, error: str = ""):
        super().__init__()
        self.error = error

    def compose(self) -> ComposeResult:
        with Vertical(id="login"):
            yield Static(Text(LOGO, style=f"bold {ACCENT}"), id="logo")
            yield Static(Text(f"Telegram Bot Client  v{VERSION}", style=DIM), id="tag")
            yield Input(placeholder="Bot token  123456:ABC-DEF\u2026", password=True, id="tok")
            yield Checkbox("Remember me", id="rem")
            yield Static(Text(self.error, style="#e17076"), id="lerr")
            yield Static(Text("Enter - sign in    Ctrl+Q - quit", style=DIM))

    @on(Input.Submitted, "#tok")
    def submit(self, ev: Input.Submitted):
        tok = ev.value.strip()
        if tok:
            self.query_one("#lerr", Static).update(Text("Connecting\u2026", style=DIM))
            self.run_worker(self.check(tok), exclusive=True)

    async def check(self, tok: str):
        api = Api(tok)
        try:
            me = await api("getMe")
        except Exception as ex:
            await api.close()
            self.query_one("#lerr", Static).update(Text(str(ex).replace(tok, "***"), style="#e17076"))
            return
        self.dismiss((api, me, self.query_one("#rem", Checkbox).value))

class PyBotGram(App):
    TITLE = "PyBotGram"
    ENABLE_COMMAND_PALETTE = True
    BINDINGS = [
        Binding("escape", "esc", "Back"),
        Binding("alt+up", "step(-1)", "Prev chat"),
        Binding("alt+down", "step(1)", "Next chat"),
        Binding("ctrl+b", "sidebar", "Sidebar"),
        Binding("pageup", "scroll(-1)", show=False),
        Binding("pagedown", "scroll(1)", show=False),
        Binding("ctrl+q", "quit", "Quit"),
    ]
    CSS = f"""
    Screen {{ background: #0e1621; color: #f5f5f5; }}
    #body {{ height: 1fr; }}
    #side {{ width: 38; background: #17212b; border-right: solid #0a1018; }}
    #me {{ height: 4; padding: 1 1 0 1; border-bottom: solid #0e1621; }}
    #meinfo {{ padding-left: 1; width: 1fr; }}
    #metitle {{ text-style: bold; color: {ACCENT}; }}
    #mesub {{ color: {DIM}; }}
    #chats {{ background: #17212b; height: 1fr; }}
    #nochats {{ color: {DIM}; padding: 2; display: none; }}
    ChatItem {{ background: #17212b; height: 3; padding: 0 1; }}
    ChatItem.-highlight, ChatItem.--highlight {{ background: #2b5278; }}
    ListView:focus > ChatItem.-highlight {{ background: #2b5278; }}
    ListView > ChatItem.-hovered {{ background: #202b36; }}
    .ci {{ height: 3; }}
    .ci-info {{ width: 1fr; height: 3; padding-left: 1; }}
    .ci-name, .ci-last {{ width: 100%; height: 1; }}
    .ci-meta {{ width: auto; height: 3; align-horizontal: right; }}
    .ci-time, .ci-badge {{ width: auto; height: 1; }}
    #main {{ width: 1fr; background: #0e1621; }}
    #empty {{ height: 1fr; content-align: center middle; text-align: center; color: {DIM}; }}
    #chatview {{ height: 1fr; display: none; }}
    #head {{ height: 3; background: #17212b; padding: 0 1; }}
    #headinfo {{ padding-left: 1; width: 1fr; }}
    #htitle {{ text-style: bold; }}
    #hsub {{ color: {DIM}; }}
    #msgs {{ height: 1fr; padding: 0 1; scrollbar-size-vertical: 1;
             scrollbar-color: #2b3a4a; scrollbar-background: #0e1621; }}
    .dsep {{ width: 100%; height: 1; text-align: center; color: {DIM}; margin: 1 0 0 0; }}
    .row {{ height: auto; width: 100%; }}
    .row.out {{ align-horizontal: right; }}
    .row.in {{ align-vertical: bottom; }}
    .mav {{ margin-right: 1; margin-bottom: 1; }}
    .bubble {{ width: auto; height: auto; max-width: 75%; padding: 0 1; }}
    .bubble.in {{ background: #182533; border: tall #182533; }}
    .bubble.out {{ background: #2b5278; border: tall #2b5278; }}
    .bubble.sel {{ border: tall {ACCENT}; }}
    .bpart {{ width: auto; height: auto; background: transparent; }}
    #replybar {{ display: none; height: 1; background: #17212b; color: {ACCENT}; padding: 0 2; }}
    #input {{ height: 3; border: none; border-left: thick #5288c1; background: #17212b; padding: 1 2; }}
    #input:focus {{ border: none; border-left: thick {ACCENT}; background: #1c2936; }}
    Footer {{ background: #17212b; }}
    TextModal, Confirm, LoginScreen {{ align: center middle; background: #000000 70%; }}
    #mbox {{ width: 80%; max-width: 86; height: auto; max-height: 85%; background: #17212b;
             border: round #5288c1; padding: 1 2; }}
    #mscroll {{ height: auto; max-height: 30; }}
    #mtitle {{ margin-bottom: 1; }}
    #login {{ width: 60; height: auto; padding: 1 3; background: #17212b; border: round #5288c1; }}
    #logo, #tag {{ width: 100%; text-align: center; }}
    #logo {{ margin-top: 1; }}
    #tag {{ margin-bottom: 1; }}
    #lerr {{ height: auto; margin: 1 0; }}
    """

    def __init__(self):
        super().__init__()
        self.api: Api | None = None
        self.me: dict = {}
        self.token = None
        self.remember = False
        self.use_emoji = detect_emoji_support()
        self.cur: int | None = None
        self.chats: dict[int, dict] = {}
        self.messages: dict[int, list] = {}
        self.blacklist: set[int] = set()
        self.order: list[int] = []
        self.reply_to: dict | None = None
        self.online = True
        self.restart = False
        self.update_ver = ""
        self.av_bytes: dict[int, bytes] = {}
        self.av_state: dict[int, str] = {}
        self.av_tx: dict[tuple, Text] = {}
        self.sem = asyncio.Semaphore(4)
        self.dirty_list = True
        self.dirty_save: set[int] = set()
        self._sig = None
        self._shown: set[int] = set()
        self._selb: Bubble | None = None
        self._chat_lock = asyncio.Lock()
        self._list_lock = asyncio.Lock()
        self._warned = False
        self.load_session()
        self.load_blacklist()
        self.load_history()

    def load_session(self):
        try:
            d = json.loads(Path(SESSION_FILE).read_text())
            self.token, self.remember = d.get("token"), d.get("remember", False)
            self.use_emoji = d.get("use_emoji", self.use_emoji)
        except Exception:
            pass

    def save_session(self):
        p = Path(SESSION_FILE)
        if self.remember and self.token:
            p.write_text(json.dumps({"token": self.token, "remember": True, "use_emoji": self.use_emoji}))
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
        elif p.exists():
            p.unlink()

    def load_blacklist(self):
        try:
            self.blacklist = set(json.loads(Path(BLACKLIST_FILE).read_text()).get("blocked", []))
        except Exception:
            pass

    def save_blacklist(self):
        Path(BLACKLIST_FILE).write_text(json.dumps({"blocked": sorted(self.blacklist)}, indent=2))

    def load_history(self):
        for f in HISTORY_DIR.glob("chat_*.json"):
            try:
                cid = int(f.stem.split("_", 1)[1])
                d = json.loads(f.read_text())
                self.messages[cid] = d.get("messages", [])
                info = d.get("chat_info") or {}
                info["unread"] = 0
                self.chats[cid] = info
                if not info.get("name"):
                    info["name"] = f"User_{cid}"
            except Exception:
                pass

    def save_chat(self, cid: int):
        try:
            (HISTORY_DIR / f"chat_{cid}.json").write_text(json.dumps(
                {"chat_id": cid, "chat_info": self.chats.get(cid, {}),
                 "messages": self.messages.get(cid, [])[-MAX_MSGS:]}, ensure_ascii=False))
        except Exception:
            pass

    def flush(self):
        for cid in list(self.dirty_save):
            self.save_chat(cid)
        self.dirty_save.clear()

    def ico(self, name: str) -> str:
        return ICONS[name][0 if self.use_emoji else 1]

    def toast(self, msg: str, bad: bool = False):
        self.notify(msg, severity="error" if bad else "information", timeout=4)

    def err(self, ex: Exception):
        msg = str(ex) or ex.__class__.__name__
        if self.api:
            msg = msg.replace(self.api.token, "***")
        self.toast(msg, True)

    def need_chat(self) -> int | None:
        if self.cur is None:
            self.toast("Open a chat first", True)
        return self.cur

    def avatar(self, aid, name, cols, rows) -> Text:
        data = self.av_bytes.get(aid)
        if data:
            key = (aid, cols, rows)
            t = self.av_tx.get(key)
            if t is None:
                try:
                    t = img_text(data, cols, rows, circle=True)
                except Exception:
                    t = None
                if t is not None:
                    self.av_tx[key] = t
            if t is not None:
                return t
        elif aid not in self.av_state and self.api:
            self.av_state[aid] = "loading"
            self.run_worker(self.load_avatar(aid), exclusive=False)
        return initials(name, cols, rows, aid)

    async def load_avatar(self, aid: int):
        path = CACHE_DIR / f"av_{aid}.jpg"
        data = None
        try:
            if path.exists() and time.time() - path.stat().st_mtime < 3 * 86400:
                data = path.read_bytes()
            else:
                async with self.sem:
                    if aid > 0:
                        r = await self.api("getUserProfilePhotos", user_id=aid, limit=1)
                        fid = r["photos"][0][0]["file_id"] if r.get("total_count") else None
                    else:
                        c = await self.api("getChat", chat_id=aid)
                        fid = (c.get("photo") or {}).get("small_file_id")
                    if fid:
                        data = await self.api.download(fid)
                        path.write_bytes(data)
        except Exception:
            pass
        self.av_state[aid] = "ok" if data else "none"
        if data:
            self.av_bytes[aid] = data
            for k in [k for k in self.av_tx if k[0] == aid]:
                del self.av_tx[k]
            for w in self.query(AvatarW):
                if w.aid == aid:
                    w.refresh_av()

    async def image_bytes(self, e: dict) -> bytes | None:
        p = e.get("local")
        if p and os.path.exists(p):
            return await asyncio.to_thread(Path(p).read_bytes)
        fid = e.get("img_id")
        if not fid:
            return None
        f = CACHE_DIR / ("im_" + (e.get("img_u") or hashlib.md5(fid.encode()).hexdigest()))
        if f.exists():
            return f.read_bytes()
        async with self.sem:
            try:
                data = await self.api.download(fid)
            except Exception:
                return None
        f.write_bytes(data)
        return data

    def compose(self) -> ComposeResult:
        with Horizontal(id="body"):
            with Vertical(id="side"):
                with Horizontal(id="me"):
                    yield AvatarW(0, "?", 4, 2, id="meav")
                    with Vertical(id="meinfo"):
                        yield Static("PyBotGram", id="metitle")
                        yield Static("", id="mesub")
                yield ListView(id="chats")
                yield Static("No chats yet\n\nWrite to your bot\nin Telegram first", id="nochats")
            with Vertical(id="main"):
                yield Static(Text("Select a chat\n\nCtrl+P - commands   /help - help"), id="empty")
                with Vertical(id="chatview"):
                    with Horizontal(id="head"):
                        yield AvatarW(0, "?", 6, 3, id="headav")
                        with Vertical(id="headinfo"):
                            yield Static("", id="htitle")
                            yield Static("", id="hsub")
                    yield VerticalScroll(id="msgs")
                    yield Static("", id="replybar")
                    yield Input(placeholder="Message\u2026  (/help for commands)", id="input")
        yield Footer()

    def on_mount(self):
        self.boot()

    @work
    async def boot(self):
        res, error = None, ""
        if self.token and self.remember:
            api = Api(self.token)
            try:
                res = (api, await api("getMe"), True)
            except Exception as ex:
                error = str(ex).replace(self.token, "***")
                await api.close()
        if not res:
            res = await self.push_screen_wait(LoginScreen(error))
        self.api, self.me, self.remember = res
        self.token = self.api.token
        self.save_session()
        self.start()

    def start(self):
        self.set_status()
        self.query_one("#meav", AvatarW).set(self.me["id"], self.me.get("first_name", "?"))
        self.query_one("#input", Input).focus()
        self.run_worker(self.poll(), exclusive=False)
        self.run_worker(self.background_update_check(), exclusive=False)
        self.set_interval(0.5, self.tick)
        self.set_interval(5, self.flush)

    def set_status(self):
        dot = Text("\u25CF ", style="#7bc862" if self.online else "#e17076")
        sub = Text(f"@{self.me.get('username', '-')}  ", style=DIM)
        t = Text.assemble(sub, dot, ("online" if self.online else "reconnecting", DIM))
        if self.update_ver:
            t.append(f"  \u2191 v{self.update_ver}", style="#7bc862")
        self.query_one("#mesub", Static).update(t)

    async def tick(self):
        if self.dirty_list:
            self.dirty_list = False
            await self.refresh_list()

    async def poll(self):
        offset = 0
        while True:
            try:
                ups = await self.api("getUpdates", offset=offset, timeout=25,
                                     allowed_updates=["message", "edited_message", "channel_post"])
                if not self.online:
                    self.online = True
                    self.set_status()
                for u in ups:
                    offset = u["update_id"] + 1
                    try:
                        await self.on_update(u)
                    except Exception as ex:
                        self.err(ex)
            except asyncio.CancelledError:
                raise
            except Exception as ex:
                if self.online:
                    self.online = False
                    self.set_status()
                if ("webhook" in str(ex).lower() or "conflict" in str(ex).lower()) and not self._warned:
                    self._warned = True
                    self.toast("getUpdates conflict: another client or a webhook uses this bot", True)
                await asyncio.sleep(4)

    def describe(self, m: dict):
        if m.get("text"):
            return m["text"], None, None, None
        cap = m.get("caption") or ""

        def thumb(o):
            t = o.get("thumbnail") or o.get("thumb")
            return (t["file_id"], t.get("file_unique_id")) if t else None

        def lab(kind, extra=""):
            s = f"{self.ico(kind)} {extra}".strip()
            return f"{s}\n{cap}" if cap else s

        if m.get("photo"):
            sizes = m["photo"]
            s = next((p for p in sizes if p["width"] >= 320), sizes[-1])
            return lab("photo"), "photo", sizes[-1]["file_id"], (s["file_id"], s.get("file_unique_id"))
        if m.get("sticker"):
            s = m["sticker"]
            img = thumb(s) if (s.get("is_animated") or s.get("is_video")) else (s["file_id"], s.get("file_unique_id"))
            return lab("sticker", s.get("emoji", "")), "sticker", s["file_id"], img
        if m.get("document"):
            d = m["document"]
            return lab("document", d.get("file_name", "file")), "document", d["file_id"], thumb(d)
        if m.get("video"):
            d = m["video"]
            return lab("video", d.get("file_name", "video")), "video", d["file_id"], thumb(d)
        if m.get("audio"):
            d = m["audio"]
            return lab("audio", d.get("file_name") or d.get("title", "audio")), "audio", d["file_id"], None
        if m.get("voice"):
            return lab("voice"), "voice", m["voice"]["file_id"], None
        if m.get("animation"):
            d = m["animation"]
            return lab("animation"), "animation", d["file_id"], thumb(d)
        if m.get("video_note"):
            d = m["video_note"]
            return lab("video_note"), "video_note", d["file_id"], thumb(d)
        return lab("media"), "unknown", None, None

    async def on_update(self, u: dict):
        edited = "edited_message" in u
        m = u.get("message") or u.get("edited_message") or u.get("channel_post")
        if not m:
            return
        chat = m["chat"]
        cid = chat["id"]
        frm = m.get("from") or {}
        uid = frm.get("id", cid)
        if uid in self.blacklist:
            return
        sender = chat_name(frm) if frm else chat_name(chat)
        text, mt, fid, img = self.describe(m)
        info = self.chats.setdefault(cid, {})
        info.update(name=chat_name(chat), type=chat.get("type", "private"), username=chat.get("username"))
        if chat.get("type") == "private":
            info["user_id"] = cid
        msgs = self.messages.setdefault(cid, [])
        if edited:
            for e in msgs:
                if e.get("msg_id") == m["message_id"]:
                    e["text"], e["edited"] = text, True
                    self.dirty_save.add(cid)
                    if cid == self.cur:
                        await self.render_chat()
                    return
        ts = int(m.get("date", time.time()))
        e = {"from": sender, "text": text, "time": datetime.fromtimestamp(ts).strftime("%H:%M:%S"), "ts": ts,
             "type": "in", "msg_id": m["message_id"], "user_id": uid, "username": frm.get("username")}
        if mt:
            e["media_type"], e["file_id"] = mt, fid
        if img:
            e["img_id"], e["img_u"] = img
        rt = m.get("reply_to_message")
        if rt:
            e["reply"] = f"{chat_name(rt.get('from') or rt['chat'])}: {self.describe(rt)[0][:40]}".replace("\n", " ")
        flat = text.replace("\n", " ")
        info["last"] = f"{sender}: {flat}" if cid < 0 else flat
        info["time"], info["ts"] = e["time"][:5], ts
        if cid != self.cur:
            info["unread"] = info.get("unread", 0) + 1
        msgs.append(e)
        del msgs[:-MAX_MSGS]
        self.dirty_save.add(cid)
        self.dirty_list = True
        if cid == self.cur:
            await self.append_entry(e)

    async def refresh_list(self):
        async with self._list_lock:
            lv = self.query_one("#chats", ListView)
            order = sorted(self.chats, key=lambda c: self.chats[c].get("ts", 0), reverse=True)
            sig = tuple((c, self.chats[c].get("last"), self.chats[c].get("time"), self.chats[c].get("unread", 0),
                         self.chats[c].get("user_id") in self.blacklist) for c in order)
            self.query_one("#nochats").display = not order
            if sig == self._sig:
                return
            self._sig = sig
            keep = self.order[lv.index] if lv.index is not None and lv.index < len(self.order) else self.cur
            self.order = order
            await lv.clear()
            if order:
                await lv.extend([ChatItem(c) for c in order])
                target = keep if keep in order else self.cur
                lv.index = order.index(target) if target in order else 0

    @on(ListView.Selected, "#chats")
    async def chat_selected(self, ev: ListView.Selected):
        if isinstance(ev.item, ChatItem):
            await self.open_chat(ev.item.cid)

    async def open_chat(self, cid: int):
        self.cur = cid
        self.chats[cid]["unread"] = 0
        self.clear_reply()
        self.dirty_list = True
        self.query_one("#empty").display = False
        self.query_one("#chatview").display = True
        info = self.chats[cid]
        name = info.get("name", "?")
        self.query_one("#headav", AvatarW).set(cid, name)
        self.query_one("#htitle", Static).update(Text(name, no_wrap=True, overflow="ellipsis"))
        kind = info.get("type") or ("private" if cid > 0 else "group")
        sub = f"@{info['username']}" if info.get("username") else kind
        self.query_one("#hsub", Static).update(Text(sub, style=DIM))
        if cid < 0:
            self.run_worker(self.member_count(cid), exclusive=False)
        await self.render_chat()
        self.query_one("#input", Input).focus()

    async def member_count(self, cid: int):
        try:
            n = await self.api("getChatMemberCount", chat_id=cid)
            if cid == self.cur:
                kind = self.chats[cid].get("type", "group")
                self.query_one("#hsub", Static).update(Text(f"{kind} \u00B7 {n} members", style=DIM))
        except Exception:
            pass

    def rows_for(self, e: dict, prev: dict | None) -> list:
        rows = []
        if e.get("ts") and (not prev or not prev.get("ts") or day_label(prev["ts"]) != day_label(e["ts"])):
            rows.append(Static(Text(day_label(e["ts"])), classes="dsep"))
        out = e.get("type") == "out"
        grp = self.cur is not None and self.cur < 0 and not out
        kids = []
        if grp:
            kids.append(AvatarW(e.get("user_id", self.cur), e["from"], 4, 2, classes="mav"))
        kids.append(Bubble(e, grp))
        rows.append(Horizontal(*kids, classes="row out" if out else "row in"))
        return rows

    async def render_chat(self):
        async with self._chat_lock:
            box = self.query_one("#msgs", VerticalScroll)
            await box.remove_children()
            self._selb = None
            widgets, prev = [], None
            shown = self.messages.get(self.cur, [])[-80:]
            for e in shown:
                widgets += self.rows_for(e, prev)
                prev = e
            self._shown = {id(e) for e in shown}
            if widgets:
                await box.mount_all(widgets)
            box.call_after_refresh(box.scroll_end, animate=False)

    async def append_entry(self, e: dict):
        async with self._chat_lock:
            if id(e) in self._shown:
                return
            self._shown.add(id(e))
            msgs = self.messages.get(self.cur, [])
            idx = next((i for i, x in enumerate(msgs) if x is e), 0)
            prev = msgs[idx - 1] if idx else None
            box = self.query_one("#msgs", VerticalScroll)
            at_bottom = box.scroll_y >= box.max_scroll_y - 2
            await box.mount(*self.rows_for(e, prev))
            if at_bottom or e.get("type") == "out":
                box.call_after_refresh(box.scroll_end, animate=False)

    def set_reply(self, e: dict):
        if self._selb is not None:
            self._selb.remove_class("sel")
        self.reply_to = e
        bar = self.query_one("#replybar", Static)
        t = Text(f"{self.ico('reply')} {e['from']}: ", style=f"bold {ACCENT}")
        t.append(e.get("text", "").replace("\n", " ")[:70], style=DIM)
        t.append("   (Esc to cancel)", style=DIM)
        bar.update(t)
        bar.display = True
        for b in self.query(Bubble):
            if b.e is e:
                b.add_class("sel")
                self._selb = b
        self.query_one("#input", Input).focus()

    def clear_reply(self):
        if self._selb is not None:
            self._selb.remove_class("sel")
            self._selb = None
        self.reply_to = None
        self.query_one("#replybar").display = False

    def reply_params(self):
        return {"message_id": self.reply_to["msg_id"]} if self.reply_to and self.reply_to.get("msg_id") else None

    def reply_quote(self):
        r = self.reply_to
        return f"{r['from']}: {r.get('text', '')[:40]}".replace("\n", " ") if r else None

    def action_esc(self):
        if self.reply_to:
            self.clear_reply()
        elif self.cur is not None:
            self.cur = None
            self.query_one("#chatview").display = False
            self.query_one("#empty").display = True
            self.query_one("#chats").focus()

    def action_sidebar(self):
        s = self.query_one("#side")
        s.display = not s.display

    def action_scroll(self, d: int):
        box = self.query_one("#msgs", VerticalScroll)
        box.scroll_page_down() if d > 0 else box.scroll_page_up()

    async def action_step(self, d: int):
        if not self.order:
            return
        i = self.order.index(self.cur) + d if self.cur in self.order else 0
        await self.open_chat(self.order[i % len(self.order)])

    async def action_quit(self):
        self.flush()
        if self.api:
            try:
                await self.api.close()
            except Exception:
                pass
        self.exit()

    def get_system_commands(self, screen):
        yield from super().get_system_commands(screen)
        if SystemCommand is None:
            return
        for title, help_, fn in (
            ("Help", "Commands and shortcuts", self.cmd_help),
            ("Bot info", "Show bot account", self.cmd_me),
            ("Blacklist", "Show blocked users", self.cmd_blocklist),
            ("Check for updates", "Update from GitHub", self.cmd_update),
            ("Toggle emoji", "Emoji icons on/off", self.cmd_emoji),
            ("Clear all history", "Delete local history", self.cmd_clearall),
            ("Logout", "Forget token and quit", self.cmd_logout),
        ):
            yield SystemCommand(title, help_, (lambda f=fn: self.run_worker(f(""))))

    @on(Input.Submitted, "#input")
    async def submitted(self, ev: Input.Submitted):
        raw = ev.value.strip()
        ev.input.value = ""
        if raw:
            await self.handle(raw)

    async def handle(self, raw: str):
        if raw.startswith("//"):
            return await self.send_text(raw[1:])
        if raw[0] in "/:":
            cmd, _, arg = raw[1:].partition(" ")
            cmd = ALIASES.get(cmd.lower(), cmd.lower())
            fn = getattr(self, "cmd_" + cmd, None) if cmd.isalpha() else None
            if fn:
                return await fn(arg.strip())
            if raw[0] == "/":
                return self.toast(f"Unknown command /{cmd}. Use //text to send a leading slash.", True)
        await self.send_text(raw)

    async def record_out(self, cid: int, text: str, mid: int, **extra):
        now = datetime.now()
        e = {"from": "You", "text": text, "time": now.strftime("%H:%M:%S"), "ts": int(now.timestamp()),
             "type": "out", "msg_id": mid, "user_id": self.me["id"], **extra}
        if self.reply_to and cid == self.cur:
            e["reply"] = self.reply_quote()
        msgs = self.messages.setdefault(cid, [])
        msgs.append(e)
        del msgs[:-MAX_MSGS]
        info = self.chats.setdefault(cid, {"name": str(cid)})
        info.update(last="You: " + text.replace("\n", " "), time=e["time"][:5], ts=e["ts"])
        self.dirty_save.add(cid)
        self.dirty_list = True
        if cid == self.cur:
            await self.append_entry(e)
            self.clear_reply()

    async def send_text(self, text: str):
        cid = self.need_chat()
        if cid is None:
            return
        try:
            r = await self.api("sendMessage", chat_id=cid, text=text, reply_parameters=self.reply_params())
        except Exception as ex:
            return self.err(ex)
        await self.record_out(cid, text, r["message_id"])

    @staticmethod
    def guess_kind(path: Path) -> str:
        ext = path.suffix.lower()
        if ext == ".gif":
            return "animation"
        if ext in {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tiff"}:
            return "photo"
        if ext in {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm"}:
            return "video"
        if ext == ".oga":
            return "voice"
        if ext in {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"}:
            return "audio"
        return "document"

    async def send_file(self, kind: str, arg: str):
        cid = self.need_chat()
        if cid is None:
            return
        try:
            parts = shlex.split(arg, posix=(os.name != "nt"))
        except ValueError:
            parts = arg.split(" ", 1)
        if not parts:
            return self.toast("Usage: /p path [caption]", True)
        raw, cap = parts[0].strip("'\""), " ".join(parts[1:])
        p = Path(raw).expanduser()
        method, field = KINDS[kind], kind
        rp = self.reply_params()
        try:
            if p.is_file():
                data = {"chat_id": str(cid)}
                if cap:
                    data["caption"] = cap
                if rp:
                    data["reply_parameters"] = json.dumps(rp)
                with open(p, "rb") as f:
                    r = await self.api.upload(method, data, {field: (p.name, f)})
                label = f"{self.ico(kind)} {p.name}"
                local = str(p.resolve()) if kind == "photo" or (kind == "sticker" and p.suffix.lower() == ".webp") else None
            elif kind == "sticker":
                r = await self.api(method, chat_id=cid, sticker=raw, reply_parameters=rp)
                label, local = self.ico("sticker"), None
            else:
                return self.toast(f"File not found: {raw}", True)
        except Exception as ex:
            return self.err(ex)
        extra = {"media_type": kind}
        if local:
            extra["local"] = local
        await self.record_out(cid, label + (f"\n{cap}" if cap else ""), r["message_id"], **extra)

    async def cmd_photo(self, a): await self.send_file("photo", a)
    async def cmd_document(self, a): await self.send_file("document", a)
    async def cmd_video(self, a): await self.send_file("video", a)
    async def cmd_audio(self, a): await self.send_file("audio", a)
    async def cmd_voice(self, a): await self.send_file("voice", a)
    async def cmd_sticker(self, a): await self.send_file("sticker", a)

    async def cmd_send(self, arg):
        first = arg.strip().split(" ", 1)[0].strip("'\"")
        await self.send_file(self.guess_kind(Path(first)) if first else "document", arg)

    async def cmd_r(self, arg):
        if not arg:
            return self.toast("Usage: /r text", True)
        if self.cur is None:
            return self.need_chat()
        if not self.reply_to:
            last = next((e for e in reversed(self.messages.get(self.cur, [])) if e.get("type") == "in"), None)
            if not last:
                return self.toast("Nothing to reply to", True)
            self.reply_to = last
        await self.send_text(arg)

    async def resolve_chat(self, target: str):
        s = target.lstrip("@")
        if s.lstrip("-").isdigit():
            return int(s), f"ID{s}"
        try:
            c = await self.api("getChat", chat_id=f"@{s}")
            return c["id"], chat_name(c)
        except Exception:
            return None, None

    def message_target(self):
        if self.reply_to:
            return self.reply_to
        return next((e for e in reversed(self.messages.get(self.cur, [])) if e.get("type") == "in" and e.get("msg_id")), None)

    async def cmd_fwd(self, arg):
        if self.need_chat() is None:
            return
        if not arg:
            return self.toast("Usage: /fwd @user", True)
        e = self.message_target()
        if not e:
            return self.toast("Nothing to forward", True)
        tid, tn = await self.resolve_chat(arg)
        if not tid:
            return self.toast("Target not found", True)
        try:
            await self.api("forwardMessage", chat_id=tid, from_chat_id=self.cur, message_id=e["msg_id"])
            self.toast(f"Forwarded to {tn}")
        except Exception as ex:
            self.err(ex)

    async def cmd_del(self, arg):
        cid = self.need_chat()
        if cid is None:
            return
        msgs = self.messages.get(cid, [])
        e = self.reply_to if self.reply_to and self.reply_to.get("type") == "out" else \
            next((x for x in reversed(msgs) if x.get("type") == "out" and x.get("msg_id")), None)
        if not e:
            return self.toast("Nothing to delete", True)
        try:
            await self.api("deleteMessage", chat_id=cid, message_id=e["msg_id"])
        except Exception as ex:
            return self.err(ex)
        msgs[:] = [x for x in msgs if x is not e]
        self.clear_reply()
        self.dirty_save.add(cid)
        await self.render_chat()
        self.toast("Deleted")

    async def cmd_mes(self, arg):
        target, _, text = arg.partition(" ")
        if not target or not text.strip():
            return self.toast("Usage: /mes @user text", True)
        s = target.lstrip("@")
        try:
            r = await self.api("sendMessage", chat_id=int(s) if s.lstrip("-").isdigit() else f"@{s}", text=text.strip())
        except Exception as ex:
            return self.err(ex)
        cid = r["chat"]["id"]
        self.chats.setdefault(cid, {}).update(name=chat_name(r["chat"]), type=r["chat"].get("type", "private"),
                                              username=r["chat"].get("username"))
        if cid > 0:
            self.chats[cid]["user_id"] = cid
        await self.open_chat(cid)
        await self.record_out(cid, text.strip(), r["message_id"])


    async def cmd_help(self, arg):
        t = Text()
        for k, d in HELP_KEYS + [("", "")] + HELP:
            if not k:
                t.append("\n")
                continue
            t.append(f"{k:<24}", style=f"bold {ACCENT}")
            t.append(d + "\n")
        self.push_screen(TextModal(f"PyBotGram v{VERSION}", t))

    async def cmd_me(self, arg):
        m = self.me
        t = Text()
        for k, v in (("Name", " ".join(x for x in (m.get("first_name"), m.get("last_name")) if x)), ("ID", m["id"]),
                     ("Username", f"@{m['username']}" if m.get("username") else "-"), ("Version", f"v{VERSION}")):
            t.append(f"{k:<10}", style=f"bold {ACCENT}")
            t.append(f"{v}\n")
        self.push_screen(TextModal("Bot info", t))

    async def cmd_info(self, arg):
        cid = self.need_chat()
        if cid is None:
            return
        i = self.chats.get(cid, {})
        rows = [("Name", i.get("name", "-")), ("ID", cid)]
        try:
            c = await self.api("getChat", chat_id=cid)
            rows.append(("Type", c.get("type")))
            if c.get("username"):
                rows.append(("Username", "@" + c["username"]))
            if c.get("description") or c.get("bio"):
                rows.append(("About", (c.get("description") or c.get("bio"))[:200]))
            if cid < 0:
                rows.append(("Members", await self.api("getChatMemberCount", chat_id=cid)))
        except Exception:
            pass
        rows.append(("Stored", f"{len(self.messages.get(cid, []))} msgs"))
        t = Text()
        for k, v in rows:
            t.append(f"{k:<10}", style=f"bold {ACCENT}")
            t.append(f"{v}\n")
        self.push_screen(TextModal("Chat info", t))

    async def cmd_find(self, arg):
        if not arg:
            return self.toast("Usage: /find text", True)
        q = arg.lower()
        scope = [self.cur] if self.cur is not None else list(self.messages)
        t, n = Text(), 0
        for cid in scope:
            for e in self.messages.get(cid, []):
                if q in e.get("text", "").lower():
                    n += 1
                    if n <= 40:
                        arrow = "\u2192" if e.get("type") == "out" else "\u2190"
                        where = f"{self.chats.get(cid, {}).get('name', cid)[:14]} " if self.cur is None else ""
                        t.append(f"[{e['time'][:5]}] {arrow} {where}{e['from'][:14]}: ", style=DIM)
                        t.append(e["text"].replace("\n", " ")[:70] + "\n")
        if not n:
            t.append("No results", style=DIM)
        self.push_screen(TextModal(f'Search "{arg}" ({n})', t))

    def ask(self, q: str, fn):
        self.push_screen(Confirm(q), lambda ok: ok and self.run_worker(fn()))

    async def cmd_clear(self, arg):
        cid = self.need_chat()
        if cid is None:
            return

        async def go():
            self.messages[cid] = []
            self.chats[cid].update(last="", time="")
            (HISTORY_DIR / f"chat_{cid}.json").unlink(missing_ok=True)
            self.dirty_save.discard(cid)
            self.dirty_list = True
            await self.render_chat()
        self.ask("Clear this chat's local history?", go)

    async def cmd_clearall(self, arg):
        async def go():
            self.messages.clear()
            self.chats.clear()
            self.dirty_save.clear()
            for f in HISTORY_DIR.glob("chat_*.json"):
                f.unlink()
            self.cur = None
            self.query_one("#chatview").display = False
            self.query_one("#empty").display = True
            self.dirty_list = True
            self._sig = None
        self.ask("Delete ALL local history?", go)

    async def resolve_user(self, arg: str) -> int | None:
        s = arg.lstrip("@")
        if s.lstrip("-").isdigit():
            return int(s)
        low = s.lower()
        for cid, i in self.chats.items():
            if cid > 0 and ((i.get("username") or "").lower() == low or i.get("name", "").lstrip("@").lower() == low):
                return cid
        for e in self.messages.get(self.cur, []):
            if e.get("user_id") and ((e.get("username") or "").lower() == low or e["from"].lower() == low):
                return e["user_id"]
        if self.cur is not None and self.cur < 0:
            try:
                for m in await self.api("getChatAdministrators", chat_id=self.cur):
                    u = m["user"]
                    if (u.get("username") or "").lower() == low or u.get("first_name", "").lower() == low:
                        return u["id"]
            except Exception:
                pass
        try:
            return (await self.api("getChat", chat_id=f"@{s}"))["id"]
        except Exception:
            return None

    async def cmd_block(self, arg):
        uid = await self.resolve_user(arg) if arg else (self.cur if self.cur and self.cur > 0 else None)
        if not uid:
            return self.toast("User not found (usage: /block @user)", True)
        self.blacklist.add(uid)
        self.save_blacklist()
        self._sig = None
        self.dirty_list = True
        self.toast(f"Blocked {uid}")

    async def cmd_unblock(self, arg):
        uid = await self.resolve_user(arg) if arg else None
        if uid not in self.blacklist:
            return self.toast("Not in blacklist", True)
        self.blacklist.discard(uid)
        self.save_blacklist()
        self._sig = None
        self.dirty_list = True
        self.toast(f"Unblocked {uid}")

    async def cmd_blocklist(self, arg):
        t = Text()
        names = {i.get("user_id"): i.get("name") for i in self.chats.values()}
        for uid in sorted(self.blacklist):
            t.append("\u25CF ", style="#e17076")
            t.append(f"{uid}  {names.get(uid) or ''}\n")
        if not self.blacklist:
            t.append("Blacklist is empty", style=DIM)
        t.append("\n/block @user  /unblock @user", style=DIM)
        self.push_screen(TextModal(f"Blacklist ({len(self.blacklist)})", t))

    async def admin(self, arg: str, label: str, calls: list):
        cid = self.need_chat()
        if cid is None:
            return
        if cid > 0:
            return self.toast("Open a group first", True)
        if not arg:
            return self.toast(f"Usage: /{label.lower()} @user", True)
        uid = await self.resolve_user(arg)
        if not uid:
            return self.toast("User not found", True)
        try:
            for method, extra in calls:
                await self.api(method, chat_id=cid, user_id=uid, **extra)
            self.toast(f"{label} {uid}")
        except Exception as ex:
            self.err(ex)

    async def cmd_ban(self, a): await self.admin(a, "Ban", [("banChatMember", {})])
    async def cmd_unban(self, a): await self.admin(a, "Unban", [("unbanChatMember", {"only_if_banned": True})])
    async def cmd_kick(self, a): await self.admin(a, "Kick", [("banChatMember", {}), ("unbanChatMember", {})])
    async def cmd_mute(self, a): await self.admin(a, "Mute", [("restrictChatMember", {"permissions": {"can_send_messages": False}})])
    async def cmd_unmute(self, a): await self.admin(a, "Unmute", [("restrictChatMember", {"permissions": ALL_PERMS})])

    async def cmd_back(self, arg):
        self.cur = 1 if False else self.cur
        self.action_esc() if not self.reply_to else self.clear_reply()

    async def cmd_quit(self, arg):
        await self.action_quit()

    async def cmd_emoji(self, arg):
        self.use_emoji = not self.use_emoji
        self.save_session()
        self.toast(f"Emoji {'ON' if self.use_emoji else 'OFF'}")

    async def cmd_logout(self, arg):
        async def go():
            self.remember, self.token = False, None
            self.save_session()
            await self.action_quit()
        self.ask("Forget token and quit?", go)

    async def check_update(self):
        try:
            r = await self.api.http.get(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                                        headers={"User-Agent": "PyBotGram"}, timeout=10)
            d = r.json()
            tag = d.get("tag_name", "").lstrip("v")
            if tag and vt(tag) > vt(VERSION):
                return tag, d.get("zipball_url")
        except Exception:
            pass
        return None, None

    async def background_update_check(self):
        await asyncio.sleep(3)
        ver, _ = await self.check_update()
        if ver:
            self.update_ver = ver
            self.set_status()
            self.toast(f"Update v{ver} available - run /update")

    async def cmd_update(self, arg):
        ver, url = await self.check_update()
        if not url:
            return self.toast("You are up to date")
        self.toast(f"Downloading v{ver}\u2026")
        try:
            r = await self.api.http.get(url, headers={"User-Agent": "PyBotGram"}, timeout=60)
            z = zipfile.ZipFile(io.BytesIO(r.content))
            done = False
            for name in z.namelist():
                fn = Path(name).name
                if fn in ("main.py", "README.md", "requirements.txt") and name.count("/") == 1:
                    dst = Path(fn)
                    if dst.exists():
                        shutil.copy2(dst, f"{dst}.bak")
                    dst.write_bytes(z.read(name))
                    done = done or fn == "main.py"
        except Exception as ex:
            return self.err(ex)
        if done:
            self.restart = True
            await self.action_quit()
        else:
            self.toast("main.py not found in release", True)


def main():
    app = PyBotGram()
    app.run()
    if app.restart:
        os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    main()
