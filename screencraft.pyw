# -*- coding: utf-8 -*-
"""
ScreenCraft 4.0 — скриншоты и запись экрана.
Современный интерфейс (CustomTkinter), тёмная/светлая темы, трей,
настраиваемые глобальные горячие клавиши, редактор, запись видео.
"""
import ctypes
import json
import os
import queue
import sys
import threading
import time
import winsound
from datetime import datetime
from io import BytesIO

import cv2
import customtkinter as ctk
import keyboard
import mss
import numpy as np
import pystray
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageDraw, ImageTk

APP_NAME = "ScreenCraft"
APP_VERSION = "4.0"

# ------------------------------------------------------------------
# Пути, конфиг, лог ошибок
# ------------------------------------------------------------------

def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def config_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ScreenCraft")
    os.makedirs(d, exist_ok=True)
    return d

CONFIG_PATH = os.path.join(config_dir(), "config.json")

DEFAULT_HOTKEYS = {
    "region_shot": "f10",
    "screen_shot": "f11",
    "record_region": "f9",
    "record_screen": "ctrl+shift+f9",
    "toggle_panel": "f8",
    "stop_record": "f12",
}

HOTKEY_TITLES = {
    "region_shot": "Скриншот области экрана",
    "screen_shot": "Скриншот всего экрана",
    "record_region": "Запись/стоп области",
    "record_screen": "Запись/стоп экрана",
    "toggle_panel": "Показать/скрыть панель",
    "stop_record": "Остановить запись",
}

DEFAULTS = {
    "theme": "dark",
    "hotkeys": dict(DEFAULT_HOTKEYS),
    "autostart": False,
    "sounds": True,
    "editor_open": True,
    "copy_to_clipboard": False,
    "save_to_disk": True,
    "save_folder": "",
    "format": "PNG",
    "jpeg_quality": 80,
    "fps": 30,
    "record_quality": "1080p",
    "record_cursor": True,
    "record_autostart": False,
}

