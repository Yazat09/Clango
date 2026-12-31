"""Frosted glass matte Tkinter widgets with specular top-edge highlights and Acrylic recording pill."""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from theme import (
    ACCENT,
    ACCENT_DEEP,
    ACCENT_DEEP_HOVER,
    ACCENT_HOVER,
    BG_CARD,
    BG_CARD_ALT,
    BG_INPUT,
    BG_KEYCAP,
    BG_PRIMARY,
    BG_SECONDARY,
    BORDER_EMERALD,
    BORDER_STRONG,
    BORDER_SUBTLE,
    DANGER,
    DANGER_DEEP,
    GLASS_EDGE_BOTTOM,
    GLASS_EDGE_EMERALD_TOP,
    GLASS_EDGE_TOP,
    GLASS_TINT_EMERALD,
    GLASS_TINT_EMERALD_HOVER,
    TEXT_MUTED,
    TEXT_ON_ACCENT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    apply_acrylic_backdrop,
    font,
)
from win_integration import make_window_non_focusable


class FlatButton(tk.Label):
    """Crisp frosted glass button with hairline specular border and hover feedback."""

    VARIANTS = {
        "primary": (ACCENT, ACCENT_HOVER, TEXT_ON_ACCENT, GLASS_EDGE_EMERALD_TOP),
        "secondary": (BG_CARD_ALT, "#26323C", TEXT_PRIMARY, GLASS_EDGE_TOP),
        "emerald_soft": (GLASS_TINT_EMERALD, GLASS_TINT_EMERALD_HOVER, TEXT_PRIMARY, BORDER_EMERALD),
        "danger": (DANGER_DEEP, "#4E1F22", "#FCA5A5", DANGER),
        "ghost": (BG_PRIMARY, BG_CARD, TEXT_SECONDARY, BG_PRIMARY),
        "card_ghost": (BG_CARD, BG_CARD_ALT, TEXT_SECONDARY, BG_CARD),
    }

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command: Optional[Callable[[], None]] = None,
        variant: str = "secondary",
        padx: int = 14,
        pady: int = 7,
        font_size: int = 9,
        weight: str = "bold",
        bg_override: Optional[str] = None,
        **kwargs,
    ) -> None:
        bg, hover_bg, fg, border = self.VARIANTS.get(variant, self.VARIANTS["secondary"])
        if bg_override:
            bg = bg_override
            border = BORDER_SUBTLE
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._command = command
        self._enabled = True

        super().__init__(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            font=font(font_size, weight),
            padx=padx,
            pady=pady,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
            **kwargs,
        )
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_enter(self, _e=None) -> None:
        if self._enabled:
            self.configure(bg=self._hover_bg)

    def _on_leave(self, _e=None) -> None:
        if self._enabled:
            self.configure(bg=self._bg)

    def _on_click(self, _e=None) -> None:
        if self._enabled and self._command:
            self._command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if enabled:
            self.configure(fg=self._fg, cursor="hand2")
        else:
            self.configure(fg=TEXT_MUTED, bg=self._bg, cursor="arrow")


class ToggleSwitch(tk.Canvas):
    """Minimal glass-styled pill toggle switch."""

    def __init__(
        self,
        parent: tk.Widget,
        variable: tk.BooleanVar,
        command: Optional[Callable[[], None]] = None,
        bg: str = BG_CARD,
    ) -> None:
        super().__init__(parent, width=42, height=22, bg=bg, highlightthickness=0, cursor="hand2")
        self._var = variable
        self._command = command
        self.bind("<Button-1>", self._toggle)
        self._var.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _toggle(self, _e=None) -> None:
        self._var.set(not self._var.get())
        if self._command:
            self._command()

    def _draw(self) -> None:
        self.delete("all")
        on = bool(self._var.get())
        track = ACCENT if on else "#25303A"
        outline = GLASS_EDGE_EMERALD_TOP if on else GLASS_EDGE_TOP
        self.create_oval(1, 1, 21, 21, fill=track, outline=outline)
        self.create_oval(21, 1, 41, 21, fill=track, outline=outline)
        self.create_rectangle(11, 1, 31, 21, fill=track, outline="")
        self.create_line(11, 1, 31, 1, fill=outline)
        self.create_line(11, 21, 31, 21, fill=ACCENT_DEEP if on else GLASS_EDGE_BOTTOM)
        kx = 24 if on else 4
        self.create_oval(kx, 4, kx + 14, 18, fill=TEXT_ON_ACCENT if on else TEXT_PRIMARY, outline="")


