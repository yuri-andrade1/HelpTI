"""Interface nativa Windows 11 Fluent Design (Preto Carbono & Azul Azure) do Assistente do PC."""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk

from assistente_pc import __version__
from assistente_pc.core.compat import APP_INSTALLER_STORE_URI
from assistente_pc.core.diagnostics import SystemHealth, build_support_summary, get_system_health
from assistente_pc.core.hardware import (
    MachineSpecs,
    format_machine_specs_text,
    get_machine_specs,
    test_internet_ping,
)
from assistente_pc.core.privileges import is_admin, relaunch_as_admin
from assistente_pc.core.repairs import (
    CleanupPreview,
    clean_temp_files,
    create_restore_point,
    preview_temp_cleanup,
    repair_network,
    repair_print_spooler,
    repair_windows_system,
    reset_microsoft_store_cache,
    restart_windows_explorer,
)
from assistente_pc.core.security import (
    SecurityFinding,
    SecurityScanReport,
    disable_startup_registry_entry,
    run_defender_quick_scan,
    run_security_scan,
    terminate_suspicious_process,
)
from assistente_pc.core.self_heal import load_or_repair_config, run_self_check, write_error_log
from assistente_pc.core.software import (
    SOFTWARE_CATALOG,
    SOFTWARE_PRESETS,
    SoftwareItem,
    SoftwarePreset,
    export_software_bundle,
    get_catalog_by_category,
    get_preset_by_key,
    import_software_bundle,
    install_software_list,
    open_official_downloads,
    upgrade_all_software,
)
from assistente_pc.core.startup import (
    StartupApp,
    disable_user_startup_app,
    enable_user_startup_app,
    list_user_startup_apps,
)
from assistente_pc.core.symptoms import SYMPTOM_CATALOG, SymptomItem
from assistente_pc.ui import theme as T
from assistente_pc.ui.widgets import RadialGauge, bind_card_hover, create_brand_emblem, get_asset_path


STATUS_STYLES = {
    "Bom": (T.SUCCESS_BG, T.SUCCESS_FG, T.ACCENT_LIGHT),
    "Atenção": (T.WARNING_BG, T.WARNING_FG, T.WARNING_FG),
    "Crítico": (T.DANGER_BG, T.DANGER_FG, T.DANGER_FG),
}


