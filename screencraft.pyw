# -*- coding: utf-8 -*-
"""
ScreenCraft - скриншотер и рекордер экрана.

Возможности:
  * Скриншот: область на экране, весь экран, отдельное окно.
  * Запись видео: область, весь экран, отдельное окно (fps и формат настраиваются).
  * Редактор скриншота: карандаш, линия, стрелка, прямоугольник, эллипс,
    текст, замыливание (скрытие конфиденциальных данных), обрезка, отмена,
    сохранение и копирование в буфер обмена.

Установка зависимостей:
    pip install customtkinter mss opencv-python numpy pillow pynput
Опционально (копирование в буфер и выбор окна):
    pip install pywin32 pygetwindow

Горячие клавиши (работают глобально):
    F9  - старт/стоп записи (последний выбранный режим)
    F10 - скриншот последней области
    F12 - остановить запись
"""

import io
import json
import math
import os
import subprocess
import threading
import time
from datetime import datetime

import cv2
import mss
import numpy as np
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageTk
from pynput import keyboard

try:
    import win32clipboard  # noqa: F401
    HAVE_WIN32 = True
except ImportError:
    HAVE_WIN32 = False

try:
    import pygetwindow as gw
    HAVE_GW = True
except ImportError:
    HAVE_GW = False

# HiDPI на Windows: координаты мыши совпадают с реальными пикселями экрана
if os.name == "nt":
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

APP_TITLE = "ScreenCraft"
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".screencraft.json")

DEFAULTS = {
    "output_dir": None,        # None -> ~/Pictures/ScreenCraft
    "fps": 30,
    "monitor": 0,              # 0 = все мониторы, 1 = первый монитор и т.д.
    "format": "mp4",           # mp4 | avi
    "color": "#FF3B30",        # цвет инструментов редактора
    "thickness": 4,            # толщина линий
    "last_region": None,       # {"left","top","width","height"} в пикселях экрана
}


def default_output_dir():
    return os.path.join(os.path.expanduser("~"), "Pictures", "ScreenCraft")


def load_settings():
    data = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except Exception:
        pass
    if not data.get("output_dir"):
        data["output_dir"] = default_output_dir()
    return data


def save_settings(settings):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def grab_region(region):
    """Снимок области экрана. region = {"left","top","width","height"}."""
    with mss.mss() as sct:
        raw = sct.grab(region)
    return Image.frombytes("RGB", raw.size, raw.rgb)


def even_size(w, h):
    return max(2, w - w % 2), max(2, h - h % 2)


def copy_to_clipboard(pil_img):
    """Копирует изображение в буфер обмена (Windows)."""
    if not HAVE_WIN32:
        return False
    try:
        buf = io.BytesIO()
        pil_img.save(buf, "BMP")
        data = buf.getvalue()[14:]  # отрезаем BMP-заголовок -> DIB
        import win32clipboard
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
        win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def open_folder(path):
    try:
        if os.name == "nt":
            os.startfile(path)
        elif sys_platform() == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def sys_platform():
    import platform
    return platform.system().lower()


def timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# ============================================================
#                    ВЫБОР ОБЛАСТИ НА ЭКРАНЕ
# ============================================================

