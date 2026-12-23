from collections.abc import Iterator
from signal import SIG_DFL
from signal import SIGWINCH
from signal import getsignal
from signal import raise_signal
from signal import signal

import pytest

from counterweight._app import start_handling_resize_signal
from counterweight._app import stop_handling_resize_signal
from counterweight.events import AnyEvent
from counterweight.events import TerminalResized


@pytest.fixture
def replaced_resizes() -> Iterator[list[int]]:
    """Installs a resize handler for the app to replace, and records the resize signals that reach it."""
    received: list[int] = []
    previous = signal(SIGWINCH, lambda signum, frame: received.append(signum))
    yield received
    signal(SIGWINCH, previous)


def test_the_resize_signal_puts_a_terminal_resized_event(replaced_resizes: list[int]) -> None:
    events: list[AnyEvent] = []

    replaced = start_handling_resize_signal(put_event=events.append)
    try:
        raise_signal(SIGWINCH)
    finally:
        stop_handling_resize_signal(replaced)

    assert events == [TerminalResized()]
    assert replaced_resizes == []


def test_stopping_the_resize_signal_puts_back_the_handler_it_replaced(replaced_resizes: list[int]) -> None:
    events: list[AnyEvent] = []

    stop_handling_resize_signal(start_handling_resize_signal(put_event=events.append))
    raise_signal(SIGWINCH)

    assert events == []
    assert replaced_resizes == [SIGWINCH]


def test_stopping_the_resize_signal_puts_back_the_default_for_a_handler_installed_outside_python(
    replaced_resizes: list[int],
) -> None:
    stop_handling_resize_signal(None)

    assert getsignal(SIGWINCH) == SIG_DFL
