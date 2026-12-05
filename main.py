import ast
import datetime
import json
import math
import operator
import os
import random
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import (Color, Ellipse, Line, PopMatrix, PushMatrix,
                           Rectangle, Rotate)
from kivy.metrics import dp, sp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import escape_markup

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    SSL_CTX = None

PRESETS = {
    "Groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta/openai",
               "gemini-3.8-flash"),
}

GREETING = "Hello! How can I help you?"
IMAGE_URL = "https://image.pollinations.ai/prompt/"

OFFLINE_FALLBACK = ("I am offline right now. I saved your message and I will "
                    "answer it as soon as the internet is back.")

JOKES = [
    "Why did the phone go to school? It wanted to be smarter.",
    "Why did the scarecrow win a prize? He was outstanding in his field.",
    "I told my computer I needed a break. Now it will not stop sending me "
    "vacation ads.",
    "Why do bees have sticky hair? Because they use honeycombs.",
    "What do you call a sleeping bull? A bulldozer.",
    "Why was the math book sad? It had too many problems.",
    "I would tell you a construction joke, but I am still working on it.",
    "Why did the banana go to the doctor? It was not peeling well.",
]

MARKET_URL = "https://data-api.binance.vision/api/v3/"
COINS = ("BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT")
FRAMES = ("15m", "1h", "4h", "1d")
FEE = 0.001
START_CASH = 1000.0

RETIRED_MODELS = ("gemini-2.5-flash",)
PICTURE_KINDS = ("Picture", "Cartoon")
CREATE_MODES = ("Auto", "Picture", "Cartoon", "Song (lyrics)", "Sermon",
                "Comedy", "Story", "Social post")
CREATE_WELCOME = ("Tell me what to create, like in a chat. Try: draw a red "
                  "apple, write a song about hope, preach about faith, tell "
                  "a funny story. You can also say hello. Videos are not "
                  "available yet.")
TEXT_KINDS = {
    "Song (lyrics)": (
        "Write original song lyrics about this idea. Give a title, two "
        "verses, a chorus and a short bridge. Do not copy any existing "
        "song. Idea: "),
    "Sermon": (
        "Write a short, warm preaching message on this topic. Give a "
        "title, an opening, three main points with simple everyday "
        "examples, and a closing with an encouraging call to action. "
        "Topic: "),
    "Comedy": (
        "Write a short, clean, family-friendly stand-up comedy script "
        "about this topic. Include a funny opening and a strong ending. "
        "Topic: "),
    "Story": (
        "Write a short story with a beginning, a middle and an ending "
        "about this idea. Idea: "),
    "Social post": (
        "Create social media content about this topic: a catchy caption, "
        "five hashtags, and a short video script idea. Topic: "),
}


# ---------- helpers ----------

def data_path(name):
    return os.path.join(App.get_running_app().user_data_dir, name)


def load_json(name, default):
    try:
        with open(data_path(name)) as f:
            return json.load(f)
    except Exception:
        return default


