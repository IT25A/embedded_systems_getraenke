#!/usr/bin/env python3
"""
Integrationsschicht – Getränkeautomat
======================================
Handgeschriebener Code. Liegt ausschließlich außerhalb von src-gen/;
generierte Dateien werden weder importiert noch von Hand verändert.
Trennung: Alles in src-gen/ ist maschinenerzeugter Code (itemis CREATE).

Abbildung Modellsemantik → Laufzeit
-------------------------------------

Modellzeit / Timer
  Das Ausführungsmodell ist @EventDriven – es gibt keinen festen Zeittakt.
  Zeitgesteuerte Übergänge entstehen aus 'after'-Deklarationen:
    event_id=0  Zustand AWAIT_MONEY,    60 s → Zahlungsabbruch (Payment.cancel)
    event_id=1  Zustand HATCH_OPEN,     60 s → Alarm (Dispenser.bottle_timeout)
  TimerService hüllt threading.Timer ein und ruft nach Ablauf sc.time_elapsed()
  auf, das den Timer-Event in die Ereigniswarteschlange einreiht.

Ereignisreihenfolge
  Eingehende Ereignisse landen in sc.in_event_queue (Python queue.Queue, FIFO).
  run_cycle() verarbeitet stets alle wartenden Ereignisse zusammen mit dem
  resultierenden Mikro-Schritt in einem atomaren 'run-to-completion'-Lauf.
  Ereignisflags werden nach jedem Mikro-Schritt zurückgesetzt, damit jedes
  Ereignis genau einmal wirkt.
  Guard-only-Übergänge (z. B. balance==price im Zustand AWAIT_MONEY) werden
  NICHT im selben run_cycle() ausgelöst wie das auslösende Ereignis – sie
  benötigen einen weiteren run_cycle()-Aufruf. Der Integrationscode übernimmt
  diese Nachpflege explizit (siehe insert_coin).

Nebenläufigkeit (orthogonale Regionen)
  Im generierten Code werden zwei state_vector-Slots genutzt:
    state_vector[0]  Hauptregion (Hierarchie Idle→CheckProduct→Payment→Dispenser)
    state_vector[1]  Orthogonale Region (Motor-Y-Achse oder Beacon-Licht)
  Innerhalb eines einzigen Mikro-Schritts werden beide Slots nacheinander
  ausgewertet, sodass Motor-X und Motor-Y (bzw. Klappen-Motor und Beacon-Licht)
  scheinbar parallel reagieren. Python-Threads (Motor-Thread, Timer-Thread)
  liegen außerhalb des Zustandsautomaten; die State-Machine selbst ist
  single-threaded (__is_executing-Guard).

Motorschritte und Guard-only-Übergänge
  STEP_X/STEP_Y nutzen Guard-only-Übergänge ohne Ereignis-Auslöser.
  Da @EventDriven keine automatischen Zyklen erzeugt, ruft _run_motors() im
  Integrationscode sc.run_cycle() periodisch auf, bis Zielposition erreicht:
  current_x==target_x ∧ current_y==target_y.
  Jeder run_cycle()-Aufruf rückt beide Achsen parallel um einen Schritt vor
  (Motor-X: state_vector[0], Motor-Y: state_vector[1], selber Mikro-Schritt).

Verifikations- vs. Ausführungsmodell
  Das UPPAAL-Modell (getraenke_automat.xml) enthält acht parallele Timed
  Automata und wurde formal verifiziert:
    • A[] not deadlock         (Deadlock-Freiheit)
    • A[] balance >= 0         (Kontostand nie negativ)
    • person.waiting_for_drink --> person.taking_time  (Liveness)
    • A[] (hatch.hatch_closed imply !hand_in_hatch)    (Sicherheit)
  Das YAKINDU-Modell (Getraenkeautomat.ysc) bildet dieselbe Semantik als
  hierarchischen Zustandsautomaten ab. Strukturelle Entsprechung:
    UPPAAL parallel automata   →  YAKINDU orthogonale Regionen
    UPPAAL urgent channels     →  YAKINDU synchrone In-/Out-Events
    UPPAAL Uhren               →  YAKINDU 'after'-Timer
    UPPAAL Guards/Invarianten  →  YAKINDU Guard-Bedingungen
  Die Verifikation am UPPAAL-Modell gilt für das abstrakte Modell, nicht
  automatisch für den generierten Python-Code. Die Korrektheit des
  Ausführungsmodells wird durch 1:1-strukturelle Übereinstimmung der
  YAKINDU-Regionen mit den UPPAAL-Automaten begründet: Jeder UPPAAL-Automat
  entspricht einer YAKINDU-Region oder einem hierarchischen Teilzustand;
  der itemis-CREATE-Generator erzeugt den Code deterministisch aus dem Modell.
"""

import sys
import time
import threading
from pathlib import Path

