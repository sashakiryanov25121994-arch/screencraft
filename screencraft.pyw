# -*- coding: utf-8 -*-
# ScreenCraft 5.0 - скриншоты и запись экрана
# Современный интерфейс, тёмная/светлая тема, фоновый режим, настраиваемые горячие клавиши.

import ctypes
import io
import math
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime

def _fatal(msg):
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, "ScreenCraft", 0x10)
    except Exception:
        pass
    raise SystemExit(msg)

try:
    import tkinter as tk
    from tkinter import filedialog, colorchooser
except Exception:
    raise SystemExit("Tkinter недоступен.")

try:
    import mss
except Exception:
    mss = None
try:
    import numpy as np
except Exception:
    np = None
try:
    import cv2
except Exception:
    cv2 = None
try:
    from PIL import Image, ImageDraw, ImageTk, ImageFont
except Exception:
    raise SystemExit("Библиотека Pillow не установлена.")
try:
    import customtkinter as ctk
except Exception:
    raise SystemExit("Библиотека customtkinter не установлена.")
try:
    import keyboard
except Exception:
    keyboard = None
try:
    import pystray
except Exception:
    pystray = None
try:
    import win32clipboard
except Exception:
    win32clipboard = None
try:
    import winsound
except Exception:
    winsound = None

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ScreenCraft")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "screencraft_error.log")

