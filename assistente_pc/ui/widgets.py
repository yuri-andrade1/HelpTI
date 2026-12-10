"""Componentes visuais customizados com renderização suave (anti-aliasing 4x via Pillow)."""

from __future__ import annotations

import math
import sys
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw

from assistente_pc.ui import theme as T


def bind_card_hover(
    card: ctk.CTkFrame,
    default_border: str = T.BORDER_SUBTLE,
    hover_border: str = T.ACCENT_BORDER,
    default_bg: str = T.BG_SURFACE,
    hover_bg: str = T.BG_SURFACE_ALT,
) -> None:
    """Adiciona destaque fluido estilo Windows 11 Fluent ao passar o mouse sobre um cartão."""

    def _enter(_e: tk.Event) -> None:
        try:
            card.configure(border_color=hover_border, fg_color=hover_bg)
        except tk.TclError:
            pass

    def _leave(_e: tk.Event) -> None:
        try:
            x, y = card.winfo_pointerxy()
            under = card.winfo_containing(x, y)
            if under is not None and str(under).startswith(str(card)):
                return
            card.configure(border_color=default_border, fg_color=default_bg)
        except tk.TclError:
            pass

    card.bind("<Enter>", _enter, add="+")
    card.bind("<Leave>", _leave, add="+")
    for child in card.winfo_children():
        child.bind("<Enter>", _enter, add="+")
        child.bind("<Leave>", _leave, add="+")


