"""Testes para ficha da máquina (Meu PC), teste de ping, inicialização e novos reparos."""

from pathlib import Path

from assistente_pc.core.hardware import (
    DriveInfo,
    MachineSpecs,
    format_machine_specs_text,
    get_machine_specs,
    parse_ping_latency_ms,
    test_internet_ping as run_ping_test,
)
from assistente_pc.core.repairs import reset_microsoft_store_cache, restart_windows_explorer
from assistente_pc.core.runner import CommandResult
from assistente_pc.core.startup import _load_disabled_backup, _save_disabled_backup


def test_parse_ping_latency_pt_br_and_en_us() -> None:
    pt_out = "Mínimo = 11ms, Máximo = 16ms, Média = 13ms"
    assert parse_ping_latency_ms(pt_out) == 13

    en_out = "Minimum = 20ms, Maximum = 28ms, Average = 24ms"
    assert parse_ping_latency_ms(en_out) == 24

    assert parse_ping_latency_ms("Esgotado o tempo limite do pedido.") is None


def test_internet_ping_classifications() -> None:
    fast = run_ping_test(runner=lambda cmd, out, t: CommandResult(list(cmd), 0, "Média = 15ms", ""))
    assert fast.online is True and fast.quality == "Excelente"

    slow = run_ping_test(runner=lambda cmd, out, t: CommandResult(list(cmd), 0, "Average = 140ms", ""))
    assert slow.online is True and slow.quality == "Lenta"

    offline = run_ping_test(runner=lambda cmd, out, t: CommandResult(list(cmd), 1, "Falha geral", ""))
    assert offline.online is False and offline.quality == "Offline"


def test_get_machine_specs_and_formatting() -> None:
    wmi_json = (
        '{"CpuName":"AMD Ryzen 5 5600","CpuCores":6,"CpuThreads":12,'
        '"Manufacturer":"ASUS","Model":"TUF Gaming","Gpus":["NVIDIA RTX 3060"],'
        '"BatteryPct":null,"BatteryStatus":null}'
    )
    specs = get_machine_specs(runner=lambda cmd, out, t: CommandResult(list(cmd), 0, wmi_json, ""))
    assert specs.cpu_name == "AMD Ryzen 5 5600"
    assert specs.cpu_cores == 6
    assert "NVIDIA RTX 3060" in specs.gpus

    text = format_machine_specs_text(
        MachineSpecs(
            hostname="PC-CASA",
            os_name="Windows 11",
            os_build="Build 26100",
            architecture="64 bits",
            manufacturer="ASUS",
            model="TUF",
            cpu_name="Ryzen 5",
            cpu_cores=6,
            cpu_threads=12,
            ram_total_gb=16.0,
            ram_used_gb=8.0,
            ram_percent=50.0,
            gpus=["RTX 3060"],
            drives=[DriveInfo("C:", 500.0, 200.0, 300.0, 40.0)],
            local_ip="192.168.0.10",
            uptime_text="2h 15min",
        )
    )
    assert "PC-CASA" in text
    assert "RTX 3060" in text
    assert "300.0 GB livres" in text


def test_startup_backup_roundtrip(tmp_path: Path) -> None:
    _save_disabled_backup({"Spotify": r'"C:\Spotify.exe"'}, base_dir=tmp_path)
    loaded = _load_disabled_backup(base_dir=tmp_path)
    assert loaded == {"Spotify": r'"C:\Spotify.exe"'}


def test_restart_explorer_and_reset_store_cache() -> None:
    calls: list[list[str]] = []

    def fake_runner(cmd, out, t):
        calls.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    exp_rep = restart_windows_explorer(runner=fake_runner)
    assert exp_rep.success is True
    assert any("explorer.exe" in c for c in calls)

    store_rep = reset_microsoft_store_cache(runner=fake_runner)
    assert store_rep.success is True
    assert any("wsreset.exe" in c for c in calls)
