#!/usr/bin/env python
"""
Create a homepage logo PNG from an image file or URL (SVG or any format Qt reads).

    python create_logo.py <file or url> <output.png> [--height 32]
"""
import argparse
import os
import sys
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def readSource(source):
    """ Return the bytes of a local file or a URL. """
    if source.startswith(("http://", "https://")):
        # Some hosts (e.g. Wikimedia) refuse requests without a User-Agent
        request = urllib.request.Request(source, headers={"User-Agent": "meshroom-create-logo"})
        with urllib.request.urlopen(request) as response:
            return response.read()
    with open(source, "rb") as f:
        return f.read()


def createLogo(data, height):
    """ Return a QImage of the given height, keeping the aspect ratio, from SVG or raster image bytes. """
    svg = QSvgRenderer(QByteArray(data))
    if svg.isValid():
        size = svg.defaultSize()
        width = max(1, round(size.width() * height / size.height()))
        image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        svg.render(painter, QRectF(0, 0, width, height))
        painter.end()
        return image
    image = QImage.fromData(data)
    if image.isNull():
        sys.exit("Unsupported image format")
    return image.scaledToHeight(height, Qt.SmoothTransformation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="Image file path or URL.")
    parser.add_argument("output", help="Output PNG file.")
    parser.add_argument("--height", type=int, default=32, help="Height in pixels (default: 32, like the other partner logos).")
    args = parser.parse_args()

    app = QGuiApplication(sys.argv)
    if not createLogo(readSource(args.source), args.height).save(args.output, "PNG"):
        sys.exit(f"Could not write {args.output}")
