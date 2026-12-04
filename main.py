import ast
import datetime
import json
import operator
import os
import random
import re
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import (Color, Ellipse, PopMatrix, PushMatrix, Rectangle,
                           Rotate)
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

PICTURE_KINDS = ("Picture", "Cartoon")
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
    return load_json("settings.json", {})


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


def make_picture(prompt, folder):
    """Asks a free online service for a picture and saves it."""
    os.makedirs(folder, exist_ok=True)
    seed = random.randint(1, 999999)
    url = (IMAGE_URL + urllib.parse.quote(prompt) +
           "?width=512&height=512&nologo=true&seed=" + str(seed))
    req = urllib.request.Request(url, headers={"User-Agent": "NOVIA/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120, context=SSL_CTX) as r:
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
            "User-Agent": "NOVIA/1.0",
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


# ---------- Create (pictures, songs, sermons, comedy and more) ----------

class CreateTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.busy = False
        kinds = (("Picture", "Cartoon", "Song (lyrics)", "Sermon", "Comedy",
                  "Story", "Social post", "Video", "Movie"))
        self.kind = Spinner(text="Picture", values=kinds,
                            size_hint_y=None, height=dp(52))
        self.kind.bind(text=self.on_kind)
        self.prompt = TextInput(hint_text="Describe what to create",
                                size_hint_y=0.25)
        go = Button(text="Generate", size_hint_y=None, height=dp(52))
        go.bind(on_release=self.generate)
        self.status = Label(text="Pictures and cartoons work. Videos come later.",
                            size_hint_y=None, height=dp(40), font_size=sp(14))
        self.preview = Image(size_hint_y=0.5, fit_mode="contain")
        self.text_out = ScrollLabel("", size_hint_y=0)
        self.text_out.opacity = 0
        for w in (self.kind, self.prompt, go, self.status, self.preview,
                  self.text_out):
            self.add_widget(w)

    def show_mode(self, picture):
        if picture:
            self.preview.size_hint_y = 0.5
            self.preview.opacity = 1
            self.text_out.size_hint_y = 0
            self.text_out.opacity = 0
        else:
            self.preview.size_hint_y = 0
            self.preview.opacity = 0
            self.text_out.size_hint_y = 0.5
            self.text_out.opacity = 1

    def on_kind(self, spinner, text):
        if text in PICTURE_KINDS:
            self.status.text = "Makes a picture with a free online service."
            self.show_mode(True)
        elif text in TEXT_KINDS:
            self.status.text = "Written by the AI. Needs internet."
            self.show_mode(False)
        else:
            self.status.text = "Videos and movies are not connected yet."
            self.show_mode(True)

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

    def generate(self, *a):
        text = self.prompt.text.strip()
        if not text or self.busy:
            return
        kind = self.kind.text
        if kind in ("Video", "Movie"):
            self.save_item(kind, text, "")
            self.status.text = ("Saved to My list. Videos and movies need a "
                                "paid service, so they are not connected yet.")
            self.prompt.text = ""
            return
        if kind in TEXT_KINDS:
            s = get_settings()
            if not s.get("api_key"):
                self.status.text = "The AI is not connected. Check Settings."
                return
            self.busy = True
            self.status.text = "Writing... this can take a few seconds."
            task = TEXT_KINDS[kind] + text
            threading.Thread(target=self._text_worker,
                             args=(kind, text, task, s), daemon=True).start()
            return
        self.busy = True
        self.status.text = "Creating your picture... this can take up to a minute."
        styled = text
        if kind == "Cartoon":
            styled = "cartoon style, colorful illustration, " + text
        folder = os.path.join(App.get_running_app().user_data_dir, "pictures")
        threading.Thread(target=self._worker,
                         args=(kind, text, styled[:400], folder),
                         daemon=True).start()

    def _text_worker(self, kind, text, task, s):
        try:
            messages = [{"role": "system", "content": content_prompt()},
                        {"role": "user", "content": task}]
            out, err = clean_reply(ask_ai(s, messages)), ""
        except Exception as e:
            out, err = "", str(e)
        Clock.schedule_once(lambda dt: self.text_done(kind, text, out, err))

    def text_done(self, kind, text, out, err):
        self.busy = False
        if out:
            self.save_item(kind, text, "", out)
            self.text_out.set_text(escape_markup(out))
            self.status.text = "Done! Saved to My list."
            self.prompt.text = ""
        else:
            self.status.text = explain(err)[:150]

    def _worker(self, kind, text, styled, folder):
        try:
            path, err = make_picture(styled, folder), ""
        except Exception as e:
            path, err = "", str(e)
        Clock.schedule_once(lambda dt: self.done(kind, text, path, err))

    def done(self, kind, text, path, err):
        self.busy = False
        if path:
            self.save_item(kind, text, path)
            self.preview.source = path
            self.preview.reload()
            self.status.text = "Done! Saved to My list."
            self.prompt.text = ""
        elif "HTTP 429" in err:
            self.status.text = "Too many requests. Wait 15 seconds and try again."
        elif "urlopen error" in err or "timed out" in err:
            self.status.text = ("No internet, or the service is slow. "
                                "Try again.")
        else:
            self.status.text = "Could not create the picture. " + err[:120]


# ---------- Trade (paper trading, goal auto-close) ----------

class TradeTab(BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation="vertical", padding=dp(6), spacing=dp(6), **kw)
        self.cash = 10000.0
        self.shares = 0
        self.price = 100.0
        self.goal = 11000.0
        self.closed = False

        self.info = Label(font_size=sp(18), halign="center")
        self.add_widget(self.info)
        self.msg = Label(text="PAPER TRADING (practice money only)",
                         size_hint_y=None, height=dp(40), font_size=sp(14))
        self.add_widget(self.msg)

        g = row()
        self.goal_in = TextInput(text="11000", multiline=False,
                                 input_filter="float", hint_text="Goal")
        setg = Button(text="Set goal", size_hint_x=0.4)
        setg.bind(on_release=self.set_goal)
        g.add_widget(self.goal_in)
        g.add_widget(setg)
        self.add_widget(g)

        b = row()
        buy = Button(text="Buy 1")
        sell = Button(text="Sell 1")
        reset = Button(text="Reset")
        buy.bind(on_release=lambda *a: self.trade(1))
        sell.bind(on_release=lambda *a: self.trade(-1))
        reset.bind(on_release=self.reset)
        for w in (buy, sell, reset):
            b.add_widget(w)
        self.add_widget(b)

        self.refresh()
        Clock.schedule_interval(self.tick, 1.0)

    def equity(self):
        return self.cash + self.shares * self.price

    def refresh(self):
        self.info.text = (
            "Price: {:,.2f}\nShares: {}\nCash: {:,.2f}\n"
            "Total value: {:,.2f}\nGoal: {:,.2f}"
        ).format(self.price, self.shares, self.cash, self.equity(), self.goal)

    def tick(self, dt):
        self.price = max(1.0, self.price * (1 + random.uniform(-0.01, 0.012)))
        if not self.closed and self.shares > 0 and self.equity() >= self.goal:
            self.cash += self.shares * self.price
            self.shares = 0
            self.closed = True
            self.msg.text = "Goal reached! Everything was sold to lock in the profit."
        self.refresh()

    def trade(self, qty):
        if self.closed:
            self.msg.text = "Goal reached. Tap Reset to start again."
            return
        if qty > 0 and self.cash >= self.price:
            self.cash -= self.price
            self.shares += 1
        elif qty < 0 and self.shares > 0:
            self.cash += self.price
            self.shares -= 1
        self.refresh()

    def set_goal(self, *a):
        try:
            self.goal = float(self.goal_in.text)
            self.msg.text = "Goal set."
        except ValueError:
            self.msg.text = "Type a number for the goal."
        self.refresh()

    def reset(self, *a):
        self.cash, self.shares, self.price, self.closed = 10000.0, 0, 100.0, False
        self.msg.text = "Reset. PAPER TRADING (practice money only)"
        self.refresh()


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
        self.status = Label(size_hint_y=None, height=dp(36))
        self.add_widget(self.status)

        new_chat = Button(text="Start a new chat", size_hint_y=None, height=dp(52))
        new_chat.bind(on_release=self.start_new_chat)
        self.add_widget(new_chat)
        self.add_widget(Label())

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
        if name == "My list":
            self.pages[name].refresh()


class NoviaApp(App):
    def build(self):
        self.title = "NOVIA"
        Window.clearcolor = (0.05, 0.05, 0.1, 1)
        Window.softinput_mode = "below_target"
        return NoviaRoot()


if __name__ == "__main__":
    NoviaApp().run()
