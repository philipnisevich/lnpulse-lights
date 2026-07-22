# Inpulse Lights

Standalone LED lighting for a **Hercules DJControl Inpulse 200**, used as room
decor. It sends raw MIDI directly to the controller — **no DJ software required**
(no DJUICED, no Mixxx). Works on macOS / Windows / Linux; the Inpulse 200 is a
class-compliant USB-MIDI device, so no special drivers are needed.

## What it does

| Command | What it does |
| --- | --- |
| `list-ports` | List MIDI output ports so you can find the controller's exact name. |
| `all-on` | Light every mapped LED solid and hold. |
| `all-off` | Turn every mapped LED off. |
| `chase` | Light LEDs one at a time in sequence, looping (`--speed`). |
| `blink` | Flash all LEDs on/off together (`--rate`). |
| `pulse` | Slow breathing effect (`--rate`; `--dimmable` to try velocity fade). |
| `discover` | Sweep channels/notes to find which note lights which LED, and label them. |

Ctrl+C during any command turns all LEDs off and resets the controller cleanly.

## Setup

Your system Python is Homebrew **3.14**, which is very new — `python-rtmidi` may
not have a prebuilt wheel yet and could compile from source. On macOS that needs
the Xcode Command Line Tools (`xcode-select --install`). If the install fails on
3.14, create the venv with an older interpreter (`python3.12 -m venv .venv`).

```bash
cd ~/inpulse-lights
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
# 1. Find the controller's port name
python main.py list-ports

# 2. Light everything up (auto-detects the Inpulse 200)
python main.py all-on

# 3. Turn everything off
python main.py all-off

# Patterns
python main.py chase --speed 0.1
python main.py blink --rate 0.3
python main.py pulse --rate 2.5
```

If auto-detect doesn't find it, pass the exact name from `list-ports`:

```bash
python main.py --port "DJControl Inpulse 200" all-on
```

## Important: pads vs. pad modes

The Inpulse 200 has only **4 physical performance pads per deck**. In the MIDI
protocol those 4 pads are addressed on different note numbers depending on the
selected **pad mode** (HotCue / Roll / FX / Sampler). The hardware generally only
lights the pad LEDs for the *currently selected* mode. So `all-on` may not light
every pad at once — that is expected, not a bug.

If some pads stay dark, use `discover` to find the notes that actually light them
in your current mode and add them to the map:

```bash
# Sweep just the pad channels (6 = Deck A pads, 7 = Deck B pads) and label hits
python main.py discover --channels 6-7 --label
```

Press Enter through notes that do nothing; when a pad lights up, type a name
(e.g. `Pad 3 Deck A`) and it's saved into `led_map.json`.

## LED map format (`led_map.json`)

Every LED is a MIDI **Note-On** message — three bytes `[status, note, velocity]`:

- `status = 0x90 | channel` — `0x90`=176 (ch 0), `0x91`=145 (ch 1), `0x92`=146
  (ch 2), `0x96`=150 (ch 6), `0x97`=151 (ch 7).
- `note` — which LED on that channel.
- `velocity` — brightness/color; `on_velocity` lights it, `off_velocity` (0) turns
  it off.

All numbers in the JSON are **decimal** so the file is valid JSON. Each entry:

```json
{ "name": "Play Deck A", "channel": 1, "status": 145, "note": 7,
  "on_velocity": 127, "off_velocity": 0 }
```

Hex reference for the notes used (from the official Mixxx mapping):

| Group | Status | Notes | On velocity |
| --- | --- | --- | --- |
| Transport Deck A | `0x91` | Vinyl `0x03`, Sync `0x05`, Cue `0x06`, Play `0x07`, Loop `0x09`, PFL `0x0C` | `0x7F` |
| Transport Deck B | `0x92` | same as Deck A | `0x7F` |
| Browser / global | `0x90` | Browser `0x04`, AutoDJ `0x03` | `0x05` / `0x7F` |
| Pads Deck A | `0x96` | HotCue `0x00–0x03`, Roll `0x10–0x13`, FX `0x20–0x23`, Sampler `0x30–0x33` | HotCue `0x7E`, others `0x7F` |
| Pads Deck B | `0x97` | same note layout as Deck A pads | as above |

To add/adjust an LED, edit `led_map.json` directly or use `discover --label`.

## Keep-alive

The Inpulse 200 latches LED state (send once, stays on), so `all-on` sends once
and idles. If your unit is ever found to drop its LEDs, add a keep-alive resend:

```bash
python main.py all-on --refresh 5   # re-send every 5 seconds
```

## Project layout

```
main.py             CLI + Ctrl+C handler + discovery mode
midi_controller.py  MIDI port discovery + open/close + send helpers
patterns.py         chase / blink / pulse / solid loop logic
led_map.json        named LEDs -> {channel, status, note, on/off velocity}
requirements.txt    mido, python-rtmidi
```

## Credits

The LED mapping was extracted from the official open-source Mixxx controller
mapping for the Hercules DJControl Inpulse 200
(`mixxxdj/mixxx`: `Hercules-DJControl-Inpulse-200-script.js` and
`Hercules_DJControl_Inpulse_200.midi.xml`). Personal use on owned hardware.
