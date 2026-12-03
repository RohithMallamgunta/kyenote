"""`python -m kyenote` (run.bat starts it with pythonw, which has no console).

Everything is guarded here, before any other Kyenote module is imported, so that a
crash at start-up never exits silently: the traceback goes to
%LOCALAPPDATA%\\Kyenote\\logs\\crash.log and a Windows message box says where it is.
Native crashes (an access violation in a DLL) are written by faulthandler to
logs\\native-crash.log.
"""
import sys


def _run() -> int:
    from kyenote.startup import enable_native_crash_log, report_crash

    enable_native_crash_log()
    splash = None
    try:
        from kyenote.splash import early_splash

        splash = early_splash()  # beta: a small progress window while Kyenote loads
    except BaseException:  # noqa: BLE001 - never block start-up on the splash
        splash = None
    try:
        if splash is not None:
            splash.step(25, "Loading…")
        from kyenote.app import main

        if splash is None:
            return int(main() or 0)
        import inspect

        try:
            takes_splash = "splash" in inspect.signature(main).parameters
        except (TypeError, ValueError):
            takes_splash = False
        try:
            return int((main(splash=splash) if takes_splash else main()) or 0)
        finally:
            splash.close()  # normally closed already, once the first window is up
    except SystemExit as exc:
        code = exc.code
        if code in (None, 0):
            return 0
        if isinstance(code, int):
            report_crash(f"Kyenote stopped with exit code {code}.")
            return code
        report_crash(str(code))
        return 1
    except BaseException:  # noqa: BLE001 - this is the last line of defence
        if splash is not None:
            splash.close()
        report_crash()
        return 1


def _installer_option(argv: list[str]) -> int | None:
    """`Kyenote.exe --startup on|off`: Kyenote-Setup.exe's "Start Kyenote when I sign in" box.
    `Kyenote.exe --forget-key`: its uninstaller removing the saved Sarvam key.

    A frozen Kyenote.exe can't run `-m kyenote.install_options`, so the installer passes the
    same switch here and gets the same Run key + settings.json change as setup.bat. Returns
    None when argv isn't an installer option (start the app as usual).
    """
    if len(argv) >= 1 and argv[0] == "--startup":
        from kyenote.install_options import main as install_options_main

        return install_options_main(argv)
    if argv == ["--forget-key"]:
        # The uninstaller's "also delete my data": same keyring removal as uninstall.bat.
        from kyenote.uninstall import delete_saved_key

        delete_saved_key()
        return 0
    return None


def main(argv: list[str] | None = None) -> int:
    code = _installer_option(list(sys.argv[1:] if argv is None else argv))
    if code is not None:
        return code
    return _run()


if __name__ == "__main__":
    raise SystemExit(main())
