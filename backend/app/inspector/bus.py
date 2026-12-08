"""In-process event stream for the Pipeline Inspector.

Every event gets a global sequence number. The browser keeps the last number it has seen and asks
for everything after it (Server-Sent Events with a cursor), so a page that reconnects, or a second
screen opened later, catches up without missing anything.

Channels
  run   what a pipeline stage did (one run = one file pushed through the pipeline)
  log   backend log records (the same lines the terminal shows)
  test  output of a test suite started from the page
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Any, Iterator, Optional

MAX_EVENTS = 20000

_cond = threading.Condition()
_events: deque = deque(maxlen=MAX_EVENTS)
_seq = 0


def now_ms() -> int:
    return int(time.time() * 1000)


def publish(channel: str, kind: str, *, run_id: Optional[str] = None,
            step: Optional[str] = None, **payload: Any) -> dict:
    """Append one event and wake every listener. Returns the stored event."""
    global _seq
    with _cond:
        _seq += 1
        event = {"seq": _seq, "t": now_ms(), "channel": channel, "kind": kind}
        if run_id is not None:
            event["run"] = run_id
        if step is not None:
            event["step"] = step
        event.update(payload)
        _events.append(event)
        _cond.notify_all()
    return event


def latest_seq() -> int:
    with _cond:
        return _seq


def events_after(after: int, limit: int = 500) -> list:
    with _cond:
        return [e for e in _events if e["seq"] > after][:limit]


def wait_for(after: int, timeout: float) -> list:
    """Events after ``after``; waits up to ``timeout`` seconds for the first one."""
    with _cond:
        _cond.wait_for(lambda: _seq > after, timeout)
    return events_after(after)


def stream(after: int, keepalive: float = 15.0) -> Iterator[str]:
    """Server-Sent Events text for ``after`` onwards, forever (the client closes it)."""
    import json

    cursor = after
    yield "retry: 2000\n\n"
    while True:
        batch = wait_for(cursor, keepalive)
        if not batch:
            yield ": keepalive\n\n"
            continue
        for event in batch:
            cursor = event["seq"]
            yield f"id: {cursor}\ndata: {json.dumps(event, default=str)}\n\n"


# ---- backend log records -------------------------------------------------------------------

class _BusHandler(logging.Handler):
    """Copies log records to the ``log`` channel. The app never logs evidence content."""

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("app.inspector.bus"):
            return
        message = record.getMessage()
        # The page's own polling would drown everything else.
        if "/api/inspector" in message or "GET /inspector" in message or "/api/tags" in message:
            return
        try:
            publish("log", "line", level=record.levelname, logger=record.name, text=message)
        except Exception:  # logging must never break a request
            pass


_handler: Optional[_BusHandler] = None


def install_log_handler() -> None:
    global _handler
    if _handler is not None:
        return
    _handler = _BusHandler(level=logging.INFO)
    # The root logger receives app.* and httpx (IPFS and Ollama calls); uvicorn's loggers do not
    # propagate to the root, so they get the handler directly.
    for name in ("", "uvicorn.access", "uvicorn.error"):
        target = logging.getLogger(name)
        target.addHandler(_handler)
        if target.level == logging.NOTSET or target.level > logging.INFO:
            target.setLevel(logging.INFO)
