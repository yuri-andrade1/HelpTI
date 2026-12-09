"""Coleta completa e amigável de informações da máquina (CPU, GPU, RAM, Discos, Rede, Bateria)."""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import socket
import string
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from .compat import get_windows_info
from .diagnostics import _get_memory_info
from .runner import CommandResult, LogCallback, run_command_stream

RunnerFn = Callable[[Sequence[str], LogCallback | None, int | None], CommandResult]


@dataclass(frozen=True)
class DriveInfo:
    letter: str
    total_gb: float
    used_gb: float
    free_gb: float
    percent: float


@dataclass(frozen=True)
class MachineSpecs:
    """Ficha técnica completa do computador em linguagem clara."""

    hostname: str
    os_name: str
    os_build: str
    architecture: str
    manufacturer: str
    model: str
    cpu_name: str
    cpu_cores: int
    cpu_threads: int
    ram_total_gb: float
    ram_used_gb: float
    ram_percent: float
    gpus: list[str] = field(default_factory=list)
    drives: list[DriveInfo] = field(default_factory=list)
    local_ip: str = "Não conectado"
    uptime_text: str = "Indisponível"
    battery_text: str | None = None


@dataclass(frozen=True)
class PingResult:
    """Resultado amigável do teste de conexão/latência."""

    online: bool
    latency_ms: int | None
    quality: str
    message: str


def _get_uptime_text() -> str:
    if os.name == "nt":
        try:
            get_tick = ctypes.windll.kernel32.GetTickCount64
            get_tick.restype = ctypes.c_ulonglong
            ms = int(get_tick())
            total_minutes = ms // 60000
            days, rem_min = divmod(total_minutes, 1440)
            hours, minutes = divmod(rem_min, 60)
            if days > 0:
                return f"{days}d {hours}h {minutes}min"
            if hours > 0:
                return f"{hours}h {minutes}min"
            return f"{minutes} min"
        except Exception:
            pass
    return "Indisponível"


def _get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.8)
            sock.connect(("8.8.8.8", 80))
            return str(sock.getsockname()[0])
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "Não conectado"


def list_all_drives() -> list[DriveInfo]:
    """Lista todas as unidades de armazenamento disponíveis no Windows (C:, D:, etc.)."""
    drives: list[DriveInfo] = []
    if os.name == "nt":
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for idx, letter in enumerate(string.ascii_uppercase):
            if not (bitmask & (1 << idx)):
                continue
            root = f"{letter}:\\"
            # DRIVE_FIXED = 3, DRIVE_REMOVABLE = 2
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(root)
            if drive_type not in (2, 3):
                continue
            try:
                usage = shutil.disk_usage(root)
                if usage.total <= 0:
                    continue
                total_gb = round(usage.total / (1024**3), 1)
                used_gb = round(usage.used / (1024**3), 1)
                free_gb = round(usage.free / (1024**3), 1)
                pct = round((usage.used / usage.total) * 100, 1)
                drives.append(DriveInfo(f"{letter}:", total_gb, used_gb, free_gb, pct))
            except OSError:
                continue
    return drives