def log(msg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

DEFAULT_CONFIG = {
    "theme": "dark",
    "hotkeys": {"area": "f10", "fullscreen": "f11", "record": "f9", "stop": "f12", "panel": "f8"},
    "autostart": False,
    "sound": True,
    "open_editor": True,
    "copy_clipboard": True,
    "save_to_disk": False,
    "save_dir": "",
    "format": "PNG",
    "jpeg_quality": 90,
    "fps": 30,
    "quality": "Оригинал",
    "autostart_record": False,
}

_config = None

def get_config():
    global _config
    if _config is None:
        cfg = dict(DEFAULT_CONFIG)
        try:
            if os.path.exists(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for k, v in data.items():
                    if k in cfg:
                        cfg[k] = v
        except Exception as e:
            log("config load: " + repr(e))
        _config = cfg
    return _config

def save_config():
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(get_config(), f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("config save: " + repr(e))

THEMES = {
    "dark": {
        "bg": "#0d0f15", "panel": "#161a24", "card": "#1e2331", "card2": "#28304a",
        "border": "#2c3350", "accent": "#4f8cff", "accent2": "#6ea3ff",
        "text": "#eef1f8", "muted": "#98a0b8", "danger": "#ef4444",
        "entry": "#12151f", "overlay_dim": "#000000", "sel": "#4f8cff",
    },
    "light": {
        "bg": "#eef1f7", "panel": "#ffffff", "card": "#f4f6fb", "card2": "#e4e9f3",
        "border": "#dde2ee", "accent": "#2f6fed", "accent2": "#5489f5",
        "text": "#1a2030", "muted": "#697089", "danger": "#e04444",
        "entry": "#f7f8fc", "overlay_dim": "#000000", "sel": "#2f6fed",
    },
}

def theme():
    t = get_config().get("theme", "dark")
    return THEMES.get(t, THEMES["dark"])

def is_dark():
    return get_config().get("theme", "dark") == "dark"

def F(size, bold=False):
    try:
        return ctk.CTkFont(family="Segoe UI", size=size, weight=("bold" if bold else "normal"))
    except Exception:
        return ("Segoe UI", size, "bold" if bold else "normal")

def get_virtual_bounds():
    try:
        SM_X, SM_Y, SM_W, SM_H = 76, 77, 0, 1
        u = ctypes.windll.user32
        return int(u.GetSystemMetrics(SM_X)), int(u.GetSystemMetrics(SM_Y)), int(u.GetSystemMetrics(SM_W)), int(u.GetSystemMetrics(SM_H))
    except Exception:
        return 0, 0, 1920, 1080

def grab_frame():
    l, t, w, h = get_virtual_bounds()
    if mss is None or np is None:
        return None
    with mss.mss() as sct:
        shot = sct.grab({"left": l, "top": t, "width": w, "height": h})
    arr = np.asarray(shot)
    rgb = np.ascontiguousarray(arr[:, :, [2, 1, 0]])
    return Image.fromarray(rgb)

def copy_image_to_clipboard(img):
    if win32clipboard is None:
        return False
    try:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "BMP")
        data = buf.getvalue()[14:]
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
        win32clipboard.CloseClipboard()
        return True
    except Exception as e:
        log("clipboard: " + repr(e))
        try:
            win32clipboard.CloseClipboard()
        except Exception:
            pass
        return False

def set_autostart(enabled):
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        exe = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(sys.argv[0])
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
        if enabled:
            winreg.SetValueEx(key, "ScreenCraft", 0, winreg.REG_SZ, '"' + exe + '"')
        else:
            try:
                winreg.DeleteValue(key, "ScreenCraft")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
        return True
    except Exception as e:
        log("autostart: " + repr(e))
        return False

def beep():
    if get_config().get("sound", True) and winsound is not None:
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass

def another_instance():
    try:
        ctypes.windll.kernel32.CreateMutexW(None, False, "ScreenCraft_SingleInstance_v1")
        return ctypes.windll.kernel32.GetLastError() == 183
    except Exception:
        return False

def make_tray_icon_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([4, 6, 60, 58], radius=14, fill=(79, 140, 255, 255))
    d.rounded_rectangle([16, 20, 48, 46], radius=8, fill=(255, 255, 255, 255))
    d.ellipse([28, 29, 36, 37], fill=(79, 140, 255, 255))
    return img

# ---------------- Recorder ----------------
class Recorder:
    def __init__(self, region, fps, quality, on_stopped=None):
        self.left, self.top, self.w, self.h = region
        self.fps = int(fps)
        self.quality = quality
        self.stop_event = threading.Event()
        self.thread = None
        self.on_stopped = on_stopped
        self.path = None
        self.error = None
        self.frame_count = 0

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def _run(self):
        try:
            scale = 1.0
            if self.quality == "1080p" and self.h > 1080:
                scale = 1080.0 / self.h
            elif self.quality == "720p" and self.h > 720:
                scale = 720.0 / self.h
            elif self.quality == "480p" and self.h > 480:
                scale = 480.0 / self.h
            out_w = max(int(self.w * scale) // 2 * 2, 2)
            out_h = max(int(self.h * scale) // 2 * 2, 2)
            save_dir = get_config().get("save_dir") or os.path.join(os.path.expanduser("~"), "Videos")
            try:
                os.makedirs(save_dir, exist_ok=True)
            except Exception:
                save_dir = os.path.expanduser("~")
            self.path = os.path.join(save_dir, "ScreenCraft_%s.mp4" % datetime.now().strftime("%Y%m%d_%H%M%S"))
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(self.path, fourcc, self.fps, (out_w, out_h))
            if not writer.isOpened():
                self.path = self.path[:-4] + ".avi"
                fourcc = cv2.VideoWriter_fourcc(*"XVID")
                writer = cv2.VideoWriter(self.path, fourcc, self.fps, (out_w, out_h))
            interval = 1.0 / max(self.fps, 1)
            with mss.mss() as sct:
                mon = {"left": self.left, "top": self.top, "width": self.w, "height": self.h}
                while not self.stop_event.is_set():
                    t0 = time.time()
                    try:
                        shot = sct.grab(mon)
                        frame = np.ascontiguousarray(np.asarray(shot)[:, :, :3])  # BGR
                        if out_w != self.w or out_h != self.h:
                            frame = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA)
                        writer.write(frame)
                        self.frame_count += 1
                    except Exception as e:
                        self.error = repr(e)
                        log("recorder: " + self.error)
                        break
                    dt = time.time() - t0
                    if dt < interval:
                        time.sleep(interval - dt)
            writer.release()
            if self.on_stopped is not None:
                self.on_stopped(self)
        except Exception as e:
            self.error = repr(e)
            log("recorder fatal: " + self.error)
            if self.on_stopped is not None:
                self.on_stopped(self)

# ---------------- Region selector (замороженный кадр, без чёрного экрана) ----------------
class RegionSelector:
    def __init__(self, app, img, mode="shot"):
        self.app = app
        self.mode = mode
        self.img = img
        self.left, self.top, self.w, self.h = get_virtual_bounds()
        self.app.set_busy(False)
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry("%dx%d+%d+%d" % (self.w, self.h, self.left, self.top))
        self.win.configure(bg="#000000")
        self.canvas = tk.Canvas(self.win, bg="#000000", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.tk_img = ImageTk.PhotoImage(img)
        self.canvas.create_image(0, 0, image=self.tk_img, anchor="nw")
        self.start = None
        self.rect = None
        self.dim = []
        self.label = None
        self.label_bg = None
        self.cross = []
        self.hint_text = ("Выделите область записи. Esc - отмена, Enter - весь экран." if mode == "record"
                          else "Выделите область скриншота. Esc - отмена, Enter - весь экран.")
        self.hint = None
        self.hint_bg = None
        self._draw_hint()
        self.create_dim()
        self.win.bind("<Escape>", lambda e: self.cancel())
        self.win.bind("<Return>", lambda e: self.finish_fullscreen())
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.win.focus_force()
        self.win.grab_set()

    def _draw_hint(self):
        if self.hint is not None:
            self.canvas.delete(self.hint)
            self.canvas.delete(self.hint_bg)
        x = self.w / 2
        y = self.h / 2 - 40
        pad = 12
        self.hint = self.canvas.create_text(x, y, text=self.hint_text, fill="#ffffff", font=("Segoe UI", 13))
        b = self.canvas.bbox(self.hint)
        self.hint_bg = self.canvas.create_rectangle(b[0] - pad, b[1] - 6, b[2] + pad, b[3] + 6,
                                                    fill="#111111", outline="#444444")

    def create_dim(self):
        for r in self.dim:
            self.canvas.delete(r)
        self.dim = [self.canvas.create_rectangle(0, 0, self.w, self.h, fill="#000000",
                                                 stipple="gray50", outline="", width=0)]

    def punch_hole(self, x1, y1, x2, y2):
        for r in self.dim:
            self.canvas.delete(r)
        self.dim = []
        st = {"fill": "#000000", "stipple": "gray50", "outline": "", "width": 0}
        self.dim.append(self.canvas.create_rectangle(0, 0, self.w, min(y1, y2), **st))
        self.dim.append(self.canvas.create_rectangle(0, max(y1, y2), self.w, self.h, **st))
        self.dim.append(self.canvas.create_rectangle(0, min(y1, y2), min(x1, x2), max(y1, y2), **st))
        self.dim.append(self.canvas.create_rectangle(max(x1, x2), min(y1, y2), self.w, max(y1, y2), **st))
        if self.rect is not None:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2),
                                                 outline="#4f8cff", width=2)
        self.canvas.tag_raise(self.rect)

    def update_label(self, x1, y1, x2, y2):
        if self.label is not None:
            self.canvas.delete(self.label)
            self.canvas.delete(self.label_bg)
        txt = "%d x %d" % (abs(x2 - x1), abs(y2 - y1))
        lx = max(x1, x2)
        ly = min(y1, y2) - 14
        self.label = self.canvas.create_text(lx, ly, text=txt, fill="#ffffff", font=("Segoe UI", 12, "bold"), anchor="se")
        b = self.canvas.bbox(self.label)
        self.label_bg = self.canvas.create_rectangle(b[0] - 6, b[1] - 3, b[2] + 6, b[3] + 3,
                                                     fill="#222222", outline="#4f8cff")

    def update_cross(self, x, y):
        for c in self.cross:
            self.canvas.delete(c)
        self.cross = [self.canvas.create_line(0, y, self.w, y, fill="#4f8cff", width=1),
                      self.canvas.create_line(x, 0, x, self.h, fill="#4f8cff", width=1)]

    def on_press(self, e):
        self.start = (e.x, e.y)
        if self.hint is not None:
            self.canvas.delete(self.hint)
            self.canvas.delete(self.hint_bg)
            self.hint = None

    def on_motion(self, e):
        if self.start is None:
            self.update_cross(e.x, e.y)
            return
        self.update_cross(e.x, e.y)
        self.punch_hole(self.start[0], self.start[1], e.x, e.y)
        self.update_label(self.start[0], self.start[1], e.x, e.y)

    def on_release(self, e):
        if self.start is None:
            return
        x1, y1 = self.start
        x2, y2 = e.x, e.y
        self.start = None
        if abs(x2 - x1) < 6 or abs(y2 - y1) < 6:
            self.cancel()
            return
        self.win.grab_release()
        self.win.destroy()
        region = (self.left + min(x1, x2), self.top + min(y1, y2), abs(x2 - x1), abs(y2 - y1))
        if self.mode == "record":
            self.app.start_recording(region)
        else:
            crop = self.img.crop((self.left + min(x1, x2), self.top + min(y1, y2),
                                  self.left + max(x1, x2), self.top + max(y1, y2)))
            self.app.open_editor(crop)

    def finish_fullscreen(self):
        self.win.grab_release()
        self.win.destroy()
        if self.mode == "record":
            self.app.start_recording((self.left, self.top, self.w, self.h))
        else:
            self.app.open_editor(self.img)

    def cancel(self):
        self.win.grab_release()
        self.win.destroy()
        self.app.set_busy(True)

# ---------------- Editor (современный) ----------------
EDITOR_TOOLS = [("brush", "Кисть", "\u270e"), ("line", "Линия", "\u2015"), ("rect", "Прямоуг.", "\u25a1"),
                ("ellipse", "Овал", "\u25ef"), ("arrow", "Стрелка", "\u2192"), ("text", "Текст", "T"),
                ("crop", "Обрезка", "\u2934")]

PALETTE = ["#ef4444", "#f97316", "#facc15", "#22c55e", "#06b6d4", "#3b82f6",
           "#8b5cf6", "#ec4899", "#ffffff", "#111111", "#6b7280", "#f59e0b"]

class Editor:
    def __init__(self, app, img):
        self.app = app
        self.cfg = get_config()
        self.T = theme()
        self.base = img.convert("RGB")
        self.img = self.base.copy()
        self.undo_stack = []
        self.tool = "brush"
        self.color = PALETTE[5]
        self.width = 4
        self.preview = None
        self.start = None
        self.crop_rect = None
        self.crop_preview = None
        self.fit_scale = 1.0

        self.win = ctk.CTkToplevel(app.root)
        self.win.title("ScreenCraft - Редактор")
        self.win.geometry("1020x700")
        self.win.configure(fg_color=self.T["panel"])
        self.win.attributes("-topmost", True)
        try:
            self.win.state("zoomed")
        except Exception:
            self.win.state("normal")

        self._build_toolbar()
        self._build_canvas()
        self._build_statusbar()
        self._render_pending = False
        self._render()
        self.win.after(200, self._render)
        self.win.after(200, self.win.focus_force)

    def _btn(self, parent, text, cmd, kind="tool", active=False):
        T = self.T
        fg = T["accent"] if active else T["card"]
        hover = T["accent2"] if active else T["card2"]
        tc = "#ffffff" if active else T["text"]
        return ctk.CTkButton(parent, text=text, command=cmd, height=34, corner_radius=10,
                             fg_color=fg, hover_color=hover, text_color=tc,
                             font=F(13, kind == "tool"), border_width=1,
                             border_color=T["border"])

    def _build_toolbar(self):
        T = self.T
        bar = ctk.CTkFrame(self.win, fg_color=T["panel"], corner_radius=0)
        bar.pack(fill="x", padx=14, pady=(12, 4))

        self.tool_buttons = {}
        tools_frame = ctk.CTkFrame(bar, fg_color="transparent")
        tools_frame.pack(side="left", padx=4)
        for key, name, icon in EDITOR_TOOLS:
            b = self._btn(tools_frame, icon + "  " + name, lambda k=key: self.set_tool(k), "tool", key == self.tool)
            b.pack(side="left", padx=3)
            self.tool_buttons[key] = b

        sep1 = ctk.CTkFrame(bar, width=2, fg_color=T["border"])
        sep1.pack(side="left", fill="y", padx=10, pady=6)

        colors_frame = ctk.CTkFrame(bar, fg_color="transparent")
        colors_frame.pack(side="left", padx=4)
        self.color_dots = []
        for c in PALETTE:
            d = ctk.CTkButton(colors_frame, text="", width=26, height=26, corner_radius=13,
                              fg_color=c, hover_color=c, border_width=2,
                              border_color=(T["text"] if c == self.color else T["border"]),
                              command=lambda col=c: self.set_color(col))
            d.pack(side="left", padx=2)
            self.color_dots.append((c, d))
        custom = ctk.CTkButton(colors_frame, text="+", width=26, height=26, corner_radius=13,
                               fg_color=T["card"], hover_color=T["card2"], text_color=T["text"],
                               font=F(14, True), command=self.pick_color)
        custom.pack(side="left", padx=2)

        sep2 = ctk.CTkFrame(bar, width=2, fg_color=T["border"])
        sep2.pack(side="left", fill="y", padx=10, pady=6)

        self.width_label = ctk.CTkLabel(bar, text="Толщина: %d" % self.width, font=F(12),
                                        text_color=T["muted"])
        self.width_label.pack(side="left", padx=(4, 6))
        self.thickness = ctk.CTkSlider(bar, from_=1, to=24, width=120, command=self.set_width,
                                       button_color=T["accent"], progress_color=T["accent"],
                                       fg_color=T["card"])
        self.thickness.set(self.width)
        self.thickness.pack(side="left", padx=6)

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=4)
        self.undo_btn = self._btn(right, "↶ Отменить", self.undo)
        self.undo_btn.pack(side="left", padx=3)
        self.crop_apply = self._btn(right, "✓ Обрезать", self.apply_crop)
        self.crop_apply.pack(side="left", padx=3)
        self.crop_apply.configure(fg_color="#22c55e", hover_color="#16a34a", text_color="#ffffff")

    def _build_canvas(self):
        T = self.T
        wrap = ctk.CTkFrame(self.win, fg_color=T["bg"], corner_radius=0)
        wrap.pack(fill="both", expand=True, padx=14, pady=6)
        self.canvas = tk.Canvas(wrap, bg="#20232b" if is_dark() else "#c9cdd8",
                                highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

    def _build_statusbar(self):
        T = self.T
        bar = ctk.CTkFrame(self.win, fg_color=T["panel"], corner_radius=0, height=64)
        bar.pack(fill="x", side="bottom", padx=14, pady=(4, 12))
        self.status = ctk.CTkLabel(bar, text="%d x %d" % self.img.size, font=F(12),
                                   text_color=T["muted"])
        self.status.pack(side="left", padx=6)
        b1 = ctk.CTkButton(bar, text="Копировать", height=40, width=170, corner_radius=12,
                           font=F(13, True), fg_color=T["accent"], hover_color=T["accent2"],
                           command=self.do_copy)
        b1.pack(side="right", padx=4)
        b2 = ctk.CTkButton(bar, text="Сохранить", height=40, width=170, corner_radius=12,
                           font=F(13, True), fg_color=T["card"], hover_color=T["card2"],
                           text_color=T["text"], border_width=1, border_color=T["border"],
                           command=self.do_save)
        b2.pack(side="right", padx=4)
        b3 = ctk.CTkButton(bar, text="Закрыть", height=40, width=110, corner_radius=12,
                           font=F(13), fg_color=T["card"], hover_color=T["card2"],
                           text_color=T["text"], border_width=1, border_color=T["border"],
                           command=self.win.destroy)
        b3.pack(side="right", padx=4)

    def set_tool(self, key):
        self.tool = key
        for k, b in self.tool_buttons.items():
            active = (k == key)
            b.configure(fg_color=(self.T["accent"] if active else self.T["card"]),
                        hover_color=(self.T["accent2"] if active else self.T["card2"]),
                        text_color=("#ffffff" if active else self.T["text"]))
        if key != "crop":
            self.clear_crop()

    def set_color(self, col):
        self.color = col
        for c, d in self.color_dots:
            d.configure(border_color=(self.T["text"] if c == col else self.T["border"]))

    def pick_color(self):
        res = colorchooser.askcolor(parent=self.win)
        if res and res[1]:
            self.set_color(res[1])

    def set_width(self, v):
        self.width = int(float(v))
        self.width_label.configure(text="Толщина: %d" % self.width)

    def clear_crop(self):
        if self.crop_rect is not None:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None

    def _render(self):
        w, h = self.img.size
        cw = max(self.canvas.winfo_width(), 100)
        ch = max(self.canvas.winfo_height(), 100)
        pad = 24
        scale = min((cw - pad) / w, (ch - pad) / h, 1.0)
        self.fit_scale = scale
        disp_w, disp_h = max(int(w * scale), 1), max(int(h * scale), 1)
        disp = self.img.resize((disp_w, disp_h), Image.BILINEAR)
        self.photo = ImageTk.PhotoImage(disp)
        ox, oy = max((cw - disp_w) // 2, 8), max((ch - disp_h) // 2, 8)
        self.origin = (ox, oy)
        self.canvas.delete("all")
        self.canvas.create_rectangle(ox - 1, oy - 1, ox + disp_w + 1, oy + disp_h + 1,
                                     outline=self.T["border"])
        self.canvas.create_image(ox, oy, image=self.photo, anchor="nw")
        self.status.configure(text="%d x %d" % self.img.size)
        if self.crop_rect is not None:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None

    def to_img(self, x, y):
        ox, oy = self.origin
        return int((x - ox) / self.fit_scale), int((y - oy) / self.fit_scale)

    def push_undo(self):
        self.undo_stack.append(self.img.copy())
        if len(self.undo_stack) > 40:
            self.undo_stack.pop(0)

    def _do_render(self):
        if self._render_pending:
            self._render_pending = False
            self._render()

    def undo(self):
        if self.undo_stack:
            self.img = self.undo_stack.pop()
            self.clear_crop()
            self._render()

    def on_press(self, e):
        self.start = self.to_img(e.x, e.y)
        if self.tool == "brush":
            self.push_undo()

    def on_motion(self, e):
        if self.start is None:
            return
        cur = self.to_img(e.x, e.y)
        if self.tool == "brush":
            d = ImageDraw.Draw(self.img)
            d.line([self.start, cur], fill=self.color, width=max(self.width, 1))
            self.start = cur
            if not self._render_pending:
                self._render_pending = True
                self.win.after(40, self._do_render)
        elif self.tool == "crop":
            self._crop_preview(self.start, cur)

    def on_release(self, e):
        if self.start is None:
            return
        end = self.to_img(e.x, e.y)
        start, self.start = self.start, None
        if self.tool == "brush":
            return
        if self.tool == "crop":
            self.crop_preview = (start, end)
            self._crop_preview(start, end)
            return
        self.push_undo()
        d = ImageDraw.Draw(self.img)
        x1, y1 = start
        x2, y2 = end
        w = max(self.width, 1)
        if self.tool == "line":
            d.line([start, end], fill=self.color, width=w)
        elif self.tool == "rect":
            d.rectangle([x1, y1, x2, y2], outline=self.color, width=w)
        elif self.tool == "ellipse":
            d.ellipse([x1, y1, x2, y2], outline=self.color, width=w)
        elif self.tool == "arrow":
            d.line([start, end], fill=self.color, width=w)
            ang = math.atan2(y2 - y1, x2 - x1) if (x1, y1) != (x2, y2) else 0
            ln = max(w * 4, 14)
            for da in (math.pi * 0.85, -math.pi * 0.85):
                px = x2 + ln * math.cos(ang + da)
                py = y2 + ln * math.sin(ang + da)
                d.line([end, (px, py)], fill=self.color, width=w)
        elif self.tool == "text":
            text = ctk.CTkInputDialog(title="Текст", text="Введите текст:").get_input()
            if text:
                size = max(self.width * 4 + 14, 16)
                try:
                    font = ImageFont.truetype("segoeui.ttf", size)
                except Exception:
                    font = ImageFont.load_default()
                d.text((x1, y1), text, fill=self.color, font=font)
            else:
                self.undo_stack.pop()
        self._render()

    def _crop_preview(self, p1, p2):
        if self.crop_rect is not None:
            self.canvas.delete(self.crop_rect)
        ox, oy = self.origin
        s = self.fit_scale
        x1 = ox + p1[0] * s
        y1 = oy + p1[1] * s
        x2 = ox + p2[0] * s
        y2 = oy + p2[1] * s
        self.crop_rect = self.canvas.create_rectangle(x1, y1, x2, y2,
                                                      outline="#22c55e", width=2)

    def apply_crop(self):
        if not self.crop_preview:
            return
        (x1, y1), (x2, y2) = self.crop_preview
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        if x2 - x1 < 4 or y2 - y1 < 4:
            return
        self.push_undo()
        self.img = self.img.crop((x1, y1, x2, y2))
        self.crop_preview = None
        self.clear_crop()
        self._render()

    def do_copy(self):
        if copy_image_to_clipboard(self.img):
            self._flash("Скопировано в буфер обмена")
            beep()
        else:
            self._flash("Не удалось скопировать")

    def do_save(self):
        fmt = self.cfg.get("format", "PNG")
        if fmt == "JPEG":
            defaultext = ".jpg"
            filetypes = [("JPEG", "*.jpg"), ("PNG", "*.png")]
        else:
            defaultext = ".png"
            filetypes = [("PNG", "*.png"), ("JPEG", "*.jpg")]
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=defaultext,
                                            filetypes=filetypes,
                                            initialfile="ScreenCraft_%s%s" % (datetime.now().strftime("%Y%m%d_%H%M%S"), defaultext))
        if not path:
            return
        try:
            if path.lower().endswith((".jpg", ".jpeg")):
                self.img.save(path, quality=int(self.cfg.get("jpeg_quality", 90)))
            else:
                self.img.save(path)
            self._flash("Сохранено: " + os.path.basename(path))
            beep()
        except Exception as e:
            log("save: " + repr(e))
            self._flash("Ошибка сохранения")

    def _flash(self, msg):
        self.status.configure(text=msg)
        self.win.after(2500, lambda: self.status.configure(text="%d x %d" % self.img.size))

# ---------------- Окно настроек ----------------
HOTKEY_ROWS = [("area", "Скриншот области"), ("fullscreen", "Скриншот всего экрана"),
               ("record", "Запись области (старт/стоп)"), ("stop", "Стоп записи"),
               ("panel", "Показать/скрыть панель")]

class SettingsWindow:
    def __init__(self, app):
        self.app = app
        self.cfg = get_config()
        self.T = theme()
        self.win = ctk.CTkToplevel(app.root)
        self.win.title("ScreenCraft - Настройки")
        self.win.geometry("560x640")
        self.win.minsize(520, 560)
        self.win.configure(fg_color=self.T["bg"])
        self.win.attributes("-topmost", False)
        self.build()
        self.win.after(150, self.win.focus_force)

    def build(self):
        T = self.T
        for w in self.win.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass
        self.tab = ctk.CTkTabview(self.win, fg_color=T["bg"], segmented_button_fg_color=T["card"],
                                  segmented_button_selected_color=T["accent"],
                                  segmented_button_selected_hover_color=T["accent2"],
                                  segmented_button_unselected_color=T["card"],
                                  segmented_button_unselected_hover_color=T["card2"],
                                  text_color=T["text"], corner_radius=12)
        self.tab.pack(fill="both", expand=True, padx=16, pady=16)
        for name in ("Общие", "Скриншоты", "Видео"):
            self.tab.add(name)
        self.build_general(self.tab.tab("Общие"))
        self.build_screenshots(self.tab.tab("Скриншоты"))
        self.build_video(self.tab.tab("Видео"))

    def section(self, parent, title):
        T = self.T
        card = ctk.CTkFrame(parent, fg_color=T["card"], corner_radius=12, border_width=1, border_color=T["border"])
        card.pack(fill="x", padx=6, pady=(8, 4))
        lbl = ctk.CTkLabel(card, text=title, font=F(13, True), text_color=T["text"], anchor="w")
        lbl.pack(fill="x", padx=14, pady=(10, 2))
        return card

    def switch(self, parent, text, key):
        T = self.T
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=3)
        sw = ctk.CTkSwitch(row, text=text, font=F(13), text_color=T["text"],
                           progress_color=T["accent"], button_color="#c9cdd8",
                           fg_color=T["card2"], command=lambda: self.on_switch(sw, key))
        sw.pack(anchor="w")
        if self.cfg.get(key, False):
            sw.select()
        return sw

    def on_switch(self, sw, key):
        val = bool(sw.get())
        self.cfg[key] = val
        if key == "autostart":
            set_autostart(val)
        save_config()
        if key == "sound":
            beep()

    def hkey_btn(self, parent, key, label):
        T = self.T
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(row, text=label, font=F(13), text_color=T["text"], anchor="w").pack(side="left")
        val = self.cfg.get("hotkeys", {}).get(key, "")
        shown = val.upper() if isinstance(val, str) else ""
        btn = ctk.CTkButton(row, text=shown or "не задано", width=170, height=32, corner_radius=8,
                            font=F(12), fg_color=T["card2"], hover_color=T["accent2"],
                            text_color=T["text"], border_width=1, border_color=T["border"],
                            command=lambda: self.capture(key, btn))
        btn.pack(side="right")
        clear = ctk.CTkButton(row, text="\u229b", width=32, height=32, corner_radius=8,
                              fg_color=T["card2"], hover_color=T["danger"],
                              text_color=T["text"], font=F(14, True),
                              command=lambda: self.clear_key(key, btn))
        clear.pack(side="right", padx=(8, 4))
        return btn

    def clear_key(self, key, btn):
        self.cfg["hotkeys"][key] = ""
        save_config()
        btn.configure(text="не задано")
        self.app.apply_hotkeys()

    def capture(self, key, btn):
        if keyboard is None:
            return
        btn.configure(text="нажмите сочетание...")
        def worker():
            try:
                combo = keyboard.read_hotkey(suppress=False)
            except Exception:
                combo = ""
            def apply():
                if combo:
                    self.cfg["hotkeys"][key] = combo
                    save_config()
                    btn.configure(text=combo.upper())
                    self.app.apply_hotkeys()
                else:
                    btn.configure(text=self.cfg.get("hotkeys", {}).get(key, "") or "не задано")
            self.app.root.after(0, apply)
        threading.Thread(target=worker, daemon=True).start()

    def build_general(self, tab):
        c = self.section(tab, "Горячие клавиши быстрого вызова")
        for key, label in HOTKEY_ROWS:
            self.hkey_btn(c, key, label)
        c2 = self.section(tab, "Прочее")
        self.switch(c2, "Запускать при старте Windows", "autostart")
        self.switch(c2, "Звук уведомлений", "sound")
        self.switch(c2, "Скриншот сразу открывает редактор", "open_editor")
        c3 = self.section(tab, "Оформление")
        row = ctk.CTkFrame(c3, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(2, 12))
        ctk.CTkLabel(row, text="Тема:", font=F(13), text_color=T_text_theme()).pack(side="left")
        seg = ctk.CTkSegmentedButton(row, values=["Тёмная", "Светлая"],
                                     font=F(12), selected_color=T["accent"],
                                     selected_hover_color=T["accent2"],
                                     unselected_color=T["card2"],
                                     unselected_hover_color=T["card2"],
                                     fg_color=T["card"], text_color=T["text"],
                                     command=self.on_theme)
        if is_dark():
            seg.set("Тёмная")
        else:
            seg.set("Светлая")
        seg.pack(side="left", padx=10)

    def on_theme(self, value):
        self.cfg["theme"] = "dark" if value == "Тёмная" else "light"
        save_config()
        self.app.apply_theme()

    def build_screenshots(self, tab):
        c = self.section(tab, "После скриншота")
        self.switch(c, "Копировать в буфер обмена", "copy_clipboard")
        self.switch(c, "Также сохранять на компьютер", "save_to_disk")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=2)
        ctk.CTkLabel(row, text="Папка:", font=F(13), text_color=T_text_theme()).pack(side="left")
        self.dir_lbl = ctk.CTkLabel(row, text=self.cfg.get("save_dir") or "Рабочий стол", font=F(12),
                                    text_color=T_text_theme(), anchor="e")
        self.dir_lbl.pack(side="left", padx=8)
        ctk.CTkButton(row, text="...", width=40, height=28, corner_radius=8,
                      fg_color=T["card2"], hover_color=T["accent2"], text_color=T["text"],
                      command=self.pick_dir).pack(side="right")
        c2 = self.section(tab, "Формат")
        r1 = ctk.CTkFrame(c2, fg_color="transparent")
        r1.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r1, text="Сохранять в формате:", font=F(13), text_color=T_text_theme()).pack(side="left")
        fmt = ctk.CTkOptionMenu(r1, values=["PNG", "JPEG"], width=140,
                                font=F(12), fg_color=T["card2"], button_color=T["accent"],
                                button_hover_color=T["accent2"], text_color=T["text"],
                                command=lambda v: self.setopt("format", v))
        fmt.set(self.cfg.get("format", "PNG"))
        fmt.pack(side="right")
        r2 = ctk.CTkFrame(c2, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=(4, 10))
        ctk.CTkLabel(r2, text="Качество JPEG:", font=F(13), text_color=T_text_theme()).pack(side="left")
        q = ctk.CTkOptionMenu(r2, values=["60", "70", "80", "90", "100"], width=140,
                              font=F(12), fg_color=T["card2"], button_color=T["accent"],
                              button_hover_color=T["accent2"], text_color=T["text"],
                              command=lambda v: self.setopt("jpeg_quality", int(v)))
        q.set(str(self.cfg.get("jpeg_quality", 90)))
        q.pack(side="right")

    def build_video(self, tab):
        c = self.section(tab, "Параметры записи")
        r1 = ctk.CTkFrame(c, fg_color="transparent")
        r1.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r1, text="Частота кадров:", font=F(13), text_color=T_text_theme()).pack(side="left")
        fps = ctk.CTkOptionMenu(r1, values=["15", "24", "30", "60"], width=140,
                                font=F(12), fg_color=T["card2"], button_color=T["accent"],
                                button_hover_color=T["accent2"], text_color=T["text"],
                                command=lambda v: self.setopt("fps", int(v)))
        fps.set(str(self.cfg.get("fps", 30)))
        fps.pack(side="right")
        r2 = ctk.CTkFrame(c, fg_color="transparent")
        r2.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r2, text="Качество записи:", font=F(13), text_color=T_text_theme()).pack(side="left")
        ql = ctk.CTkOptionMenu(r2, values=["Оригинал", "1080p", "720p", "480p"], width=140,
                               font=F(12), fg_color=T["card2"], button_color=T["accent"],
                               button_hover_color=T["accent2"], text_color=T["text"],
                               command=lambda v: self.setopt("quality", v))
        ql.set(self.cfg.get("quality", "Оригинал"))
        ql.pack(side="right")
        c3 = self.section(tab, "Файл")
        row = ctk.CTkFrame(c3, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=2)
        ctk.CTkLabel(row, text="Папка видео:", font=F(13), text_color=T_text_theme()).pack(side="left")
        self.dir_lbl = ctk.CTkLabel(row, text=self.cfg.get("save_dir") or "Видео", font=F(12),
                                    text_color=T_text_theme(), anchor="e")
        self.dir_lbl.pack(side="left", padx=8)
        ctk.CTkButton(row, text="...", width=40, height=28, corner_radius=8,
                      fg_color=T["card2"], hover_color=T["accent2"], text_color=T["text"],
                      command=self.pick_dir).pack(side="right")
        c4 = self.section(tab, "Прочее")
        self.switch(c4, "Начинать запись сразу после выделения области", "autostart_record")

    def pick_dir(self):
        d = filedialog.askdirectory(parent=self.win)
        if d:
            self.cfg["save_dir"] = d.replace("/", "\\")
            save_config()
            try:
                self.dir_lbl.configure(text=self.cfg["save_dir"])
            except Exception:
                pass

    def setopt(self, key, value):
        self.cfg[key] = value
        save_config()

