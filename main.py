"""Ponto de entrada do Assistente do PC com proteção e autocorreção na inicialização."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from tkinter import messagebox

from assistente_pc.core.self_heal import load_or_repair_config, run_self_check, write_error_log
from assistente_pc.ui.app import run_app


def _install_global_error_hooks() -> None:
    def _sys_hook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        write_error_log("sys.excepthook", exc_value)

    def _thread_hook(args: threading.ExceptHookArgs) -> None:
        if args.exc_value is not None:
            write_error_log(f"thread:{args.thread.name if args.thread else 'unknown'}", args.exc_value)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook


def main() -> None:
    _install_global_error_hooks()
    run_self_check(repair_winget=False)

    try:
        run_app()
    except Exception as first_exc:
        # Autocorreção na inicialização: grava log, restaura config padrão e tenta abrir mais 1 vez
        log_path = write_error_log("startup_first_attempt", first_exc)
        load_or_repair_config()
        try:
            run_app()
        except Exception as second_exc:
            write_error_log("startup_retry_failed", second_exc)
            try:
                root = tk.Tk()
                root.withdraw()
                messagebox.showerror(
                    "HelpTI — Erro ao abrir",
                    "Não foi possível iniciar a interface gráfica mesmo após a tentativa de autocorreção.\n\n"
                    f"Os detalhes técnicos foram salvos em:\n{log_path}",
                )
                root.destroy()
            except Exception:
                pass


if __name__ == "__main__":
    main()
