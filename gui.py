#!/usr/bin/env python3
"""
Grafische Oberfläche – Getränkeautomat (Tkinter)
Handgeschriebener Code. Nutzt simulation.py als Steuerungsschicht.
Keine externen Abhängigkeiten – nur Python-Standardbibliothek.
"""

import io
import sys
import threading
from pathlib import Path

import tkinter as tk

sys.path.insert(0, str(Path(__file__).parent / "src-gen"))
from simulation import VendingMachine   # handgeschriebener Integrationscode
from statechart import Statechart       # generierter Code

# ---------------------------------------------------------------------------
# Farbpalette  (helles Theme)
# ---------------------------------------------------------------------------
# Hintergründe
BG       = "#F8F3F5"   # Hintergrundfarbe des gesamten Fensters
PANEL    = "#EDEFF0"   # Hintergrund der linken Karte (Display + Aktionsbuttons)
LOG_BG   = "#F7F7F9"   # Hintergrund des Log-Textfeldes

# LCD-Display (bewusst dunkel, wie ein echter Screen-Einsatz)
DISPLAY  = "#C598AF"   # Hintergrund des LCD-Display-Blocks
DISP_DIM = "#586584"   # Textfarbe der Bezeichnungen im Display (GUTHABEN, PREIS, ...)
DISP_VAL = "#CCD3EE"   # Textfarbe der Werte im Display (Betrag, Motorkoordinaten)

# Header
ACCENT   = "#5A7060"   # Hintergrundfarbe des Headers oben

# Schaltflächen-Hintergründe
BTN_PROD = "#CCD3EE"   # Hintergrundfarbe der drei Produktbuttons (Cola, Wasser, Fanta)
BTN_COIN = "#CCD3EE"   # Hintergrundfarbe der fünf Münzbuttons (10¢ – 2€)
BTN_CAN  = "#CCD3EE"   # Hintergrundfarbe des „Zahlung abbrechen"-Buttons
BTN_HTCH = "#9FABE0"   # Hintergrundfarbe des „Klappe schließen"-Buttons

# Schaltflächen-Textfarben
FG_PROD  = "#1A1D58"   # Textfarbe auf den Produktbuttons
FG_COIN  = "#3D4D42"   # Textfarbe auf den Münzbuttons
FG_CAN   = "#7D546A"   # Textfarbe auf dem „Zahlung abbrechen"-Button
FG_HTCH  = "#1A1D58"   # Textfarbe auf dem „Klappe schließen"-Button

# Allgemeiner Text
TEXT     = "#1A1D58"   # Allgemeine Textfarbe auf hellen Flächen (Abschnittslabel usw.)
DIM      = "#9BA3A8"   # Textfarbe für deaktivierte Elemente und Nebentexte

# Zustandsfarben (im dunklen Display-Block sichtbar)
C_IDLE    = "#513544"  # Farbe des Zustands-Punkts (●) und -Labels wenn IDLE
C_PAY     = "#9FABE0"  # Farbe des Zustands-Punkts und -Labels während der Zahlung
C_DISP    = "#C598AF"  # Farbe des Zustands-Punkts und -Labels im Dispenser-Ablauf
C_HATCH   = "#7482D2"  # Farbe des Zustands-Punkts wenn die Klappe offen ist (blinkt)

# Log-Farben (Textfarben der einzelnen Nachrichtenkategorien im Log-Feld)
LC_SYS    = "#A3AABB"  # System-Meldungen  (z. B. „Getränkeautomat gestartet")
LC_SENSOR = "#505BC5"  # Sensor-Meldungen  (z. B. Münzerkennung, Lagerstand)
LC_AKTOR  = "#7D546A"  # Aktor-Meldungen   (z. B. Klappe öffnet, Münzrückgabe)
LC_NUTZER = "#5A7060"  # Nutzer-Meldungen  (z. B. Produktwahl, Abbruch)
LC_FEHLER = "#A8738F"  # Fehler-Meldungen  (z. B. unbekannte Produkt-ID)
LC_MOTOR  = "#97B9A0"  # Motor-Meldungen   (z. B. Schrittposition X/Y)


# ---------------------------------------------------------------------------
# stdout → Log-Widget umleiten
# ---------------------------------------------------------------------------