def _center_window(window: tk.Misc, width: int, height: int) -> None:
    window.update_idletasks()
    sw = window.winfo_screenwidth()
    sh = window.winfo_screenheight()
    x = max(20, (sw - width) // 2)
    y = max(20, (sh - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}")


def _compute_health_score(health: SystemHealth) -> int:
    """Calcula um índice simples de 0 a 100 para o medidor principal de saúde."""
    disk_penalty = max(0.0, health.disk_percent - 55.0) * 0.9
    ram_penalty = max(0.0, health.ram_percent - 60.0) * 0.6
    winget_penalty = 8.0 if (health.supports_winget and not health.winget_available) else 0.0
    score = 100.0 - disk_penalty - ram_penalty - winget_penalty
    return int(max(15, min(100, round(score))))


def _gauge_color(percent: float) -> str:
    if percent >= 90:
        return T.DANGER_FG
    if percent >= 80:
        return T.WARNING_FG
    return T.ACCENT_LIGHT


class AssistentePCApp(ctk.CTk):
    """Aplicativo desktop nativo estilo Windows 11 (Preto Carbono & Azul Azure)."""

    def __init__(self) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HelpTI.App.1")
            except Exception:
                pass
        super().__init__()

        T.Typography.detect()
        _, config_repaired = load_or_repair_config()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("HelpTI")
        self.configure(fg_color=T.BG_CANVAS)
        self.minsize(960, 640)

        self._is_busy = False
        self._action_buttons: list[ctk.CTkButton] = []
        self._nav_items: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame, ctk.CTkLabel, ctk.CTkLabel]] = {}
        self._pages: dict[str, ctk.CTkScrollableFrame] = {}
        self._page_builders: dict[str, Callable[[], None]] = {}
        self._active_page = "inicio"
        self._last_health: SystemHealth | None = None
        self._last_specs: MachineSpecs | None = None
        self._pulse_after_id: str | None = None
        self._pulse_state = False
        self._log_buffer: list[str] = []
        self._log_box: ctk.CTkTextbox | None = None
        self._search_after_id: str | None = None
        self._software_sections: list[tuple[str, ctk.CTkLabel, ctk.CTkFrame, list[tuple[SoftwareItem, ctk.CTkFrame]]]] = []
        self._brand_img = create_brand_emblem(40)

        # Catálogo embutido de programas
        self._software_vars: dict[str, tuple[tk.BooleanVar, SoftwareItem]] = {}
        self._search_var = tk.StringVar(value="")
        self._category_filter = tk.StringVar(value="Todas as categorias")
        for item in SOFTWARE_CATALOG:
            var = tk.BooleanVar(value=False)
            var.trace_add("write", lambda *_: self._update_selected_count())
            self._software_vars[item.winget_id] = (var, item)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_layout()
        self._select_page("inicio")
        self.refresh_health()

        if config_repaired:
            self._set_status(
                "Autocorreção: restauramos a configuração do aplicativo automaticamente.",
                tone="success",
            )

        _center_window(self, 1100, 720)
        self._apply_window_icon()
        self.after(250, self._apply_window_icon)
        T.apply_native_dark_titlebar(self, T.BG_RAIL)
        self.deiconify()
        self.lift()
        self.focus_force()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))

    def _apply_window_icon(self) -> None:
        ico_path = get_asset_path("logo.ico")
        if ico_path.exists():
            try:
                self.iconbitmap(default=str(ico_path))
                self.wm_iconbitmap(str(ico_path))
            except Exception:
                pass

    def report_callback_exception(self, exc, val, tb) -> None:
        log_path = write_error_log("ui_callback", val if isinstance(val, BaseException) else str(val))
        if self._is_busy:
            self._set_busy(False)
        self._set_status(
            "O aplicativo detectou e conteve um erro inesperado. Você pode continuar usando normalmente.",
            tone="warning",
        )
        messagebox.showwarning(
            "Autocorreção ativada",
            "Ocorreu um erro inesperado, mas o HelpTI se recuperou automaticamente.\n\n"
            f"Log salvo em: {log_path}",
            parent=self,
        )

    def _on_close(self) -> None:
        if self._is_busy:
            confirm = messagebox.askyesno(
                "Operação em andamento",
                "Há uma automação sendo executada no momento. Fechar agora pode interromper o processo.\n\n"
                "Deseja fechar mesmo assim?",
                parent=self,
            )
            if not confirm:
                return
        self.destroy()

    def _icon_font(self, size: int = 16) -> ctk.CTkFont:
        fam = T.Typography.icon_font or T.Typography.body
        return ctk.CTkFont(family=fam, size=size)

    # ------------------------------------------------------------------
    # Estrutura principal: WinUI NavigationView + Coluna Central + Rodapé
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # 1. Rail de navegação esquerdo (Carbono profundo #0B0B0D)
        rail = ctk.CTkFrame(
            self,
            width=232,
            corner_radius=0,
            fg_color=T.BG_RAIL,
            border_width=0,
        )
        rail.grid(row=0, column=0, rowspan=2, sticky="nsw")
        rail.grid_propagate(False)
        rail.grid_rowconfigure(9, weight=1)
        rail.grid_columnconfigure(0, weight=1)

        # Linha divisória vertical sutil à direita do rail
        divider = ctk.CTkFrame(self, width=1, corner_radius=0, fg_color=T.BORDER_SUBTLE)
        divider.grid(row=0, column=0, rowspan=2, sticky="nse")

        # Identidade da marca no topo
        brand = ctk.CTkFrame(rail, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 22))

        ctk.CTkLabel(brand, text="", image=self._brand_img).grid(row=0, column=0, rowspan=2, padx=(0, 12))

        ctk.CTkLabel(
            brand,
            text="HelpTI",
            font=ctk.CTkFont(family=T.Typography.display, size=17, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=1, sticky="sw")

        ctk.CTkLabel(
            brand,
            text=f"Assistente do PC  •  v{__version__}",
            font=ctk.CTkFont(family=T.Typography.body, size=11),
            text_color=T.TEXT_MUTED,
            anchor="w",
        ).grid(row=1, column=1, sticky="nw")

        nav_defs = [
            ("inicio", "Início", "home"),
            ("meupc", "Meu PC", "pc"),
            ("programas", "Programas", "apps"),
            ("limpeza", "Limpeza", "clean"),
            ("reparos", "Reparos", "repair"),
            ("seguranca", "Verificação", "shield"),
            ("autoreparo", "Auto-reparo", "spark"),
        ]
        for idx, (key, label, icon_name) in enumerate(nav_defs, start=1):
            row_frame = ctk.CTkFrame(
                rail,
                fg_color="transparent",
                corner_radius=8,
                height=44,
                cursor="hand2",
            )
            row_frame.grid(row=idx, column=0, sticky="ew", padx=12, pady=3)
            row_frame.grid_columnconfigure(2, weight=1)
            row_frame.grid_propagate(False)

            pill = ctk.CTkFrame(row_frame, width=3, height=20, corner_radius=2, fg_color="transparent")
            pill.grid(row=0, column=0, padx=(6, 10), pady=12)

            icon_lbl = ctk.CTkLabel(
                row_frame,
                text=T.Typography.glyph(icon_name),
                font=self._icon_font(16),
                text_color=T.TEXT_SECONDARY,
                fg_color="transparent",
                width=24,
                cursor="hand2",
            )
            icon_lbl.grid(row=0, column=1, padx=(0, 10), pady=10)

            text_lbl = ctk.CTkLabel(
                row_frame,
                text=label,
                font=ctk.CTkFont(family=T.Typography.body, size=14),
                text_color=T.TEXT_SECONDARY,
                fg_color="transparent",
                anchor="w",
                cursor="hand2",
            )
            text_lbl.grid(row=0, column=2, sticky="ew", padx=(0, 12), pady=10)

            self._nav_items[key] = (row_frame, pill, icon_lbl, text_lbl)
            self._bind_nav_item(key, row_frame, pill, icon_lbl, text_lbl)

        # Rodapé da barra lateral: Modo Administrador
        admin_card = ctk.CTkFrame(
            rail,
            corner_radius=10,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        admin_card.grid(row=10, column=0, sticky="ew", padx=14, pady=16)
        admin_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            admin_card,
            text=T.Typography.glyph("admin"),
            font=self._icon_font(15),
            text_color=T.SUCCESS_FG if is_admin() else T.ACCENT_LIGHT,
        ).grid(row=0, column=0, padx=(12, 8), pady=(12, 4))

        ctk.CTkLabel(
            admin_card,
            text="Administrador" if is_admin() else "Modo Padrão",
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            text_color=T.SUCCESS_FG if is_admin() else T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=1, sticky="w", pady=(12, 4))

        if is_admin():
            ctk.CTkLabel(
                admin_card,
                text="Privilégios elevados ativos.",
                font=ctk.CTkFont(family=T.Typography.body, size=11),
                text_color=T.TEXT_SECONDARY,
                anchor="w",
            ).grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 12))
        else:
            ctk.CTkButton(
                admin_card,
                text="Elevar permissão",
                height=32,
                corner_radius=7,
                fg_color=T.ACCENT_TINT,
                hover_color=T.ACCENT,
                border_width=1,
                border_color=T.ACCENT_BORDER,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
                command=self._handle_relaunch_admin,
            ).grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(4, 10))

        # 2. Host de páginas
        self._content_host = ctk.CTkFrame(self, fg_color=T.BG_CANVAS, corner_radius=0)
        self._content_host.grid(row=0, column=1, sticky="nsew")
        self._content_host.grid_columnconfigure(0, weight=1)
        self._content_host.grid_rowconfigure(0, weight=1)

        # Carregamento sob demanda (Lazy Loading): constrói apenas o Início na abertura
        self._page_builders = {
            "inicio": self._build_page_inicio,
            "meupc": self._build_page_meupc,
            "seguranca": self._build_page_seguranca,
            "programas": self._build_page_programas,
            "limpeza": self._build_page_limpeza,
            "reparos": self._build_page_reparos,
            "autoreparo": self._build_page_autoreparo,
        }
        self._build_page_inicio()

        # 3. Barra de status discreta no rodapé
        status_bar = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=T.BG_RAIL,
            border_width=0,
        )
        status_bar.grid(row=1, column=1, sticky="ew")
        status_bar.grid_columnconfigure(1, weight=1)

        top_line = ctk.CTkFrame(status_bar, height=1, fg_color=T.BORDER_SUBTLE, corner_radius=0)
        top_line.grid(row=0, column=0, columnspan=4, sticky="ew")

        self._status_dot = ctk.CTkLabel(
            status_bar,
            text="●",
            font=ctk.CTkFont(family=T.Typography.body, size=11),
            text_color=T.ACCENT_LIGHT,
            width=16,
        )
        self._status_dot.grid(row=1, column=0, padx=(22, 6), pady=9)

        self._status_label = ctk.CTkLabel(
            status_bar,
            text="Pronto. Tudo verificado e pronto para ajudar.",
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        )
        self._status_label.grid(row=1, column=1, sticky="ew", pady=9)

        self._progress = ctk.CTkProgressBar(
            status_bar,
            mode="indeterminate",
            height=4,
            width=160,
            fg_color=T.BG_SURFACE,
            progress_color=T.ACCENT_LIGHT,
        )

        ctk.CTkButton(
            status_bar,
            text="Ver registros",
            width=105,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(family=T.Typography.body, size=11),
            command=lambda: self._select_page("autoreparo"),
        ).grid(row=1, column=3, padx=(8, 22), pady=7)

    def _create_page(self, key: str, title: str, subtitle: str) -> ctk.CTkFrame:
        """Cria uma página rolável com coluna central limitada (nunca estica feio em 1080p/ultrawide)."""
        scroll = ctk.CTkScrollableFrame(
            self._content_host,
            fg_color=T.BG_CANVAS,
            corner_radius=0,
            scrollbar_button_color=T.BORDER_SUBTLE,
            scrollbar_button_hover_color=T.ACCENT,
        )
        scroll.grid_columnconfigure(0, weight=1)
        scroll.grid_columnconfigure(1, weight=0, minsize=0)
        scroll.grid_columnconfigure(2, weight=1)
        self._pages[key] = scroll

        # Container central elegante (largura confortável ~940px)
        inner = ctk.CTkFrame(scroll, fg_color="transparent", width=940)
        inner.grid(row=0, column=1, sticky="nsew", padx=28, pady=(26, 28))
        inner.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(inner, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            head,
            text=title,
            font=ctk.CTkFont(family=T.Typography.display, size=26, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            head,
            text=subtitle,
            font=ctk.CTkFont(family=T.Typography.body, size=13),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        return inner

    def _bind_nav_item(
        self,
        key: str,
        row_frame: ctk.CTkFrame,
        pill: ctk.CTkFrame,
        icon_lbl: ctk.CTkLabel,
        text_lbl: ctk.CTkLabel,
    ) -> None:
        def _on_click(_event: tk.Event) -> None:
            self._select_page(key)

        def _on_enter(_event: tk.Event) -> None:
            if self._active_page != key:
                row_frame.configure(fg_color=T.BG_SURFACE_ALT)
                text_lbl.configure(text_color=T.TEXT_PRIMARY)
                icon_lbl.configure(text_color=T.TEXT_PRIMARY)

        def _on_leave(_event: tk.Event) -> None:
            if self._active_page != key:
                # Só remove o hover se o ponteiro realmente saiu do container inteiro
                x, y = self.winfo_pointerxy()
                widget_under = self.winfo_containing(x, y)
                if widget_under is not None and str(widget_under).startswith(str(row_frame)):
                    return
                row_frame.configure(fg_color="transparent")
                text_lbl.configure(text_color=T.TEXT_SECONDARY)
                icon_lbl.configure(text_color=T.TEXT_SECONDARY)

        targets: list[tk.Misc] = [row_frame, pill, icon_lbl, text_lbl]
        for w in list(targets):
            for internal in ("_canvas", "_label"):
                sub = getattr(w, internal, None)
                if sub is not None:
                    targets.append(sub)

        for target in targets:
            target.bind("<Button-1>", _on_click, add="+")
            target.bind("<Enter>", _on_enter, add="+")
            target.bind("<Leave>", _on_leave, add="+")

    def _select_page(self, key: str) -> None:
        if key not in self._pages and key in self._page_builders:
            self._page_builders[key]()

        self._active_page = key
        for page_key, scroll in self._pages.items():
            if page_key == key:
                scroll.grid(row=0, column=0, sticky="nsew")
            else:
                scroll.grid_forget()

        for nav_key, (row_frame, pill, icon_lbl, text_lbl) in self._nav_items.items():
            if nav_key == key:
                row_frame.configure(fg_color=T.BG_SURFACE)
                pill.configure(fg_color=T.ACCENT_LIGHT)
                icon_lbl.configure(text_color=T.ACCENT_LIGHT)
                text_lbl.configure(
                    text_color=T.TEXT_PRIMARY,
                    font=ctk.CTkFont(family=T.Typography.body, size=14, weight="bold"),
                )
            else:
                row_frame.configure(fg_color="transparent")
                pill.configure(fg_color="transparent")
                icon_lbl.configure(text_color=T.TEXT_SECONDARY)
                text_lbl.configure(
                    text_color=T.TEXT_SECONDARY,
                    font=ctk.CTkFont(family=T.Typography.body, size=14),
                )

        if key == "meupc" and self._last_specs is None:
            self._load_machine_specs_async()

    # ------------------------------------------------------------------
    # Página 1: Início (Hero com Medidores Circulares + Bento Grid 2x2)
    # ------------------------------------------------------------------
    def _build_page_inicio(self) -> None:
        inner = self._create_page(
            "inicio",
            "Central do PC",
            "Acompanhe a saúde do seu Windows e resolva tarefas comuns em um clique.",
        )

        # HERO CARD com linha superior azul Fluent e pods dedicados de telemetria
        hero = ctk.CTkFrame(
            inner,
            corner_radius=16,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.ACCENT_BORDER,
        )
        hero.grid(row=1, column=0, sticky="ew", pady=(0, 20))
        hero.grid_columnconfigure(1, weight=1)

        # Filete luminoso azul no topo do Hero (identidade visual Preto & Azul)
        top_accent = ctk.CTkFrame(
            hero,
            height=3,
            corner_radius=2,
            fg_color=T.ACCENT_LIGHT,
        )
        top_accent.grid(row=0, column=0, columnspan=4, sticky="ew", padx=18, pady=(0, 4))

        # Esquerda do Hero: Medidor Principal de Saúde (anel com gradiente azul)
        self._score_gauge = RadialGauge(hero, size=132, thickness=10)
        self._score_gauge.grid(row=1, column=0, rowspan=3, padx=(24, 22), pady=(16, 12))

        # Centro do Hero: Badge de Estado + SO + Título + Descrição
        top_meta = ctk.CTkFrame(hero, fg_color="transparent")
        top_meta.grid(row=1, column=1, sticky="ew", pady=(18, 4), padx=(0, 14))

        self._health_badge = ctk.CTkLabel(
            top_meta,
            text="Verificando...",
            font=ctk.CTkFont(family=T.Typography.body, size=11, weight="bold"),
            corner_radius=6,
            padx=10,
            pady=3,
        )
        self._health_badge.pack(side="left")

        self._os_label = ctk.CTkLabel(
            top_meta,
            text="",
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_MUTED,
        )
        self._os_label.pack(side="left", padx=(10, 0))

        self._hero_title = ctk.CTkLabel(
            hero,
            text="Seu computador está em dia",
            font=ctk.CTkFont(family=T.Typography.display, size=21, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        )
        self._hero_title.grid(row=2, column=1, sticky="w", padx=(0, 14))

        self._warning_label = ctk.CTkLabel(
            hero,
            text="Analisando espaço em disco e memória...",
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=310,
        )
        self._warning_label.grid(row=3, column=1, sticky="nw", padx=(0, 14), pady=(2, 10))

        hero_actions = ctk.CTkFrame(hero, fg_color="transparent")
        hero_actions.grid(row=4, column=0, columnspan=2, sticky="w", padx=24, pady=(2, 20))

        boost_btn = ctk.CTkButton(
            hero_actions,
            text=f"{T.Typography.glyph('spark')}  Limpar e otimizar",
            height=38,
            width=192,
            corner_radius=8,
            fg_color=T.ACCENT,
            hover_color=T.ACCENT_HOVER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
            command=self._handle_clean_temp,
        )
        boost_btn.pack(side="left")
        self._action_buttons.append(boost_btn)

        self._refresh_btn = ctk.CTkButton(
            hero_actions,
            text=f"{T.Typography.glyph('refresh')}  Reavaliar",
            height=38,
            width=108,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self.refresh_health,
        )
        self._refresh_btn.pack(side="left", padx=(8, 0))

        share_btn = ctk.CTkButton(
            hero_actions,
            text=f"{T.Typography.glyph('share')}  Resumo p/ Suporte",
            height=38,
            width=155,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self._handle_copy_support_summary,
        )
        share_btn.pack(side="left", padx=(8, 0))

        # Direita do Hero: Dois pods embutidos (obsidiana) para Disco & RAM
        gauges_box = ctk.CTkFrame(hero, fg_color="transparent")
        gauges_box.grid(row=1, column=3, rowspan=4, padx=(6, 20), pady=(14, 18))

        disk_pod = ctk.CTkFrame(
            gauges_box,
            corner_radius=12,
            fg_color=T.BG_CONTROL,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        disk_pod.grid(row=0, column=0, padx=(0, 10))
        self._disk_gauge = RadialGauge(disk_pod, size=94, thickness=8, title="Disco (C:)", subtitle="...")
        self._disk_gauge.grid(row=0, column=0, padx=14, pady=12)

        ram_pod = ctk.CTkFrame(
            gauges_box,
            corner_radius=12,
            fg_color=T.BG_CONTROL,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        ram_pod.grid(row=0, column=1)
        self._ram_gauge = RadialGauge(ram_pod, size=94, thickness=8, title="Memória RAM", subtitle="...")
        self._ram_gauge.grid(row=0, column=0, padx=14, pady=12)

        # Seção: Resolver um problema agora (Grid 3x2 limpo e simétrico)
        ctk.CTkLabel(
            inner,
            text="Resolver um problema agora",
            font=ctk.CTkFont(family=T.Typography.display, size=16, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(2, 10))

        symptoms_grid = ctk.CTkFrame(inner, fg_color="transparent")
        symptoms_grid.grid(row=3, column=0, sticky="ew", pady=(0, 18))
        symptoms_grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="symp3")

        quick_cards: list[tuple[str, str, str, Callable[[], None]]] = [
            (sym.icon, sym.title, sym.subtitle, (lambda item=sym: self._handle_symptom(item)))
            for sym in SYMPTOM_CATALOG
        ]
        quick_cards.append(
            (
                "shield",
                "Checar apps suspeitos",
                "Detecta processos ocultos e mineradores.",
                lambda: self._select_page("seguranca"),
            )
        )

        for idx, (icon_name, title_txt, sub_txt, handler) in enumerate(quick_cards):
            r, c = divmod(idx, 3)
            card = ctk.CTkFrame(
                symptoms_grid,
                corner_radius=12,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
                cursor="hand2",
            )
            pad_l = 0 if c == 0 else 5
            pad_r = 0 if c == 2 else 5
            card.grid(row=r, column=c, sticky="nsew", padx=(pad_l, pad_r), pady=5)
            card.grid_columnconfigure(1, weight=1)

            ic = ctk.CTkLabel(
                card,
                text=T.Typography.glyph(icon_name),
                width=38,
                height=38,
                corner_radius=9,
                fg_color=T.ACCENT_TINT,
                text_color=T.ACCENT_LIGHT,
                font=self._icon_font(16),
                cursor="hand2",
            )
            ic.grid(row=0, column=0, rowspan=2, padx=(14, 12), pady=14)

            t_lbl = ctk.CTkLabel(
                card,
                text=title_txt,
                font=ctk.CTkFont(family=T.Typography.display, size=13, weight="bold"),
                text_color=T.TEXT_PRIMARY,
                anchor="w",
                cursor="hand2",
            )
            t_lbl.grid(row=0, column=1, sticky="sw", pady=(13, 1), padx=(0, 8))

            s_lbl = ctk.CTkLabel(
                card,
                text=sub_txt,
                font=ctk.CTkFont(family=T.Typography.body, size=11),
                text_color=T.TEXT_SECONDARY,
                anchor="nw",
                justify="left",
                wraplength=200,
                cursor="hand2",
            )
            s_lbl.grid(row=1, column=1, sticky="nw", pady=(0, 12), padx=(0, 8))

            chev = ctk.CTkLabel(
                card,
                text=T.Typography.glyph("chevron"),
                font=self._icon_font(12),
                text_color=T.TEXT_MUTED,
                cursor="hand2",
            )
            chev.grid(row=0, column=2, rowspan=2, padx=(0, 12))

            bind_card_hover(card)
            for w in (card, ic, t_lbl, s_lbl, chev):
                w.bind("<Button-1>", lambda _e, fn=handler: fn(), add="+")
                for internal in ("_canvas", "_label"):
                    sub = getattr(w, internal, None)
                    if sub is not None:
                        sub.bind("<Button-1>", lambda _e, fn=handler: fn(), add="+")

        # Seção Bento Grid 2x2 (identidade limpa, sem filas repetitivas)
        ctk.CTkLabel(
            inner,
            text="Ferramentas essenciais",
            font=ctk.CTkFont(family=T.Typography.display, size=15, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=4, column=0, sticky="w", pady=(2, 8))

        bento = ctk.CTkFrame(inner, fg_color="transparent")
        bento.grid(row=5, column=0, sticky="ew")
        bento.grid_columnconfigure((0, 1), weight=1, uniform="bento")

        self._add_bento_tile(
            bento,
            row=0,
            col=0,
            icon="apps",
            tag="OFICIAL",
            title="Instalar Programas",
            description="Chrome, leitor de PDF, VLC, WhatsApp e mais — direto da fonte oficial, sem propagandas.",
            button_text="Abrir catálogo",
            command=lambda: self._select_page("programas"),
            accent=True,
        )
        self._add_bento_tile(
            bento,
            row=0,
            col=1,
            icon="update",
            tag="1 CLIQUE",
            title="Atualizar Programas",
            description="Verifica e atualiza todos os seus aplicativos instalados de uma só vez.",
            button_text="Atualizar agora",
            command=self._handle_upgrade_all,
        )
        self._add_bento_tile(
            bento,
            row=1,
            col=0,
            icon="network",
            tag="REDE",
            title="Consertar Internet",
            description="Limpa cache de endereços (DNS) e renova a conexão com o roteador automaticamente.",
            button_text="Renovar conexão",
            command=self._handle_repair_network,
        )
        self._add_bento_tile(
            bento,
            row=1,
            col=1,
            icon="pc",
            tag="HARDWARE",
            title="Ver Tudo do Meu PC",
            description="Processador, placa de vídeo, discos, memória, bateria e programas que ligam com o Windows.",
            button_text="Abrir ficha do PC",
            command=lambda: self._select_page("meupc"),
        )

    def _add_bento_tile(
        self,
        parent: ctk.CTkFrame,
        row: int,
        col: int,
        icon: str,
        tag: str,
        title: str,
        description: str,
        button_text: str,
        command: Callable[[], None],
        accent: bool = False,
    ) -> None:
        tile = ctk.CTkFrame(
            parent,
            corner_radius=14,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.ACCENT_BORDER if accent else T.BORDER_SUBTLE,
        )
        pad_l = 0 if col == 0 else 8
        pad_r = 0 if col == 1 else 8
        tile.grid(row=row, column=col, sticky="nsew", padx=(pad_l, pad_r), pady=7)
        tile.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(tile, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 12))
        top.grid_columnconfigure(1, weight=1)

        icon_box = ctk.CTkLabel(
            top,
            text=T.Typography.glyph(icon),
            width=42,
            height=42,
            corner_radius=10,
            fg_color=T.ACCENT_TINT,
            text_color=T.ACCENT_LIGHT,
            font=self._icon_font(18),
        )
        icon_box.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            top,
            text=tag,
            font=ctk.CTkFont(family=T.Typography.body, size=10, weight="bold"),
            text_color=T.ACCENT_LIGHT if accent else T.TEXT_MUTED,
            fg_color=T.ACCENT_TINT if accent else T.BG_CONTROL,
            corner_radius=5,
            padx=8,
            pady=3,
        ).grid(row=0, column=1, sticky="e")

        ctk.CTkLabel(
            tile,
            text=title,
            font=ctk.CTkFont(family=T.Typography.display, size=16, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=20)

        ctk.CTkLabel(
            tile,
            text=description,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=390,
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(4, 16))

        btn = ctk.CTkButton(
            tile,
            text=button_text,
            height=36,
            width=155,
            corner_radius=8,
            fg_color=T.ACCENT if accent else T.BG_CONTROL,
            hover_color=T.ACCENT_HOVER if accent else T.BG_SURFACE_ALT,
            border_width=0 if accent else 1,
            border_color=T.BORDER_STRONG,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=command,
        )
        btn.grid(row=3, column=0, sticky="w", padx=20, pady=(0, 18))
        self._action_buttons.append(btn)
        bind_card_hover(
            tile,
            default_border=T.ACCENT_BORDER if accent else T.BORDER_SUBTLE,
            hover_border=T.ACCENT_LIGHT if accent else T.ACCENT_BORDER,
        )

    def _add_fluent_row(
        self,
        parent: ctk.CTkFrame,
        row: int,
        icon: str,
        title: str,
        description: str,
        button_text: str,
        command: Callable[[], None],
        primary: bool = True,
    ) -> ctk.CTkButton:
        card = ctk.CTkFrame(
            parent,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        card.grid(row=row, column=0, sticky="ew", pady=6)
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card,
            text=T.Typography.glyph(icon),
            width=42,
            height=42,
            corner_radius=10,
            fg_color=T.ACCENT_TINT,
            text_color=T.ACCENT_LIGHT,
            font=self._icon_font(18),
        ).grid(row=0, column=0, rowspan=2, padx=(18, 14), pady=16)

        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family=T.Typography.display, size=15, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=1, sticky="sw", pady=(16, 2))

        ctk.CTkLabel(
            card,
            text=description,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="nw",
            justify="left",
            wraplength=540,
        ).grid(row=1, column=1, sticky="nw", pady=(0, 16), padx=(0, 16))

        btn = ctk.CTkButton(
            card,
            text=button_text,
            height=38,
            width=180,
            corner_radius=8,
            fg_color=T.ACCENT if primary else T.BG_CONTROL,
            hover_color=T.ACCENT_HOVER if primary else T.BG_SURFACE_ALT,
            border_width=0 if primary else 1,
            border_color=T.BORDER_STRONG,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=command,
        )
        btn.grid(row=0, column=2, rowspan=2, padx=(8, 18), pady=16, sticky="e")
        self._action_buttons.append(btn)
        return btn

    # ------------------------------------------------------------------
    # Página: Meu PC (Todas as informações da máquina + Inicialização)
    # ------------------------------------------------------------------
    def _build_page_meupc(self) -> None:
        inner = self._create_page(
            "meupc",
            "Meu PC",
            "Todas as informações da sua máquina em linguagem clara, teste de internet e controle de inicialização.",
        )

        # Barra superior de ações da ficha
        top_actions = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        top_actions.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        top_actions.grid_columnconfigure(0, weight=1)

        self._specs_header_label = ctk.CTkLabel(
            top_actions,
            text="Carregando ficha completa do computador...",
            font=ctk.CTkFont(family=T.Typography.display, size=15, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        )
        self._specs_header_label.grid(row=0, column=0, sticky="w", padx=18, pady=14)

        ping_btn = ctk.CTkButton(
            top_actions,
            text=f"{T.Typography.glyph('network')}  Testar internet (Ping)",
            height=34,
            width=175,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.ACCENT_BORDER,
            text_color=T.ACCENT_LIGHT,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=self._handle_ping_test,
        )
        ping_btn.grid(row=0, column=1, padx=6, pady=12)
        self._action_buttons.append(ping_btn)

        copy_specs_btn = ctk.CTkButton(
            top_actions,
            text=f"{T.Typography.glyph('copy')}  Copiar ficha",
            height=34,
            width=125,
            corner_radius=8,
            fg_color=T.ACCENT,
            hover_color=T.ACCENT_HOVER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=self._handle_copy_machine_specs,
        )
        copy_specs_btn.grid(row=0, column=2, padx=(0, 6), pady=12)

        reload_specs_btn = ctk.CTkButton(
            top_actions,
            text=f"{T.Typography.glyph('refresh')}",
            height=34,
            width=38,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            font=self._icon_font(14),
            command=self._load_machine_specs_async,
        )
        reload_specs_btn.grid(row=0, column=3, padx=(0, 14), pady=12)

        # Grade de informações de hardware
        self._specs_grid = ctk.CTkFrame(inner, fg_color="transparent")
        self._specs_grid.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self._specs_grid.grid_columnconfigure((0, 1), weight=1, uniform="specs")

        # Discos detectados
        ctk.CTkLabel(
            inner,
            text="Armazenamento (todos os discos)",
            font=ctk.CTkFont(family=T.Typography.display, size=15, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=3, column=0, sticky="w", pady=(4, 8))

        self._drives_container = ctk.CTkFrame(inner, fg_color="transparent")
        self._drives_container.grid(row=4, column=0, sticky="ew", pady=(0, 16))
        self._drives_container.grid_columnconfigure(0, weight=1)

        # Programas que ligam junto com o Windows
        startup_head = ctk.CTkFrame(inner, fg_color="transparent")
        startup_head.grid(row=5, column=0, sticky="ew", pady=(4, 8))
        startup_head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            startup_head,
            text="Programas que abrem ao ligar o Windows",
            font=ctk.CTkFont(family=T.Typography.display, size=15, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            startup_head,
            text="Desative o que não precisa abrir sozinho para o PC ligar mais rápido (você pode reativar depois).",
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        self._startup_container = ctk.CTkFrame(inner, fg_color="transparent")
        self._startup_container.grid(row=6, column=0, sticky="ew")
        self._startup_container.grid_columnconfigure(0, weight=1)

    def _load_machine_specs_async(self) -> None:
        self._specs_header_label.configure(text="Lendo hardware e discos da máquina...")

        def _fetch() -> None:
            specs = get_machine_specs()
            startup_apps = list_user_startup_apps()
            self.after(0, lambda: self._render_machine_specs(specs, startup_apps))

        threading.Thread(target=_fetch, daemon=True).start()

    def _render_machine_specs(self, specs: MachineSpecs, startup_apps: list[StartupApp]) -> None:
        self._last_specs = specs
        self._specs_header_label.configure(text=f"{specs.hostname}  •  {specs.manufacturer} {specs.model}")

        for child in self._specs_grid.winfo_children():
            child.destroy()

        cards_data = [
            ("Processador (CPU)", specs.cpu_name, f"{specs.cpu_cores} núcleos físicos • {specs.cpu_threads} threads"),
            ("Placa de Vídeo (GPU)", " / ".join(specs.gpus), "Adaptador gráfico detectado no Windows"),
            ("Memória RAM", f"{specs.ram_total_gb:.1f} GB instalados", f"{specs.ram_used_gb:.1f} GB em uso ({specs.ram_percent:.0f}%)"),
            ("Sistema Operacional", f"{specs.os_name} ({specs.architecture})", f"{specs.os_build} • Tempo ligado: {specs.uptime_text}"),
            ("Rede Local", f"IP: {specs.local_ip}", "Clique em 'Testar internet (Ping)' para medir a resposta"),
            ("Energia / Bateria", specs.battery_text or "Computador de mesa (tomada)", "Status de alimentação atual"),
        ]
        for idx, (label, main_val, sub_val) in enumerate(cards_data):
            r, c = divmod(idx, 2)
            card = ctk.CTkFrame(
                self._specs_grid,
                corner_radius=12,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            pad_l = 0 if c == 0 else 6
            pad_r = 0 if c == 1 else 6
            card.grid(row=r, column=c, sticky="nsew", padx=(pad_l, pad_r), pady=5)
            card.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                card,
                text=label.upper(),
                font=ctk.CTkFont(family=T.Typography.body, size=10, weight="bold"),
                text_color=T.ACCENT_LIGHT,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 2))

            ctk.CTkLabel(
                card,
                text=main_val,
                font=ctk.CTkFont(family=T.Typography.display, size=14, weight="bold"),
                text_color=T.TEXT_PRIMARY,
                anchor="w",
                justify="left",
                wraplength=400,
            ).grid(row=1, column=0, sticky="w", padx=16)

            ctk.CTkLabel(
                card,
                text=sub_val,
                font=ctk.CTkFont(family=T.Typography.body, size=12),
                text_color=T.TEXT_SECONDARY,
                anchor="w",
            ).grid(row=2, column=0, sticky="w", padx=16, pady=(2, 12))

            bind_card_hover(card)

        # Renderiza discos
        for child in self._drives_container.winfo_children():
            child.destroy()

        for idx, drv in enumerate(specs.drives):
            dcard = ctk.CTkFrame(
                self._drives_container,
                corner_radius=10,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            dcard.grid(row=idx, column=0, sticky="ew", pady=4)
            dcard.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                dcard,
                text=f"Unidade {drv.letter}   •   {drv.free_gb:.1f} GB livres de {drv.total_gb:.1f} GB ({drv.percent:.0f}% usado)",
                font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
                text_color=T.TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=16, pady=(10, 6))

            bar = ctk.CTkProgressBar(
                dcard,
                height=8,
                fg_color=T.BG_CONTROL,
                progress_color=_gauge_color(drv.percent),
            )
            bar.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))
            bar.set(min(1.0, max(0.0, drv.percent / 100.0)))

        self._render_startup_list(startup_apps)

    def _render_startup_list(self, apps: list[StartupApp]) -> None:
        for child in self._startup_container.winfo_children():
            child.destroy()

        if not apps:
            empty = ctk.CTkFrame(
                self._startup_container,
                corner_radius=10,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            empty.grid(row=0, column=0, sticky="ew")
            ctk.CTkLabel(
                empty,
                text="Nenhum programa de usuário encontrado na inicialização automática.",
                font=ctk.CTkFont(family=T.Typography.body, size=12),
                text_color=T.TEXT_SECONDARY,
            ).grid(row=0, column=0, sticky="w", padx=16, pady=14)
            return

        for idx, app_item in enumerate(apps):
            row_card = ctk.CTkFrame(
                self._startup_container,
                corner_radius=10,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=T.BORDER_SUBTLE,
            )
            row_card.grid(row=idx, column=0, sticky="ew", pady=4)
            row_card.grid_columnconfigure(0, weight=1)

            status_txt = "ATIVO" if app_item.enabled else "DESATIVADO"
            status_bg = T.SUCCESS_BG if app_item.enabled else T.BG_CONTROL
            status_fg = T.SUCCESS_FG if app_item.enabled else T.TEXT_MUTED

            left = ctk.CTkFrame(row_card, fg_color="transparent")
            left.grid(row=0, column=0, sticky="ew", padx=16, pady=10)

            ctk.CTkLabel(
                left,
                text=status_txt,
                font=ctk.CTkFont(family=T.Typography.body, size=9, weight="bold"),
                fg_color=status_bg,
                text_color=status_fg,
                corner_radius=4,
                padx=7,
                pady=2,
            ).pack(side="left")

            ctk.CTkLabel(
                left,
                text=app_item.name,
                font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
                text_color=T.TEXT_PRIMARY,
            ).pack(side="left", padx=(10, 0))

            if app_item.enabled:
                btn = ctk.CTkButton(
                    row_card,
                    text="Desativar",
                    width=110,
                    height=30,
                    corner_radius=7,
                    fg_color=T.BG_CONTROL,
                    hover_color=T.WARNING_BG,
                    border_width=1,
                    border_color=T.BORDER_STRONG,
                    text_color=T.TEXT_PRIMARY,
                    font=ctk.CTkFont(family=T.Typography.body, size=12),
                    command=lambda item=app_item: self._handle_toggle_startup(item),
                )
            else:
                btn = ctk.CTkButton(
                    row_card,
                    text="Reativar",
                    width=110,
                    height=30,
                    corner_radius=7,
                    fg_color=T.ACCENT_TINT,
                    hover_color=T.ACCENT,
                    border_width=1,
                    border_color=T.ACCENT_BORDER,
                    text_color=T.ACCENT_LIGHT,
                    font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
                    command=lambda item=app_item: self._handle_toggle_startup(item),
                )
            btn.grid(row=0, column=1, padx=(8, 14), pady=10, sticky="e")

    def _handle_toggle_startup(self, item: StartupApp) -> None:
        if item.enabled:
            ok, msg = disable_user_startup_app(item.name, item.command)
        else:
            ok, msg = enable_user_startup_app(item.name)
        self._set_status(msg, tone="success" if ok else "warning")
        self._render_startup_list(list_user_startup_apps())

    def _handle_copy_machine_specs(self) -> None:
        specs = self._last_specs or get_machine_specs()
        text = format_machine_specs_text(specs)
        self.clipboard_clear()
        self.clipboard_append(text)
        self._set_status("Ficha completa do PC copiada para a área de transferência!", tone="success")
        messagebox.showinfo("Ficha copiada", "A ficha técnica completa do seu PC foi copiada (Ctrl+V para colar).", parent=self)

    def _handle_ping_test(self) -> None:
        def _worker() -> tuple[bool, str]:
            self._set_status("Testando velocidade de resposta da internet (Ping)...", tone="working")
            res = test_internet_ping()
            return res.online, f"Conexão: {res.quality} — {res.message}"

        self._run_in_background(_worker)

    # ------------------------------------------------------------------
    # Página 2: Segurança (Detecção precisa de processos/apps maliciosos)
    # ------------------------------------------------------------------
    def _build_page_seguranca(self) -> None:
        inner = self._create_page(
            "seguranca",
            "Segurança e Ameaças Ocultas",
            "Detecta processos disfarçados, mineradores, adwares, scripts ofuscados e programas escondidos na inicialização.",
        )

        # Cartão de controle da varredura
        scan_card = ctk.CTkFrame(
            inner,
            corner_radius=14,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.ACCENT_BORDER,
        )
        scan_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        scan_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            scan_card,
            text=T.Typography.glyph("shield"),
            width=48,
            height=48,
            corner_radius=12,
            fg_color=T.ACCENT_TINT,
            text_color=T.ACCENT_LIGHT,
            font=self._icon_font(22),
        ).grid(row=0, column=0, rowspan=2, padx=(20, 16), pady=18)

        self._sec_headline = ctk.CTkLabel(
            scan_card,
            text="Varredura de Atividades Suspeitas",
            font=ctk.CTkFont(family=T.Typography.display, size=17, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        )
        self._sec_headline.grid(row=0, column=1, sticky="sw", pady=(18, 2))

        self._sec_subtext = ctk.CTkLabel(
            scan_card,
            text="Analisa Windows Defender, processos ativos, pastas temporárias, inicialização e tarefas agendadas.",
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="nw",
            justify="left",
            wraplength=460,
        )
        self._sec_subtext.grid(row=1, column=1, sticky="nw", pady=(0, 18), padx=(0, 12))

        btn_col = ctk.CTkFrame(scan_card, fg_color="transparent")
        btn_col.grid(row=0, column=2, rowspan=2, padx=(8, 20), pady=16, sticky="e")

        scan_btn = ctk.CTkButton(
            btn_col,
            text=f"{T.Typography.glyph('search')}  Fazer varredura agora",
            height=38,
            width=210,
            corner_radius=8,
            fg_color=T.ACCENT,
            hover_color=T.ACCENT_HOVER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
            command=self._handle_security_scan,
        )
        scan_btn.grid(row=0, column=0, pady=(0, 8))
        self._action_buttons.append(scan_btn)

        defender_btn = ctk.CTkButton(
            btn_col,
            text="Verificação Windows Defender",
            height=34,
            width=210,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_STRONG,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self._handle_defender_scan,
        )
        defender_btn.grid(row=1, column=0)
        self._action_buttons.append(defender_btn)

        self._sec_results_container = ctk.CTkFrame(inner, fg_color="transparent")
        self._sec_results_container.grid(row=2, column=0, sticky="ew")
        self._sec_results_container.grid_columnconfigure(0, weight=1)

        self._render_security_placeholder()

    def _render_security_placeholder(self) -> None:
        for child in self._sec_results_container.winfo_children():
            child.destroy()

        info = ctk.CTkFrame(
            self._sec_results_container,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        info.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            info,
            text=(
                "O que esta varredura verifica com precisão:\n"
                "• Processos impostores usando nomes do Windows (ex.: svchost.exe fora da pasta System32)\n"
                "• Mineradores de criptomoeda, falsos antivírus, adwares e otimizadores enganosos\n"
                "• Scripts ocultos ou codificados (PowerShell, mshta, wscript) rodando em segundo plano\n"
                "• Programas escondidos na inicialização do Windows e em tarefas agendadas fora da Microsoft"
            ),
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            text_color=T.TEXT_SECONDARY,
            anchor="w",
            justify="left",
        ).grid(row=0, column=0, sticky="w", padx=20, pady=18)

    def _render_security_report(self, report: SecurityScanReport) -> None:
        for child in self._sec_results_container.winfo_children():
            child.destroy()

        def_label = (
            "Windows Defender ativo"
            if (report.defender.available and report.defender.realtime_enabled)
            else "Atenção ao antivírus"
        )
        self._sec_headline.configure(
            text="Nenhuma ameaça detectada" if not report.findings else f"{len(report.findings)} ponto(s) de atenção encontrado(s)"
        )
        self._sec_subtext.configure(
            text=(
                f"{def_label}  •  {report.processes_scanned} processos, "
                f"{report.startup_items_scanned} itens de inicialização e {report.tasks_scanned} tarefas analisadas."
            )
        )

        if not report.findings:
            ok_card = ctk.CTkFrame(
                self._sec_results_container,
                corner_radius=12,
                fg_color=T.SUCCESS_BG,
                border_width=1,
                border_color=T.SUCCESS_FG,
            )
            ok_card.grid(row=0, column=0, sticky="ew")
            ctk.CTkLabel(
                ok_card,
                text=f"{T.Typography.glyph('check')}  Tudo limpo! Nenhuma atividade maliciosa ou processo oculto suspeito foi encontrado.",
                font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
                text_color=T.SUCCESS_FG,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", padx=18, pady=16)
            return

        for idx, finding in enumerate(report.findings):
            sev_bg = T.DANGER_BG if finding.severity == "Alto" else T.WARNING_BG
            sev_fg = T.DANGER_FG if finding.severity == "Alto" else T.WARNING_FG

            card = ctk.CTkFrame(
                self._sec_results_container,
                corner_radius=12,
                fg_color=T.BG_SURFACE,
                border_width=1,
                border_color=sev_fg if finding.severity == "Alto" else T.BORDER_SUBTLE,
            )
            card.grid(row=idx, column=0, sticky="ew", pady=5)
            card.grid_columnconfigure(0, weight=1)

            head = ctk.CTkFrame(card, fg_color="transparent")
            head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 4))

            ctk.CTkLabel(
                head,
                text=f"RISCO {finding.severity.upper()}",
                font=ctk.CTkFont(family=T.Typography.body, size=10, weight="bold"),
                fg_color=sev_bg,
                text_color=sev_fg,
                corner_radius=5,
                padx=8,
                pady=2,
            ).pack(side="left")

            ctk.CTkLabel(
                head,
                text=finding.category,
                font=ctk.CTkFont(family=T.Typography.body, size=10, weight="bold"),
                fg_color=T.BG_CONTROL,
                text_color=T.TEXT_SECONDARY,
                corner_radius=5,
                padx=8,
                pady=2,
            ).pack(side="left", padx=(8, 0))

            ctk.CTkLabel(
                head,
                text=finding.name,
                font=ctk.CTkFont(family=T.Typography.display, size=14, weight="bold"),
                text_color=T.TEXT_PRIMARY,
            ).pack(side="left", padx=(10, 0))

            ctk.CTkLabel(
                card,
                text=finding.reason,
                font=ctk.CTkFont(family=T.Typography.body, size=12),
                text_color=T.TEXT_SECONDARY,
                anchor="w",
                justify="left",
                wraplength=840,
            ).grid(row=1, column=0, sticky="w", padx=16, pady=(2, 4))

            if finding.location:
                ctk.CTkLabel(
                    card,
                    text=f"Local: {finding.location}",
                    font=ctk.CTkFont(family="Consolas", size=11),
                    text_color=T.TEXT_MUTED,
                    anchor="w",
                    justify="left",
                    wraplength=840,
                ).grid(row=2, column=0, sticky="w", padx=16, pady=(0, 8))

            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.grid(row=3, column=0, sticky="w", padx=16, pady=(2, 14))

            if finding.pid is not None:
                ctk.CTkButton(
                    actions,
                    text="Encerrar processo",
                    height=30,
                    width=140,
                    corner_radius=6,
                    fg_color=T.DANGER_BG,
                    hover_color="#5C1D22",
                    border_width=1,
                    border_color=T.DANGER_FG,
                    text_color=T.DANGER_FG,
                    font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
                    command=lambda f=finding: self._handle_terminate_finding(f),
                ).pack(side="left", padx=(0, 8))

            if finding.registry_hive in ("HKCU", "HKLM") and finding.registry_value:
                ctk.CTkButton(
                    actions,
                    text="Remover da inicialização",
                    height=30,
                    width=175,
                    corner_radius=6,
                    fg_color=T.WARNING_BG,
                    hover_color="#47330E",
                    border_width=1,
                    border_color=T.WARNING_FG,
                    text_color=T.WARNING_FG,
                    font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
                    command=lambda f=finding: self._handle_disable_startup_finding(f),
                ).pack(side="left", padx=(0, 8))

            if finding.location and Path(finding.location).exists():
                ctk.CTkButton(
                    actions,
                    text="Abrir pasta do arquivo",
                    height=30,
                    width=155,
                    corner_radius=6,
                    fg_color=T.BG_CONTROL,
                    hover_color=T.BG_SURFACE_ALT,
                    border_width=1,
                    border_color=T.BORDER_SUBTLE,
                    text_color=T.TEXT_PRIMARY,
                    font=ctk.CTkFont(family=T.Typography.body, size=12),
                    command=lambda p=finding.location: self._open_file_folder(p),
                ).pack(side="left")

    def _handle_security_scan(self) -> None:
        if self._is_busy:
            return
        self._set_busy(True)
        self._set_status("Iniciando varredura de segurança...", tone="working")

        def _task() -> None:
            try:
                report = run_security_scan(
                    on_status=lambda msg: self._set_status(msg, tone="working"),
                    on_output=self._append_log,
                )
            except Exception as exc:
                write_error_log("security_scan", exc)
                self.after(0, lambda: self._set_busy(False))
                self._set_status(f"Erro durante a varredura: {exc}", tone="warning")
                return

            def _done() -> None:
                self._set_busy(False)
                self._render_security_report(report)
                tone = "success" if not report.findings else "warning"
                self._set_status(report.summary, tone=tone)

            self.after(0, _done)

        threading.Thread(target=_task, daemon=True).start()

    def _handle_defender_scan(self) -> None:
        confirm = messagebox.askyesno(
            "Verificação do Windows Defender",
            "Vamos iniciar a verificação rápida oficial de vírus do Windows Defender em segundo plano.\n\n"
            "Pode levar alguns minutos. Deseja iniciar?",
            parent=self,
        )
        if not confirm:
            return
        self._run_in_background(
            lambda: run_defender_quick_scan(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
        )

    def _handle_terminate_finding(self, finding: SecurityFinding) -> None:
        if finding.pid is None:
            return
        confirm = messagebox.askyesno(
            "Encerrar processo suspeito",
            f"Deseja encerrar o processo '{finding.name}' (PID {finding.pid}) agora?",
            parent=self,
        )
        if not confirm:
            return
        ok, msg = terminate_suspicious_process(finding.pid, on_output=self._append_log)
        self._set_status(msg, tone="success" if ok else "warning")
        if ok:
            messagebox.showinfo("Processo encerrado", msg, parent=self)
            self._handle_security_scan()
        else:
            messagebox.showwarning("Atenção", msg, parent=self)

    def _handle_disable_startup_finding(self, finding: SecurityFinding) -> None:
        if not finding.registry_hive or not finding.registry_value:
            return
        confirm = messagebox.askyesno(
            "Remover da inicialização",
            f"Deseja impedir que '{finding.name}' inicie automaticamente junto com o Windows?",
            parent=self,
        )
        if not confirm:
            return
        ok, msg = disable_startup_registry_entry(finding.registry_hive, finding.registry_value)
        self._set_status(msg, tone="success" if ok else "warning")
        if ok:
            messagebox.showinfo("Inicialização atualizada", msg, parent=self)
            self._handle_security_scan()
        else:
            messagebox.showwarning("Atenção", msg, parent=self)

    def _open_file_folder(self, file_path: str) -> None:
        try:
            subprocess.Popen(["explorer", "/select,", str(Path(file_path))])
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Página 3: Programas (Casa + Empresas + Pacotes prontos em 1 clique)
    # ------------------------------------------------------------------
    def _build_page_programas(self) -> None:
        inner = self._create_page(
            "programas",
            "Programas",
            f"{len(SOFTWARE_CATALOG)} aplicativos verificados para uso pessoal, escritório e empresas — todos da fonte oficial.",
        )

        # Pacotes prontos por perfil (1 clique)
        presets_card = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        presets_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        presets_card.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="preset")

        presets_head = ctk.CTkFrame(presets_card, fg_color="transparent")
        presets_head.grid(row=0, column=0, columnspan=4, sticky="ew", padx=14, pady=(12, 8))
        presets_head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            presets_head,
            text="Pacotes prontos (selecione um perfil em 1 clique ou compartilhe o pacote da sua empresa)",
            font=ctk.CTkFont(family=T.Typography.display, size=13, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            presets_head,
            text=f"{T.Typography.glyph('save')}  Salvar pacote",
            height=28,
            width=124,
            corner_radius=6,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=11),
            command=self._handle_export_bundle,
        ).grid(row=0, column=1, padx=(8, 6))

        ctk.CTkButton(
            presets_head,
            text=f"{T.Typography.glyph('folder')}  Carregar pacote",
            height=28,
            width=136,
            corner_radius=6,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.ACCENT_BORDER,
            text_color=T.ACCENT_LIGHT,
            font=ctk.CTkFont(family=T.Typography.body, size=11, weight="bold"),
            command=self._handle_import_bundle,
        ).grid(row=0, column=2)

        for idx, preset in enumerate(SOFTWARE_PRESETS):
            btn = ctk.CTkButton(
                presets_card,
                text=f"{preset.label}\n({len(preset.winget_ids)} apps)",
                height=52,
                corner_radius=8,
                fg_color=T.ACCENT_TINT if preset.key in ("casa", "empresa") else T.BG_CONTROL,
                hover_color=T.ACCENT,
                border_width=1,
                border_color=T.ACCENT_BORDER if preset.key in ("casa", "empresa") else T.BORDER_SUBTLE,
                text_color=T.TEXT_PRIMARY,
                font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
                command=lambda p=preset: self._apply_software_preset(p),
            )
            pad_l = 14 if idx == 0 else 5
            pad_r = 14 if idx == len(SOFTWARE_PRESETS) - 1 else 5
            btn.grid(row=1, column=idx, sticky="ew", padx=(pad_l, pad_r), pady=(0, 14))

        # Barra de busca + filtro por categoria + limpar
        toolbar = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        toolbar.grid_columnconfigure(0, weight=1)

        search_entry = ctk.CTkEntry(
            toolbar,
            textvariable=self._search_var,
            placeholder_text="Buscar programa (ex.: Teams, AnyDesk, PDF, Chrome, Canva, Drive)...",
            height=38,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=13),
        )
        search_entry.grid(row=0, column=0, sticky="ew", padx=(14, 8), pady=12)
        self._search_var.trace_add("write", lambda *_: self._schedule_software_filter())

        categories = ["Todas as categorias", "Recomendados para Empresas"] + list(
            get_catalog_by_category(SOFTWARE_CATALOG).keys()
        )
        cat_menu = ctk.CTkOptionMenu(
            toolbar,
            variable=self._category_filter,
            values=categories,
            height=38,
            width=235,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            button_color=T.ACCENT,
            button_hover_color=T.ACCENT_HOVER,
            dropdown_fg_color=T.BG_SURFACE,
            dropdown_hover_color=T.BG_SURFACE_ALT,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=lambda _val: self._render_software_list(),
        )
        cat_menu.grid(row=0, column=1, padx=4, pady=12)

        ctk.CTkButton(
            toolbar,
            text="Limpar",
            height=38,
            width=80,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self._clear_software_selection,
        ).grid(row=0, column=2, padx=(4, 14), pady=12)

        # Barra de ação (contador + atualizar todos + instalar selecionados)
        action_bar = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        action_bar.grid(row=3, column=0, sticky="ew", pady=(0, 14))
        action_bar.grid_columnconfigure(0, weight=1)

        self._selected_count_label = ctk.CTkLabel(
            action_bar,
            text="0 programa(s) selecionado(s)",
            font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
            text_color=T.ACCENT_LIGHT,
            anchor="w",
        )
        self._selected_count_label.grid(row=0, column=0, sticky="w", padx=16, pady=12)

        upgrade_btn = ctk.CTkButton(
            action_bar,
            text="Atualizar todos os programas",
            height=38,
            width=205,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.ACCENT_BORDER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=self._handle_upgrade_all,
        )
        upgrade_btn.grid(row=0, column=1, padx=6, pady=12)
        self._action_buttons.append(upgrade_btn)

        install_label = (
            "Instalar selecionados"
            if (self._last_health is None or self._last_health.winget_available)
            else "Abrir downloads oficiais"
        )
        self._install_selected_btn = ctk.CTkButton(
            action_bar,
            text=install_label,
            height=38,
            width=185,
            corner_radius=8,
            fg_color=T.ACCENT,
            hover_color=T.ACCENT_HOVER,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12, weight="bold"),
            command=self._handle_install_from_page,
        )
        self._install_selected_btn.grid(row=0, column=2, padx=(4, 14), pady=12)
        self._action_buttons.append(self._install_selected_btn)

        self._software_list_container = ctk.CTkFrame(inner, fg_color="transparent")
        self._software_list_container.grid(row=4, column=0, sticky="ew")
        self._software_list_container.grid_columnconfigure(0, weight=1)

        self._build_software_cards_once()
        self._render_software_list()

    def _schedule_software_filter(self) -> None:
        if self._search_after_id is not None:
            try:
                self.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.after(150, self._render_software_list)

    def _build_software_cards_once(self) -> None:
        """Cria todos os cartões do catálogo uma única vez para filtro instantâneo sem recriar widgets."""
        self._software_sections.clear()
        self._empty_software_label = ctk.CTkLabel(
            self._software_list_container,
            text="Nenhum programa encontrado com esse filtro.",
            font=ctk.CTkFont(family=T.Typography.body, size=13),
            text_color=T.TEXT_SECONDARY,
        )

        for category, items in get_catalog_by_category(SOFTWARE_CATALOG).items():
            header_lbl = ctk.CTkLabel(
                self._software_list_container,
                text=f"{category}  ({len(items)})",
                font=ctk.CTkFont(family=T.Typography.display, size=14, weight="bold"),
                text_color=T.TEXT_PRIMARY,
                anchor="w",
            )
            grid_frame = ctk.CTkFrame(self._software_list_container, fg_color="transparent")
            grid_frame.grid_columnconfigure((0, 1), weight=1, uniform="appgrid")

            card_pairs: list[tuple[SoftwareItem, ctk.CTkFrame]] = []
            for item in items:
                var, _ = self._software_vars[item.winget_id]
                card = ctk.CTkFrame(
                    grid_frame,
                    corner_radius=10,
                    fg_color=T.BG_SURFACE,
                    border_width=1,
                    border_color=T.BORDER_SUBTLE,
                )
                card.grid_columnconfigure(0, weight=1)

                top_row = ctk.CTkFrame(card, fg_color="transparent")
                top_row.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
                top_row.grid_columnconfigure(0, weight=1)

                chk = ctk.CTkCheckBox(
                    top_row,
                    text=item.name,
                    variable=var,
                    fg_color=T.ACCENT,
                    hover_color=T.ACCENT_HOVER,
                    border_color=T.TEXT_MUTED,
                    text_color=T.TEXT_PRIMARY,
                    font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
                )
                chk.grid(row=0, column=0, sticky="w")

                badge_text = "EMPRESA" if item.business else ("ESSENCIAL" if item.recommended else "")
                if badge_text:
                    ctk.CTkLabel(
                        top_row,
                        text=badge_text,
                        font=ctk.CTkFont(family=T.Typography.body, size=9, weight="bold"),
                        text_color=T.ACCENT_LIGHT if item.business else T.SUCCESS_FG,
                        fg_color=T.ACCENT_TINT if item.business else T.SUCCESS_BG,
                        corner_radius=4,
                        padx=6,
                        pady=2,
                    ).grid(row=0, column=1, sticky="e")

                ctk.CTkLabel(
                    card,
                    text=item.description,
                    font=ctk.CTkFont(family=T.Typography.body, size=12),
                    text_color=T.TEXT_SECONDARY,
                    anchor="w",
                    justify="left",
                    wraplength=380,
                ).grid(row=1, column=0, sticky="w", padx=42, pady=(0, 12))

                card_pairs.append((item, card))

            self._software_sections.append((category, header_lbl, grid_frame, card_pairs))

    def _render_software_list(self) -> None:
        self._search_after_id = None
        if not self._software_sections:
            return

        query = self._search_var.get().strip().lower()
        selected_cat = self._category_filter.get()

        section_row = 0
        any_visible = False

        for category, header_lbl, grid_frame, card_pairs in self._software_sections:
            visible_cards: list[ctk.CTkFrame] = []

            cat_matches = (
                selected_cat in ("Todas as categorias", "Recomendados para Empresas")
                or category == selected_cat
            )

            for item, card in card_pairs:
                matches = cat_matches
                if matches and selected_cat == "Recomendados para Empresas" and not item.business:
                    matches = False
                if (
                    matches
                    and query
                    and query not in item.name.lower()
                    and query not in item.description.lower()
                    and query not in item.category.lower()
                ):
                    matches = False

                if matches:
                    visible_cards.append(card)
                else:
                    card.grid_forget()

            if visible_cards:
                any_visible = True
                header_lbl.configure(text=f"{category}  ({len(visible_cards)})")
                header_lbl.grid(row=section_row, column=0, sticky="w", pady=(14, 6))
                section_row += 1

                grid_frame.grid(row=section_row, column=0, sticky="ew")
                section_row += 1

                for idx, card in enumerate(visible_cards):
                    r, c = divmod(idx, 2)
                    pad_l = 0 if c == 0 else 6
                    pad_r = 0 if c == 1 else 6
                    card.grid(row=r, column=c, sticky="nsew", padx=(pad_l, pad_r), pady=5)
            else:
                header_lbl.grid_forget()
                grid_frame.grid_forget()

        if any_visible:
            self._empty_software_label.grid_forget()
        else:
            self._empty_software_label.grid(row=0, column=0, pady=24)

    def _apply_software_preset(self, preset: SoftwarePreset) -> None:
        preset_ids = set(preset.winget_ids)
        for winget_id, (var, _item) in self._software_vars.items():
            var.set(winget_id in preset_ids)
        self._set_status(
            f"Pacote '{preset.label}' selecionado ({len(preset_ids)} programas). Clique em 'Instalar selecionados' para começar.",
            tone="neutral",
        )

    def _update_selected_count(self) -> None:
        if not hasattr(self, "_selected_count_label"):
            return
        count = sum(1 for var, _ in self._software_vars.values() if var.get())
        self._selected_count_label.configure(text=f"{count} programa(s) selecionado(s)")

    def _clear_software_selection(self) -> None:
        for var, _ in self._software_vars.values():
            var.set(False)

    # ------------------------------------------------------------------
    # Página 3: Limpeza
    # ------------------------------------------------------------------
    def _build_page_limpeza(self) -> None:
        inner = self._create_page(
            "limpeza",
            "Limpeza Segura",
            "Libere espaço em disco removendo apenas arquivos temporários descartáveis do sistema.",
        )

        banner = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.ACCENT_TINT,
            border_width=1,
            border_color=T.ACCENT_BORDER,
        )
        banner.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(
            banner,
            text=f"{T.Typography.glyph('check')}  Garantia de segurança: suas fotos, documentos, vídeos e downloads nunca são tocados.",
            font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=18, pady=14)

        self._add_fluent_row(
            inner,
            row=2,
            icon="clean",
            title="Limpar Arquivos Temporários do Windows",
            description="Calcula primeiro quanto espaço existe para liberar e só apaga após sua confirmação.",
            button_text="Analisar e limpar",
            command=self._handle_clean_temp,
        )

    # ------------------------------------------------------------------
    # Página 4: Reparos
    # ------------------------------------------------------------------
    def _build_page_reparos(self) -> None:
        inner = self._create_page(
            "reparos",
            "Reparos do Sistema",
            "Corrija falhas comuns de internet e arquivos corrompidos com ferramentas oficiais da Microsoft.",
        )

        self._add_fluent_row(
            inner,
            row=1,
            icon="network",
            title="Consertar Internet",
            description="Limpa cache DNS, renova o IP (com autocorreção automática) e reajusta a pilha de rede.",
            button_text="Renovar conexão",
            command=self._handle_repair_network,
        )
        self._add_fluent_row(
            inner,
            row=2,
            icon="refresh",
            title="Reiniciar Barra de Tarefas e Explorador",
            description="Resolve em segundos quando a barra de tarefas congela, o menu Iniciar trava ou ícones somem.",
            button_text="Reiniciar barra",
            command=self._handle_restart_explorer,
            primary=False,
        )
        self._add_fluent_row(
            inner,
            row=3,
            icon="printer",
            title="Destravar Fila de Impressão (Impressora)",
            description="Remove documentos presos na fila e reinicia o serviço de impressão (Spooler) do Windows.",
            button_text="Destravar impressora",
            command=self._handle_repair_spooler,
            primary=False,
        )
        self._add_fluent_row(
            inner,
            row=4,
            icon="apps",
            title="Limpar Cache da Microsoft Store",
            description="Corrige a loja do Windows quando ela não abre, fica carregando sem parar ou não baixa apps.",
            button_text="Limpar cache da loja",
            command=self._handle_reset_store,
            primary=False,
        )
        self._add_fluent_row(
            inner,
            row=5,
            icon="restore",
            title="Criar Ponto de Restauração de Segurança",
            description="Salva um ponto de retorno do Windows antes de fazer alterações ou reparos importantes.",
            button_text="Criar ponto agora",
            command=self._handle_create_restore_point,
            primary=False,
        )
        self._add_fluent_row(
            inner,
            row=6,
            icon="repair",
            title="Reparar Arquivos do Windows (DISM + SFC)",
            description="Verifica e restaura arquivos danificados do sistema. Requer Modo Administrador (5 a 15 min).",
            button_text="Iniciar reparo",
            command=self._handle_repair_windows,
            primary=False,
        )

    # ------------------------------------------------------------------
    # Página 5: Auto-reparo e Registros
    # ------------------------------------------------------------------
    def _build_page_autoreparo(self) -> None:
        inner = self._create_page(
            "autoreparo",
            "Auto-reparo e Registros",
            "Verifique a integridade do próprio aplicativo, repare fontes do instalador e consulte os detalhes.",
        )

        self._add_fluent_row(
            inner,
            row=1,
            icon="shield",
            title="Executar Auto-reparo do Aplicativo",
            description="Valida configurações locais, rotaciona logs antigos e repara fontes do winget automaticamente.",
            button_text="Executar auto-reparo",
            command=self._handle_self_heal,
        )

        log_card = ctk.CTkFrame(
            inner,
            corner_radius=12,
            fg_color=T.BG_SURFACE,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
        )
        log_card.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        log_card.grid_columnconfigure(0, weight=1)

        log_head = ctk.CTkFrame(log_card, fg_color="transparent")
        log_head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        log_head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            log_head,
            text="Registro técnico de atividades",
            font=ctk.CTkFont(family=T.Typography.display, size=14, weight="bold"),
            text_color=T.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            log_head,
            text="Copiar",
            width=78,
            height=28,
            corner_radius=6,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_PRIMARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self._copy_logs,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            log_head,
            text="Limpar",
            width=78,
            height=28,
            corner_radius=6,
            fg_color=T.BG_CONTROL,
            hover_color=T.BG_SURFACE_ALT,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            text_color=T.TEXT_SECONDARY,
            font=ctk.CTkFont(family=T.Typography.body, size=12),
            command=self._clear_logs,
        ).grid(row=0, column=2)

        self._log_box = ctk.CTkTextbox(
            log_card,
            height=240,
            corner_radius=8,
            fg_color=T.BG_CONTROL,
            text_color=T.TEXT_PRIMARY,
            border_width=1,
            border_color=T.BORDER_SUBTLE,
            font=ctk.CTkFont(family="Consolas", size=12),
            state="disabled",
        )
        self._log_box.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))
        if self._log_buffer:
            self._log_box.configure(state="normal")
            self._log_box.insert("end", "\n".join(self._log_buffer) + "\n")
            self._log_box.see("end")
            self._log_box.configure(state="disabled")

    # ------------------------------------------------------------------
    # Logs, Status e Execução Assíncrona
    # ------------------------------------------------------------------
    def _copy_logs(self) -> None:
        content = "\n".join(self._log_buffer).strip()
        if not content:
            return
        self.clipboard_clear()
        self.clipboard_append(content)
        self._set_status("Registros técnicos copiados para a área de transferência.", tone="success")

    def _clear_logs(self) -> None:
        self._log_buffer.clear()
        if self._log_box is not None:
            self._log_box.configure(state="normal")
            self._log_box.delete("1.0", "end")
            self._log_box.configure(state="disabled")

    def _append_log(self, line: str) -> None:
        self._log_buffer.append(line)
        if len(self._log_buffer) > 1000:
            self._log_buffer = self._log_buffer[-1000:]

        def _write() -> None:
            if self._log_box is None:
                return
            self._log_box.configure(state="normal")
            self._log_box.insert("end", line + "\n")
            self._log_box.see("end")
            self._log_box.configure(state="disabled")

        self.after(0, _write)

    def _set_status(self, message: str, tone: str = "neutral") -> None:
        dot_colors = {
            "neutral": T.ACCENT_LIGHT,
            "working": T.ACCENT_LIGHT,
            "success": T.SUCCESS_FG,
            "warning": T.WARNING_FG,
        }
        text_colors = {
            "neutral": T.TEXT_SECONDARY,
            "working": T.TEXT_PRIMARY,
            "success": T.SUCCESS_FG,
            "warning": T.WARNING_FG,
        }
        dot = dot_colors.get(tone, T.ACCENT_LIGHT)
        txt = text_colors.get(tone, T.TEXT_SECONDARY)

        def _apply() -> None:
            self._status_dot.configure(text_color=dot)
            self._status_label.configure(text=message, text_color=txt)

        self.after(0, _apply)

    def _start_status_pulse(self) -> None:
        self._stop_status_pulse()

        def _tick() -> None:
            if not self._is_busy or not self.winfo_exists():
                return
            self._pulse_state = not self._pulse_state
            self._status_dot.configure(text_color=T.ACCENT_LIGHT if self._pulse_state else T.ACCENT)
            self._pulse_after_id = self.after(420, _tick)

        _tick()

    def _stop_status_pulse(self) -> None:
        if self._pulse_after_id is not None:
            try:
                self.after_cancel(self._pulse_after_id)
            except Exception:
                pass
            self._pulse_after_id = None

    def _set_busy(self, busy: bool) -> None:
        self._is_busy = busy
        state = "disabled" if busy else "normal"
        for btn in self._action_buttons:
            btn.configure(state=state)
        self._refresh_btn.configure(state=state)
        if busy:
            self._progress.grid(row=1, column=2, padx=(12, 8), pady=12)
            self._progress.start()
            self._start_status_pulse()
        else:
            self._stop_status_pulse()
            self._progress.stop()
            self._progress.grid_forget()

    def _run_in_background(
        self,
        worker: Callable[[], tuple[bool, str]],
        refresh_after: bool = False,
    ) -> None:
        if self._is_busy:
            return
        self._set_busy(True)

        def _task() -> None:
            try:
                ok, summary = worker()
            except Exception as exc:
                write_error_log("background_worker", exc)
                ok = False
                summary = f"Ocorreu um erro inesperado: {exc}"

            def _finish() -> None:
                self._set_busy(False)
                self._set_status(summary, tone="success" if ok else "warning")
                if refresh_after:
                    self.refresh_health()
                if ok:
                    messagebox.showinfo("Concluído", summary, parent=self)
                else:
                    messagebox.showwarning("Atenção", summary, parent=self)

            self.after(0, _finish)

        threading.Thread(target=_task, daemon=True).start()

    # ------------------------------------------------------------------
    # Handlers de negócio
    # ------------------------------------------------------------------
    def refresh_health(self) -> None:
        health: SystemHealth = get_system_health()
        self._last_health = health
        status = health.overall_status
        bg_color, fg_color, ring_color = STATUS_STYLES.get(status, (T.SUCCESS_BG, T.SUCCESS_FG, T.ACCENT_LIGHT))

        score = _compute_health_score(health)
        self._score_gauge.animate_to(
            target_percent=score,
            value_formatter=lambda v: f"{v:.0f}",
            final_text=f"{score}",
            caption=f"Saúde • {status}",
            arc_color=ring_color,
        )

        self._health_badge.configure(text=f"Estado: {status}", fg_color=bg_color, text_color=fg_color)
        self._os_label.configure(text=health.os_name)

        drive_name = health.system_drive.rstrip("\\")
        self._disk_gauge._title_label.configure(text=f"Disco ({drive_name})")
        self._disk_gauge.animate_to(
            target_percent=health.disk_percent,
            final_text=f"{health.disk_percent:.0f}%",
            caption="usado",
            subtitle=f"{health.disk_free_gb:.0f} GB livres",
            arc_color=_gauge_color(health.disk_percent),
        )

        if health.ram_total_gb > 0:
            self._ram_gauge.animate_to(
                target_percent=health.ram_percent,
                final_text=f"{health.ram_percent:.0f}%",
                caption="em uso",
                subtitle=f"{health.ram_used_gb:.1f} / {health.ram_total_gb:.0f} GB",
                arc_color=_gauge_color(health.ram_percent),
            )
        else:
            self._ram_gauge.set_value(0, value_text="--", caption="", subtitle="Indisponível")

        if health.warnings:
            self._hero_title.configure(text="Vale fazer uma revisão rápida")
            self._warning_label.configure(text="• " + "\n• ".join(health.warnings), text_color=T.WARNING_FG)
        else:
            self._hero_title.configure(text="Seu computador está saudável")
            self._warning_label.configure(
                text="Nenhum alerta urgente encontrado. Você pode fazer uma limpeza rápida quando quiser.",
                text_color=T.TEXT_SECONDARY,
            )

        if hasattr(self, "_install_selected_btn"):
            self._install_selected_btn.configure(
                text="Instalar selecionados" if health.winget_available else "Abrir downloads oficiais"
            )

    def _ensure_winget_for_upgrade(self) -> bool:
        if self._last_health and not self._last_health.winget_available:
            if self._last_health.supports_winget:
                open_store = messagebox.askyesno(
                    "Ativar instalador do Windows",
                    "A atualização automática em 1 clique usa o 'Instalador de Aplicativo' oficial da Microsoft, "
                    "que ainda não está ativo neste Windows.\n\n"
                    "Deseja abrir a Microsoft Store direto na página dele para ativar?",
                    parent=self,
                )
                if open_store:
                    webbrowser.open(APP_INSTALLER_STORE_URI)
            else:
                messagebox.showinfo(
                    "Recurso exclusivo do Windows 10 e 11",
                    "A atualização automática de todos os programas usa uma ferramenta oficial disponível "
                    "a partir do Windows 10.\n\n"
                    "Você ainda pode usar a aba 'Programas' para abrir as páginas oficiais seguras no navegador.",
                    parent=self,
                )
            return False
        return True

    def _handle_install_from_page(self) -> None:
        selected = [item for var, item in self._software_vars.values() if var.get()]
        if not selected:
            messagebox.showinfo(
                "Nenhum programa selecionado",
                "Marque pelo menos um programa da lista para instalar.",
                parent=self,
            )
            return

        use_winget = True if self._last_health is None else self._last_health.winget_available
        if not use_winget:
            opened = open_official_downloads(selected)
            msg = f"Abrimos {opened} página(s) oficial(is) de download no seu navegador."
            self._set_status(msg, tone="success")
            messagebox.showinfo("Downloads oficiais abertos", msg, parent=self)
            return

        def _worker() -> tuple[bool, str]:
            outcomes = install_software_list(
                selected,
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            ok_count = sum(1 for o in outcomes if o.success)
            failed_items = [o.item for o in outcomes if not o.success]
            healed_any = any(o.auto_healed for o in outcomes)

            if not failed_items:
                extra = " (com autocorreção automática das fontes)" if healed_any else ""
                return True, f"Pronto! Todos os {ok_count} programa(s) foram instalados com sucesso{extra}."

            failed_names = ", ".join(item.name for item in failed_items)
            self.after(0, lambda: self._offer_fallback_downloads(failed_items))
            return (
                False,
                f"{ok_count} programa(s) instalados e {len(failed_items)} falharam ({failed_names}). "
                "Oferecemos abrir os links oficiais de download como alternativa.",
            )

        self._run_in_background(_worker, refresh_after=True)

    def _offer_fallback_downloads(self, failed_items: list[SoftwareItem]) -> None:
        names = ", ".join(item.name for item in failed_items)
        ask = messagebox.askyesno(
            "Abrir downloads oficiais?",
            f"A instalação automática não conseguiu concluir: {names}.\n\n"
            "Deseja que o assistente abra as páginas oficiais seguras desses programas no navegador?",
            parent=self,
        )
        if ask:
            open_official_downloads(failed_items)

    def _handle_upgrade_all(self) -> None:
        if not self._ensure_winget_for_upgrade():
            return
        confirm = messagebox.askyesno(
            "Atualizar programas",
            "O assistente vai verificar e atualizar seus programas automaticamente usando a ferramenta oficial do Windows.\n\n"
            "Dica: salve trabalhos abertos antes de continuar. Deseja iniciar?",
            parent=self,
        )
        if not confirm:
            return

        self._run_in_background(
            lambda: upgrade_all_software(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            ),
            refresh_after=True,
        )

    def _handle_clean_temp(self) -> None:
        if self._is_busy:
            return
        self._set_busy(True)
        self._set_status("Analisando arquivos temporários do sistema...", tone="working")

        def _scan() -> None:
            preview = preview_temp_cleanup()
            self.after(0, lambda: self._on_temp_preview_ready(preview))

        threading.Thread(target=_scan, daemon=True).start()

    def _on_temp_preview_ready(self, preview: CleanupPreview) -> None:
        self._set_busy(False)

        if preview.file_count == 0:
            self._set_status(
                "Seu PC já está bem limpo! Não encontramos arquivos temporários relevantes.",
                tone="success",
            )
            messagebox.showinfo(
                "Tudo limpo",
                "Não encontramos arquivos temporários relevantes para remover agora.",
                parent=self,
            )
            return

        confirm = messagebox.askyesno(
            "Limpeza segura do PC",
            f"Encontramos cerca de {preview.total_mb:.1f} MB em {preview.file_count} arquivos temporários.\n\n"
            "Fique tranquilo: suas fotos, documentos, vídeos e downloads NÃO serão tocados.\n\n"
            "Deseja fazer a limpeza agora?",
            parent=self,
        )
        if not confirm:
            self._set_status("Limpeza cancelada. Nenhum arquivo foi removido.", tone="neutral")
            return

        def _worker() -> tuple[bool, str]:
            report = clean_temp_files(
                directories=preview.directories,
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return (
                True,
                f"Limpeza concluída! Liberamos {report.freed_mb:.1f} MB ({report.removed_files} itens removidos). "
                f"Arquivos em uso pelo Windows ({report.skipped_files}) foram mantidos com segurança.",
            )

        self._run_in_background(_worker, refresh_after=True)

    def _handle_repair_network(self) -> None:
        confirm = messagebox.askyesno(
            "Consertar Internet",
            "Vamos limpar o cache de endereços e renovar sua conexão com o roteador.\n\n"
            "A internet pode piscar por alguns segundos durante o processo. Deseja continuar?",
            parent=self,
        )
        if not confirm:
            return

        def _worker() -> tuple[bool, str]:
            report = repair_network(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_repair_windows(self) -> None:
        if not is_admin():
            ask = messagebox.askyesno(
                "Permissão de Administrador necessária",
                "Para verificar e reparar arquivos do sistema do Windows, o aplicativo precisa rodar no Modo Administrador.\n\n"
                "Deseja reabrir o HelpTI como Administrador agora?",
                parent=self,
            )
            if ask:
                self._handle_relaunch_admin()
            return

        confirm = messagebox.askyesno(
            "Reparar Arquivos do Windows",
            "Essa rotina usa as ferramentas oficiais da Microsoft (DISM e SFC) para encontrar e corrigir arquivos corrompidos do Windows.\n\n"
            "O processo é seguro, mas pode levar entre 5 e 15 minutos. Deseja iniciar agora?",
            parent=self,
        )
        if not confirm:
            return

        create_rp = messagebox.askyesno(
            "Ponto de Restauração de Segurança",
            "Deseja criar um Ponto de Restauração do Windows antes de iniciar o reparo? (Recomendado)",
            parent=self,
        )

        def _worker() -> tuple[bool, str]:
            if create_rp:
                create_restore_point(
                    description="HelpTI - Antes do Reparo",
                    on_status=lambda msg: self._set_status(msg, tone="working"),
                    on_output=self._append_log,
                )
            report = repair_windows_system(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_symptom(self, symptom: SymptomItem) -> None:
        action = symptom.action_id
        if action == "clean_temp":
            self._handle_clean_temp()
        elif action == "repair_network":
            self._handle_repair_network()
        elif action == "preset_casa":
            self._select_page("programas")
            preset = get_preset_by_key("casa")
            if preset:
                self._apply_software_preset(preset)
        elif action == "repair_spooler":
            self._handle_repair_spooler()
        elif action == "repair_windows":
            self._handle_repair_windows()

    def _handle_copy_support_summary(self) -> None:
        recent = "\n".join(self._log_buffer).strip()
        summary = build_support_summary(health=self._last_health, recent_notes=recent)
        self.clipboard_clear()
        self.clipboard_append(summary)
        self._set_status("Resumo técnico copiado! Pode colar direto no WhatsApp ou enviar para o suporte.", tone="success")
        messagebox.showinfo(
            "Resumo copiado",
            "Copiamos um resumo limpo do estado do seu PC (sem nenhum dado pessoal).\n\n"
            "Agora basta abrir o WhatsApp, e-mail ou chat de suporte e apertar Ctrl+V para colar!",
            parent=self,
        )

    def _handle_export_bundle(self) -> None:
        selected = [item for var, item in self._software_vars.values() if var.get()]
        if not selected:
            messagebox.showinfo(
                "Nenhum programa selecionado",
                "Marque primeiro os programas que deseja salvar no pacote (por exemplo, o padrão da sua empresa).",
                parent=self,
            )
            return
        file_path = filedialog.asksaveasfilename(
            parent=self,
            title="Salvar pacote de programas",
            defaultextension=".json",
            initialfile="pacote_empresa.json",
            filetypes=[("Pacote HelpTI (*.json)", "*.json")],
        )
        if not file_path:
            return
        try:
            saved = export_software_bundle(file_path, selected, bundle_name=os.path.splitext(os.path.basename(file_path))[0])
            msg = f"Pacote salvo com {len(selected)} programa(s) em: {saved.name}"
            self._set_status(msg, tone="success")
            messagebox.showinfo(
                "Pacote salvo com sucesso",
                f"{msg}\n\nVocê pode enviar esse arquivo para qualquer outro computador e carregar pelo botão 'Carregar pacote'.",
                parent=self,
            )
        except Exception as exc:
            messagebox.showwarning("Erro ao salvar pacote", f"Não foi possível salvar o arquivo: {exc}", parent=self)

    def _handle_import_bundle(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self,
            title="Carregar pacote de programas (.json)",
            filetypes=[("Pacote HelpTI (*.json)", "*.json")],
        )
        if not file_path:
            return
        try:
            name, matched, unknown = import_software_bundle(file_path)
        except Exception as exc:
            messagebox.showwarning(
                "Arquivo inválido",
                f"Não foi possível ler este pacote:\n{exc}",
                parent=self,
            )
            return

        matched_ids = {item.winget_id for item in matched}
        for winget_id, (var, _item) in self._software_vars.items():
            var.set(winget_id in matched_ids)

        extra = f" ({len(unknown)} item(ns) desconhecido(s) ignorado(s))" if unknown else ""
        msg = f"Pacote '{name}' carregado com {len(matched)} programa(s) marcado(s){extra}."
        self._set_status(msg, tone="success")
        messagebox.showinfo("Pacote carregado", f"{msg}\n\nClique em 'Instalar selecionados' quando estiver pronto.", parent=self)

    def _handle_repair_spooler(self) -> None:
        if not is_admin():
            ask = messagebox.askyesno(
                "Permissão de Administrador necessária",
                "Para destravar a fila de impressão e reiniciar o serviço da impressora, o aplicativo precisa rodar no Modo Administrador.\n\n"
                "Deseja reabrir como Administrador agora?",
                parent=self,
            )
            if ask:
                self._handle_relaunch_admin()
            return

        confirm = messagebox.askyesno(
            "Destravar Fila de Impressão",
            "Vamos pausar o serviço de impressão, limpar documentos travados na fila e reiniciar a impressora.\n\n"
            "Deseja continuar?",
            parent=self,
        )
        if not confirm:
            return

        def _worker() -> tuple[bool, str]:
            report = repair_print_spooler(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_create_restore_point(self) -> None:
        if not is_admin():
            ask = messagebox.askyesno(
                "Permissão de Administrador necessária",
                "Para criar um Ponto de Restauração do Windows, o aplicativo precisa rodar no Modo Administrador.\n\n"
                "Deseja reabrir como Administrador agora?",
                parent=self,
            )
            if ask:
                self._handle_relaunch_admin()
            return

        def _worker() -> tuple[bool, str]:
            report = create_restore_point(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_restart_explorer(self) -> None:
        confirm = messagebox.askyesno(
            "Reiniciar Barra de Tarefas",
            "A barra de tarefas e a área de trabalho vão piscar por 2 segundos e voltar ao normal.\n\n"
            "Seus programas abertos não serão fechados. Deseja continuar?",
            parent=self,
        )
        if not confirm:
            return

        def _worker() -> tuple[bool, str]:
            report = restart_windows_explorer(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_reset_store(self) -> None:
        def _worker() -> tuple[bool, str]:
            report = reset_microsoft_store_cache(
                on_status=lambda msg: self._set_status(msg, tone="working"),
                on_output=self._append_log,
            )
            return report.success, report.summary

        self._run_in_background(_worker)

    def _handle_self_heal(self) -> None:
        def _worker() -> tuple[bool, str]:
            self._set_status("Verificando e corrigindo configurações e fontes do aplicativo...", tone="working")
            can_heal_winget = True if self._last_health is None else self._last_health.winget_available
            report = run_self_check(
                repair_winget=can_heal_winget,
                on_output=self._append_log,
            )
            return report.healthy, report.summary

        self._run_in_background(_worker, refresh_after=True)

    def _handle_relaunch_admin(self) -> None:
        if relaunch_as_admin():
            self.destroy()
        else:
            messagebox.showwarning(
                "Não foi possível elevar permissão",
                "A permissão de Administrador não foi concedida. Você ainda pode usar as outras funções normalmente.",
                parent=self,
            )


def run_app() -> None:
    """Inicia a interface gráfica do Assistente do PC."""
    app = AssistentePCApp()
    app.mainloop()
