import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import MaterialIcons 2.2
import Utils 1.0

/**
 * Card of a recent project on the homepage: 4:3 thumbnail with the image count, then the project name and the
 * pipeline it was created from with its modification date.
 */

Item {
    id: root

    // Entry of MeshroomApp.recentProjects.projects
    property var project: ({})
    // Index of the card in its view, used to match the thumbnails created by the ThumbnailCache
    property int cardIndex: -1
    property bool loading: false
    readonly property var info: project["info"] || {}
    // The project file is read in a thread: its info is empty until then
    readonly property bool reading: project["reading"] === true
    // FileStatus: MISSING is 0, ERROR is 2
    readonly property bool fileExists: project["status"] !== 0
    readonly property bool readable: project["status"] !== 2

    property url source: project["thumbnail"] && fileExists ? Filepath.stringToUrl(project["thumbnail"]) : ""
    property int retryCount: 0
    property bool thumbnailBusy: false

    signal openRequested()
    signal removeRequested()

    // Modification date: "Today, 10:42", "Yesterday", "Oct 14" or "Oct 14, 2025"
    function dateText(ms) {
        if (!ms)
            return ""
        const date = new Date(ms)
        const today = new Date()
        const days = Math.round((new Date(today.toDateString()) - new Date(date.toDateString())) / 86400000)
        if (days === 0)
            return "Today, " + Qt.formatTime(date, "hh:mm")
        if (days === 1)
            return "Yesterday"
        return Qt.formatDate(date, date.getFullYear() === today.getFullYear() ? "MMM d" : "MMM d, yyyy")
    }

    // Text shown instead of the thumbnail when there is none
    function placeholderText() {
        if (!fileExists)
            return "File not found"
        if (!readable)
            return "Cannot read the file"
        return info["imageCount"] ? "No preview" : "No images yet"
    }

    function updateThumbnail() {
        thumbnail.source = ThumbnailCache.thumbnail(source, cardIndex)
    }

    onSourceChanged: {
        retryCount = 0
        thumbnailBusy = (source != "")
        updateThumbnail()
    }

    // Chip drawn over the thumbnail, with an icon: dark in both palettes
    component Badge: Rectangle {
        id: badge
        property alias text: badgeLabel.text
        property string iconText: ""

        implicitWidth: badgeRow.implicitWidth + 15
        implicitHeight: badgeRow.implicitHeight + 6
        radius: 4
        color: Qt.rgba(0, 0, 0, 0.75)

        RowLayout {
            id: badgeRow
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 7
            anchors.rightMargin: 8
            spacing: 5

            Label {
                font.family: MaterialIcons.fontFamily
                visible: badge.iconText !== ""
                text: badge.iconText
                font.pixelSize: 12
                color: "white"
            }
            Label {
                id: badgeLabel
                Layout.fillWidth: true
                font.pixelSize: 11
                color: "white"
                elide: Text.ElideRight
            }
        }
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
                visible: !preview.hasThumbnail && !root.thumbnailBusy && !root.reading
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
                    text: root.placeholderText()
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }

            BusyIndicator {
                anchors.centerIn: parent
                running: root.thumbnailBusy || root.loading
                visible: running
            }

            // Top left: image count
            Badge {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.margins: 8
                visible: root.info["imageCount"] > 0
                iconText: MaterialIcons.image
                text: root.info["imageCount"] + (root.info["imageCount"] === 1 ? " image" : " images")
            }
        }

        ColumnLayout {
            anchors.top: preview.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            anchors.topMargin: 9
            spacing: 4

            Label {
                Layout.fillWidth: true
                text: Filepath.basename(root.project["path"])
                font.pixelSize: 13
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            RowLayout {
                Layout.fillWidth: true
                // Keeps its height while the file is read, so that the card does not change
                Layout.preferredHeight: 16
                spacing: 6
                Rectangle {
                    implicitWidth: 7
                    implicitHeight: 7
                    radius: 2
                    color: root.project["pipelineColor"] || "transparent"
                    visible: root.project["pipeline"] !== ""
                }
                Label {
                    Layout.fillWidth: true
                    text: [root.project["pipeline"], root.dateText(root.info["modified"])].filter(Boolean).join(" · ")
                    font.pixelSize: 12
                    opacity: 0.6
                    elide: Text.ElideRight
                }
                // Small and faint: the info of the project file is being read
                BusyIndicator {
                    Layout.preferredWidth: 16
                    Layout.preferredHeight: 16
                    padding: 0
                    running: root.reading
                    visible: running
                    opacity: 0.5
                }
            }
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
