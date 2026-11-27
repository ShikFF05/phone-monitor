"""Проверка кнопки «Сохранить всё»: всё ли уходит на телефон."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import settings  # noqa: E402

settings.messagebox.showinfo = lambda *a, **k: None  # не блокируем тест диалогом
app = settings.Editor()
app.save_all()
print("статус:", app.status.get(), flush=True)
app.destroy()
