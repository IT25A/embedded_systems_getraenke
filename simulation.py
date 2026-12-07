#!/usr/bin/env python3
import sys
import time
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src-gen"))

from statechart import Statechart
from yakindu.rx import Observer


class TimerService:
    def __init__(self):
        self._timers: dict = {}

    def set_timer(self, sc, event_id: int, time_ms: int, is_periodic: bool):
        self.unset_timer(sc, event_id)
        t = threading.Timer(time_ms / 1000.0, sc.time_elapsed, args=[event_id])
        t.daemon = True
        self._timers[event_id] = t
        t.start()

    def unset_timer(self, sc, event_id: int):
        t = self._timers.pop(event_id, None)
        if t:
            t.cancel()


class _Callback(Observer):
    def __init__(self, fn):
        self._fn = fn

    def next(self, value=None):
        self._fn(value)


class VendingMachine:
    _PRODUCTS = {
        1: (1, 1, "Cola",   100),
        2: (1, 2, "Wasser",  80),
        3: (2, 1, "Fanta",  100),
    }

    def __init__(self, bottles_per_slot: int = 3):
        self._stock = {pid: bottles_per_slot for pid in self._PRODUCTS}
        self._selected: int | None = None

        self.sc = Statechart()
        self.sc.timer_service = TimerService()

        self.sc.payment.complete_observable.subscribe(_Callback(self._on_payment_complete))
        self.sc.payment.return_observable.subscribe(_Callback(self._on_payment_return))

        self.sc.enter()
        print("[System]  Getränkeautomat gestartet.")

    def select_product(self, product_id: int) -> None:
        prod = self._PRODUCTS.get(product_id)
        if not prod:
            print(f"[Fehler]  Produkt-ID {product_id} unbekannt.")
            return
        self._selected = product_id
        print(f"[Nutzer]  Produktwahl: {prod[2]} (Preis: {prod[3]} Ct)")
        self.sc.product.raise_chosen(product_id)
        if self._stock.get(product_id, 0) > 0:
            print(f"[Sensor]  Lagerstand ok ({self._stock[product_id]} Flaschen)")
            self.sc.product.raise_available(prod[3])
        else:
            print("[Sensor]  Produkt nicht vorrätig.")
            self.sc.product.raise_unavailable()

    def insert_coin(self, cents: int) -> None:
        self.sc.payment.raise_coin_detected(cents)
        print(f"[Sensor]  Münze: {cents} Ct  |  Guthaben: {self.sc.balance} Ct  Preis: {self.sc.price} Ct")
        self.sc.run_cycle()
        self.sc.run_cycle()

    def cancel_payment(self) -> None:
        print("[Nutzer]  Zahlung abgebrochen.")
        self.sc.payment.raise_cancel()

    def close_hatch(self) -> None:
        print("[Sensor]  Klappe-Zu-Signal.")
        self.sc.dispenser.raise_close_hatch()
        time.sleep(0.05)
        self.sc.run_cycle()
        print(f"[System]  {self.state_label()}")

    def state_label(self) -> str:
        S = Statechart.State
        sc = self.sc
        checks = [
            (S.main_region_idle,                                   "IDLE"),
            (S.main_region_check_product,                          "CHECK_PRODUCT"),
            (S.main_region_payment_r1await_money,                  f"AWAIT_MONEY  Guthaben={sc.balance}Ct  Preis={sc.price}Ct"),
            (S.main_region_dispenser_r1await_target_position,      "DISPENSER:AWAIT_TARGET_POSITION"),
            (S.main_region_dispenser_r1move_motors_motor_xstep_x,  f"DISPENSER:MOVE_MOTORS  X:{sc.current_x}/{sc.target_x}  Y:{sc.current_y}/{sc.target_y}"),
            (S.main_region_dispenser_r1move_bottle,                "DISPENSER:MOVE_BOTTLE"),
            (S.main_region_dispenser_r1motors_moved,               "DISPENSER:MOTORS_MOVED"),
            (S.main_region_dispenser_r1hatch_hatch_motor_open,     "DISPENSER:HATCH_OPEN"),
            (S.main_region_dispenser_r1hatch_hatch_motor_closed,   "DISPENSER:HATCH_CLOSED"),
        ]
        for state, label in checks:
            if sc.is_state_active(state):
                return label
        return "UNBEKANNT"

    def _on_payment_complete(self, _=None) -> None:
        prod = self._PRODUCTS[self._selected]
        print(f"[Aktor]   Zahlung vollständig. Ziel-Slot ({prod[0]},{prod[1]}) – Ausgabe startet.")
        self.sc.target_x = prod[0]
        self.sc.target_y = prod[1]
        threading.Thread(target=self._dispenser_sequence, daemon=True).start()

    def _on_payment_return(self, value) -> None:
        print(f"[Aktor]   Münzrückgabe: {value} Ct")

    def _dispenser_sequence(self) -> None:
        time.sleep(0.05)
        prod = self._PRODUCTS[self._selected]

        print(f"[Aktor]   Motoren fahren zu Slot ({prod[0]},{prod[1]})...")
        self.sc.dispenser.raise_got_position()
        self._run_motors()
        self.sc.run_cycle()

        time.sleep(0.3)
        print("[Sensor]  Flasche liegt auf Tablett.")
        self.sc.dispenser.raise_bottle_on_tray()

        print("[Aktor]   Motoren kehren zu Home-Position (0,0) zurück...")
        self._run_motors()
        self.sc.run_cycle()
        self.sc.run_cycle()

        self._stock[self._selected] -= 1
        prod_name = prod[2]
        print(f"[Aktor]   Klappe geöffnet – {prod_name} bereit zur Entnahme.")
        print(f"          Lager {prod_name}: {self._stock[self._selected]} Flasche(n) verbleibend.")
        print("          Befehl 'h' eingeben, um die Klappe nach Entnahme zu schließen.")

        S = Statechart.State
        while self.sc.is_state_active(S.main_region_dispenser_r1hatch_hatch_motor_open):
            time.sleep(1)
            if self.sc.is_state_active(S.main_region_dispenser_r1hatch_beacon_light_on):
                print("[Aktor]   ⚠ Beacon-Licht AN – Flasche nicht rechtzeitig entnommen (60 s Timeout).")

    def _run_motors(self) -> None:
        S = Statechart.State
        sc = self.sc
        while sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
            time.sleep(0.1)
            sc.run_cycle()
            if sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
                print(f"  [Motor]  X:{sc.current_x}/{sc.target_x}  Y:{sc.current_y}/{sc.target_y}")