class _LogRedirector(io.TextIOBase):
    def __init__(self, cb):
        self._cb = cb
    def write(self, text: str) -> int:
        if text and text.strip():
            self._cb(text.strip())
        return len(text)


# ---------------------------------------------------------------------------
# Farbiger Button (Frame + Label)
# tk.Button ignoriert bg auf macOS – diese Klasse umgeht das Problem.
# ---------------------------------------------------------------------------

class _FlatBtn(tk.Frame):

    _DIS_BG = "#DDDFE3"   # Hintergrund wenn deaktiviert
    _DIS_FG = "#A8ACAF"   # Text wenn deaktiviert

    def __init__(self, parent, text, bg, fg, active_bg,
                 active_fg="#F8F3F5", command=None,
                 font=None, padx=14, pady=10, anchor="center"):
        super().__init__(parent, bg=bg, cursor="hand2")
        self._bg        = bg
        self._fg        = fg
        self._active_bg = active_bg
        self._active_fg = active_fg
        self._command   = command
        self._enabled   = True

        self._lbl = tk.Label(self, text=text, bg=bg, fg=fg,
                             font=font, padx=padx, pady=pady, anchor=anchor)
        self._lbl.pack(fill="both", expand=True)

        for w in (self, self._lbl):
            w.bind("<ButtonPress-1>",   self._press)
            w.bind("<ButtonRelease-1>", self._release)
            w.bind("<Enter>",           self._hover_on)
            w.bind("<Leave>",           self._hover_off)

    def set_state(self, enabled: bool):
        self._enabled = enabled
        if enabled:
            self._recolor(self._bg, self._fg)
            self.config(cursor="hand2")
        else:
            self._recolor(self._DIS_BG, self._DIS_FG)
            self.config(cursor="arrow")

    def set_colors(self, bg: str, fg: str, active_bg: str | None = None):
        self._bg = bg
        self._fg = fg
        if active_bg is not None:
            self._active_bg = active_bg
        if self._enabled:
            self._recolor(bg, fg)

    def _recolor(self, bg, fg):
        self.config(bg=bg)
        self._lbl.config(bg=bg, fg=fg)

    def _press(self, _):
        if self._enabled:
            self._recolor(self._active_bg, self._active_fg)

    def _release(self, _):
        if self._enabled:
            self._recolor(self._bg, self._fg)
            if self._command:
                self._command()

    def _hover_on(self, _):
        if self._enabled:
            self._recolor(self._active_bg, self._active_fg)

    def _hover_off(self, _):
        if self._enabled:
            self._recolor(self._bg, self._fg)


# ---------------------------------------------------------------------------
# VendingMachine mit Schrittmodus (Subklasse, simulation.py bleibt unverändert)
# ---------------------------------------------------------------------------

class _StepVendingMachine(VendingMachine):
    """
    Überschreibt _run_motors: Wenn step_mode aktiv ist, wartet der Motor-Thread
    vor jedem Schritt auf advance_step() – so kann die GUI jeden Schritt einzeln
    auslösen und die Motorposition im Display inspizieren.
    """

    def __init__(self):
        super().__init__()
        self.step_mode      = False
        self.waiting_for_step = False
        self._step_event    = threading.Event()

    def advance_step(self):
        """Löst den nächsten Motor-Schritt aus (wird vom GUI-Button aufgerufen)."""
        self._step_event.set()

    def _run_motors(self):
        S  = Statechart.State
        sc = self.sc
        while sc.is_state_active(
                S.main_region_dispenser_r1move_motors_motor_xstep_x):
            if self.step_mode:
                # Auf Klick warten
                self.waiting_for_step = True
                self._step_event.clear()
                self._step_event.wait()
                self.waiting_for_step = False
                # Falls Schrittmodus zwischendurch deaktiviert wurde: weiter ohne Pause
            import time as _t
            _t.sleep(0.1)
            sc.run_cycle()
            if sc.is_state_active(
                    S.main_region_dispenser_r1move_motors_motor_xstep_x):
                print(f"  [Motor]  X:{sc.current_x}/{sc.target_x}"
                      f"  Y:{sc.current_y}/{sc.target_y}")


# ---------------------------------------------------------------------------
# Haupt-GUI
# ---------------------------------------------------------------------------