def T_text_theme():
    return theme()["text"]

# ---------------- Панель (главное окно) ----------------
from tkinter import messagebox

TILES = [
    ("shot", "\U0001F4F7", "Скриншот области"),
    ("full", "\U0001F5A5", "Скриншот экрана"),
    ("reca", "\U0001F3A5", "Запись области"),
    ("recs", "\u2b24", "Запись экрана"),
    ("set", "\u2699", "Настройки"),
    ("hide", "\u2b07", "Скрыть в трей"),
]

class App:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.geometry("280x404+0+0")
        self.cfg = get_config()
        self.settings = None
        self.recorder = None
        self.rec_win = None
        self.rec_tick = None
        self.tray = None
        self.drag = None
        self.place_bottom_right()
        self.container = None
        self.build_panel()
        self.apply_hotkeys()
        self.start_tray()

    def place_bottom_right(self):
        try:
            u = ctypes.windll.user32
            w, h = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
            x = w - 300
            y = h - 444
            self.root.geometry("280x404+%d+%d" % (x, y))
        except Exception:
            self.root.geometry("280x404+1500+600")

    def build_panel(self):
        T = theme()
        if self.container is not None:
            try:
                self.container.destroy()
            except Exception:
                pass
        self.root.configure(fg_color=T["panel"])
        self.container = ctk.CTkFrame(self.root, fg_color=T["panel"], corner_radius=0)
        self.container.pack(fill="both", expand=True)

        header = ctk.CTkFrame(self.container, fg_color=T["panel"], height=44, corner_radius=0)
        header.pack(fill="x", padx=10, pady=(8, 4))
        title = ctk.CTkLabel(header, text="ScreenCraft", font=F(15, True), text_color=T["text"])
        title.pack(side="left", padx=6)
        for w in (header, title):
            w.bind("<ButtonPress-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)

        tbtn = ctk.CTkButton(header, text=("\u2600" if is_dark() else "\u263e"), width=30, height=30,
                             corner_radius=8, fg_color=T["card"], hover_color=T["card2"],
                             text_color=T["text"], font=F(14), command=self.toggle_theme)
        tbtn.pack(side="right", padx=2)
        xbtn = ctk.CTkButton(header, text="\u2715", width=30, height=30,
                             corner_radius=8, fg_color=T["card"], hover_color=T["danger"],
                             text_color=T["text"], font=F(13), command=self.hide_to_tray)
        xbtn.pack(side="right", padx=2)

        for key, icon, label in TILES:
            cmd = {"shot": self.shot_area, "full": self.shot_full, "reca": self.record_area,
                   "recs": self.record_screen, "set": self.open_settings, "hide": self.hide_to_tray}[key]
            b = ctk.CTkButton(self.container, text=icon + "   " + label, height=44, corner_radius=12,
                              font=F(13), anchor="w", fg_color=T["card"], hover_color=T["card2"],
                              text_color=T["text"], command=cmd)
            b.pack(fill="x", padx=10, pady=3)

        foot = ctk.CTkLabel(self.container, text="F8 - панель   Esc - отмена", font=F(11),
                            text_color=T["muted"])
        foot.pack(side="bottom", pady=6)

    # ----- перемещение -----
    def drag_start(self, e):
        self.drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag_move(self, e):
        if self.drag:
            self.root.geometry("+%d+%d" % (e.x_root - self.drag[0], e.y_root - self.drag[1]))

    # ----- тема -----
    def toggle_theme(self):
        self.cfg["theme"] = "light" if is_dark() else "dark"
        save_config()
        self.apply_theme()

    def apply_theme(self):
        ctk.set_appearance_mode("dark" if is_dark() else "light")
        self.build_panel()
        if self.settings is not None and self.settings.win.winfo_exists():
            self.settings.build()

    # ----- видимость -----
    def hide_to_tray(self):
        self.root.withdraw()

    def toggle_visible(self):
        if self.root.state() == "withdrawn":
            self.root.deiconify()
        else:
            self.root.withdraw()

    def set_busy(self, flag):
        if flag:
            self.root.deiconify()

    # ----- скриншоты -----
    def shot_area(self):
        self.root.withdraw()
        self.root.after(150, self._shot_area_go)

    def _shot_area_go(self):
        frame = grab_frame()
        if frame is None:
            self.root.deiconify()
            messagebox.showerror("ScreenCraft", "Не удалось снять экран (mss/numpy).")
            return
        RegionSelector(self, frame, "shot")

    def shot_full(self):
        self.root.withdraw()
        self.root.after(150, self._shot_full_go)

    def _shot_full_go(self):
        frame = grab_frame()
        self.root.deiconify()
        if frame is None:
            messagebox.showerror("ScreenCraft", "Не удалось снять экран (mss/numpy).")
            return
        self.open_editor(frame)

    def open_editor(self, img):
        self.root.deiconify()
        beep()
        Editor(self, img)
        if not self.cfg.get("open_editor", True):
            pass

    # ----- запись -----
    def record_area(self):
        self.root.withdraw()
        self.root.after(150, self._record_area_go)

    def _record_area_go(self):
        frame = grab_frame()
        if frame is None:
            self.root.deiconify()
            messagebox.showerror("ScreenCraft", "Не удалось снять экран (mss/numpy).")
            return
        RegionSelector(self, frame, "record")

    def record_screen(self):
        l, t, w, h = get_virtual_bounds()
        self.start_recording((l, t, w, h))

    def start_recording(self, region):
        if self.recorder is not None:
            self.root.deiconify()
            messagebox.showinfo("ScreenCraft", "Запись уже идёт. Нажмите F12 или Стоп на панели REC.")
            return
        self.root.deiconify()
        self.recorder = Recorder(region, self.cfg.get("fps", 30), self.cfg.get("quality", "Оригинал"),
                                 on_stopped=lambda r: self.root.after(0, lambda: self.on_rec_stopped(r)))
        self.recorder.start()
        self.show_rec_panel(region)

    def show_rec_panel(self, region):
        T = theme()
        l, t, w, h = region
        self.rec_win = ctk.CTkToplevel(self.root)
        self.rec_win.overrideredirect(True)
        self.rec_win.attributes("-topmost", True)
        self.rec_win.geometry("+%d+%d" % (l + max(w - 260, 0), max(t - 0, 0)))
        frame = ctk.CTkFrame(self.rec_win, fg_color=T["panel"], corner_radius=14,
                             border_width=2, border_color=T["danger"])
        frame.pack(fill="both", expand=True, padx=6, pady=6)
        self.rec_lbl = ctk.CTkLabel(frame, text="\u2b24 REC 00:00", font=F(14, True), text_color=T["danger"])
        self.rec_lbl.pack(side="left", padx=12, pady=8)
        ctk.CTkButton(frame, text="\u25a0 Стоп", width=90, height=32, corner_radius=10,
                      font=F(13, True), fg_color=T["danger"], hover_color="#b91c1c",
                      command=self.stop_recording).pack(side="right", padx=10, pady=6)
        self.rec_start = time.time()
        self.rec_tick = self.root.after(200, self.update_rec_timer)

    def update_rec_timer(self):
        if self.recorder is None:
            return
        secs = int(time.time() - self.rec_start)
        try:
            self.rec_lbl.configure(text="\u2b24 REC %02d:%02d" % (secs // 60, secs % 60))
        except Exception:
            pass
        self.rec_tick = self.root.after(500, self.update_rec_timer)

    def stop_recording(self):
        if self.recorder is not None:
            self.recorder.stop()

    def on_rec_stopped(self, rec):
        self.recorder = None
        if self.rec_tick:
            try:
                self.root.after_cancel(self.rec_tick)
            except Exception:
                pass
        if self.rec_win is not None:
            try:
                self.rec_win.destroy()
            except Exception:
                pass
            self.rec_win = None
        path = rec.path
        if rec.error:
            messagebox.showerror("ScreenCraft", "Ошибка записи:\n" + rec.error)
            return
        if path:
            beep()
            if messagebox.askyesno("ScreenCraft", "Запись завершена.\n" + path + "\n\nОткрыть папку?"):
                try:
                    subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
                except Exception:
                    pass

    # ----- настройки -----
    def open_settings(self):
        if self.settings is not None and self.settings.win.winfo_exists():
            self.settings.win.deiconify()
            self.settings.win.focus_force()
            return
        self.settings = SettingsWindow(self)

    # ----- горячие клавиши -----
    def apply_hotkeys(self):
        if keyboard is None:
            return
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        hk = self.cfg.get("hotkeys", {})
        actions = {"area": self.shot_area, "fullscreen": self.shot_full,
                   "record": self.record_area, "stop": self.stop_recording,
                   "panel": self.toggle_visible}
        for key, combo in hk.items():
            if not combo:
                continue
            act = actions.get(key)
            if act is None:
                continue
            try:
                keyboard.add_hotkey(combo, lambda: self.root.after(0, act))
            except Exception as e:
                log("hotkey %s: %r" % (key, e))

    # ----- трей -----
    def start_tray(self):
        if pystray is None:
            return
        def marshalled(fn):
            def inner(*a, **kw):
                self.root.after(0, lambda: fn())
            return inner
        menu = pystray.Menu(
            pystray.MenuItem("Показать / скрыть", marshalled(self.toggle_visible), default=True),
            pystray.MenuItem("Скриншот области", marshalled(self.shot_area)),
            pystray.MenuItem("Скриншот экрана", marshalled(self.shot_full)),
            pystray.MenuItem("Запись области", marshalled(self.record_area)),
            pystray.MenuItem("Настройки", marshalled(self.open_settings)),
            pystray.MenuItem("Выход", marshalled(self.quit_app)),
        )
        self.tray = pystray.Icon("ScreenCraft", make_tray_icon_image(), "ScreenCraft", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def quit_app(self):
        self.stop_recording()
        try:
            if keyboard is not None:
                keyboard.unhook_all()
        except Exception:
            pass
        try:
            if self.tray is not None:
                self.tray.stop()
        except Exception:
            pass
        def die():
            try:
                self.root.destroy()
            except Exception:
                pass
            os._exit(0)
        self.root.after(0, die)

def main():
    try:
        ctk.set_widget_scaling(1.0)
        ctk.set_window_scaling(1.0)
        ctk.set_appearance_mode("dark" if is_dark() else "light")
    except Exception:
        pass
    if another_instance():
        ctypes.windll.user32.MessageBoxW(None,
            "ScreenCraft уже запущен.\nИщите панель на экране или значок возле часов.",
            "ScreenCraft", 0x40)
        return
    app = App()
    app.root.mainloop()

if __name__ == "__main__":
    main()
