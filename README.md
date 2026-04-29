# ReSonance MIDI Bridge

This project runs as a long-lived Raspberry Pi service with two responsibilities:

1. Listen to every available MIDI input port and forward each incoming MIDI message to the serial port as `M XXXXXXXX...`.
2. Listen for serial events in the form `evt-current-instrument <instrument>.<voice>` and keep the matching synth script running from `synth/<instrument>.<voice>.sh`.

## Runtime behavior

- MIDI forwarding uses all currently available MIDI input ports and rescans for new or removed ports.
- MIDI data is sent as uppercase hexadecimal bytes, for example `M 90407F`.
- The selected synth script is restarted immediately if it exits or crashes.
- Selecting the script that is already active is ignored.
- Selecting a script that does not exist is ignored.

## Project layout

- `src/resonance_midi_bridge/` contains the application code.
- `synth/` contains instrument launcher scripts named `<instrument>.<voice>.sh`.

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

On Raspberry Pi OS, `python-rtmidi` may require ALSA development headers:

```bash
sudo apt install build-essential libasound2-dev python3-dev
```

## Run

```bash
resonance-midi-bridge --serial-port /dev/ttyAMA0 --synth-dir ./synth
```

If your environment really exposes the UART as `/dev/ttyAM0`, override the path explicitly:

```bash
resonance-midi-bridge --serial-port /dev/ttyAM0
```

## Systemd example

```ini
[Unit]
Description=ReSonance MIDI bridge
After=network.target sound.target

[Service]
Type=simple
WorkingDirectory=/opt/resonance-midi-bridge
ExecStart=/opt/resonance-midi-bridge/.venv/bin/resonance-midi-bridge --serial-port /dev/ttyAMA0 --synth-dir /opt/resonance-midi-bridge/synth
Restart=always
RestartSec=1

[Install]
WantedBy=multi-user.target
```