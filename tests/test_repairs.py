"""Testes para automações de limpeza segura e reparos do Windows."""

from pathlib import Path

from assistente_pc.core.repairs import (
    clean_temp_files,
    preview_temp_cleanup,
    repair_network,
    repair_windows_system,
)
from assistente_pc.core.runner import CommandResult


def test_preview_and_clean_temp_files_isolated(tmp_path: Path) -> None:
    file_a = tmp_path / "cache1.tmp"
    file_a.write_bytes(b"x" * 2048)

    sub = tmp_path / "sub_cache"
    sub.mkdir()
    file_b = sub / "cache2.tmp"
    file_b.write_bytes(b"y" * 4096)

    preview = preview_temp_cleanup([tmp_path])
    assert preview.file_count == 2
    assert preview.total_bytes == 6144

    report = clean_temp_files([tmp_path])
    assert report.removed_files == 2
    assert report.skipped_files == 0
    assert report.freed_bytes == 6144
    assert list(tmp_path.iterdir()) == []


def test_repair_network_non_admin_skips_winsock() -> None:
    called: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        called.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_network(runner=fake_runner, admin_checker=lambda: False)
    assert report.success is True
    assert len(called) == 2
    assert called[0] == ["ipconfig", "/flushdns"]
    assert called[1] == ["ipconfig", "/renew"]


def test_repair_network_admin_runs_winsock() -> None:
    called: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        called.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_network(runner=fake_runner, admin_checker=lambda: True)
    assert report.success is True
    assert len(called) == 3
    assert called[2] == ["netsh", "winsock", "reset"]


def test_repair_network_handles_disconnected_adapter_warning() -> None:
    def fake_runner(cmd, on_output, timeout):
        if cmd == ["ipconfig", "/renew"]:
            return CommandResult(list(cmd), 1, "Mídia desconectada\nEndereço IPv4: 192.168.0.10", "")
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_network(runner=fake_runner, admin_checker=lambda: False)
    assert report.success is True
    assert len(report.steps_completed) == 2


def test_repair_windows_system_requires_admin() -> None:
    called = False

    def fake_runner(cmd, on_output, timeout):
        nonlocal called
        called = True
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_windows_system(runner=fake_runner, admin_checker=lambda: False)
    assert report.success is False
    assert report.needs_admin is True
    assert called is False


def test_repair_windows_system_runs_dism_and_sfc_when_admin() -> None:
    called: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        called.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_windows_system(runner=fake_runner, admin_checker=lambda: True)
    assert report.success is True
    assert report.needs_admin is False
    assert len(called) == 2
    assert called[0][0] == "DISM"
    assert called[1] == ["sfc", "/scannow"]
