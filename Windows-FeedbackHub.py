import ctypes
import ctypes.wintypes
import random
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

try:
    import keyboard
    KEYBOARD_AVAILABLE = True
except ImportError:
    KEYBOARD_AVAILABLE = False

# ---------------------------------------------------------------------------
# Windows 11 DWM helpers  (Mica backdrop, dark title bar, rounded corners)
# ---------------------------------------------------------------------------

def _dwm_set_attr(hwnd: int, attr: int, value: int) -> None:
    """Call DwmSetWindowAttribute with a single DWORD value."""
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, attr,
            ctypes.byref(ctypes.c_int(value)),
            ctypes.sizeof(ctypes.c_int),
        )
    except Exception:
        pass


def apply_win11_chrome(hwnd: int) -> None:
    """
    Apply Windows 11 visual chrome to *hwnd*:
      • dark immersive title bar
      • DWMWCP_ROUND window corner preference
      • Mica Alt backdrop (DWMSBT_TABBEDWINDOW = 4 → warm tint, like Feedback Hub)
    """
    DWMWA_USE_IMMERSIVE_DARK_MODE   = 20
    DWMWA_WINDOW_CORNER_PREFERENCE  = 33   # Win 11 build 22000+
    DWMWA_SYSTEMBACKDROP_TYPE       = 38   # Win 11 build 22621+

    DWMWCP_ROUND       = 2
    DWMSBT_TABBEDWINDOW = 4   # "Mica Alt" – color-tinted translucency

    _dwm_set_attr(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE,  1)
    _dwm_set_attr(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND)
    _dwm_set_attr(hwnd, DWMWA_SYSTEMBACKDROP_TYPE,      DWMSBT_TABBEDWINDOW)


