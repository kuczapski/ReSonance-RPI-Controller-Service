from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import mido  # type: ignore[import-untyped]


LOGGER = logging.getLogger(__name__)


class MidiInputFanout:
    def __init__(
        self,
        *,
        loop: asyncio.AbstractEventLoop,
        on_message: Callable[[list[int]], Awaitable[None] | None],
        scan_interval: float,
    ) -> None:
        self._loop = loop
        self._on_message = on_message
        self._scan_interval = scan_interval
        self._ports: dict[str, Any] = {}
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None:
            return

        self._task = asyncio.create_task(self._run(), name="midi-port-scan")

    async def stop(self) -> None:
        task = self._task
        self._task = None

        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        for name, port in list(self._ports.items()):
            LOGGER.info("Closing MIDI input %s", name)
            port.close()
            self._ports.pop(name, None)

    async def _run(self) -> None:
        while True:
            self._sync_ports()
            await asyncio.sleep(self._scan_interval)

    def _sync_ports(self) -> None:
        get_input_names = getattr(mido, "get_input_names")
        open_input = getattr(mido, "open_input")
        available = set(get_input_names())

        for name in sorted(available - self._ports.keys()):
            try:
                port = open_input(name, callback=self._make_callback(name))
            except (OSError, RuntimeError, ValueError):
                LOGGER.exception("Failed to open MIDI input %s", name)
                continue

            self._ports[name] = port
            LOGGER.info("Connected MIDI input %s", name)

        for name in sorted(set(self._ports) - available):
            LOGGER.info("Removing MIDI input %s", name)
            port = self._ports.pop(name)
            port.close()

    def _make_callback(self, port_name: str) -> Callable[[Any], None]:
        def _callback(message: Any) -> None:
            data = message.bytes()
            LOGGER.debug("MIDI %s -> %s", port_name, data)
            self._loop.call_soon_threadsafe(self._dispatch_message, data)

        return _callback

    def _dispatch_message(self, data: list[int]) -> None:
        result = self._on_message(data)
        if asyncio.iscoroutine(result):
            asyncio.create_task(result)