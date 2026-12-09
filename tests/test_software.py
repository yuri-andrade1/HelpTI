"""Testes para o catálogo e instalador de programas via winget."""

from assistente_pc.core.runner import CommandResult
from assistente_pc.core.software import (
    SOFTWARE_CATALOG,
    SOFTWARE_PRESETS,
    SoftwareItem,
    build_install_command,
    build_upgrade_all_command,
    get_catalog_by_category,
    get_preset_by_key,
    install_software_list,
    upgrade_all_software,
)


def test_catalog_grouped_by_category() -> None:
    grouped = get_catalog_by_category(SOFTWARE_CATALOG)
    assert "Navegadores" in grouped
    assert "Documentos e Escritório" in grouped
    assert "Empresas e Comunicação" in grouped
    assert "Acesso Remoto e Suporte" in grouped
    assert sum(len(items) for items in grouped.values()) == len(SOFTWARE_CATALOG)
    assert len(SOFTWARE_CATALOG) >= 30
    assert all(item.download_url.startswith("https://") for item in SOFTWARE_CATALOG)


def test_presets_reference_valid_catalog_items() -> None:
    catalog_ids = {item.winget_id for item in SOFTWARE_CATALOG}
    assert len(SOFTWARE_PRESETS) >= 4
    for preset in SOFTWARE_PRESETS:
        assert len(preset.winget_ids) >= 4
        for pkg_id in preset.winget_ids:
            assert pkg_id in catalog_ids, f"Preset {preset.key} referencia ID inexistente: {pkg_id}"
    assert get_preset_by_key("empresa") is not None


def test_build_commands_use_silent_and_agreements() -> None:
    install_cmd = build_install_command("Google.Chrome")
    assert install_cmd[:4] == ["winget", "install", "--id", "Google.Chrome"]
    assert "--silent" in install_cmd
    assert "--accept-package-agreements" in install_cmd
    assert "--source" in install_cmd and "winget" in install_cmd

    store_cmd = build_install_command("9NKSQGP7F2NH", source="msstore")
    assert "--source" in store_cmd and "msstore" in store_cmd

    upgrade_cmd = build_upgrade_all_command()
    assert upgrade_cmd[:3] == ["winget", "upgrade", "--all"]
    assert "--silent" in upgrade_cmd


def test_install_software_list_handles_ok_already_installed_and_failure() -> None:
    items = [
        SoftwareItem("App.Ok", "App OK", "Teste", "desc"),
        SoftwareItem("App.Exists", "App Já Instalado", "Teste", "desc"),
        SoftwareItem("App.Fail", "App Falha", "Teste", "desc"),
    ]

    def fake_runner(cmd, on_output, timeout):
        if "source" in cmd:
            return CommandResult(list(cmd), 0, "Source OK", "")
        app_id = cmd[3]
        if app_id == "App.Ok":
            return CommandResult(list(cmd), 0, "Successfully installed", "")
        if app_id == "App.Exists":
            return CommandResult(list(cmd), -1978335189, "Already installed", "")
        return CommandResult(list(cmd), 1, "Network error", "")

    statuses: list[str] = []
    outcomes = install_software_list(items, on_status=statuses.append, runner=fake_runner)

    assert len(statuses) >= 3
    assert [o.success for o in outcomes] == [True, True, False]
    assert "já estava instalado" in outcomes[1].message.lower()


def test_upgrade_all_software_handles_missing_winget_and_success() -> None:
    ok_runner = lambda cmd, on_out, timeout: CommandResult(list(cmd), 0, "Done", "")
    ok, msg = upgrade_all_software(runner=ok_runner)
    assert ok is True
    assert "atualizados" in msg.lower()

    missing_runner = lambda cmd, on_out, timeout: CommandResult(list(cmd), 127, "", "not found")
    ok2, msg2 = upgrade_all_software(runner=missing_runner)
    assert ok2 is False
    assert "winget" in msg2.lower()
