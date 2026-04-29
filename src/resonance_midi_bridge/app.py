from __future__ import annotations

import argparse
import asyncio
import logging
import signal
from pathlib import Path

from resonance_midi_bridge.config import AppConfig
from resonance_midi_bridge.midi import MidiInputFanout
from resonance_midi_bridge.serial_bridge import SerialBridge
from resonance_midi_bridge.synth_supervisor import SynthSupervisor


LOGGER = logging.getLogger(__name__)


class Application:
    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._serial_bridge = SerialBridge(config.serial_port, config.serial_baudrate)
        self._synth_supervisor = SynthSupervisor(config.synth_dir, config.shutdown_timeout)
        self._shutdown_event = asyncio.Event()
        self._midi_fanout: MidiInputFanout | None = None

    async def run(self) -> None:
        self._install_signal_handlers()
        await self._serial_bridge.start()
        await self._synth_supervisor.start()

        loop = asyncio.get_running_loop()
        self._midi_fanout = MidiInputFanout(
            loop=loop,
            on_message=lambda data: asyncio.create_task(self._serial_bridge.send_midi_bytes(data)),
            scan_interval=self._config.midi_scan_interval,
        )
        await self._midi_fanout.start()

        serial_events_task = asyncio.create_task(self._serial_events_loop(), name="serial-events")
        try:
            await self._shutdown_event.wait()
        finally:
            serial_events_task.cancel()
            await asyncio.gather(serial_events_task, return_exceptions=True)
            if self._midi_fanout is not None:
                await self._midi_fanout.stop()
            await self._synth_supervisor.stop()
            await self._serial_bridge.stop()

    async def _serial_events_loop(self) -> None:
        while True:
            line = await self._serial_bridge.read_line()
            LOGGER.debug("Serial RX: %s", line)

            if not line.startswith("evt-current-instrument "):
                continue

            selection = line.split(" ", 1)[1].strip()
            if selection:
                await self._synth_supervisor.select(selection)

    def _install_signal_handlers(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self._shutdown_event.set)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resonance-midi-bridge",
        description="Forward MIDI to serial and supervise synth launcher scripts.",
    )
    parser.add_argument("--serial-port", default="/dev/ttyAMA0")
    parser.add_argument("--serial-baudrate", type=int, default=115200)
    parser.add_argument("--synth-dir", type=Path, default=Path("synth"))
    parser.add_argument("--midi-scan-interval", type=float, default=5.0)
    parser.add_argument("--shutdown-timeout", type=float, default=5.0)
    parser.add_argument("--log-level", default="INFO")
    return parser


def config_from_args(args: argparse.Namespace) -> AppConfig:
    return AppConfig(
        serial_port=args.serial_port,
        serial_baudrate=args.serial_baudrate,
        synth_dir=args.synth_dir.resolve(),
        midi_scan_interval=args.midi_scan_interval,
        shutdown_timeout=args.shutdown_timeout,
    )


async def run_from_args(args: argparse.Namespace) -> None:
    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = Application(config_from_args(args))
    await app.run()