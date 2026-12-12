"""Find and capture the game window, using the code for the current system."""
import sys

if sys.platform == "win32":
    from capture_win import *  # noqa: F401,F403
else:
    from capture_mac import *  # noqa: F401,F403
