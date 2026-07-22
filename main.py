#!/usr/bin/env python3
"""Standalone LED lighting CLI for the Hercules DJControl Inpulse 200.

Talks raw MIDI directly to the controller -- no DJ software required. Use it to
light the pads/buttons for room decor.

Commands:
    list-ports   Show available MIDI output ports (find your controller's name).
    all-on       Light every mapped LED solid and hold.
    all-off      Turn every mapped LED off.
    chase        Light LEDs one at a time in sequence, looping.
    blink        Flash all LEDs on/off together.
    pulse        Slow breathing effect (on/off; --dimmable to try velocity fade).
    discover     Sweep channels/notes so you can see which note lights which LED,
                 and interactively label them into led_map.json.

Ctrl+C during any command turns all LEDs off and resets the controller cleanly.
"""

import argparse
import json
import os
import signal
import sys
import threading
import time

import patterns
from midi_controller import (
    DeviceNotFoundError,
    MidiController,
    list_output_ports,
    load_led_map,
)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MAP = os.path.join(HERE, "led_map.json")

# Global stop event so the SIGINT handler can break running pattern loops.
STOP = threading.Event()


def _install_signal_handler():
    def handler(_signum, _frame):
        # Just flip the flag; the MidiController context manager does the blackout.
        STOP.set()

    signal.signal(signal.SIGINT, handler)


def _open_controller(args):
    led_map = load_led_map(args.map)
    return MidiController(led_map, port_name=args.port)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_list_ports(_args):
    ports = list_output_ports()
    if not ports:
        print("No MIDI output ports found. Plug in the controller and try again.")
        return 1
    print("Available MIDI output ports:")
    for p in ports:
        print(f"  - {p}")
    return 0


def _run_pattern(args, fn, *fn_args, **fn_kwargs):
    """Shared runner: open device, run a pattern until Ctrl+C, always blackout."""
    try:
        with _open_controller(args) as ctrl:
            print(f"Connected to: {ctrl.port_name}")
            print("Press Ctrl+C to stop (LEDs will turn off).")
            fn(ctrl, STOP, *fn_args, **fn_kwargs)
    except DeviceNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    print("\nStopped, LEDs off.")
    return 0


def cmd_all_on(args):
    return _run_pattern(args, patterns.solid, refresh=args.refresh)


def cmd_all_off(args):
    try:
        with _open_controller(args) as ctrl:
            ctrl.all_off()
            print(f"All LEDs off on: {ctrl.port_name}")
    except DeviceNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


def cmd_chase(args):
    return _run_pattern(args, patterns.chase, speed=args.speed)


def cmd_blink(args):
    return _run_pattern(args, patterns.blink, rate=args.rate)


def cmd_pulse(args):
    return _run_pattern(args, patterns.pulse, rate=args.rate, dimmable=args.dimmable)


def cmd_discover(args):
    """Sweep MIDI notes so the user can watch which physical LED lights up.

    For each (channel, note): Note-On, wait, Note-Off. Prints as it goes. With
    --label, pause after each note so you can name any LED that lit; the name is
    saved back into led_map.json.
    """
    try:
        with _open_controller(args) as ctrl:
            print(f"Connected to: {ctrl.port_name}")
            channels = _parse_range(args.channels, 0, 15)
            notes = _parse_range(args.notes, 0, 127)
            print(
                f"Sweeping channels {channels[0]}-{channels[-1]}, "
                f"notes {notes[0]}-{notes[-1]}. Watch the controller.\n"
                "Ctrl+C to stop.\n"
            )
            new_entries = []
            for ch in channels:
                for note in notes:
                    if STOP.is_set():
                        raise KeyboardInterrupt
                    status = 0x90 | ch
                    print(
                        f"ch={ch:2d} (status 0x{status:02X})  "
                        f"note={note:3d} (0x{note:02X})",
                        end="",
                        flush=True,
                    )
                    if args.color_sweep:
                        _color_sweep(ctrl, ch, note, args.on_velocity)
                    else:
                        ctrl.send_note(ch, note, args.on_velocity)
                        _interruptible_sleep(args.hold)
                        ctrl.send_note(ch, note, 0)

                    if args.label:
                        name = input("   -> name (blank = skip): ").strip()
                        if name:
                            new_entries.append(
                                {
                                    "name": name,
                                    "channel": ch,
                                    "status": status,
                                    "note": note,
                                    "on_velocity": args.on_velocity,
                                    "off_velocity": 0,
                                }
                            )
                    else:
                        print()
            if new_entries:
                _merge_into_map(args.map, new_entries)
                print(f"\nSaved {len(new_entries)} labeled LED(s) to {args.map}.")
    except DeviceNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nDiscovery stopped.")
    return 0


