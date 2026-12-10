"""A single, long-lived asyncio event loop for all BLE work.

bleak binds a BleakClient (and its notification callbacks) to the event loop
it was connected on. That loop must keep running for the whole session, and
every later call on the client (writes, disconnect) must run on that same loop.
The Tk main loop owns the main thread, so the asyncio loop lives in a daemon
thread and the UI submits coroutines to it.
"""
import asyncio
import threading
from concurrent.futures import Future
from typing import Any, Callable, Coroutine, Optional

_loop: Optional[asyncio.AbstractEventLoop] = None
_thread: Optional[threading.Thread] = None
_lock = threading.Lock()


def get_loop() -> asyncio.AbstractEventLoop:
    """Return the shared BLE loop, starting its thread on first use."""
    global _loop, _thread
    with _lock:
        if _loop is None or _loop.is_closed():
            _loop = asyncio.new_event_loop()
            _thread = threading.Thread(target=_loop.run_forever, name="ble-loop", daemon=True)
            _thread.start()
        return _loop


def submit(coro: Coroutine[Any, Any, Any]) -> Future:
    """Schedule a coroutine on the BLE loop from any thread."""
    return asyncio.run_coroutine_threadsafe(coro, get_loop())


def run_in_ui(widget, coro: Coroutine[Any, Any, Any],
              on_done: Optional[Callable[[Any], None]] = None,
              on_error: Optional[Callable[[BaseException], None]] = None,
              poll_ms: int = 50) -> Future:
    """Run a coroutine on the BLE loop and deliver its result on the Tk thread.

    Tk widgets must only be touched from the main thread, so instead of
    calling back from the BLE thread we poll the future with widget.after().
    """
    future = submit(coro)

    def poll():
        if not widget.winfo_exists():
            return
        if not future.done():
            widget.after(poll_ms, poll)
            return
        exc = future.exception()
        if exc is not None:
            if on_error:
                on_error(exc)
        elif on_done:
            on_done(future.result())

    widget.after(poll_ms, poll)
    return future


def shutdown(timeout: float = 3.0, cleanup: Optional[Coroutine[Any, Any, Any]] = None) -> None:
    """Optionally run a cleanup coroutine, then stop the loop and its thread."""
    global _loop, _thread
    with _lock:
        loop, thread = _loop, _thread
        _loop = _thread = None
    if loop is None:
        if cleanup is not None:
            cleanup.close()
        return
    if cleanup is not None:
        try:
            asyncio.run_coroutine_threadsafe(cleanup, loop).result(timeout)
        except Exception as e:
            print(f"BLE cleanup failed: {e}")

    async def _cancel_pending():
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    try:
        asyncio.run_coroutine_threadsafe(_cancel_pending(), loop).result(timeout)
    except Exception:
        pass
    loop.call_soon_threadsafe(loop.stop)
    if thread is not None:
        thread.join(timeout)
    if not loop.is_running():
        loop.close()
