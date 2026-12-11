import QtQuick
import QtQuick.Controls

/**
 * Busy indicator drawn from the Meshroom logo: the cube tumbles in 3D, a quarter turn around one of its axes,
 * then around another one, back to the logo pose after each turn (see shaders/meshroomBusyIndicator.frag).
 *
 * The cube is drawn by a shader whose progress is animated by a UniformAnimator: it runs on the render thread,
 * so the indicator keeps moving while the UI thread is blocked, unlike a GIF or a NumberAnimation.
 * The indicator must be visible before the blocking work starts (e.g. run it after a frame is rendered).
 */
BusyIndicator {
    id: control

    // Duration of one loop (two quarter turns and their rests)
    property int loopDuration: 3000

    property color edgeColor: "white"
    property color faceColor: "#2690D2"
    property color lightColor: "#41BEF5"

    implicitWidth: 48
    implicitHeight: 48
    padding: 0

    contentItem: Item {
        implicitWidth: 48
        implicitHeight: 48

        ShaderEffect {
            id: cube
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height)
            height: width
            visible: control.running

            property real progress: 0
            // Room around the cube (from -1 to 1) for its corners while it turns
            property real extent: 1.8
            property real pixelSize: 2 * extent / Math.max(width, 1)
            property color edgeColor: control.edgeColor
            property color faceColor: control.faceColor
            property color lightColor: control.lightColor

            fragmentShader: "shaders/" + MeshroomApp.busyIndicatorShader

            UniformAnimator {
                target: cube
                uniform: "progress"
                from: 0
                to: 1
                duration: control.loopDuration
                loops: Animation.Infinite
                running: control.running && control.visible
            }
        }
    }
}
