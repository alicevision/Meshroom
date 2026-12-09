import json

import pytest

pytest.importorskip("PySide6.QtCore", exc_type=ImportError)

from meshroom.ui.releaseChecker import isNewerVersion, parseLatestRelease, parseVersion  # noqa: E402


def test_parseVersion():
    assert parseVersion("v2025.1.0") == (2025, 1, 0)
    assert parseVersion("2026.1.0+develop") == (2026, 1, 0)
    assert parseVersion("2025.1") == (2025, 1)
    assert parseVersion("develop") is None


def test_isNewerVersion():
    assert isNewerVersion("2025.1.8", "2025.1.0")
    assert isNewerVersion("2026.1.0", "2025.1.8+develop")
    assert not isNewerVersion("2025.1.0", "2025.1.0")
    assert not isNewerVersion("2025.1.0", "2026.1.0+develop")
    assert not isNewerVersion("", "2025.1.0")


def test_parseLatestRelease():
    data = json.dumps({"tag_name": "v2025.1.0", "html_url": "https://example.org/release"}).encode()
    assert parseLatestRelease(data) == ("2025.1.0", "https://example.org/release")
    for invalid in (b"[]", b"{}", json.dumps({"tag_name": "nightly"}).encode(), b"not json"):
        with pytest.raises(ValueError):
            parseLatestRelease(invalid)
