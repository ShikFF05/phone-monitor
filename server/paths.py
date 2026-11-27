"""Пути для обычного запуска и для собранного exe.

В exe: всё, что читается (веб, скрипты) — внутри бандла, а всё,
что меняется пользователем (config.json, theme.css, settings.js) — рядом с exe.
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
USER_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RES_DIR = Path(getattr(sys, "_MEIPASS", USER_DIR))
