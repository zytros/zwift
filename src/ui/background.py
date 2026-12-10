"""Run blocking work (network calls) off the Tk thread and deliver results back on it."""
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Optional

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bg")


def run_in_background(widget, fn: Callable[[], Any],
                      on_done: Optional[Callable[[Any], None]] = None,
                      on_error: Optional[Callable[[BaseException], None]] = None,
                      poll_ms: int = 100) -> Future:
    """Like ble.loop.run_in_ui, but for plain blocking functions."""
    future = _pool.submit(fn)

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
