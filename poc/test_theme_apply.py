"""Проверка кнопки «Применить тему»: применяем текущие цвета, ничего не меняя."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import settings  # noqa: E402

app = settings.Editor()
before = app.cfg["theme"].copy()
app.apply_theme_now()
print("status:", app.status.get(), flush=True)
app.destroy()
print("theme unchanged:", before == settings.load_config()["theme"], flush=True)
