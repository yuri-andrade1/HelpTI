"""Verificação e solicitação segura de privilégios de Administrador no Windows."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


def is_admin() -> bool:
    """Retorna True se o processo atual estiver rodando como Administrador."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(script_path: str | Path | None = None) -> bool:
    """Solicita ao Windows (UAC) reabrir o aplicativo como Administrador.

    Retorna True se o pedido foi aceito pelo sistema operacional.
    """
    if os.name != "nt":
        return False

    if getattr(sys, "frozen", False):
        executable = sys.executable
        params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
    else:
        executable = sys.executable
        target = str(Path(script_path).resolve()) if script_path else str(Path(sys.argv[0]).resolve())
        extra = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        params = f'"{target}" {extra}'.strip()

    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            executable,
            params,
            str(Path.cwd()),
            1,  # SW_SHOWNORMAL
        )
        return int(result) > 32
    except Exception:
        return False