class RegionSelector:
    """Полноэкранная полупрозрачная маска: тянем мышью область, Esc - отмена."""

    def __init__(self, root, callback):
        self.callback = callback
        self.start = None
        self.rect_item = None
        self.preview_item = None

        with mss.mss() as sct:
            self.virtual = sct.monitors[0]
            raw = sct.grab(self.virtual)
        self.full = Image.frombytes("RGB", raw.size, raw.rgb)
        self.dark = ImageEnhance_dark(self.full, 0.45)

        w, h = self.virtual["width"], self.virtual["height"]
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.geometry(f"{w}x{h}+{self.virtual['left']}+{self.virtual['top']}")
        self.top.attributes("-topmost", True)

        self.canvas = tk.Canvas(self.top, width=w, height=h,
                                highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.dark_photo = ImageTk.PhotoImage(self.dark)
        self.canvas.create_image(0, 0, image=self.dark_photo, anchor="nw")

        self.canvas.create_text(
            w // 2, 24, text="Выделите область мышью   ·   Esc - отмена",
            fill="#FFFFFF", font=("Segoe UI", 14))

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.top.bind("<Escape>", self.on_cancel)
        self.top.focus_force()
        self.top.grab_set()

    def on_press(self, event):
        self.start = (event.x, event.y)
        if self.rect_item:
            self.canvas.delete(self.rect_item)
        if self.preview_item:
            self.canvas.delete(self.preview_item)
        self.rect_item = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="#FF3B30", width=3)

    def on_drag(self, event):
        if not self.start:
            return
        x0, y0 = self.start
        self.canvas.coords(self.rect_item, x0, y0, event.x, event.y)
        if self.preview_item:
            self.canvas.delete(self.preview_item)
        x1, y1 = min(x0, event.x), min(y0, event.y)
        crop = self.full.crop((x1, y1, event.x, event.y))
        self.preview_item = self.canvas.create_image(
            x1, y1, image=ImageTk.PhotoImage(crop), anchor="nw")

    def on_release(self, event):
        if not self.start:
            return
        x0, y0 = self.start
        x0, x1 = sorted((x0, event.x))
        y0, y1 = sorted((y0, event.y))
        self.close()
        if abs(x1 - x0) < 5 or abs(y1 - y0) < 5:
            self.callback(None)
            return
        self.callback({"left": self.virtual["left"] + x0,
                       "top": self.virtual["top"] + y0,
                       "width": x1 - x0,
                       "height": y1 - y0})

    def on_cancel(self, _event):
        self.close()
        self.callback(None)

    def close(self):
        try:
            self.top.grab_release()
        except Exception:
            pass
        self.top.destroy()


def ImageEnhance_dark(img, factor):
    """Затемнение изображения (без внешних зависимостей)."""
    overlay = Image.new("RGB", img.size, (0, 0, 0))
    return Image.blend(img, overlay, 1 - factor)


# ============================================================
#                        ЗАПИСЬ ВИДЕО
# ============================================================

class ScreenRecorder:
    def __init__(self):
        self._thread = None
        self._stop = threading.Event()
        self.out_path = None

    @property
    def active(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, region, fps, out_path):
        if self.active:
            return False
        self._stop.clear()
        self.out_path = out_path
        self._thread = threading.Thread(
            target=self._run, args=(dict(region), fps, out_path), daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()

    def _run(self, region, fps, out_path):
        w, h = even_size(region["width"], region["height"])
        fourcc = cv2.VideoWriter_fourcc(*("mp4v" if out_path.endswith(".mp4") else "XVID"))
        writer = cv2.VideoWriter(out_path, fourcc, fps, (w, h))
        interval = 1.0 / fps
        with mss.mss() as sct:
            next_t = time.perf_counter()
            while not self._stop.is_set():
                frame = np.array(sct.grab(region))
                writer.write(cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR))
                next_t += interval
                dt = next_t - time.perf_counter()
                if dt > 0:
                    time.sleep(dt)
                else:
                    next_t = time.perf_counter()
        writer.release()


class IndicatorWindow:
    """Плавающий индикатор записи: обратный отсчёт, таймер, кнопка Стоп."""

    def __init__(self, master, on_stop):
        self.on_stop = on_stop
        self.start_time = None
        self._job = None
        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        frame = ctk.CTkFrame(self.win, corner_radius=12)
        frame.pack(padx=2, pady=2)
        self.lbl = ctk.CTkLabel(frame, text="", font=("Segoe UI", 14, "bold"),
                                text_color="#FFFFFF")
        self.lbl.pack(padx=12, pady=6)
        self.btn = ctk.CTkButton(frame, text="Стоп", width=70, height=26,
                                 fg_color="#FF3B30", command=self.on_stop)
        self.btn.pack(padx=12, pady=(0, 8))

    def place(self, x, y):
        self.win.geometry(f"+{int(x)}+{int(y)}")

    def countdown(self, n, on_done):
        if n > 0:
            self.lbl.configure(text=str(n), text_color="#FFD60A")
            self._job = self.win.after(700, lambda: self.countdown(n - 1, on_done))
        else:
            self.lbl.configure(text_color="#FF3B30")
            self.start_time = time.time()
            self._tick()

    def _tick(self):
        if not self.start_time:
            return
        elapsed = int(time.time() - self.start_time)
        self.lbl.configure(text=f"REC  {elapsed // 60:02d}:{elapsed % 60:02d}")
        self._job = self.win.after(500, self._tick)

    def close(self):
        if self._job:
            self.win.after_cancel(self._job)
        self.win.destroy()


