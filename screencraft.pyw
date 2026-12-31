# -*- coding: utf-8 -*-
"""ScreenCraft 3.0 — скриншоты и запись экрана с настройками."""
import ctypes, json, os, sys, threading, time, traceback, tempfile, io
from datetime import datetime

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "screencraft_config.json")
ERROR_LOG = os.path.join(APP_DIR, "screencraft_error.log")

def _fatal_hook(exc_type, exc, tb):
    txt = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write("\n[%s]\n%s\n" % (datetime.now().isoformat(), txt))
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk(); r.withdraw()
        messagebox.showerror("ScreenCraft — ошибка", txt)
        r.destroy()
    except Exception:
        pass
    sys.exit(1)

sys.excepthook = _fatal_hook

DEFAULT_CONFIG = {
    "theme": "dark",
    "hotkeys": {"area": "f10", "fullscreen": "f11", "record": "f9",
                "panel": "f8", "stop": "f12"},
    "editor_always": True,
    "copy_to_clipboard": True,
    "save_to_disk": False,
    "save_dir": "",
    "format": "PNG",
    "jpeg_quality": 80,
    "fps": 30,
    "quality": "original",
    "autostart_record": False,
    "show_cursor": True,
    "sound": True,
    "start_with_windows": False,
}

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k, v in data.items():
            cfg[k] = v
        for k, v in DEFAULT_CONFIG["hotkeys"].items():
            cfg["hotkeys"].setdefault(k, v)
    except Exception:
        pass
    return cfg

def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

import tkinter as tk
from tkinter import simpledialog
import customtkinter as ctk
import mss
import numpy as np
from PIL import Image, ImageTk, ImageDraw
import cv2
import keyboard

ctk.set_default_color_theme("blue")

THEMES = {
    "dark": {
        "bg": "#17181c", "panel": "#22242a", "card": "#2a2d34",
        "text": "#eef1f6", "muted": "#8b90a0", "accent": "#3b82f6",
        "accent_hover": "#2563eb", "danger": "#ef4444",
        "entry": "#1c1e24", "border": "#3a3f4c",
    },
    "light": {
        "bg": "#f2f4f8", "panel": "#ffffff", "card": "#f6f7fb",
        "text": "#1c2333", "muted": "#6b7280", "accent": "#2563eb",
        "accent_hover": "#1d4ed8", "danger": "#dc2626",
        "entry": "#eceef4", "border": "#d7dbe4",
    },
}

def grab_all_pil():
    with mss.mss() as s:
        mon = s.monitors[0]
        raw = s.grab(mon)
        return Image.frombytes("RGB", raw.size, raw.rgb)

def grab_primary_pil():
    with mss.mss() as s:
        mon = s.monitors[1]
        raw = s.grab(mon)
        return Image.frombytes("RGB", raw.size, raw.rgb)

def copy_image_to_clipboard(img):
    try:
        import win32clipboard
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "BMP")
        data = buf.getvalue()[14:]
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False

def play_sound(ok=True):
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_OK if ok else winsound.MB_ICONERROR)
    except Exception:
        pass

def apply_autostart(enable):
    try:
        startup = os.path.join(os.environ["APPDATA"],
                               r"Microsoft\Windows\Start Menu\Programs\Startup")
        path = os.path.join(startup, "ScreenCraft.bat")
        if enable:
            if getattr(sys, "frozen", False):
                target = '"%s"' % sys.executable
            else:
                pw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
                target = '"%s" "%s"' % (pw, os.path.join(APP_DIR, "screencraft.pyw"))
            with open(path, "w", encoding="utf-8") as f:
                f.write('@echo off\r\nstart "" %s\r\n' % target)
        else:
            if os.path.exists(path):
                os.remove(path)
    except Exception:
        pass

