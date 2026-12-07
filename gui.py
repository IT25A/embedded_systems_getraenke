#!/usr/bin/env python3
import io
import sys
import time
import threading
from datetime import datetime
from pathlib import Path

import tkinter as tk

sys.path.insert(0, str(Path(__file__).parent / "src-gen"))
from simulation import VendingMachine, TimerService
from statechart import Statechart

BG       = "#F8F3F5"
PANEL    = "#EDEFF0"
LOG_BG   = "#F7F7F9"
DISPLAY  = "#C598AF"
DISP_DIM = "#586584"
DISP_VAL = "#CCD3EE"
ACCENT   = "#5A7060"
BTN_PROD = "#CCD3EE"
BTN_COIN = "#CCD3EE"
BTN_CAN  = "#CCD3EE"
BTN_HTCH = "#9FABE0"
FG_PROD  = "#1A1D58"
FG_COIN  = "#3D4D42"
FG_CAN   = "#7D546A"
FG_HTCH  = "#1A1D58"
TEXT     = "#1A1D58"
DIM      = "#9BA3A8"
C_IDLE   = "#513544"
C_PAY    = "#9FABE0"
C_DISP   = "#C598AF"
C_HATCH  = "#7482D2"
LC_SYS    = "#A3AABB"
LC_SENSOR = "#505BC5"
LC_AKTOR  = "#7D546A"
LC_NUTZER = "#5A7060"
LC_FEHLER = "#A8738F"
LC_MOTOR  = "#97B9A0"
LC_SCEN   = "#505BC5"
LC_PASS   = "#5A7060"
LC_FAIL   = "#A8738F"


class _LogRedirector(io.TextIOBase):
    def __init__(self, cb):
        self._cb = cb

    def write(self, text: str) -> int:
        if text and text.strip():
            self._cb(text.strip())
        return len(text)


class _FlatBtn(tk.Frame):
    _DIS_BG = "#DDDFE3"
    _DIS_FG = "#A8ACAF"

    def __init__(self, parent, text, bg, fg, active_bg,
                 active_fg="#F8F3F5", command=None,
                 font=None, padx=14, pady=10, anchor="center"):
        super().__init__(parent, bg=bg)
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
        else:
            self._recolor(self._DIS_BG, self._DIS_FG)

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


class _StepVendingMachine(VendingMachine):
    def __init__(self):
        super().__init__()
        self.step_mode        = False
        self.waiting_for_step = False
        self._step_event      = threading.Event()

    def advance_step(self):
        self._step_event.set()

    def _run_motors(self):
        S  = Statechart.State
        sc = self.sc
        while sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
            if self.step_mode:
                self.waiting_for_step = True
                self._step_event.clear()
                self._step_event.wait()
                self.waiting_for_step = False
            time.sleep(0.1)
            sc.run_cycle()
            if sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
                print(f"  [Motor]  X:{sc.current_x}/{sc.target_x}  Y:{sc.current_y}/{sc.target_y}")