def save_json(name, data):
    try:
        with open(data_path(name), "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def load_settings():
    s = load_json("settings.json", {})
    if s.get("model") in RETIRED_MODELS:
        s["model"] = PRESETS["Gemini"][1]
        save_json("settings.json", s)
    return s


def save_settings(data):
    save_json("settings.json", data)


def embedded_key():
    """Key added at build time (kept out of the public code)."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "novia_secret.json")) as f:
            return json.load(f).get("api_key", "").strip()
    except Exception:
        return ""


def get_settings():
    s = dict(load_settings())
    if not s.get("api_key"):
        s["api_key"] = embedded_key()
    if not s.get("base_url"):
        s["base_url"] = PRESETS["Gemini"][0]
    if not s.get("model"):
        s["model"] = PRESETS["Gemini"][1]
    return s


_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg,
}


def calc(expr):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            right = ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(right) > 100:
                raise ValueError("too big")
            return _OPS[type(n.op)](ev(n.left), right)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("not maths")
    return ev(ast.parse(expr, mode="eval"))


def offline_reply(text):
    """Very small helper that works without internet."""
    low = text.lower()
    now = datetime.datetime.now()
    cleaned = re.sub(r"[^0-9.+\-*/()%\s]", "", text).strip()
    if re.search(r"\d\s*[+\-*/%]\s*\d", cleaned):
        try:
            value = calc(cleaned)
            if isinstance(value, float):
                value = round(value, 6)
            return "I am offline, but I can do maths: " + str(value)
        except Exception:
            pass
    if "time" in low:
        return "I am offline. The time is " + now.strftime("%H:%M") + "."
    if "date" in low or "today" in low or "day" in low:
        return "I am offline. Today is " + now.strftime("%A, %d %B %Y") + "."
    words = re.findall(r"[a-z]+", low)
    if "good morning" in low or "good afternoon" in low or "good evening" in low \
            or (words and words[0] in ("hello", "hi", "hey", "greetings")):
        part = ("Good morning" if now.hour < 12 else
                "Good afternoon" if now.hour < 18 else "Good evening")
        return (part + "! I am offline right now, but I can tell you the "
                "time and date and do simple maths.")
    if "joke" in low:
        return random.choice(JOKES)
    if "thank" in low:
        return "You are welcome!"
    if "how are you" in low:
        return "I am doing well, thank you. I am offline right now though."
    return OFFLINE_FALLBACK


def system_prompt():
    now = datetime.datetime.now()
    return (
        "You are NOVIA, a friendly, smart AI assistant inside a phone app. "
        "Today is " + now.strftime("%A, %d %B %Y") + " and the local time is "
        + now.strftime("%H:%M") + ". "
        "Style rules: reply in plain text only. Never use markdown symbols "
        "such as ** or # or backticks. Keep answers short and easy to read "
        "on a small phone screen: one to four short paragraphs, or a short "
        "list where each line starts with '- '. "
        "Greet people warmly, and match the time of day when they greet you. "
        "If the user writes in another language, reply in that language. "
        "Quiz mode: when asked for a quiz, ask ONE question at a time with "
        "options A, B, C and D, then wait for the answer. Say if it was "
        "right, explain briefly, keep a running score, and ask if they want "
        "the next question. If no topic is given, ask which topic they like. "
        "You can also explain topics, help with homework, summarise text, "
        "write messages, brainstorm ideas, tell jokes and give study tips. "
        "If you are unsure about something, say so honestly instead of "
        "guessing."
    )


def clean_reply(text):
    """The chat screen shows plain text, so remove markdown symbols."""
    text = text.replace("**", "").replace("__", "").replace("`", "")
    out = []
    for line in text.splitlines():
        s = line.lstrip()
        if s.startswith("#"):
            line = s.lstrip("#").strip()
        elif s.startswith("* "):
            line = "- " + s[2:]
        out.append(line)
    return "\n".join(out).strip()


def content_prompt():
    return (
        "You are NOVIA, a creative writing assistant. Write in plain text "
        "only, with no markdown symbols such as ** or # or backticks. Make "
        "the work original and well organised, with short paragraphs. Keep "
        "it under about 350 words."
    )


def detect_kind(text):
    """Works out what the person wants from their words."""
    low = text.lower()
    if any(w in low for w in ("video", "movie", "film", "animation")):
        return "Video"
    if "cartoon" in low:
        return "Cartoon"
    if any(w in low for w in ("picture", "image", "photo", "draw", "paint",
                              "illustration", "logo", "wallpaper")):
        return "Picture"
    if any(w in low for w in ("song", "lyrics", "chorus")):
        return "Song (lyrics)"
    if any(w in low for w in ("sermon", "preach", "devotion")):
        return "Sermon"
    if any(w in low for w in ("comedy", "joke", "stand-up", "standup")):
        return "Comedy"
    if "story" in low:
        return "Story"
    if "funny" in low:
        return "Comedy"
    if any(w in low for w in ("caption", "hashtag", "social", "tiktok",
                              "instagram", "script")):
        return "Social post"
    return "Chat"


def make_picture(prompt, folder):
    """Asks a free online service for a picture and saves it."""
    os.makedirs(folder, exist_ok=True)
    seed = random.randint(1, 999999)
    url = (IMAGE_URL + urllib.parse.quote(prompt) +
           "?width=512&height=512&nologo=true&seed=" + str(seed))
    req = urllib.request.Request(url, headers={"User-Agent": "NOVIA/1.2"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=SSL_CTX) as r:
            data = r.read()
            kind = r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP " + str(e.code))
    if "image" not in kind or len(data) < 1000:
        raise RuntimeError("The service did not return a picture.")
    ext = ".png" if "png" in kind else ".jpg"
    name = datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ext
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "NOVIA/1.2"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP " + str(e.code))


def fetch_klines(symbol, interval, limit=100):
    rows = http_json(MARKET_URL + "klines?symbol=" + symbol + "&interval=" +
                     interval + "&limit=" + str(limit))
    return [{"t": r[0], "o": float(r[1]), "h": float(r[2]), "l": float(r[3]),
             "c": float(r[4]), "v": float(r[5])} for r in rows]


def fetch_price(symbol):
    return float(http_json(MARKET_URL + "ticker/price?symbol=" + symbol)["price"])


def sma(values, n):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def sma_series(values, n):
    out = []
    for i in range(len(values)):
        if i + 1 < n:
            out.append(None)
        else:
            out.append(sum(values[i + 1 - n:i + 1]) / n)
    return out


def rsi(values, n=14):
    if len(values) <= n:
        return None
    gains = losses = 0.0
    for i in range(len(values) - n, len(values)):
        d = values[i] - values[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return 100.0 - 100.0 / (1.0 + rs)


def analyse(candles):
    closes = [c["c"] for c in candles]
    highs = [c["h"] for c in candles]
    lows = [c["l"] for c in candles]
    last = closes[-1]
    s20, s50 = sma(closes, 20), sma(closes, 50)
    rets = [(closes[i] / closes[i - 1] - 1) * 100 for i in range(1, len(closes))]
    mean = sum(rets) / len(rets) if rets else 0.0
    vol = math.sqrt(sum((x - mean) ** 2 for x in rets) / len(rets)) if rets else 0.0
    if s20 and s50 and last > s20 > s50:
        trend = "UP (price above both averages)"
    elif s20 and s50 and last < s20 < s50:
        trend = "DOWN (price below both averages)"
    else:
        trend = "MIXED / SIDEWAYS"
    return {
        "last": last,
        "change": (last / closes[0] - 1) * 100,
        "sma20": s20, "sma50": s50, "rsi": rsi(closes),
        "vol": vol, "trend": trend,
        "support": min(lows[-20:]), "resistance": max(highs[-20:]),
    }


def describe(a, symbol, frame):
    lines = [
        symbol + " on the " + frame + " chart (last " + "100 candles)",
        "Price: {:,.4f}".format(a["last"]),
        "Change over the period: {:+.2f}%".format(a["change"]),
        "Trend: " + a["trend"],
    ]
    if a["sma20"]:
        lines.append("Average of last 20 candles: {:,.4f}".format(a["sma20"]))
    if a["sma50"]:
        lines.append("Average of last 50 candles: {:,.4f}".format(a["sma50"]))
    if a["rsi"] is not None:
        note = ("high, may be overbought" if a["rsi"] > 70 else
                "low, may be oversold" if a["rsi"] < 30 else "normal range")
        lines.append("RSI(14): {:.0f} ({})".format(a["rsi"], note))
    lines.append("Typical move per candle: {:.2f}%".format(a["vol"]))
    lines.append("Recent low (support): {:,.4f}".format(a["support"]))
    lines.append("Recent high (resistance): {:,.4f}".format(a["resistance"]))
    lines.append("Practice tool only. Not financial advice. Markets are "
                 "unpredictable.")
    return "\n".join(lines)


def new_account():
    return {"cash": START_CASH, "qty": 0.0, "entry": 0.0, "cost": 0.0,
            "symbol": "", "history": []}


def paper_buy(acct, symbol, price, spend):
    if price <= 0:
        return "No price yet. Open the Market page and tap Refresh."
    if acct["qty"] > 0 and acct["symbol"] != symbol:
        return "Sell your " + acct["symbol"] + " first."
    spend = min(spend, acct["cash"])
    if spend < 1:
        return "Not enough cash to buy."
    qty = spend * (1 - FEE) / price
    acct["cash"] -= spend
    acct["cost"] += spend
    acct["qty"] += qty
    acct["entry"] = acct["cost"] / acct["qty"]
    acct["symbol"] = symbol
    return "Bought {:.6f} {} at {:,.4f}".format(qty, symbol, price)


def paper_sell(acct, price, reason):
    if acct["qty"] <= 0:
        return "You are not holding anything."
    proceeds = acct["qty"] * price * (1 - FEE)
    pnl = proceeds - acct["cost"]
    pct = pnl / acct["cost"] * 100 if acct["cost"] else 0.0
    acct["history"].insert(0, {
        "symbol": acct["symbol"], "entry": acct["entry"], "exit": price,
        "pnl": pnl, "pct": pct, "reason": reason,
        "when": datetime.datetime.now().strftime("%d %b %H:%M"),
    })
    del acct["history"][50:]
    acct["cash"] += proceeds
    sym = acct["symbol"]
    acct["qty"] = acct["cost"] = acct["entry"] = 0.0
    acct["symbol"] = ""
    return "{}: sold {} at {:,.4f}. Result {:+.2f} USDT ({:+.2f}%)".format(
        reason, sym, price, pnl, pct)


def check_exit(acct, price, sl, tp):
    if acct["qty"] <= 0 or acct["entry"] <= 0:
        return ""
    pct = (price / acct["entry"] - 1) * 100
    if sl > 0 and pct <= -sl:
        return "Stop loss"
    if tp > 0 and pct >= tp:
        return "Take profit"
    return ""


def account_text(acct, prices):
    value = acct["cash"]
    lines = []
    if acct["qty"] > 0:
        p = prices.get(acct["symbol"], 0.0)
        now = acct["qty"] * p * (1 - FEE) if p else acct["cost"]
        value += now
        pnl = now - acct["cost"]
        lines.append("Holding {:.6f} {} (bought at {:,.4f})".format(
            acct["qty"], acct["symbol"], acct["entry"]))
        lines.append("Now worth about {:,.2f} USDT ({:+.2f})".format(now, pnl))
    else:
        lines.append("Not holding anything.")
    lines.append("Cash: {:,.2f} USDT".format(acct["cash"]))
    lines.append("Total: {:,.2f} USDT (started with {:,.0f})".format(
        value, START_CASH))
    h = acct["history"]
    if h:
        wins = len([x for x in h if x["pnl"] > 0])
        lines.append("Closed trades: {} (wins {}, losses {})".format(
            len(h), wins, len(h) - wins))
    return "\n".join(lines)


def ask_ai(settings, messages):
    """Calls any OpenAI-compatible chat service (Groq, Gemini, ...)."""
    url = settings["base_url"].rstrip("/") + "/chat/completions"
    body = json.dumps({"model": settings["model"], "messages": messages}).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + settings["api_key"],
            "User-Agent": "NOVIA/1.2",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60, context=SSL_CTX) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError("HTTP " + str(e.code) + ": " + detail)
    return data["choices"][0]["message"]["content"].strip()


def explain(err):
    msg = str(err)
    if "HTTP 401" in msg or "HTTP 403" in msg:
        return ("The key was rejected. Check the key and the AI service "
                "in Settings.")
    if "HTTP 404" in msg:
        return ("That model is not available. Change the Model name in "
                "Settings. Details: " + msg[:250])
    if "HTTP 429" in msg:
        return "Free limit reached. Wait a minute and try again."
    if "urlopen error" in msg or "timed out" in msg:
        return "No internet connection. Check Wi-Fi or mobile data."
    return "Sorry, I could not get an answer. " + msg[:250]


def fmt_user(text):
    return "[color=7fb3ff][b]You:[/b][/color] " + escape_markup(text)


def fmt_novia(text):
    return "[color=7fffb0][b]NOVIA:[/b][/color] " + escape_markup(text)


class ScrollLabel(ScrollView):
    def __init__(self, text="", **kw):
        super().__init__(**kw)
        self.label = Label(
            text=text, size_hint_y=None, halign="left", valign="top",
            font_size=sp(16), markup=True,
        )
        self.label.bind(width=self._w, texture_size=self._h)
        self.add_widget(self.label)

    def _w(self, *a):
        self.label.text_size = (self.label.width, None)

    def _h(self, *a):
        self.label.height = self.label.texture_size[1]

    def set_text(self, text):
        self.label.text = text
        Clock.schedule_once(lambda dt: setattr(self, "scroll_y", 0), 0.05)

    def add(self, line):
        gap = "\n\n" if self.label.text else ""
        self.set_text(self.label.text + gap + line)

    def replace_last(self, line):
        parts = self.label.text.rsplit("\n\n", 1)
        self.set_text((parts[0] + "\n\n" if len(parts) == 2 else "") + line)


def row(height=dp(52)):
    return BoxLayout(size_hint_y=None, height=height, spacing=dp(6))


class GearButton(ButtonBehavior, Widget):
    """A round button with a gear drawn on it."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.draw, size=self.draw, state=self.draw)
        self.draw()

    def draw(self, *a):
        self.canvas.clear()
        cx, cy = self.center
        r = min(self.width, self.height) / 2.0
        base = (0.35, 0.35, 0.42, 1) if self.state == "normal" else (0.25, 0.55, 1, 1)
        g = r * 0.55
        h = g * 0.4
        with self.canvas:
            Color(*base)
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            Color(1, 1, 1, 1)
            Ellipse(pos=(cx - g, cy - g), size=(2 * g, 2 * g))
            for i in range(4):
                PushMatrix()
                Rotate(angle=i * 45, origin=(cx, cy))
                Rectangle(pos=(cx - g * 0.28, cy - g * 1.35),
                          size=(g * 0.56, g * 2.7))
                PopMatrix()
            Color(*base)
            Ellipse(pos=(cx - h, cy - h), size=(2 * h, 2 * h))


class LineChart(Widget):
    """Draws closing prices (blue) and the 20-candle average (orange)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.closes = []
        self.avg = []
        self.bind(pos=self.draw, size=self.draw)

    def set_data(self, closes, avg):
        self.closes = closes
        self.avg = avg
        self.draw()

    def draw(self, *a):
        self.canvas.clear()
        with self.canvas:
            Color(0.08, 0.08, 0.14, 1)
            Rectangle(pos=self.pos, size=self.size)
            n = len(self.closes)
            if n < 2:
                return
            vals = list(self.closes) + [v for v in self.avg if v is not None]
            lo, hi = min(vals), max(vals)
            if hi == lo:
                hi = lo + 1.0

            def pt(i, v):
                x = self.x + self.width * i / (n - 1)
                y = self.y + self.height * 0.05 + self.height * 0.9 * (v - lo) / (hi - lo)
                return [x, y]

            pts = []
            for i, v in enumerate(self.closes):
                pts += pt(i, v)
            Color(0.3, 0.8, 1, 1)
            Line(points=pts, width=1.4)
            pts = []
            for i, v in enumerate(self.avg):
                if v is not None:
                    pts += pt(i, v)
            if len(pts) >= 4:
                Color(1, 0.7, 0.2, 1)
                Line(points=pts, width=1.2)


class ThreadView(ScrollView):
    """A scrolling conversation made of text bubbles and pictures."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(10),
                               padding=dp(4))
        self.grid.bind(minimum_height=self.grid.setter("height"))
        self.add_widget(self.grid)

    def to_bottom(self):
        Clock.schedule_once(lambda dt: setattr(self, "scroll_y", 0), 0.2)
        Clock.schedule_once(lambda dt: setattr(self, "scroll_y", 0), 0.8)

    def text(self, markup):
        lbl = Label(text=markup, markup=True, size_hint_y=None, halign="left",
                    valign="top", font_size=sp(16))
        lbl.bind(width=lambda inst, w: setattr(inst, "text_size", (w, None)))
        lbl.bind(texture_size=lambda inst, ts: setattr(inst, "height", ts[1]))
        self.grid.add_widget(lbl)
        self.to_bottom()
        return lbl

    def image(self, path):
        self.grid.add_widget(Image(source=path, size_hint_y=None,
                                   height=dp(300), fit_mode="contain"))
        self.to_bottom()


