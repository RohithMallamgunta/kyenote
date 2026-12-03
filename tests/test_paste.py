from kyenote.paste import PasteRoutine, fallback_message
from kyenote.win.focus import FocusInfo


class FakePort:
    def __init__(self, fg=None, own=False, em_ok=True, clip_ok=True, send_ok=True, held=0):
        self.fg = fg or FocusInfo(hwnd=10, focus=11, focus_class="Chrome_RenderWidgetHostHWND", process="chrome.exe")
        self.own = own
        self.em_ok = em_ok
        self.clip_ok = clip_ok
        self.send_ok = send_ok
        self.held = held
        self.clipboard = "USER CLIPBOARD"
        self.log = []
        self.remembered = []

    def own_insert(self, text):
        return self.own

    def foreground(self):
        return self.fg

    def em_replace(self, hwnd, text):
        self.log.append(("em", hwnd, text))
        return self.em_ok

    def snapshot(self):
        return self.clipboard

    def set_text(self, text):
        if not self.clip_ok:
            return False
        self.clipboard = text
        return True

    def clipboard_text(self):
        return self.clipboard

    def restore(self, snap):
        self.clipboard = snap
        self.log.append(("restore",))

    def modifiers_held(self):
        if self.held > 0:
            self.held -= 1
            return True
        return False

    def send_paste(self):
        self.log.append(("ctrl+v", self.clipboard))
        return self.send_ok

    def type_text(self, text):
        self.log.append(("type", text))
        return True

    def after(self, ms, fn):
        self.log.append(("after", ms))
        fn()

    def remember(self, text, reason):
        self.remembered.append((text, reason))


def run(port, text="hello", target=None):
    results = []
    PasteRoutine(port).insert(text, target, results.append)
    return results[0]


def test_ctrl_v_then_clipboard_restored():
    port = FakePort(held=3)
    r = run(port, target=port.fg)
    assert r.ok and r.method == "ctrl_v"
    assert ("ctrl+v", "hello") in port.log
    assert port.clipboard == "USER CLIPBOARD"  # restored
    assert port.log.count(("after", 20)) == 3  # waited for Win/Alt to be released


def test_classic_edit_uses_em_replacesel_without_clipboard():
    fg = FocusInfo(hwnd=10, focus=12, focus_class="Edit", process="notepad.exe")
    port = FakePort(fg=fg)
    r = run(port, target=fg)
    assert r.ok and r.method == "em"
    assert port.log == [("em", 12, "hello")]
    assert port.clipboard == "USER CLIPBOARD"


def test_focus_changed_copies_instead():
    port = FakePort()
    target = FocusInfo(hwnd=99, focus=1)
    r = run(port, target=target)
    assert not r.ok and r.reason == "focus_changed"
    assert port.clipboard == "hello"
    assert port.remembered == [("hello", "focus_changed")]
    assert "Ctrl+V" in fallback_message(r)


def test_elevated_window():
    port = FakePort(fg=FocusInfo(hwnd=10, focus=11, elevated=True))
    r = run(port)
    assert not r.ok and r.reason == "elevated"


def test_send_failure_keeps_text_on_clipboard():
    port = FakePort(send_ok=False)
    r = run(port)
    assert not r.ok and port.clipboard == "hello" and port.remembered


def test_clipboard_busy_types_instead():
    port = FakePort(clip_ok=False)
    r = run(port)
    assert r.ok and r.method == "typed"


def test_own_widget():
    assert run(FakePort(own=True)).method == "own"


def test_empty_text():
    assert run(FakePort(), text="  ").reason == "empty"


def test_restore_skipped_if_user_copied_meanwhile():
    port = FakePort()

    def after(ms, fn):
        if ms >= 700:
            port.clipboard = "user copied something new"
        fn()

    port.after = after
    run(port)
    assert port.clipboard == "user copied something new"
