from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
from pathlib import Path


LOGGER = logging.getLogger(__name__)

SIGKILL_VALUE = 9 if os.name == "posix" else int(signal.SIGTERM)


class SynthSupervisor:
    def __init__(self, synth_dir: Path, shutdown_timeout: float) -> None:
        self._synth_dir = synth_dir
        self._shutdown_timeout = shutdown_timeout
        self._selection: str | None = None
        self._active_selection: str | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._change_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None:
            return

        self._task = asyncio.create_task(self._run(), name="synth-supervisor")

    async def stop(self) -> None:
        self._stop_event.set()
        self._change_event.set()

        task = self._task
        self._task = None
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    async def select(self, selection: str) -> bool:
        script_path = self._script_path(selection)
        if not script_path.is_file():
            LOGGER.warning("Ignoring missing synth script %s", script_path)
            return False

        if self._selection == selection and self._process is not None:
            LOGGER.info("Synth %s is already active", selection)
            return False

        self._selection = selection
        self._change_event.set()
        LOGGER.info("Selected synth %s", selection)
        return True

    def _script_path(self, selection: str) -> Path:
        return self._synth_dir / f"{selection}.sh"

    async def _run(self) -> None:
        try:
            while not self._stop_event.is_set():
                if self._selection is None:
                    await self._wait_for_change()
                    continue

                if self._process is None:
                    await self._start_selected_process()
                    if self._process is None:
                        await self._wait_for_change()
                        continue

                process_task = asyncio.create_task(self._process.wait(), name="synth-process-wait")
                change_task = asyncio.create_task(self._change_event.wait(), name="synth-selection-change")
                stop_task = asyncio.create_task(self._stop_event.wait(), name="synth-stop")

                done, pending = await asyncio.wait(
                    {process_task, change_task, stop_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )

                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

                if stop_task in done:
                    await self._stop_process()
                    break

                if change_task in done:
                    self._change_event.clear()
                    if self._selection != self._active_selection:
                        await self._stop_process()
                    continue

                if process_task in done:
                    return_code = process_task.result()
                    LOGGER.warning(
                        "Synth script %s exited with code %s, restarting",
                        self._active_selection,
                        return_code,
                    )
                    self._process = None
                    self._active_selection = None
        finally:
            await self._stop_process()

    async def _wait_for_change(self) -> None:
        change_task = asyncio.create_task(self._change_event.wait(), name="synth-idle-change")
        stop_task = asyncio.create_task(self._stop_event.wait(), name="synth-idle-stop")

        done, pending = await asyncio.wait(
            {change_task, stop_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

        if change_task in done:
            self._change_event.clear()

    async def _start_selected_process(self) -> None:
        selection = self._selection
        if selection is None:
            return

        script_path = self._script_path(selection)
        if not script_path.is_file():
            LOGGER.warning("Selected script %s no longer exists", script_path)
            self._selection = None
            self._active_selection = None
            return

        LOGGER.info("Starting synth script %s", script_path)
        self._process = await asyncio.create_subprocess_exec(
            "/bin/bash",
            str(script_path),
            cwd=str(self._synth_dir),
            start_new_session=True,
        )
        self._active_selection = selection

    async def _stop_process(self) -> None:
        process = self._process
        self._process = None
        self._active_selection = None

        if process is None or process.returncode is not None:
            return

        LOGGER.info("Stopping synth script")
        self._signal_process_group(process, signal.SIGTERM)

        try:
            await asyncio.wait_for(process.wait(), timeout=self._shutdown_timeout)
            return
        except asyncio.TimeoutError:
            LOGGER.warning("Synth script did not exit in time, killing it")

        self._signal_process_group(process, SIGKILL_VALUE)
        await process.wait()

    def _signal_process_group(self, process: asyncio.subprocess.Process, sig: int) -> None:
        if os.name == "posix":
            with contextlib.suppress(ProcessLookupError):
                os.kill(-process.pid, sig)
            return

        with contextlib.suppress(ProcessLookupError):
            process.send_signal(sig)