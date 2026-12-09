"""Detecção de versão do Windows, arquitetura, pastas do sistema e disponibilidade do winget."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


APP_INSTALLER_STORE_URI = "ms-windows-store://pdp/?productid=9NBLGGH4NNS1"


@dataclass(frozen=True)
class WindowsInfo:
    """Informações normalizadas do Windows para garantir compatibilidade entre versões."""

    name: str
    major: int
    minor: int
    build: int
    is_64bit: bool
    system_drive: str
    system_root: Path
    winget_path: str | None

    @property
    def supports_winget(self) -> bool:
        """winget é suportado oficialmente no Windows 10 1809+ (build 17763) e Windows 11."""
        return (self.major, self.build) >= (10, 17763)

    @property
    def supports_dism_restorehealth(self) -> bool:
        """DISM /RestoreHealth existe a partir do Windows 8 (6.2), 8.1 (6.3), 10 e 11."""
        return (self.major, self.minor) >= (6, 2)

    @property
    def winget_ready(self) -> bool:
        return self.winget_path is not None

    @property
    def arch_label(self) -> str:
        return "64 bits" if self.is_64bit else "32 bits"


def detect_windows_name(major: int, minor: int, build: int) -> str:
    """Identifica corretamente Windows 11, 10, 8.1, 8 e 7."""
    if major >= 10:
        return "Windows 11" if build >= 22000 else "Windows 10"
    if (major, minor) == (6, 3):
        return "Windows 8.1"
    if (major, minor) == (6, 2):
        return "Windows 8"
    if (major, minor) == (6, 1):
        return "Windows 7"
    return f"Windows {major}.{minor}"


def is_64bit_os() -> bool:
    """Retorna True se o Windows for 64 bits (mesmo rodando Python 32 bits via WOW64)."""
    if os.environ.get("PROCESSOR_ARCHITEW6432"):
        return True
    machine = (os.environ.get("PROCESSOR_ARCHITECTURE") or platform.machine() or "").lower()
    return any(token in machine for token in ("64", "amd64", "arm64"))


def get_system_drive() -> str:
    """Retorna a unidade onde o Windows está instalado (normalmente C:\\, mas suporta outras)."""
    drive = os.environ.get("SystemDrive", "C:").rstrip("\\/")
    return f"{drive}\\"


def get_system_root() -> Path:
    """Retorna a pasta raiz do Windows (normalmente C:\\Windows)."""
    return Path(os.environ.get("SystemRoot", r"C:\Windows"))


def find_winget_executable() -> str | None:
    """Localiza o winget.exe mesmo quando rodando em Modo Administrador sem WindowsApps no PATH."""
    found = shutil.which("winget")
    if found:
        return found

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidate = Path(local_app_data) / "Microsoft" / "WindowsApps" / "winget.exe"
        if candidate.exists():
            return str(candidate)

    # Em alguns Windows 10/11 elevados (x64, x86 ou ARM64), o executável fica dentro de Program Files\WindowsApps
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    winapps = Path(program_files) / "WindowsApps"
    try:
        if winapps.exists():
            matches = sorted(
                winapps.glob("Microsoft.DesktopAppInstaller_*__8wekyb3d8bbwe/winget.exe"),
                reverse=True,
            )
            if matches:
                return str(matches[0])
    except OSError:
        pass

    return None


def get_windows_info() -> WindowsInfo:
    """Coleta informações completas de compatibilidade do sistema operacional atual."""
    if os.name == "nt" and hasattr(sys, "getwindowsversion"):
        ver = sys.getwindowsversion()
        major, minor, build = int(ver.major), int(ver.minor), int(ver.build)
        name = detect_windows_name(major, minor, build)
    else:
        major, minor, build = 0, 0, 0
        name = f"{platform.system()} {platform.release()}"

    return WindowsInfo(
        name=name,
        major=major,
        minor=minor,
        build=build,
        is_64bit=is_64bit_os(),
        system_drive=get_system_drive(),
        system_root=get_system_root(),
        winget_path=find_winget_executable(),
    )