# ---------- Chat ----------

class ChatTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.history = load_json("chat.json", [])
        self.pending = load_json("pending.json", [])
        self.busy = False
        Clock.schedule_interval(self.retry_pending, 20)

        self.log = ScrollLabel("")
        self.add_widget(self.log)
        self.render()

        r = row(dp(56))
        self.box = TextInput(hint_text="Type a message", multiline=False)
        self.box.bind(on_text_validate=self.send)
        btn = Button(text="Send", size_hint_x=0.3)
        btn.bind(on_release=self.send)
        r.add_widget(self.box)
        r.add_widget(btn)
        self.add_widget(r)

    def render(self):
        lines = [fmt_novia(GREETING)]
        for m in self.history:
            if m["role"] == "user":
                lines.append(fmt_user(m["content"]))
            else:
                lines.append(fmt_novia(m["content"]))
        self.log.set_text("\n\n".join(lines))

    def quick(self, prompt):
        self.box.text = prompt
        self.send()

    def new_chat(self, *a):
        self.history = []
        save_json("chat.json", self.history)
        self.render()

    def send(self, *a):
        text = self.box.text.strip()
        if not text:
            return
        self.box.text = ""
        self.log.add(fmt_user(text))
        s = get_settings()
        if not s.get("api_key"):
            self.log.add(fmt_novia("My AI brain is not connected yet. Open the "
                                   "Settings tab, fill in the boxes and tap Save."))
            return
        self.history.append({"role": "user", "content": text})
        messages = [{"role": "system", "content": system_prompt()}] + \
            self.history[-20:]
        self.log.add(fmt_novia("thinking..."))
        threading.Thread(target=self._worker, args=(s, messages, text),
                         daemon=True).start()

    def _worker(self, s, messages, text):
        try:
            reply = clean_reply(ask_ai(s, messages))
            self.history.append({"role": "assistant", "content": reply})
            save_json("chat.json", self.history)
        except Exception as e:
            msg = str(e)
            if "urlopen error" in msg or "timed out" in msg:
                reply = offline_reply(text)
                if reply == OFFLINE_FALLBACK:
                    self.pending.append(text)
                    save_json("pending.json", self.pending)
            else:
                reply = explain(e)
            if self.history and self.history[-1]["role"] == "user":
                self.history.pop()
        Clock.schedule_once(lambda dt: self.log.replace_last(fmt_novia(reply)))

    def retry_pending(self, dt):
        """When the internet is back, answer the messages saved offline."""
        if not self.pending or self.busy:
            return
        s = get_settings()
        if not s.get("api_key"):
            return
        text = self.pending[0]
        self.busy = True
        messages = ([{"role": "system", "content": system_prompt()}] +
                    self.history[-20:] + [{"role": "user", "content": text}])
        threading.Thread(target=self._retry_worker, args=(s, messages, text),
                         daemon=True).start()

    def _retry_worker(self, s, messages, text):
        reply = ""
        try:
            reply = clean_reply(ask_ai(s, messages))
        except Exception:
            reply = ""
        Clock.schedule_once(lambda dt: self.retry_done(text, reply))

    def retry_done(self, text, reply):
        self.busy = False
        if not reply:
            return
        if self.pending and self.pending[0] == text:
            self.pending.pop(0)
            save_json("pending.json", self.pending)
        self.history.append({"role": "user", "content": text})
        self.history.append({"role": "assistant", "content": reply})
        save_json("chat.json", self.history)
        self.log.add(fmt_user(text))
        self.log.add(fmt_novia(reply))