class _FastTimerService(TimerService):
    _SPEEDUP = 20

    def set_timer(self, sc, event_id, time_ms, is_periodic):
        super().set_timer(sc, event_id, time_ms // self._SPEEDUP, is_periodic)


class VendingMachineGUI:
    _PRODUCTS = {
        1: ("Cola",   100),
        2: ("Wasser",  80),
        3: ("Fanta",  100),
    }
    _COINS = [10, 20, 50, 100, 200]

    def __init__(self):
        self._vm: _StepVendingMachine | None = None
        self._blink_on         = True
        self._scenario_running = False

        self._root = tk.Tk()
        self._root.title("Getränkeautomat 3000")
        self._root.configure(bg=BG)
        self._root.resizable(False, False)

        self._build_ui()
        self._start_machine()
        self._poll()

    def _build_ui(self):
        r = self._root

        hdr = tk.Frame(r, bg=ACCENT, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="HWR GETRÄNKEAUTOMAT",
                 font=("Helvetica Neue", 16, "bold"),
                 bg=ACCENT, fg="#F8F3F5").pack()

        body = tk.Frame(r, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        card = tk.Frame(body, bg=PANEL, padx=16, pady=16,
                        highlightthickness=1, highlightbackground="#CCD0D9")
        card.pack(side="left", fill="y", padx=(0, 18))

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
        self._btn_step.set_state(False)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)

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

        self._section(right, "SZENARIEN")
        grid = tk.Frame(right, bg=BG)
        grid.pack(fill="x", pady=(0, 4))
        self._scen_btns: list[_FlatBtn] = []
        scen_defs = [
            (1, "1 · Normalbetrieb"),
            (2, "2 · Produkt leer"),
            (3, "3 · Zahlung abbr."),
            (4, "4 · Zeitgrenzfall"),
        ]
        for i, (n, label) in enumerate(scen_defs):
            b = _FlatBtn(grid, text=label,
                         bg="#E8EAF4", fg="#1A1D58", active_bg="#505BC5",
                         command=lambda x=n: self._run_scenario(x),
                         font=("Helvetica Neue", 10), padx=8, pady=7)
            b.grid(row=i // 2, column=i % 2,
                   padx=(0, 4) if i % 2 == 0 else 0,
                   pady=(0, 4), sticky="ew")
            self._scen_btns.append(b)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        self._section(right, "EREIGNISLOG")
        log_wrap = tk.Frame(right, bg=LOG_BG,
                             highlightthickness=1, highlightbackground="#CCD0D9")
        log_wrap.pack(fill="both", expand=True)

        self._log = tk.Text(log_wrap, bg=LOG_BG, fg=TEXT,
                             font=("Menlo", 10), state="disabled",
                             relief="flat", padx=10, pady=8,
                             wrap="word", height=9, cursor="arrow")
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
        self._log.tag_config("scen",   foreground=LC_SCEN)
        self._log.tag_config("pass",   foreground=LC_PASS)
        self._log.tag_config("fail",   foreground=LC_FAIL)

    @staticmethod
    def _section(parent, title: str):
        f = tk.Frame(parent, bg=BG)
        f.pack(fill="x", pady=(14, 5))
        tk.Label(f, text=title,
                 font=("Helvetica Neue", 9, "bold"),
                 bg=BG, fg="#505BC5").pack(side="left")
        tk.Frame(f, bg="#CCD3EE", height=1).pack(
            side="left", fill="x", expand=True, padx=(8, 0), pady=1)

    def _start_machine(self):
        sys.stdout = _LogRedirector(self._enqueue_log)
        self._vm = _StepVendingMachine()

    def _reset_machine(self, fast_timer: bool = False):
        old_step_mode = self._vm.step_mode if self._vm else False
        vm = _StepVendingMachine()
        if fast_timer:
            vm.sc.timer_service = _FastTimerService()
        vm.step_mode = old_step_mode
        self._vm = vm

    def _poll(self):
        if self._vm:
            self._update_display()
        self._root.after(100, self._poll)

    def _update_display(self):
        sc    = self._vm.sc
        S     = Statechart.State
        label = self._vm.state_label()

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

        self._bal_lbl.config(text=f"{sc.balance / 100:.2f} €")
        if sc.price > 0:
            self._price_lbl.config(text=f"{sc.price / 100:.2f} €", fg=DISP_VAL)
        else:
            self._price_lbl.config(text="—", fg=DISP_DIM)

        has_pos = sc.current_x or sc.current_y
        self._motor_lbl.config(
            text=f"X: {sc.current_x}   Y: {sc.current_y}",
            fg=DISP_VAL if has_pos else DISP_DIM)

        self._btn_step_toggle.set_state(True)
        self._btn_step.set_state(self._vm.waiting_for_step)

        if not self._scenario_running:
            in_idle    = sc.is_state_active(S.main_region_idle)
            in_payment = sc.is_state_active(S.main_region_payment_r1await_money)
            in_hatch   = sc.is_state_active(S.main_region_dispenser_r1hatch_hatch_motor_open)
            for b in self._prod_btns.values():
                b.set_state(in_idle)
            for b in self._coin_btns:
                b.set_state(in_payment)
            self._btn_cancel.set_state(in_payment)
            self._btn_hatch.set_state(in_hatch)
            for b in self._scen_btns:
                b.set_state(True)

    def _enqueue_log(self, text: str):
        self._root.after(0, self._append_log, text)

    def _append_log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")

        if   "✅" in text:                                    tag = "pass"
        elif "❌" in text or "⚠" in text:                    tag = "fail"
        elif text.startswith(("═", "─", "SZENARIO", "  ──")): tag = "scen"
        elif "[Sensor]" in text:                              tag = "sensor"
        elif "[Aktor]"  in text:                              tag = "aktor"
        elif "[Nutzer]" in text:                              tag = "nutzer"
        elif "[Fehler]" in text:                              tag = "fehler"
        elif "[Motor]"  in text:                              tag = "motor"
        else:                                                 tag = "sys"

        line = f"{ts}  {text}\n" if text.startswith("[") or text.startswith("  ") else f"{text}\n"

        self._log.config(state="normal")
        self._log.insert("end", line, tag)
        self._log.see("end")
        self._log.config(state="disabled")

    def _set_all_btns(self, enabled: bool):
        for b in list(self._prod_btns.values()) + self._coin_btns + self._scen_btns:
            b.set_state(enabled)
        self._btn_cancel.set_state(enabled)
        self._btn_hatch.set_state(enabled)
        self._btn_step.set_state(False)

    def _wait_state(self, state, timeout: float = 10.0) -> bool:
        t = 0.0
        while t < timeout:
            if self._vm.sc.is_state_active(state):
                return True
            time.sleep(0.1)
            t += 0.1
        return False

    def _chk(self, ok: bool, msg: str) -> bool:
        print(f"  {'✅' if ok else '❌'} {msg}")
        return ok

    def _run_scenario(self, n: int):
        self._scenario_running = True
        self._set_all_btns(False)
        threading.Thread(target=self._exec_scenario, args=[n], daemon=True).start()

    def _exec_scenario(self, n: int):
        try:
            {1: self._scenario_1, 2: self._scenario_2,
             3: self._scenario_3, 4: self._scenario_4}[n]()
        finally:
            self._scenario_running = False

    def _scenario_1(self):
        S = Statechart.State
        print("═" * 56)
        print("SZENARIO 1 – Normalbetrieb")
        print("  Ausgangszustand : IDLE, Lager voll (3×)")
        print("  Eingabe         : Cola (ID 1), Einwurf 100 Ct")
        print("  Erwartet        : IDLE → AWAIT_MONEY → HATCH_OPEN → IDLE")
        print("─" * 56)
        self._reset_machine()
        time.sleep(0.1)
        passed = True
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_idle), "Ausgangszustand == IDLE")
        self._vm.select_product(1)
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_payment_r1await_money), "nach Produktwahl → AWAIT_MONEY")
        self._vm.insert_coin(100)
        ok = self._wait_state(S.main_region_dispenser_r1hatch_hatch_motor_open, 10)
        passed &= self._chk(ok, "nach Einwurf → HATCH_OPEN (innerhalb 10 s)")
        self._vm.close_hatch()
        time.sleep(0.3)
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_idle), "nach Klappe schließen → IDLE")
        passed &= self._chk(self._vm.sc.balance == 0, f"Kontostand == 0  (ist: {self._vm.sc.balance})")
        print("─" * 56)
        print(f"{'✅ SZENARIO 1 BESTANDEN' if passed else '❌ SZENARIO 1 NICHT BESTANDEN'}")
        print("═" * 56)

    def _scenario_2(self):
        S = Statechart.State
        print("═" * 56)
        print("SZENARIO 2 – Störfall: Produkt nicht vorrätig")
        print("  Ausgangszustand : IDLE, Wasser-Lager = 0")
        print("  Eingabe         : Wasser wählen (ID 2)")
        print("  Erwartet        : Automat bleibt in IDLE, keine Zahlung")
        print("─" * 56)
        self._reset_machine()
        time.sleep(0.1)
        self._vm._stock[2] = 0
        passed = True
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_idle), "Ausgangszustand == IDLE")
        self._vm.select_product(2)
        time.sleep(0.2)
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_idle), "nach Wahl von leerem Produkt → weiterhin IDLE")
        passed &= self._chk(self._vm.sc.balance == 0, f"Kontostand == 0  (ist: {self._vm.sc.balance})")
        passed &= self._chk(self._vm.sc.price == 0, f"Preis == 0  (ist: {self._vm.sc.price})")
        print("─" * 56)
        print(f"{'✅ SZENARIO 2 BESTANDEN' if passed else '❌ SZENARIO 2 NICHT BESTANDEN'}")
        print("═" * 56)

    def _scenario_3(self):
        S = Statechart.State
        print("═" * 56)
        print("SZENARIO 3 – Störfall: Zahlung abbrechen")
        print("  Ausgangszustand : IDLE")
        print("  Eingabe         : Cola wählen, 50 Ct einwerfen, abbrechen")
        print("  Erwartet        : Rückgabe 50 Ct, zurück zu IDLE")
        print("─" * 56)
        self._reset_machine()
        time.sleep(0.1)
        passed = True
        self._vm.select_product(1)
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_payment_r1await_money), "nach Produktwahl → AWAIT_MONEY")
        self._vm.insert_coin(50)
        time.sleep(0.2)
        passed &= self._chk(self._vm.sc.balance == 50, f"Guthaben == 50 Ct nach Einwurf  (ist: {self._vm.sc.balance})")
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_payment_r1await_money), "nach 50 Ct → weiterhin AWAIT_MONEY (Preis 100 Ct)")
        self._vm.cancel_payment()
        time.sleep(0.2)
        passed &= self._chk(self._vm.sc.is_state_active(S.main_region_idle), "nach Abbruch → IDLE")
        passed &= self._chk(self._vm.sc.balance == 0, f"Kontostand nach Abbruch == 0  (ist: {self._vm.sc.balance})")
        print("─" * 56)
        print(f"{'✅ SZENARIO 3 BESTANDEN' if passed else '❌ SZENARIO 3 NICHT BESTANDEN'}")
        print("═" * 56)

    def _scenario_4(self):
        S        = Statechart.State
        LIMIT    = 3.0
        passed_all = True

        print("═" * 56)
        print("SZENARIO 4 – Zeitlicher Grenzfall (Beacon-Licht-Timeout)")
        print(f"  Timer-Speedup: 20×  →  Timeout = {LIMIT:.0f} s  (original 60 s)")
        print("  Zeitauflösung: 100 ms (threading.Timer / time.sleep)")
        print("─" * 56)

        variants = [
            ("A", LIMIT - 2.0, "kein Alarm erwartet  (deutlich vor Timeout)"),
            ("B", LIMIT - 0.1, "Grenzfall  (Rennbedingung, 100 ms Auflösung)"),
            ("C", LIMIT + 1.0, "Alarm erwartet  (deutlich nach Timeout)"),
        ]

        for tag, wait_s, expected in variants:
            print(f"\n  ── Variante {tag}: warte {wait_s:.1f} s nach Klappe-Öffnen ──")
            print(f"  Erwartet: {expected}")

            self._reset_machine(fast_timer=True)
            time.sleep(0.1)
            self._vm.select_product(1)
            self._vm.insert_coin(100)

            if not self._wait_state(S.main_region_dispenser_r1hatch_hatch_motor_open, timeout=10):
                self._chk(False, f"Var {tag}: HATCH_OPEN nicht erreicht → ABBRUCH")
                passed_all = False
                continue

            time.sleep(wait_s)
            beacon_on = self._vm.sc.is_state_active(S.main_region_dispenser_r1hatch_beacon_light_on)
            self._vm.close_hatch()
            time.sleep(0.3)
            back_idle = self._vm.sc.is_state_active(S.main_region_idle)

            if tag == "A":
                ok  = self._chk(not beacon_on, f"Var A: Beacon-Licht AUS nach {wait_s:.1f} s")
                ok &= self._chk(back_idle, "Var A: Endzustand == IDLE")
            elif tag == "B":
                state_str = "AN" if beacon_on else "AUS"
                print(f"  ⚠ Var B: Beacon = {state_str}  (Rennbedingung, nicht deterministisch)")
                ok = self._chk(back_idle, "Var B: Endzustand == IDLE (obligatorisch)")
            else:
                ok  = self._chk(beacon_on, f"Var C: Beacon-Licht AN nach {wait_s:.1f} s")
                ok &= self._chk(back_idle, "Var C: Endzustand == IDLE")

            passed_all &= ok

        print("─" * 56)
        print(f"{'✅ SZENARIO 4 BESTANDEN' if passed_all else '❌ SZENARIO 4 TEILWEISE NICHT BESTANDEN'}")
        print("═" * 56)

    def _select(self, pid: int):
        self._vm.select_product(pid)

    def _coin(self, cents: int):
        threading.Thread(target=self._vm.insert_coin, args=[cents], daemon=True).start()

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
            self._vm.advance_step()
            print("[System]  Schrittmodus deaktiviert.")

    def _next_step(self):
        self._vm.advance_step()

    def run(self):
        self._root.mainloop()
        sys.stdout = sys.__stdout__


if __name__ == "__main__":
    VendingMachineGUI().run()