# ============================================================
#                     РЕДАКТОР СКРИНШОТА
# ============================================================

TOOLS = [
    ("pen", "Карандаш"),
    ("line", "Линия"),
    ("arrow", "Стрелка"),
    ("rect", "Прямоуг."),
    ("ellipse", "Эллипс"),
    ("text", "Текст"),
    ("muzzle", "Замылить"),
    ("crop", "Обрезать"),
]


def load_font(size):
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def pixelate(img, box, factor=14):
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return img
    region = img.crop(box)
    small = region.resize(
        (max(1, region.width // factor), max(1, region.height // factor)),
        Image.NEAREST)
    big = small.resize(region.size, Image.NEAREST)
    img.paste(big, (x0, y0))
    return img


def draw_shape(draw, shape, scale=1.0):
    tool = shape["tool"]
    color = shape["color"]
    w = max(1, int(shape["width"] * scale))
    pts = [(round(p[0] * scale), round(p[1] * scale)) for p in shape["pts"]]
    if tool in ("line", "arrow"):
        p1, p2 = pts[0], pts[-1]
        draw.line([p1, p2], fill=color, width=w)
        if tool == "arrow":
            ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
            size = max(10, w * 4)
            for d in (ang + 2.7, ang - 2.7):
                draw.line([p2, (p2[0] + size * math.cos(d),
                                p2[1] + size * math.sin(d))], fill=color, width=w)
    elif tool == "rect":
        draw.rectangle([pts[0], pts[-1]], outline=color, width=w)
    elif tool == "ellipse":
        draw.ellipse([pts[0], pts[-1]], outline=color, width=w)
    elif tool == "pen":
        if len(pts) >= 2:
            draw.line(pts, fill=color, width=w, joint="curve")
    elif tool == "text":
        draw.text(pts[0], shape.get("text", ""), fill=color, font=load_font(max(14, shape["width"] * 8)))


class EditorWindow:
    def __init__(self, master, pil_img, settings):
        self.master = master
        self.base = pil_img.convert("RGB")
        self.shapes = []
        self.undo_stack = []
        self.tool = "pen"
        self.color = settings.get("color", "#FF3B30")
        self.thickness = int(settings.get("thickness", 4))
        self.drawing = False
        self.preview_items = []

        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        self.scale = min(1.0, (sw - 80) / self.base.width, (sh - 160) / self.base.height)

        self.win = ctk.CTkToplevel(master)
        self.win.title("Редактор скриншота")
        self.win.geometry(f"{min(self.base.width + 40, sw - 40)}x"
                          f"{min(self.base.height + 130, sh - 60)}")

        self._build_toolbar()
        self._build_canvas()

    # ---------- интерфейс ----------

    def _build_toolbar(self):
        bar = ctk.CTkFrame(self.win)
        bar.pack(fill="x", padx=8, pady=6)
        self._tool_buttons = {}
        for tid, label in TOOLS:
            btn = ctk.CTkButton(bar, text=label, width=86, height=28,
                                command=lambda t=tid: self.set_tool(t))
            btn.pack(side="left", padx=3, pady=4)
            self._tool_buttons[tid] = btn

        bar2 = ctk.CTkFrame(self.win)
        bar2.pack(fill="x", padx=8, pady=(0, 6))

        self.color_btn = ctk.CTkButton(bar2, text="Цвет", width=70, height=28,
                                       fg_color=self.color, hover_color=self.color,
                                       command=self.pick_color)
        self.color_btn.pack(side="left", padx=3)

        ctk.CTkLabel(bar2, text="Толщина:").pack(side="left", padx=(10, 4))
        self.thick_lbl = ctk.CTkLabel(bar2, text=str(self.thickness), width=24)
        self.thick_lbl.pack(side="left")
        self.thick_slider = ctk.CTkSlider(bar2, from_=1, to=20, width=120,
                                          command=self.set_thickness)
        self.thick_slider.set(self.thickness)
        self.thick_slider.pack(side="left", padx=6)

        ctk.CTkButton(bar2, text="Отмена", width=80, height=28,
                      command=self.undo).pack(side="left", padx=3)
        ctk.CTkButton(bar2, text="Копировать", width=110, height=28,
                      command=self.copy_clipboard).pack(side="left", padx=3)
        ctk.CTkButton(bar2, text="Сохранить", width=100, height=28,
                      fg_color="#34C759", command=self.save).pack(side="left", padx=3)
        ctk.CTkButton(bar2, text="Закрыть", width=80, height=28,
                      fg_color="#8E8E93", command=self.win.destroy).pack(side="left", padx=3)
        self.set_tool(self.tool)

    def _build_canvas(self):
        self.canvas = tk.Canvas(self.win, bg="#1c1c1e", highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.hbar = tk.Scrollbar(self.win, orient="horizontal",
                                 command=self.canvas.xview)
        self.hbar.pack(fill="x", side="bottom")
        self.canvas.configure(xscrollcommand=self.hbar.set)
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.redraw()

    def redraw(self):
        dw, dh = int(self.base.width * self.scale), int(self.base.height * self.scale)
        disp = self.base.resize((dw, dh), Image.LANCZOS) if self.scale < 1 else self.base
        if self.shapes:
            layer = disp.copy()
            dr = ImageDraw.Draw(layer)
            for shape in self.shapes:
                draw_shape(dr, shape, self.scale)
                if shape["tool"] == "muzzle":
                    box = tuple(int(v * self.scale) for v in shape["box"])
                    if box[2] > box[0] and box[3] > box[1]:
                        layer = pixelate(layer, box)
            disp = layer
        self.photo = ImageTk.PhotoImage(disp)
        if hasattr(self, "_img_item"):
            self.canvas.delete(self._img_item)
        self._img_item = self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, dw, dh))

    def to_img(self, x, y):
        return (round(self.canvas.canvasx(x) / self.scale),
                round(self.canvas.canvasy(y) / self.scale))

    # ---------- действия ----------

    def set_tool(self, tool):
        self.tool = tool
        for tid, btn in self._tool_buttons.items():
            btn.configure(fg_color="#0A84FF" if tid == tool else None)

    def pick_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(self.color, parent=self.win)
        if c and c[1]:
            self.color = c[1]
            self.color_btn.configure(fg_color=self.color)

    def set_thickness(self, v):
        self.thickness = int(v)
        self.thick_lbl.configure(text=str(self.thickness))

    def snapshot(self):
        self.undo_stack.append(self.base.copy())
        if len(self.undo_stack) > 25:
            self.undo_stack.pop(0)
        self.shapes = []

    def undo(self):
        if self.undo_stack:
            self.base = self.undo_stack.pop()
            self.redraw()

    def copy_clipboard(self):
        img = self.rendered()
        ok = copy_to_clipboard(img)
        if ok:
            self.win.title("Редактор - скопировано в буфер")
        else:
            from tkinter import messagebox
            messagebox.showinfo("Копирование",
                                "Скопировать не удалось.\nУстановите pywin32:\n"
                                "pip install pywin32", parent=self.win)

    def save(self):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(
            parent=self.win, defaultextension=".png",
            initialfile=f"screenshot_{timestamp()}.png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg")])
        if path:
            img = self.rendered()
            if path.lower().endswith((".jpg", ".jpeg")):
                img.save(path, quality=92)
            else:
                img.save(path)
            self.win.title(f"Редактор - сохранено: {os.path.basename(path)}")

    def rendered(self):
        img = self.base.copy()
        dr = ImageDraw.Draw(img)
        for shape in self.shapes:
            draw_shape(dr, shape, 1.0)
            if shape["tool"] == "muzzle":
                img = pixelate(img, shape["box"])
        return img

    # ---------- мышь ----------

    def on_press(self, event):
        self.drawing = True
        self.p0 = self.to_img(event.x, event.y)
        self.pts = [self.p0]
        self.snapshot()
        if self.tool == "text":
            self.drawing = False
            from tkinter import simpledialog
            text = simpledialog.askstring("Текст", "Введите текст:", parent=self.win)
            if text:
                self.shapes.append({"tool": "text", "pts": [self.p0],
                                    "text": text, "color": self.color,
                                    "width": self.thickness})
                self.redraw()

    def on_drag(self, event):
        if not self.drawing:
            return
        for it in self.preview_items:
            self.canvas.delete(it)
        self.preview_items = []
        cur = self.to_img(event.x, event.y)
        w = max(1, int(self.thickness * self.scale))
        if self.tool == "pen":
            self.pts.append(cur)
            coords = []
            for p in self.pts:
                coords += [p[0] * self.scale, p[1] * self.scale]
            self.preview_items.append(self.canvas.create_line(
                *coords, fill="#FF3B30", width=w, smooth=True))
            return
        if self.tool in ("rect", "muzzle", "crop"):
            self.preview_items.append(self.canvas.create_rectangle(
                self.p0[0] * self.scale, self.p0[1] * self.scale,
                cur[0] * self.scale, cur[1] * self.scale,
                outline="#FF3B30" if self.tool != "crop" else "#0A84FF", width=2))
        elif self.tool == "ellipse":
            self.preview_items.append(self.canvas.create_oval(
                self.p0[0] * self.scale, self.p0[1] * self.scale,
                cur[0] * self.scale, cur[1] * self.scale,
                outline="#FF3B30", width=w))
        elif self.tool in ("line", "arrow"):
            self.preview_items.append(self.canvas.create_line(
                self.p0[0] * self.scale, self.p0[1] * self.scale,
                cur[0] * self.scale, cur[1] * self.scale,
                fill="#FF3B30", width=w, arrow=tk.LAST if self.tool == "arrow" else tk.NONE))

    def on_release(self, event):
        if not self.drawing:
            return
        self.drawing = False
        cur = self.to_img(event.x, event.y)
        for it in self.preview_items:
            self.canvas.delete(it)
        self.preview_items = []
        if abs(cur[0] - self.p0[0]) < 4 and abs(cur[1] - self.p0[1]) < 4:
            self.undo_stack.pop()  # клик без движения - ничего не меняли
            return
        if self.tool == "pen":
            if len(self.pts) < 2:
                self.undo_stack.pop()
            else:
                self.shapes.append({"tool": "pen", "pts": self.pts,
                                    "color": self.color, "width": self.thickness})
                self.redraw()
            return
        if self.tool == "muzzle":
            box = (min(self.p0[0], cur[0]), min(self.p0[1], cur[1]),
                   max(self.p0[0], cur[0]), max(self.p0[1], cur[1]))
            self.base = pixelate(self.base, box)
            self.redraw()
        elif self.tool == "crop":
            box = (min(self.p0[0], cur[0]), min(self.p0[1], cur[1]),
                   max(self.p0[0], cur[0]), max(self.p0[1], cur[1]))
            self.base = self.base.crop(box)
            self.shapes = []
            self.undo_stack = [self.base]
            self.redraw()
        else:
            self.shapes.append({"tool": self.tool, "pts": [self.p0, cur],
                                "color": self.color, "width": self.thickness})
            self.redraw()


