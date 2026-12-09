"""Gerenciador seguro de programas que ligam junto com o Windows (com backup para reativar)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .self_heal import get_app_data_dir

RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


@dataclass(frozen=True)
class StartupApp:
    """Representa um programa configurado na inicialização do usuário."""

    name: str
    command: str
    enabled: bool


def _backup_file(base_dir: Path | None = None) -> Path:
    app_dir = get_app_data_dir(base_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir / "startup_disabled_backup.json"


def _load_disabled_backup(base_dir: Path | None = None) -> dict[str, str]:
    path = _backup_file(base_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_disabled_backup(entries: dict[str, str], base_dir: Path | None = None) -> None:
    path = _backup_file(base_dir)
    try:
        path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def list_user_startup_apps(base_dir: Path | None = None) -> list[StartupApp]:
    """Lista programas ativos (HKCU Run) e desativados pelo assistente (prontos para reativar)."""
    apps: list[StartupApp] = []
    active_names: set[str] = set()

    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY) as key:
                idx = 0
                while True:
                    try:
                        val_name, val_data, _ = winreg.EnumValue(key, idx)
                        name_str = str(val_name)
                        active_names.add(name_str)
                        apps.append(StartupApp(name=name_str, command=str(val_data), enabled=True))
                        idx += 1
                    except OSError:
                        break
        except OSError:
            pass

    disabled = _load_disabled_backup(base_dir)
    for name, cmd in disabled.items():
        if name not in active_names:
            apps.append(StartupApp(name=name, command=cmd, enabled=False))

    apps.sort(key=lambda a: (not a.enabled, a.name.lower()))
    return apps


def disable_user_startup_app(name: str, command: str, base_dir: Path | None = None) -> tuple[bool, str]:
    """Desativa um app da inicialização do usuário salvando backup para poder reativar depois."""
    if os.name != "nt":
        return False, "Disponível apenas no Windows."

    backup = _load_disabled_backup(base_dir)
    backup[name] = command
    _save_disabled_backup(backup, base_dir)

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
        return True, f"'{name}' desativado da inicialização. Você pode reativar quando quiser."
    except FileNotFoundError:
        return True, f"'{name}' já não estava ativo na inicialização."
    except Exception as exc:
        return False, f"Não foi possível desativar '{name}': {exc}"


def enable_user_startup_app(name: str, base_dir: Path | None = None) -> tuple[bool, str]:
    """Reativa um programa anteriormente desativado pelo Assistente do PC."""
    if os.name != "nt":
        return False, "Disponível apenas no Windows."

    backup = _load_disabled_backup(base_dir)
    command = backup.get(name)
    if not command:
        return False, f"Não encontramos o backup de inicialização para '{name}'."

    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
        backup.pop(name, None)
        _save_disabled_backup(backup, base_dir)
        return True, f"'{name}' reativado na inicialização do Windows."
    except Exception as exc:
        return False, f"Não foi possível reativar '{name}': {exc}"
