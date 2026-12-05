import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KYENOTE_DATA_DIR", tempfile.mkdtemp(prefix="kyenote-tests-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session", autouse=True)
def qt_application():
    """Keep one QApplication alive while tests create and tear down Qt windows.

    Letting Python collect the application between tests can invalidate Qt's
    deferred-delete queue and crash the Windows runner during widget cleanup.
    """
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    yield application
