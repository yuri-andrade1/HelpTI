"""Diagnóstico rápido e amigável da saúde do computador (Raio-X do PC)."""

from __future__ import annotations

import ctypes
import os
import shutil
from dataclasses import dataclass

from .compat import get_windows_info


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


@dataclass(frozen=True)
class SystemHealth:
    """Resumo em linguagem humana da saúde atual do computador."""

    os_name: str
    disk_total_gb: float
    disk_used_gb: float
    disk_free_gb: float
    disk_percent: float
    ram_total_gb: float
    ram_used_gb: float
    ram_percent: float
    winget_available: bool
    warnings: list[str]
    system_drive: str = "C:\\"
    supports_winget: bool = True

    @property
    def overall_status(self) -> str:
        """Retorna 'Bom', 'Atenção' ou 'Crítico'."""
        if self.disk_percent >= 92 or self.ram_percent >= 92:
            return "Crítico"
        if self.disk_percent >= 80 or self.ram_percent >= 80:
            return "Atenção"
        if self.supports_winget and not self.winget_available:
            return "Atenção"
        return "Bom"


def _get_memory_info() -> tuple[float, float, float]:
    """Retorna (total_gb, used_gb, percent) usando a API nativa do Windows."""
    if os.name == "nt":
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total_gb = status.ullTotalPhys / (1024**3)
            avail_gb = status.ullAvailPhys / (1024**3)
            used_gb = max(0.0, total_gb - avail_gb)
            percent = float(status.dwMemoryLoad)
            return round(total_gb, 1), round(used_gb, 1), round(percent, 1)
    return 0.0, 0.0, 0.0


def build_health_warnings(
    disk_percent: float,
    disk_free_gb: float,
    ram_percent: float,
    winget_available: bool,
    supports_winget: bool = True,
) -> list[str]:
    """Gera avisos claros em português para usuários comuns."""
    warnings: list[str] = []

    if disk_percent >= 90 or disk_free_gb < 10:
        warnings.append(
            f"Seu disco principal está quase cheio ({disk_percent:.0f}% usado, apenas {disk_free_gb:.1f} GB livres). "
            "Isso deixa o PC bem mais lento — use 'Limpar PC Lento' para liberar espaço."
        )
    elif disk_percent >= 80:
        warnings.append(
            f"Seu disco está com {disk_percent:.0f}% ocupado. Vale fazer uma limpeza rápida de arquivos temporários."
        )

    if ram_percent >= 85:
        warnings.append(
            f"A memória RAM está bem carregada ({ram_percent:.0f}%). Fechar abas do navegador e programas que você não está usando ajuda na hora."
        )

    if not winget_available and supports_winget:
        warnings.append(
            "O instalador automático do Windows (winget) ainda não está ativo neste PC. "
            "Você ainda pode instalar programas pelos links oficiais ou ativar o 'Instalador de Aplicativo' na Microsoft Store."
        )

    return warnings


def get_system_health(drive: str | None = None) -> SystemHealth:
    """Coleta informações de disco, memória, versão do Windows e disponibilidade do winget."""
    win_info = get_windows_info()
    preferred_drive = drive or win_info.system_drive
    target_drive = preferred_drive if os.path.exists(preferred_drive) else os.path.abspath(os.sep)
    usage = shutil.disk_usage(target_drive)

    disk_total_gb = round(usage.total / (1024**3), 1)
    disk_used_gb = round(usage.used / (1024**3), 1)
    disk_free_gb = round(usage.free / (1024**3), 1)
    disk_percent = round((usage.used / usage.total) * 100, 1) if usage.total else 0.0

    ram_total_gb, ram_used_gb, ram_percent = _get_memory_info()
    os_label = f"{win_info.name} ({win_info.arch_label})"

    warnings = build_health_warnings(
        disk_percent=disk_percent,
        disk_free_gb=disk_free_gb,
        ram_percent=ram_percent,
        winget_available=win_info.winget_ready,
        supports_winget=win_info.supports_winget,
    )

    return SystemHealth(
        os_name=os_label,
        disk_total_gb=disk_total_gb,
        disk_used_gb=disk_used_gb,
        disk_free_gb=disk_free_gb,
        disk_percent=disk_percent,
        ram_total_gb=ram_total_gb,
        ram_used_gb=ram_used_gb,
        ram_percent=ram_percent,
        winget_available=win_info.winget_ready,
        warnings=warnings,
        system_drive=target_drive,
        supports_winget=win_info.supports_winget,
    )


def build_support_summary(health: SystemHealth | None = None, recent_notes: str = "") -> str:
    """Gera um resumo limpo e sem dados pessoais pronto para colar no WhatsApp ou suporte."""
    info = health or get_system_health()
    drive_name = info.system_drive.rstrip("\\")
    lines = [
        "=== Resumo do Computador (HelpTI) ===",
        f"Sistema: {info.os_name}",
        f"Estado geral: {info.overall_status}",
        f"Disco ({drive_name}): {info.disk_free_gb:.1f} GB livres de {info.disk_total_gb:.1f} GB ({info.disk_percent:.0f}% usado)",
        f"Memória RAM: {info.ram_used_gb:.1f} GB de {info.ram_total_gb:.1f} GB ({info.ram_percent:.0f}% em uso)",
        f"Instalador oficial (winget): {'Disponível' if info.winget_available else 'Não ativo'}",
    ]
    if info.warnings:
        lines.append("Alertas detectados:")
        for warn in info.warnings:
            lines.append(f"- {warn}")
    else:
        lines.append("Alertas detectados: Nenhum")

    cleaned_notes = recent_notes.strip()
    if cleaned_notes:
        tail = cleaned_notes.splitlines()[-6:]
        lines.append("Últimas linhas de atividade:")
        lines.extend(f"  {line}" for line in tail)

    return "\n".join(lines)