# Importpfad auf src-gen/ erweitern, damit generierte Module geladen werden.
sys.path.insert(0, str(Path(__file__).parent / "src-gen"))

from statechart import Statechart   # generierter Code – nicht von Hand ändern
from yakindu.rx import Observer     # generierte Hilfsklasse


# ---------------------------------------------------------------------------
# TimerService – Laufzeit-Integration für 'after'-Timer
# ---------------------------------------------------------------------------

class TimerService:
    """
    Implementiert den vom generierten Code benötigten Timer-Dienst.

    Schnittstelle (erwartet von statechart.py):
        set_timer(sc, event_id, time_ms, is_periodic)
        unset_timer(sc, event_id)

    Jeder Timer ist ein einmaliger threading.Timer; nach Ablauf wird
    sc.time_elapsed(event_id) aufgerufen, das den Event in die
    Warteschlange stellt und run_cycle() auslöst.
    """

    def __init__(self):
        self._timers: dict = {}

    def set_timer(self, sc, event_id: int, time_ms: int, is_periodic: bool):
        """Startet Timer; vorhandener Timer für event_id wird gestoppt."""
        self.unset_timer(sc, event_id)
        t = threading.Timer(time_ms / 1000.0, sc.time_elapsed, args=[event_id])
        t.daemon = True
        self._timers[event_id] = t
        t.start()

    def unset_timer(self, sc, event_id: int):
        """Stoppt und entfernt den Timer für event_id."""
        t = self._timers.pop(event_id, None)
        if t:
            t.cancel()


# ---------------------------------------------------------------------------
# Observer-Hilfsklasse für ausgehende Ereignisse des Zustandsautomaten
# ---------------------------------------------------------------------------

class _Callback(Observer):
    """Bindet eine Python-Funktion an das Observable-Interface."""
    def __init__(self, fn):
        self._fn = fn
    def next(self, value=None):
        self._fn(value)


# ---------------------------------------------------------------------------
# VendingMachine – Sensor-/Aktor-Simulation
# ---------------------------------------------------------------------------

