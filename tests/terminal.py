import os
import termios
from dataclasses import dataclass
from typing import TextIO

from counterweight._input import LFLAG
from counterweight._input import TCGetAttr

END_OF_OUTPUT = b"<end of output>"


def written_to(program: int, reader: int) -> bytes:
    """
    Everything written so far to `program`, the program side of a pseudo-terminal, read from `reader`, its user side.
    The kernel hands writes over after they return, so a single read can miss the latest ones.
    They arrive in order, so this writes a marker after them and reads until it arrives.
    """
    os.write(program, END_OF_OUTPUT)
    written = b""
    while not written.endswith(END_OF_OUTPUT):
        written += os.read(reader, 2**16)
    return written.removesuffix(END_OF_OUTPUT)


@dataclass(frozen=True, slots=True)
class Terminal:
    """A pseudo-terminal: the program side reads `stream`, and the user side writes `keyboard`."""

    stream: TextIO
    keyboard: int

    def settings(self) -> TCGetAttr:
        """
        The program side's attributes, as `termios.tcgetattr` reads them, less the `PENDIN` state bit.
        macOS sets `PENDIN` whenever line buffering is turned back on, and clears it only on the next read,
        so restoring the original attributes can't restore it.
        """
        attributes = termios.tcgetattr(self.stream)
        attributes[LFLAG] &= ~termios.PENDIN
        return attributes
