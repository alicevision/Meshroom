import QtQuick
import QtQuick.Shapes

/**
 * Arrow cursor drawn by the viewer, with its tip at (x, y).
 * Shown instead of the system cursor while dragging in the 3D viewer: the system cursor is drawn
 * by the OS ahead of the rendered frames, whereas this one is rendered in the same frame as the
 * 3D view, so that the dragged object stays under it.
 */
Shape {
    id: root

    width: 12
    height: 19

    ShapePath {
        strokeColor: "black"
        strokeWidth: 1
        fillColor: "white"
        joinStyle: ShapePath.MiterJoin

        startX: 0; startY: 0
        PathLine { x: 0; y: 16 }
        PathLine { x: 4; y: 12 }
        PathLine { x: 7; y: 18 }
        PathLine { x: 9; y: 17 }
        PathLine { x: 6; y: 11 }
        PathLine { x: 11; y: 11 }
        PathLine { x: 0; y: 0 }
    }
}