def _enable_dpi_awareness() -> None:
    """
    Opt this process into per-monitor DPI awareness so Windows renders
    Tkinter at native resolution instead of blurring it via DWM scaling.
    Must be called before any Tk window is created.
    """
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4  (Win 10 1703+)
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_ssize_t(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


# Enable DPI awareness before any window is created.
_enable_dpi_awareness()

# ---------------------------------------------------------------------------
# Typing engine
# ---------------------------------------------------------------------------

ADJACENT_KEYS: dict[str, str] = {
    "a": "sqwz", "b": "vghn", "c": "xdfv", "d": "srfec", "e": "wrsd",
    "f": "drtgv", "g": "ftyhb", "h": "gyujn", "i": "uojk", "j": "huikm",
    "k": "jiol", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "aqwedz", "t": "rfgy",
    "u": "yhij", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}


def _char_delay(wpm: float) -> float:
    """Return the inter-character delay in seconds for a given WPM."""
    chars_per_second = (wpm * 5) / 60.0
    return 1.0 / max(chars_per_second, 0.1)


def type_text(
    text: str,
    wpm: float,
    mistake_rate: float,
    slowdown_chance: float,
    stop_event: threading.Event,
    pause_event: threading.Event,
    status_callback,
) -> None:
    """
    Type *text* character-by-character using the ``keyboard`` library.

    Parameters
    ----------
    text:            The string to type.
    wpm:             Target words-per-minute (1-300).
    mistake_rate:    Probability (0-1) of making a typo on any given character.
    slowdown_chance: Probability (0-1) of a short hesitation between characters.
    stop_event:      Set this event from another thread to abort mid-run.
    pause_event:     Set this event to pause typing; clear it to resume.
    status_callback: Called with a status string when notable events occur.
    """
    base_delay = _char_delay(wpm)

    for char in text:
        if stop_event.is_set():
            status_callback("Stopped.")
            return

        # Wait while paused.
        while pause_event.is_set():
            if stop_event.is_set():
                status_callback("Stopped.")
                return
            time.sleep(0.05)

        # Random slowdown (human hesitation).
        if random.random() < slowdown_chance:
            pause = base_delay * random.uniform(2.0, 5.0)
            time.sleep(pause)

        # Possibly make a typo then correct it.
        if mistake_rate > 0 and random.random() < mistake_rate:
            wrong = _pick_wrong_char(char)
            if wrong:
                keyboard.write(wrong)
                time.sleep(base_delay * random.uniform(0.8, 1.5))
                keyboard.press_and_release("backspace")
                time.sleep(base_delay * random.uniform(0.5, 1.0))

        # Type the intended character.
        if char == "\n":
            keyboard.press_and_release("enter")
        elif char == "\t":
            keyboard.press_and_release("tab")
        else:
            keyboard.write(char)

        # Normal inter-character delay with slight jitter for realism.
        jitter = random.uniform(0.7, 1.3)
        time.sleep(base_delay * jitter)

    status_callback("Done.")


def _pick_wrong_char(char: str) -> str:
    """Return a plausible adjacent-key typo for *char*, or empty string."""
    lower = char.lower()
    neighbours = ADJACENT_KEYS.get(lower, "")
    if not neighbours:
        return ""
    wrong = random.choice(neighbours)
    return wrong.upper() if char.isupper() else wrong


# ---------------------------------------------------------------------------
# Rounded-card helper
# ---------------------------------------------------------------------------

class RoundedCard(tk.Canvas):
    """
    A Canvas that draws a rounded-rectangle background and lets you embed
    child widgets inside via ``interior`` (a plain Frame).

    The card auto-resizes with its parent when ``fill="both", expand=True``
    is used on the RoundedCard itself.
    """

    def __init__(self, parent, radius: int = 8,
                 bg_card: str = "#2b2b2b",
                 bg_window: str = "#202020",
                 border: str = "#3d3d3d",
                 **kwargs):
        super().__init__(
            parent,
            bg=bg_window,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._radius   = radius
        self._bg_card  = bg_card
        self._bg_win   = bg_window
        self._border   = border
        self._rect_id  = None

        # Transparent interior frame that sits over the canvas rect.
        self.interior = tk.Frame(self, bg=bg_card)
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event) -> None:
        w, h = event.width, event.height
        r = self._radius
        if self._rect_id:
            self.delete(self._rect_id)
        # Rounded rectangle via polygon with smooth corners.
        self._rect_id = self._rounded_rect(2, 2, w - 2, h - 2, r)
        # Place the interior frame inset by a few pixels.
        self.interior.place(x=r // 2 + 2, y=r // 2 + 2,
                            width=w - r - 4, height=h - r - 4)

    def _rounded_rect(self, x1, y1, x2, y2, r):
        pts = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        return self.create_polygon(
            pts, smooth=True,
            fill=self._bg_card,
            outline=self._border,
            width=1,
        )


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class WindowsFeedback(tk.Tk):
    """Main application window — Windows 11 Feedback Hub / Mica Alt style."""

    _HOTKEY = "f2"

    # States
    _IDLE   = "idle"
    _TYPING = "typing"
    _PAUSED = "paused"

    # ── Windows 11 dark-Mica palette ─────────────────────────────────
    # Mica Alt shifts the window tint slightly warm; we mirror that here.
    _BG       = "#202020"   # Root window (Mica backdrop bleeds through)
    _BG_CARD  = "#2b2b2b"   # Elevated surface (layer 1)
    _BG_INPUT = "#313131"   # Input / code surface (layer 2)
    _BORDER   = "#3d3d3d"   # Subtle card border
    _SEP      = "#383838"   # Intra-card separator
    _FG       = "#f3f3f3"   # Primary text
    _FG_SEC   = "#9d9d9d"   # Secondary / caption text
    _FG_DIS   = "#5a5a5a"   # Disabled text

    # Windows 11 system-accent colours
    _BLUE     = "#0078d4"   # Default accent (Fluent blue)
    _BLUE_HVR = "#1a8ce0"   # Hovered variant
    _GREEN    = "#107c10"   # Success
    _GREEN_HVR= "#218a21"
    _AMBER    = "#ca5010"   # Warning / pause
    _AMBER_HVR= "#d6611e"
    _RED      = "#c42b1c"   # Destructive

    # ── Geometric Unicode icons ───────────────────────────────────────
    _ICON_SEND   = "\u2192"   # →  submit / start
    _ICON_PAUSE  = "\u23F8"   # ⏸  pause
    _ICON_PLAY   = "\u25B6"   # ▶  resume
    _ICON_RESET  = "\u27F3"   # ⟳  reset
    _ICON_DOT    = "\u25CF"   # ●  status bullet

    def __init__(self):
        super().__init__()
        self.title("Feedback Hub")
        self.resizable(True, True)
        self.minsize(580, 700)
        self.configure(bg=self._BG)

        self._stop_event  = threading.Event()
        self._pause_event = threading.Event()
        self._typing_thread: threading.Thread | None = None
        self._hotkey_registered = False
        self._state = self._IDLE

        # Snap Tkinter's internal scaling unit to the physical screen DPI
        # so all font point-sizes and paddings map to true pixels on HiDPI
        # displays (e.g. 2K / 4K at 125 %, 150 %, 200 % Windows scaling).
        try:
            dpi = self.winfo_fpixels("1i")   # actual pixels per inch
            self.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            pass

        self._configure_styles()
        self._build_ui()
        self._register_hotkey()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Apply Mica + dark chrome after the window is visible.
        self.after(50, self._apply_dwm)

    # ------------------------------------------------------------------
    # DWM / Mica
    # ------------------------------------------------------------------

    def _apply_dwm(self) -> None:
        try:
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            if not hwnd:
                hwnd = self.winfo_id()
            apply_win11_chrome(hwnd)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Theme / ttk styles
    # ------------------------------------------------------------------

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        # Fluent-style horizontal slider.
        style.configure(
            "App.Horizontal.TScale",
            background=self._BG_CARD,
            troughcolor=self._SEP,
            troughrelief="flat",
            sliderlength=18,
            sliderrelief="flat",
            borderwidth=0,
        )
        style.map(
            "App.Horizontal.TScale",
            background=[("active", self._BLUE_HVR), ("!active", self._BLUE)],
        )

        # Thin, borderless scrollbar.
        style.configure(
            "App.Vertical.TScrollbar",
            background=self._SEP,
            troughcolor=self._BG_INPUT,
            borderwidth=0,
            arrowsize=0,
            width=4,
        )
        style.map(
            "App.Vertical.TScrollbar",
            background=[("active", self._FG_DIS)],
        )

    # ------------------------------------------------------------------
    # UI assembly
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = tk.Frame(self, bg=self._BG)
        root.pack(fill="both", expand=True, padx=20, pady=(16, 18))

        # ── Page header ───────────────────────────────────────────────
        hdr = tk.Frame(root, bg=self._BG)
        hdr.pack(fill="x", pady=(0, 6))

        # Back-arrow breadcrumb line (visual only)
        tk.Label(
            hdr,
            text="  Feedback Hub  \u203a  Share feedback",
            bg=self._BG, fg=self._FG_SEC,
            font=("Segoe UI Variable Text", 10),
            anchor="w",
        ).pack(anchor="w")

        title_row = tk.Frame(root, bg=self._BG)
        title_row.pack(fill="x", pady=(4, 2))

        # Icon badge
        badge = tk.Label(
            title_row,
            text="\u2328",            # ⌨
            bg=self._BLUE, fg="#ffffff",
            font=("Segoe UI Variable Display", 18, "bold"),
            width=2, relief="flat",
            padx=6, pady=4,
        )
        badge.pack(side="left", padx=(0, 12))

        tk.Label(
            title_row,
            text="Windows Feedback",
            bg=self._BG, fg=self._FG,
            font=("Segoe UI Variable Display Semib", 22, "bold"),
            anchor="w",
        ).pack(side="left", anchor="s")

        tk.Label(
            root,
            text="Give us your feedback about Windows 11 25H2",
            bg=self._BG, fg=self._FG_SEC,
            font=("Segoe UI Variable Text", 11),
            anchor="w",
        ).pack(anchor="w", pady=(0, 16))

        # Thin accent rule under header
        tk.Frame(root, bg=self._BLUE, height=1).pack(fill="x", pady=(0, 16))

        # ── Vertical split pane ───────────────────────────────────────
        pw = tk.PanedWindow(
            root, orient="vertical",
            bg=self._BG,
            sashwidth=8, sashrelief="flat",
            sashpad=2,
            opaqueresize=True, bd=0,
        )
        pw.pack(fill="both", expand=True)

        # ── Top pane: feedback text ───────────────────────────────────
        top_wrap = tk.Frame(pw, bg=self._BG)

        txt_card = RoundedCard(
            top_wrap, radius=8,
            bg_card=self._BG_CARD,
            bg_window=self._BG,
            border=self._BORDER,
        )
        txt_card.pack(fill="both", expand=True, pady=(0, 6))

        inner = txt_card.interior
        inner.columnconfigure(0, weight=1)
        inner.rowconfigure(1, weight=1)

        lbl_row = tk.Frame(inner, bg=self._BG_CARD)
        lbl_row.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        tk.Label(
            lbl_row,
            text="Feedback: ",     
            bg=self._BG_CARD, fg=self._FG_SEC,
            font=("Segoe UI Variable Text", 10),
            anchor="w",
        ).pack(side="left")
        tk.Label(
            lbl_row,
            text="Be as detailed as possible",
            bg=self._BG_CARD, fg=self._FG_DIS,
            font=("Segoe UI Variable Text", 9),
            anchor="e",
        ).pack(side="right")

        ta_frame = tk.Frame(inner, bg=self._BG_INPUT,
                            highlightbackground=self._SEP,
                            highlightthickness=1)
        ta_frame.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        ta_frame.columnconfigure(0, weight=1)
        ta_frame.rowconfigure(0, weight=1)

        self._text_area = tk.Text(
            ta_frame,
            bg=self._BG_INPUT, fg=self._FG,
            insertbackground=self._BLUE,
            selectbackground=self._BLUE, selectforeground="#ffffff",
            font=("Consolas", 11), wrap="word",
            relief="flat", bd=8,
            spacing1=2, spacing3=2,
            undo=True,
        )
        vsb = ttk.Scrollbar(
            ta_frame, command=self._text_area.yview,
            style="App.Vertical.TScrollbar",
        )
        self._text_area.configure(yscrollcommand=vsb.set)
        self._text_area.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

        pw.add(top_wrap, minsize=90, stretch="always")

        # ── Bottom pane: settings + actions ──────────────────────────
        bot_wrap = tk.Frame(pw, bg=self._BG)

        # Settings card
        set_card = RoundedCard(
            bot_wrap, radius=8,
            bg_card=self._BG_CARD,
            bg_window=self._BG,
            border=self._BORDER,
        )
        set_card.pack(fill="x", pady=(6, 0))
        sc = set_card.interior
        sc.columnconfigure(0, weight=1)

        tk.Label(
            sc,
            text="Feedback Interactions",     # ⚙
            bg=self._BG_CARD, fg=self._FG_SEC,
            font=("Segoe UI Variable Text", 10),
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(12, 8))

        self._wpm_var      = tk.DoubleVar(value=60)
        self._mistake_var  = tk.DoubleVar(value=5)
        self._slowdown_var = tk.DoubleVar(value=10)

        self._add_setting(
            sc, "How fast does Windows 11 25H2 feel compared to previous versions?",
            "WPM", self._wpm_var, 10, 300, first=True,
        )
        self._add_sep(sc)
        self._add_setting(
            sc, "How often does Windows 11 25H2 make mistakes, like misinterpreting your input or showing the wrong UI?",
            "%", self._mistake_var, 0, 50,
        )
        self._add_sep(sc)
        self._add_setting(
            sc, "How often does Windows 11 25H2 feel slow or unresponsive, like lagging or freezing briefly?",
            "%", self._slowdown_var, 0, 50, last=True,
        )

        # ── Action row (button + reset) ───────────────────────────────
        act = tk.Frame(bot_wrap, bg=self._BG)
        act.pack(fill="x", pady=(14, 0))

        self._action_btn = tk.Button(
            act,
            text=f"{self._ICON_SEND}  Start  (F2)",
            bg=self._BLUE, fg="#ffffff",
            activebackground=self._BLUE_HVR, activeforeground="#ffffff",
            font=("Segoe UI Variable Text", 13, "bold"),
            relief="flat", bd=0,
            highlightthickness=0,
            pady=12, cursor="hand2",
            command=self._on_action,
        )
        self._action_btn._base_bg  = self._BLUE
        self._action_btn._base_abg = self._BLUE_HVR
        self._action_btn.bind("<Enter>", self._btn_hover_enter)
        self._action_btn.bind("<Leave>", self._btn_hover_leave)
        self._action_btn.pack(side="left", fill="x", expand=True, ipady=2)

        self._reset_btn = tk.Button(
            act,
            text=f"{self._ICON_RESET}  Reset",
            bg=self._BG_CARD, fg=self._RED,
            activebackground=self._SEP, activeforeground=self._RED,
            font=("Segoe UI Variable Text", 12),
            relief="flat", bd=0,
            highlightthickness=1,
            highlightbackground=self._BORDER,
            pady=12, padx=18, cursor="hand2",
            command=self._reset_typing,
        )
        # Hidden initially; shown when typing/paused.

        # ── Status bar ────────────────────────────────────────────────
        status_row = tk.Frame(bot_wrap, bg=self._BG)
        status_row.pack(fill="x", pady=(10, 0))

        self._status_dot = tk.Label(
            status_row,
            text=self._ICON_DOT,
            bg=self._BG, fg=self._FG_DIS,
            font=("Segoe UI Variable Text", 10),
        )
        self._status_dot.pack(side="left", padx=(0, 5))

        self._status_var = tk.StringVar(value="Ready")
        tk.Label(
            status_row,
            textvariable=self._status_var,
            bg=self._BG, fg=self._FG_SEC,
            font=("Segoe UI Variable Text", 11),
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        pw.add(bot_wrap, minsize=260, stretch="never")

    # ------------------------------------------------------------------
    # Setting rows  (Fluent-style labelled sliders)
    # ------------------------------------------------------------------

    def _add_setting(self, parent, label: str, unit: str,
                     var: tk.DoubleVar, from_: float, to: float,
                     first: bool = False, last: bool = False) -> None:
        row = tk.Frame(parent, bg=self._BG_CARD)
        row.pack(fill="x", padx=16, pady=(10 if first else 6, 10 if last else 6))

        hdr = tk.Frame(row, bg=self._BG_CARD)
        hdr.pack(fill="x")

        tk.Label(
            hdr, text=label,
            bg=self._BG_CARD, fg=self._FG,
            font=("Segoe UI Variable Text", 12),
            anchor="w",
        ).pack(side="left")

        value_lbl = tk.Label(
            hdr,
            bg=self._BG_CARD, fg=self._BLUE,
            font=("Segoe UI Variable Text Semib", 12, "bold"),
            anchor="e",
        )
        value_lbl.pack(side="right")

        ttk.Scale(
            row, from_=from_, to=to,
            orient="horizontal", variable=var,
            style="App.Horizontal.TScale",
        ).pack(fill="x", pady=(6, 0))

        def _fmt(*_a):
            value_lbl.config(text=f"{int(float(var.get()))} {unit}")

        var.trace_add("write", _fmt)
        _fmt()

    def _add_sep(self, parent) -> None:
        tk.Frame(parent, bg=self._SEP, height=1).pack(fill="x", padx=16)

    # ------------------------------------------------------------------
    # Button hover helpers
    # ------------------------------------------------------------------

    def _btn_hover_enter(self, event) -> None:
        btn = event.widget
        if str(btn.cget("state")) != "disabled":
            btn.config(bg=self._lighten(btn._base_bg, 0.10))

    def _btn_hover_leave(self, event) -> None:
        btn = event.widget
        if str(btn.cget("state")) != "disabled":
            btn.config(bg=btn._base_bg)

    @staticmethod
    def _lighten(hex_color: str, amount: float = 0.10) -> str:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        r = min(255, int(r + (255 - r) * amount))
        g = min(255, int(g + (255 - g) * amount))
        b = min(255, int(b + (255 - b) * amount))
        return f"#{r:02x}{g:02x}{b:02x}"

    # ------------------------------------------------------------------
    # Hotkey
    # ------------------------------------------------------------------

    def _register_hotkey(self) -> None:
        if not KEYBOARD_AVAILABLE:
            self._set_status("'keyboard' module not found — F2 disabled.")
            return
        try:
            keyboard.add_hotkey(self._HOTKEY, self._on_action, suppress=False)
            self._hotkey_registered = True
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Could not register F2: {exc}")

    def _unregister_hotkey(self) -> None:
        if self._hotkey_registered and KEYBOARD_AVAILABLE:
            try:
                keyboard.remove_hotkey(self._HOTKEY)
            except Exception:  # noqa: BLE001
                pass
            self._hotkey_registered = False

    # ------------------------------------------------------------------
    # State machine  (idle → typing ⇌ paused → idle)
    # ------------------------------------------------------------------

    def _on_action(self) -> None:
        """Single handler for both the button click and the F2 hotkey."""
        if self._state == self._IDLE:
            self._start_typing()
        elif self._state == self._TYPING:
            self._pause_typing()
        elif self._state == self._PAUSED:
            self._resume_typing()

    def _start_typing(self) -> None:
        text = self._text_area.get("1.0", "end-1c")
        if not text.strip():
            self._set_status("Paste some text first.")
            return
        if not KEYBOARD_AVAILABLE:
            self._set_status("'keyboard' module not available.")
            return

        self._stop_event.clear()
        self._pause_event.clear()
        wpm     = max(1.0, float(self._wpm_var.get()))
        mistake = max(0.0, min(1.0, float(self._mistake_var.get()) / 100.0))
        slow    = max(0.0, min(1.0, float(self._slowdown_var.get()) / 100.0))

        self._typing_thread = threading.Thread(
            target=type_text,
            args=(text, wpm, mistake, slow,
                  self._stop_event, self._pause_event, self._set_status),
            daemon=True,
        )
        self._typing_thread.start()

        self._state = self._TYPING
        self._set_status(f"Typing at {int(wpm)} WPM…")
        self._text_area.config(state="disabled")
        self._reset_btn.pack(side="right", padx=(12, 0))
        self._apply_button_state()
        self.after(200, self._poll_typing_done)

    def _pause_typing(self) -> None:
        self._pause_event.set()
        self._state = self._PAUSED
        self._set_status("Paused")
        self._apply_button_state()

    def _resume_typing(self) -> None:
        self._pause_event.clear()
        self._state = self._TYPING
        wpm = int(max(1, self._wpm_var.get()))
        self._set_status(f"Typing at {wpm} WPM…")
        self._apply_button_state()

    def _reset_typing(self) -> None:
        """Full stop — back to idle."""
        self._stop_event.set()
        self._pause_event.clear()
        self._state = self._IDLE
        self._set_status("Ready")
        self._text_area.config(state="normal")
        self._reset_btn.pack_forget()
        self._apply_button_state()

    def _poll_typing_done(self) -> None:
        if self._typing_thread and self._typing_thread.is_alive():
            self.after(200, self._poll_typing_done)
        else:
            self._on_typing_finished()

    def _on_typing_finished(self) -> None:
        self._state = self._IDLE
        self._text_area.config(state="normal")
        self._reset_btn.pack_forget()
        self._apply_button_state()

    # ------------------------------------------------------------------
    # Button appearance per state
    # ------------------------------------------------------------------

    def _apply_button_state(self) -> None:
        """Update the action button text / colour for the current state."""
        cfg = {
            self._IDLE:   (f"{self._ICON_SEND}   Start  (F2)",
                           self._BLUE,   self._BLUE_HVR,  self._FG_DIS),
            self._TYPING: (f"{self._ICON_PAUSE}  Pause  (F2)",
                           self._AMBER,  self._AMBER_HVR, self._FG_DIS),
            self._PAUSED: (f"{self._ICON_PLAY}   Resume  (F2)",
                           self._GREEN,  self._GREEN_HVR, self._GREEN),
        }
        text, bg, abg, dot = cfg[self._state]
        self._action_btn.config(
            text=text,
            bg=bg, activebackground=abg,
        )
        self._action_btn._base_bg  = bg
        self._action_btn._base_abg = abg
        self._status_dot.config(fg=dot)

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _set_status(self, msg: str) -> None:
        """Thread-safe status bar update."""
        self.after(0, lambda: self._status_var.set(msg))

    def _on_close(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()
        self._unregister_hotkey()
        self.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app = WindowsFeedback()
    app.mainloop()
