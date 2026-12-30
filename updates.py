"""Finds out whether a newer Mac version is on GitHub. It only reads the public release page:
nothing about the user or their EXP is sent."""
import json
import os
import re
import sys
from dataclasses import dataclass

REPO_URL = "https://github.com/nhoon2002/maple-exp-tracker/"
LATEST_URL = "https://api.github.com/repos/nhoon2002/maple-exp-tracker/releases/latest"
MAC_ASSET = "EXP-Tracker-Mac.zip"


@dataclass
class Update:
    version: str
    notes: str
    notes_ko: str
    url: str


def parse_version(s):
    """'v1.0.2' -> (1, 0, 2), or None if it isn't a plain version number."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", s or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


def whats_new(body, heading=r"What['’]s new", limit=900):
    """The section of the release notes under `heading`, as plain text ('' if there is none)."""
    m = re.search(r"^##\s*" + heading + r"\s*$(.*?)(?=^##\s|\Z)", (body or "").replace("\r", ""), re.M | re.S | re.I)
    if not m:
        return ""
    text = re.sub(r"\*\*|`", "", m.group(1))
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^[-*]\s+", "• ", text, flags=re.M).strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def find_update(release, current):
    """An Update if this GitHub release is a newer Mac version than `current`, else None."""
    new, have = parse_version(release.get("tag_name")), parse_version(current)
    url = release.get("html_url") or ""
    if (not new or not have or new <= have or release.get("draft") or release.get("prerelease")
            or not url.startswith(REPO_URL)
            or MAC_ASSET not in [a.get("name") for a in release.get("assets") or []]):
        return None
    notes = whats_new(release.get("body"))
    return Update(release["tag_name"].lstrip("v"), notes, whats_new(release.get("body"), "새로운 기능") or notes, url)


def _fetch():
    # Through macOS rather than Python: the packaged app has no certificate list of its own.
    from Foundation import NSURL, NSURLConnection, NSURLRequest, NSURLRequestReloadIgnoringLocalCacheData
    req = NSURLRequest.requestWithURL_cachePolicy_timeoutInterval_(
        NSURL.URLWithString_(LATEST_URL), NSURLRequestReloadIgnoringLocalCacheData, 15)
    data, resp, err = NSURLConnection.sendSynchronousRequest_returningResponse_error_(req, None, None)
    if data is None or resp is None or resp.statusCode() != 200:
        raise OSError(str(err or (resp and resp.statusCode())))
    return bytes(data)


def check(current, fetch=_fetch):
    """(True, Update or None), or (False, None) if GitHub couldn't be reached. Blocks: run it in a thread."""
    try:
        return True, find_update(json.loads(fetch()), current)
    except Exception as e:  # offline, rate limited, unexpected reply: never bother the app with it
        print(f"update check failed: {e}", file=sys.stderr)
        return False, None


def outside_applications(app_path, home=None):
    """True if the app runs from Downloads or similar. There, macOS runs a temporary copy that it
    can delete while the app is open, which crashes it."""
    home = home or os.path.expanduser("~")
    return not app_path.startswith(("/Applications/", home + "/Applications/"))