def get_asset_path(filename: str) -> Path:
    """Resolve o caminho de um asset tanto em modo dev quanto empacotado com PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = Path(sys._MEIPASS) / "assistente_pc" / "assets"  # type: ignore[attr-defined]
    else:
        base = Path(__file__).resolve().parent.parent / "assets"
    return base / filename


def create_brand_emblem(size: int = 40) -> ctk.CTkImage:
    """Carrega a logo oficial do Assistente do PC (com fallback vetorial se o arquivo faltar)."""
    logo_path = get_asset_path("logo.png")
    if logo_path.exists():
        img = Image.open(logo_path).convert("RGBA")
        return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo arredondado em azul profundo com borda luminosa
    pad = int(s * 0.04)
    radius = int(s * 0.26)
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=radius,
        fill=(13, 34, 53, 255),
        outline=(76, 194, 255, 210),
        width=max(2, scale),
    )

    # Escudo minimalista + linha de pulso de saúde no centro
    cx, cy = s / 2, s / 2
    shield = [
        (cx, s * 0.20),
        (s * 0.74, s * 0.30),
        (s * 0.70, s * 0.58),
        (cx, s * 0.80),
        (s * 0.30, s * 0.58),
        (s * 0.26, s * 0.30),
    ]
    draw.polygon(shield, fill=(0, 120, 212, 255))

    # Pulso/check estilizado em azul-celeste claro
    pulse = [
        (s * 0.37, s * 0.51),
        (s * 0.46, s * 0.60),
        (s * 0.65, s * 0.39),
    ]
    draw.line(pulse, fill=(243, 243, 245, 255), width=max(3, int(s * 0.07)), joint="curve")

    img = img.resize((size, size), Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    c = hex_color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int, int]:
    r = int(c1[0] + (c2[0] - c1[0]) * t)
    g = int(c1[1] + (c2[1] - c1[1]) * t)
    b = int(c1[2] + (c2[2] - c1[2]) * t)
    return (r, g, b, 255)


def _render_ring_image(
    percent: float,
    size: int,
    thickness: int,
    arc_color: str,
    track_color: str,
) -> ctk.CTkImage:
    """Renderiza um anel circular anti-aliased com gradiente suave e pontas perfeitamente alinhadas."""
    scale = 4
    s = size * scale
    t = thickness * scale
    pad = scale * 4

    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bbox = [pad, pad, s - pad, s - pad]
    # Trilha de fundo sutil
    draw.ellipse(bbox, outline=track_color, width=t)

    clamped = max(0.0, min(100.0, percent))
    if clamped > 0.5:
        sweep = (clamped / 100.0) * 360.0
        start_deg = -90.0

        # Gradiente sutil do azul profundo para a cor de destaque
        end_rgb = _hex_to_rgb(arc_color)
        start_rgb = (
            max(0, int(end_rgb[0] * 0.45)),
            max(0, int(end_rgb[1] * 0.65)),
            min(255, int(end_rgb[2] * 0.92)),
        )

        # Desenha o arco em segmentos suaves para criar gradiente real sem degraus
        segments = max(8, int(sweep / 6))
        seg_step = sweep / segments
        for i in range(segments):
            a0 = start_deg + i * seg_step
            a1 = start_deg + (i + 1) * seg_step + 1.2
            col = _lerp_color(start_rgb, end_rgb, i / max(1, segments - 1))
            draw.arc(bbox, start=a0, end=a1, fill=col, width=t)

        # Pontas arredondadas exatamente centralizadas na espessura do anel (zero saliência)
        r_mid = (s - 2 * pad - t) / 2.0
        cx, cy = s / 2.0, s / 2.0
        cap_r = (t - scale) / 2.0

        for deg, col in ((start_deg, (*start_rgb, 255)), (start_deg + sweep, (*end_rgb, 255))):
            rad = math.radians(deg)
            x = cx + r_mid * math.cos(rad)
            y = cy + r_mid * math.sin(rad)
            draw.ellipse([x - cap_r, y - cap_r, x + cap_r, y + cap_r], fill=col)

    img = img.resize((size, size), Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


class RadialGauge(ctk.CTkFrame):
    """Medidor circular suave estilo Microsoft PC Manager (Disco, RAM ou Saúde Geral)."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        size: int = 112,
        thickness: int = 9,
        title: str = "",
        subtitle: str = "",
        fg_color: str = "transparent",
    ) -> None:
        super().__init__(master, fg_color=fg_color)
        self._size = size
        self._thickness = thickness
        self._image_ref: ctk.CTkImage | None = None
        self._current_percent: float = 0.0
        self._anim_after_id: str | None = None

        self.grid_columnconfigure(0, weight=1)

        ring_holder = ctk.CTkFrame(self, width=size, height=size, fg_color="transparent")
        ring_holder.grid(row=0, column=0)
        ring_holder.grid_propagate(False)

        self._ring_label = ctk.CTkLabel(ring_holder, text="", fg_color="transparent")
        self._ring_label.place(relx=0.5, rely=0.5, anchor="center")

        center_stack = ctk.CTkFrame(ring_holder, fg_color="transparent")
        center_stack.place(relx=0.5, rely=0.5, anchor="center")

        self._value_label = ctk.CTkLabel(
            center_stack,
            text="--%",
            font=ctk.CTkFont(
                family=T.Typography.display,
                size=max(16, int(size * 0.21)),
                weight="bold",
            ),
            text_color=T.TEXT_PRIMARY,
            fg_color="transparent",
        )
        self._value_label.pack()

        self._inner_caption = ctk.CTkLabel(
            center_stack,
            text="",
            font=ctk.CTkFont(family=T.Typography.body, size=10),
            text_color=T.TEXT_SECONDARY,
            fg_color="transparent",
        )
        self._inner_caption.pack()

        self._title_label = ctk.CTkLabel(
            self,
            text=title,
            font=ctk.CTkFont(family=T.Typography.body, size=13, weight="bold"),
            text_color=T.TEXT_PRIMARY,
        )
        if title:
            self._title_label.grid(row=1, column=0, pady=(6, 0))

        self._subtitle_label = ctk.CTkLabel(
            self,
            text=subtitle,
            font=ctk.CTkFont(family=T.Typography.body, size=11),
            text_color=T.TEXT_SECONDARY,
        )
        if subtitle:
            self._subtitle_label.grid(row=2, column=0, pady=(1, 0))

        self.set_value(0, value_text="--%", caption="", arc_color=T.ACCENT_LIGHT)

    def _cancel_anim(self) -> None:
        if self._anim_after_id is not None:
            try:
                self.after_cancel(self._anim_after_id)
            except Exception:
                pass
            self._anim_after_id = None

    def set_value(
        self,
        percent: float,
        value_text: str | None = None,
        caption: str = "",
        subtitle: str | None = None,
        arc_color: str = T.ACCENT_LIGHT,
    ) -> None:
        self._cancel_anim()
        self._current_percent = max(0.0, min(100.0, percent))
        self._render_frame(
            percent=self._current_percent,
            value_text=value_text,
            caption=caption,
            subtitle=subtitle,
            arc_color=arc_color,
        )

    def animate_to(
        self,
        target_percent: float,
        value_formatter: object | None = None,
        final_text: str | None = None,
        caption: str = "",
        subtitle: str | None = None,
        arc_color: str = T.ACCENT_LIGHT,
        steps: int = 11,
        interval_ms: int = 18,
    ) -> None:
        """Anima o anel circular de forma ágil (~200 ms) com curva exponential ease-out."""
        self._cancel_anim()
        start_pct = self._current_percent
        end_pct = max(0.0, min(100.0, target_percent))

        if abs(end_pct - start_pct) < 0.5 or steps <= 1:
            self.set_value(end_pct, value_text=final_text, caption=caption, subtitle=subtitle, arc_color=arc_color)
            return

        def _step(frame: int) -> None:
            if not self.winfo_exists():
                return
            t = frame / steps
            eased = 1.0 - (1.0 - t) ** 3
            cur = start_pct + (end_pct - start_pct) * eased
            self._current_percent = cur

            if frame >= steps:
                txt = final_text if final_text is not None else f"{end_pct:.0f}%"
                self._anim_after_id = None
            elif callable(value_formatter):
                txt = str(value_formatter(cur))
            else:
                txt = f"{cur:.0f}%"

            self._render_frame(
                percent=cur,
                value_text=txt,
                caption=caption,
                subtitle=subtitle if frame == 1 or frame >= steps else None,
                arc_color=arc_color,
            )

            if frame < steps:
                self._anim_after_id = self.after(interval_ms, lambda: _step(frame + 1))

        _step(1)

    def _render_frame(
        self,
        percent: float,
        value_text: str | None,
        caption: str,
        subtitle: str | None,
        arc_color: str,
    ) -> None:
        self._image_ref = _render_ring_image(
            percent=percent,
            size=self._size,
            thickness=self._thickness,
            arc_color=arc_color,
            track_color=T.BORDER_SUBTLE,
        )
        self._ring_label.configure(image=self._image_ref)
        self._value_label.configure(text=value_text if value_text is not None else f"{percent:.0f}%")
        self._inner_caption.configure(text=caption)
        if subtitle is not None:
            self._subtitle_label.configure(text=subtitle)
            if not self._subtitle_label.winfo_ismapped():
                self._subtitle_label.grid(row=2, column=0, pady=(1, 0))
