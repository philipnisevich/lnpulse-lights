"""MIDI port discovery and a thin wrapper around a mido output port.

Everything the controller understands is a 3-byte MIDI message:

    [status, data1, data2]

For an LED that is a Note-On message:

    status  = 0x90 | channel   (0x90 = channel 0, 0x91 = channel 1, ...)
    data1   = note number      (which LED)
    data2   = velocity         (brightness/color; 0 = off)

mido splits that for us: mido.Message('note_on', channel=..., note=..., velocity=...)
builds the same three bytes. For anything that is not a note (e.g. the CC handshake
message 0xB0 0x7F 0x7F), we send the raw bytes directly with send_raw().
"""

import sys

import mido


def list_output_ports():
    """Return the list of available MIDI output port names."""
    return mido.get_output_names()


def find_port(match_names):
    """Return the first output port whose name contains any string in match_names.

    Matching is case-insensitive and substring-based, because the OS decorates the
    device name differently on macOS / Windows / Linux (e.g. "DJControl Inpulse 200"
    vs "Inpulse 200 MIDI 1"). Returns None if nothing matches.
    """
    ports = list_output_ports()
    lowered = [(p, p.lower()) for p in ports]
    for needle in match_names:
        n = needle.lower()
        for original, low in lowered:
            if n in low:
                return original
    return None


class DeviceNotFoundError(Exception):
    """Raised when the requested controller port cannot be located."""


class MidiController:
    """Opens a MIDI output port and provides LED send helpers.

    Use as a context manager so the port is always closed and the controller is
    reset (all LEDs off + shutdown handshake) even if the program crashes:

        with MidiController(led_map, port_name=None) as ctrl:
            ctrl.all_on()
    """

    def __init__(self, led_map, port_name=None):
        self.led_map = led_map
        self.leds = led_map.get("leds", [])
        self.handshake = led_map.get("handshake", {})
        self.port = None
        self.port_name = self._resolve_port(port_name)

    def _resolve_port(self, port_name):
        available = list_output_ports()
        if port_name:
            # Exact name first, then substring fallback.
            if port_name in available:
                return port_name
            match = find_port([port_name])
            if match:
                return match
            raise DeviceNotFoundError(
                _not_found_message(port_name, available)
            )
        # No explicit port: match against the names in led_map["device_match"].
        match = find_port(self.led_map.get("device_match", []))
        if match:
            return match
        raise DeviceNotFoundError(
            _not_found_message(
                " / ".join(self.led_map.get("device_match", ["<device>"])),
                available,
            )
        )

    # -- lifecycle ----------------------------------------------------------
    def open(self):
        self.port = mido.open_output(self.port_name)
        self._send_handshake("startup")
        return self

    def close(self):
        if self.port is None:
            return
        try:
            self.all_off()
            self._send_handshake("shutdown")
        finally:
            self.port.close()
            self.port = None

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    # -- sending ------------------------------------------------------------
    def send_raw(self, data_bytes):
        """Send a raw 3-byte MIDI message (used for the CC handshake)."""
        self.port.send(mido.Message.from_bytes(list(data_bytes)))

    def send_note(self, channel, note, velocity):
        """Send a single Note-On (velocity 0 = LED off)."""
        self.port.send(
            mido.Message("note_on", channel=channel, note=note, velocity=velocity)
        )

    def set_led(self, led, on):
        """Turn one led-map entry on or off."""
        vel = led["on_velocity"] if on else led["off_velocity"]
        self.send_note(led["channel"], led["note"], vel)

    def all_on(self):
        for led in self.leds:
            self.set_led(led, True)

    def all_off(self):
        for led in self.leds:
            self.set_led(led, False)

    def _send_handshake(self, which):
        msg = self.handshake.get(which)
        if msg:
            self.send_raw(msg)


def _not_found_message(wanted, available):
    lines = [f'MIDI output port matching "{wanted}" was not found.']
    if available:
        lines.append("Available MIDI output ports:")
        lines.extend(f"  - {p}" for p in available)
        lines.append(
            "Pass the exact name with --port, or make sure the controller is "
            "plugged in and no DJ software is holding the port."
        )
    else:
        lines.append(
            "No MIDI output ports were found at all. Plug in the controller and "
            "check that it is powered / recognized by the OS."
        )
    return "\n".join(lines)


def load_led_map(path):
    """Load and lightly validate the JSON LED map."""
    import json

    with open(path) as f:
        data = json.load(f)
    if not data.get("leds"):
        print(f"Warning: {path} contains no LEDs.", file=sys.stderr)
    return data
