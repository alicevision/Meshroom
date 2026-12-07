import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import MaterialIcons 2.2

// Bordered button with an icon and a label: "Empty project", "Open...", highlighted for the main action
Button {
    id: homeButton
    property string iconText: ""
    implicitHeight: 32
    leftPadding: 12
    rightPadding: 12
    hoverEnabled: true
    opacity: enabled ? 1.0 : 0.5
    // Centered when the button is stretched, e.g. Compute
    contentItem: Item {
        implicitWidth: contentRow.implicitWidth
        implicitHeight: contentRow.implicitHeight
        RowLayout {
            id: contentRow
            anchors.centerIn: parent
            // Elides the label when the button is narrower than its content
            width: Math.min(implicitWidth, parent.width)
            spacing: 6
            Label {
                font.family: MaterialIcons.fontFamily
                text: homeButton.iconText
                font.pixelSize: 15
                color: homeButton.highlighted ? palette.highlightedText : palette.buttonText
            }
            Label {
                // Hidden without text, so that the spacing does not push an icon-only button's icon off-center
                visible: text !== ""
                text: homeButton.text
                font.pixelSize: 13
                color: homeButton.highlighted ? palette.highlightedText : palette.buttonText
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
        }
    }
    background: Rectangle {
        radius: 5
        // Highlighted: main action, e.g. Compute
        readonly property color baseColor: homeButton.highlighted ? palette.highlight : palette.button
        color: homeButton.hovered ? Qt.lighter(baseColor, 1.08) : baseColor
        border.color: homeButton.highlighted ? palette.highlight : palette.mid
    }
}
