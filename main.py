"""Aziz Download Manager — start here:  python main.py"""

import sys
import time
import traceback


def _log_path():
    try:
        from aziz.utils import app_data_dir
        return app_data_dir() / "error.log"
    except Exception:
        return None


def _log(text: str) -> None:
    p = _log_path()
    if p:
        try:
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n{text}")
        except OSError:
            pass


def _excepthook(exc_type, exc, tb):
    # an error inside a button handler shouldn't kill the app; keep a record instead
    _log("".join(traceback.format_exception(exc_type, exc, tb)))


def main() -> int:
    sys.excepthook = _excepthook
    try:
        from aziz.gui import run
        return run()
    except Exception:
        text = traceback.format_exc()
        _log(text)
        msg = ("Aziz Download Manager couldn't start.\n\n" + text.strip().splitlines()[-1] +
               f"\n\nFull details were saved to:\n{_log_path()}")
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg, "Aziz Download Manager", 0x10)
        else:
            print(msg, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
