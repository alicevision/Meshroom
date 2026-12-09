import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import MaterialIcons 2.2
import Utils 1.0

/**
 * RecordDelegate displays a record of the Data Browser as a thumbnail of its image with a caption,
 * in a grid cell (layoutMode 0) or in a list row (layoutMode 1) with the values of its other fields.
 */

Item {
    id: root

    /// Path of the image of the record ("" if none)
    property string imagePath: ""
    property string caption: ""
    /// Text of the other fields, displayed in list mode
    property string details: ""
    property int cellID: -1
    property bool isCurrentItem: false
    property bool isInMultiSelection: false
    property bool displayThumbnail: true
    property int layoutMode: 0  // 0: grid, 1: list

    readonly property url source: imagePath !== "" ? Filepath.stringToUrl(imagePath) : ""

    signal pressed(var mouse)

    // Internal properties to hold thumbnail source & loading status
    property url thumbnailSource: ""
    property int thumbnailStatus: Image.Null
    property int retryCount: 0

    // Update thumbnail location
    // Can be called from the view when a new thumbnail has been written on disk
    function updateThumbnail() {
        if (!displayThumbnail || root.imagePath === "") {
            root.thumbnailSource = ""
            return
        }
        root.thumbnailSource = ThumbnailCache.thumbnail(root.source, root.cellID)
    }
    onSourceChanged: {
        root.retryCount = 0
        updateThumbnail()
    }
    onDisplayThumbnailChanged: {
        root.retryCount = 0
        updateThumbnail()
    }

    // Periodically retry loading the thumbnail until it is available or max retries is reached.
    // This acts as a safety net in case the thumbnailCreated signal emitted from the background
    // thread is not properly delivered to QML.
    Timer {
        id: retryTimer
        interval: 2000
        repeat: true
        running: root.displayThumbnail
                 && root.imagePath !== ""
                 && root.thumbnailStatus !== Image.Ready
                 && root.thumbnailStatus !== Image.Error
                 && root.retryCount < 15
        onTriggered: {
            root.retryCount++
            updateThumbnail()
        }
    }

    MouseArea {
        id: imageMA
        anchors.fill: parent
        anchors.margins: 6
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onPressed: function(mouse) {
            root.pressed(mouse)
        }

        // Switch from the grid component (column layout) to the list component (row layout)
        Loader {
            anchors.fill: parent
            sourceComponent: root.layoutMode === 0 ? gridDelegate : listDelegate
        }
    }

    Component {
        id: thumbnailComponent
        // Image thumbnail and background
        Rectangle {
            color: Qt.darker(palette.base, 1.15)
            border.color: root.isCurrentItem ? palette.highlight : Qt.darker(palette.highlight)
            border.width: imageMA.containsMouse || root.isCurrentItem || root.isInMultiSelection ? 2 : 0
            Image {
                id: thumbnail
                anchors.fill: parent
                anchors.margins: 4
                source: root.thumbnailSource
                asynchronous: true
                autoTransform: true
                fillMode: Image.PreserveAspectFit
                smooth: false
                cache: false
                onStatusChanged: root.thumbnailStatus = status
            }
            BusyIndicator {
                anchors.centerIn: parent
                running: thumbnail.status === Image.Loading
                         || (thumbnail.status === Image.Null
                             && root.thumbnailSource == ""
                             && retryTimer.running)
            }
            MaterialLabel {
                anchors.centerIn: parent
                visible: thumbnail.status === Image.Error || root.imagePath === ""
                text: MaterialIcons.image_not_supported
                font.pointSize: 20
            }
        }
    }

    Component {
        id: gridDelegate
        ColumnLayout {
            spacing: 0

            Loader {
                Layout.fillHeight: true
                Layout.fillWidth: true
                active: root.displayThumbnail
                visible: active
                sourceComponent: thumbnailComponent
            }

            // Placeholder icon shown when thumbnails are disabled
            Label {
                Layout.fillHeight: true
                Layout.fillWidth: true
                visible: !root.displayThumbnail
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: MaterialIcons.image
                font.family: MaterialIcons.fontFamily
                font.pointSize: 16
                color: palette.mid
            }

            Label {
                Layout.fillWidth: true
                padding: 2
                font.pointSize: 8
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignHCenter
                text: root.caption
                background: Rectangle {
                    color: root.isCurrentItem ? palette.highlight : (root.isInMultiSelection ? Qt.alpha(palette.highlight, 0.5) : "transparent")
                }
            }
        }
    }

    Component {
        id: listDelegate
        RowLayout {
            spacing: 4

            Loader {
                Layout.fillHeight: true
                Layout.preferredWidth: 100
                active: root.displayThumbnail
                visible: active
                sourceComponent: thumbnailComponent
            }

            // Placeholder icon shown when thumbnails are disabled
            Label {
                Layout.fillHeight: true
                visible: !root.displayThumbnail
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: MaterialIcons.image
                font.family: MaterialIcons.fontFamily
                font.pointSize: 14
                color: palette.mid
            }

            // Not a Pane: it would take the mouse presses, and the record would only be selected from its thumbnail
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: root.isCurrentItem ? palette.highlight : (root.isInMultiSelection ? Qt.alpha(palette.highlight, 0.5) : "transparent")

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 0

                    Label {
                        Layout.fillWidth: true
                        font.pointSize: 8
                        font.bold: true
                        elide: Text.ElideMiddle
                        text: root.caption
                    }
                    Label {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        font.pointSize: 8
                        elide: Text.ElideRight
                        wrapMode: Text.Wrap
                        verticalAlignment: Text.AlignTop
                        text: root.details
                    }
                }
            }
        }
    }
}
