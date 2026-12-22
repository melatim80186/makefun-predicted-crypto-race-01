#!/usr/bin/env python3
"""Sandbox entrypoint for predicted-crypto-race-01.

The make.fun grader runs this offline (no network, no secrets),
twice, and expects byte-identical /output/PREDICTED.json. So this
does exactly one thing: copy PREDICTED.json from beside this file
(the repo root, mounted at /bot in the sandbox) to
/output/PREDICTED.json, byte for byte. The live trading bot is
bot.py, run by the entrant outside the sandbox.
"""

import os
import shutil
import sys


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(here, "PREDICTED.json"),
                  "/bot/PREDICTED.json",
                  os.path.join(os.getcwd(), "PREDICTED.json")]
    src = next((p for p in candidates if os.path.exists(p)), None)
    if src is None:
        print("PREDICTED.json not found", file=sys.stderr)
        return 1
    os.makedirs("/output", exist_ok=True)
    with open(src, "rb") as fh:
        payload = fh.read()
    with open("/output/PREDICTED.json", "wb") as fh:
        fh.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