class VendingMachine:
    """
    Verbindet den generierten Steuerungscode (src-gen/statechart.py)
    mit einer Simulationsumgebung.

    Sensor-Simulation  : Produktsensor (Lagerstand prüfen), Münzsensor,
                         Klappenpositions-Sensor.
    Aktor-Simulation   : X-/Y-Schrittmotor, Klappen-Motor, Beacon-Licht,
                         Münzrückgabe.

    Produktbelegung (Slot-Koordinaten im Lagerregal):
        ID 1 → (target_x=1, target_y=1, Cola,   100 Ct)
        ID 2 → (target_x=1, target_y=2, Wasser,  80 Ct)
        ID 3 → (target_x=2, target_y=1, Fanta,  100 Ct)
    """

    _PRODUCTS = {
        1: (1, 1, "Cola",    100),
        2: (1, 2, "Wasser",   80),
        3: (2, 1, "Fanta",   100),
    }

    def __init__(self, bottles_per_slot: int = 3):
        self._stock = {pid: bottles_per_slot for pid in self._PRODUCTS}
        self._selected: int | None = None

        self.sc = Statechart()
        self.sc.timer_service = TimerService()

        # Ausgehende Ereignisse des Zustandsautomaten abonnieren
        self.sc.payment.complete_observable.subscribe(
            _Callback(self._on_payment_complete))
        self.sc.payment.return_observable.subscribe(
            _Callback(self._on_payment_return))

        self.sc.enter()
        print("[System]  Getränkeautomat gestartet.")

    # ------------------------------------------------------------------
    # Öffentliche Schnittstelle (Nutzereingaben / Sensor-Ereignisse)
    # ------------------------------------------------------------------

    def select_product(self, product_id: int) -> None:
        """Produktwahl durch Nutzer (entspricht select_drink! im UPPAAL-Modell)."""
        prod = self._PRODUCTS.get(product_id)
        if not prod:
            print(f"[Fehler]  Produkt-ID {product_id} unbekannt.")
            return
        self._selected = product_id
        print(f"[Nutzer]  Produktwahl: {prod[2]} (Preis: {prod[3]} Ct)")
        self.sc.product.raise_chosen(product_id)

        # Produktsensor prüft Lagerstand und meldet Ergebnis an Zustandsautomat
        if self._stock.get(product_id, 0) > 0:
            print(f"[Sensor]  Lagerstand ok ({self._stock[product_id]} Flaschen)")
            self.sc.product.raise_available(prod[3])   # Preis als Wert mitgeben
        else:
            print("[Sensor]  Produkt nicht vorrätig.")
            self.sc.product.raise_unavailable()

    def insert_coin(self, cents: int) -> None:
        """
        Münzeinwurf (entspricht insert_coin! im UPPAAL-Modell).

        Guard-only-Übergänge (balance==price, balance>price) werden in
        EventDriven-Semantik nicht im selben run_cycle ausgelöst wie das
        Münzereignis. Zwei Nachfolgezyklen genügen für alle Fälle:
          - balance < price : beide Zyklen sind No-ops
          - balance == price: erster Zyklus löst Payment.complete aus
          - balance > price : erster Zyklus gibt Rückgeld + stellt balance=price;
                              zweiter Zyklus löst Payment.complete aus
        """
        self.sc.payment.raise_coin_detected(cents)
        print(f"[Sensor]  Münze: {cents} Ct  |  Guthaben: {self.sc.balance} Ct"
              f"  Preis: {self.sc.price} Ct")
        self.sc.run_cycle()   # Guthaben-Guard auswerten
        self.sc.run_cycle()   # ggf. Überzahlungs-Kaskade abschließen

    def cancel_payment(self) -> None:
        """Nutzer bricht Zahlung manuell ab."""
        print("[Nutzer]  Zahlung abgebrochen.")
        self.sc.payment.raise_cancel()

    def close_hatch(self) -> None:
        """
        Nutzer schließt Klappe nach Entnahme.

        raise_close_hatch() bringt HATCH_MOTOR_OPEN → HATCH_MOTOR_CLOSED
        (status wird auf 2 gesetzt). Ein weiterer run_cycle() wertet den
        Guard-only-Übergang HATCH_MOTOR_CLOSED(status==2) → exit dispenser
        → IDLE aus.
        """
        print("[Sensor]  Klappe-Zu-Signal.")
        self.sc.dispenser.raise_close_hatch()
        time.sleep(0.05)
        self.sc.run_cycle()   # HATCH_CLOSED(status=2) → exit Dispenser → IDLE
        print(f"[System]  {self.state_label()}")

    def state_label(self) -> str:
        """Gibt den aktiven Haupt- und Parallelzustand als lesbaren String zurück."""
        S = Statechart.State
        sc = self.sc
        checks = [
            (S.main_region_idle,
             "IDLE"),
            (S.main_region_check_product,
             "CHECK_PRODUCT"),
            (S.main_region_payment_r1await_money,
             f"AWAIT_MONEY  Guthaben={sc.balance}Ct  Preis={sc.price}Ct"),
            (S.main_region_dispenser_r1await_target_position,
             "DISPENSER:AWAIT_TARGET_POSITION"),
            (S.main_region_dispenser_r1move_motors_motor_xstep_x,
             f"DISPENSER:MOVE_MOTORS  X:{sc.current_x}/{sc.target_x}"
             f"  Y:{sc.current_y}/{sc.target_y}"),
            (S.main_region_dispenser_r1move_bottle,
             "DISPENSER:MOVE_BOTTLE"),
            (S.main_region_dispenser_r1motors_moved,
             "DISPENSER:MOTORS_MOVED"),
            (S.main_region_dispenser_r1hatch_hatch_motor_open,
             "DISPENSER:HATCH_OPEN"),
            (S.main_region_dispenser_r1hatch_hatch_motor_closed,
             "DISPENSER:HATCH_CLOSED"),
        ]
        for state, label in checks:
            if sc.is_state_active(state):
                return label
        return "UNBEKANNT"

    # ------------------------------------------------------------------
    # Callbacks für ausgehende Ereignisse des Zustandsautomaten
    # ------------------------------------------------------------------

    def _on_payment_complete(self, _=None) -> None:
        """
        Ausgehendes Ereignis Payment.complete → Dispensersequenz starten.
        Wird synchron innerhalb run_cycle() aufgerufen; der Dispenserablauf
        startet in einem eigenen Thread, damit run_cycle() normal beendet.
        """
        prod = self._PRODUCTS[self._selected]
        print(f"[Aktor]   Zahlung vollständig."
              f" Ziel-Slot ({prod[0]},{prod[1]}) – Ausgabe startet.")
        # Zielkoordinaten des gewählten Produktslots im Zustandsautomaten setzen
        self.sc.target_x = prod[0]
        self.sc.target_y = prod[1]
        threading.Thread(target=self._dispenser_sequence, daemon=True).start()

    def _on_payment_return(self, value) -> None:
        """Ausgehendes Ereignis Payment.return → Münzrückgabe-Aktor ansteuern."""
        print(f"[Aktor]   Münzrückgabe: {value} Ct")

    # ------------------------------------------------------------------
    # Dispenser-Ablaufsteuerung (Sensor-/Aktor-Simulation)
    # ------------------------------------------------------------------

    def _dispenser_sequence(self) -> None:
        """
        Simuliert den vollständigen physischen Dispenserablauf.

        Ablauf:
          1. Motor fährt zum Produktslot         (AWAIT_TARGET → MOVE_MOTORS)
          2. Flasche wird auf Tablett gelegt      (MOVE_BOTTLE)
          3. Motor kehrt zu Home-Position zurück  (MOVE_MOTORS rückwärts)
          4. Klappe öffnet sich                  (HATCH_MOTOR_OPEN)

        Guard-only-Übergänge (STEP_X/STEP_Y) werden durch explizites
        Aufrufen von sc.run_cycle() in _run_motors() angetrieben.
        """
        time.sleep(0.05)   # kurze Pause, damit run_cycle() aus raise_coin_detected beendet ist
        prod = self._PRODUCTS[self._selected]

        # Phase 1: Motoren zum Produktslot fahren
        print(f"[Aktor]   Motoren fahren zu Slot ({prod[0]},{prod[1]})...")
        self.sc.dispenser.raise_got_position()   # AWAIT_TARGET → MOVE_MOTORS
        self._run_motors()                        # → MOTORS_MOVED (status=0)

        # Zusatzzyklus: MOTORS_MOVED(status=0) → MOVE_BOTTLE
        self.sc.run_cycle()

        # Phase 2: Flasche physisch auf Tablett nehmen
        time.sleep(0.3)
        print("[Sensor]  Flasche liegt auf Tablett.")
        self.sc.dispenser.raise_bottle_on_tray()
        # MOVE_BOTTLE → MOVE_MOTORS (status=1, target=0,0)

        # Phase 3: Motoren zur Home-Position zurückfahren
        print("[Aktor]   Motoren kehren zu Home-Position (0,0) zurück...")
        self._run_motors()                        # → MOTORS_MOVED (status=1)

        # Übergänge zur Klappe ansteuern (Guard-only-Kaskade)
        self.sc.run_cycle()   # MOTORS_MOVED(status=1)  → HATCH/CLOSED
        self.sc.run_cycle()   # HATCH_CLOSED(status=1)  → HATCH_OPEN + 60-s-Timer

        # Phase 4: Klappe ist offen
        self._stock[self._selected] -= 1
        prod_name = prod[2]
        print(f"[Aktor]   Klappe geöffnet – {prod_name} bereit zur Entnahme.")
        print(f"          Lager {prod_name}: {self._stock[self._selected]} Flasche(n) verbleibend.")
        print("          Befehl 'h' eingeben, um die Klappe nach Entnahme zu schließen.")

        # Beacon-Licht überwachen: State Machine aktiviert nach 60 s den Alarm-Zustand
        S = Statechart.State
        while self.sc.is_state_active(S.main_region_dispenser_r1hatch_hatch_motor_open):
            time.sleep(1)
            if self.sc.is_state_active(S.main_region_dispenser_r1hatch_beacon_light_on):
                print("[Aktor]   ⚠ Beacon-Licht AN – Flasche nicht rechtzeitig entnommen (60 s Timeout).")

    def _run_motors(self) -> None:
        """
        Treibt die Motor-Stepping-Zustandsübergänge in einem Busy-Loop an.

        STEP_X/STEP_Y sind Guard-only-Übergänge: sc.run_cycle() rückt beide
        Achsen parallel um einen Schritt vor (eine Iteration = ein Schritt
        pro Achse). Die Schleife endet, sobald STEP_X nicht mehr aktiv ist
        (d. h. MOTORS_MOVED oder Folgestatus erreicht).
        """
        S = Statechart.State
        sc = self.sc
        while sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
            time.sleep(0.1)   # simuliert physische Motorschrittgeschwindigkeit
            sc.run_cycle()
            if sc.is_state_active(S.main_region_dispenser_r1move_motors_motor_xstep_x):
                print(f"  [Motor]  X:{sc.current_x}/{sc.target_x}"
                      f"  Y:{sc.current_y}/{sc.target_y}")


# ---------------------------------------------------------------------------
# Interaktive CLI-Demonstration
# ---------------------------------------------------------------------------

_HELP = """
  s <id>     Produkt wählen  (1=Cola/100Ct  2=Wasser/80Ct  3=Fanta/100Ct)
  c <cents>  Münze einwerfen
  x          Zahlung abbrechen
  h          Klappe schließen (nach Getränkeentnahme)
  p          Aktuellen Zustand anzeigen
  q          Programm beenden
"""


def demo() -> None:
    """
    Automatisiertes Demo-Szenario: vollständiger Kaufablauf Cola.
    Demonstriert alle Zustände des Zustandsautomaten ohne manuelle Eingabe.
    """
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
    time.sleep(2.5)   # Dispensersequenz abwarten
    print(f"[Status]  {vm.state_label()}")

    print("\n--- Schritt 4: Getränk entnehmen und Klappe schließen ---")
    vm.close_hatch()

    print("\n" + "=" * 60)
    print("Demo abgeschlossen.")
    print("=" * 60)


def main() -> None:
    """Interaktive CLI-Simulation."""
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
