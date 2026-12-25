
"""Thread-local, throttled progress reporting."""

from contextvars import ContextVar
from contextlib import contextmanager
from time import monotonic

_current = ContextVar("moth_progress", default=None)


@contextmanager
def reporting(callback):
    token = _current.set({
        "callback": callback,
        "last": 0.0,
        "label": None,
    })

    try:
        yield
    finally:
        _current.reset(token)


def report(done, total, label, force=False):
    state = _current.get()

    if state is None:
        return

    now = monotonic()

    if (
        not force
        and label == state["label"]
        and now - state["last"] < 0.1
        and not (total > 0 and done >= total)
    ):
        return

    state["last"] = now
    state["label"] = label

    state["callback"](
        int(done), int(total), str(label)
    )


def waiting(label):
    report(0, 0, label, force=True)


def hashing(path, done, total, force=False):
    report(
        done,
        total,
        "Hashing " + path.name,
        force=force,
    )
