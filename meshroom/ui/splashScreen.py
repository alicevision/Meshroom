import os

from PySide6.QtCore import Qt, QRect, QRectF
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

DEFAULT_TAGLINE_LOGO_PATH = os.path.join(os.path.dirname(__file__), "img", "meshroom-tagline-vertical.svg")


class SplashScreen(QSplashScreen):
    """ Loading window shown while the application starts, with a status message and a progress bar. """

    WIDTH, HEIGHT = 600, 375
    BACKGROUND = QColor("#2b2b2b")
    ACCENT = QColor("#03A9F4")
    TEXT = QColor("#cfcfcf")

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
        """ Render the static background: the logo on a dark background. """
        # Create an empty background
        ratio = self._screen.devicePixelRatio() if self._screen else 1.0
        pixmap = QPixmap(int(self.WIDTH * ratio), int(self.HEIGHT * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(self.BACKGROUND)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        # Paint the logo on top of the background
        QIcon(DEFAULT_TAGLINE_LOGO_PATH).paint(painter, QRect(0, 60, self.WIDTH, 190))
        painter.end()
        return pixmap

    def step(self, message):
        """ Advance the progress bar by one step and display the given status message. """
        self._currentStep = min(self._currentStep + 1, self._stepCount)
        self._message = message
        self.repaint()
        QApplication.processEvents()

    def drawContents(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(self.TEXT)
        painter.drawText(QRectF(16, self.HEIGHT - 40, self.WIDTH - 32, 20), Qt.AlignLeft | Qt.AlignVCenter, self._message)
        font = painter.font()
        font.setPointSizeF(font.pointSizeF() * 0.8)
        painter.setFont(font)
        painter.drawText(QRectF(16, 10, self.WIDTH - 32, 20), Qt.AlignRight | Qt.AlignVCenter, self._version)
        # Progress bar along the bottom edge
        painter.fillRect(QRectF(0, self.HEIGHT - 6, self.WIDTH, 6), self.BACKGROUND.lighter(140))
        painter.fillRect(QRectF(0, self.HEIGHT - 6, self.WIDTH * self._currentStep / self._stepCount, 6), self.ACCENT)