# ============================================================
#                     ГОРЯЧИЕ КЛАВИШИ
# ============================================================

class Hotkeys:
    def __init__(self, on_record, on_shot, on_stop):
        self.on_record = on_record
        self.on_shot = on_shot
        self.on_stop = on_stop
        self.listener = keyboard.Listener(on_press=self._cb)
        self.listener.daemon = True
        self.listener.start()

    def _cb(self, key):
        try:
            if key == keyboard.Key.f9:
                self.on_record()
            elif key == keyboard.Key.f10:
                self.on_shot()
            elif key == keyboard.Key.f12:
                self.on_stop()
        except Exception:
            pass

    def stop(self):
        try:
            self.listener.stop()
        except Exception:
            pass


# ============================================================
#                        ГЛАВНОЕ ОКНО
# ============================================================

class App:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.recorder = ScreenRecorder()
        self.indicator = None
        self.pending_region = None

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        root.title(APP_TITLE)
        root.geometry("430x640")
        root.minsize(380, 600)

        ctk.CTkLabel(root, text="ScreenCraft", font=("Segoe UI", 26, "bold")).pack(pady=(18, 2))
        ctk.CTkLabel(root, text="Скриншоты и запись видео экрана",
                     text_color="#8E8E93").pack()

        box1 = ctk.CTkFrame(root)
        box1.pack(fill="x", padx=16, pady=(16, 6))
        ctk.CTkLabel(box1, text="Скриншот", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        ctk.CTkButton(box1, text="Область на экране", height=38,
                      command=self.shot_region).pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(box1, text="Весь экран", height=38,
                      command=self.shot_full).pack(fill="x", padx=12, pady=4)
        if HAVE_GW:
            ctk.CTkButton(box1, text="Окно", height=38,
                          command=self.shot_window).pack(fill="x", padx=12, pady=4)

        box2 = ctk.CTkFrame(root)
        box2.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(box2, text="Запись видео", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        ctk.CTkButton(box2, text="Запись: область", height=38,
                      fg_color="#FF9F0A", command=self.record_region).pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(box2, text="Запись: весь экран", height=38,
                      fg_color="#FF9F0A", command=self.record_full).pack(fill="x", padx=12, pady=4)
        if HAVE_GW:
            ctk.CTkButton(box2, text="Запись: окно", height=38,
                          fg_color="#FF9F0A", command=self.record_window).pack(fill="x", padx=12, pady=4)

        box3 = ctk.CTkFrame(root)
        box3.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(box3, text="Настройки", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=12, pady=(8, 2))

        row = ctk.CTkFrame(box3, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=2)
        ctk.CTkLabel(row, text="FPS:", width=40).pack(side="left")
        self.fps_lbl = ctk.CTkLabel(row, text=str(self.settings["fps"]), width=28)
        self.fps_lbl.pack(side="left")
        self.fps_slider = ctk.CTkSlider(row, from_=5, to=60, number_of_steps=55,
                                        width=180, command=self.set_fps)
        self.fps_slider.set(self.settings["fps"])
        self.fps_slider.pack(side="left", padx=8)

        row2 = ctk.CTkFrame(box3, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=2)
        ctk.CTkLabel(row2, text="Экран:", width=60).pack(side="left")
        self.mon_menu = ctk.CTkOptionMenu(row2, values=self.monitor_names(),
                                          width=220, command=self.set_monitor)
        self.mon_menu.set(self.monitor_names()[self.settings["monitor"]])
        self.mon_menu.pack(side="left", padx=8)

        row3 = ctk.CTkFrame(box3, fg_color="transparent")
        row3.pack(fill="x", padx=12, pady=2)
        ctk.CTkLabel(row3, text="Формат:").pack(side="left")
        self.fmt_seg = ctk.CTkSegmentedButton(row3, values=["mp4", "avi"],
                                              command=self.set_format)
        self.fmt_seg.set(self.settings["format"])
        self.fmt_seg.pack(side="left", padx=8)

        ctk.CTkButton(box3, text="Папка для файлов…", height=30,
                      command=self.pick_dir).pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(box3, text="Открыть папку", height=30,
                      command=lambda: open_folder(self.settings["output_dir"])).pack(fill="x", padx=12, pady=4)

        ctk.CTkLabel(root, justify="left", text_color="#8E8E93",
                     text=("Горячие клавиши:\n"
                           "F9 - старт/стоп записи   F10 - скриншот области\n"
                           "F12 - остановить запись"),
                     font=("Segoe UI", 11)).pack(pady=6)

        self.status = ctk.CTkLabel(root, text="Готово", font=("Segoe UI", 12, "bold"))
        self.status.pack(side="bottom", pady=8)

        self.hotkeys = Hotkeys(self._hk_record, self._hk_shot, self._hk_stop)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh_status()

    # ---------- настройки ----------

    def monitor_names(self):
        with mss.mss() as sct:
            n = len(sct.monitors) - 1
        names = ["Все мониторы"] + [f"Монитор {i}" for i in range(1, max(1, n) + 1)]
        return names

    def set_fps(self, v):
        self.settings["fps"] = int(v)
        self.fps_lbl.configure(text=str(int(v)))
        save_settings(self.settings)

    def set_monitor(self, name):
        self.settings["monitor"] = self.monitor_names().index(name)
        save_settings(self.settings)

    def set_format(self, fmt):
        self.settings["format"] = fmt
        save_settings(self.settings)

    def pick_dir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(initialdir=self.settings["output_dir"])
        if d:
            self.settings["output_dir"] = d
            save_settings(self.settings)
            self.status.configure(text=f"Папка: {d}")

    def target_region(self):
        """Прямоугольник выбранного монитора (0 = весь рабочий стол)."""
        with mss.mss() as sct:
            return dict(sct.monitors[self.settings["monitor"]])

    # ---------- скриншоты ----------

    def shot_region(self):
        RegionSelector(self.root, lambda r: self._after_region(r, self._do_shot))

    def shot_full(self):
        self._do_shot(self.target_region())

    def shot_window(self):
        self._pick_window(lambda r: self._do_shot(r) if r else None)

    def _do_shot(self, region):
        self.settings["last_region"] = region
        save_settings(self.settings)
        img = grab_region(region)
        EditorWindow(self.root, img, self.settings)

    # ---------- запись ----------

    def record_region(self):
        RegionSelector(self.root, lambda r: self._after_region(r, self._start_record))

    def record_full(self):
        self._start_record(self.target_region())

    def record_window(self):
        self._pick_window(lambda r: self._start_record(r) if r else None)

    def _after_region(self, region, action):
        if region:
            action(region)

    def _start_record(self, region):
        if self.recorder.active:
            self.status.configure(text="Запись уже идёт")
            return
        self.settings["last_region"] = region
        save_settings(self.settings)
        os.makedirs(self.settings["output_dir"], exist_ok=True)
        ext = self.settings["format"]
        path = os.path.join(self.settings["output_dir"], f"video_{timestamp()}.{ext}")
        self.pending_region = region
        self.indicator = IndicatorWindow(self.root, self.stop_record)
        self.indicator.place(region["left"] + 20, region["top"] + 20)
        self.indicator.countdown(3, lambda: self._begin_capture(path))

    def _begin_capture(self, path):
        if not self.recorder.start(self.pending_region, self.settings["fps"], path):
            return
        self.status.configure(text=f"Запись: {os.path.basename(path)}")
        self.refresh_status()

    def stop_record(self):
        if self.recorder.active:
            self.recorder.stop()
            self.status.configure(text="Видео сохранено")
        if self.indicator:
            self.indicator.close()
            self.indicator = None
        self.refresh_status()

    def refresh_status(self):
        pass  # статус обновляется через self.status

    # ---------- окна ----------

    def _pick_window(self, callback):
        wins = [w for w in gw.getAllWindows() if w.title and w.width > 100 and w.height > 100]
        if not wins:
            self.status.configure(text="Не нашёл открытых окон")
            callback(None)
            return
        dlg = ctk.CTkToplevel(self.root)
        dlg.title("Выберите окно")
        dlg.geometry("420x160")
        dlg.attributes("-topmost", True)
        dlg.grab_set()
        ctk.CTkLabel(dlg, text="Какое окно записать?").pack(pady=10)
        combo = ctk.CTkComboBox(dlg, values=[w.title[:60] for w in wins], width=380)
        combo.pack(padx=16, pady=6)

        def ok():
            try:
                w = wins[[x.title[:60] for x in wins].index(combo.get())]
                callback({"left": max(0, w.left), "top": max(0, w.top),
                          "width": w.width, "height": w.height})
            except Exception:
                callback(None)
            dlg.destroy()

        ctk.CTkButton(dlg, text="Выбрать", command=ok).pack(pady=10)

    # ---------- горячие клавиши ----------

    def _hk_record(self):
        self.root.after(0, lambda: self.toggle_record(None))

    def _hk_shot(self):
        def run():
            region = self.settings.get("last_region") or self.target_region()
            self._do_shot(region)
        self.root.after(0, run)

    def _hk_stop(self):
        self.root.after(0, self.stop_record)

    def toggle_record(self, _=None):
        if self.recorder.active:
            self.stop_record()
        else:
            region = self.settings.get("last_region") or self.target_region()
            self._start_record(region)

    def on_close(self):
        self.hotkeys.stop()
        self.recorder.stop()
        self.root.destroy()


def main():
    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    # Если что-то падает при старте — пишем ошибку в лог и показываем окно,
    # чтобы программа никогда не закрывалась молча.
    import sys as _sys
    import traceback as _tb
    try:
        main()
    except Exception:
        err = _tb.format_exc()
        try:
            base = os.path.dirname(os.path.abspath(_sys.argv[0])) if _sys.argv else "."
            with open(os.path.join(base, "screencraft_error.log"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        try:
            import tkinter.messagebox as _mb
            _mb.showerror("ScreenCraft: ошибка запуска", err)
        except Exception:
            pass
        _sys.exit(1)
