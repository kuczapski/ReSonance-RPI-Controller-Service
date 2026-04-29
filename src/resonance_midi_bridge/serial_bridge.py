from __future__ import annotations

import asyncio
import logging

import serial_asyncio  # type: ignore[import-untyped]


LOGGER = logging.getLogger(__name__)


class SerialBridge:
    def __init__(self, port: str, baudrate: int) -> None:
        self._port = port
        self._baudrate = baudrate
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._write_lock = asyncio.Lock()

    async def start(self) -> None:
        if self._reader is not None or self._writer is not None:
            return

        self._reader, self._writer = await serial_asyncio.open_serial_connection(
            url=self._port,
            baudrate=self._baudrate,
        )
        self._read_task = asyncio.create_task(self._read_loop(), name="serial-read-loop")
        LOGGER.info("Serial port opened on %s at %s baud", self._port, self._baudrate)

    async def stop(self) -> None:
        read_task = self._read_task
        self._read_task = None

        if read_task is not None:
            read_task.cancel()
            await asyncio.gather(read_task, return_exceptions=True)

        if self._writer is not None:
            self._writer.close()
            await self._writer.wait_closed()

        self._reader = None
        self._writer = None

    async def send_midi_bytes(self, data: list[int]) -> None:
        payload = "".join(f"{byte:02X}" for byte in data)
        await self.write_line(f"M {payload}")

    async def write_line(self, value: str) -> None:
        if self._writer is None:
            raise RuntimeError("Serial port is not connected")

        async with self._write_lock:
            self._writer.write(f"{value}\n".encode("ascii", errors="strict"))
            await self._writer.drain()

    async def read_line(self) -> str:
        return await self._queue.get()

    async def _read_loop(self) -> None:
        assert self._reader is not None

        try:
            while True:
                raw_line = await self._reader.readline()
                if not raw_line:
                    raise ConnectionError(f"Serial port {self._port} closed")

                line = raw_line.decode("utf-8", errors="ignore").strip()
                if line:
                    await self._queue.put(line)
        except Exception:
            LOGGER.exception("Serial read loop stopped unexpectedly")
            raise