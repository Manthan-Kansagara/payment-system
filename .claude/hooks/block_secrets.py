"""Stops Claude from writing a real payment key into a file. Runs before Write and Edit."""

import json
import re
import sys

KEYS = re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}|\bwhsec_[A-Za-z0-9]{24,}|\brzp_live_[A-Za-z0-9]{8,}")

tool_input = json.load(sys.stdin).get("tool_input", {})
text = " ".join(str(tool_input.get(name, "")) for name in ("content", "new_string"))
if KEYS.search(text):
    print("A payment key was about to be written into a file. Keys belong only in .env, "
          "and the person adds them there.", file=sys.stderr)
    sys.exit(2)
