import os

import pytest

# splashScreen imports PySide6 (Qt widgets): skip when it is not available
splashScreen = pytest.importorskip("meshroom.ui.splashScreen", exc_type=ImportError)

STARTUP_IMAGE_NAME = splashScreen.STARTUP_IMAGE_NAME
findStartupImage = splashScreen.findStartupImage


def test_findStartupImage(tmp_path):
    emptyFolder = tmp_path / "empty"
    emptyFolder.mkdir()
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / STARTUP_IMAGE_NAME).touch()
    patternFolder = tmp_path / "pattern"
    patternFolder.mkdir()
    (patternFolder / STARTUP_IMAGE_NAME).touch()

    assert findStartupImage([]) == ""
    assert findStartupImage([str(emptyFolder)]) == ""
    # The first path containing the image wins
    assert findStartupImage([str(emptyFolder), str(folder), str(patternFolder)]) == os.path.join(str(folder), STARTUP_IMAGE_NAME)
    # '%B' is replaced by the image file name
    assert findStartupImage([os.path.join(str(patternFolder), "%B"), str(folder)]) == os.path.join(str(patternFolder), STARTUP_IMAGE_NAME)