def log_error(msg):
    try:
        with open(os.path.join(app_dir(), "screencraft_error.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

def load_config():
    cfg = dict(DEFAULTS)
    cfg["hotkeys"] = dict(DEFAULT_HOTKEYS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k, v in data.items():
            if k == "hotkeys":
                for hk, val in v.items():
                    cfg["hotkeys"][hk] = val
            else:
                cfg[k] = v
    except Exception:
        pass
    return cfg

class Settings:
    def __init__(self):
        self.data = load_config()
    def get(self, key):
        return self.data.get(key, DEFAULTS.get(key))
    def set(self, key, value, save=True):
        self.data[key] = value
        if save:
            self.save()
    def save(self):
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            log_error("config save: %r" % e)

# ------------------------------------------------------------------
# Тема оформления
# ------------------------------------------------------------------

THEMES = {
    "dark": {
        "bg": "#0f1115",
        "card": "#181c24",
        "card2": "#1f2531",
        "border": "#2a3140",
        "text": "#e8ecf4",
        "muted": "#8a93a6",
        "accent": "#3b82f6",
        "accent_hover": "#5b95f8",
        "accent_text": "#ffffff",
        "danger": "#ef4444",
    },
    "light": {
        "bg": "#f2f4f8",
        "card": "#ffffff",
        "card2": "#eef1f6",
        "border": "#dfe4ec",
        "text": "#1a2030",
        "muted": "#5f6779",
        "accent": "#2563eb",
        "accent_hover": "#1d4fd7",
        "accent_text": "#ffffff",
        "danger": "#dc2626",
    },
}

def theme():
    return THEMES[SETTINGS.get("theme")]

# ------------------------------------------------------------------
# Одиночный экземпляр
# ------------------------------------------------------------------

def acquire_mutex():
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW(None, False, "Global\\ScreenCraft_v4_mutex")
    return k32.GetLastError() == 0  # False => уже запущен

# ------------------------------------------------------------------
# Вспомогательное: экран, буфер обмена, звук, автозапуск
# ------------------------------------------------------------------

def virtual_screen():
    u32 = ctypes.windll.user32
    u32.SetProcessDPIAware()
    x = u32.GetSystemMetrics(76)
    y = u32.GetSystemMetrics(77)
    w = u32.GetSystemMetrics(78)
    h = u32.GetSystemMetrics(79)
    if w <= 0 or h <= 0:
        x, y = 0, 0
        u32.SetProcessDPIAware()
        w = u32.GetSystemMetrics(0)
        h = u32.GetSystemMetrics(1)
    return x, y, w, h

def grab_screen():
    with mss.mss() as sct:
        mon = sct.monitors[0]
        img = sct.grab(mon)
        return Image.frombytes("RGB", img.size, img.bgra, "raw", "BGRX")

def beep():
    if SETTINGS.get("sounds"):
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

def copy_to_clipboard(pil_img):
    try:
        import win32clipboard
        img = pil_img.convert("RGB")
        buf = BytesIO()
        img.save(buf, "BMP")
        data = buf.getvalue()[14:]
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
        win32clipboard.CloseClipboard()
        return True
    except Exception as e:
        log_error("clipboard: %r" % e)
        return False

def pictures_dir():
    d = SETTINGS.get("save_folder")
    if d and os.path.isdir(d):
        return d
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if os.path.isdir(desktop):
        return desktop
    return os.path.join(os.path.expanduser("~"), "Pictures")

def set_autostart(enabled):
    if winreg is None:
        return
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0, winreg.KEY_SET_VALUE)
        if enabled:
            exe = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
            winreg.SetValueEx(key, "ScreenCraft", 0, winreg.REG_SZ, '"%s"' % exe)
        else:
            try:
                winreg.DeleteValue(key, "ScreenCraft")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception as e:
        log_error("autostart: %r" % e)

# ------------------------------------------------------------------
# Выделение области (замороженный кадр)
# ------------------------------------------------------------------

class RegionSelector:
    """Оверлей на весь виртуальный экран: фон — снимок экрана (замороженный),
    затемнение вокруг выделения, рамка с размерами, Esc — отмена, Enter — весь экран."""

    def __init__(self, app, frame, mode="shot"):
        self.app = app
        self.frame = frame
        self.mode = mode
        vx, vy, vw, vh = virtual_screen()
        self.vx, self.vy = vx, vy
        self.w, self.h = vw, vh

        self.dark = frame.copy()
        ImageDraw.Draw(self.dark).rectangle([0, 0, vw, vh], fill=(10, 12, 18, 130))

        self.tk_dark = ImageTk.PhotoImage(self.dark)
        self.tk_bright = None

        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.geometry("%dx%d+%d+%d" % (vw, vh, vx, vy))
        self.win.attributes("-topmost", True)
        self.win.configure(bg="black")
        self.win.grab_set()

        self.canvas = tk.Canvas(self.win, cursor="crosshair", highlightthickness=0, bg="black")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, image=self.tk_dark, anchor="nw")

        self.rect_id = None
        self.bright_id = None
        self.label_id = None
        self.start = None
        self.cur = None

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.win.bind("<Escape>", lambda e: self.close(None))
        self.win.bind("<Return>", lambda e: self.close((0, 0, vw, vh)))
        self.win.focus_force()

    def on_press(self, e):
        self.start = (e.x, e.y)
        self.cur = (e.x, e.y)
        self.rect_id = self.canvas.create_rectangle(0, 0, 0, 0, outline="#3b82f6", width=2)

    def on_motion(self, e):
        if not self.start:
            return
        self.cur = (e.x, e.y)
        x0, y0 = self.start
        x1, y1 = self.cur
        rx0, rx1 = sorted((x0, x1))
        ry0, ry1 = sorted((y0, y1))
        self.canvas.coords(self.rect_id, rx0, ry0, rx1, ry1)
        # яркая зона поверх затемнения
        crop = self.frame.crop((rx0, ry0, rx1, ry1))
        self.tk_bright = ImageTk.PhotoImage(crop)
        if self.bright_id is None:
            self.bright_id = self.canvas.create_image(rx0, ry0, image=self.tk_bright, anchor="nw")
        else:
            self.canvas.coords(self.bright_id, rx0, ry0)
            self.canvas.itemconfig(self.bright_id, image=self.tk_bright)
        # подпись с размерами
        txt = "%d \u00d7 %d" % (rx1 - rx0, ry1 - ry0)
        lx = rx0
        ly = ry0 - 24 if ry0 > 30 else ry1 + 10
        if self.label_id is None:
            self.label_id = self.canvas.create_text(
                lx + 6, ly, text=txt, fill="#ffffff", font=("Segoe UI", 12, "bold"),
                anchor="nw")
        else:
            self.canvas.coords(self.label_id, lx + 6, ly)
            self.canvas.itemconfig(self.label_id, text=txt, anchor="nw")

    def on_release(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        x1, y1 = (e.x, e.y)
        rx0, rx1 = sorted((x0, x1))
        ry0, ry1 = sorted((y0, y1))
        if rx1 - rx0 < 4 or ry1 - ry0 < 4:
            self.close(None)
            return
        self.close((rx0, ry0, rx1, ry1))

    def close(self, region):
        try:
            self.win.grab_release()
        except Exception:
            pass
        self.win.destroy()
        self.app.on_selector_done(region, self.frame, self.mode)

# ------------------------------------------------------------------
# Редактор скриншота
# ------------------------------------------------------------------

TOOLS = [("brush", "\u270e", "Кисть"),
         ("rect", "\u25ad", "Прямоугольник"),
         ("ellipse", "\u25ef", "Эллипс"),
         ("arrow", "\u21e8", "Стрелка"),
         ("text", "A", "Текст"),
         ("crop", "\u2702", "Обрезка")]

PALETTE = ["#ef4444", "#f97316", "#eab308", "#22c55e", "#06b6d4",
           "#3b82f6", "#8b5cf6", "#ec4899", "#0f1115", "#ffffff"]

class Editor:
    def __init__(self, app, image):
        self.app = app
        self.img = image.convert("RGB")
        self.undo_stack = []
        self.tool = "brush"
        self.color = "#ef4444"
        self.thick = 4
        self.scale = 1.0
        self.drag = None
        self._disp_img = None

        self.win = ctk.CTkToplevel(app.root)
        self.win.title("ScreenCraft — редактор")
        self.win.geometry("1100x760")
        self.win.attributes("-topmost", True)
        self.win.configure(fg_color=theme()["bg"])
        self.win.after(50, self.win.lift)

        top = ctk.CTkFrame(self.win, fg_color=theme()["card"], corner_radius=14)
        top.pack(fill="x", padx=14, pady=(14, 8))

        self.tool_buttons = {}
        for key, icon, title in TOOLS:
            b = ctk.CTkButton(top, text=icon, width=44, height=40, corner_radius=10,
                              font=("Segoe UI", 16), fg_color=theme()["card2"],
                              hover_color=theme()["accent"],
                              text_color=theme()["text"],
                              command=lambda k=key: self.set_tool(k))
            b.pack(side="left", padx=4, pady=8)
            self.tool_buttons[key] = b

        ctk.CTkButton(top, text="\u21ba", width=44, height=40, corner_radius=10,
                      font=("Segoe UI", 16), fg_color=theme()["card2"],
                      hover_color=theme()["border"], text_color=theme()["text"],
                      command=self.undo).pack(side="left", padx=(12, 4), pady=8)

        ctk.CTkSlider(top, from_=1, to=16, number_of_steps=15, width=110,
                      command=self.set_thick).pack(side="left", padx=(14, 4), pady=8)
        self.thick_label = ctk.CTkLabel(top, text="4", width=24,
                                        font=("Segoe UI", 12, "bold"),
                                        text_color=theme()["text"])
        self.thick_label.pack(side="left", padx=(0, 12), pady=8)

        for i, col in enumerate(PALETTE):
            b = ctk.CTkButton(top, text="", width=22, height=22, corner_radius=11,
                              fg_color=col, hover_color=col, border_width=2,
                              border_color=theme()["border"],
                              command=lambda c=col: self.set_color(c))
            if i == 0:
                b.configure(border_color="#ffffff", border_width=3)
            b.pack(side="left", padx=2, pady=8)

        spacer = ctk.CTkFrame(top, fg_color="transparent")
        spacer.pack(side="left", expand=True, fill="both")

        ctk.CTkButton(top, text="Копировать", width=120, height=40, corner_radius=10,
                      fg_color=theme()["card2"], hover_color=theme()["border"],
                      text_color=theme()["text"],
                      command=self.do_copy).pack(side="right", padx=4, pady=8)
        ctk.CTkButton(top, text="Сохранить", width=120, height=40, corner_radius=10,
                      fg_color=theme()["accent"], hover_color=theme()["accent_hover"],
                      text_color=theme()["accent_text"],
                      command=self.do_save).pack(side="right", padx=4, pady=8)

        self.canvas = tk.Canvas(self.win, highlightthickness=0, bg=theme()["bg"])
        self.canvas.pack(fill="both", expand=True, padx=14, pady=(4, 14))

        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)

        self.win.bind("<Control-z>", lambda e: self.undo())
        self.win.after(150, lambda: self.fit())
        self.set_tool("brush")

    # --- подгонка масштаба ---
    def fit(self):
        cw = max(self.canvas.winfo_width(), 400)
        ch = max(self.canvas.winfo_height(), 300)
        iw, ih = self.img.size
        self.scale = min(1.0, (cw - 20) / iw, (ch - 20) / ih)
        self.redraw()

    def to_img(self, cx, cy):
        return (int(cx / self.scale), int(cy / self.scale))

    def redraw(self, preview=None):
        base = self.img if preview is None else preview
        disp = base
        if self.scale != 1.0:
            disp = base.resize((max(1, int(base.width * self.scale)),
                                max(1, int(base.height * self.scale))), Image.LANCZOS)
        self._disp_img = ImageTk.PhotoImage(disp)
        self.canvas.delete("all")
        self.canvas.create_image(10, 10, image=self._disp_img, anchor="nw")

    # --- инструменты ---
    def set_tool(self, tool):
        self.tool = tool
        for k, b in self.tool_buttons.items():
            b.configure(fg_color=theme()["accent"] if k == tool else theme()["card2"],
                        text_color=theme()["accent_text"] if k == tool else theme()["text"])

    def set_color(self, col):
        self.color = col

    def set_thick(self, val):
        self.thick = int(float(val))
        self.thick_label.configure(text=str(self.thick))

    def push_undo(self):
        self.undo_stack.append(self.img.copy())
        if len(self.undo_stack) > 30:
            self.undo_stack.pop(0)

    def undo(self):
        if self.undo_stack:
            self.img = self.undo_stack.pop()
            self.fit()

    def press(self, e):
        self.drag = (e.x, e.y)
        self._moved = (e.x, e.y)
        if self.tool == "brush":
            self.push_undo()
        elif self.tool == "text":
            self.push_undo()
            import tkinter.simpledialog as sd
            txt = sd.askstring("Текст", "Введите текст:", parent=self.win)
            if txt:
                d = ImageDraw.Draw(self.img)
                d.text(self.to_img(e.x, e.y), txt, fill=self.color, font=ImageFont_truetype(self.thick * 5 + 20))
                self.redraw()
            self.drag = None

    def motion(self, e):
        if not self.drag:
            return
        self._moved = (e.x, e.y)
        if self.tool == "brush":
            # рисуем кисть прямо по базе, показываем без предварительного просмотра
            d = ImageDraw.Draw(self.img)
            p0 = self.to_img(*self.drag)
            p1 = self.to_img(e.x, e.y)
            d.line([p0, p1], fill=self.color, width=self.thick, joint="curve")
            d.ellipse([p0[0] - self.thick / 2, p0[1] - self.thick / 2,
                       p0[0] + self.thick / 2, p0[1] + self.thick / 2], fill=self.color)
            self.drag = (e.x, e.y)
            self.redraw()
        elif self.tool in ("rect", "ellipse", "arrow", "crop"):
            self.preview_shape()

    def preview_shape(self):
        prev = self.img.copy()
        d = ImageDraw.Draw(prev)
        x0, y0 = self.to_img(*self.drag)
        x1, y1 = self.to_img(*self._moved)
        if self.tool == "rect":
            d.rectangle([x0, y0, x1, y1], outline=self.color, width=self.thick)
        elif self.tool == "ellipse":
            d.ellipse([x0, y0, x1, y1], outline=self.color, width=self.thick)
        elif self.tool == "arrow":
            self._arrow_line(d, x0, y0, x1, y1, self.color, self.thick)
        self.redraw(preview=prev)

    @staticmethod
    def _arrow_line(d, x0, y0, x1, y1, color, width):
        import math
        d.line([x0, y0, x1, y1], fill=color, width=max(2, width))
        ang = math.atan2(y1 - y0, x1 - x0)
        size = max(14, (abs(x1 - x0) + abs(y1 - y0)) * 0.12)
        d.line([(x1 + size * math.cos(ang + 2.55), y1 + size * math.sin(ang + 2.55)),
                (x1, y1),
                (x1 + size * math.cos(ang - 2.55), y1 + size * math.sin(ang - 2.55))],
               fill=color, width=max(2, width), joint="curve")

    def release(self, e):
        if not self.drag:
            return
        x0, y0 = self.to_img(*self.drag)
        x1, y1 = self.to_img(e.x, e.y)
        self.drag = None
        if self.tool == "brush":
            return
        if self.tool in ("rect", "ellipse"):
            self.push_undo()
            d = ImageDraw.Draw(self.img)
            if self.tool == "rect":
                d.rectangle([x0, y0, x1, y1], outline=self.color, width=self.thick)
            else:
                d.ellipse([x0, y0, x1, y1], outline=self.color, width=self.thick)
        elif self.tool == "arrow":
            self.push_undo()
            self._arrow_commit(x0, y0, x1, y1)
        elif self.tool == "crop":
            rx0, rx1 = sorted((x0, x1))
            ry0, ry1 = sorted((y0, y1))
            if rx1 - rx0 > 3 and ry1 - ry0 > 3:
                self.push_undo()
                self.img = self.img.crop((rx0, ry0, rx1, ry1))
        self.redraw()

    def _arrow_commit(self, x0, y0, x1, y1):
        d = ImageDraw.Draw(self.img)
        self._arrow_line(d, x0, y0, x1, y1, self.color, self.thick)

    def do_copy(self):
        if copy_to_clipboard(self.img):
            beep()
            self.win.destroy()

    def do_save(self):
        fmt = SETTINGS.get("format")
        default = os.path.join(pictures_dir(),
                               "screenshot_%s.%s" % (datetime.now().strftime("%Y%m%d_%H%M%S"),
                                                     fmt.lower()))
        ftypes = [("PNG", "*.png"), ("JPEG", "*.jpg")] if fmt == "PNG" else \
                 [("JPEG", "*.jpg"), ("PNG", "*.png")]
        path = filedialog.asksaveasfilename(parent=self.win, initialfile=os.path.basename(default),
                                            initialdir=os.path.dirname(default),
                                            defaultextension="." + fmt.lower(), filetypes=ftypes)
        if path:
            img = self.img
            if path.lower().endswith((".jpg", ".jpeg")):
                img = img.convert("RGB")
                img.save(path, quality=SETTINGS.get("jpeg_quality"))
            else:
                img.save(path)
            beep()
            self.win.destroy()

def ImageFont_truetype(size):
    from PIL import ImageFont
    for name in ("segoeui.ttf", "arial.ttf", "tahoma.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()

# ------------------------------------------------------------------
# Запись видео
# ------------------------------------------------------------------

class Recorder(threading.Thread):
    def __init__(self, region, app):
        super().__init__(daemon=True)
        self.region = region  # dict с left/top/width/height в координатах виртуального экрана
        self.app = app
        self.stop_event = threading.Event()
        self.path = None

    def run(self):
        fps = int(SETTINGS.get("fps") or 30)
        q = SETTINGS.get("record_quality")
        vx, vy = self.app.vscreen[:2]
        left = self.region["left"] - vx
        top = self.region["top"] - vy
        target = None
        if q == "1080p" and self.region["height"] > 1080:
            target = int(1080 * self.region["width"] / self.region["height"]), 1080
        elif q == "720p" and self.region["height"] > 720:
            target = int(720 * self.region["width"] / self.region["height"]), 720
        elif q == "480p" and self.region["height"] > 480:
            target = int(480 * self.region["width"] / self.region["height"]), 480

        fname = "recording_%s.mp4" % datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(pictures_dir(), fname)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        try:
            with mss.mss() as sct:
                mon = {"left": self.region["left"], "top": self.region["top"],
                       "width": self.region["width"], "height": self.region["height"]}
                first = sct.grab(mon)
                frame = np.array(first)[:, :, :3].copy()
                h, w = frame.shape[:2]
                if target is None:
                    target = (w, h)
                writer = cv2.VideoWriter(self.path, fourcc, fps, target)
                if not writer.isOpened():
                    raise RuntimeError("VideoWriter не открылся")
                u32 = ctypes.windll.user32
                frame_interval = 1.0 / fps
                while not self.stop_event.is_set():
                    t0 = time.perf_counter()
                    raw = sct.grab(mon)
                    arr = np.array(raw)[:, :, :3]
                    if (w, h) != target:
                        arr = cv2.resize(arr, target)
                    if SETTINGS.get("record_cursor"):
                        class PT(ctypes.Structure):
                            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
                        pt = PT()
                        u32.GetCursorPos(ctypes.byref(pt))
                        cx = int(pt.x - self.region["left"]) * target[0] // w
                        cy = int(pt.y - self.region["top"]) * target[1] // h
                        if 0 <= cx < target[0] and 0 <= cy < target[1]:
                            cv2.circle(arr, (cx, cy), 6, (0, 0, 255), -1)
                            cv2.circle(arr, (cx, cy), 8, (255, 255, 255), 1)
                    writer.write(arr)
                    dt = time.perf_counter() - t0
                    if dt < frame_interval:
                        time.sleep(frame_interval - dt)
                writer.release()
            self.app.enqueue("record_done")
        except Exception as e:
            log_error("recorder: %r" % e)
            self.app.enqueue("record_done")

    def stop(self):
        self.stop_event.set()

class RecIndicator:
    """Маленькое окно-пилюля с REC и таймером."""
    def __init__(self, app, recorder):
        self.app = app
        self.recorder = recorder
        self.t0 = time.time()
        th = theme()
        self.win = ctk.CTkToplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        w, h = 230, 56
        sx, sy, sw, sh = app.vscreen
        self.win.geometry("%dx%d+%d+%d" % (w, h, sx + sw - w - 24, sy + 24))
        self.win.configure(fg_color=th["card"])
        bar = ctk.CTkFrame(self.win, fg_color=th["card"], corner_radius=16)
        bar.pack(fill="both", expand=True)
        ctk.CTkLabel(bar, text="\u25cf", text_color=th["danger"],
                     font=("Segoe UI", 18)).pack(side="left", padx=(16, 8), pady=8)
        self.lbl = ctk.CTkLabel(bar, text="REC 00:00", font=("Segoe UI", 15, "bold"),
                                text_color=th["text"])
        self.lbl.pack(side="left", pady=8)
        ctk.CTkButton(bar, text="\u25a0", width=40, corner_radius=10,
                      fg_color=th["danger"], hover_color="#b91c1c",
                      text_color="#ffffff", command=self.stop
                      ).pack(side="right", padx=12, pady=8)
        self.win.after(500, self.tick)

    def tick(self):
        if not self.win.winfo_exists():
            return
        s = int(time.time() - self.t0)
        self.lbl.configure(text="REC %02d:%02d" % (s // 60, s % 60))
        self.win.after(500, self.tick)

    def stop(self):
        if self.recorder:
            self.recorder.stop()

# ------------------------------------------------------------------
# Панель управления
# ------------------------------------------------------------------

class Panel(ctk.CTkToplevel):
    def __init__(self, app):
        self.app = app
        th = theme()
        super().__init__(app.root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(fg_color=th["bg"])
        W, H = 300, 372
        sx, sy, sw, sh = app.vscreen
        self.geometry("%dx%d+%d+%d" % (W, H, sx + sw - W - 28, sy + sh - H - 60))
        self._drag = None

        # шапка
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(head, text="ScreenCraft", font=("Segoe UI", 16, "bold"),
                     text_color=th["text"]).pack(side="left")
        ctk.CTkButton(head, text="\u263c", width=32, height=32, corner_radius=10,
                      fg_color=th["card2"], hover_color=th["border"],
                      text_color=th["text"],
                      command=app.toggle_theme).pack(side="right", padx=(6, 0))
        ctk.CTkButton(head, text="\u2013", width=32, height=32, corner_radius=10,
                      fg_color=th["card2"], hover_color=th["border"],
                      text_color=th["text"],
                      command=self.withdraw).pack(side="right", padx=6)
        for widget in (head,):
            widget.bind("<ButtonPress-1>", self.drag_start)
            widget.bind("<B1-Motion>", self.drag_move)

        # сетка кнопок
        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=14, pady=8)
        buttons = [
            ("\u25fa", "Область", lambda: app.enqueue("region_shot")),
            ("\u25a3", "Экран", lambda: app.enqueue("screen_shot")),
            ("\u25cf", "Запись\nобласти", lambda: app.enqueue("record_region")),
            ("\u25cf", "Запись\nэкрана", lambda: app.enqueue("record_screen")),
        ]
        for i, (icon, txt, cmd) in enumerate(buttons):
            r, c = divmod(i, 2)
            b = ctk.CTkButton(grid, text="%s\n%s" % (icon, txt), width=128, height=64,
                              corner_radius=14, font=("Segoe UI", 13),
                              fg_color=th["card"], hover_color=th["accent"],
                              text_color=th["text"], command=cmd)
            b.grid(row=r, column=c, padx=4, pady=6, sticky="nsew")
        grid.columnconfigure((0, 1), weight=1)
        grid.rowconfigure((0, 1), weight=1)

        # низ: настройки
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(fill="x", padx=14, pady=(4, 12))
        ctk.CTkButton(bottom, text="\u2699  Настройки", height=42, corner_radius=12,
                      font=("Segoe UI", 13), fg_color=th["card2"],
                      hover_color=th["border"], text_color=th["text"],
                      command=app.open_settings).pack(fill="x")
        ctk.CTkLabel(bottom, text="F9 запись · F10/F11 скриншот · F8 панель",
                     font=("Segoe UI", 10), text_color=th["muted"]).pack(pady=(6, 0))

    def drag_start(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())
    def drag_move(self, e):
        if self._drag:
            self.geometry("+%d+%d" % (e.x_root - self._drag[0], e.y_root - self._drag[1]))

# ------------------------------------------------------------------
# Окно настроек
# ------------------------------------------------------------------

class SettingsWindow:
    def __init__(self, app):
        self.app = app
        th = theme()
        self.win = ctk.CTkToplevel(app.root)
        self.win.title("Настройки ScreenCraft")
        self.win.geometry("560x640")
        self.win.attributes("-topmost", True)
        self.win.after(60, self.win.lift)
        self.hotkey_capture = None  # key currently being captured

        tabs = ctk.CTkTabview(self.win, fg_color=th["bg"],
                              segmented_button_selected_color=th["accent"],
                              segmented_button_selected_hover_color=th["accent_hover"])
        tabs.pack(fill="both", expand=True, padx=12, pady=12)
        for name in ("Общие", "Скриншоты", "Видео"):
            tabs.add(name)
        self._tab_general(tabs.tab("Общие"))
        self._tab_shots(tabs.tab("Скриншоты"))
        self._tab_video(tabs.tab("Видео"))

    def card(self, parent, title):
        th = theme()
        c = ctk.CTkFrame(parent, fg_color=th["card"], corner_radius=14,
                         border_width=1, border_color=th["border"])
        c.pack(fill="x", padx=8, pady=(10, 4))
        ctk.CTkLabel(c, text=title, font=("Segoe UI", 12, "bold"),
                     text_color=th["muted"], anchor="w").pack(fill="x", padx=14, pady=(10, 2))
        inner = ctk.CTkFrame(c, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=(2, 12))
        return inner

    # ---- Общие ----
    def _tab_general(self, parent):
        th = theme()
        hk_card = self.card(parent, "Клавиши быстрого вызова")
        self.hk_buttons = {}
        for key, title in HOTKEY_TITLES.items():
            row = ctk.CTkFrame(hk_card, fg_color="transparent")
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=title, font=("Segoe UI", 13),
                         text_color=th["text"], anchor="w").pack(side="left", fill="x", expand=True)
            cur = SETTINGS.get("hotkeys").get(key) or "—"
            self.hk_buttons[key] = ctk.CTkButton(
                row, text=self.hk_display(cur), width=150,
                fg_color=th["card2"], hover_color=th["accent"],
                text_color=th["text"], corner_radius=10,
                command=lambda k=key: self.capture_hotkey(k))
            self.hk_buttons[key].pack(side="right")
            ctk.CTkButton(row, text="\u2297", width=32, height=36, corner_radius=10,
                          fg_color=th["card2"], hover_color=th["danger"],
                          text_color=th["text"],
                          command=lambda k=key: self.clear_hotkey(k)).pack(side="right", padx=(0, 6))
        self.hk_hint = ctk.CTkLabel(hk_card, text="", font=("Segoe UI", 11),
                                    text_color=th["accent"])
        self.hk_hint.pack(fill="x", pady=(4, 0))

        other = self.card(parent, "Прочее")
        self.var_autostart = ctk.BooleanVar(value=SETTINGS.get("autostart"))
        ctk.CTkSwitch(other, text="Запускать программу при старте Windows",
                      text_color=th["text"], variable=self.var_autostart,
                      command=self.apply_autostart).pack(anchor="w", pady=4)
        self.var_sound = ctk.BooleanVar(value=SETTINGS.get("sounds"))
        ctk.CTkSwitch(other, text="Проигрывать звук скриншота",
                      text_color=th["text"], variable=self.var_sound,
                      command=lambda: SETTINGS.set("sounds", self.var_sound.get())
                      ).pack(anchor="w", pady=4)
        ctk.CTkLabel(other, text="Тема оформления", font=("Segoe UI", 13),
                     text_color=th["text"]).pack(anchor="w", pady=(10, 2))
        seg = ctk.CTkSegmentedButton(other, values=["Тёмная", "Светлая"],
                                     font=("Segoe UI", 12),
                                     selected_color=th["accent"],
                                     selected_hover_color=th["accent_hover"],
                                     unselected_color=th["card2"],
                                     command=self.apply_theme)
        seg.set("Тёмная" if SETTINGS.get("theme") == "dark" else "Светлая")
        seg.pack(anchor="w", pady=4)

    @staticmethod
    def hk_display(hk):
        if not hk:
            return "—"
        parts = hk.split("+")
        return " + ".join(p.upper() if len(p) <= 3 else p.capitalize() for p in parts)

    def capture_hotkey(self, key):
        th = theme()
        self.hk_capture_key = key
        self.hk_hint.configure(text="Нажмите новое сочетание клавиш… (Esc — отмена)")
        self.hk_buttons[key].configure(fg_color=th["accent"])
        def reader():
            try:
                combo = keyboard.read_hotkey(suppress=False)
            except Exception:
                combo = None
            if combo and combo.lower() != "esc":
                self.app.enqueue(("set_hotkey", key, combo))
        threading.Thread(target=reader, daemon=True).start()

    def clear_hotkey(self, key):
        self.app.enqueue(("set_hotkey", key, None))

    def apply_autostart(self):
        val = self.var_autostart.get()
        SETTINGS.set("autostart", val)
        set_autostart(val)

    def apply_theme(self, value):
        self.app.toggle_theme(force="dark" if value == "Тёмная" else "light")

    # ---- Скриншоты ----
    def _tab_shots(self, parent):
        th = theme()
        c1 = self.card(parent, "После скриншота")
        self.var_editor = ctk.BooleanVar(value=SETTINGS.get("editor_open"))
        ctk.CTkSwitch(c1, text="Всегда активировать редактор",
                      text_color=th["text"], variable=self.var_editor,
                      command=lambda: SETTINGS.set("editor_open", self.var_editor.get())
                      ).pack(anchor="w", pady=4)
        self.var_copy = ctk.BooleanVar(value=SETTINGS.get("copy_to_clipboard"))
        ctk.CTkSwitch(c1, text="Копировать в буфер обмена",
                      text_color=th["text"], variable=self.var_copy,
                      command=lambda: SETTINGS.set("copy_to_clipboard", self.var_copy.get())
                      ).pack(anchor="w", pady=4)
        self.var_save = ctk.BooleanVar(value=SETTINGS.get("save_to_disk"))
        ctk.CTkSwitch(c1, text="Также сохранять на компьютер",
                      text_color=th["text"], variable=self.var_save,
                      command=lambda: SETTINGS.set("save_to_disk", self.var_save.get())
                      ).pack(anchor="w", pady=4)
        fr = ctk.CTkFrame(c1, fg_color="transparent")
        fr.pack(fill="x", pady=(4, 0))
        self.folder_lbl = ctk.CTkLabel(fr, text=(SETTINGS.get("save_folder") or "Папка сохранения: по умолчанию"),
                                       font=("Segoe UI", 12), text_color=th["muted"], anchor="w")
        self.folder_lbl.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(fr, text="…", width=36, height=30, corner_radius=8,
                      fg_color=th["card2"], hover_color=th["border"], text_color=th["text"],
                      command=self.choose_folder).pack(side="right")

        c2 = self.card(parent, "Формат")
        row = ctk.CTkFrame(c2, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text="Сохранять в формате:", font=("Segoe UI", 13),
                     text_color=th["text"]).pack(side="left")
        self.fmt_menu = ctk.CTkOptionMenu(row, values=["PNG", "JPEG"], width=120,
                                          fg_color=th["card2"], button_color=th["border"],
                                          button_hover_color=th["accent"],
                                          text_color=th["text"],
                                          command=lambda v: SETTINGS.set("format", v))
        self.fmt_menu.set(SETTINGS.get("format"))
        self.fmt_menu.pack(side="right")
        row2 = ctk.CTkFrame(c2, fg_color="transparent")
        row2.pack(fill="x", pady=4)
        ctk.CTkLabel(row2, text="Качество JPEG:", font=("Segoe UI", 13),
                     text_color=th["text"]).pack(side="left")
        self.q_menu = ctk.CTkOptionMenu(row2, values=["60", "70", "80", "90", "100"],
                                        width=120, fg_color=th["card2"],
                                        button_color=th["border"],
                                        button_hover_color=th["accent"],
                                        text_color=th["text"],
                                        command=lambda v: SETTINGS.set("jpeg_quality", int(v)))
        self.q_menu.set(str(SETTINGS.get("jpeg_quality")))
        self.q_menu.pack(side="right")

    def choose_folder(self):
        d = filedialog.askdirectory(parent=self.win, title="Папка сохранения")
        if d:
            SETTINGS.set("save_folder", d)
            self.folder_lbl.configure(text=d)

    # ---- Видео ----
    def _tab_video(self, parent):
        th = theme()
        c1 = self.card(parent, "Параметры записи")
        row = ctk.CTkFrame(c1, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text="Частота кадров:", font=("Segoe UI", 13),
                     text_color=th["text"]).pack(side="left")
        self.fps_menu = ctk.CTkOptionMenu(row, values=["15", "24", "30", "60"], width=120,
                                          fg_color=th["card2"], button_color=th["border"],
                                          button_hover_color=th["accent"],
                                          text_color=th["text"],
                                          command=lambda v: SETTINGS.set("fps", int(v)))
        self.fps_menu.set(str(SETTINGS.get("fps")))
        self.fps_menu.pack(side="right")
        row2 = ctk.CTkFrame(c1, fg_color="transparent")
        row2.pack(fill="x", pady=4)
        ctk.CTkLabel(row2, text="Качество записи:", font=("Segoe UI", 13),
                     text_color=th["text"]).pack(side="left")
        self.q_menu2 = ctk.CTkOptionMenu(row2, values=["Оригинал", "1080p", "720p", "480p"],
                                         width=140, fg_color=th["card2"],
                                         button_color=th["border"],
                                         button_hover_color=th["accent"],
                                         text_color=th["text"],
                                         command=lambda v: SETTINGS.set("record_quality", v))
        self.q_menu2.set(SETTINGS.get("record_quality"))
        self.q_menu2.pack(side="right")
        self.var_cursor = ctk.BooleanVar(value=SETTINGS.get("record_cursor"))
        ctk.CTkSwitch(c1, text="Показывать курсор мыши в записи",
                      text_color=th["text"], variable=self.var_cursor,
                      command=lambda: SETTINGS.set("record_cursor", self.var_cursor.get())
                      ).pack(anchor="w", pady=(8, 4))
        self.var_autostart_rec = ctk.BooleanVar(value=SETTINGS.get("record_autostart"))
        ctk.CTkSwitch(c1, text="Начинать запись сразу после выделения области",
                      text_color=th["text"], variable=self.var_autostart_rec,
                      command=lambda: SETTINGS.set("record_autostart", self.var_autostart_rec.get())
                      ).pack(anchor="w", pady=4)

# ------------------------------------------------------------------
# Приложение
# ------------------------------------------------------------------

class App:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.withdraw()
        self.root.after(100, lambda: None)
        self.vscreen = virtual_screen()
        self.queue = queue.Queue()
        self.hotkeys = []
        self.recorder = None
        self.indicator = None
        self.panel = None
        self.settings_win = None
        self._build_tray()
        self._register_hotkeys()
        self.show_panel()
        self.root.after(80, self._pump)
        self.root.mainloop()

    # --- очередь действий из потоков ---
    def enqueue(self, item):
        self.queue.put(item)

    def _pump(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if isinstance(item, tuple):
                    self.handle(item)
                else:
                    self.handle((item,))
        except queue.Empty:
            pass
        self.root.after(80, self._pump)

    def handle(self, item):
        action = item[0]
        if action == "show_panel":
            self.show_panel()
        elif action == "toggle_panel":
            if self.panel and self.panel.winfo_viewable():
                self.panel.withdraw()
            else:
                self.show_panel()
        elif action == "region_shot":
            self.do_region_shot()
        elif action == "screen_shot":
            self.do_screen_shot()
        elif action == "record_region":
            self.do_record_region()
        elif action == "record_screen":
            self.do_record_screen()
        elif action == "stop_record":
            self.stop_record()
        elif action == "record_done":
            self.record_done()
        elif action == "open_settings":
            self.open_settings()
        elif action == "quit":
            self.quit()
        elif action == "set_hotkey":
            _, key, combo = item
            self.apply_hotkey(key, combo)
        elif action == "start_recording":
            self.start_recording(item[1])

    # --- панель ---
    def show_panel(self):
        if self.panel and self.panel.winfo_exists():
            self.panel.deiconify()
        else:
            self.panel = Panel(self)
        self.panel.attributes("-topmost", True)

    def toggle_theme(self, force=None):
        cur = SETTINGS.get("theme")
        new = force or ("light" if cur == "dark" else "dark")
        SETTINGS.set("theme", new)
        ctk.set_appearance_mode("dark" if new == "dark" else "light")
        if self.panel and self.panel.winfo_exists():
            self.panel.destroy()
        self.panel = None
        self.show_panel()
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.destroy()
            self.settings_win = None
            self.open_settings()

    # --- горячие клавиши ---
    def _register_hotkeys(self):
        for hk in self.hotkeys:
            try:
                keyboard.remove_hotkey(hk)
            except Exception:
                pass
        self.hotkeys = []
        mapping = {
            "region_shot": "region_shot",
            "screen_shot": "screen_shot",
            "record_region": "record_region",
            "record_screen": "record_screen",
            "toggle_panel": "toggle_panel",
            "stop_record": "stop_record",
        }
        for cfg_key, action in mapping.items():
            combo = SETTINGS.get("hotkeys").get(cfg_key)
            if combo:
                try:
                    self.hotkeys.append(keyboard.add_hotkey(
                        combo, lambda a=action: self.enqueue(a), suppress=False))
                except Exception as e:
                    log_error("hotkey %s: %r" % (combo, e))

    def apply_hotkey(self, key, combo):
        if combo:
            SETTINGS.get("hotkeys")[key] = combo
        else:
            SETTINGS.get("hotkeys").pop(key, None)
        SETTINGS.save()
        self._register_hotkeys()
        if self.settings_win and self.settings_win.winfo_exists():
            w = self.settings_win
            if getattr(w, "hk_buttons", None) and key in w.hk_buttons:
                w.hk_buttons[key].configure(
                    text=SettingsWindow.hk_display(combo or "—"),
                    fg_color=theme()["card2"])
                w.hk_hint.configure(text="")

    # --- трей ---
    def _build_tray(self):
        img = Image.new("RGB", (64, 64), THEMES["dark"]["accent"])
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([2, 2, 61, 61], radius=14, fill=THEMES["dark"]["accent"])
        try:
            f = ImageFont_truetype(36)
            d.text((32, 30), "S", font=f, fill="white", anchor="mm")
        except Exception:
            pass
        menu = pystray.Menu(
            pystray.MenuItem("Показать/скрыть панель", lambda: self.enqueue("toggle_panel"), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Скриншот области", lambda: self.enqueue("region_shot")),
            pystray.MenuItem("Скриншот экрана", lambda: self.enqueue("screen_shot")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Запись области", lambda: self.enqueue("record_region")),
            pystray.MenuItem("Запись экрана", lambda: self.enqueue("record_screen")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Настройки", lambda: self.enqueue("open_settings")),
            pystray.MenuItem("Выход", lambda: self.enqueue("quit")),
        )
        self.tray = pystray.Icon("screencraft", img, "ScreenCraft", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    # --- действия ---
    def do_region_shot(self):
        RegionSelector(self, grab_screen(), mode="shot")

    def do_screen_shot(self):
        frame = grab_screen()
        self.process_shot(frame)

    def on_selector_done(self, region, frame, mode):
        if region is None:
            return
        x0, y0, x1, y1 = region
        if mode == "record":
            vx, vy = self.vscreen[:2]
            reg = {"left": vx + x0, "top": vy + y0, "width": x1 - x0, "height": y1 - y0}
            self.start_recording(reg)
        else:
            self.process_shot(frame.crop((x0, y0, x1, y1)))

    def process_shot(self, img):
        beep()
        if SETTINGS.get("editor_open"):
            Editor(self, img)
        else:
            if SETTINGS.get("copy_to_clipboard"):
                copy_to_clipboard(img)
            if SETTINGS.get("save_to_disk"):
                fmt = SETTINGS.get("format")
                path = os.path.join(pictures_dir(),
                                    "screenshot_%s.%s" % (datetime.now().strftime("%Y%m%d_%H%M%S"),
                                                          fmt.lower()))
                try:
                    if fmt == "JPEG":
                        img.convert("RGB").save(path, quality=SETTINGS.get("jpeg_quality"))
                    else:
                        img.save(path)
                except Exception as e:
                    log_error("save: %r" % e)

    def do_record_region(self):
        if self.recorder and self.recorder.is_alive():
            self.stop_record()
            return
        RegionSelector(self, grab_screen(), mode="record")

    def do_record_screen(self):
        if self.recorder and self.recorder.is_alive():
            self.stop_record()
            return
        vx, vy, vw, vh = self.vscreen
        self.start_recording({"left": vx, "top": vy, "width": vw, "height": vh})

    def start_recording(self, reg):
        if self.recorder and self.recorder.is_alive():
            return
        self.recorder = Recorder(reg, self)
        self.recorder.start()
        self.indicator = RecIndicator(self, self.recorder)

    def stop_record(self):
        if self.recorder:
            self.recorder.stop()

    def record_done(self):
        path = self.recorder.path if self.recorder else None
        self.recorder = None
        if self.indicator:
            try:
                self.indicator.win.destroy()
            except Exception:
                pass
            self.indicator = None
        beep()
        if path and os.path.isfile(path):
            try:
                os.startfile(path)
            except Exception:
                pass

    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        self.settings_win = SettingsWindow(self)

    def quit(self):
        try:
            if self.tray:
                self.tray.stop()
        except Exception:
            pass
        self.root.destroy()

# ------------------------------------------------------------------
# Запуск
# ------------------------------------------------------------------

SETTINGS = Settings()

def main():
    if not acquire_mutex():
        ctypes.windll.user32.MessageBoxW(
            0, "ScreenCraft уже запущен — смотрите в трее (возле часов).",
            "ScreenCraft", 0x40)
        return
    try:
        ctk.set_appearance_mode("dark" if SETTINGS.get("theme") == "dark" else "light")
        ctk.set_default_color_theme("blue")
        App()
    except Exception as e:
        import traceback
        log_error(traceback.format_exc())
        raise

if __name__ == "__main__":
    main()
