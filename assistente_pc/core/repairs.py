"""Automações seguras de limpeza e reparo de problemas comuns no Windows."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

from .compat import get_system_root, get_windows_info
from .privileges import is_admin
from .runner import CommandResult, LogCallback, run_command_stream

RunnerFn = Callable[[Sequence[str], LogCallback | None, int | None], CommandResult]
StatusCallback = Callable[[str], None]


@dataclass(frozen=True)
class CleanupPreview:
    """Resumo do que pode ser limpo com segurança antes de apagar qualquer coisa."""

    directories: list[Path]
    file_count: int
    total_bytes: int

    @property
    def total_mb(self) -> float:
        return round(self.total_bytes / (1024 * 1024), 1)


@dataclass(frozen=True)
class CleanupReport:
    """Resultado da limpeza segura de arquivos temporários."""

    removed_files: int
    skipped_files: int
    freed_bytes: int

    @property
    def freed_mb(self) -> float:
        return round(self.freed_bytes / (1024 * 1024), 1)


@dataclass(frozen=True)
class RepairReport:
    """Resultado amigável de uma rotina de reparo."""

    success: bool
    needs_admin: bool
    summary: str
    steps_completed: list[str]


def get_safe_temp_directories() -> list[Path]:
    """Retorna apenas pastas temporárias seguras do sistema (nunca pastas pessoais)."""
    candidates: list[Path] = []
    seen: set[str] = set()

    for raw in (
        tempfile.gettempdir(),
        os.environ.get("TEMP"),
        os.environ.get("TMP"),
        str(get_system_root() / "Temp"),
    ):
        if not raw:
            continue
        path = Path(raw)
        key = str(path.resolve()).lower() if path.exists() else raw.lower()
        if key not in seen and path.exists() and path.is_dir():
            seen.add(key)
            candidates.append(path)

    return candidates


def preview_temp_cleanup(directories: Iterable[Path] | None = None) -> CleanupPreview:
    """Calcula quantos arquivos temporários existem e quanto espaço ocupam."""
    dirs = list(directories) if directories is not None else get_safe_temp_directories()
    file_count = 0
    total_bytes = 0

    for root_dir in dirs:
        if not root_dir.exists():
            continue
        for dirpath, _dirnames, filenames in os.walk(root_dir, onerror=lambda _e: None):
            for name in filenames:
                fpath = Path(dirpath) / name
                try:
                    if not fpath.is_symlink():
                        total_bytes += fpath.stat().st_size
                        file_count += 1
                except OSError:
                    continue

    return CleanupPreview(directories=dirs, file_count=file_count, total_bytes=total_bytes)


def clean_temp_files(
    directories: Iterable[Path] | None = None,
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
) -> CleanupReport:
    """Remove apenas arquivos temporários desocupados, ignorando o que estiver em uso."""
    dirs = list(directories) if directories is not None else get_safe_temp_directories()
    removed_files = 0
    skipped_files = 0
    freed_bytes = 0

    if on_status:
        on_status("Limpando arquivos temporários do sistema com segurança...")

    for root_dir in dirs:
        if not root_dir.exists():
            continue
        if on_output:
            on_output(f"Verificando pasta temporária: {root_dir}")

        try:
            entries = list(root_dir.iterdir())
        except OSError:
            if on_output:
                on_output(f"Sem permissão para ler: {root_dir} (ignorado com segurança)")
            continue

        for entry in entries:
            try:
                if entry.is_symlink() or entry.is_file():
                    size = entry.stat().st_size if not entry.is_symlink() else 0
                    entry.unlink()
                    removed_files += 1
                    freed_bytes += size
                elif entry.is_dir():
                    dir_size = 0
                    dir_files = 0
                    for sub_root, _sub_dirs, sub_files in os.walk(entry, onerror=lambda _e: None):
                        for fname in sub_files:
                            try:
                                dir_size += (Path(sub_root) / fname).stat().st_size
                                dir_files += 1
                            except OSError:
                                pass
                    shutil.rmtree(entry)
                    removed_files += max(1, dir_files)
                    freed_bytes += dir_size
            except OSError:
                # Arquivo ou pasta em uso pelo Windows — ignorar sem erro
                skipped_files += 1

    if on_output:
        mb = round(freed_bytes / (1024 * 1024), 1)
        on_output(
            f"Limpeza finalizada: {removed_files} itens removidos, "
            f"{skipped_files} em uso ignorados, {mb} MB liberados."
        )

    return CleanupReport(
        removed_files=removed_files,
        skipped_files=skipped_files,
        freed_bytes=freed_bytes,
    )


def repair_network(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    admin_checker: Callable[[], bool] = is_admin,
) -> RepairReport:
    """Executa passos seguros para restaurar internet lenta ou instável."""
    steps_done: list[str] = []
    commands: list[tuple[str, list[str], bool]] = [
        ("Limpando cache de endereços da internet (DNS)...", ["ipconfig", "/flushdns"], False),
        ("Renovando a conexão com o roteador (IP)...", ["ipconfig", "/renew"], False),
        ("Redefinindo configurações de rede (Winsock)...", ["netsh", "winsock", "reset"], True),
    ]

    has_admin = admin_checker()
    any_failed = False

    for label, cmd, requires_admin in commands:
        if requires_admin and not has_admin:
            if on_output:
                on_output(
                    "Nota: o reset avançado (Winsock) exige Modo Administrador e foi pulado. "
                    "As etapas principais já foram aplicadas."
                )
            continue

        if on_status:
            on_status(label)
        if on_output:
            on_output(f"--- {label} ({' '.join(cmd)}) ---")

        result = runner(cmd, on_output, 120)
        stdout_lower = result.stdout.lower()
        # No Windows, ipconfig /renew pode retornar código 1 quando há adaptadores desconectados (ex.: Bluetooth/VPN),
        # mesmo tendo renovado o adaptador ativo (Wi-Fi/Cabo) com sucesso.
        partial_adapter_warning = (
            cmd == ["ipconfig", "/renew"]
            and (
                "mídia desconectada" in stdout_lower
                or "media disconnected" in stdout_lower
                or "endereço ipv4" in stdout_lower
                or "ipv4 address" in stdout_lower
            )
        )
        if result.ok or partial_adapter_warning:
            steps_done.append(label)
        elif cmd == ["ipconfig", "/renew"]:
            # Autocorreção: libera o IP atual e tenta renovar novamente
            if on_status:
                on_status("Renovação direta falhou — aplicando autocorreção de IP (release + renew)...")
            if on_output:
                on_output("--- Autocorreção: executando ipconfig /release + /renew ---")
            runner(["ipconfig", "/release"], on_output, 60)
            retry = runner(["ipconfig", "/renew"], on_output, 120)
            if retry.ok:
                steps_done.append(label)
            else:
                any_failed = True
        else:
            any_failed = True

    if not steps_done:
        return RepairReport(
            success=False,
            needs_admin=False,
            summary="Não foi possível concluir o reparo da rede. Verifique se o cabo ou Wi-Fi está ligado.",
            steps_completed=steps_done,
        )

    if any_failed:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary="Parte do reparo de rede foi concluída. Teste abrir um site agora; se continuar falhando, reinicie o roteador e o PC.",
            steps_completed=steps_done,
        )

    extra = (
        " Como o reset avançado foi aplicado, reiniciar o PC deixa o ajuste completo."
        if has_admin
        else ""
    )
    return RepairReport(
        success=True,
        needs_admin=False,
        summary=f"Pronto! Sua conexão de internet foi renovada com sucesso.{extra}",
        steps_completed=steps_done,
    )


def repair_windows_system(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    admin_checker: Callable[[], bool] = is_admin,
    supports_dism: bool | None = None,
) -> RepairReport:
    """Verifica e repara arquivos corrompidos do Windows (DISM + SFC no Win 8/10/11; SFC no Win 7)."""
    if not admin_checker():
        return RepairReport(
            success=False,
            needs_admin=True,
            summary=(
                "Para reparar arquivos do Windows, o aplicativo precisa ser aberto no Modo Administrador. "
                "Clique em 'Abrir como Administrador' e tente novamente."
            ),
            steps_completed=[],
        )

    use_dism = get_windows_info().supports_dism_restorehealth if supports_dism is None else supports_dism
    steps_done: list[str] = []

    if use_dism:
        steps = [
            (
                "Etapa 1 de 2: Verificando e reparando a imagem do Windows (DISM)...",
                ["DISM", "/Online", "/Cleanup-Image", "/RestoreHealth"],
            ),
            (
                "Etapa 2 de 2: Verificando arquivos corrompidos do sistema (SFC)...",
                ["sfc", "/scannow"],
            ),
        ]
    else:
        steps = [
            (
                "Verificando e reparando arquivos do sistema (SFC)...",
                ["sfc", "/scannow"],
            ),
        ]

    dism_failed = False
    for label, cmd in steps:
        if on_status:
            on_status(label)
        if on_output:
            on_output(f"--- {label} ---")

        result = runner(cmd, on_output, 1800)
        if result.ok:
            steps_done.append(label)
        elif cmd[0] == "DISM":
            # Autocorreção: se o DISM falhar (ex.: PC sem internet), continua para o reparo local SFC
            dism_failed = True
            if on_output:
                on_output(
                    "Aviso: o DISM não pôde concluir (pode exigir internet). "
                    "Prosseguindo automaticamente para o reparo local de arquivos (SFC)..."
                )
        else:
            return RepairReport(
                success=False,
                needs_admin=False,
                summary=(
                    "O reparo do Windows encontrou um problema durante a execução. "
                    "Você pode ver os detalhes técnicos abaixo ou reiniciar o computador e tentar novamente."
                ),
                steps_completed=steps_done,
            )

    if dism_failed:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary=(
                "O reparo local do Windows (SFC) foi concluído com sucesso! "
                "A etapa online (DISM) foi pulada automaticamente. Reinicie o PC para aplicar as correções."
            ),
            steps_completed=steps_done,
        )

    return RepairReport(
        success=True,
        needs_admin=False,
        summary="Reparo do Windows concluído com sucesso! Reinicie o computador para aplicar todas as correções.",
        steps_completed=steps_done,
    )


def create_restore_point(
    description: str = "HelpTI - Ponto de Seguranca",
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    admin_checker: Callable[[], bool] = is_admin,
) -> RepairReport:
    """Cria um Ponto de Restauração do Windows antes de alterações ou reparos profundos."""
    if not admin_checker():
        return RepairReport(
            success=False,
            needs_admin=True,
            summary=(
                "Para criar um Ponto de Restauração do Windows, abra o aplicativo no Modo Administrador."
            ),
            steps_completed=[],
        )

    safe_desc = description.replace("'", "").strip() or "Assistente do PC"
    if on_status:
        on_status("Criando Ponto de Restauração de segurança no Windows...")
    if on_output:
        on_output(f"--- Criando Ponto de Restauração: {safe_desc} ---")

    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        f"Checkpoint-Computer -Description '{safe_desc}' -RestorePointType 'MODIFY_SETTINGS'",
    ]
    result = runner(cmd, on_output, 180)
    if result.ok:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary="Ponto de Restauração criado com sucesso! Se precisar, você pode voltar o Windows para este estado.",
            steps_completed=["Ponto de Restauração criado"],
        )

    out_lower = result.stdout.lower()
    if "1440" in out_lower or "frequency" in out_lower or "24" in out_lower:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary="O Windows já possui um Ponto de Restauração recente criado nas últimas 24 horas.",
            steps_completed=["Ponto de Restauração recente já existente"],
        )

    return RepairReport(
        success=False,
        needs_admin=False,
        summary=(
            "Não foi possível criar o Ponto de Restauração agora (a Proteção do Sistema pode estar desativada no Windows). "
            "Você ainda pode continuar com os reparos normalmente."
        ),
        steps_completed=[],
    )


def repair_print_spooler(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    admin_checker: Callable[[], bool] = is_admin,
    spool_dir: Path | None = None,
) -> RepairReport:
    """Destrava filas de impressão presas reiniciando o Spooler e limpando jobs travados."""
    if not admin_checker():
        return RepairReport(
            success=False,
            needs_admin=True,
            summary=(
                "Para destravar a fila de impressão do Windows, abra o aplicativo no Modo Administrador."
            ),
            steps_completed=[],
        )

    steps_done: list[str] = []
    if on_status:
        on_status("Pausando o serviço de impressão do Windows...")
    if on_output:
        on_output("--- Parando serviço Spooler ---")
    runner(["net", "stop", "spooler"], on_output, 60)
    steps_done.append("Serviço de impressão pausado")

    target_spool = spool_dir or (get_system_root() / "System32" / "spool" / "PRINTERS")
    removed_jobs = 0
    if target_spool.exists():
        if on_status:
            on_status("Limpando documentos travados na fila de impressão...")
        try:
            for item in target_spool.iterdir():
                try:
                    if item.is_file():
                        item.unlink()
                        removed_jobs += 1
                except OSError:
                    pass
        except OSError:
            pass
    if on_output:
        on_output(f"Documentos travados removidos da fila: {removed_jobs}")
    steps_done.append(f"Fila limpa ({removed_jobs} item(ns))")

    if on_status:
        on_status("Reiniciando o serviço de impressão...")
    if on_output:
        on_output("--- Iniciando serviço Spooler ---")
    start_res = runner(["net", "start", "spooler"], on_output, 60)
    if start_res.ok:
        steps_done.append("Serviço de impressão reiniciado")
        return RepairReport(
            success=True,
            needs_admin=False,
            summary=(
                f"Fila de impressão destravada com sucesso! ({removed_jobs} documento(s) travado(s) removido(s)). "
                "Pode tentar imprimir novamente."
            ),
            steps_completed=steps_done,
        )

    return RepairReport(
        success=False,
        needs_admin=False,
        summary="Não foi possível reiniciar o serviço de impressão automaticamente. Reinicie o computador e tente imprimir novamente.",
        steps_completed=steps_done,
    )


def restart_windows_explorer(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
) -> RepairReport:
    """Reinicia a Barra de Tarefas e o Explorador do Windows (resolve congelamentos em segundos)."""
    if on_status:
        on_status("Reiniciando a Barra de Tarefas e o Explorador do Windows...")
    if on_output:
        on_output("--- Reiniciando explorer.exe ---")

    stop_res = runner(["taskkill", "/F", "/IM", "explorer.exe"], on_output, 20)
    # Inicia explorer.exe novamente via cmd start para não bloquear
    start_res = runner(["cmd", "/c", "start", "", "explorer.exe"], on_output, 20)

    if start_res.ok:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary="Pronto! A Barra de Tarefas e o Explorador do Windows foram reiniciados.",
            steps_completed=["explorer.exe reiniciado"],
        )

    return RepairReport(
        success=False,
        needs_admin=False,
        summary=f"Não foi possível reiniciar o Explorador automaticamente (código {stop_res.returncode}).",
        steps_completed=[],
    )


def reset_microsoft_store_cache(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
) -> RepairReport:
    """Limpa o cache da Microsoft Store (resolve loja travada ou downloads que não começam)."""
    if os.name == "nt" and runner is run_command_stream and shutil.which("wsreset.exe") is None:
        return RepairReport(
            success=False,
            needs_admin=False,
            summary="A Microsoft Store (wsreset.exe) não está presente nesta versão do Windows.",
            steps_completed=[],
        )

    if on_status:
        on_status("Limpando o cache da Microsoft Store...")
    if on_output:
        on_output("--- Executando wsreset.exe ---")

    res = runner(["cmd", "/c", "start", "", "wsreset.exe"], on_output, 30)
    if res.ok:
        return RepairReport(
            success=True,
            needs_admin=False,
            summary="Limpeza do cache da Microsoft Store iniciada! A loja vai abrir automaticamente em alguns segundos.",
            steps_completed=["Cache da Microsoft Store limpo"],
        )
    return RepairReport(
        success=False,
        needs_admin=False,
        summary="Não foi possível executar o reset da Microsoft Store neste Windows.",
        steps_completed=[],
    )
