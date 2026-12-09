"""Mecanismos de autocorreção (self-healing) do Assistente do PC.

Garante que o aplicativo consiga:
- detectar e reconstruir configurações corrompidas automaticamente;
- manter logs locais com rotação automática (sem encher o disco);
- recuperar fontes corrompidas do winget (reset + update) automaticamente;
- capturar falhas inesperadas sem fechar silenciosamente na cara do usuário.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .compat import find_winget_executable
from .runner import CommandResult, LogCallback, run_command_stream

RunnerFn = Callable[[Sequence[str], LogCallback | None, int | None], CommandResult]

DEFAULT_CONFIG: dict[str, Any] = {
    "appearance_mode": "system",
    "auto_heal_winget": True,
    "last_self_check": "",
}

MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB


@dataclass
class SelfHealReport:
    """Resumo das verificações e autocorreções executadas pelo aplicativo."""

    healthy: bool
    actions_taken: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if self.actions_taken:
            return (
                "Autocorreção concluída! Ajustes feitos automaticamente: "
                + "; ".join(self.actions_taken)
                + "."
            )
        if self.warnings:
            return "Verificação concluída com avisos: " + "; ".join(self.warnings)
        return "Tudo certo! O HelpTI está saudável e nenhuma correção foi necessária."


def get_app_data_dir(base_dir: Path | None = None) -> Path:
    """Retorna a pasta de dados do aplicativo no perfil do usuário."""
    if base_dir is not None:
        return base_dir
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "HelpTI"
    return Path.home() / ".helpti"


def get_log_file(base_dir: Path | None = None) -> Path:
    """Retorna o caminho do log local, rotacionando se passar do limite seguro."""
    app_dir = get_app_data_dir(base_dir)
    logs_dir = app_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "helpti.log"

    try:
        if log_path.exists() and log_path.stat().st_size > MAX_LOG_BYTES:
            backup = logs_dir / "helpti.log.old"
            shutil.move(str(log_path), str(backup))
    except OSError:
        pass

    return log_path


def write_error_log(context: str, exc: BaseException | str, base_dir: Path | None = None) -> Path:
    """Grava detalhes de erro no log local sem interromper o aplicativo."""
    log_path = get_log_file(base_dir)
    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(exc, BaseException):
        details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    else:
        details = str(exc)

    entry = f"\n[{timestamp}] [{context}]\n{details}\n"
    try:
        with log_path.open("a", encoding="utf-8") as fp:
            fp.write(entry)
    except OSError:
        pass
    return log_path


def load_or_repair_config(base_dir: Path | None = None) -> tuple[dict[str, Any], bool]:
    """Carrega config.json; se estiver corrompido ou inválido, faz backup e recria limpo.

    Retorna (config, foi_reparado).
    """
    app_dir = get_app_data_dir(base_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    config_path = app_dir / "config.json"

    if not config_path.exists():
        config = dict(DEFAULT_CONFIG)
        _save_config(config_path, config)
        return config, False

    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Formato de configuração inválido")

        repaired = False
        config = dict(DEFAULT_CONFIG)
        for key, default_val in DEFAULT_CONFIG.items():
            if key in raw and isinstance(raw[key], type(default_val)):
                config[key] = raw[key]
            else:
                repaired = True

        if config["appearance_mode"] not in ("system", "light", "dark"):
            config["appearance_mode"] = "system"
            repaired = True

        if repaired:
            _save_config(config_path, config)
        return config, repaired
    except Exception:
        # Arquivo corrompido: guarda cópia e recria limpo
        try:
            corrupt_backup = app_dir / "config.json.bak"
            shutil.copy2(config_path, corrupt_backup)
        except OSError:
            pass
        config = dict(DEFAULT_CONFIG)
        _save_config(config_path, config)
        return config, True


def _save_config(config_path: Path, config: dict[str, Any]) -> None:
    try:
        config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def heal_winget_sources(
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    winget_exe: str | None = None,
) -> bool:
    """Tenta reparar fontes corrompidas ou desatualizadas do winget automaticamente."""
    exe = winget_exe or find_winget_executable()
    if not exe:
        return False

    if on_output:
        on_output("--- Autocorreção: redefinindo e atualizando fontes do winget ---")

    reset_res = runner([exe, "source", "reset", "--force"], on_output, 120)
    update_res = runner([exe, "source", "update"], on_output, 180)
    return reset_res.ok or update_res.ok


def run_self_check(
    base_dir: Path | None = None,
    repair_winget: bool = False,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    winget_exe: str | None = None,
) -> SelfHealReport:
    """Executa autoverificação completa do aplicativo e corrige problemas detectados."""
    report = SelfHealReport(healthy=True)

    # 1. Verifica/repara pasta de dados e config.json
    config, config_repaired = load_or_repair_config(base_dir)
    if config_repaired:
        report.actions_taken.append("configuração corrompida restaurada para o padrão seguro")

    # 2. Rotaciona logs antigos se necessário
    log_path = get_log_file(base_dir)
    if on_output:
        on_output(f"Log local verificado: {log_path}")

    # 3. Opcionalmente repara fontes do winget (quando solicitado pelo usuário ou após falha)
    if repair_winget:
        healed = heal_winget_sources(on_output=on_output, runner=runner, winget_exe=winget_exe)
        if healed:
            report.actions_taken.append("fontes do instalador oficial (winget) atualizadas e reparadas")
        else:
            report.warnings.append("não foi possível redefinir as fontes do winget agora")

    config["last_self_check"] = dt.datetime.now().isoformat(timespec="seconds")
    _save_config(get_app_data_dir(base_dir) / "config.json", config)
    return report
