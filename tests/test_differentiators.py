"""Testes para os diferenciais: pacotes .json, spooler, ponto de restauração, resumo suporte e sintomas."""

from pathlib import Path

import pytest

from assistente_pc.core.diagnostics import SystemHealth, build_support_summary
from assistente_pc.core.repairs import create_restore_point, repair_print_spooler
from assistente_pc.core.runner import CommandResult
from assistente_pc.core.software import (
    SOFTWARE_CATALOG,
    export_software_bundle,
    import_software_bundle,
)
from assistente_pc.core.symptoms import SYMPTOM_CATALOG


def test_export_and_import_software_bundle_roundtrip(tmp_path: Path) -> None:
    chosen = list(SOFTWARE_CATALOG[:3])
    bundle_file = tmp_path / "padrao_escritorio.json"

    export_software_bundle(bundle_file, chosen, bundle_name="Escritório Matriz")
    assert bundle_file.exists()

    name, matched, unknown = import_software_bundle(bundle_file)
    assert name == "Escritório Matriz"
    assert [m.winget_id for m in matched] == [c.winget_id for c in chosen]
    assert unknown == []


def test_import_software_bundle_handles_unknown_and_invalid(tmp_path: Path) -> None:
    mixed = tmp_path / "mixed.json"
    mixed.write_text(
        '{"name": "Mix", "winget_ids": ["Google.Chrome", "Pacote.Inexistente"]}',
        encoding="utf-8",
    )
    name, matched, unknown = import_software_bundle(mixed)
    assert name == "Mix"
    assert [m.winget_id for m in matched] == ["Google.Chrome"]
    assert unknown == ["Pacote.Inexistente"]

    bad = tmp_path / "bad.json"
    bad.write_text('{"foo": "bar"}', encoding="utf-8")
    with pytest.raises(ValueError):
        import_software_bundle(bad)


def test_build_support_summary_is_clean_and_readable() -> None:
    health = SystemHealth("Windows 11 (64 bits)", 500, 300, 200, 60.0, 16, 8, 50.0, True, [])
    summary = build_support_summary(health=health, recent_notes="Linha 1\nLinha 2")
    assert "Windows 11 (64 bits)" in summary
    assert "200.0 GB livres" in summary
    assert "Linha 2" in summary


def test_repair_print_spooler_clears_jobs_and_restarts(tmp_path: Path) -> None:
    (tmp_path / "00001.SPL").write_bytes(b"stuck job")
    (tmp_path / "00001.SHD").write_bytes(b"shadow")

    calls: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        calls.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_print_spooler(
        runner=fake_runner,
        admin_checker=lambda: True,
        spool_dir=tmp_path,
    )
    assert report.success is True
    assert ["net", "stop", "spooler"] in calls
    assert ["net", "start", "spooler"] in calls
    assert list(tmp_path.iterdir()) == []


def test_create_restore_point_requires_admin_and_handles_24h_limit() -> None:
    no_admin = create_restore_point(admin_checker=lambda: False)
    assert no_admin.success is False
    assert no_admin.needs_admin is True

    recent_runner = lambda cmd, on_out, timeout: CommandResult(
        list(cmd), 1, "A new system restore point cannot be created because one has already been created within the past 1440 minutes.", ""
    )
    recent = create_restore_point(runner=recent_runner, admin_checker=lambda: True)
    assert recent.success is True
    assert "24 horas" in recent.summary


def test_symptom_catalog_has_unique_keys() -> None:
    keys = [s.key for s in SYMPTOM_CATALOG]
    assert len(keys) == len(set(keys))
    assert len(keys) >= 5
