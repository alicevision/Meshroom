import os

from PySide6.QtCore import Qt, QRect, QRectF
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from meshroom.env import EnvVar

STARTUP_IMAGE_NAME = "MeshroomStartupImage.png"
DEFAULT_TAGLINE_LOGO_PATH = os.path.join(os.path.dirname(__file__), "img", "meshroom-tagline-vertical.svg")


def findStartupImage(searchPaths):
    """
    Find the custom splash screen image in search paths.

    Args:
        searchPaths (list[str]): folders, or patterns in which '%B' is replaced by the image file name
                                 (e.g. '/studio/icons/%B').

    Returns:
        str: path to the first existing image, or an empty string if there is none.
    """
    for entry in searchPaths:
        path = entry.replace("%B", STARTUP_IMAGE_NAME) if "%B" in entry else os.path.join(entry, STARTUP_IMAGE_NAME)
        if os.path.isfile(path):
            return path
    return ""


class SplashScreen(QSplashScreen):
    """ Loading window shown while the application starts, with a status message and a progress bar. """

    WIDTH, HEIGHT = 600, 375
    BACKGROUND = QColor("#2b2b2b")
    ACCENT = QColor("#03A9F4")
    TEXT = QColor("#cfcfcf")
    TEXT_SHADOW = QColor(0, 0, 0, 160)

    def __init__(self, version, stepCount):
        """
        Args:
            version (str): version label displayed on the splash screen.
            stepCount (int): number of calls to step() expected before the application is loaded.
        """
        self._version = version
        self._stepCount = max(stepCount, 1)
        self._currentStep = 0
        self._message = ""
        # Show the splash screen on the screen where the cursor is
        self._screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        super().__init__(self._screen, self._createPixmap())
        geometry = self.frameGeometry()
        geometry.moveCenter(self._screen.availableGeometry().center())
        self.move(geometry.topLeft())
        self.show()
        QApplication.processEvents()

    def _createPixmap(self):
        """ Render the static background: the custom startup image if any, otherwise the logo on a dark background. """
        # Create an empty background
        ratio = self._screen.devicePixelRatio() if self._screen else 1.0
        pixmap = QPixmap(int(self.WIDTH * ratio), int(self.HEIGHT * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(self.BACKGROUND)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        # A custom startup image replaces the default background and logo
        image = QPixmap(findStartupImage(EnvVar.getList(EnvVar.XBMLANGPATH)))
        if image.isNull():
            # Paint the logo on top of the background
            QIcon(DEFAULT_TAGLINE_LOGO_PATH).paint(painter, QRect(0, 60, self.WIDTH, 190))
        else:
            # Fill the splash screen, cropping the image around its center to keep its aspect ratio
            scale = min(image.width() / self.WIDTH, image.height() / self.HEIGHT)
            sourceWidth, sourceHeight = self.WIDTH * scale, self.HEIGHT * scale
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(QRectF(0, 0, self.WIDTH, self.HEIGHT), image,
                               QRectF((image.width() - sourceWidth) / 2, (image.height() - sourceHeight) / 2, sourceWidth, sourceHeight))
        painter.end()
        return pixmap

    def step(self, message):
        """ Advance the progress bar by one step and display the given status message. """
        self._currentStep = min(self._currentStep + 1, self._stepCount)
        self._message = message
        self.repaint()
        QApplication.processEvents()

    def _drawText(self, painter, rect, alignment, text):
        """ Draw text with a drop shadow, to keep it readable over a bright custom image. """
        painter.setPen(self.TEXT_SHADOW)
        painter.drawText(rect.translated(1, 1), alignment, text)
        painter.setPen(self.TEXT)
        painter.drawText(rect, alignment, text)

    def drawContents(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        self._drawText(painter, QRectF(16, self.HEIGHT - 40, self.WIDTH - 32, 20), Qt.AlignLeft | Qt.AlignVCenter, self._message)
        font = painter.font()
        font.setPointSizeF(font.pointSizeF() * 0.8)
        painter.setFont(font)
        self._drawText(painter, QRectF(16, 10, self.WIDTH - 32, 20), Qt.AlignRight | Qt.AlignVCenter, self._version)
        # Progress bar along the bottom edge
        painter.fillRect(QRectF(0, self.HEIGHT - 6, self.WIDTH, 6), self.BACKGROUND.lighter(140))
        painter.fillRect(QRectF(0, self.HEIGHT - 6, self.WIDTH * self._currentStep / self._stepCount, 6), self.ACCENT)
