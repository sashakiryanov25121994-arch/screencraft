# -*- coding: utf-8 -*-
"""
ScreenCraft - скриншоты и запись экрана.
Горячие клавиши: F8 - показать/скрыть панель, F9 - запись области,
F10 - скриншот области, F11 - скриншот экрана, F12 - стоп записи.
"""
import os, sys, io, json, time, threading, traceback, datetime

APP_NAME = "ScreenCraft"


def _base_dir():
    try:
        if getattr(sys, "frozen", False):
            return os.path.dirname(os.path.abspath(sys.argv[0]))
        return os.path.dirname(os.path.abspath(__file__))
    except Exception:
        return os.getcwd()


def _log_crash(err):
    try:
        with open(os.path.join(_base_dir(), "screencraft_error.log"), "w", encoding="utf-8") as f:
            f.write(err)
    except Exception:
        pass


try:
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    import tkinter as tk
    from tkinter import filedialog, simpledialog, messagebox
    import customtkinter as ctk
    import numpy as np
    import cv2
    import mss
    from PIL import Image, ImageTk, ImageDraw, ImageFont, ImageEnhance
    from pynput import keyboard as pkb
except Exception:
    _log_crash(traceback.format_exc())
    raise

try:
    import win32clipboard
except Exception:
    win32clipboard = None

try:
    from PIL import ImageGrab
except Exception:
    ImageGrab = None

# ---------------------------------------------------------------- темы
THEMES = {
    "dark": {
        "panel": "#1b1f27", "header": "#242a35", "btn": "#2e3542",
        "btn_hover": "#3b4454", "text": "#eaeef5", "sub": "#8b93a3",
        "accent": "#4f8cff", "accent_hover": "#3f7cf0", "red": "#e5484d",
        "seg_fg": "#2e3542", "seg_btn": "#3a4252", "border": "#39404e",
    },
    "light": {
        "panel": "#f5f7fb", "header": "#e9edf4", "btn": "#ffffff",
        "btn_hover": "#e3e9f2", "text": "#1d2430", "sub": "#69707f",
        "accent": "#2f6bff", "accent_hover": "#2559d6", "red": "#d93a3f",
        "seg_fg": "#e3e8f0", "seg_btn": "#ffffff", "border": "#d7dde8",
    },
}
COLORS = ["#e5484d", "#ff8c1a", "#f5c518", "#46c078", "#22a6d1",
          "#4f8cff", "#9a5cff", "#ff5ca8", "#ffffff", "#111111"]
FONT = ("Segoe UI", 12)
FONT_BIG = ("Segoe UI", 14, "bold")
FONT_SMALL = ("Segoe UI", 10)


