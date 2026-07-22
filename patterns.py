"""Lighting patterns for the Inpulse 200.

Each pattern is a loop that runs until `stop` (a threading.Event) is set, so the
Ctrl+C signal handler in main.py can break out cleanly. The functions do not turn
the LEDs off on exit themselves -- the MidiController context manager does that,
which guarantees a clean blackout no matter how the loop ends.
"""

import time


def _sleep(stop, seconds):
    """Sleep that wakes up immediately when stop is set. Returns False if stopped."""
    return not stop.wait(seconds)


def solid(ctrl, stop, refresh=0.0):
    """Turn every LED on and hold.

    The Inpulse 200 latches LED state (send once, stays on), so by default we send
    once and then idle. If `refresh` > 0 we re-send periodically as a keep-alive
    safety net (only useful if a given unit is found to drop its LEDs over time).
    """
    ctrl.all_on()
    if refresh <= 0:
        # Nothing to resend; just wait until interrupted.
        stop.wait()
        return
    while _sleep(stop, refresh):
        ctrl.all_on()


def chase(ctrl, stop, speed=0.12):
    """Light LEDs one at a time in sequence, looping."""
    leds = ctrl.leds
    if not leds:
        return
    ctrl.all_off()
    prev = None
    i = 0
    while True:
        led = leds[i]
        if prev is not None:
            ctrl.set_led(prev, False)
        ctrl.set_led(led, True)
        prev = led
        if not _sleep(stop, speed):
            return
        i = (i + 1) % len(leds)


def blink(ctrl, stop, rate=0.4):
    """Flash all LEDs on/off together. `rate` is the on-time (== off-time)."""
    on = False
    while True:
        on = not on
        if on:
            ctrl.all_on()
        else:
            ctrl.all_off()
        if not _sleep(stop, rate):
            return


def pulse(ctrl, stop, rate=2.0, dimmable=False, steps=16):
    """Breathing effect.

    The Inpulse 200 pads are not confirmed to be brightness-dimmable, so by default
    `pulse` is a smooth slow blink (a "breath" per `rate` seconds). If a unit turns
    out to support velocity-based brightness, pass dimmable=True to fade the velocity
    up and down instead of hard on/off.
    """
    if not dimmable:
        # Slow, even breathing via on/off. Half the cycle on, half off.
        half = max(rate / 2.0, 0.05)
        while True:
            ctrl.all_on()
            if not _sleep(stop, half):
                return
            ctrl.all_off()
            if not _sleep(stop, half):
                return
        return

    # Velocity fade path (experimental): ramp each LED's velocity up then down.
    leds = ctrl.leds
    step_time = max(rate / (2 * steps), 0.01)
    while True:
        for direction in (range(1, steps + 1), range(steps - 1, -1, -1)):
            for s in direction:
                frac = s / steps
                for led in leds:
                    vel = int(led["on_velocity"] * frac)
                    ctrl.send_note(led["channel"], led["note"], vel)
                if not _sleep(stop, step_time):
                    return
