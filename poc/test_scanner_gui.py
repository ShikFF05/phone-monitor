"""Быстрая проверка: окно настроек собирается, кнопки на месте, сканер работает."""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import settings  # noqa: E402
from server.scanner import scan_installed  # noqa: E402


def walk(widget, hits: list[str]) -> None:
    try:
        text = str(widget.cget("text"))
        if "Сканировать" in text or "Применить" in text:
            hits.append(text)
    except Exception:
        pass
    for child in widget.winfo_children():
        walk(child, hits)


def main() -> None:
    editor = settings.Editor()
    hits: list[str] = []
    walk(editor, hits)
    found = scan_installed()
    print("gui buttons:", hits)
    print("apps:", len(editor.apps), "scanned:", len(found))
    print("sample:", [a["name"] for a in found[:5]])

    # модалка открывается и закрывается без ошибок
    def close_dialog() -> None:
        for child in editor.winfo_children():
            if isinstance(child, tk.Toplevel):
                child.destroy()

    editor.after(400, close_dialog)
    editor._show_scan_dialog(found[:3])
    print("dialog opened and closed OK")
    editor.destroy()


if __name__ == "__main__":
    main()
