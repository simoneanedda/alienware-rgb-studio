"""Module entry point for `python3 -m alienrgb`."""

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