class Recorder:
    def __init__(self, region, fps, quality, cursor=True):
        self.region = region
        self.fps = max(5, int(fps))
        self.cursor = cursor
        self.path = ""
        self.stop_flag = False
        self.started = 0.0
        self.frames = 0
        self.thread = None
        qmap = {"original": None, "1080p": (1920, 1080), "720p": (1280, 720),
                "480p": (854, 480)}
        self.resize = qmap.get(quality)

    def start(self):
        d = os.path.join(os.path.expanduser("~"), "Videos")
        os.makedirs(d, exist_ok=True)
        self.path = os.path.join(d, "ScreenCraft_%s.mp4" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        self.stop_flag = False
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        try:
            w, h = self.region["width"], self.region["height"]
            if self.resize:
                tw, th = self.resize
                out_w, out_h = tw, int(round(tw * h / w))
            else:
                out_w, out_h = w, h
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(self.path, fourcc, self.fps, (out_w, out_h))
            self.started = time.time()
            interval = 1.0 / self.fps
            with mss.mss() as s:
                while not self.stop_flag:
                    t0 = time.time()
                    raw = s.grab(self.region)
                    frame = np.frombuffer(raw.rgb, dtype=np.uint8)
                    frame = frame.reshape((raw.height, raw.width, 3))
                    frame = frame[:, :, ::-1]  # RGB -> BGR
                    if self.resize:
                        frame = cv2.resize(frame, (out_w, out_h))
                    writer.write(frame)
                    self.frames += 1
                    dt = time.time() - t0
                    if dt < interval:
                        time.sleep(interval - dt)
            writer.release()
        except Exception:
            traceback.print_exc()

    def stop(self):
        self.stop_flag = True
        if self.thread:
            self.thread.join(timeout=5)
        return self.path

class EditorWindow(ctk.CTkToplevel):
    TOOLS = [("brush", "Кисть"), ("rect", "Прямоуг."), ("ellipse", "Эллипс"),
             ("arrow", "Стрелка"), ("text", "Текст"), ("crop", "Обрезка")]
    COLORS = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00c7be",
              "#007aff", "#5856d6", "#af52de", "#ff2d55", "#1c1c1e",
              "#8e8e93", "#ffffff"]

    def __init__(self, master, pil_img, cfg, on_done=None):
        super().__init__(master)
        self.cfg = cfg
        self.on_done = on_done
        self.title("ScreenCraft — редактор")
        self.attributes("-topmost", True)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        s = min(1.0, (sw * 0.85) / pil_img.width, (sh * 0.8) / pil_img.height)
        self.scale = s
        disp_w, disp_h = int(pil_img.width * s), int(pil_img.height * s)
        self.base = pil_img.copy()
        self.history = [self.base.copy()]
        self.work = self.base.copy()
        self.tool = "brush"
        self.color = "#ff3b30"
        self.thick = 4
        self.start_xy = None
        self.temp_id = None
        self.undo_temp = None

        top = ctk.CTkFrame(self, height=46, corner_radius=0)
        top.pack(side="top", fill="x")
        self._build_toolbar(top)

        self.canvas = tk.Canvas(self, width=disp_w, height=disp_h,
                                highlightthickness=0, bg="#000000", cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self._refresh_canvas()
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        self.geometry("%dx%d+%d+%d" % (disp_w + 4, disp_h + 56,
                                       max(0, (sw - disp_w) // 2), max(0, (sh - disp_h) // 2 - 20)))

    def _build_toolbar(self, top):
        T = THEMES[self.cfg["theme"]]
        for tool, label in self.TOOLS:
            b = ctk.CTkButton(top, text=label, width=72, height=30,
                              fg_color=T["accent"] if tool == self.tool else "transparent",
                              hover_color=T["accent_hover"],
                              text_color="#ffffff" if tool == self.tool else T["text"],
                              border_width=1, border_color=T["border"],
                              corner_radius=8,
                              command=lambda t=tool: self._set_tool(t))
            b.pack(side="left", padx=4, pady=8)
            if tool == self.tool:
                self.tool_btn = b
        self.color_btns = []
        for c in self.COLORS:
            cb = tk.Canvas(top, width=20, height=20, highlightthickness=2,
                           highlightbackground="#3b82f6" if c == self.color else T["border"],
                           bg=c, cursor="hand2")
            cb.pack(side="left", padx=2, pady=8)
            cb.bind("<Button-1>", lambda e, cc=c, w=cb: self._set_color(cc, w))
            self.color_btns.append(cb)
        ctk.CTkLabel(top, text="Толщина:", text_color=T["muted"]).pack(side="left", padx=(10, 4))
        self.thick_slider = ctk.CTkSlider(top, from_=1, to=20, width=90,
                                          command=self._set_thick)
        self.thick_slider.set(self.thick)
        self.thick_slider.pack(side="left", padx=2)
        for text, cmd in (("↩ Отмена", self._undo), ("Копировать", self._copy),
                          ("Сохранить", self._save)):
            ctk.CTkButton(top, text=text, width=100, height=30, corner_radius=8,
                          fg_color=T["accent"], hover_color=T["accent_hover"],
                          command=cmd).pack(side="right", padx=4, pady=8)

    def _set_tool(self, t):
        self.tool = t
        T = THEMES[self.cfg["theme"]]
        for child in self.winfo_children():
            pass
        # пересобрать тулбар проще всего: пересоздаём подсветку кнопок
        for w in self.winfo_children():
            if isinstance(w, ctk.CTkFrame):
                for b in w.winfo_children():
                    if isinstance(b, ctk.CTkButton) and b.cget("text") in [l for _, l in self.TOOLS]:
                        if b.cget("text") == dict(self.TOOLS)[t]:
                            b.configure(fg_color=T["accent"], text_color="#ffffff")
                        else:
                            b.configure(fg_color="transparent", text_color=T["text"])

    def _set_color(self, c, widget):
        self.color = c
        T = THEMES[self.cfg["theme"]]
        for w in self.color_btns:
            w.configure(highlightbackground=T["border"])
        widget.configure(highlightbackground="#3b82f6")

    def _set_thick(self, v):
        self.thick = int(float(v))

    def _refresh_canvas(self, temp=None):
        img = self.work.copy()
        d = ImageDraw.Draw(img)
        if temp is not None:
            self._draw_shape(d, temp)
        disp = img.resize((self.canvas.winfo_width() or int(self.base.width * self.scale),
                           self.canvas.winfo_height() or int(self.base.height * self.scale)))
        self.photo = ImageTk.PhotoImage(disp)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")

    def _scale_coords(self, x, y):
        return int(x / self.scale), int(y / self.scale)

    def _draw_shape(self, d, spec):
        kind, x1, y1, x2, y2 = spec
        if kind == "rect":
            d.rectangle([x1, y1, x2, y2], outline=self.color, width=self.thick)
        elif kind == "ellipse":
            d.ellipse([x1, y1, x2, y2], outline=self.color, width=self.thick)
        elif kind == "arrow":
            d.line([x1, y1, x2, y2], fill=self.color, width=self.thick)
            ang = np.arctan2(y2 - y1, x2 - x1)
            L = max(12, self.thick * 4)
            for da in (2.6, -2.6):
                ex = x2 + L * np.cos(ang + da)
                ey = y2 + L * np.sin(ang + da)
                d.line([x2, y2, int(ex), int(ey)], fill=self.color, width=self.thick)

    def _on_press(self, e):
        self.start_xy = self._scale_coords(e.x, e.y)
        if self.tool == "brush":
            self.undo_temp = self.work.copy()
        elif self.tool == "text":
            txt = simpledialog.askstring("Текст", "Введите текст:", parent=self)
            if txt:
                d = ImageDraw.Draw(self.work)
                d.text(self.start_xy, txt, fill=self.color)
                self._push_history(); self._refresh_canvas()
            self.start_xy = None
        elif self.tool == "crop":
            pass

    def _on_drag(self, e):
        if self.start_xy is None:
            return
        xy = self._scale_coords(e.x, e.y)
        if self.tool == "brush":
            d = ImageDraw.Draw(self.work)
            d.line([self.start_xy, xy], fill=self.color, width=self.thick)
            self.start_xy = xy
            self._refresh_canvas()
        elif self.tool in ("rect", "ellipse", "arrow", "crop"):
            self._refresh_canvas(temp=(self.tool, self.start_xy[0], self.start_xy[1], xy[0], xy[1]))

    def _on_release(self, e):
        if self.start_xy is None:
            return
        xy = self._scale_coords(e.x, e.y)
        if self.tool in ("rect", "ellipse", "arrow"):
            d = ImageDraw.Draw(self.work)
            self._draw_shape(d, (self.tool, self.start_xy[0], self.start_xy[1], xy[0], xy[1]))
            self._push_history(); self._refresh_canvas()
        elif self.tool == "crop":
            x1, y1 = self.start_xy; x2, y2 = xy
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            if box[2] - box[0] > 4 and box[3] - box[1] > 4:
                self.base = self.base.crop(box)
                self.history = [self.base.copy()]
                self.work = self.base.copy()
                self.scale = min(1.0, (self.winfo_screenwidth() * 0.85) / self.base.width,
                                 (self.winfo_screenheight() * 0.8) / self.base.height)
                self.canvas.configure(width=int(self.base.width * self.scale),
                                      height=int(self.base.height * self.scale))
                self._refresh_canvas()
        elif self.tool == "brush":
            self._push_history()
        self.start_xy = None
        self.undo_temp = None

    def _push_history(self):
        self.history.append(self.work.copy())
        if len(self.history) > 20:
            self.history.pop(0)

    def _undo(self):
        if len(self.history) > 1:
            self.history.pop()
            self.work = self.history[-1].copy()
            self._refresh_canvas()

    def _copy(self):
        if copy_image_to_clipboard(self.work):
            play_sound(True)
            self._finish()
        else:
            play_sound(False)

    def _save(self):
        from tkinter import filedialog
        fmt = self.cfg.get("format", "PNG")
        ext = ".jpg" if fmt == "JPEG" else ".png"
        path = filedialog.asksaveasfilename(defaultextension=ext,
            initialfile="ScreenCraft_%s%s" % (datetime.now().strftime("%Y%m%d_%H%M%S"), ext),
            filetypes=[("Изображение", "*.png *.jpg")])
        if path:
            if fmt == "JPEG":
                self.work.convert("RGB").save(path, "JPEG", quality=self.cfg.get("jpeg_quality", 80))
            else:
                self.work.save(path)
            self._finish()

    def _finish(self):
        if self.on_done:
            self.on_done()
        self.destroy()

class SelectionOverlay:
    def __init__(self, app, record=False):
        self.app = app
        self.record = record
        self.result = None
        self.frozen = grab_primary_pil()  # снимок ДО появления оверлея
        self.win = ctk.CTkToplevel(app.root, fg_color="#000000")
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.configure(cursor="crosshair")
        self.canvas = tk.Canvas(self.win, highlightthickness=0, bg="#000000",
                                cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.disp = ImageTk.PhotoImage(self.frozen)
        self.canvas.create_image(0, 0, image=self.disp, anchor="nw")
        # полупрозрачное затемнение поверх заморозки
        dim = Image.new("RGBA", self.frozen.size, (0, 0, 0, 90))
        base = self.frozen.convert("RGBA")
        base.alpha_composite(dim)
        self.disp = ImageTk.PhotoImage(base.convert("RGB"))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.disp, anchor="nw")
        self.rect_id = None
        self.size_id = None
        self.start = None
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Escape>", lambda e: self._cancel())
        self.win.bind("<Return>", lambda e: self._full())
        self.win.focus_force()
        self.win.grab_set()

    def _press(self, e):
        self.start = (e.x, e.y)
        if self.rect_id:
            self.canvas.delete(self.rect_id)
            self.canvas.delete(self.size_id)
        self.rect_id = self.canvas.create_rectangle(e.x, e.y, e.x, e.y,
                                                    outline="#3b82f6", width=2)
        self.size_id = self.canvas.create_text(e.x, max(0, e.y - 16),
            text="0 × 0", fill="#ffffff", font=("Segoe UI", 12, "bold"))

    def _drag(self, e):
        if not self.start:
            return
        x1, y1 = self.start
        self.canvas.coords(self.rect_id, x1, y1, e.x, e.y)
        self.canvas.coords(self.size_id, (x1 + e.x) // 2, max(12, min(y1, e.y) - 16))
        self.canvas.itemconfigure(self.size_id, text="%d × %d" % (abs(e.x - x1), abs(e.y - y1)))

    def _release(self, e):
        if not self.start:
            return
        x1, y1 = self.start
        x2, y2 = e.x, e.y
        self.win.destroy()
        box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if box[2] - box[0] > 4 and box[3] - box[1] > 4:
            img = self.frozen.crop(box)
            self.result = ("region", box, img)

    def _full(self):
        self.win.destroy()
        self.result = ("fullscreen", None, self.frozen)

    def _cancel(self):
        self.win.destroy()
        self.result = None

class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.cfg = dict(app.cfg)
        T = THEMES[self.cfg["theme"]]
        self.title("ScreenCraft — настройки")
        self.geometry("620x560")
        self.attributes("-topmost", True)
        self.configure(fg_color=T["bg"])
        self.tab = ctk.CTkTabview(self, fg_color=T["panel"],
                                  segmented_button_selected_color=T["accent"],
                                  text_color=T["text"])
        self.tab.pack(fill="both", expand=True, padx=10, pady=10)
        for name in ("Общие", "Скриншоты", "Видео"):
            self.tab.add(name)
        self._build_general(T)
        self._build_shots(T)
        self._build_video(T)

    def _card(self, tab, title):
        T = THEMES[self.cfg["theme"]]
        card = ctk.CTkFrame(tab, fg_color=T["card"], corner_radius=10)
        card.pack(fill="x", padx=8, pady=8)
        ctk.CTkLabel(card, text=title, text_color=T["muted"],
                     font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        return card

    def _row(self, parent, label):
        T = THEMES[self.cfg["theme"]]
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(row, text=label, text_color=T["text"], anchor="w").pack(side="left", fill="x", expand=True)
        return row

    def _switch(self, parent, text, key, command=None):
        T = THEMES[self.cfg["theme"]]
        row = self._row(parent, text)
        var = ctk.BooleanVar(value=bool(self.cfg.get(key)))
        sw = ctk.CTkSwitch(row, text="", variable=var, command=lambda: self._toggle(key, var, command),
                           progress_color=T["accent"])
        sw.pack(side="right")
        return var

    def _toggle(self, key, var, command=None):
        self.cfg[key] = bool(var.get())
        if command:
            command()

    def _build_general(self, tab):
        T = THEMES[self.cfg["theme"]]
        card = self._card(tab, "Клавиши быстрого вызова")
        self.hot_btns = {}
        labels = {"area": "Скриншот области экрана", "fullscreen": "Скриншот всего экрана",
                  "record": "Запись / Стоп видео", "panel": "Показать/скрыть панель",
                  "stop": "Остановить запись"}
        for key, label in labels.items():
            row = self._row(card, label)
            btn = ctk.CTkButton(row, text=self.cfg["hotkeys"].get(key, "?"), width=130,
                                fg_color=T["entry"], hover_color=T["accent_hover"],
                                text_color=T["text"], border_width=1,
                                border_color=T["border"], corner_radius=8,
                                command=lambda k=key, b=None: None)
            btn.configure(command=lambda k=key, b=btn: self._capture_hotkey(k, b))
            btn.pack(side="right")
            self.hot_btns[key] = btn
        card2 = self._card(tab, "Оформление")
        row = self._row(card2, "Тема оформления")
        menu = ctk.CTkOptionMenu(row, values=["Тёмная", "Светлая"],
                                 fg_color=T["entry"], button_color=T["accent"],
                                 text_color=T["text"],
                                 command=lambda v: self._set_theme(v))
        menu.set("Тёмная" if self.cfg["theme"] == "dark" else "Светлая")
        menu.pack(side="right")
        self._switch(card2, "Запускать программу при старте Windows", "start_with_windows",
                     command=lambda: apply_autostart(self.cfg["start_with_windows"]))

    def _capture_hotkey(self, key, btn):
        T = THEMES[self.cfg["theme"]]
        btn.configure(text="Нажмите сочетание...")
        mods = []
        done = {"v": False}
        def norm(n):
            if "ctrl" in n: return "ctrl"
            if "alt" in n: return "alt"
            if "shift" in n: return "shift"
            if "windows" in n or n == "left windows": return "win"
            return n
        def on_key(e):
            if done["v"] or e.event_type != "down":
                return
            n = norm(e.name)
            if n in ("ctrl", "alt", "shift", "win"):
                if n not in mods:
                    mods.append(n)
                return
            done["v"] = True
            combo = "+".join(mods + [n]) if mods else n
            keyboard.unhook(h)
            self.cfg["hotkeys"][key] = combo
            save_config(self.cfg)
            btn.after(0, lambda: btn.configure(text=combo))
            self.app._register_hotkeys()
        h = keyboard.hook(on_key)

    def _set_theme(self, v):
        self.cfg["theme"] = "dark" if v == "Тёмная" else "light"
        save_config(self.cfg)
        self.app.apply_theme(self.cfg["theme"])

    def _build_shots(self, tab):
        card = self._card(tab, "После скриншота")
        self._switch(card, "Всегда активировать редактор", "editor_always")
        self._switch(card, "Копировать в буфер обмена", "copy_to_clipboard")
        self._switch(card, "Также сохранять на компьютер", "save_to_disk",
                     command=self._update_dir_state)
        T = THEMES[self.cfg["theme"]]
        self.dir_row = self._row(card, "Папка для сохранения:")
        self.dir_entry = ctk.CTkEntry(self.dir_row, width=300,
                                      fg_color=T["entry"], text_color=T["muted"],
                                      border_color=T["border"])
        self.dir_entry.insert(0, self.cfg.get("save_dir") or os.path.join(os.path.expanduser("~"), "Desktop"))
        self.dir_entry.pack(side="left", expand=True, fill="x")
        ctk.CTkButton(self.dir_row, text="...", width=36,
                      command=self._pick_dir).pack(side="left", padx=6)
        card2 = self._card(tab, "Формат")
        row = self._row(card2, "Сохранять в формате:")
        fmt_menu = ctk.CTkOptionMenu(row, values=["PNG", "JPEG"], width=120,
                                     fg_color=T["entry"], button_color=T["accent"],
                                     text_color=T["text"],
                                     command=lambda v: self._set_cfg("format", v))
        fmt_menu.set(self.cfg.get("format", "PNG"))
        fmt_menu.pack(side="right")
        row2 = self._row(card2, "Качество JPEG:")
        self.q_slider = ctk.CTkSlider(row2, from_=30, to=100, width=140,
                                      command=lambda v: self._set_cfg("jpeg_quality", int(float(v))))
        self.q_slider.set(self.cfg.get("jpeg_quality", 80))
        self.q_slider.pack(side="right")
        card3 = self._card(tab, "Прочее")
        self._switch(card3, "Проигрывать звук", "sound")

    def _update_dir_state(self):
        pass

    def _pick_dir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory()
        if d:
            self.cfg["save_dir"] = d
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, d)
            save_config(self.cfg)

    def _build_video(self, tab):
        T = THEMES[self.cfg["theme"]]
        card = self._card(tab, "Параметры записи")
        row = self._row(card, "Частота кадров (FPS):")
        fps_menu = ctk.CTkOptionMenu(row, values=["15", "24", "30", "60"], width=110,
                                     fg_color=T["entry"], button_color=T["accent"],
                                     text_color=T["text"],
                                     command=lambda v: self._set_cfg("fps", int(v)))
        fps_menu.set(str(self.cfg.get("fps", 30)))
        fps_menu.pack(side="right")
        row2 = self._row(card, "Качество записи:")
        q_menu = ctk.CTkOptionMenu(row2, values=["Оригинал", "1080p", "720p", "480p"], width=130,
                                   fg_color=T["entry"], button_color=T["accent"],
                                   text_color=T["text"],
                                   command=lambda v: self._set_cfg("quality", {"Оригинал": "original"}.get(v, v)))
        q_menu.set({"original": "Оригинал"}.get(self.cfg.get("quality", "original"), self.cfg.get("quality", "original")))
        q_menu.pack(side="right")
        self._switch(card, "Начинать запись сразу после выделения области", "autostart_record")
        self._switch(card, "Показывать курсор мыши в записи", "show_cursor")

    def _set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

class ScreenCraftApp:
    def __init__(self):
        self.cfg = load_config()
        ctk.set_appearance_mode(self.cfg["theme"])
        self.recorder = None
        self.hotkeys_registered = []
        self._build_panel()
        self._start_tray()
        self._register_hotkeys()
        if self.cfg.get("start_with_windows"):
            apply_autostart(True)
        self.root.withdraw()
        self.root.mainloop()

    # ---------- панель ----------
    def _build_panel(self):
        self.root = ctk.CTk()
        self.root.title("ScreenCraft")
        self.root.geometry("380x430")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.apply_theme(self.cfg["theme"], rebuild=False)

    def apply_theme(self, theme, rebuild=True):
        self.cfg["theme"] = theme
        save_config(self.cfg)
        ctk.set_appearance_mode(theme)
        if rebuild:
            for w in self.root.winfo_children():
                w.destroy()
            self._fill_panel()
        else:
            self._fill_panel()

    def _fill_panel(self):
        T = THEMES[self.cfg["theme"]]
        self.root.configure(fg_color=T["bg"])
        head = ctk.CTkFrame(self.root, fg_color=T["panel"], corner_radius=0, height=54)
        head.pack(fill="x")
        ctk.CTkLabel(head, text="🖥 ScreenCraft", font=("Segoe UI", 17, "bold"),
                     text_color=T["text"]).pack(side="left", padx=16)
        theme_t = "☀" if self.cfg["theme"] == "dark" else "🌙"
        ctk.CTkButton(head, text=theme_t, width=36, corner_radius=8,
                      fg_color="transparent", hover_color=T["card"],
                      text_color=T["text"],
                      command=lambda: self.apply_theme("light" if self.cfg["theme"] == "dark" else "dark")
                      ).pack(side="right", padx=6)
        ctk.CTkButton(head, text="⚙", width=36, corner_radius=8,
                      fg_color="transparent", hover_color=T["card"],
                      text_color=T["text"],
                      command=self.open_settings).pack(side="right")

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=14)
        self.status = ctk.CTkLabel(body, text="Готово к работе", text_color=T["muted"],
                                   font=("Segoe UI", 12))
        self.status.pack(pady=(0, 10))

        actions = [
            ("Скриншот области", self.start_area_capture, False),
            ("Скриншот всего экрана", self.fullscreen_shot, False),
            ("Запись области", lambda: self.start_area_capture(record=True), False),
            ("Запись всего экрана", self.start_fullscreen_record, False),
        ]
        for label, cmd, _ in actions:
            ctk.CTkButton(body, text=label, height=40, corner_radius=10,
                          font=("Segoe UI", 13),
                          fg_color=T["accent"], hover_color=T["accent_hover"],
                          command=cmd).pack(fill="x", pady=4)

        if self.recorder:
            self._show_rec_state()
        else:
            hk = self.cfg["hotkeys"]
            hint = "  ".join("%s — %s" % (hk.get(k, "?").upper(), v) for k, v in
                             [("panel", "панель"), ("record", "запись"),
                              ("area", "область"), ("fullscreen", "экран"),
                              ("stop", "стоп")])
            ctk.CTkLabel(body, text=hint, text_color=T["muted"],
                         font=("Segoe UI", 10)).pack(side="bottom", pady=6)

    # ---------- трей ----------
    def _start_tray(self):
        try:
            import pystray
            img = Image.new("RGB", (64, 64), (59, 130, 246))
            d = ImageDraw.Draw(img)
            d.rectangle([14, 14, 50, 50], outline=(255, 255, 255), width=5)
            menu = pystray.Menu(
                pystray.MenuItem("Показать / скрыть", lambda s, i: self.toggle_visible(), default=True),
                pystray.MenuItem("Скриншот области", lambda s, i: self.root.after(0, self.start_area_capture)),
                pystray.MenuItem("Скриншот экрана", lambda s, i: self.root.after(0, self.fullscreen_shot)),
                pystray.MenuItem("Запись области", lambda s, i: self.root.after(0, lambda: self.start_area_capture(record=True))),
                pystray.MenuItem("Настройки", lambda s, i: self.root.after(0, self.open_settings)),
                pystray.MenuItem("Выход", lambda s, i: self.quit_app()),
            )
            self.tray = pystray.Icon("screencraft", img, "ScreenCraft", menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:
            self.tray = None

    def toggle_visible(self):
        def do():
            if self.root.state() == "withdrawn":
                self.root.deiconify()
                self.root.lift(); self.root.focus_force()
            else:
                self.root.withdraw()
        self.root.after(0, do)

    def hide_to_tray(self):
        self.root.withdraw()

    def quit_app(self):
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        if self.recorder:
            self.recorder.stop()
        os._exit(0)

    # ---------- горячие клавиши ----------
    def _register_hotkeys(self):
        actions = {"area": lambda: self.start_area_capture(),
                   "fullscreen": self.fullscreen_shot,
                   "record": self.toggle_record,
                   "panel": self.toggle_visible,
                   "stop": self.stop_record}
        for hk in self.hotkeys_registered:
            try:
                keyboard.remove_hotkey(hk)
            except Exception:
                pass
        self.hotkeys_registered = []
        for key, cb in actions.items():
            combo = self.cfg["hotkeys"].get(key)
            if not combo:
                continue
            try:
                self.hotkeys_registered.append(keyboard.add_hotkey(combo, self._safe(cb)))
            except Exception:
                pass

    def _safe(self, cb):
        def wrap():
            try:
                self.root.after(0, cb)
            except Exception:
                pass
        return wrap

    # ---------- скриншоты ----------
    def start_area_capture(self, record=False):
        self.root.withdraw()
        def run():
            ov = SelectionOverlay(self, record=record)
            def wait():
                while ov.win.winfo_exists():
                    time.sleep(0.05)
                res = ov.result
                if res is None:
                    self.root.after(0, lambda: self.root.deiconify())
                    return
                kind, box, img = res
                if kind == "region" and record:
                    self.root.after(0, lambda: self._start_record(box))
                elif kind == "region":
                    self.root.after(0, lambda: self._after_shot(img))
                else:
                    self.root.after(0, lambda: self._after_shot(grab_all_pil()))
            threading.Thread(target=wait, daemon=True).start()
        self.root.after(60, run)

    def fullscreen_shot(self):
        img = grab_all_pil()
        self._after_shot(img)

    def _after_shot(self, img):
        if self.cfg.get("copy_to_clipboard"):
            copy_image_to_clipboard(img)
        if self.cfg.get("save_to_disk"):
            try:
                d = self.cfg.get("save_dir") or os.path.join(os.path.expanduser("~"), "Desktop")
                fmt = self.cfg.get("format", "PNG")
                path = os.path.join(d, "ScreenCraft_%s.%s" % (
                    datetime.now().strftime("%Y%m%d_%H%M%S"), "jpg" if fmt == "JPEG" else "png"))
                if fmt == "JPEG":
                    img.convert("RGB").save(path, "JPEG", quality=self.cfg.get("jpeg_quality", 80))
                else:
                    img.save(path)
            except Exception:
                pass
        if self.cfg.get("sound"):
            play_sound(True)
        if self.cfg.get("editor_always", True) or not self.cfg.get("copy_to_clipboard"):
            EditorWindow(self.root, img, self.cfg)
        else:
            self.status.configure(text="Скопировано в буфер обмена")

    # ---------- запись ----------
    def start_area_capture_record(self):
        self.start_area_capture(record=True)

    def start_fullscreen_record(self):
        with mss.mss() as s:
            mon = s.monitors[1]
            box = (mon["left"], mon["top"], mon["width"], mon["height"])
        self._start_record(box)

    def _start_record(self, box):
        if self.recorder:
            return
        region = {"left": box[0], "top": box[1], "width": box[2], "height": box[3]}
        self.recorder = Recorder(region, self.cfg.get("fps", 30),
                                 self.cfg.get("quality", "original"),
                                 cursor=self.cfg.get("show_cursor", True))
        self.recorder.start()
        self._show_rec_state()

    def toggle_record(self):
        if self.recorder:
            self.stop_record()
        else:
            self.start_area_capture(record=True)

    def stop_record(self):
        if not self.recorder:
            return
        path = self.recorder.stop()
        self.recorder = None
        self._fill_panel()
        if path and os.path.exists(path):
            try:
                os.startfile(os.path.dirname(path))
            except Exception:
                pass

    def _show_rec_state(self):
        T = THEMES[self.cfg["theme"]]
        self.status.configure(text="● Идёт запись...", text_color=T["danger"])
        def tick():
            if not self.recorder:
                return
            secs = int(time.time() - self.recorder.started)
            try:
                self.status.configure(text="● REC  %02d:%02d" % (secs // 60, secs % 60),
                                      text_color=T["danger"])
            except Exception:
                pass
            self.root.after(1000, tick)
        tick()

    def open_settings(self):
        SettingsWindow(self)

if __name__ == "__main__":
    ScreenCraftApp()
