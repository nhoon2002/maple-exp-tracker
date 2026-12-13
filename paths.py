"""Where the tracker keeps its files: sessions, settings, logs and newly learned digits."""
import os
import sys


def data_dir():
    """The project folder when run from source on a Mac. The packaged apps use a folder outside
    the app, so replacing the app with a new version keeps everything."""
    if sys.platform == "win32":
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "EXP Tracker")
    elif getattr(sys, "frozen", False):  # running as EXP Tracker.app
        d = os.path.expanduser("~/Library/Application Support/EXP Tracker")
    else:
        return os.path.dirname(os.path.abspath(__file__))
    os.makedirs(d, exist_ok=True)
    return d
