import json
import logging
import re
from threading import Thread
from typing import Optional, Tuple

from PySide6.QtCore import QObject, Signal, Slot, Property

import meshroom
from meshroom.core.httpUtils import RequestError, fetchWithETag
from meshroom.env import EnvVar

# Latest published release: GitHub excludes the drafts and the pre-releases from it
LATEST_RELEASE_URL = "https://api.github.com/repos/alicevision/Meshroom/releases/latest"


def parseVersion(version: str) -> Optional[Tuple[int, ...]]:
    """
    Parse the numeric part of a version, ignoring a leading "v" and any suffix.

    Args:
        version: the version, e.g. "v2025.1.0" or "2026.1.0+develop".

    Returns:
        tuple[int, ...] | None: the numbers of the version, e.g. (2025, 1, 0), or None if there are none.
    """
    match = re.match(r"v?(\d+(?:\.\d+)*)", version.strip())
    return tuple(int(n) for n in match.group(1).split(".")) if match else None


def isNewerVersion(version: str, currentVersion: str) -> bool:
    """ Return whether "version" is strictly newer than "currentVersion"; False if either cannot be parsed. """
    new, current = parseVersion(version), parseVersion(currentVersion)
    return bool(new and current and new > current)


def parseLatestRelease(data: bytes) -> Tuple[str, str]:
    """
    Read the version and the page of a release from the GitHub API response.

    Args:
        data: the JSON content returned by the "releases/latest" GitHub API endpoint.

    Returns:
        tuple[str, str]: the version (e.g. "2025.1.0") and the url of the release page.

    Raises:
        ValueError: if the content is not a valid release.
    """
    release = json.loads(data)
    tag = release.get("tag_name") if isinstance(release, dict) else None
    if not isinstance(tag, str) or not parseVersion(tag):
        raise ValueError(f"Invalid release tag: {tag!r}")
    return tag.strip().lstrip("v"), str(release.get("html_url") or "")


class ReleaseChecker(QObject):
    """
    Checks in the background whether a newer Meshroom release than the running one is published on GitHub.

    The request is sent once, at application startup.
    Disabled with the MESHROOM_CHECK_NEW_RELEASE environment variable (e.g. offline studios).
    """

    # Emitted from the worker thread with the fetched version and url, queued to the main thread
    _fetched = Signal(str, str)
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fetched.connect(self._onFetched)
        self._latestVersion = ""
        self._latestUrl = ""

    @Slot()
    def check(self):
        """ Request the latest release in a background thread, unless disabled. """
        if not EnvVar.get(EnvVar.MESHROOM_CHECK_NEW_RELEASE):
            return
        Thread(target=self._fetch, name="ReleaseChecker", daemon=True).start()

    def _fetch(self):
        try:
            version, url = parseLatestRelease(fetchWithETag(LATEST_RELEASE_URL)[0])
        except (RequestError, ValueError) as exc:
            logging.info(f"Could not check for a new Meshroom release: {exc}")
            return
        self._fetched.emit(version, url)

    @Slot(str, str)
    def _onFetched(self, version, url):
        self._latestVersion, self._latestUrl = version, url
        self.changed.emit()

    def _updateAvailable(self):
        return isNewerVersion(self._latestVersion, meshroom.__version__)

    latestVersion = Property(str, lambda self: self._latestVersion, notify=changed)
    latestUrl = Property(str, lambda self: self._latestUrl, notify=changed)
    updateAvailable = Property(bool, _updateAvailable, notify=changed)