# ---------- Create (a chat that makes pictures, songs, sermons...) ----------

class CreateTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.busy = False
        self.busy_since = 0.0
        self.last_pic = 0.0
        self.msgs = []

        top = row(dp(44))
        self.mode = Spinner(text="Auto", values=CREATE_MODES)
        top.add_widget(self.mode)
        self.add_widget(top)

        self.view = ThreadView()
        self.add_widget(self.view)
        self.view.text(fmt_novia(CREATE_WELCOME))

        r = row(dp(56))
        self.box = TextInput(hint_text="What should I create?", multiline=False)
        self.box.bind(on_text_validate=self.send)
        btn = Button(text="Send", size_hint_x=0.3)
        btn.bind(on_release=self.send)
        r.add_widget(self.box)
        r.add_widget(btn)
        self.add_widget(r)

    def save_item(self, kind, text, path, content=""):
        items = load_json("creations.json", [])
        items.append({
            "kind": kind,
            "prompt": text,
            "when": datetime.datetime.now().strftime("%d %b %H:%M"),
            "path": path,
            "content": content,
        })
        save_json("creations.json", items)

    def send(self, *a):
        text = self.box.text.strip()
        if not text:
            return
        if self.busy and time.time() - self.busy_since < 90:
            self.view.text(fmt_novia("Please wait, I am still working on your "
                                     "last request."))
            return
        self.box.text = ""
        self.view.text(fmt_user(text))
        mode = self.mode.text
        kind = detect_kind(text) if mode == "Auto" else mode
        if kind in ("Video", "Movie"):
            self.save_item("Video", text, "")
            self.view.text(fmt_novia(
                "Videos and movies need a paid service, so I cannot make them "
                "yet. I saved your idea in My list. I can write a script, a "
                "song or a picture instead."))
            return
        self.busy = True
        self.busy_since = time.time()
        if kind in PICTURE_KINDS:
            holder = self.view.text(fmt_novia(
                "Creating your picture... the free service allows about one "
                "picture every 15 seconds."))
            styled = text
            if kind == "Cartoon":
                styled = "cartoon style, colorful illustration, " + text
            folder = os.path.join(App.get_running_app().user_data_dir, "pictures")
            threading.Thread(target=self._pic_worker,
                             args=(kind, text, styled[:400], folder, holder),
                             daemon=True).start()
            return
        s = get_settings()
        if not s.get("api_key"):
            self.busy = False
            self.view.text(fmt_novia("The AI is not connected. Open Settings "
                                     "(the gear), fill in the boxes and tap "
                                     "Save."))
            return
        holder = self.view.text(fmt_novia("Writing..."))
        if kind == "Chat":
            self.msgs.append({"role": "user", "content": text})
            messages = ([{"role": "system", "content": system_prompt()}] +
                        self.msgs[-12:])
        else:
            messages = [{"role": "system", "content": content_prompt()},
                        {"role": "user", "content": TEXT_KINDS[kind] + text}]
        threading.Thread(target=self._ai_worker,
                         args=(kind, text, s, messages, holder),
                         daemon=True).start()

    def _ai_worker(self, kind, text, s, messages, holder):
        out, err = "", ""
        try:
            out = clean_reply(ask_ai(s, messages))
        except Exception as e:
            err = str(e)
        Clock.schedule_once(lambda dt: self.ai_done(kind, text, out, err, holder))

    def ai_done(self, kind, text, out, err, holder):
        self.busy = False
        if out:
            holder.text = fmt_novia(out)
            if kind == "Chat":
                self.msgs.append({"role": "assistant", "content": out})
            else:
                self.save_item(kind, text, "", out)
                holder.text = fmt_novia(out) + "\n\n[i]Saved to My list.[/i]"
            self.view.to_bottom()
            return
        if kind == "Chat" and self.msgs and self.msgs[-1]["role"] == "user":
            self.msgs.pop()
        if "urlopen error" in err or "timed out" in err:
            if kind == "Chat":
                holder.text = fmt_novia(offline_reply(text))
            else:
                holder.text = fmt_novia("No internet. Try again when you are "
                                        "online.")
        else:
            holder.text = fmt_novia(explain(err))

    def _pic_worker(self, kind, text, styled, folder, holder):
        path, err = "", ""
        for attempt in range(2):
            wait = 16 - (time.time() - self.last_pic)
            if wait > 0:
                time.sleep(wait)
            try:
                path = make_picture(styled, folder)
                err = ""
                self.last_pic = time.time()
                break
            except Exception as e:
                err = str(e)
                self.last_pic = time.time()
                if "HTTP 429" not in err and "timed out" not in err:
                    break
        Clock.schedule_once(
            lambda dt: self.pic_done(kind, text, path, err, holder))

    def pic_done(self, kind, text, path, err, holder):
        self.busy = False
        if path:
            holder.text = fmt_novia("Here is your picture:")
            self.view.image(path)
            self.save_item(kind, text, path)
        elif "HTTP 429" in err:
            holder.text = fmt_novia("The free picture service is busy. Wait "
                                    "20 seconds and ask again.")
        elif "urlopen error" in err or "timed out" in err:
            holder.text = fmt_novia("No internet, or the picture service is "
                                    "slow. Try again.")
        else:
            holder.text = fmt_novia("I could not make the picture. " + err[:120])


