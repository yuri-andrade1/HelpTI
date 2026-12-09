"""Testes para mecanismos de autocorreção (self-healing) do Assistente do PC."""

from pathlib import Path

from assistente_pc.core.repairs import repair_network, repair_windows_system
from assistente_pc.core.runner import CommandResult
from assistente_pc.core.self_heal import (
    MAX_LOG_BYTES,
    get_log_file,
    load_or_repair_config,
    run_self_check,
    write_error_log,
)
from assistente_pc.core.software import SoftwareItem, install_software_list, upgrade_all_software


def test_corrupted_config_is_backed_up_and_repaired(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text("{json quebrado!!!", encoding="utf-8")

    config, repaired = load_or_repair_config(tmp_path)
    assert repaired is True
    assert config["appearance_mode"] == "system"
    assert (tmp_path / "config.json.bak").exists()

    # Segunda leitura deve estar limpa sem precisar reparar
    config2, repaired2 = load_or_repair_config(tmp_path)
    assert repaired2 is False
    assert config2["appearance_mode"] == "system"


def test_invalid_appearance_value_is_auto_corrected(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text('{"appearance_mode": "neon_broken"}', encoding="utf-8")

    config, repaired = load_or_repair_config(tmp_path)
    assert repaired is True
    assert config["appearance_mode"] == "system"


def test_log_rotation_and_error_logging(tmp_path: Path) -> None:
    log_path = get_log_file(tmp_path)
    log_path.write_bytes(b"A" * (MAX_LOG_BYTES + 100))

    rotated_path = get_log_file(tmp_path)
    assert (tmp_path / "logs" / "helpti.log.old").exists()
    assert not rotated_path.exists()

    written = write_error_log("teste_erro", ValueError("falha simulada"), base_dir=tmp_path)
    text = written.read_text(encoding="utf-8")
    assert "teste_erro" in text
    assert "falha simulada" in text


def test_install_auto_heals_winget_sources_and_retries() -> None:
    item = SoftwareItem("Google.Chrome", "Chrome", "Nav", "desc")
    attempts = {"install": 0, "source_reset": 0}

    def fake_runner(cmd, on_output, timeout):
        if "source" in cmd and "reset" in cmd:
            attempts["source_reset"] += 1
            return CommandResult(list(cmd), 0, "Reset OK", "")
        if "source" in cmd and "update" in cmd:
            return CommandResult(list(cmd), 0, "Update OK", "")
        attempts["install"] += 1
        if attempts["install"] == 1:
            return CommandResult(list(cmd), -1978335217, "Source error", "")
        return CommandResult(list(cmd), 0, "Successfully installed", "")

    outcomes = install_software_list([item], runner=fake_runner, winget_exe="winget")
    assert attempts["source_reset"] == 1
    assert attempts["install"] == 2
    assert outcomes[0].success is True
    assert outcomes[0].auto_healed is True


def test_upgrade_all_auto_heals_and_retries() -> None:
    calls: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        calls.append(list(cmd))
        if "upgrade" in cmd and sum(1 for c in calls if "upgrade" in c) == 1:
            return CommandResult(list(cmd), 1, "Source corrupt", "")
        return CommandResult(list(cmd), 0, "OK", "")

    ok, msg = upgrade_all_software(runner=fake_runner, winget_exe="winget")
    assert ok is True
    assert "corrigiu as fontes automaticamente" in msg.lower()


def test_network_repair_auto_retries_with_release_on_renew_failure() -> None:
    calls: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        calls.append(list(cmd))
        if cmd == ["ipconfig", "/renew"] and sum(1 for c in calls if c == ["ipconfig", "/renew"]) == 1:
            return CommandResult(list(cmd), 1, "Erro temporário DHCP", "")
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_network(runner=fake_runner, admin_checker=lambda: False)
    assert report.success is True
    assert ["ipconfig", "/release"] in calls
    assert calls.count(["ipconfig", "/renew"]) == 2


def test_windows_repair_falls_back_to_sfc_when_dism_fails() -> None:
    calls: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        calls.append(list(cmd))
        if cmd[0] == "DISM":
            return CommandResult(list(cmd), 1, "Offline error", "")
        return CommandResult(list(cmd), 0, "SFC OK", "")

    report = repair_windows_system(
        runner=fake_runner,
        admin_checker=lambda: True,
        supports_dism=True,
    )
    assert report.success is True
    assert calls[0][0] == "DISM"
    assert calls[1] == ["sfc", "/scannow"]
    assert "sfc" in report.summary.lower()


def test_run_self_check_repairs_config_and_winget(tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("bad json", encoding="utf-8")
    fake_runner = lambda cmd, on_out, timeout: CommandResult(list(cmd), 0, "OK", "")

    report = run_self_check(
        base_dir=tmp_path,
        repair_winget=True,
        runner=fake_runner,
        winget_exe="winget",
    )
    assert report.healthy is True
    assert len(report.actions_taken) == 2