def load_cfg():
    try:
        with open(os.path.join(os.path.expanduser("~"), ".screencraft.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"theme": "dark", "fps": 30}


def save_cfg(cfg):
    try:
        with open(os.path.join(os.path.expanduser("~"), ".screencraft.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except Exception:
        pass


def save_dir():
    base = os.path.join(os.path.expanduser("~"), "Pictures", "ScreenCraft")
    try:
        os.makedirs(base, exist_ok=True)
        return base
    except Exception:
        return os.path.expanduser("~")


def ts_name(prefix, ext):
    return "%s_%s.%s" % (prefix, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), ext)


# ---------------------------------------------------------------- выбор области
class RegionSelector:
    """Полноэкранный оверлей с 'замороженным' кадром экрана (как в Lightshot).
    Кадр снимается ДО появления оверлея, поэтому затемнение не попадает
    в скриншот и оверлей не перекрывает клики панели."""

    def __init__(self, master, accent):
        self.master = master
        self.accent = accent
        with mss.mss() as sct:
            mon = sct.monitors[1]
            raw = np.array(sct.grab(mon))
        self.mon_left, self.mon_top = mon["left"], mon["top"]
        self.rgb = np.ascontiguousarray(raw[:, :, :3])          # RGB
        self.pil_full = Image.fromarray(self.rgb)
        self.dark = ImageEnhance.Brightness(self.pil_full).enhance(0.45)
        self.result = None
        self.x0 = self.y0 = self.x1 = self.y1 = None

        self.win = tk.Toplevel(master)
        self.win.overrideredirect(True)
        self.win.geometry("%dx%d+%d+%d" % (mon["width"], mon["height"], self.mon_left, self.mon_top))
        self.win.attributes("-topmost", True)
        self.win.configure(background="#000000")

        self.w, self.h = self.pil_full.size
        self.tk_dark = ImageTk.PhotoImage(self.dark)
        self.canvas = tk.Canvas(self.win, width=self.w, height=self.h, highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_dark)
        self.hint = self.canvas.create_text(self.w // 2, 28, fill="#ffffff",
            font=("Segoe UI", 13), text="Выделите область мышью   ·   Enter — весь экран   ·   Esc — отмена")
        self.rect_items = []

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Escape>", lambda e: self._close())
        self.win.bind("<Return>", self._full)
        self.win.focus_force()
        self.win.grab_set()

    def _press(self, e):
        self.x0, self.y0 = e.x, e.y
        self._clear()

    def _drag(self, e):
        self.x1, self.y1 = e.x, e.y
        self._clear()
        x0, x1 = sorted((self.x0, self.x1))
        y0, y1 = sorted((self.y0, self.y1))
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(self.w - 1, x1), min(self.h - 1, y1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return
        crop = self.pil_full.crop((x0, y0, x1 + 1, y1 + 1))
        self._tk_crop = ImageTk.PhotoImage(crop)
        self.rect_items.append(self.canvas.create_image(x0, y0, anchor="nw", image=self._tk_crop))
        self.rect_items.append(self.canvas.create_rectangle(x0, y0, x1, y1,
            outline=self.accent, width=2))
        self.rect_items.append(self.canvas.create_rectangle(x0 - 1, y0 - 1, x1 + 1, y1 + 1,
            outline="#000000", width=1))
        self.rect_items.append(self.canvas.create_text(
            x0 + 6, max(14, y0 - 14), anchor="w", fill="#ffffff",
            font=("Segoe UI", 11, "bold"),
            text="%d × %d" % (x1 - x0, y1 - y0)))

    def _release(self, e):
        x0, x1 = sorted((self.x0, self.x1))
        y0, y1 = sorted((self.y0, self.y1))
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.w - 1, x1), min(self.h - 1, y1)
        if x1 - x0 < 10 or y1 - y0 < 10:
            return  # слишком мелко — ждём нормальное выделение
        self.result = (x0, y0, x1 + 1, y1 + 1)
        self._close()

    def _full(self, e):
        self.result = (0, 0, self.w, self.h)
        self._close()

    def _clear(self):
        for it in self.rect_items:
            self.canvas.delete(it)
        self.rect_items = []

    def _close(self):
        try:
            self.win.grab_release()
            self.win.destroy()
        except Exception:
            pass

    def wait(self):
        self.master.wait_window(self.win)
        if not self.result:
            return None
        x0, y0, x1, y1 = self.result
        img = self.pil_full.crop((x0, y0, x1, y1))
        rect = (self.mon_left + x0, self.mon_top + y0, x1 - x0, y1 - y0)  # left, top, w, h
        return img, rect


# ---------------------------------------------------------------- редактор
class Editor:
    TOOLS = [("brush", "Кисть"), ("rect", "▭"), ("ellipse", "◯"), ("arrow", "→"), ("text", "Т")]

    def __init__(self, app, pil_img):
        self.app = app
        self.img = pil_img.convert("RGB")
        self.undo_stack = []
        self.tool = "brush"
        self.color = "#e5484d"
        self.width = 4
        self._last = None

        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        self.scale = min(1.0, (sw * 0.9) / self.img.width, (sh * 0.72) / self.img.height)
        self.cw, self.ch = int(self.img.width * self.scale), int(self.img.height * self.scale)

        t = ctk.CTkToplevel(app.root)
        self.win = t
        t.title("ScreenCraft — редактор")
        t.geometry("%dx%d" % (self.cw + 24, self.ch + 150))
        t.attributes("-topmost", True)
        t.after(120, lambda: t.attributes("-topmost", False))
        t.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._refresh()

    # ---------- интерфейс
    def _build(self):
        c = THEMES[self.app.theme]
        w = self.win
        bar = ctk.CTkFrame(w, fg_color=c["header"], corner_radius=0, height=44)
        bar.pack(fill="x", side="top")
        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=6)

        self.tool_btns = {}
        for key, label in self.TOOLS:
            b = ctk.CTkButton(row, text=label, width=52, height=32, font=FONT,
                corner_radius=8, fg_color=c["btn"], hover_color=c["btn_hover"],
                text_color=c["text"], command=lambda k=key: self.set_tool(k))
            b.pack(side="left", padx=2)
            self.tool_btns[key] = b

        for col in COLORS:
            dot = ctk.CTkButton(row, text="", width=22, height=22, corner_radius=11,
                border_width=2, border_color=c["border"],
                fg_color=col, hover_color=col,
                command=lambda cc=col: self.set_color(cc))
            dot.pack(side="left", padx=2)

        self.width_scale = ctk.CTkSlider(row, width=110, from_=1, to=24,
            number_of_steps=23, command=self.set_width)
        self.width_scale.set(self.width)
        self.width_scale.pack(side="left", padx=8)

        self.width_lbl = ctk.CTkLabel(row, text="4", width=24, font=FONT, text_color=c["text"])
        self.width_lbl.pack(side="left")

        b_undo = ctk.CTkButton(row, text="↩ Отмена", width=86, height=32, font=FONT,
            corner_radius=8, fg_color=c["btn"], hover_color=c["btn_hover"],
            text_color=c["text"], command=self.undo)
        b_undo.pack(side="left", padx=(10, 2))

        # холст
        self.canvas = tk.Canvas(w, width=self.cw, height=self.ch, highlightthickness=0,
                                bg="#20242c", cursor="pencil")
        self.canvas.pack(fill="both", expand=True, padx=0, pady=0)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)

        # нижняя панель
        bottom = ctk.CTkFrame(w, fg_color=c["panel"], corner_radius=0, height=52)
        bottom.pack(fill="x", side="bottom")
        brow = ctk.CTkFrame(bottom, fg_color="transparent")
        brow.pack(pady=8)
        ctk.CTkButton(brow, text="Копировать", width=130, height=36, font=FONT, corner_radius=9,
            fg_color=c["accent"], hover_color=c["accent_hover"], text_color="#ffffff",
            command=self.copy_clip).pack(side="left", padx=5)
        ctk.CTkButton(brow, text="Сохранить PNG", width=140, height=36, font=FONT, corner_radius=9,
            fg_color=c["accent"], hover_color=c["accent_hover"], text_color="#ffffff",
            command=self.save).pack(side="left", padx=5)
        ctk.CTkButton(brow, text="Закрыть", width=100, height=36, font=FONT, corner_radius=9,
            fg_color=c["btn"], hover_color=c["btn_hover"], text_color=c["text"],
            command=self.close).pack(side="left", padx=5)
        self.set_tool(self.tool)

    def _refresh(self):
        view = self.img.resize((self.cw, self.ch), Image.BILINEAR)
        self.tk_img = ImageTk.PhotoImage(view)
        if hasattr(self, "_img_item"):
            self.canvas.itemconfig(self._img_item, image=self.tk_img)
        else:
            self._img_item = self.canvas.create_image(0, 0, anchor="nw", image=self.tk_img)
        self.canvas.tag_lower(self._img_item)

    # ---------- инструменты
    def set_tool(self, key):
        self.tool = key
        c = THEMES[self.app.theme]
        for k, b in self.tool_btns.items():
            b.configure(fg_color=c["accent"] if k == key else c["btn"],
                        text_color="#ffffff" if k == key else c["text"],
                        hover_color=c["accent_hover"] if k == key else c["btn_hover"])

    def set_color(self, col):
        self.color = col

    def set_width(self, val):
        self.width = int(float(val))
        self.width_lbl.configure(text=str(self.width))

    def _pt(self, e):
        return int(e.x / self.scale), int(e.y / self.scale)

    def _push_undo(self):
        self.undo_stack.append(self.img.copy())
        if len(self.undo_stack) > 25:
            self.undo_stack.pop(0)

    def _font(self):
        size = max(14, self.width * 5)
        for name in ("arial.ttf", "segoeui.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except Exception:
                pass
        try:
            return ImageFont.load_default(size)
        except Exception:
            return ImageFont.load_default()

    def _draw_arrow(self, d, p0, p1, fill, w):
        d.line([p0, p1], fill=fill, width=w)
        import math
        ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
        L = max(10, w * 4)
        a1 = ang + 2.6
        a2 = ang - 2.6
        d.polygon([p1, (p1[0] + L * math.cos(a1), p1[1] + L * math.sin(a1)),
                        (p1[0] + L * math.cos(a2), p1[1] + L * math.sin(a2))], fill=fill)

    def _press(self, e):
        p = self._pt(e)
        if self.tool == "text":
            self._push_undo()
            txt = simpledialog.askstring("Текст", "Введите текст:", parent=self.win)
            if txt:
                d = ImageDraw.Draw(self.img)
                d.text(p, txt, fill=self.color, font=self._font())
                self._refresh()
            return
        self._last = p
        if self.tool == "brush":
            self._push_undo()
            d = ImageDraw.Draw(self.img)
            d.ellipse([p[0] - self.width / 2, p[1] - self.width / 2,
                       p[0] + self.width / 2, p[1] + self.width / 2], fill=self.color)

    def _motion(self, e):
        if self._last is None:
            return
        p = self._pt(e)
        c = self.color
        if self.tool == "brush":
            d = ImageDraw.Draw(self.img)
            d.line([self._last, p], fill=c, width=self.width)
            sx, sy = self.scale, self.scale
            self.canvas.create_line(self._last[0] * sx, self._last[1] * sy,
                                    p[0] * sx, p[1] * sy,
                                    fill=c, width=max(1, int(self.width * sx)),
                                    capstyle="round", tags="tmp")
            self._last = p
        else:
            self.canvas.delete("preview")
            x0, y0 = self._last
            x0s, y0s, xs, ys = x0 * self.scale, y0 * self.scale, e.x, e.y
            if self.tool == "rect":
                self.canvas.create_rectangle(x0s, y0s, xs, ys, outline=c,
                    width=self.width, tags="preview")
            elif self.tool == "ellipse":
                self.canvas.create_oval(x0s, y0s, xs, ys, outline=c,
                    width=self.width, tags="preview")
            elif self.tool == "arrow":
                self.canvas.create_line(x0s, y0s, xs, ys, fill=c,
                    width=self.width, arrow=tk.LAST, tags="preview")

    def _release(self, e):
        if self._last is None:
            return
        p = self._pt(e)
        x0, y0 = self._last
        self.canvas.delete("preview")
        if self.tool in ("rect", "ellipse", "arrow"):
            self._push_undo()
            d = ImageDraw.Draw(self.img)
            w = max(2, self.width)
            if self.tool == "rect":
                d.rectangle([x0, y0, p[0], p[1]], outline=self.color, width=w)
            elif self.tool == "ellipse":
                d.ellipse([x0, y0, p[0], p[1]], outline=self.color, width=w)
            else:
                self._draw_arrow(d, (x0, y0), p, self.color, w)
        self._last = None
        self._refresh()

    # ---------- действия
    def undo(self):
        if self.undo_stack:
            self.img = self.undo_stack.pop()
            self._refresh()

    def copy_clip(self):
        if win32clipboard is None:
            messagebox.showwarning(APP_NAME, "Модуль pywin32 недоступен — скопировать не удалось.",
                                   parent=self.win)
            return
        try:
            buf = io.BytesIO()
            self.img.save(buf, "BMP")
            data = buf.getvalue()[14:]
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
            finally:
                win32clipboard.CloseClipboard()
            self.flash("Скопировано в буфер обмена")
        except Exception as ex:
            messagebox.showerror(APP_NAME, "Не удалось скопировать:\n%s" % ex, parent=self.win)

    def save(self):
        path = filedialog.asksaveasfilename(
            parent=self.win, defaultextension=".png", initialfile=ts_name("Screenshot", "png"),
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")],
            initialdir=save_dir())
        if not path:
            return
        self.img.save(path)
        self.flash("Сохранено: " + os.path.basename(path))

    def flash(self, text):
        self.win.title("%s — %s" % (APP_NAME, text))

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------- основное окно
class ScreenCraftApp:
    def __init__(self):
        self.cfg = load_cfg()
        self.theme = self.cfg.get("theme", "dark")
        self.fps = int(self.cfg.get("fps", 30))
        self.recording = False
        self._stop_evt = threading.Event()
        self._rec_thread = None
        self._rec_t0 = None
        self._editor = None

        ctk.set_appearance_mode("light" if self.theme == "light" else "dark")
        self.root = ctk.CTk()
        self.root.title(APP_NAME)
        self.root.geometry("300x430")
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self.root.configure(fg_color=THEMES[self.theme]["panel"])
        self.root.protocol("WM_DELETE_WINDOW", self.hide_panel)

        self._build()
        self._start_hotkeys()

    # ---------- интерфейс
    def _build(self):
        c = THEMES[self.theme]
        root = self.root
        self.header = ctk.CTkFrame(root, fg_color=c["header"], corner_radius=0, height=42)
        self.header.pack(fill="x")
        self.dot_lbl = ctk.CTkLabel(self.header, text="●", text_color=c["accent"],
                                    font=("Segoe UI", 16))
        self.dot_lbl.pack(side="left", padx=(12, 2))
        self.title_lbl = ctk.CTkLabel(self.header, text=APP_NAME, font=FONT_BIG,
                                      text_color=c["text"])
        self.title_lbl.pack(side="left")
        self.hide_btn = ctk.CTkButton(self.header, text="–", width=30, height=30,
            corner_radius=8, fg_color="transparent", hover_color=c["btn"],
            text_color=c["sub"], font=FONT, command=self.hide_panel)
        self.hide_btn.pack(side="right", padx=(0, 4))
        self.exit_btn = ctk.CTkButton(self.header, text="✕", width=30, height=30,
            corner_radius=8, fg_color="transparent", hover_color=c["red"],
            text_color=c["sub"], font=FONT, command=self.quit)
        self.exit_btn.pack(side="right", padx=4)

        self.header.bind("<Button-1>", self._hdr_press)
        self.header.bind("<B1-Motion>", self._hdr_move)
        self.dot_lbl.bind("<Button-1>", self._hdr_press)
        self.dot_lbl.bind("<B1-Motion>", self._hdr_move)
        self.title_lbl.bind("<Button-1>", self._hdr_press)
        self.title_lbl.bind("<B1-Motion>", self._hdr_move)

        self.main_frame = ctk.CTkFrame(root, fg_color="transparent")
        self.main_frame.pack(fill="both", expand=True, padx=14, pady=12)

        self.btn_shot_region = ctk.CTkButton(self.main_frame, text="Скриншот  области", height=44,
            font=FONT_BIG, corner_radius=10, fg_color=c["btn"], hover_color=c["btn_hover"],
            text_color=c["text"], command=self.shot_region)
        self.btn_shot_region.pack(fill="x", pady=4)
        self.btn_shot_screen = ctk.CTkButton(self.main_frame, text="Скриншот  экрана", height=44,
            font=FONT_BIG, corner_radius=10, fg_color=c["btn"], hover_color=c["btn_hover"],
            text_color=c["text"], command=self.shot_screen)
        self.btn_shot_screen.pack(fill="x", pady=4)
        self.btn_rec_region = ctk.CTkButton(self.main_frame, text="Запись  области", height=44,
            font=FONT_BIG, corner_radius=10, fg_color=c["btn"], hover_color=c["btn_hover"],
            text_color=c["text"], command=self.rec_region)
        self.btn_rec_region.pack(fill="x", pady=4)
        self.btn_rec_screen = ctk.CTkButton(self.main_frame, text="Запись  экрана", height=44,
            font=FONT_BIG, corner_radius=10, fg_color=c["btn"], hover_color=c["btn_hover"],
            text_color=c["text"], command=self.rec_screen)
        self.btn_rec_screen.pack(fill="x", pady=4)

        opts = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        opts.pack(fill="x", pady=(10, 2))
        ctk.CTkLabel(opts, text="Тема", font=FONT_SMALL, text_color=c["sub"]).pack(side="left")
        self.seg_theme = ctk.CTkSegmentedButton(opts, values=["Тёмная", "Светлая"], font=FONT_SMALL,
            selected_color=c["accent"], selected_hover_color=c["accent_hover"],
            unselected_color=c["seg_fg"], unselected_hover_color=c["seg_btn"],
            text_color=c["text"], fg_color=c["seg_fg"], height=26,
            command=self.switch_theme)
        self.seg_theme.set("Тёмная" if self.theme == "dark" else "Светлая")
        self.seg_theme.pack(side="left", padx=8)

        ctk.CTkLabel(opts, text="FPS", font=FONT_SMALL, text_color=c["sub"]).pack(side="left", padx=(4, 2))
        self.fps_menu = ctk.CTkOptionMenu(opts, values=["15", "24", "30", "60"], width=70,
            font=FONT_SMALL, fg_color=c["btn"], button_color=c["btn_hover"],
            button_hover_color=c["btn_hover"], text_color=c["text"],
            dropdown_fg_color=c["btn"], dropdown_text_color=c["text"],
            dropdown_hover_color=c["btn_hover"], command=self.set_fps)
        self.fps_menu.set(str(self.fps))
        self.fps_menu.pack(side="left")

        self.status = ctk.CTkLabel(self.main_frame, text="Готово · F8 — скрыть панель",
            font=FONT_SMALL, text_color=c["sub"])
        self.status.pack(side="bottom", pady=(6, 0))

        # индикатор записи
        self.rec_frame = ctk.CTkFrame(root, fg_color="transparent")
        rec_row = ctk.CTkFrame(self.rec_frame, fg_color="transparent")
        rec_row.pack(pady=24)
        self.rec_lbl = ctk.CTkLabel(rec_row, text="● REC 00:00", font=("Segoe UI", 20, "bold"),
            text_color=c["red"])
        self.rec_lbl.pack(side="left", padx=8)
        self.rec_stop = ctk.CTkButton(rec_row, text="Стоп", width=90, height=44, font=FONT_BIG,
            corner_radius=10, fg_color=c["red"], hover_color="#c03539",
            text_color="#ffffff", command=self.stop_recording)
        self.rec_stop.pack(side="left", padx=8)
        self.rec_hint = ctk.CTkLabel(self.rec_frame, text="F12 — стоп", font=FONT_SMALL,
            text_color=c["sub"])
        self.rec_hint.pack()

    def _apply_theme(self):
        c = THEMES[self.theme]
        ctk.set_appearance_mode("light" if self.theme == "light" else "dark")
        self.root.configure(fg_color=c["panel"])
        for wdg, key in ((self.header, "header"), (self.btn_shot_region, "btn"),
                         (self.btn_shot_screen, "btn"), (self.btn_rec_region, "btn"),
                         (self.btn_rec_screen, "btn")):
            wdg.configure(fg_color=c[key])
        for b in (self.btn_shot_region, self.btn_shot_screen, self.btn_rec_region, self.btn_rec_screen):
            b.configure(hover_color=c["btn_hover"], text_color=c["text"])
        self.dot_lbl.configure(text_color=c["accent"])
        self.title_lbl.configure(text_color=c["text"])
        self.hide_btn.configure(hover_color=c["btn"], text_color=c["sub"])
        self.exit_btn.configure(hover_color=c["red"], text_color=c["sub"])
        self.seg_theme.configure(selected_color=c["accent"], unselected_color=c["seg_fg"],
                                 text_color=c["text"], fg_color=c["seg_fg"])
        self.fps_menu.configure(fg_color=c["btn"], text_color=c["text"],
                                button_color=c["btn_hover"])
        self.status.configure(text_color=c["sub"])
        self.rec_lbl.configure(text_color=c["red"])
        self.rec_stop.configure(fg_color=c["red"])
        self.rec_hint.configure(text_color=c["sub"])

    # ---------- утилиты окна
    def _hdr_press(self, e):
        self._dx = self.root.winfo_pointerx() - self.root.winfo_x()
        self._dy = self.root.winfo_pointery() - self.root.winfo_y()

    def _hdr_move(self, e):
        self.root.geometry("+%d+%d" % (self.root.winfo_pointerx() - self._dx,
                                       self.root.winfo_pointery() - self._dy))

    def hide_panel(self):
        self.root.withdraw()
        self.status.configure(text="Скрыто · F8 — вернуть панель")

    def show_panel(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def quit(self):
        self._stop_evt.set()
        try:
            self._listener.stop()
        except Exception:
            pass
        self.root.destroy()
        os._exit(0)

    def set_fps(self, val):
        self.fps = int(val)
        self.cfg["fps"] = self.fps
        save_cfg(self.cfg)

    def switch_theme(self, val):
        self.theme = "dark" if val == "Тёмная" else "light"
        self.cfg["theme"] = self.theme
        save_cfg(self.cfg)
        self._apply_theme()

    def set_status(self, text):
        self.status.configure(text=text)

    # ---------- горячие клавиши
    def _start_hotkeys(self):
        try:
            self._listener = pkb.Listener(on_press=self._on_key)
            self._listener.daemon = True
            self._listener.start()
        except Exception:
            self._listener = None

    def _on_key(self, key):
        acts = {pkb.Key.f8: self.toggle_panel, pkb.Key.f9: self.rec_region,
                pkb.Key.f10: self.shot_region, pkb.Key.f11: self.shot_screen,
                pkb.Key.f12: self.stop_recording}
        fn = acts.get(key)
        if fn:
            self.root.after(0, lambda: self._safe(fn))

    def toggle_panel(self):
        if self.root.state() == "withdrawn":
            self.show_panel()
        else:
            self.hide_panel()

    def _safe(self, fn):
        try:
            fn()
        except Exception:
            _log_crash(traceback.format_exc())

    # ---------- скриншоты
    def shot_region(self):
        if self.recording:
            return
        self.set_status("Выделите область…")
        sel = RegionSelector(self.root, THEMES[self.theme]["accent"])
        res = sel.wait()
        if res is None:
            self.set_status("Готово")
            return
        img, rect = res
        self._editor = Editor(self, img)
        self.set_status("Готово")

    def shot_screen(self):
        if self.recording:
            return
        with mss.mss() as sct:
            mon = sct.monitors[1]
            raw = np.array(sct.grab(mon))
        rgb = np.ascontiguousarray(raw[:, :, :3])
        self._editor = Editor(self, Image.fromarray(rgb))
        self.set_status("Готово")

    # ---------- запись
    def rec_region(self):
        if self.recording:
            return
        self.set_status("Выделите область записи…")
        sel = RegionSelector(self.root, THEMES[self.theme]["accent"])
        res = sel.wait()
        if res is None:
            self.set_status("Готово")
            return
        _, rect = res
        self._begin_rec(rect)

    def rec_screen(self):
        if self.recording:
            return
        with mss.mss() as sct:
            mon = sct.monitors[1]
            rect = (mon["left"], mon["top"], mon["width"], mon["height"])
        self._begin_rec(rect)

    def _begin_rec(self, rect):
        left, top, width, height = rect
        width, height = max(2, width // 2 * 2), max(2, height // 2 * 2)
        path = os.path.join(save_dir(), ts_name("Recording", "mp4"))
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(path, fourcc, self.fps, (width, height))
        if not writer.isOpened():
            path = os.path.join(save_dir(), ts_name("Recording", "avi"))
            writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"XVID"), self.fps, (width, height))
        if not writer.isOpened():
            messagebox.showerror(APP_NAME, "Не удалось открыть видеофайл для записи.")
            return
        self._stop_evt = threading.Event()
        self._rec_path = path
        self._rec_t0 = time.time()
        self._rec_thread = threading.Thread(target=self._rec_loop,
            args=(writer, left, top, width, height), daemon=True)
        self.recording = True
        self._rec_thread.start()
        self.main_frame.pack_forget()
        self.rec_frame.pack(fill="both", expand=True)
        self._tick_rec()
        self.set_status("Идёт запись…")

    def _rec_loop(self, writer, left, top, width, height):
        interval = 1.0 / max(1, self.fps)
        with mss.mss() as sct:
            region = {"left": left, "top": top, "width": width, "height": height}
            while not self._stop_evt.is_set():
                t0 = time.perf_counter()
                try:
                    raw = np.array(sct.grab(region))
                    frame = cv2.cvtColor(raw[:, :, :3], cv2.COLOR_RGB2BGR)
                    writer.write(frame)
                except Exception:
                    break
                dt = interval - (time.perf_counter() - t0)
                if dt > 0:
                    time.sleep(dt)
        writer.release()

    def _tick_rec(self):
        if not self.recording:
            return
        secs = int(time.time() - self._rec_t0)
        self.rec_lbl.configure(text="● REC %02d:%02d" % (secs // 60, secs % 60))
        self.root.after(250, self._tick_rec)

    def stop_recording(self):
        if not self.recording:
            return
        self._stop_evt.set()
        self.root.after(300, self._finish_rec)

    def _finish_rec(self):
        th = self._rec_thread
        if th is not None and th.is_alive():
            self.root.after(200, self._finish_rec)
            return
        self.recording = False
        self.rec_frame.pack_forget()
        self.main_frame.pack(fill="both", expand=True, padx=14, pady=12)
        self.set_status("Готово")
        messagebox.showinfo(APP_NAME, "Видео сохранено:\n%s" % self._rec_path)

    # ---------- запуск
    def run(self):
        self.root.mainloop()


def main():
    app = ScreenCraftApp()
    app.run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        err = traceback.format_exc()
        _log_crash(err)
        try:
            import tkinter.messagebox as mb
            mb.showerror(APP_NAME + " — ошибка запуска", err)
        except Exception:
            pass
        sys.exit(1)
