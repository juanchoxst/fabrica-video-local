"""Helpers comunes de saneamiento HTML y color para visual_engine."""

from __future__ import annotations

from html import escape
import re
from typing import Any


def _esc(val: Any) -> str:
    return escape(str(val), quote=True)


def _color(val: Any, default: str = "#38BDF8") -> str:
    c = str(val or default).strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
        raise ValueError(f"Color hexadecimal inválido: {c}")
    return c
