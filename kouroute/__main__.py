"""Lets both `python3 -m kouroute ...` and `python3 /path/to/KouRoute/kouroute ...` work."""
import os
import sys

if not __package__:
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from kouroute.cli import main  # noqa: E402

sys.exit(main())
