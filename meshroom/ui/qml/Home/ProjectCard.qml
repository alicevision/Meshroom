import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import MaterialIcons 2.2
import Utils 1.0

/**
 * Card of a recent project on the homepage: 4:3 thumbnail, then the project name.
 */

Item {
    id: root

    // Entry of MeshroomApp.recentProjectFiles
    property var project: ({})
    // Index of the card in its view, used to match the thumbnails created by the ThumbnailCache
    property int cardIndex: -1
    property bool loading: false
    // FileStatus.MISSING is 0 (loose comparison: the status can also be a boolean)
    readonly property bool fileExists: project["status"] != 0

    property url source: project["thumbnail"] && fileExists ? Filepath.stringToUrl(project["thumbnail"]) : ""
    property int retryCount: 0
    property bool thumbnailBusy: false

    signal openRequested()
    signal removeRequested()

    function updateThumbnail() {
        thumbnail.source = ThumbnailCache.thumbnail(source, cardIndex)
    }

    onSourceChanged: {
        retryCount = 0
        thumbnailBusy = (source != "")
        updateThumbnail()
    }

    // Periodically retry loading the thumbnail until it is available or max retries is reached
    Timer {
        interval: 2000
        repeat: true
        running: root.visible && root.source != ""
                 && thumbnail.status !== Image.Ready
                 && thumbnail.status !== Image.Error
                 && root.retryCount < 15
        onTriggered: {
            root.retryCount++
            if (root.retryCount >= 15)
                root.thumbnailBusy = false
            else
                root.updateThumbnail()
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: 6
        color: mouseArea.containsMouse ? Qt.lighter(palette.button, 1.25) : palette.button
        // Text color at low opacity so that the hover border shows in both themes
        border.color: root.loading ? palette.highlight : mouseArea.containsMouse ? Qt.rgba(palette.text.r, palette.text.g, palette.text.b, 0.45) : palette.mid
        border.width: root.loading ? 2 : 1
        opacity: root.fileExists ? 1.0 : 0.6
        clip: true

        // Thumbnail
        Rectangle {
            id: preview
            x: 1
            y: 1
            width: parent.width - 2
            height: Math.round(width * 3 / 4)
            color: palette.base

            readonly property bool hasThumbnail: root.source != "" && thumbnail.status === Image.Ready

            Image {
                id: thumbnail
                anchors.fill: parent
                visible: preview.hasThumbnail
                cache: false
                asynchronous: true
                fillMode: Image.PreserveAspectCrop
                onStatusChanged: {
                    if (status === Image.Ready || status === Image.Error)
                        root.thumbnailBusy = false
                }
            }

            // Placeholder when there is no thumbnail to show
            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 24
                visible: !preview.hasThumbnail && !root.thumbnailBusy
                spacing: 10
                opacity: 0.6
                Label {
                    font.family: MaterialIcons.fontFamily
                    Layout.alignment: Qt.AlignHCenter
                    // The thumbnail could not be created (e.g. missing or unsupported image)
                    text: root.source != "" ? MaterialIcons.image_not_supported : MaterialIcons.description
                    font.pixelSize: 30
                }
                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: root.fileExists ? "No preview" : "File not found"
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }

            BusyIndicator {
                anchors.centerIn: parent
                running: root.thumbnailBusy || root.loading
                visible: running
            }
        }

        Label {
            anchors.top: preview.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 9
            text: Filepath.basename(root.project["path"])
            font.pixelSize: 13
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
    }

    MouseArea {
        id: mouseArea
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        hoverEnabled: true
        cursorShape: root.fileExists ? Qt.PointingHandCursor : Qt.ArrowCursor

        ToolTip.visible: containsMouse
        ToolTip.delay: 500
        ToolTip.text: root.fileExists ? root.project["path"] : root.project["path"] + " — not found"

        onClicked: function(mouse) {
            if (mouse.button === Qt.RightButton) {
                contextMenu.popup()
                return
            }
            if (root.fileExists)
                root.openRequested()
        }
    }

    Menu {
        id: contextMenu

        MenuItem {
            enabled: root.fileExists
            text: "Open"
            onTriggered: root.openRequested()
        }
        MenuItem {
            text: "Copy Path"
            onTriggered: {
                Clipboard.clear()
                Clipboard.setText(root.project["path"])
            }
        }
        MenuItem {
            text: "Remove from List"
            onTriggered: root.removeRequested()
        }
    }
}
