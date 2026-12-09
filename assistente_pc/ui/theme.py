"""Design tokens inspirados no Windows 11 Fluent Design (Preto Carbono & Azul Azure)."""

from __future__ import annotations

import ctypes
import os
import tkinter as tk
from tkinter import font as tkfont

# Superfícies em camadas (Preto Carbono neutro — sem cinza-azulado genérico)
BG_RAIL = "#0B0B0D"          # Barra lateral e barra de título
BG_CANVAS = "#111114"        # Fundo principal (obsidiana)
BG_SURFACE = "#1A1A1F"       # Cartões (Layer 1)
BG_SURFACE_ALT = "#212128"   # Superfícies internas / hover (Layer 2)
BG_CONTROL = "#141418"       # Inputs, botões secundários e log
BORDER_SUBTLE = "#27272F"    # Borda fina estilo WinUI 3
BORDER_STRONG = "#343440"    # Borda de hover / foco

# Azul oficial Windows 11 Fluent Dark Mode (Azure + Sky Accent)
ACCENT = "#0078D4"           # Botão primário Microsoft Fluent Blue
ACCENT_HOVER = "#1A86DC"     # Hover do botão primário
ACCENT_LIGHT = "#4CC2FF"     # WinUI 3 SystemAccentColorLight2 (destaque luminoso no escuro)
ACCENT_TINT = "#0D2235"      # Fundo azul translúcido sutil para ícones / item ativo
ACCENT_BORDER = "#1C4C78"    # Borda azul sutil

# Hierarquia tipográfica (off-white confortável, sem ofuscar)
TEXT_PRIMARY = "#F3F3F5"
TEXT_SECONDARY = "#A1A1AA"
TEXT_MUTED = "#71717A"

# Estados semânticos suaves para dark mode
SUCCESS_BG = "#0F291E"
SUCCESS_FG = "#6CCB5F"       # WinUI 3 SystemFillColorSuccess
WARNING_BG = "#2D210B"
WARNING_FG = "#FCE100"       # WinUI 3 Caution
DANGER_BG = "#331416"
DANGER_FG = "#FF99A4"        # WinUI 3 Critical

# Glifos oficiais do Windows (Segoe Fluent Icons no Win 11 / Segoe MDL2 Assets no Win 10)
ICONS = {
    "home": "\uE80F",
    "apps": "\uE71D",
    "clean": "\uE74D",
    "repair": "\uE90F",
    "shield": "\uE83D",
    "network": "\uE774",
    "update": "\uE895",
    "refresh": "\uE72C",
    "admin": "\uE7EF",
    "search": "\uE721",
    "check": "\uE73E",
    "spark": "\uE945",
    "chevron": "\uE76C",
    "pc": "\uE7F4",
    "copy": "\uE8C8",
    "printer": "\uE749",
    "restore": "\uE81C",
    "share": "\uE72D",
    "save": "\uE74E",
    "folder": "\uE8E5",
}

_FALLBACK_ICONS = {
    "home": "⌂",
    "apps": "⊞",
    "clean": "✦",
    "repair": "⚙",
    "shield": "◈",
    "network": "◎",
    "update": "↻",
    "refresh": "↻",
    "admin": "★",
    "search": "⌕",
    "check": "✓",
    "spark": "⚡",
    "chevron": "›",
    "pc": "▣",
    "copy": "⎘",
    "printer": "⎙",
    "restore": "↺",
    "share": "↗",
    "save": "⤓",
    "folder": "▤",
}


class Typography:
    """Resolve automaticamente as fontes nativas do Windows 11/10 disponíveis na máquina."""

    display: str = "Segoe UI"
    body: str = "Segoe UI"
    icon_font: str | None = None

    @classmethod
    def detect(cls) -> None:
        try:
            available = set(tkfont.families())
        except Exception:
            available = set()

        if "Segoe UI Variable Display" in available:
            cls.display = "Segoe UI Variable Display"
        elif "Segoe UI Semibold" in available:
            cls.display = "Segoe UI Semibold"
        else:
            cls.display = "Segoe UI"

        cls.body = "Segoe UI Variable Text" if "Segoe UI Variable Text" in available else "Segoe UI"

        if "Segoe Fluent Icons" in available:
            cls.icon_font = "Segoe Fluent Icons"
        elif "Segoe MDL2 Assets" in available:
            cls.icon_font = "Segoe MDL2 Assets"
        else:
            cls.icon_font = None

    @classmethod
    def glyph(cls, name: str) -> str:
        if cls.icon_font:
            return ICONS.get(name, "•")
        return _FALLBACK_ICONS.get(name, "•")


def apply_native_dark_titlebar(window: tk.Misc, hex_color: str = BG_RAIL) -> None:
    """Aplica barra de título escura nativa do Windows 11 via DWM."""
    if os.name != "nt":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()

        dark_mode = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode)
            )

        clean = hex_color.lstrip("#")
        r, g, b = int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)
        colorref = ctypes.c_int((b << 16) | (g << 8) | r)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref)
        )
    except Exception:
        pass