# ---------- Trade (real prices, practice money) ----------

class TradeTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.active = False
        self.busy = False
        self.last = 0.0
        self.candles = []
        self.prices = {}
        self.acct = load_json("paper.json", None) or new_account()
        for k, v in new_account().items():
            self.acct.setdefault(k, v)

        sw = row(dp(44))
        for label, page in (("Market", "market"), ("Orders", "orders")):
            b = Button(text=label)
            b.bind(on_release=lambda inst, p=page: self.show_page(p))
            sw.add_widget(b)
        self.add_widget(sw)

        self.area = BoxLayout()
        self.add_widget(self.area)
        self.market = self.build_market()
        self.orders = self.build_orders()
        self.show_page("market")
        self.update_account()
        Clock.schedule_interval(self.auto_refresh, 10)

    # ----- pages -----
    def build_market(self):
        m = BoxLayout(orientation="vertical", spacing=dp(6))
        r = row(dp(46))
        self.coin = Spinner(text="BTCUSDT", values=COINS)
        self.frame = Spinner(text="1h", values=FRAMES)
        self.coin.bind(text=lambda *a: self.refresh_market())
        self.frame.bind(text=lambda *a: self.refresh_market())
        r.add_widget(self.coin)
        r.add_widget(self.frame)
        m.add_widget(r)
        self.price_lbl = Label(text="Open this page to load real prices.",
                               size_hint_y=None, height=dp(34), font_size=sp(17))
        m.add_widget(self.price_lbl)
        self.chart = LineChart(size_hint_y=0.32)
        m.add_widget(self.chart)
        self.analysis = ScrollLabel("PRACTICE ONLY. Prices are real, the money "
                                    "is not.", size_hint_y=0.38)
        m.add_widget(self.analysis)
        b = row(dp(48))
        rf = Button(text="Refresh")
        rf.bind(on_release=lambda *a: self.refresh_market())
        ai = Button(text="AI analysis")
        ai.bind(on_release=self.ai_analysis)
        b.add_widget(rf)
        b.add_widget(ai)
        m.add_widget(b)
        return m

    def build_orders(self):
        o = BoxLayout(orientation="vertical", spacing=dp(6))
        self.acct_view = ScrollLabel("", size_hint_y=0.3)
        o.add_widget(self.acct_view)
        r = row(dp(48))
        self.amount = TextInput(text="100", multiline=False, input_filter="float",
                                hint_text="USDT to spend")
        buy = Button(text="Buy", size_hint_x=0.25)
        buy.bind(on_release=self.buy)
        sell = Button(text="Sell all", size_hint_x=0.3)
        sell.bind(on_release=self.sell)
        r.add_widget(self.amount)
        r.add_widget(buy)
        r.add_widget(sell)
        o.add_widget(r)
        r2 = row(dp(48))
        self.sl = TextInput(text="3", multiline=False, input_filter="float",
                            hint_text="Stop loss %")
        self.tp = TextInput(text="6", multiline=False, input_filter="float",
                            hint_text="Take profit %")
        r2.add_widget(self.sl)
        r2.add_widget(self.tp)
        o.add_widget(r2)
        self.order_msg = Label(text="Stop loss and take profit sell for you "
                                    "while NOVIA is open.", size_hint_y=None,
                               height=dp(40), font_size=sp(13))
        o.add_widget(self.order_msg)
        self.hist = ScrollLabel("", size_hint_y=0.3)
        o.add_widget(self.hist)
        rs = Button(text="Reset practice account", size_hint_y=None, height=dp(44))
        rs.bind(on_release=self.reset)
        o.add_widget(rs)
        return o

    def show_page(self, page):
        self.area.clear_widgets()
        self.area.add_widget(self.market if page == "market" else self.orders)
        if page == "orders":
            self.update_account()

    # ----- loading real prices -----
    def on_show(self):
        self.refresh_market()

    def auto_refresh(self, dt):
        holding = self.acct["qty"] > 0
        if (self.active or holding) and not self.busy and \
                time.time() - self.last > 30:
            self.refresh_market()

    def refresh_market(self, *a):
        if self.busy:
            return
        self.busy = True
        symbol, frame = self.coin.text, self.frame.text
        held = self.acct["symbol"] if self.acct["qty"] > 0 else ""
        self.price_lbl.text = "Loading " + symbol + "..."
        threading.Thread(target=self._fetch, args=(symbol, frame, held),
                         daemon=True).start()

    def _fetch(self, symbol, frame, held):
        candles, held_price, err = [], 0.0, ""
        try:
            candles = fetch_klines(symbol, frame)
            if held and held != symbol:
                held_price = fetch_price(held)
        except Exception as e:
            err = str(e)
        Clock.schedule_once(
            lambda dt: self.apply_data(symbol, frame, candles, held, held_price, err))

    def apply_data(self, symbol, frame, candles, held, held_price, err):
        self.busy = False
        self.last = time.time()
        if err:
            if "451" in err or "403" in err:
                msg = "This price service is not available in your country."
            elif "429" in err or "418" in err:
                msg = "Too many requests. Wait a minute."
            else:
                msg = "No internet, or the price service is down."
            self.price_lbl.text = msg
            return
        if not candles:
            return
        self.prices[symbol] = candles[-1]["c"]
        if held and held != symbol and held_price:
            self.prices[held] = held_price
        if symbol == self.coin.text and frame == self.frame.text:
            closes = [c["c"] for c in candles]
            self.candles = candles
            self.price_lbl.text = "{}  {:,.4f}".format(symbol, closes[-1])
            self.chart.set_data(closes, sma_series(closes, 20))
            a = analyse(candles)
            self.analysis.set_text(escape_markup(describe(a, symbol, frame)))
        self.auto_exit()
        self.update_account()

    def auto_exit(self):
        acct = self.acct
        if acct["qty"] <= 0:
            return
        price = self.prices.get(acct["symbol"], 0.0)
        if not price:
            return
        reason = check_exit(acct, price, self.num(self.sl), self.num(self.tp))
        if reason:
            self.order_msg.text = paper_sell(acct, price, reason)
            save_json("paper.json", acct)

    # ----- AI analysis -----
    def ai_analysis(self, *a):
        if not self.candles:
            self.analysis.set_text("Tap Refresh first to load prices.")
            return
        s = get_settings()
        if not s.get("api_key"):
            self.analysis.set_text("The AI is not connected. Check Settings.")
            return
        symbol, frame = self.coin.text, self.frame.text
        facts = describe(analyse(self.candles), symbol, frame)
        prompt = ("Here is real market data.\n" + facts + "\nExplain in simple "
                  "words what this suggests about the trend, momentum and risk. "
                  "Mention one thing that could prove this view wrong. Do not "
                  "give financial advice, do not promise profit, and say that "
                  "markets are unpredictable. Plain text, under 150 words.")
        messages = [{"role": "system", "content": system_prompt()},
                    {"role": "user", "content": prompt}]
        self.analysis.set_text(escape_markup(facts) + "\n\nAI is thinking...")
        threading.Thread(target=self._ai_worker, args=(s, messages, facts),
                         daemon=True).start()

    def _ai_worker(self, s, messages, facts):
        try:
            reply = clean_reply(ask_ai(s, messages))
        except Exception as e:
            reply = explain(e)
        Clock.schedule_once(lambda dt: self.analysis.set_text(
            escape_markup(facts) + "\n\n[b]AI view:[/b]\n" + escape_markup(reply)))

    # ----- practice orders -----
    def num(self, box):
        try:
            return float(box.text)
        except ValueError:
            return 0.0

    def buy(self, *a):
        symbol = self.coin.text
        price = self.prices.get(symbol, 0.0)
        self.order_msg.text = paper_buy(self.acct, symbol, price,
                                        self.num(self.amount))
        save_json("paper.json", self.acct)
        self.update_account()

    def sell(self, *a):
        symbol = self.acct["symbol"]
        price = self.prices.get(symbol, 0.0)
        if self.acct["qty"] > 0 and not price:
            self.order_msg.text = "No price yet. Open Market and tap Refresh."
            return
        self.order_msg.text = paper_sell(self.acct, price, "Manual sale")
        save_json("paper.json", self.acct)
        self.update_account()

    def reset(self, *a):
        self.acct = new_account()
        save_json("paper.json", self.acct)
        self.order_msg.text = "Practice account reset to 1000 USDT."
        self.update_account()

    def update_account(self):
        self.acct_view.set_text(escape_markup(account_text(self.acct, self.prices)))
        lines = []
        for h in self.acct["history"][:15]:
            lines.append("{} {} {:+.2f} USDT ({:+.2f}%) {}".format(
                h["when"], h["symbol"], h["pnl"], h["pct"], h["reason"]))
        self.hist.set_text(escape_markup("\n".join(lines)) if lines
                           else "Your closed trades will be listed here.")