# ---------------------------------------------------------------------------
# Discovery helpers
# ---------------------------------------------------------------------------
def _interruptible_sleep(seconds):
    # Break the sleep into small chunks so Ctrl+C is responsive.
    end = time.time() + seconds
    while time.time() < end:
        if STOP.is_set():
            raise KeyboardInterrupt
        time.sleep(min(0.02, max(end - time.time(), 0)))


def _color_sweep(ctrl, ch, note, base_velocity):
    """Step through a few velocity values on one note to reveal color states."""
    print()
    for vel in (0x01, 0x05, 0x10, 0x20, 0x40, 0x7E, 0x7F):
        print(f"    velocity {vel:3d} (0x{vel:02X})", flush=True)
        ctrl.send_note(ch, note, vel)
        _interruptible_sleep(0.6)
    ctrl.send_note(ch, note, 0)


def _parse_range(spec, lo, hi):
    """Parse 'A-B' or 'A' into an inclusive list, clamped to [lo, hi]."""
    if spec is None:
        return list(range(lo, hi + 1))
    spec = spec.strip()
    if "-" in spec:
        a, b = spec.split("-", 1)
        start, end = int(a), int(b)
    else:
        start = end = int(spec)
    start = max(lo, start)
    end = min(hi, end)
    if start > end:
        start, end = end, start
    return list(range(start, end + 1))


def _merge_into_map(path, new_entries):
    with open(path) as f:
        data = json.load(f)
    leds = data.setdefault("leds", [])
    index = {(l["channel"], l["note"]): l for l in leds}
    for entry in new_entries:
        key = (entry["channel"], entry["note"])
        if key in index:
            index[key].update(entry)  # update existing LED's name/velocity
        else:
            leds.append(entry)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(
        prog="inpulse-lights",
        description="Light up a Hercules DJControl Inpulse 200 over MIDI (no DJ software).",
    )
    p.add_argument(
        "--port",
        default=None,
        help="MIDI output port name (substring OK). Default: auto-detect the Inpulse 200.",
    )
    p.add_argument(
        "--map",
        default=DEFAULT_MAP,
        help=f"Path to the LED map JSON. Default: {DEFAULT_MAP}",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("list-ports", help="List available MIDI output ports.").set_defaults(
        func=cmd_list_ports
    )

    sp = sub.add_parser("all-on", help="Turn every mapped LED on solid and hold.")
    sp.add_argument(
        "--refresh",
        type=float,
        default=0.0,
        help="Seconds between keep-alive re-sends (0 = send once, the default).",
    )
    sp.set_defaults(func=cmd_all_on)

    sub.add_parser("all-off", help="Turn every mapped LED off.").set_defaults(
        func=cmd_all_off
    )

    sp = sub.add_parser("chase", help="Light LEDs one at a time in sequence, looping.")
    sp.add_argument("--speed", type=float, default=0.12, help="Seconds per step (default 0.12).")
    sp.set_defaults(func=cmd_chase)

    sp = sub.add_parser("blink", help="Flash all LEDs on/off together.")
    sp.add_argument("--rate", type=float, default=0.4, help="On/off half-period seconds (default 0.4).")
    sp.set_defaults(func=cmd_blink)

    sp = sub.add_parser("pulse", help="Slow breathing effect.")
    sp.add_argument("--rate", type=float, default=2.0, help="Seconds per breath (default 2.0).")
    sp.add_argument(
        "--dimmable",
        action="store_true",
        help="Try velocity-based brightness fade (experimental; most pads are on/off).",
    )
    sp.set_defaults(func=cmd_pulse)

    sp = sub.add_parser(
        "discover",
        help="Sweep channels/notes to find which note lights which LED, and label them.",
    )
    sp.add_argument("--channels", default=None, help="Channel range, e.g. '6-7' (default 0-15).")
    sp.add_argument("--notes", default=None, help="Note range, e.g. '0-31' (default 0-127).")
    sp.add_argument("--hold", type=float, default=0.15, help="Seconds each note stays lit (default 0.15).")
    sp.add_argument("--on-velocity", type=int, default=0x7F, help="Velocity to light with (default 127).")
    sp.add_argument(
        "--label",
        action="store_true",
        help="Pause after each note to type a name; saves labeled LEDs to the map.",
    )
    sp.add_argument(
        "--color-sweep",
        action="store_true",
        help="Step through several velocities per note to reveal color states.",
    )
    sp.set_defaults(func=cmd_discover)

    return p


def main(argv=None):
    _install_signal_handler()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