class Card(tk.Frame):
    """Elevated frosted glass card with hairline outer border and crisp 1px specular top edge."""

    def __init__(
        self,
        parent: tk.Widget,
        bg: str = BG_CARD,
        border: str = BORDER_SUBTLE,
        padx: int = 18,
        pady: int = 16,
        **kwargs,
    ) -> None:
        super().__init__(
            parent,
            bg=bg,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
            padx=padx,
            pady=pady,
            **kwargs,
        )
        top_edge = GLASS_EDGE_EMERALD_TOP if border == BORDER_EMERALD else GLASS_EDGE_TOP
        if border == DANGER:
            top_edge = "#F87171"
        elif border == "#F59E0B":
            top_edge = "#FBBF24"
        # Place specular top glass catch line without affecting pack/grid layout of children
        tk.Frame(self, bg=top_edge, height=1).place(x=-padx, y=-pady, relwidth=1.0, width=padx * 2)


def make_keycap(parent: tk.Widget, label: str, accent: bool = False) -> tk.Frame:
    """Create a bevelled frosted glass keycap badge for shortcuts (Ctrl, Shift, Space, F7)."""
    bg = GLASS_TINT_EMERALD if accent else BG_KEYCAP
    border = BORDER_EMERALD if accent else BORDER_STRONG
    top_edge = GLASS_EDGE_EMERALD_TOP if accent else GLASS_EDGE_TOP
    outer = tk.Frame(parent, bg=border, padx=1, pady=1)
    tk.Frame(outer, bg=top_edge, height=1).pack(fill="x")
    inner = tk.Frame(outer, bg=bg, padx=11, pady=5)
    inner.pack()
    tk.Label(inner, text=label, bg=bg, fg=TEXT_PRIMARY, font=font(9, "bold", mono=True)).pack()
    tk.Frame(outer, bg=GLASS_EDGE_BOTTOM, height=2).pack(fill="x")
    return outer


def make_input(
    parent: tk.Widget,
    variable: tk.StringVar,
    *,
    show: str = "",
    width: int = 34,
    mono: bool = False,
    bg: str = BG_INPUT,
) -> tk.Entry:
    entry = tk.Entry(
        parent,
        textvariable=variable,
        show=show,
        width=width,
        bg=bg,
        fg=TEXT_PRIMARY,
        insertbackground=ACCENT,
        relief="flat",
        font=font(10, mono=mono),
        highlightthickness=1,
        highlightbackground=BORDER_SUBTLE,
        highlightcolor=ACCENT,
    )
    return entry