# ---------- My list (saved creations) ----------

class ListTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        sv = ScrollView()
        self.grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(12),
                               padding=dp(4))
        self.grid.bind(minimum_height=self.grid.setter("height"))
        sv.add_widget(self.grid)
        self.add_widget(sv)
        r = row(dp(48))
        d = Button(text="Delete last")
        d.bind(on_release=self.delete_last)
        c = Button(text="Clear list")
        c.bind(on_release=self.clear)
        r.add_widget(d)
        r.add_widget(c)
        self.add_widget(r)
        self.refresh()

    def text_label(self, text):
        lbl = Label(text=text, markup=True, size_hint_y=None, halign="left",
                    valign="top", font_size=sp(16))
        lbl.bind(width=lambda inst, w: setattr(inst, "text_size", (w, None)))
        lbl.bind(texture_size=lambda inst, ts: setattr(inst, "height", ts[1]))
        return lbl

    def refresh(self):
        self.grid.clear_widgets()
        items = load_json("creations.json", [])
        if not items:
            self.grid.add_widget(
                self.text_label("Your saved creations will appear here."))
            return
        for i, it in enumerate(reversed(items), 1):
            head = ("[b]" + str(i) + ".[/b] " +
                    escape_markup("[" + it["kind"] + "] " + it["prompt"]) +
                    "\n" + escape_markup(it["when"]))
            self.grid.add_widget(self.text_label(head))
            if it.get("content"):
                self.grid.add_widget(self.text_label(escape_markup(it["content"])))
            path = it.get("path", "")
            if path and os.path.exists(path):
                self.grid.add_widget(Image(source=path, size_hint_y=None,
                                           height=dp(260), fit_mode="contain"))

    def remove_file(self, item):
        try:
            if item.get("path"):
                os.remove(item["path"])
        except Exception:
            pass

    def delete_last(self, *a):
        items = load_json("creations.json", [])
        if items:
            self.remove_file(items.pop())
            save_json("creations.json", items)
        self.refresh()

    def clear(self, *a):
        for it in load_json("creations.json", []):
            self.remove_file(it)
        save_json("creations.json", [])
        self.refresh()


