from __future__ import annotations

import io
import os
import pty
import signal
import socket
from select import select
from threading import Event
from threading import Thread
from threading import get_ident
from typing import Never
from typing import TextIO

import pytest

from counterweight._output import write_flushed

LONGER_THAN_A_PIPE_HOLDS = "".join(map(str, range(50_000)))
FRAME = "x" * 3_000


class Shouting(io.TextIOWrapper):
    """A text file that changes what's written to it, which writing at its descriptor would skip."""

    def write(self, text: str, /) -> int:
        return super().write(text.upper())


def wait_until_full(descriptor: int) -> None:
    """Returns once nothing more can be written to `descriptor`, so a write in progress is blocked."""
    while select([], [descriptor], [], 0)[1]:
        pass


def write_frames(stream: TextIO) -> Never:
    """Writes frames to `stream` until a write fails."""
    while True:
        write_flushed(stream, FRAME)


def test_text_follows_what_was_already_written_to_the_stream() -> None:
    read_end, write_end = os.pipe()

    with os.fdopen(write_end, "w") as stream:
        stream.write("first, ")
        write_flushed(stream, "second")
        written = os.read(read_end, 100)
    os.close(read_end)

    assert written == b"first, second"


def test_text_is_encoded_as_the_stream_encodes_it() -> None:
    read_end, write_end = os.pipe()

    with os.fdopen(write_end, "w", encoding="latin-1", errors="replace") as stream:
        write_flushed(stream, "\u00e9\u2500")
        written = os.read(read_end, 100)
    os.close(read_end)

    assert written == b"\xe9?"


def test_a_write_a_signal_interrupts_partway_through_is_finished() -> None:
    read_end, write_end = os.pipe()
    writer = get_ident()
    interrupted = Event()
    received = bytearray()

    def interrupt_then_read() -> None:
        wait_until_full(write_end)
        signal.pthread_kill(writer, signal.SIGUSR1)
        interrupted.wait()
        while data := os.read(read_end, 2**16):
            received.extend(data)

    previous = signal.signal(signal.SIGUSR1, lambda signum, frame: interrupted.set())
    reader = Thread(target=interrupt_then_read)
    reader.start()
    with os.fdopen(write_end, "w") as stream:
        write_flushed(stream, LONGER_THAN_A_PIPE_HOLDS)
    reader.join()
    os.close(read_end)
    signal.signal(signal.SIGUSR1, previous)

    assert received.decode() == LONGER_THAN_A_PIPE_HOLDS


def test_a_terminal_that_hangs_up_during_a_write_leaves_nothing_to_fail_when_the_stream_is_closed() -> None:
    user, program = pty.openpty()

    def hang_up_once_full() -> None:
        wait_until_full(program)
        os.close(user)

    hanging_up = Thread(target=hang_up_once_full)
    stream = os.fdopen(program, "w")
    hanging_up.start()
    with pytest.raises(OSError, match="Input/output error"):
        write_frames(stream)
    hanging_up.join()

    stream.close()


def test_a_stream_that_overrides_write_is_written_through_it() -> None:
    read_end, write_end = os.pipe()

    with Shouting(io.BufferedWriter(io.FileIO(write_end, "w"))) as stream:
        write_flushed(stream, "loud")
        written = os.read(read_end, 100)
    os.close(read_end)

    assert written == b"LOUD"


def test_a_stream_over_something_other_than_a_file_is_written_through_it() -> None:
    ours, theirs = socket.socketpair()

    with ours, theirs, ours.makefile("w") as stream:
        write_flushed(stream, "sent")
        received = theirs.recv(100)

    assert received == b"sent"