def _query_wmi_hardware(runner: RunnerFn = run_command_stream) -> dict[str, Any]:
    ps = (
        "$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Name, NumberOfCores, NumberOfLogicalProcessors; "
        "$cs = Get-CimInstance Win32_ComputerSystem | Select-Object -First 1 Manufacturer, Model; "
        "$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }); "
        "$bat = Get-CimInstance Win32_Battery | Select-Object -First 1 EstimatedChargeRemaining, BatteryStatus; "
        "[PSCustomObject]@{ "
        "CpuName=$cpu.Name; CpuCores=$cpu.NumberOfCores; CpuThreads=$cpu.NumberOfLogicalProcessors; "
        "Manufacturer=$cs.Manufacturer; Model=$cs.Model; Gpus=$gpus; "
        "BatteryPct=$bat.EstimatedChargeRemaining; BatteryStatus=$bat.BatteryStatus "
        "} | ConvertTo-Json -Compress"
    )
    res = runner(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], None, 25)
    if not res.ok or not res.stdout.strip():
        return {}
    try:
        parsed = json.loads(res.stdout)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def get_machine_specs(runner: RunnerFn = run_command_stream) -> MachineSpecs:
    """Coleta a ficha completa da máquina combinando APIs rápidas do Windows + WMI."""
    win = get_windows_info()
    ram_total, ram_used, ram_pct = _get_memory_info()
    drives = list_all_drives()
    wmi = _query_wmi_hardware(runner=runner)

    gpus_raw = wmi.get("Gpus") or []
    if isinstance(gpus_raw, str):
        gpus = [gpus_raw.strip()] if gpus_raw.strip() else []
    else:
        gpus = [str(g).strip() for g in gpus_raw if g and str(g).strip()]

    battery_text: str | None = None
    bat_pct = wmi.get("BatteryPct")
    if isinstance(bat_pct, (int, float)):
        status_code = wmi.get("BatteryStatus")
        charging = " (Carregando / na tomada)" if status_code in (2, 6, 7, 8, 9) else " (Na bateria)"
        battery_text = f"{int(bat_pct)}%{charging}"

    cpu_cores = int(wmi.get("CpuCores") or 0)
    cpu_threads = int(wmi.get("CpuThreads") or os.cpu_count() or 0)

    return MachineSpecs(
        hostname=socket.gethostname(),
        os_name=win.name,
        os_build=f"Build {win.build}" if win.build else "N/A",
        architecture=win.arch_label,
        manufacturer=str(wmi.get("Manufacturer") or "Desconhecido").strip(),
        model=str(wmi.get("Model") or "Computador Windows").strip(),
        cpu_name=str(wmi.get("CpuName") or os.environ.get("PROCESSOR_IDENTIFIER") or "Processador Windows").strip(),
        cpu_cores=cpu_cores,
        cpu_threads=cpu_threads,
        ram_total_gb=ram_total,
        ram_used_gb=ram_used,
        ram_percent=ram_pct,
        gpus=gpus or ["Placa de vídeo padrão"],
        drives=drives,
        local_ip=_get_local_ip(),
        uptime_text=_get_uptime_text(),
        battery_text=battery_text,
    )


def format_machine_specs_text(specs: MachineSpecs) -> str:
    """Formata a ficha técnica completa em texto limpo pronto para copiar."""
    lines = [
        "=== Ficha Completa do Computador (HelpTI) ===",
        f"Nome do PC: {specs.hostname}",
        f"Sistema: {specs.os_name} ({specs.architecture}, {specs.os_build})",
        f"Modelo: {specs.manufacturer} — {specs.model}",
        f"Processador: {specs.cpu_name} ({specs.cpu_cores} núcleos / {specs.cpu_threads} threads)",
        f"Memória RAM: {specs.ram_total_gb:.1f} GB total ({specs.ram_used_gb:.1f} GB em uso — {specs.ram_percent:.0f}%)",
        f"Placa(s) de vídeo: {', '.join(specs.gpus)}",
        f"IP local: {specs.local_ip}  |  Tempo ligado: {specs.uptime_text}",
    ]
    if specs.battery_text:
        lines.append(f"Bateria: {specs.battery_text}")
    if specs.drives:
        lines.append("Armazenamento:")
        for drv in specs.drives:
            lines.append(
                f"  - Disco {drv.letter} {drv.free_gb:.1f} GB livres de {drv.total_gb:.1f} GB ({drv.percent:.0f}% usado)"
            )
    return "\n".join(lines)


def parse_ping_latency_ms(output: str) -> int | None:
    """Extrai a latência média em ms da saída do ping (pt-BR ou en-US)."""
    # Média = 14ms / Average = 14ms
    avg = re.search(r"(?:m[eé]dia|average)\s*=\s*(\d+)\s*ms", output, re.IGNORECASE)
    if avg:
        return int(avg.group(1))
    times = re.findall(r"(?:tempo|time)\s*[=<]\s*(\d+)\s*ms", output, re.IGNORECASE)
    if times:
        vals = [int(t) for t in times]
        return round(sum(vals) / len(vals))
    return None


def test_internet_ping(
    host: str = "8.8.8.8",
    runner: RunnerFn = run_command_stream,
) -> PingResult:
    """Testa conectividade e latência real da internet em linguagem humana."""
    res = runner(["ping", "-n", "3", "-w", "1500", host], None, 15)
    latency = parse_ping_latency_ms(res.stdout)

    if not res.ok or latency is None:
        return PingResult(
            online=False,
            latency_ms=None,
            quality="Offline",
            message="Sem resposta da internet. Verifique o Wi-Fi/cabo ou use 'Consertar Internet'.",
        )

    if latency <= 35:
        return PingResult(True, latency, "Excelente", f"Internet respondendo muito rápido ({latency} ms).")
    if latency <= 90:
        return PingResult(True, latency, "Boa", f"Internet estável e boa para uso normal ({latency} ms).")
    return PingResult(
        True,
        latency,
        "Lenta",
        f"Internet conectada, mas com resposta lenta ({latency} ms). Reiniciar o roteador pode ajudar.",
    )
