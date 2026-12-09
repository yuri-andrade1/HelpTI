"""Executor seguro de comandos do sistema sem janelas de terminal piscando."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from typing import Callable, Sequence

LogCallback = Callable[[str], None]

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
_SPINNER_ONLY_RE = re.compile(r"^[\s\-\\|/\u2588\u2591\u2592\u2593]+$")


@dataclass(frozen=True)
class CommandResult:
    """Resultado padronizado de um comando do sistema."""

    command: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def _hidden_creation_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def decode_console_bytes(raw: bytes) -> str:
    """Decodifica saída de comandos do Windows tratando UTF-16 (SFC), UTF-8 e OEM (pt-BR)."""
    if not raw:
        return ""

    # Ferramentas como sfc /scannow escrevem UTF-16LE (com bytes nulos intercalados)
    if b"\x00" in raw:
        cleaned = raw.replace(b"\x00", b"")
        try:
            return raw.decode("utf-16-le", errors="strict")
        except UnicodeDecodeError:
            raw = cleaned

    for enc in ("utf-8", "oem", "cp850", "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue

    return raw.decode("utf-8", errors="replace")


def clean_console_line(text: str) -> str:
    """Remove códigos ANSI, caracteres de controle e ruído de spinners."""
    text = text.replace("\x00", "")
    text = _ANSI_RE.sub("", text).strip()
    if not text or _SPINNER_ONLY_RE.match(text):
        return ""
    return text


def run_command_stream(
    command: Sequence[str],
    on_output: LogCallback | None = None,
    timeout: int | None = 600,
) -> CommandResult:
    """Executa um comando com saída em tempo real, ocultando janelas de console."""
    cmd_list = list(command)
    stdout_lines: list[str] = []

    try:
        process = subprocess.Popen(
            cmd_list,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=_hidden_creation_flags(),
        )
    except FileNotFoundError:
        msg = f"Comando não encontrado: {cmd_list[0]}"
        if on_output:
            on_output(msg)
        return CommandResult(command=cmd_list, returncode=127, stdout="", stderr=msg)
    except Exception as exc:
        msg = f"Não foi possível iniciar o comando: {exc}"
        if on_output:
            on_output(msg)
        return CommandResult(command=cmd_list, returncode=1, stdout="", stderr=msg)

    try:
        assert process.stdout is not None
        for raw_line in iter(process.stdout.readline, b""):
            decoded = decode_console_bytes(raw_line)
            for segment in re.split(r"[\r\n]+", decoded):
                line = clean_console_line(segment)
                if line:
                    stdout_lines.append(line)
                    if on_output:
                        on_output(line)
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        msg = "A operação demorou mais do que o esperado e foi interrompida por segurança."
        if on_output:
            on_output(msg)
        return CommandResult(
            command=cmd_list,
            returncode=124,
            stdout="\n".join(stdout_lines),
            stderr=msg,
        )

    return CommandResult(
        command=cmd_list,
        returncode=returncode,
        stdout="\n".join(stdout_lines),
        stderr="",
    )
