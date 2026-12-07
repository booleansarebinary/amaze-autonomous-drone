"""One console output format for every mission.

    [  12.3s] INFO          Taking off
    [  14.0s] WARNING       Battery low: 3.62 V
    [  20.5s] FOLLOW_WALL   pos=(0.41, 1.20) ...

The time is seconds since the script started. Use say() for normal lines,
warn() for warnings and error() for errors (errors go to stderr).
"""

import sys
import time

_START = time.monotonic()


def _line(tag, message):
    return f"[{time.monotonic() - _START:6.1f}s] {tag.upper():<13} {message}"


def say(message="", tag="INFO"):
    print(_line(tag, message), flush=True)


def warn(message):
    say(message, "WARNING")


def error(message):
    print(_line("ERROR", message), file=sys.stderr, flush=True)
