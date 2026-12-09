"""Scanner preciso de segurança e atividades suspeitas ocultas no Windows.

Detecta sinais reais de apps maliciosos, adware, mineradores e persistência oculta:
1. Status da proteção nativa (Windows Defender).
2. Processos impostores do Windows (ex.: svchost.exe rodando fora de System32).
3. Processos suspeitos rodando de pastas temporárias/públicas, scripts ofuscados ou PUPs/mineradores conhecidos.
4. Entradas suspeitas na inicialização do Windows (Registro Run e pasta Inicializar).
5. Tarefas agendadas (Scheduled Tasks) suspeitas fora da Microsoft.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .compat import get_system_root
from .runner import CommandResult, LogCallback, run_command_stream

RunnerFn = Callable[[Sequence[str], LogCallback | None, int | None], CommandResult]
StatusCallback = Callable[[str], None]

# Processos críticos do Windows que NUNCA devem rodar fora de System32 / Windows
WINDOWS_CORE_PROCESSES: dict[str, tuple[str, ...]] = {
    "svchost.exe": (r"\windows\system32\svchost.exe", r"\windows\syswow64\svchost.exe"),
    "lsass.exe": (r"\windows\system32\lsass.exe",),
    "csrss.exe": (r"\windows\system32\csrss.exe",),
    "winlogon.exe": (r"\windows\system32\winlogon.exe",),
    "services.exe": (r"\windows\system32\services.exe",),
    "smss.exe": (r"\windows\system32\smss.exe",),
    "explorer.exe": (r"\windows\explorer.exe",),
    "taskhostw.exe": (r"\windows\system32\taskhostw.exe",),
}

# Nomes conhecidos de mineradores, adwares, hijackers e falsos otimizadores
KNOWN_PUP_AND_MALWARE_SIGNATURES: dict[str, tuple[str, str]] = {
    "xmrig": ("Alto", "Possível minerador de criptomoedas (XMRig) consumindo o processador em segundo plano."),
    "minergate": ("Alto", "Possível minerador de criptomoedas rodando sem necessidade."),
    "cpuminer": ("Alto", "Possível minerador de criptomoedas consumindo CPU ocultamente."),
    "segurazo": ("Alto", "Falso antivírus / adware conhecido (Segurazo / SAntivirus)."),
    "santivirus": ("Alto", "Falso antivírus / adware conhecido (SAntivirus)."),
    "bytefence": ("Médio", "Software indesejado (adware/PUP) frequentemente instalado junto com outros programas."),
    "webcompanion": ("Médio", "Adware conhecido (Lavasoft WebCompanion) que altera tráfego e navegador."),
    "hao123": ("Médio", "Sequestrador de navegador conhecido (Hao123)."),
    "baidu": ("Médio", "Software potencialmente indesejado associado a barras e lentidão."),
    "browserassistant": ("Médio", "Extensão/assistente de navegador indesejado (adware)."),
    "pcaccelerate": ("Médio", "Falso otimizador que exibe alertas enganosos para vender licença."),
    "restoro": ("Médio", "Otimizador comercial agressivo (PUP) que costuma exibir falsos alertas."),
    "reimage": ("Médio", "Otimizador comercial agressivo (PUP) com alertas enganosos."),
    "driverbooster": ("Médio", "Atualizador de drivers de terceiros que costuma instalar programas extras."),
}

# Pastas onde programas legítimos instalados normalmente NÃO ficam rodando continuamente
SUSPICIOUS_PATH_FRAGMENTS: tuple[str, ...] = (
    "\\appdata\\local\\temp\\",
    "\\windows\\temp\\",
    "\\users\\public\\",
    "\\downloads\\",
    "\\recycle.bin\\",
)

# Padrões clássicos de comandos maliciosos ou ofuscados em PowerShell / scripts
OBFUSCATED_CMD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\s-(enc|encodedcommand)\s+[a-z0-9+/=]{20,}", re.IGNORECASE),
    re.compile(r"frombase64string\s*\(", re.IGNORECASE),
    re.compile(r"(downloadstring|downloadfile)\s*\(", re.IGNORECASE),
    re.compile(r"invoke-expression|\biex\b", re.IGNORECASE),
    re.compile(r"mshta(\.exe)?\s+https?://", re.IGNORECASE),
)

SCRIPT_HOSTS = {"powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe", "mshta.exe"}


@dataclass(frozen=True)
class SecurityFinding:
    """Um item suspeito detectado na varredura, com explicação clara para leigos."""

    category: str          # "Processo", "Inicialização", "Tarefa Agendada", "Windows Defender"
    severity: str          # "Alto", "Médio", "Info"
    name: str
    reason: str
    location: str = ""
    pid: int | None = None
    registry_hive: str | None = None
    registry_value: str | None = None


@dataclass(frozen=True)
class DefenderStatus:
    """Resumo do estado do Windows Defender."""

    available: bool
    realtime_enabled: bool
    antivirus_enabled: bool
    signatures_age_days: int | None = None


@dataclass(frozen=True)
class SecurityScanReport:
    """Resultado completo da varredura de segurança."""

    defender: DefenderStatus
    findings: list[SecurityFinding] = field(default_factory=list)
    processes_scanned: int = 0
    startup_items_scanned: int = 0
    tasks_scanned: int = 0

    @property
    def high_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "Alto")

    @property
    def medium_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "Médio")

    @property
    def summary(self) -> str:
        if not self.findings:
            return (
                f"Tudo limpo! Analisamos {self.processes_scanned} processos, "
                f"{self.startup_items_scanned} itens de inicialização e {self.tasks_scanned} tarefas agendadas. "
                "Nenhuma atividade suspeita foi encontrada."
            )
        return (
            f"Encontramos {len(self.findings)} ponto(s) de atenção "
            f"({self.high_count} risco alto, {self.medium_count} risco médio). "
            "Revise a lista abaixo com calma."
        )


def _match_known_pup(text: str) -> tuple[str, str] | None:
    lower = text.lower()
    for signature, info in KNOWN_PUP_AND_MALWARE_SIGNATURES.items():
        if signature in lower:
            return info
    return None


def analyze_process_entry(
    name: str,
    exe_path: str,
    cmdline: str,
    pid: int | None = None,
) -> SecurityFinding | None:
    """Avalia um processo individual e retorna um SecurityFinding se houver indício real de risco."""
    proc_name = (name or "").strip()
    lower_name = proc_name.lower()
    lower_path = (exe_path or "").strip().lower()
    lower_cmd = (cmdline or "").strip().lower()

    # 1. Impostor de processo crítico do Windows fora de System32 / Windows
    if lower_name in WINDOWS_CORE_PROCESSES and lower_path:
        valid_suffixes = WINDOWS_CORE_PROCESSES[lower_name]
        if not any(lower_path.endswith(suffix) for suffix in valid_suffixes):
            return SecurityFinding(
                category="Processo",
                severity="Alto",
                name=proc_name,
                reason=(
                    f"Este programa está usando o nome '{proc_name}' (que pertence ao Windows), "
                    "mas está rodando fora da pasta oficial do sistema. Isso é um forte sinal de malware disfarçado."
                ),
                location=exe_path,
                pid=pid,
            )

    # 2. Assinaturas conhecidas de mineradores / adware / falsos antivírus
    pup = _match_known_pup(f"{proc_name} {exe_path} {cmdline}")
    if pup:
        severity, reason = pup
        return SecurityFinding(
            category="Processo",
            severity=severity,
            name=proc_name,
            reason=reason,
            location=exe_path or cmdline,
            pid=pid,
        )

    # 3. Comandos ofuscados / download remoto direto em PowerShell, mshta ou wscript
    if lower_name in SCRIPT_HOSTS and cmdline:
        for pattern in OBFUSCATED_CMD_PATTERNS:
            if pattern.search(cmdline):
                return SecurityFinding(
                    category="Processo",
                    severity="Alto",
                    name=proc_name,
                    reason=(
                        "Um script oculto está executando código codificado ou baixando conteúdo diretamente da internet "
                        "em segundo plano — técnica muito usada por vírus e trojans."
                    ),
                    location=cmdline[:220],
                    pid=pid,
                )

    # 4. Executável rodando diretamente de pasta temporária, Downloads ou Pasta Pública
    if lower_path:
        for frag in SUSPICIOUS_PATH_FRAGMENTS:
            if frag in lower_path:
                # Ignora instaladores oficiais conhecidos do próprio winget/Windows durante instalação
                if any(ok in lower_path for ok in ("winget", "microsoft", "setup", "update")):
                    return None
                return SecurityFinding(
                    category="Processo",
                    severity="Médio",
                    name=proc_name,
                    reason=(
                        "Este programa está rodando diretamente de uma pasta temporária, Downloads ou pasta pública "
                        "em vez de 'Arquivos de Programas'. Verifique se você realmente reconhece esse aplicativo."
                    ),
                    location=exe_path,
                    pid=pid,
                )

    return None


def analyze_startup_entry(
    value_name: str,
    command: str,
    hive: str = "HKCU",
) -> SecurityFinding | None:
    """Avalia uma entrada da inicialização automática do Windows."""
    combined = f"{value_name} {command}"
    lower_cmd = command.lower()

    pup = _match_known_pup(combined)
    if pup:
        severity, reason = pup
        return SecurityFinding(
            category="Inicialização",
            severity=severity,
            name=value_name,
            reason=f"Inicia automaticamente com o Windows: {reason}",
            location=command,
            registry_hive=hive,
            registry_value=value_name,
        )

    for pattern in OBFUSCATED_CMD_PATTERNS:
        if pattern.search(command):
            return SecurityFinding(
                category="Inicialização",
                severity="Alto",
                name=value_name,
                reason=(
                    "Entrada de inicialização executa um script oculto/ofuscado toda vez que o computador liga. "
                    "Forte indício de persistência maliciosa."
                ),
                location=command[:220],
                registry_hive=hive,
                registry_value=value_name,
            )

    if any(host in lower_cmd for host in ("mshta", "wscript", "cscript", "powershell -w hidden", "powershell.exe -w hidden")):
        return SecurityFinding(
            category="Inicialização",
            severity="Alto",
            name=value_name,
            reason="Este item inicia um script em segundo plano toda vez que o Windows liga.",
            location=command[:220],
            registry_hive=hive,
            registry_value=value_name,
        )

    for frag in SUSPICIOUS_PATH_FRAGMENTS:
        if frag in lower_cmd:
            return SecurityFinding(
                category="Inicialização",
                severity="Médio",
                name=value_name,
                reason="Inicia automaticamente um arquivo localizado em pasta temporária, Downloads ou pública.",
                location=command[:220],
                registry_hive=hive,
                registry_value=value_name,
            )

    return None


def analyze_scheduled_task(task_name: str, task_path: str, execute: str, arguments: str) -> SecurityFinding | None:
    """Avalia uma tarefa agendada não-Microsoft procurando persistência oculta."""
    if task_path.lower().startswith("\\microsoft\\"):
        return None

    full_cmd = f"{execute} {arguments}".strip()
    lower_cmd = full_cmd.lower()

    pup = _match_known_pup(f"{task_name} {full_cmd}")
    if pup:
        severity, reason = pup
        return SecurityFinding(
            category="Tarefa Agendada",
            severity=severity,
            name=task_name,
            reason=f"Tarefa agendada oculta: {reason}",
            location=full_cmd[:220],
        )

    for pattern in OBFUSCATED_CMD_PATTERNS:
        if pattern.search(full_cmd):
            return SecurityFinding(
                category="Tarefa Agendada",
                severity="Alto",
                name=task_name,
                reason="Tarefa agendada executa comando ofuscado ou baixa scripts da internet periodicamente.",
                location=full_cmd[:220],
            )

    for frag in SUSPICIOUS_PATH_FRAGMENTS:
        if frag in lower_cmd:
            return SecurityFinding(
                category="Tarefa Agendada",
                severity="Médio",
                name=task_name,
                reason="Tarefa agendada dispara um arquivo dentro de pasta temporária, Downloads ou pública.",
                location=full_cmd[:220],
            )

    return None


def _run_ps_json(ps_script: str, runner: RunnerFn = run_command_stream) -> Any:
    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        ps_script,
    ]
    res = runner(cmd, None, 45)
    if not res.ok or not res.stdout.strip():
        return None
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError:
        return None


def check_windows_defender(runner: RunnerFn = run_command_stream) -> DefenderStatus:
    """Consulta o status da proteção em tempo real do Windows Defender."""
    data = _run_ps_json(
        "Get-MpComputerStatus | Select-Object RealTimeProtectionEnabled, AntivirusEnabled, AntivirusSignatureAge | ConvertTo-Json -Compress",
        runner=runner,
    )
    if not isinstance(data, dict):
        return DefenderStatus(available=False, realtime_enabled=False, antivirus_enabled=False)

    age = data.get("AntivirusSignatureAge")
    return DefenderStatus(
        available=True,
        realtime_enabled=bool(data.get("RealTimeProtectionEnabled", False)),
        antivirus_enabled=bool(data.get("AntivirusEnabled", False)),
        signatures_age_days=int(age) if isinstance(age, (int, float)) else None,
    )


def _collect_startup_entries() -> list[tuple[str, str, str]]:
    """Lê entradas de inicialização do Registro (HKCU/HKLM Run) e pasta Inicializar."""
    entries: list[tuple[str, str, str]] = []
    if os.name == "nt":
        try:
            import winreg

            targets = [
                ("HKCU", winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
                ("HKLM", winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run"),
            ]
            for hive_name, root, subkey in targets:
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        idx = 0
                        while True:
                            try:
                                val_name, val_data, _ = winreg.EnumValue(key, idx)
                                entries.append((hive_name, str(val_name), str(val_data)))
                                idx += 1
                            except OSError:
                                break
                except OSError:
                    continue
        except ImportError:
            pass

        appdata = os.environ.get("APPDATA")
        if appdata:
            startup_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            if startup_dir.exists():
                for item in startup_dir.iterdir():
                    if item.is_file() and item.name.lower() != "desktop.ini":
                        entries.append(("STARTUP_FOLDER", item.name, str(item)))

    return entries


def run_security_scan(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
) -> SecurityScanReport:
    """Executa uma varredura completa de segurança (Defender + Processos + Inicialização + Tarefas)."""
    findings: list[SecurityFinding] = []

    # 1. Windows Defender
    if on_status:
        on_status("Etapa 1 de 4: Verificando a proteção do Windows Defender...")
    defender = check_windows_defender(runner=runner)
    if defender.available and not defender.realtime_enabled:
        findings.append(
            SecurityFinding(
                category="Windows Defender",
                severity="Alto",
                name="Proteção em Tempo Real desativada",
                reason=(
                    "A proteção contra vírus em tempo real do Windows Defender está desligada. "
                    "Se você não usa outro antivírus pago, reative-a em 'Segurança do Windows'."
                ),
            )
        )
    elif defender.available and defender.signatures_age_days is not None and defender.signatures_age_days > 14:
        findings.append(
            SecurityFinding(
                category="Windows Defender",
                severity="Médio",
                name="Definições de vírus desatualizadas",
                reason=f"O banco de dados de vírus do Windows não é atualizado há {defender.signatures_age_days} dias.",
            )
        )

    # 2. Processos em execução
    if on_status:
        on_status("Etapa 2 de 4: Analisando processos rodando em segundo plano...")
    raw_procs = _run_ps_json(
        "Get-CimInstance Win32_Process | Select-Object Name, ProcessId, ExecutablePath, CommandLine | ConvertTo-Json -Compress",
        runner=runner,
    )
    proc_list = raw_procs if isinstance(raw_procs, list) else ([raw_procs] if isinstance(raw_procs, dict) else [])
    for proc in proc_list:
        finding = analyze_process_entry(
            name=str(proc.get("Name") or ""),
            exe_path=str(proc.get("ExecutablePath") or ""),
            cmdline=str(proc.get("CommandLine") or ""),
            pid=proc.get("ProcessId"),
        )
        if finding:
            findings.append(finding)
            if on_output:
                on_output(f"[SUSPEITO - {finding.severity}] Processo: {finding.name} ({finding.location})")

    # 3. Inicialização automática
    if on_status:
        on_status("Etapa 3 de 4: Verificando programas ocultos na inicialização do Windows...")
    startup_entries = _collect_startup_entries()
    for hive, val_name, cmd in startup_entries:
        finding = analyze_startup_entry(val_name, cmd, hive=hive)
        if finding:
            findings.append(finding)
            if on_output:
                on_output(f"[SUSPEITO - {finding.severity}] Inicialização ({hive}): {finding.name}")

    # 4. Tarefas agendadas suspeitas
    if on_status:
        on_status("Etapa 4 de 4: Conferindo tarefas agendadas ocultas...")
    raw_tasks = _run_ps_json(
        "Get-ScheduledTask | Where-Object {$_.State -ne 'Disabled' -and $_.TaskPath -notlike '\\Microsoft\\*'} | "
        "ForEach-Object { $a = $_.Actions | Select-Object -First 1; "
        "[PSCustomObject]@{ TaskName=$_.TaskName; TaskPath=$_.TaskPath; Execute=$a.Execute; Arguments=$a.Arguments } } | "
        "ConvertTo-Json -Compress",
        runner=runner,
    )
    task_list = raw_tasks if isinstance(raw_tasks, list) else ([raw_tasks] if isinstance(raw_tasks, dict) else [])
    for task in task_list:
        finding = analyze_scheduled_task(
            task_name=str(task.get("TaskName") or ""),
            task_path=str(task.get("TaskPath") or ""),
            execute=str(task.get("Execute") or ""),
            arguments=str(task.get("Arguments") or ""),
        )
        if finding:
            findings.append(finding)
            if on_output:
                on_output(f"[SUSPEITO - {finding.severity}] Tarefa: {finding.name}")

    # Ordena por gravidade (Alto -> Médio -> Info)
    severity_order = {"Alto": 0, "Médio": 1, "Info": 2}
    findings.sort(key=lambda f: severity_order.get(f.severity, 3))

    if on_output:
        on_output(
            f"--- Varredura finalizada: {len(proc_list)} processos, {len(startup_entries)} itens de inicialização, "
            f"{len(task_list)} tarefas verificadas. {len(findings)} alerta(s). ---"
        )

    return SecurityScanReport(
        defender=defender,
        findings=findings,
        processes_scanned=len(proc_list),
        startup_items_scanned=len(startup_entries),
        tasks_scanned=len(task_list),
    )


def terminate_suspicious_process(
    pid: int,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
) -> tuple[bool, str]:
    """Encerra de forma segura um processo suspeito pelo PID."""
    res = runner(["taskkill", "/PID", str(pid), "/F"], on_output, 30)
    if res.ok:
        return True, f"Processo (PID {pid}) encerrado com sucesso."
    return False, f"Não foi possível encerrar o processo (PID {pid}). Pode ser necessário rodar como Administrador."


def disable_startup_registry_entry(hive: str, value_name: str) -> tuple[bool, str]:
    """Remove uma entrada suspeita de inicialização do Registro (HKCU/HKLM Run)."""
    if os.name != "nt":
        return False, "Recurso disponível apenas no Windows."
    try:
        import winreg

        root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        subkey = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, value_name)
        return True, f"Entrada '{value_name}' removida da inicialização do Windows."
    except PermissionError:
        return False, "Sem permissão para alterar essa entrada. Abra o aplicativo como Administrador."
    except FileNotFoundError:
        return True, f"A entrada '{value_name}' já havia sido removida."
    except Exception as exc:
        return False, f"Não foi possível remover '{value_name}': {exc}"


def run_defender_quick_scan(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
) -> tuple[bool, str]:
    """Dispara a verificação rápida oficial do Windows Defender."""
    if on_status:
        on_status("Executando verificação rápida de vírus com o Windows Defender...")
    if on_output:
        on_output("--- Iniciando Windows Defender QuickScan ---")

    cmd = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        "Start-MpScan -ScanType QuickScan",
    ]
    res = runner(cmd, on_output, 900)
    if res.ok:
        return True, "Verificação rápida do Windows Defender concluída com sucesso!"
    return (
        False,
        "Não foi possível iniciar o Windows Defender diretamente (outro antivírus pode estar gerenciando a proteção).",
    )
