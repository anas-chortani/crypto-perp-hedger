"""Convenience entry point: `python main.py` (same as `python -m perp_hedger`)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from perp_hedger.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