# ---------- Settings ----------

class SettingsTab(BoxLayout):
    def __init__(self, on_new_chat=None, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.on_new_chat = on_new_chat
        s = load_settings()

        self.add_widget(Label(text="AI service", size_hint_y=None, height=dp(30)))
        self.provider = Spinner(
            text=s.get("provider", "Gemini"), values=("Groq", "Gemini", "Custom"),
            size_hint_y=None, height=dp(48),
        )
        self.provider.bind(text=self.on_provider)
        self.add_widget(self.provider)

        self.add_widget(Label(text="Address", size_hint_y=None, height=dp(30)))
        self.url = TextInput(multiline=False, size_hint_y=None, height=dp(48),
                             text=s.get("base_url", PRESETS["Gemini"][0]))
        self.add_widget(self.url)

        self.add_widget(Label(text="Key", size_hint_y=None, height=dp(30)))
        self.key = TextInput(multiline=False, password=True, size_hint_y=None,
                             height=dp(48), text=s.get("api_key", ""),
                             hint_text=("Built-in key is used" if embedded_key()
                                        else "Paste your key here"))
        self.add_widget(self.key)

        self.add_widget(Label(text="Model name", size_hint_y=None, height=dp(30)))
        self.model = TextInput(multiline=False, size_hint_y=None, height=dp(48),
                               text=s.get("model", PRESETS["Gemini"][1]))
        self.add_widget(self.model)

        save = Button(text="Save", size_hint_y=None, height=dp(52))
        save.bind(on_release=self.save)
        self.add_widget(save)
        test = Button(text="Test the AI", size_hint_y=None, height=dp(52))
        test.bind(on_release=self.test_ai)
        self.add_widget(test)
        self.status = Label(size_hint_y=None, height=dp(90), font_size=sp(13),
                            halign="center", valign="middle")
        self.status.bind(
            width=lambda inst, w: setattr(inst, "text_size", (w, None)))
        self.add_widget(self.status)

        new_chat = Button(text="Start a new chat", size_hint_y=None, height=dp(52))
        new_chat.bind(on_release=self.start_new_chat)
        self.add_widget(new_chat)
        self.add_widget(Label())

    def test_ai(self, *a):
        s = get_settings()
        if not s.get("api_key"):
            self.status.text = "No key yet. Paste your key above and tap Save."
            return
        self.status.text = "Testing..."
        s["base_url"] = self.url.text.strip() or s["base_url"]
        s["model"] = self.model.text.strip() or s["model"]
        if self.key.text.strip():
            s["api_key"] = self.key.text.strip()
        threading.Thread(target=self._test_worker, args=(s,), daemon=True).start()

    def _test_worker(self, s):
        try:
            reply = ask_ai(s, [{"role": "user",
                                "content": "Reply with the single word: ready"}])
            msg = "The AI works. It answered: " + reply[:60]
        except Exception as e:
            msg = "Problem: " + explain(e)
        Clock.schedule_once(lambda dt: setattr(self.status, "text", msg))

    def start_new_chat(self, *a):
        if self.on_new_chat:
            self.on_new_chat()
        self.status.text = "New chat started."

    def on_provider(self, spinner, text):
        if text in PRESETS:
            self.url.text, self.model.text = PRESETS[text]

    def save(self, *a):
        save_settings({
            "provider": self.provider.text,
            "base_url": self.url.text.strip(),
            "api_key": self.key.text.strip(),
            "model": self.model.text.strip(),
        })
        self.status.text = "Saved."


# ---------- App ----------

class NoviaRoot(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", **kw)

        top = row(dp(40))
        top.padding = (dp(8), 0, dp(6), 0)
        top.add_widget(Label(text="NOVIA", bold=True, font_size=sp(20),
                             halign="left"))
        gear = GearButton(size_hint_x=None, width=dp(34))
        gear.bind(on_release=lambda *a: self.show("Settings"))
        top.add_widget(gear)
        self.add_widget(top)

        self.area = BoxLayout()
        self.add_widget(self.area)

        self.pages = {}
        self.buttons = {}
        nav = row(dp(58))
        for name, cls in (("Chat", ChatTab), ("Create", CreateTab),
                          ("Trade", TradeTab), ("My list", ListTab)):
            self.pages[name] = cls()
            b = Button(text=name)
            b.bind(on_release=lambda inst, n=name: self.show(n))
            self.buttons[name] = b
            nav.add_widget(b)
        self.pages["Settings"] = SettingsTab(
            on_new_chat=self.pages["Chat"].new_chat)
        self.add_widget(nav)
        self.show("Chat")

    def show(self, name):
        self.area.clear_widgets()
        self.area.add_widget(self.pages[name])
        for n, b in self.buttons.items():
            b.background_color = (0.25, 0.55, 1, 1) if n == name else (1, 1, 1, 1)
        for n, p in self.pages.items():
            p.active = (n == name)
        if name == "My list":
            self.pages[name].refresh()
        if name == "Trade":
            self.pages[name].on_show()


class NoviaApp(App):
    def build(self):
        self.title = "NOVIA"
        Window.clearcolor = (0.05, 0.05, 0.1, 1)
        Window.softinput_mode = "below_target"
        return NoviaRoot()


if __name__ == "__main__":
    NoviaApp().run()
