import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import MaterialIcons 2.2

/**
 * A custom GroupBox with predefined header that can be hidden and expanded.
 */
GroupBox {
    id: root

    title: ""
    property int sidePadding: 6
    property alias labelBackground: labelBg
    property alias toolBarContent: toolBar.data
    property bool expanded: false

    padding: 2
    leftPadding: sidePadding
    rightPadding: sidePadding
    topPadding: label.height + padding
    background: Item {}

    MouseArea {
        parent: paneLabel
        anchors.fill: parent
        onClicked: function(mouse) {
            root.expanded = !root.expanded
        }
    }

    label: Pane {
        id: paneLabel
        padding: 2
        width: root.width

        background: Rectangle {
            id: labelBg
            color: palette.window
            opacity: 0.8
        }

        RowLayout {
            width: parent.width
            Label {
                text: root.title
                Layout.fillWidth: true
                elide: Text.ElideRight
                padding: 3
                font.bold: true
                font.pointSize: 8
            }
            RowLayout {
                id: toolBar
                height: parent.height

                MaterialToolButton {
                    ToolTip.text: root.expanded ? "Expand Less" : "Expand More"
                    text: root.expanded ? MaterialIcons.expand_less : MaterialIcons.expand_more
                    font.pointSize: 10
                    implicitHeight: parent.height
                    onClicked: root.expanded = !root.expanded
                }
            }
        }
    }
}