_HELP = """
  s <id>     Produkt wählen  (1=Cola/100Ct  2=Wasser/80Ct  3=Fanta/100Ct)
  c <cents>  Münze einwerfen
  x          Zahlung abbrechen
  h          Klappe schließen (nach Getränkeentnahme)
  p          Aktuellen Zustand anzeigen
  q          Programm beenden
"""


def demo() -> None:
    print("\n" + "=" * 60)
    print("Demo-Szenario: Kauf von Cola (100 Ct, genau passend)")
    print("=" * 60)
    vm = VendingMachine()
    time.sleep(0.1)
    print(f"\n[Status]  {vm.state_label()}")
    print("\n--- Schritt 1: Produkt wählen ---")
    vm.select_product(1)
    print(f"[Status]  {vm.state_label()}")
    print("\n--- Schritt 2: Münze einwerfen (100 Ct) ---")
    vm.insert_coin(100)
    time.sleep(0.3)
    print(f"[Status]  {vm.state_label()}")
    print("\n--- Schritt 3: Dispenserablauf läuft ... ---")
    time.sleep(2.5)
    print(f"[Status]  {vm.state_label()}")
    print("\n--- Schritt 4: Getränk entnehmen und Klappe schließen ---")
    vm.close_hatch()
    print("\n" + "=" * 60)
    print("Demo abgeschlossen.")
    print("=" * 60)


def main() -> None:
    vm = VendingMachine()
    print(_HELP)
    while True:
        try:
            cmd = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBeendet.")
            break
        if not cmd:
            continue
        parts = cmd.split()
        op = parts[0]
        if op == "q":
            break
        elif op == "p":
            print(f"[Status]  {vm.state_label()}")
        elif op == "s" and len(parts) == 2:
            vm.select_product(int(parts[1]))
        elif op == "c" and len(parts) == 2:
            vm.insert_coin(int(parts[1]))
        elif op == "x":
            vm.cancel_payment()
        elif op == "h":
            vm.close_hatch()
        else:
            print(_HELP)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Getränkeautomat-Simulation")
    parser.add_argument("--demo", action="store_true",
                        help="Automatisiertes Demo-Szenario ausführen")
    args = parser.parse_args()
    if args.demo:
        demo()
    else:
        main()
