#!/usr/bin/env python3
"""Put paper-exorcist.sh together from the files in this folder.

The parts share one namespace and follow each other by their numbers, so a part may
use at import time only what stands before it. check-page.html goes where the check
page says @check-page.html@. `build.py --check` only tells whether the script is
up to date.
"""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "paper-exorcist.sh"


def built():
    parts = [path.read_text(encoding="utf-8").strip("\n") for path in sorted(HERE.glob("[0-9]*.py"))]
    engine = "\n\n\n".join(parts).replace("@check-page.html@", (HERE / "check-page.html").read_text(encoding="utf-8"))
    return (HERE / "00-launcher.sh").read_text(encoding="utf-8") + engine + "\nPYTHON\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        if SCRIPT.read_text(encoding="utf-8") != built():
            sys.exit("paper-exorcist.sh is not what src/ makes of it: run `make build`, and make changes in src/.")
    elif SCRIPT.read_text(encoding="utf-8") != built():
        SCRIPT.write_text(built(), encoding="utf-8")