class VendingMachineGUI:

    _PRODUCTS = {
        1: ("Cola",    100),
        2: ("Wasser",   80),
        3: ("Fanta",   100),
    }
    _COINS = [10, 20, 50, 100, 200]

    def __init__(self):
        self._vm: VendingMachine | None = None
        self._blink_on = True

        self._root = tk.Tk()
        self._root.title("Getränkeautomat 3000")
        self._root.configure(bg=BG)
        self._root.resizable(False, False)

        self._build_ui()
        self._start_machine()
        self._poll()

    # ------------------------------------------------------------------
    # UI-Aufbau
    # ------------------------------------------------------------------

    def _build_ui(self):
        r = self._root

        # ── Header ──────────────────────────────────────────────────────
        hdr = tk.Frame(r, bg=ACCENT, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="HWR GETRÄNKEAUTOMAT",
                 font=("Helvetica Neue", 16, "bold"),
                 bg=ACCENT, fg="#F8F3F5").pack()

        # ── Hauptbereich ────────────────────────────────────────────────
        body = tk.Frame(r, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        # ── Linke Spalte (Karte) ────────────────────────────────────────
        card = tk.Frame(body, bg=PANEL, padx=16, pady=16,
                        highlightthickness=1,
                        highlightbackground="#CCD0D9")
        card.pack(side="left", fill="y", padx=(0, 18))

        # ── LCD-Display ────────────────────────────────────────────────
        disp = tk.Frame(card, bg=DISPLAY, padx=14, pady=14)
        disp.pack(fill="x", pady=(0, 14))

        row = tk.Frame(disp, bg=DISPLAY)
        row.pack(fill="x")
        self._dot = tk.Label(row, text="●", font=("Helvetica Neue", 13),
                              bg=DISPLAY, fg=C_IDLE)
        self._dot.pack(side="left")
        self._state_lbl = tk.Label(row, text="IDLE",
                                    font=("Menlo", 12, "bold"),
                                    bg=DISPLAY, fg=C_IDLE, anchor="w")
        self._state_lbl.pack(side="left", padx=(7, 0))

        tk.Frame(disp, bg=DISP_DIM, height=1).pack(fill="x", pady=8)

        tk.Label(disp, text="GUTHABEN", font=("Menlo", 8),
                 bg=DISPLAY, fg=DISP_DIM).pack(anchor="w")
        self._bal_lbl = tk.Label(disp, text="0,00 €",
                                  font=("Menlo", 16, "bold"),
                                  bg=DISPLAY, fg="#F8F3F5")
        self._bal_lbl.pack(anchor="w", pady=(1, 8))

        tk.Label(disp, text="PREIS", font=("Menlo", 8),
                 bg=DISPLAY, fg=DISP_DIM).pack(anchor="w")
        self._price_lbl = tk.Label(disp, text="—",
                                    font=("Menlo", 13),
                                    bg=DISPLAY, fg=DISP_DIM)
        self._price_lbl.pack(anchor="w", pady=(1, 0))

        tk.Frame(disp, bg=DISP_DIM, height=1).pack(fill="x", pady=8)

        tk.Label(disp, text="MOTORPOSITION", font=("Menlo", 8),
                 bg=DISPLAY, fg=DISP_DIM).pack(anchor="w")
        self._motor_lbl = tk.Label(disp, text="X: 0   Y: 0",
                                    font=("Menlo", 11),
                                    bg=DISPLAY, fg=DISP_DIM)
        self._motor_lbl.pack(anchor="w", pady=(1, 0))

        # ── Aktions-Buttons ─────────────────────────────────────────────
        self._btn_cancel = _FlatBtn(
            card, text="✕   Zahlung abbrechen",
            bg=BTN_CAN, fg=FG_CAN, active_bg="#C598AF",
            command=self._cancel,
            font=("Helvetica Neue", 11), padx=14, pady=9, anchor="w")
        self._btn_cancel.pack(fill="x", pady=(0, 7))

        self._btn_hatch = _FlatBtn(
            card, text="Klappe schließen",
            bg=BTN_HTCH, fg=FG_HTCH, active_bg="#7482D2",
            command=self._close_hatch,
            font=("Helvetica Neue", 11), padx=14, pady=9, anchor="w")
        self._btn_hatch.pack(fill="x")

        # ── Schrittmodus-Bereich ─────────────────────────────────────────
        tk.Frame(card, bg="#CCD3EE", height=1).pack(fill="x", pady=(14, 10))

        self._btn_step_toggle = _FlatBtn(
            card, text="⏸  Schrittmodus",
            bg=BTN_COIN, fg=FG_COIN, active_bg="#505BC5",
            command=self._toggle_step_mode,
            font=("Helvetica Neue", 10), padx=14, pady=7, anchor="w")
        self._btn_step_toggle.pack(fill="x", pady=(0, 5))

        self._btn_step = _FlatBtn(
            card, text="⏭  Nächster Schritt",
            bg=BTN_HTCH, fg=FG_HTCH, active_bg="#7482D2",
            command=self._next_step,
            font=("Helvetica Neue", 10), padx=14, pady=7, anchor="w")
        self._btn_step.pack(fill="x")
        self._btn_step.set_state(False)  # starts disabled

        # ── Rechte Spalte ───────────────────────────────────────────────
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        # Produkte
        self._section(right, "PRODUKTE")
        self._prod_btns: dict[int, _FlatBtn] = {}
        for pid, (name, cents) in self._PRODUCTS.items():
            b = _FlatBtn(right,
                         text=f"  {name:<20}{cents / 100:.2f} €",
                         bg=BTN_PROD, fg=FG_PROD, active_bg="#9FABE0",
                         command=lambda p=pid: self._select(p),
                         font=("Helvetica Neue", 12), padx=14, pady=10, anchor="w")
            b.pack(fill="x", pady=3)
            self._prod_btns[pid] = b

        # Münzen
        self._section(right, "MÜNZEINWURF")
        coin_row = tk.Frame(right, bg=BG)
        coin_row.pack(fill="x", pady=(0, 2))
        self._coin_btns: list[_FlatBtn] = []
        for cents in self._COINS:
            lbl = f"{cents // 100} €" if cents >= 100 else f"{cents} ¢"
            b = _FlatBtn(coin_row, text=lbl,
                         bg=BTN_COIN, fg=FG_COIN, active_bg="#7BAEBB",
                         command=lambda c=cents: self._coin(c),
                         font=("Helvetica Neue", 11, "bold"), padx=11, pady=8)
            b.pack(side="left", padx=(0, 6))
            self._coin_btns.append(b)

        # Log
        self._section(right, "EREIGNISLOG")
        log_wrap = tk.Frame(right, bg=LOG_BG,
                             highlightthickness=1,
                             highlightbackground="#CCD0D9")
        log_wrap.pack(fill="both", expand=True)

        self._log = tk.Text(log_wrap, bg=LOG_BG, fg=TEXT,
                             font=("Menlo", 10), state="disabled",
                             relief="flat", padx=10, pady=8,
                             wrap="word", height=13, cursor="arrow")
        sb = tk.Scrollbar(log_wrap, command=self._log.yview,
                           bg=PANEL, troughcolor=LOG_BG, width=10)
        self._log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log.pack(fill="both", expand=True)

        self._log.tag_config("sys",    foreground=LC_SYS)
        self._log.tag_config("sensor", foreground=LC_SENSOR)
        self._log.tag_config("aktor",  foreground=LC_AKTOR)
        self._log.tag_config("nutzer", foreground=LC_NUTZER)
        self._log.tag_config("fehler", foreground=LC_FEHLER)
        self._log.tag_config("motor",  foreground=LC_MOTOR)

    @staticmethod
    def _section(parent, title: str):
        f = tk.Frame(parent, bg=BG)
        f.pack(fill="x", pady=(14, 5))
        tk.Label(f, text=title,
                 font=("Helvetica Neue", 9, "bold"),
                 bg=BG, fg="#505BC5").pack(side="left")
        tk.Frame(f, bg="#CCD3EE", height=1).pack(
            side="left", fill="x", expand=True, padx=(8, 0), pady=1)

    # ------------------------------------------------------------------
    # Maschine starten
    # ------------------------------------------------------------------

    def _start_machine(self):
        sys.stdout = _LogRedirector(self._enqueue_log)
        self._vm = _StepVendingMachine()

    # ------------------------------------------------------------------
    # Polling (100 ms)
    # ------------------------------------------------------------------

    def _poll(self):
        if self._vm:
            self._update_display()
        self._root.after(100, self._poll)

    def _update_display(self):
        sc = self._vm.sc
        S  = Statechart.State
        label = self._vm.state_label()

        # Zustandsfarbe + Blinklogik
        if "HATCH_OPEN" in label:
            self._blink_on = not self._blink_on
            color = C_HATCH if self._blink_on else DISP_DIM
        elif "AWAIT_MONEY" in label or "CHECK" in label:
            color, self._blink_on = C_PAY, True
        elif "DISPENSER" in label:
            color, self._blink_on = C_DISP, True
        else:
            color, self._blink_on = C_IDLE, True

        short = label.split("  ")[0].replace("DISPENSER:", "")
        self._dot.config(fg=color)
        self._state_lbl.config(text=short, fg=color)

        # Guthaben / Preis
        self._bal_lbl.config(text=f"{sc.balance / 100:.2f} €")
        if sc.price > 0:
            self._price_lbl.config(text=f"{sc.price / 100:.2f} €", fg=DISP_VAL)
        else:
            self._price_lbl.config(text="—", fg=DISP_DIM)

        # Motorposition
        has_pos = sc.current_x or sc.current_y
        self._motor_lbl.config(
            text=f"X: {sc.current_x}   Y: {sc.current_y}",
            fg=DISP_VAL if has_pos else DISP_DIM)

        # Button-Zustände
        in_idle    = sc.is_state_active(S.main_region_idle)
        in_payment = sc.is_state_active(S.main_region_payment_r1await_money)
        in_hatch   = sc.is_state_active(
            S.main_region_dispenser_r1hatch_hatch_motor_open)

        for b in self._prod_btns.values():
            b.set_state(in_idle)
        for b in self._coin_btns:
            b.set_state(in_payment)
        self._btn_cancel.set_state(in_payment)
        self._btn_hatch.set_state(in_hatch)

        # Schrittmodus: "Nächster Schritt" nur aktiv wenn Motor auf Klick wartet
        self._btn_step.set_state(self._vm.waiting_for_step)

    # ------------------------------------------------------------------
    # Log
    # ------------------------------------------------------------------

    def _enqueue_log(self, text: str):
        self._root.after(0, self._append_log, text)

    def _append_log(self, text: str):
        tag = "sys"
        if   "[Sensor]" in text: tag = "sensor"
        elif "[Aktor]"  in text: tag = "aktor"
        elif "[Nutzer]" in text: tag = "nutzer"
        elif "[Fehler]" in text: tag = "fehler"
        elif "[Motor]"  in text: tag = "motor"

        self._log.config(state="normal")
        self._log.insert("end", text + "\n", tag)
        self._log.see("end")
        self._log.config(state="disabled")

    # ------------------------------------------------------------------
    # Button-Aktionen
    # ------------------------------------------------------------------

    def _select(self, pid: int):
        self._vm.select_product(pid)

    def _coin(self, cents: int):
        threading.Thread(target=self._vm.insert_coin,
                         args=[cents], daemon=True).start()

    def _cancel(self):
        self._vm.cancel_payment()

    def _close_hatch(self):
        threading.Thread(target=self._vm.close_hatch, daemon=True).start()

    def _toggle_step_mode(self):
        self._vm.step_mode = not self._vm.step_mode
        if self._vm.step_mode:
            self._btn_step_toggle.set_colors("#505BC5", "#F8F3F5", "#7482D2")
            print("[System]  Schrittmodus aktiviert – Motor wartet auf 'Nächster Schritt'.")
        else:
            self._btn_step_toggle.set_colors(BTN_COIN, FG_COIN, "#505BC5")
            self._vm.advance_step()   # Motor-Thread aus dem Warten befreien
            print("[System]  Schrittmodus deaktiviert.")

    def _next_step(self):
        self._vm.advance_step()

    # ------------------------------------------------------------------
    # Starten
    # ------------------------------------------------------------------

    def run(self):
        self._root.mainloop()
        sys.stdout = sys.__stdout__


if __name__ == "__main__":
    VendingMachineGUI().run()