class ScrollFrame(tk.Frame):
    """Scrollable dark frosted glass container supporting mousewheel scrolling."""

    def __init__(self, parent: tk.Widget, bg: str = BG_PRIMARY, **kwargs) -> None:
        super().__init__(parent, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vscroll = tk.Scrollbar(
            self,
            orient="vertical",
            command=self.canvas.yview,
            bg=BG_SECONDARY,
            troughcolor=BG_PRIMARY,
            activebackground=BORDER_STRONG,
            relief="flat",
            width=10,
        )
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vscroll.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.vscroll.pack(side="right", fill="y")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Enter>", lambda _e: self._bind_wheel())
        self.canvas.bind("<Leave>", lambda _e: self._unbind_wheel())

    def _on_inner_configure(self, _e=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, e) -> None:
        self.canvas.itemconfigure(self._win_id, width=e.width)

    def _on_mousewheel(self, event) -> None:
        if self.inner.winfo_height() <= self.canvas.winfo_height():
            return
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_wheel(self) -> None:
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_wheel(self) -> None:
        self.canvas.unbind_all("<MouseWheel>")


class RecordingPill:
    """Non-focusable frosted glass recording indicator & status toast (WS_EX_NOACTIVATE + Acrylic)."""

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._win: Optional[tk.Toplevel] = None
        self._top_edge: Optional[tk.Frame] = None
        self._dot: Optional[tk.Canvas] = None
        self._label: Optional[tk.Label] = None
        self._sub: Optional[tk.Label] = None
        self._hide_after_id: Optional[str] = None
        self._bars: Optional[tk.Canvas] = None

    def _ensure_window(self) -> tk.Toplevel:
        if self._win is not None and self._win.winfo_exists():
            return self._win
        w = tk.Toplevel(self._root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        try:
            w.attributes("-alpha", 0.92)
        except Exception:
            pass
        w.configure(bg=BORDER_EMERALD)

        self._top_edge = tk.Frame(w, bg=GLASS_EDGE_EMERALD_TOP, height=1)
        self._top_edge.pack(fill="x", padx=1, pady=(1, 0))

        inner = tk.Frame(w, bg=BG_SECONDARY, padx=16, pady=10)
        inner.pack(padx=1, pady=(0, 1))

        self._dot = tk.Canvas(inner, width=12, height=12, bg=BG_SECONDARY, highlightthickness=0)
        self._dot.pack(side="left", padx=(0, 10))
        self._dot_id = self._dot.create_oval(1, 1, 11, 11, fill=ACCENT, outline="")

        text_col = tk.Frame(inner, bg=BG_SECONDARY)
        text_col.pack(side="left")
        self._label = tk.Label(text_col, text="Listening...", bg=BG_SECONDARY, fg=TEXT_PRIMARY, font=font(9, "bold"))
        self._label.pack(anchor="w")
        self._sub = tk.Label(text_col, text="", bg=BG_SECONDARY, fg=TEXT_SECONDARY, font=font(8))
        self._sub.pack(anchor="w")

        self._bars = tk.Canvas(inner, width=32, height=16, bg=BG_SECONDARY, highlightthickness=0)
        self._bars.pack(side="left", padx=(12, 0))

        self._win = w
        w.update_idletasks()
        apply_acrylic_backdrop(w, enabled=True, tint_hex="11161A", tint_alpha=0xC4)
        make_window_non_focusable(w)
        return w

    def _position(self) -> None:
        if self._win is None:
            return
        self._win.update_idletasks()
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        pw = self._win.winfo_reqwidth()
        ph = self._win.winfo_reqheight()
        x = (sw - pw) // 2
        y = sh - ph - 68
        self._win.geometry(f"+{x}+{y}")

    def show(
        self,
        title: str,
        subtitle: str = "",
        *,
        dot_color: str = ACCENT,
        level: float = 0.0,
        auto_hide_ms: int = 0,
    ) -> None:
        w = self._ensure_window()
        if self._hide_after_id:
            try:
                self._root.after_cancel(self._hide_after_id)
            except Exception:
                pass
            self._hide_after_id = None

        w.configure(bg=BORDER_EMERALD if dot_color == ACCENT else BORDER_STRONG)
        if self._top_edge:
            self._top_edge.configure(bg=GLASS_EDGE_EMERALD_TOP if dot_color == ACCENT else GLASS_EDGE_TOP)
        self._dot.itemconfigure(self._dot_id, fill=dot_color)
        self._label.configure(text=title)
        self._sub.configure(text=subtitle)
        if subtitle:
            if not self._sub.winfo_ismapped():
                self._sub.pack(anchor="w")
        else:
            self._sub.pack_forget()

        self._draw_bars(level, dot_color)
        self._position()
        w.deiconify()
        make_window_non_focusable(w)

        if auto_hide_ms > 0:
            self._hide_after_id = self._root.after(auto_hide_ms, self.hide)

    def _draw_bars(self, level: float, color: str) -> None:
        if not self._bars:
            return
        self._bars.delete("all")
        if level <= 0.001:
            return
        factors = (0.45, 0.85, 1.0, 0.7, 0.4)
        for i, f in enumerate(factors):
            h = max(3, int(min(1.0, level * f) * 14))
            x = i * 6 + 2
            y0 = (16 - h) // 2
            self._bars.create_rectangle(x, y0, x + 3, y0 + h, fill=color, outline="")

    def hide(self) -> None:
        if self._hide_after_id:
            try:
                self._root.after_cancel(self._hide_after_id)
            except Exception:
                pass
            self._hide_after_id = None
        if self._win is not None and self._win.winfo_exists():
            self._win.withdraw()
