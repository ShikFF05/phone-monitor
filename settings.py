"""Phone Monitor — красивая программа настроек на ПК.

Запуск: «PhoneMonitor Settings.exe» (или python settings.py для разработки).
Всё хранится в config.json; тема и UI-настройки дополнительно
пишутся в web/theme.css и web/settings.js — сервер перезапускать не надо.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import threading
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

import ttkbootstrap as tb

from server.paths import RES_DIR, USER_DIR

# В собранном exe конфиг и веб-файлы лежат рядом с exe (USER_DIR),
# а иконка и шаблоны — внутри бандла (RES_DIR).
BASE = USER_DIR
CONFIG = BASE / "config.json"
BACKUP = BASE / "config.json.bak"
ICON = RES_DIR / "settings.ico"
WEB = USER_DIR / "web"
THEME_CSS = WEB / "theme.css"
SETTINGS_JS = WEB / "settings.js"
TYPES = ("exe", "shell", "url")

# Закреплённый раздел на 4 программы — правится на отдельной вкладке.
QUICK_ID = "quick"
QUICK_NAME = "Быстрый доступ"
QUICK_EMOJI = "⚡"
QUICK_SLOTS = 4

THEME_KEYS = ("bg", "card", "card2", "line", "text", "muted", "accent", "accent2", "danger")

PRESETS = {
    "Тёмная": {
        "bg": "#0b0f14", "card": "#131a23", "card2": "#182130", "line": "#1f2a3a",
        "text": "#e8f0ff", "muted": "#8b9bb4", "accent": "#4ade80", "accent2": "#38bdf8",
        "danger": "#f87171", "radius": 16, "emoji": "🌙",
    },
    "Светлая": {
        "bg": "#e9eef5", "card": "#ffffff", "card2": "#f4f7fb", "line": "#cfd8e3",
        "text": "#152033", "muted": "#5c6a7d", "accent": "#0f9d58", "accent2": "#0284c7",
        "danger": "#dc2626", "radius": 16, "emoji": "☀️",
    },
    "Неон": {
        "bg": "#070b12", "card": "#101a22", "card2": "#14242e", "line": "#1d3b45",
        "text": "#e6fbff", "muted": "#7fa4ad", "accent": "#22d3ee", "accent2": "#a3e635",
        "danger": "#fb7185", "radius": 12, "emoji": "⚡",
    },
    "Фиолет": {
        "bg": "#0c0916", "card": "#181329", "card2": "#211a37", "line": "#352a52",
        "text": "#f2ebff", "muted": "#a094bd", "accent": "#c084fc", "accent2": "#60a5fa",
        "danger": "#fb7185", "radius": 20, "emoji": "💜",
    },
    "Огонь": {
        "bg": "#100b08", "card": "#1e1611", "card2": "#2a1c14", "line": "#49301f",
        "text": "#fff3e6", "muted": "#b99a80", "accent": "#fb923c", "accent2": "#facc15",
        "danger": "#ef4444", "radius": 14, "emoji": "🔥",
    },
}

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_SMALL = ("Segoe UI", 9)
FONT_TITLE = ("Segoe UI", 18, "bold")


def load_config() -> dict:
    cfg: dict = {}
    if CONFIG.exists():
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        except Exception as e:
            messagebox.showerror("Phone Monitor", f"Не могу прочитать config.json:\n{e}")
    theme = dict(PRESETS["Тёмная"])
    theme.update(cfg.get("theme") or {})
    cfg["theme"] = theme
    cfg["ui"] = {"idle_seconds": 10, "quick_apps": 4, **(cfg.get("ui") or {})}
    cfg.setdefault("port", 8765)
    cfg.setdefault("adb_path", str(USER_DIR / "tools" / "adb.exe"))
    cats = []
    for c in cfg.get("categories", []) or []:
        if not isinstance(c, dict):
            continue
        cats.append({
            "id": str(c.get("id") or ""),
            "name": str(c.get("name") or ""),
            "emoji": str(c.get("emoji") or "📁"),
            "apps": [str(i) for i in (c.get("apps") or [])],
        })
    # «Быстрый доступ» всегда первый и всегда ровно на 4 слота
    quick = next((c for c in cats if c["id"] == QUICK_ID), None)
    if quick is None:
        quick = {
            "id": QUICK_ID, "name": QUICK_NAME, "emoji": QUICK_EMOJI,
            "apps": [a.get("id") for a in (cfg.get("apps") or []) if a.get("id")][:QUICK_SLOTS],
        }
    else:
        quick["name"] = QUICK_NAME
        quick["emoji"] = QUICK_EMOJI
        quick["apps"] = [str(i) for i in quick["apps"]][:QUICK_SLOTS]
        cats.remove(quick)
    cats.insert(0, quick)
    cfg["categories"] = cats
    return cfg


def make_id(apps: list[dict], name: str) -> str:
    # Кириллические названия тоже дают нормальный id (как на сервере).
    base = "".join(c.lower() if (c.isalnum() or c in "_-") else "-" for c in name).strip("-")
    base = re.sub(r"-+", "-", base)
    if not base:
        base = f"app{len(apps) + 1}"
    candidate, i = base, 2
    ids = {a.get("id") for a in apps}
    while candidate in ids:
        candidate = f"{base}-{i}"
        i += 1
    return candidate


def write_generated(cfg: dict) -> None:
    """Пишет файлы, которые подхватывает приложение без пересборки APK."""
    default_theme = PRESETS["Тёмная"]
    t = {**default_theme, **(cfg.get("theme") or {})}
    lines = [":root{"]
    for key in THEME_KEYS:
        lines.append(f"  --{key}:{t[key]};")
    lines.append(f"  --radius:{int(t.get('radius', default_theme['radius']))}px;")
    lines.append("}")
    THEME_CSS.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ui = cfg.get("ui") or {}
    data = {"idle_seconds": int(ui.get("idle_seconds", 10)),
            "quick_apps": int(ui.get("quick_apps", 4))}
    SETTINGS_JS.write_text(
        "/* создано settings.py — не редактируй руками */\n"
        "window.PM_SETTINGS = " + json.dumps(data, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )


class Editor(tb.Window):
    def __init__(self) -> None:
        super().__init__(themename="darkly")
        self.title("Phone Monitor — Настройки")
        self.geometry("980x640")
        self.minsize(880, 560)
        if ICON.exists():
            try:
                self.iconbitmap(str(ICON))
            except tk.TclError:
                pass

        self.cfg = load_config()
        self.apps: list[dict] = [dict(a) for a in self.cfg.get("apps", [])]
        self.categories: list[dict] = [
            {**c, "apps": list(c.get("apps") or [])}
            for c in self.cfg.get("categories", [])
        ]
        self.selected: int | None = None
        self.new_mode = True
        self.cat_selected: int | None = None
        self.cat_new_mode = True

        self._build_header()
        self._build_body()
        self._build_footer()

        self.refresh_tree()
        self.refresh_cat_tree()
        self.clear_form()
        self.bind("<Control-s>", lambda _e: self.save_all())
        self.bind("<Delete>", lambda _e: self.delete_app())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    # ---------- каркас окна ----------
    def _build_header(self) -> None:
        head = tb.Frame(self, padding=(18, 12), bootstyle="dark")
        head.pack(fill="x", side="top")
        tb.Label(head, text="PHONE MONITOR", font=FONT_TITLE,
                 bootstyle="light").pack(side="left")
        tb.Label(head, text="   /  настройки", font=FONT,
                 bootstyle="secondary").pack(side="left", pady=(7, 0))
        tb.Label(head, text="всё настраивается тут — телефон подхватит сам",
                 font=FONT_SMALL, bootstyle="secondary").pack(side="right", pady=(8, 0))

    def _build_body(self) -> None:
        body = tb.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        self.book = tb.Notebook(body, bootstyle="dark")
        self.book.pack(fill="both", expand=True)
        self.book.add(self._build_programs(), text="  Программы  ")
        self.book.add(self._build_quick(), text="  ⚡ Быстрый доступ  ")
        self.book.add(self._build_categories(), text="  Категории  ")
        self.book.add(self._build_theme(), text="  Тема  ")
        self.book.add(self._build_common(), text="  Подключение и экран  ")

    def _build_footer(self) -> None:
        foot = tb.Frame(self, padding=(12, 10), bootstyle="dark")
        foot.pack(fill="x", side="bottom")
        self.status = tk.StringVar(
            value=f"Программ: {len(self.apps)}   •   Разделов: {max(0, len(self.categories) - 1)}   •   Ctrl+S — сохранить")
        tb.Label(foot, textvariable=self.status, font=FONT_SMALL,
                 bootstyle="secondary").pack(side="left")
        tb.Button(foot, text="💾 Сохранить всё", bootstyle="success",
                  command=self.save_all).pack(side="right")
        tb.Button(foot, text="↺ Сброс", bootstyle="warning-outline",
                  command=self.reset_all).pack(side="right", padx=6)
        tb.Button(foot, text="📄 config.json", bootstyle="secondary-outline",
                  command=self.open_config).pack(side="right", padx=6)

    # ---------- вкладка «Программы» ----------
    def _build_programs(self) -> tb.Frame:
        f = tb.Frame(self.book, padding=12)
        f.columnconfigure(0, weight=3)
        f.columnconfigure(1, weight=2)
        f.rowconfigure(0, weight=1)

        left = tb.LabelFrame(f, text="Программы на телефоне", padding=10,
                             bootstyle="secondary")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        find = tb.Frame(left)
        find.grid(row=0, column=0, columnspan=2, sticky="ew")
        tb.Label(find, text="🔎", font=FONT).pack(side="left")
        self.search = tk.StringVar()
        tb.Entry(find, textvariable=self.search, font=FONT).pack(
            side="left", fill="x", expand=True, padx=(6, 0))
        self.search.trace_add("write", lambda *_a: self.refresh_tree())

        wrap = tb.Frame(left)
        wrap.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.tree = tb.Treeview(
            wrap, columns=("num", "name", "type", "path"), show="headings",
            selectmode="browse", bootstyle="dark",
        )
        for col, text, width in (("num", "№", 40), ("name", "Название", 140),
                                 ("type", "Тип", 65), ("path", "Путь / ссылка", 250)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor="w", stretch=(col == "path"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = tb.Scrollbar(wrap, command=self.tree.yview, bootstyle="dark")
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        bar = tb.Frame(left)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        tb.Button(bar, text="➕ Добавить", bootstyle="primary",
                  command=self.new_app).pack(side="left")
        tb.Button(bar, text="✏️", width=3, bootstyle="secondary-outline",
                  command=self.edit_selected).pack(side="left", padx=4)
        tb.Button(bar, text="🗑️", width=3, bootstyle="danger-outline",
                  command=self.delete_app).pack(side="left")
        tb.Button(bar, text="🔍 Сканировать ПК", bootstyle="info-outline",
                  command=self.scan_apps).pack(side="left", padx=(8, 0))
        tb.Label(bar, text="   порядок:", font=FONT_SMALL,
                 bootstyle="secondary").pack(side="left", padx=(10, 4))
        tb.Button(bar, text="↑", width=3, bootstyle="secondary-outline",
                  command=lambda: self.move(-1)).pack(side="left", padx=2)
        tb.Button(bar, text="↓", width=3, bootstyle="secondary-outline",
                  command=lambda: self.move(1)).pack(side="left", padx=2)

        right = tb.LabelFrame(f, text="Редактор программы", padding=12,
                              bootstyle="secondary")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(1, weight=1)

        rows = [
            ("Название", "name", None),
            ("Тип", "kind", None),
            ("Путь / ссылка", "path", self.pick_exe),
            ("Иконка из .exe", "icon_path", self.pick_icon),
            ("Эмодзи (запасная иконка)", "icon", None),
            ("ID", "aid", None),
        ]
        for i, (label, attr, picker) in enumerate(rows):
            r = i * 2
            tb.Label(right, text=label, font=FONT).grid(row=r, column=0, sticky="w", pady=4)
            var = tk.StringVar()
            setattr(self, attr, var)
            if attr == "kind":
                w = tb.Combobox(right, textvariable=var, values=TYPES,
                                state="readonly", font=FONT, width=12)
                w.grid(row=r, column=1, sticky="w", pady=4)
            else:
                w = tb.Entry(right, textvariable=var, font=FONT)
                w.grid(row=r, column=1, sticky="ew", pady=4)
            if picker:
                tb.Button(right, text="Обзор…", bootstyle="secondary-outline",
                          command=picker).grid(row=r + 1, column=1, sticky="e", pady=(0, 4))

        self.name.trace_add("write", lambda *_a: self.update_preview())
        self.icon.trace_add("write", lambda *_a: self.update_preview())

        self.preview = tk.Label(
            right, text="🔲 Новая программа", font=FONT_B, anchor="w",
            padx=12, pady=10, bg=self.cfg["theme"]["card"],
            fg=self.cfg["theme"]["text"],
        )
        self.preview.grid(row=len(rows) * 2, column=0, columnspan=2,
                          sticky="ew", pady=(14, 0))

        tb.Label(right, text="Первые 4 — быстрые кнопки на главном экране",
                 font=FONT_SMALL, bootstyle="secondary").grid(
                     row=len(rows) * 2 + 1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        return f

    # ---------- вкладка «Быстрый доступ» ----------
    def _build_quick(self) -> tb.Frame:
        f = tb.Frame(self.book, padding=16)
        tb.Label(f, text="⚡ Быстрый доступ", font=FONT_TITLE,
                 bootstyle="light").pack(anchor="w")
        tb.Label(f, text="4 кнопки на главном экране телефона. Выбери программы — менять можно в любой момент.",
                 font=FONT_SMALL, bootstyle="secondary").pack(anchor="w", pady=(4, 16))

        self.quick_vars: list[tk.StringVar] = []
        self.quick_combos: list[tb.Combobox] = []
        for i in range(QUICK_SLOTS):
            row = tb.Frame(f, padding=(0, 6))
            row.pack(fill="x")
            tb.Label(row, text=f"Слот {i + 1}", font=FONT_B, width=10).pack(side="left")
            var = tk.StringVar()
            combo = tb.Combobox(row, textvariable=var, state="readonly", font=FONT)
            combo.pack(side="left", fill="x", expand=True, padx=(8, 6))
            tb.Button(row, text="✕", width=3, bootstyle="secondary-outline",
                      command=lambda v=var: v.set("— пусто —")).pack(side="left")
            self.quick_vars.append(var)
            self.quick_combos.append(combo)

        tb.Button(f, text="📄 Все программы", bootstyle="secondary-outline",
                  command=lambda: self.book.select(0)).pack(anchor="w", pady=(18, 0))
        self.refresh_quick()
        return f

    def refresh_quick(self) -> None:
        if not hasattr(self, "quick_vars"):
            return
        labels = ["— пусто —"]
        label_by_id: dict[str, str] = {}
        used: set[str] = set()
        for a in self.apps:
            aid = a.get("id", "")
            label = a.get("name") or aid
            if label in used:
                label = f"{label} ({aid})"
            used.add(label)
            label_by_id[aid] = label
            labels.append(label)
        self.quick_label_to_id = {v: k for k, v in label_by_id.items()}
        for combo in self.quick_combos:
            combo.configure(values=labels)

        quick = self.categories[0] if self.categories and self.categories[0].get("id") == QUICK_ID else None
        ids = list(quick.get("apps") or []) if quick else []
        for i, var in enumerate(self.quick_vars):
            var.set(label_by_id.get(ids[i] if i < len(ids) else "", "— пусто —"))

    def apply_quick(self) -> None:
        if not hasattr(self, "quick_vars"):
            return
        ids: list[str] = []
        for var in self.quick_vars:
            aid = self.quick_label_to_id.get(var.get(), "")
            if aid and aid not in ids:
                ids.append(aid)
        if not self.categories or self.categories[0].get("id") != QUICK_ID:
            self.categories.insert(0, {"id": QUICK_ID, "name": QUICK_NAME,
                                       "emoji": QUICK_EMOJI, "apps": []})
        self.categories[0].update({
            "id": QUICK_ID, "name": QUICK_NAME, "emoji": QUICK_EMOJI,
            "apps": ids[:QUICK_SLOTS],
        })

    # ---------- вкладка «Категории» ----------
    def _build_categories(self) -> tb.Frame:
        f = tb.Frame(self.book, padding=12)
        f.columnconfigure(0, weight=3)
        f.columnconfigure(1, weight=2)
        f.rowconfigure(0, weight=1)

        left = tb.LabelFrame(f, text="Разделы на телефоне", padding=10,
                             bootstyle="secondary")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        find = tb.Frame(left)
        find.grid(row=0, column=0, columnspan=2, sticky="ew")
        tb.Label(find, text="🔎", font=FONT).pack(side="left")
        self.cat_search = tk.StringVar()
        tb.Entry(find, textvariable=self.cat_search, font=FONT).pack(
            side="left", fill="x", expand=True, padx=(6, 0))
        self.cat_search.trace_add("write", lambda *_a: self.refresh_cat_tree())

        wrap = tb.Frame(left)
        wrap.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        self.cat_tree = tb.Treeview(
            wrap, columns=("num", "name", "emoji", "count"), show="headings",
            selectmode="browse", bootstyle="dark",
        )
        for col, text, width in (("num", "№", 40), ("name", "Раздел", 170),
                                 ("emoji", "Иконка", 60), ("count", "Прог", 55)):
            self.cat_tree.heading(col, text=text)
            self.cat_tree.column(col, width=width, anchor="w", stretch=(col == "name"))
        self.cat_tree.grid(row=0, column=0, sticky="nsew")
        csb = tb.Scrollbar(wrap, command=self.cat_tree.yview, bootstyle="dark")
        csb.grid(row=0, column=1, sticky="ns")
        self.cat_tree.configure(yscrollcommand=csb.set)
        self.cat_tree.bind("<<TreeviewSelect>>", self.on_cat_select)

        bar = tb.Frame(left)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        tb.Button(bar, text="➕ Раздел", bootstyle="primary",
                  command=self.new_cat).pack(side="left")
        tb.Button(bar, text="✏️", width=3, bootstyle="secondary-outline",
                  command=self.edit_selected_cat).pack(side="left", padx=4)
        tb.Button(bar, text="🗑️", width=3, bootstyle="danger-outline",
                  command=self.delete_cat).pack(side="left")
        tb.Label(bar, text="   порядок:", font=FONT_SMALL,
                 bootstyle="secondary").pack(side="left", padx=(10, 4))
        tb.Button(bar, text="↑", width=3, bootstyle="secondary-outline",
                  command=lambda: self.move_cat(-1)).pack(side="left", padx=2)
        tb.Button(bar, text="↓", width=3, bootstyle="secondary-outline",
                  command=lambda: self.move_cat(1)).pack(side="left", padx=2)

        right = tb.LabelFrame(f, text="Редактор раздела", padding=12,
                              bootstyle="secondary")
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(1, weight=1)
        right.rowconfigure(5, weight=1)

        self.cat_name = tk.StringVar()
        self.cat_emoji = tk.StringVar(value="📁")
        self.cat_cid = tk.StringVar()
        for i, (label, var) in enumerate((
            ("Название", self.cat_name),
            ("Эмодзи", self.cat_emoji),
            ("ID", self.cat_cid),
        )):
            tb.Label(right, text=label, font=FONT).grid(
                row=i, column=0, sticky="w", pady=4)
            tb.Entry(right, textvariable=var, font=FONT).grid(
                row=i, column=1, sticky="ew", pady=4)

        emo = tb.Frame(right)
        emo.grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 6))
        for e in ("🎮", "💼", "📱", "🎵", "🔧", "📚", "🍿"):
            tb.Button(emo, text=e, width=3, bootstyle="secondary-outline",
                      command=lambda x=e: self.cat_emoji.set(x)).pack(side="left", padx=2)

        tb.Label(right, text="Программы в разделе", font=FONT_B).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 4))
        self.cat_checks = tb.ScrolledFrame(right, height=170, bootstyle="dark")
        self.cat_checks.grid(row=5, column=0, columnspan=2, sticky="nsew")
        self.cat_app_vars: dict[str, tk.BooleanVar] = {}
        self.rebuild_cat_app_checks()
        return f

    def rebuild_cat_app_checks(self, chosen: set[str] | None = None) -> None:
        if not hasattr(self, "cat_checks"):
            return
        # сохраняем текущие галочки, иначе правка программы стирает выбор
        if chosen is None:
            chosen = {aid for aid, var in getattr(self, "cat_app_vars", {}).items()
                      if var.get()}
        for w in list(self.cat_checks.winfo_children()):
            w.destroy()
        self.cat_app_vars = {}
        for i, a in enumerate(self.apps):
            aid = a.get("id", "")
            var = tk.BooleanVar(value=aid in chosen)
            self.cat_app_vars[aid] = var
            tb.Checkbutton(
                self.cat_checks, text=a.get("name", aid), variable=var,
                bootstyle="success-round-toggle",
            ).grid(row=i // 2, column=i % 2, sticky="w", padx=4, pady=3)
        self.cat_checks.columnconfigure(0, weight=1)
        self.cat_checks.columnconfigure(1, weight=1)

    def refresh_cat_tree(self) -> None:
        q = (self.cat_search.get() if hasattr(self, "cat_search") else "").strip().lower()
        self.cat_tree.delete(*self.cat_tree.get_children())
        for i, c in enumerate(self.categories):
            if c.get("id") == QUICK_ID:   # им управляет отдельная вкладка
                continue
            hay = f"{c.get('name','')} {c.get('emoji','')}".lower()
            if q and q not in hay:
                continue
            self.cat_tree.insert("", "end", iid=str(i), values=(
                i + 1, c.get("name", ""), c.get("emoji", "📁"), len(c.get("apps") or [])))
            if self.cat_selected == i:
                self.cat_tree.selection_set(str(i))
        if self.cat_selected is not None and self.cat_tree.exists(str(self.cat_selected)):
            self.cat_tree.see(str(self.cat_selected))

    def on_cat_select(self, _ev=None) -> None:
        sel = self.cat_tree.selection()
        if not sel:
            return
        self.cat_selected = int(sel[0])
        self.cat_new_mode = False
        c = self.categories[self.cat_selected]
        self.cat_name.set(c.get("name", ""))
        self.cat_emoji.set(c.get("emoji", "📁"))
        self.cat_cid.set(c.get("id", ""))
        chosen = set(c.get("apps") or [])
        for aid, var in self.cat_app_vars.items():
            var.set(aid in chosen)

    def edit_selected_cat(self) -> None:
        if not self.cat_tree.selection():
            messagebox.showinfo("Phone Monitor", "Выбери раздел в списке.")
            return
        self.on_cat_select()

    def clear_cat_form(self) -> None:
        self.cat_selected = None
        self.cat_new_mode = True
        self.cat_name.set("")
        self.cat_emoji.set("📁")
        self.cat_cid.set("")
        for var in self.cat_app_vars.values():
            var.set(False)
        sel = self.cat_tree.selection()
        if sel:
            self.cat_tree.selection_remove(*sel)

    def new_cat(self) -> None:
        self.clear_cat_form()
        self.status.set("Новый раздел — задай имя и отметь программы")
        self.book.select(2)

    @staticmethod
    def _new_cat_id(categories: list[dict]) -> str:
        ids = {c.get("id") for c in categories}
        n = len(categories) + 1
        while f"cat-{n}" in ids:
            n += 1
        return f"cat-{n}"

    def apply_cat_form(self, quiet: bool = False) -> bool:
        name = self.cat_name.get().strip()
        if not name:
            if not quiet:
                messagebox.showwarning("Phone Monitor", "Введи название раздела.")
            return False
        chosen = [aid for aid, var in self.cat_app_vars.items() if var.get()]
        old_id = (self.categories[self.cat_selected].get("id", "")
                  if not self.cat_new_mode and self.cat_selected is not None else "")
        cat = {
            "id": self.cat_cid.get().strip() or old_id or self._new_cat_id(self.categories),
            "name": name,
            "emoji": self.cat_emoji.get().strip() or "📁",
            "apps": chosen,
        }
        if self.cat_new_mode or self.cat_selected is None:
            self.categories.append(cat)
            idx = len(self.categories) - 1
        else:
            self.categories[self.cat_selected] = cat
            idx = self.cat_selected
        self.cat_selected = idx
        self.cat_new_mode = False
        self.cat_cid.set(cat["id"])
        self.refresh_cat_tree()
        self.status.set(f"Разделов: {max(0, len(self.categories) - 1)}")
        return True

    def delete_cat(self) -> None:
        sel = self.cat_tree.selection()
        if not sel:
            messagebox.showinfo("Phone Monitor", "Выбери раздел в списке.")
            return
        idx = int(sel[0])
        if self.categories[idx].get("id") == QUICK_ID:
            messagebox.showinfo("Phone Monitor", "«Быстрый доступ» удалить нельзя — он зарезервирован.\n"
                                                 "Меняй программы на вкладке ⚡.")
            return
        if not messagebox.askyesno(
                "Phone Monitor", f"Удалить раздел «{self.categories[idx].get('name', '')}»?"):
            return
        del self.categories[idx]
        self.clear_cat_form()
        self.refresh_cat_tree()

    def move_cat(self, delta: int) -> None:
        sel = self.cat_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        j = idx + delta
        if j < 0 or j >= len(self.categories) or j == 0:  # быстрый доступ всегда первый
            return
        self.categories[idx], self.categories[j] = self.categories[j], self.categories[idx]
        self.cat_selected = j
        self.refresh_cat_tree()

    def refresh_tree(self) -> None:
        q = (self.search.get() if hasattr(self, "search") else "").strip().lower()
        self.tree.delete(*self.tree.get_children())
        for i, a in enumerate(self.apps):
            hay = f"{a.get('name','')} {a.get('type','')} {a.get('path','')}".lower()
            if q and q not in hay:
                continue
            self.tree.insert("", "end", iid=str(i), values=(
                i + 1, a.get("name", ""), a.get("type", "exe"), a.get("path", "")))
            if self.selected == i:
                self.tree.selection_set(str(i))
        if self.selected is not None and self.tree.exists(str(self.selected)):
            self.tree.see(str(self.selected))

    def on_select(self, _ev=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        self.selected = int(sel[0])
        self.new_mode = False
        a = self.apps[self.selected]
        self.name.set(a.get("name", ""))
        self.kind.set(a.get("type", "exe"))
        self.path.set(a.get("path", ""))
        self.icon_path.set(a.get("icon_path", ""))
        self.icon.set(a.get("icon", ""))
        self.aid.set(a.get("id", ""))

    def edit_selected(self) -> None:
        if not self.tree.selection():
            messagebox.showinfo("Phone Monitor", "Выбери программу в списке.")
            return
        self.on_select()

    def clear_form(self) -> None:
        self.selected = None
        self.new_mode = True
        for var in (self.name, self.path, self.icon_path, self.icon, self.aid):
            var.set("")
        self.kind.set("exe")
        sel = self.tree.selection()
        if sel:
            self.tree.selection_remove(*sel)

    def new_app(self) -> None:
        self.clear_form()
        self.status.set("Новая программа — заполни поля и нажми «Сохранить всё»")
        self.book.select(0)

    def apply_form(self, quiet: bool = False) -> bool:
        name = self.name.get().strip()
        kind = self.kind.get()
        path = self.path.get().strip()
        if not name or not path:
            if not quiet:
                messagebox.showwarning("Phone Monitor", "Нужны название и путь.")
            return False
        if kind == "exe" and not os.path.exists(os.path.expandvars(path)):
            if not quiet and not messagebox.askyesno(
                    "Phone Monitor", "Файл .exe не найден. Всё равно сохранить?"):
                return False
        old_id = (self.apps[self.selected].get("id", "")
                  if not self.new_mode and self.selected is not None else "")
        app = {
            "id": self.aid.get().strip() or old_id or make_id(self.apps, name),
            "name": name,
            "icon": self.icon.get().strip() or "🔲",
            "type": kind,
            "path": path,
        }
        if self.icon_path.get().strip():
            app["icon_path"] = self.icon_path.get().strip()
        if self.new_mode or self.selected is None:
            self.apps.append(app)
            idx = len(self.apps) - 1
        else:
            self.apps[self.selected] = app
            idx = self.selected
        # если поменяли ID программы — чиним ссылки в категориях и в галочках
        changed_id = bool(old_id and old_id != app["id"])
        if changed_id:
            for c in self.categories:
                c["apps"] = [app["id"] if i == old_id else i for i in (c.get("apps") or [])]
        self.selected = idx
        self.new_mode = False
        self.aid.set(app["id"])
        self.refresh_tree()
        if changed_id:
            chosen = (set(self.categories[self.cat_selected].get("apps") or [])
                      if self.cat_selected is not None
                      and self.cat_selected < len(self.categories) else set())
            self.rebuild_cat_app_checks(chosen)
        if changed_id:
            self.refresh_quick()
        self.status.set(f"Программ в списке: {len(self.apps)}")
        return True

    def delete_app(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Phone Monitor", "Выбери программу в списке.")
            return
        idx = int(sel[0])
        if not messagebox.askyesno(
                "Phone Monitor", f"Удалить «{self.apps[idx].get('name', '')}»?"):
            return
        gone = self.apps[idx].get("id", "")
        del self.apps[idx]
        for c in self.categories:
            c["apps"] = [i for i in (c.get("apps") or []) if i != gone]
        self.clear_form()
        self.refresh_tree()
        self.rebuild_cat_app_checks()
        self.refresh_quick()
        self.refresh_cat_tree()
        self.status.set("Удалено. Не забудь сохранить.")

    def move(self, delta: int) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        j = idx + delta
        if j < 0 or j >= len(self.apps):
            return
        self.apps[idx], self.apps[j] = self.apps[j], self.apps[idx]
        self.selected = j
        self.refresh_tree()

    # ---------- сканирование установленных программ ----------
    def scan_apps(self) -> None:
        """Сканируем в фоне, чтобы окно настроек не зависало."""
        self.status.set("🔍 Сканирую установленные программы…")
        self.update_idletasks()
        q: queue.Queue = queue.Queue()

        def work() -> None:
            try:
                from server.scanner import scan_installed
                q.put((scan_installed(), None))
            except Exception as e:
                q.put(([], str(e)))

        threading.Thread(target=work, daemon=True).start()
        self._poll_scan(q)

    def _poll_scan(self, q: queue.Queue) -> None:
        try:
            items, err = q.get_nowait()
        except queue.Empty:
            self.after(150, lambda: self._poll_scan(q))
            return
        if err:
            messagebox.showerror("Phone Monitor", f"Сканирование не удалось:\n{err}")
            self.status.set("Сканирование не удалось")
            return
        self._show_scan_dialog(items or [])

    def _show_scan_dialog(self, items: list[dict]) -> None:
        if not items:
            messagebox.showinfo("Phone Monitor", "Ничего не нашёл — добавь программу вручную.")
            return

        win = tb.Toplevel(title="Найденные программы", size=(820, 540),
                          transient=self)
        win.grab_set()
        known = {os.path.normcase(a.get("path", "")) for a in self.apps}

        top = tb.Frame(win, padding=10)
        top.pack(fill="x")
        tb.Label(top, text=f"Найдено: {len(items)}. Выбери нужные (Ctrl / Shift — несколько)",
                 font=FONT).pack(side="left")
        search = tk.StringVar()
        tb.Entry(top, textvariable=search, font=FONT, width=22).pack(side="right")

        wrap = tb.Frame(win, padding=(10, 0))
        wrap.pack(fill="both", expand=True)
        tree = tb.Treeview(wrap, columns=("name", "path", "src"), show="headings",
                           selectmode="extended", bootstyle="dark")
        for col, text, width in (("name", "Название", 250), ("path", "Путь", 440),
                                 ("src", "Откуда", 90)):
            tree.heading(col, text=text)
            tree.column(col, width=width, anchor="w", stretch=(col == "path"))
        sb = tb.Scrollbar(wrap, command=tree.yview, bootstyle="dark")
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=sb.set)
        shown: dict[str, dict] = {}

        def redraw() -> None:
            tree.delete(*tree.get_children())
            shown.clear()
            q = search.get().strip().lower()
            for item in items:
                hay = f"{item['name']} {item['path']}".lower()
                if q and q not in hay:
                    continue
                iid = f"r{len(shown)}"
                shown[iid] = item
                mark = "уже есть" if os.path.normcase(item["path"]) in known else item["source"]
                tree.insert("", "end", iid=iid,
                            values=(item["name"], item["path"], mark))

        search.trace_add("write", lambda *_a: redraw())
        redraw()

        bottom = tb.Frame(win, padding=10)
        bottom.pack(fill="x")
        cnt = tb.Label(bottom, text="Выбрано: 0", font=FONT_SMALL, bootstyle="secondary")
        cnt.pack(side="left")
        tree.bind("<<TreeviewSelect>>",
                  lambda *_a: cnt.configure(text=f"Выбрано: {len(tree.selection())}"))

        def add_selected() -> None:
            picked = [shown[i] for i in tree.selection() if i in shown]
            added = 0
            for item in picked:
                path = os.path.normcase(item["path"])
                if path in known:
                    continue
                self.apps.append({
                    "id": make_id(self.apps, item["name"]),
                    "name": item["name"],
                    "icon": "🔲",
                    "type": "exe",
                    "path": item["path"],
                    "icon_path": item.get("icon_path") or item["path"],
                })
                known.add(path)
                added += 1
            win.destroy()
            self.search.set("")
            self.refresh_tree()
            self.refresh_quick()
            self.rebuild_cat_app_checks()
            self.refresh_cat_tree()
            self.status.set(f"Добавлено {added}. Нажми «Сохранить всё», чтобы записать.")

        tb.Button(bottom, text="➕ Добавить выбранные", bootstyle="success",
                  command=add_selected).pack(side="right")
        tb.Button(bottom, text="Отмена", bootstyle="secondary-outline",
                  command=win.destroy).pack(side="right", padx=6)
        win.focus_set()
        win.wait_window()

    def pick_exe(self) -> None:
        p = filedialog.askopenfilename(
            title="Выбери программу", filetypes=[("Программы", "*.exe"), ("Все файлы", "*.*")])
        if p:
            self.path.set(p)
            self.kind.set("exe")
            if not self.name.get().strip():
                self.name.set(Path(p).stem)

    def pick_icon(self) -> None:
        p = filedialog.askopenfilename(
            title="Иконка из .exe", filetypes=[("Программы", "*.exe"), ("Все файлы", "*.*")])
        if p:
            self.icon_path.set(p)

    def update_preview(self) -> None:
        if not hasattr(self, "preview"):
            return
        t = self.cfg["theme"]
        if hasattr(self, "color_vars"):
            for k in THEME_KEYS:
                t[k] = self.color_vars[k].get()
        icon = self.icon.get().strip() if hasattr(self, "icon") else ""
        name = self.name.get().strip() if hasattr(self, "name") else ""
        self.preview.config(
            text=f"{icon or '🔲'}  {name or 'Новая программа'}",
            bg=t["card"], fg=t["text"],
        )

    # ---------- вкладка «Тема» ----------
    def _build_theme(self) -> tb.Frame:
        f = tb.Frame(self.book, padding=16)

        presets = tb.LabelFrame(f, text="Готовые темы", padding=12, bootstyle="secondary")
        presets.pack(fill="x")
        grid = tb.Frame(presets)
        grid.pack(fill="x")
        for i, (name, p) in enumerate(PRESETS.items()):
            tb.Button(grid, text=f"{p['emoji']} {name}", bootstyle="secondary-outline",
                      command=lambda n=name: self.apply_preset(n)).grid(
                          row=i // 3, column=i % 3, sticky="ew", padx=5, pady=5)
        for c in range(3):
            grid.columnconfigure(c, weight=1)

        colors = tb.LabelFrame(f, text="Свои цвета", padding=12, bootstyle="secondary")
        colors.pack(fill="both", expand=True, pady=(14, 0))
        colors.columnconfigure(1, weight=1)

        labels = {
            "bg": "Фон", "card": "Карточки", "card2": "Карточки (верх)",
            "line": "Рамки", "text": "Текст", "muted": "Подписи",
            "accent": "Акцент", "accent2": "Второй акцент", "danger": "Ошибка",
        }
        self.color_vars: dict[str, tk.StringVar] = {}
        for i, key in enumerate(THEME_KEYS):
            var = tk.StringVar(value=self.cfg["theme"][key])
            self.color_vars[key] = var
            tb.Label(colors, text=labels[key], font=FONT).grid(
                row=i, column=0, sticky="w", pady=3, padx=(0, 10))
            tb.Entry(colors, textvariable=var, font=FONT, width=11).grid(
                row=i, column=1, sticky="w", pady=3)
            sw = tk.Label(colors, text="     ", background=var.get(),
                          relief="ridge", width=4)
            sw.grid(row=i, column=2, padx=8, pady=3)
            tb.Button(colors, text="🎨", width=3, bootstyle="secondary-outline",
                      command=lambda k=key: self.pick_color(k)).grid(
                          row=i, column=3, pady=3)
            var.trace_add("write", lambda *_a, s=sw, v=var: (
                self.update_swatch(s, v), self.update_preview()))

        rnd = tb.LabelFrame(f, text="Скругление карточек", padding=12,
                            bootstyle="secondary")
        rnd.pack(fill="x", pady=(14, 0))
        tb.Label(rnd, text="0 — обычные углы, 40 — прям очень круглые",
                 font=FONT_SMALL, bootstyle="secondary").pack(anchor="w")
        self.radius = tk.IntVar(value=int(self.cfg["theme"]["radius"]))
        tb.Scale(rnd, from_=0, to=40, orient="horizontal", variable=self.radius,
                 bootstyle="success").pack(fill="x", pady=8)

        apply_bar = tb.Frame(f)
        apply_bar.pack(fill="x", pady=(14, 0))
        tb.Button(apply_bar, text="✅ Применить тему сейчас", bootstyle="success",
                  command=self.apply_theme_now).pack(side="left")
        tb.Label(apply_bar, text="только цвета и скругление, программы трогать не будем",
                 font=FONT_SMALL, bootstyle="secondary").pack(side="left", padx=10)
        return f

    @staticmethod
    def update_swatch(label: tk.Label, var: tk.StringVar) -> None:
        try:
            label.configure(background=var.get())
        except tk.TclError:
            pass

    def apply_preset(self, name: str) -> None:
        p = PRESETS.get(name)
        if not p:
            return
        for key in THEME_KEYS:
            self.color_vars[key].set(p[key])
        self.radius.set(int(p["radius"]))
        self.update_preview()
        self.status.set(f"Тема «{name}» выбрана — жми «Сохранить всё»")

    def pick_color(self, key: str) -> None:
        chosen = colorchooser.askcolor(color=self.color_vars[key].get(), title="Цвет")
        if chosen and chosen[1]:
            self.color_vars[key].set(chosen[1])

    def apply_theme_now(self) -> None:
        """Записать тему на диск и сразу дёрнуть телефон — без «Сохранить всё»."""
        theme = {**{k: self.color_vars[k].get() for k in THEME_KEYS},
                 "radius": int(self.radius.get())}
        self.cfg["theme"] = dict(theme)
        try:
            disk = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else dict(self.cfg)
        except Exception:
            disk = dict(self.cfg)
        disk = dict(disk)
        disk["theme"] = dict(theme)
        disk.setdefault("ui", dict(self.cfg.get("ui") or {}))
        try:
            if CONFIG.exists():
                shutil.copy2(CONFIG, BACKUP)
            CONFIG.write_text(json.dumps(disk, ensure_ascii=False, indent=2), encoding="utf-8")
            write_generated(disk)
        except Exception as e:
            messagebox.showerror("Phone Monitor", f"Не могу применить тему:\n{e}")
            return

        applied = self.notify_phone_theme()
        self.update_preview()
        self.status.set("🎨 Тема применена на телефоне" if applied else
                        "🎨 Тема записана — подхватится при следующем запуске Phone Monitor")

    def notify_phone_theme(self, full: bool = False) -> bool:
        """Сказать серверу, что настройки обновились — телефон перечитает всё.

        full=True — программы и разделы тоже (кнопка «Сохранить всё»).
        """
        port = int(self.port.get()) if hasattr(self, "port") else int(self.cfg.get("port", 8765))
        paths = ["/api/apply", "/api/theme/reload"] if full else ["/api/theme/reload"]
        for path in paths:
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}", data=b"{}", method="POST",
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=3) as r:
                    if r.status == 200:
                        return True
            except Exception:
                continue  # старый сервер не знает /api/apply — хватит темы
        return False

    # ---------- вкладка «Подключение и экран» ----------
    def _build_common(self) -> tb.Frame:
        f = tb.Frame(self.book, padding=18)

        conn = tb.LabelFrame(f, text="Подключение", padding=14, bootstyle="secondary")
        conn.pack(fill="x")
        conn.columnconfigure(1, weight=1)
        tb.Label(conn, text="Порт сервера", font=FONT).grid(row=0, column=0, sticky="w", pady=6)
        self.port = tk.IntVar(value=int(self.cfg.get("port", 8765)))
        tb.Spinbox(conn, from_=1024, to=65535, textvariable=self.port,
                   font=FONT, width=9).grid(row=0, column=1, sticky="w", pady=6)
        tb.Label(conn, text="Путь к adb", font=FONT).grid(row=1, column=0, sticky="w", pady=6)
        self.adb_path = tk.StringVar(value=self.cfg.get("adb_path", ""))
        tb.Entry(conn, textvariable=self.adb_path, font=FONT).grid(
            row=1, column=1, sticky="ew", pady=6)
        tb.Button(conn, text="Обзор…", bootstyle="secondary-outline",
                  command=self.pick_adb).grid(row=2, column=1, sticky="e", pady=(0, 6))

        screen = tb.LabelFrame(f, text="Экран и управление", padding=14,
                               bootstyle="secondary")
        screen.pack(fill="x", pady=(14, 0))
        screen.columnconfigure(1, weight=1)
        tb.Label(screen, text="Возврат на главную через, сек", font=FONT).grid(
            row=0, column=0, sticky="w", pady=6)
        self.idle = tk.IntVar(value=int(self.cfg["ui"]["idle_seconds"]))
        tb.Spinbox(screen, from_=3, to=300, textvariable=self.idle,
                   font=FONT, width=9).grid(row=0, column=1, sticky="w", pady=6)
        tb.Label(screen, text="Быстрых кнопок на главной", font=FONT).grid(
            row=1, column=0, sticky="w", pady=6)
        self.quick = tk.IntVar(value=int(self.cfg["ui"]["quick_apps"]))
        tb.Spinbox(screen, from_=1, to=8, textvariable=self.quick,
                   font=FONT, width=9).grid(row=1, column=1, sticky="w", pady=6)

        hint = tb.LabelFrame(f, text="Памятка", padding=12, bootstyle="secondary")
        hint.pack(fill="x", pady=(14, 0))
        tb.Label(hint, font=FONT_SMALL, bootstyle="secondary", justify="left",
                 text=("• Жми «Сохранить всё» — программы, разделы, тема и экран сразу улетают на телефон.\n"
                       "• Разделы (игры, работа, соц сети) задаёшь на вкладке «Категории».\n"
                       "• Порт или adb менял — перезапусти start.bat.\n"
                       "• Удалить программу можно и клавишей Delete.")).pack(anchor="w")
        return f

    def pick_adb(self) -> None:
        p = filedialog.askopenfilename(title="adb.exe", filetypes=[("adb", "adb.exe")])
        if p:
            self.adb_path.set(p)

    # ---------- сохранение ----------
    def _sync_fields(self) -> None:
        for key in THEME_KEYS:
            self.color_vars[key].set(self.cfg["theme"][key])
        self.radius.set(int(self.cfg["theme"]["radius"]))
        self.port.set(int(self.cfg.get("port", 8765)))
        self.adb_path.set(self.cfg.get("adb_path", ""))
        self.idle.set(int(self.cfg["ui"]["idle_seconds"]))
        self.quick.set(int(self.cfg["ui"]["quick_apps"]))
        self.update_preview()

    def reset_all(self) -> None:
        if not messagebox.askyesno("Phone Monitor", "Сбросить все изменения с диска?"):
            return
        self.cfg = load_config()
        self.apps = [dict(a) for a in self.cfg.get("apps", [])]
        self.categories = [
            {**c, "apps": list(c.get("apps") or [])}
            for c in self.cfg.get("categories", [])
        ]
        self._sync_fields()
        self.refresh_tree()
        self.clear_form()
        self.rebuild_cat_app_checks()
        self.refresh_quick()
        self.refresh_cat_tree()
        self.clear_cat_form()
        self.status.set("Сброшено с config.json")

    def save_all(self) -> None:
        if self.name.get().strip() and (self.new_mode or self.selected is None):
            if not self.apply_form(quiet=True):
                messagebox.showwarning("Phone Monitor", "Заполни название и путь новой программы.")
                return
        # быстрый доступ и разделы — оба применяем, иначе галочки/слоты теряются
        self.apply_quick()
        if self.cat_name.get().strip():
            self.apply_cat_form(quiet=True)
        ids = [a.get("id") for a in self.apps]
        if len(ids) != len(set(ids)):
            messagebox.showerror("Phone Monitor", "ID программ должны быть уникальными.")
            return
        cat_ids = [c.get("id") for c in self.categories]
        if len(cat_ids) != len(set(cat_ids)):
            messagebox.showerror("Phone Monitor", "ID разделов должны быть уникальными.")
            return

        cfg = dict(self.cfg)
        cfg["apps"] = self.apps
        cfg["categories"] = self.categories
        cfg["theme"] = {**cfg["theme"],
                        **{k: self.color_vars[k].get() for k in THEME_KEYS},
                        "radius": int(self.radius.get())}
        cfg["ui"] = {"idle_seconds": int(self.idle.get()), "quick_apps": int(self.quick.get())}
        cfg["port"] = int(self.port.get())
        cfg["adb_path"] = self.adb_path.get().strip()
        self.cfg = cfg
        try:
            if CONFIG.exists():
                shutil.copy2(CONFIG, BACKUP)
            CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            write_generated(cfg)
        except Exception as e:
            messagebox.showerror("Phone Monitor", f"Не могу сохранить настройки:\n{e}")
            return
        sent = self.notify_phone_theme(full=True)  # программы + разделы + тема — сразу на телефон
        self.status.set(
            f"💾 Сохранено и отправлено: {len(self.apps)} прог, "
            f"{max(0, len(self.categories) - 1)} разделов.")
        messagebox.showinfo("Phone Monitor", "Готово!\n\n"
                            + ("Программы, разделы и тема уже на телефоне.\n"
                               if sent else "Телефон подхватит изменения сам в течение 30 сек.\n")
                            + "Если менял порт или adb — перезапусти Phone Monitor.")

    @staticmethod
    def open_config() -> None:
        try:
            os.startfile(str(CONFIG))  # noqa: S606 — открываем свой конфиг в блокноте
        except Exception:
            messagebox.showinfo("Phone Monitor", str(CONFIG))


def main() -> None:
    Editor().mainloop()


if __name__ == "__main__":
    main()
