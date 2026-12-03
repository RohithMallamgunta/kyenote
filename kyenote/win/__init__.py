"""Windows-only helpers. Every module imports ctypes.windll lazily, so the package
imports cleanly on Linux for tests; the functions themselves are Windows-only."""

import sys

IS_WINDOWS = sys.platform == "win32"
