"""Testes para o módulo de diagnóstico (Raio-X do PC)."""

from assistente_pc.core.diagnostics import (
    SystemHealth,
    build_health_warnings,
    get_system_health,
)


def test_overall_status_levels() -> None:
    good = SystemHealth("Windows 11", 500, 200, 300, 40.0, 16, 6, 37.5, True, [])
    assert good.overall_status == "Bom"

    warn_disk = SystemHealth("Windows 11", 500, 420, 80, 84.0, 16, 6, 37.5, True, [])
    assert warn_disk.overall_status == "Atenção"

    warn_winget = SystemHealth("Windows 11", 500, 200, 300, 40.0, 16, 6, 37.5, False, [])
    assert warn_winget.overall_status == "Atenção"

    critical = SystemHealth("Windows 11", 500, 470, 30, 94.0, 16, 6, 37.5, True, [])
    assert critical.overall_status == "Crítico"


def test_build_health_warnings_human_messages() -> None:
    warnings = build_health_warnings(
        disk_percent=93.0,
        disk_free_gb=5.0,
        ram_percent=88.0,
        winget_available=False,
    )
    assert len(warnings) == 3
    assert any("Limpar PC Lento" in w for w in warnings)
    assert any("RAM" in w for w in warnings)
    assert any("winget" in w for w in warnings)


def test_get_system_health_returns_valid_metrics() -> None:
    health = get_system_health()
    assert health.disk_total_gb > 0
    assert 0 <= health.disk_percent <= 100
    assert health.overall_status in {"Bom", "Atenção", "Crítico"}
