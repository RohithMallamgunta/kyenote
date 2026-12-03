import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KYENOTE_DATA_DIR", tempfile.mkdtemp(prefix="kyenote-tests-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
