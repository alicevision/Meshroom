import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Utils 1.0
import MaterialIcons 2.2
import Controls 1.0

Page {
    id: root

    property bool isLoading: false
    // Path of the pipeline being loaded ("" for an empty project), undefined when none
    property var loadingPipeline: undefined
    property bool pipelinesExpanded: true

    // Bordered button with an icon and a label: "Empty project", "Open..."
    component HomeButton: Button {
        id: homeButton
        property string iconText: ""
        implicitHeight: 32
        leftPadding: 12
        rightPadding: 12
        hoverEnabled: true
        contentItem: RowLayout {
            spacing: 6
            Label {
                font.family: MaterialIcons.fontFamily
                text: homeButton.iconText
                font.pixelSize: 15
            }
            Label {
                text: homeButton.text
                font.pixelSize: 13
            }
        }
        background: Rectangle {
            radius: 5
            color: homeButton.hovered ? Qt.lighter(palette.button, 1.08) : palette.button
            border.color: palette.mid
        }
    }

    // Title of a section, with a text after it (e.g. the number of items)
    component SectionTitle: RowLayout {
        property alias text: titleLabel.text
        property alias details: detailsLabel.text
        spacing: 8
        Label {
            id: titleLabel
            font.pixelSize: 16
            font.weight: Font.DemiBold
        }
        Label {
            id: detailsLabel
            Layout.alignment: Qt.AlignBaseline
            font.pixelSize: 12
            opacity: 0.6
        }
    }

    // Schedule an action to run after the current frame has been rendered and
    // displayed, so that visual feedback (highlight, spinner) is visible before
    // the UI thread is blocked by a heavy synchronous operation.
    // Uses _window (the ApplicationWindow id from main.qml) since root.window
    // is not reliably available for Page items inside a StackView.
    function executeAfterFrameRendered(action, params = undefined) {
        function onFrame() {
            _window.frameSwapped.disconnect(onFrame)
            if (params === undefined)
                action()
            else
                action(params)
        }
        _window.frameSwapped.connect(onFrame)
    }

    function openProject(path) {
        mainStack.push("Application.qml")
        if (_currentScene.load(path)) {
            MeshroomApp.addRecentProjectFile(path)
        } else {
            root.isLoading = false
            projectsGrid.loadingIndex = -1
        }
    }

    // Create a project from the pipeline template at `path`, an empty project if `path` is empty
    function newProject(path) {
        root.isLoading = true
        root.loadingPipeline = path
        root.executeAfterFrameRendered(function() {
            mainStack.push("Application.qml")
            _currentScene.new(path)
        })
    }

    function openProjectAt(index, path) {
        if (root.isLoading)
            return
        root.isLoading = true
        projectsGrid.loadingIndex = index
        root.executeAfterFrameRendered(openProject, path)
    }

    onVisibleChanged: {
        logo.playing = false
        if (visible) {
            logo.playing = true
            isLoading = false
            loadingPipeline = undefined
            projectsGrid.loadingIndex = -1
        }
    }

    background: Rectangle { color: palette.window }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Sidebar: logo and version, links, sponsors
        Rectangle {
            // Fixed width: the layout must not shrink it when the window is resized
            Layout.preferredWidth: 220
            Layout.minimumWidth: 220
            Layout.maximumWidth: 220
            Layout.fillHeight: true
            color: Qt.darker(palette.window, 1.15)

            Rectangle {
                anchors.right: parent.right
                width: 1
                height: parent.height
                color: Qt.darker(palette.window, 1.6)
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.rightMargin: 1
                spacing: 0

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 18 + logo.contentHeight + 6 + versionLabel.implicitHeight + 16
                    color: Colors.meshroomBlue
                    clip: true

                    // The logo and name fill the box (634, 261)-(1284, 806) of the 1920x900 animation:
                    // scale the animation for the box to be 160 px wide, and crop around it
                    AnimatedImage {
                        id: logo
                        readonly property real scale_: 160 / 650
                        readonly property real contentHeight: 545 * scale_
                        width: 1920 * scale_
                        height: 900 * scale_
                        x: parent.width / 2 - 959 * scale_
                        y: 18 - 261 * scale_
                        smooth: true
                        source: "../img/meshroom-anim-once.gif"
                    }
                    Label {
                        id: versionLabel
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: 16
                        anchors.horizontalCenter: parent.horizontalCenter
                        // Without the build details (e.g. the branch)
                        text: Qt.application.version.split(" ")[0]
                        font.pixelSize: 12
                        color: "white"
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 12
                    Layout.rightMargin: 12
                    Layout.topMargin: 14
                    spacing: 2

                    Repeater {
                        model: [
                            { "label": "Manual", "url": "https://meshroom-manual.readthedocs.io" },
                            { "label": "Release Notes", "url": "https://github.com/alicevision/Meshroom/blob/develop/CHANGES.md" },
                            { "label": "Website", "url": "https://alicevision.org" }
                        ]

                        delegate: ItemDelegate {
                            id: linkDelegate
                            Layout.fillWidth: true
                            implicitHeight: 36
                            leftPadding: 10
                            hoverEnabled: true
                            onClicked: Qt.openUrlExternally(modelData.url)

                            contentItem: RowLayout {
                                spacing: 10
                                Label {
                                    font.family: MaterialIcons.fontFamily
                                    text: MaterialIcons.open_in_new
                                    font.pixelSize: 15
                                }
                                Label {
                                    Layout.fillWidth: true
                                    text: modelData.label
                                    font.pixelSize: 15
                                }
                            }
                            background: Rectangle {
                                radius: 5
                                color: linkDelegate.hovered ? palette.window : "transparent"
                            }
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                ColumnLayout {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 18
                    Layout.bottomMargin: 20
                    spacing: 10

                    Label {
                        Layout.alignment: Qt.AlignHCenter
                        text: "Sponsors"
                        font.pixelSize: 12
                        opacity: 0.6
                    }

                    Repeater {
                        model: [
                            [
                                { "image": "MPC.png", "url": "https://www.mpcvfx.com/", "name": "MPC - Moving Picture Company" },
                                { "image": "MILL.png", "url": "https://www.themill.com/", "name": "The Mill" },
                                { "image": "MIKROS.png", "url": "https://www.mikrosanimation.com/", "name": "Mikros Animation" }
                            ],
                            [
                                { "image": "logo_IRIT.png", "url": "https://www.irit.fr/en/departement/dep-hpc-simulation-optimization/reva-team", "name": "IRIT - Institut de Recherche en Informatique de Toulouse" },
                                { "image": "logo_CTU.png", "url": "http://aag.ciirc.cvut.cz", "name": "CTU - Czech Technical University in Prague" },
                                { "image": "logo_uio.png", "url": "https://www.mn.uio.no/ifi/english/about/organisation/dis", "name": "UiO - University of Oslo" },
                                { "image": "logo_enpc.png", "url": "https://imagine-lab.enpc.fr", "name": "ENPC - Ecole des Ponts ParisTech" }
                            ]
                        ]

                        delegate: Row {
                            Layout.alignment: Qt.AlignHCenter
                            spacing: 14

                            Repeater {
                                model: modelData

                                delegate: Image {
                                    source: "../img/" + modelData.image

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        hoverEnabled: true
                                        onClicked: Qt.openUrlExternally(modelData.url)
                                        ToolTip.visible: containsMouse
                                        ToolTip.text: modelData.name
                                    }
                                }
                            }
                        }
                    }

                    ItemDelegate {
                        id: supportButton
                        Layout.alignment: Qt.AlignHCenter
                        implicitHeight: 32
                        hoverEnabled: true
                        onClicked: Qt.openUrlExternally("https://alicevision.org/association/#donate")

                        contentItem: RowLayout {
                            spacing: 6
                            opacity: supportButton.hovered ? 1.0 : 0.7
                            Label {
                                font.family: MaterialIcons.fontFamily
                                text: MaterialIcons.favorite
                                font.pixelSize: 14
                            }
                            Label {
                                text: "Support AliceVision"
                                font.pixelSize: 12
                            }
                        }
                        background: Item {}
                    }
                }
            }
        }

        ScrollView {
            id: mainView
            Layout.fillWidth: true
            Layout.fillHeight: true
            leftPadding: 32
            rightPadding: 32
            topPadding: 22
            bottomPadding: 48
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ColumnLayout {
                width: mainView.availableWidth
                spacing: 28

                // New project: pipelines by category, collapsible, and empty project
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 14

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        // Chevron toggling the list of pipelines
                        ItemDelegate {
                            id: pipelinesToggle
                            Layout.leftMargin: -6
                            implicitHeight: 32
                            leftPadding: 4
                            rightPadding: 4
                            hoverEnabled: true
                            onClicked: root.pipelinesExpanded = !root.pipelinesExpanded
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: root.pipelinesExpanded ? "Hide the pipelines" : "Show the pipelines"

                            contentItem: Label {
                                font.family: MaterialIcons.fontFamily
                                text: MaterialIcons.chevron_right
                                font.pixelSize: 18
                                rotation: root.pipelinesExpanded ? 90 : 0
                                Behavior on rotation { NumberAnimation { duration: 150 } }
                            }
                            background: Rectangle {
                                radius: 4
                                color: pipelinesToggle.hovered ? palette.button : "transparent"
                            }
                        }
                        SectionTitle {
                            text: "New project"
                            details: pipelinesListView.count + (pipelinesListView.count === 1 ? " pipeline" : " pipelines")
                        }
                        Item { Layout.fillWidth: true }
                        BusyIndicator {
                            Layout.preferredWidth: 24
                            Layout.preferredHeight: 24
                            running: root.loadingPipeline === ""
                            visible: running
                        }
                        HomeButton {
                            iconText: MaterialIcons.add
                            text: "Empty project"
                            enabled: !root.isLoading
                            onClicked: root.newProject("")
                        }
                    }

                    ListView {
                        id: pipelinesListView
                        Layout.fillWidth: true
                        // The list grows with its content: the page scrolls, not the list
                        Layout.preferredHeight: contentHeight
                        interactive: false
                        visible: root.pipelinesExpanded

                        model: MeshroomApp.pipelineTemplates.templates

                        delegate: Button {
                            id: pipelineDelegate
                            readonly property bool loading: root.loadingPipeline === modelData["path"]
                            padding: 10
                            width: pipelinesListView.width
                            enabled: !root.isLoading || loading
                            opacity: (!root.isLoading || loading) ? 1.0 : 0.4

                            contentItem: RowLayout {
                                Label {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    text: modelData["name"]
                                }
                                BusyIndicator {
                                    Layout.preferredWidth: 24
                                    Layout.preferredHeight: 24
                                    running: pipelineDelegate.loading
                                    visible: running
                                }
                            }

                            // Highlight overlay shown when this pipeline is being loaded
                            Rectangle {
                                anchors.fill: parent
                                color: "transparent"
                                border.color: palette.highlight
                                border.width: 2
                                visible: pipelineDelegate.loading
                            }

                            onClicked: root.newProject(modelData["path"])
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 16

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12

                        SectionTitle {
                            text: "Projects"
                            details: MeshroomApp.recentProjectFiles.length + " total"
                        }

                        Item { Layout.fillWidth: true }

                        HomeButton {
                            iconText: MaterialIcons.folder_open
                            text: "Open…"
                            enabled: !root.isLoading
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: "Open a .mg project"
                            onClicked: {
                                initFileDialogFolder(openFileDialog)
                                openFileDialog.open()
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        visible: projectsGrid.count === 0
                        implicitHeight: emptyProjectsLabel.implicitHeight + 80
                        radius: 6
                        color: "transparent"
                        border.color: palette.mid

                        Label {
                            id: emptyProjectsLabel
                            anchors.centerIn: parent
                            text: "No recent project."
                            font.pixelSize: 13
                            opacity: 0.6
                        }
                    }

                    GridView {
                        id: projectsGrid
                        Layout.fillWidth: true
                        // The grid grows with its content: the page scrolls, not the grid
                        Layout.preferredHeight: contentHeight
                        interactive: false

                        property int loadingIndex: -1

                        cellWidth: 195
                        cellHeight: cellWidth

                        model: {
                            // Request latest thumbnail paths
                            if (mainStack.currentItem instanceof Homepage)
                                MeshroomApp.updateRecentProjectFilesThumbnails()
                            return MeshroomApp.recentProjectFiles
                        }

                        // Update grid item when corresponding thumbnail is computed
                        Connections {
                            target: ThumbnailCache
                            function onThumbnailCreated(imgSource, callerID) {
                                let item = projectsGrid.itemAtIndex(callerID);  // item is an Image
                                if (item && item.source === imgSource) {
                                    item.updateThumbnail()
                                    return
                                }
                                // fallback in case the Image cellID changed
                                for (let idx = 0; idx < projectsGrid.count; idx++) {
                                    item = projectsGrid.itemAtIndex(idx)
                                    if (item && item.source === imgSource) {
                                        item.updateThumbnail()
                                    }
                                }
                            }
                        }

                        delegate: Column {
                            id: projectContent

                            width: projectsGrid.cellWidth
                            height: projectsGrid.cellHeight
                            opacity: (!root.isLoading || index === projectsGrid.loadingIndex) ? 1.0 : 0.4

                            property var source: modelData["thumbnail"] ? Filepath.stringToUrl(modelData["thumbnail"]) : ""
                            property int retryCount: 0
                            property bool thumbnailBusy: false

                            function updateThumbnail() {
                                thumbnail.source = ThumbnailCache.thumbnail(source, index)
                            }

                            onSourceChanged: {
                                retryCount = 0
                                thumbnailBusy = (source != "")
                                updateThumbnail()
                            }

                            // Periodically retry loading the thumbnail until it is available or max retries is reached.
                            Timer {
                                id: retryTimer
                                interval: 2000
                                repeat: true
                                running: projectsGrid.visible
                                         && projectContent.source != ""
                                         && thumbnail.status !== Image.Ready
                                         && thumbnail.status !== Image.Error
                                         && projectContent.retryCount < 15
                                onTriggered: {
                                    projectContent.retryCount++
                                    if (projectContent.retryCount >= 15) {
                                        projectContent.thumbnailBusy = false
                                    } else {
                                        projectContent.updateThumbnail()
                                    }
                                }
                            }

                            Button {
                                id: projectDelegate
                                height: projectsGrid.cellHeight * 0.95 - project.height
                                width: projectsGrid.cellWidth * 0.9

                                // Handle case where the file is missing
                                property bool fileExists: modelData["status"] != 0
                                opacity: fileExists ? 1.0 : 0.3

                                ToolTip.visible: hovered
                                ToolTip.text: modelData["path"]

                                font.family: MaterialIcons.fontFamily
                                font.pointSize: 24

                                text: {
                                    // The thumbnail exists but is empty, which means there was an error when generating it (e.g. missing file, unsupported format, etc.)
                                    if (modelData["thumbnail"] && thumbnail.status === Image.Error)
                                        return MaterialIcons.image_not_supported
                                    // The thumbnail exists and is valid, no need to display an icon
                                    if (modelData["thumbnail"])
                                        return ""
                                    // There is no image in the file, so no thumbnail to display
                                    return MaterialIcons.description
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    hoverEnabled: true

                                    onClicked: function(mouse) {
                                        if (root.isLoading)
                                            return
                                        if (mouse.button === Qt.RightButton) {
                                            projectContextMenu.x = mouse.x
                                            projectContextMenu.y = mouse.y
                                            projectContextMenu.open()
                                            return
                                        }
                                        root.openProjectAt(index, modelData["path"])
                                    }
                                }

                                Menu {
                                    id: projectContextMenu

                                    MenuItem {
                                        enabled: projectDelegate.fileExists && !root.isLoading
                                        text: "Open"
                                        onTriggered: root.openProjectAt(index, modelData["path"])
                                    }

                                    MenuItem {
                                        text: "Copy Path"
                                        onTriggered: {
                                            Clipboard.clear()
                                            Clipboard.setText(modelData["path"])
                                        }
                                    }

                                    MenuItem {
                                        text: "Delete"
                                        onTriggered: {
                                            MeshroomApp.removeRecentProjectFile(modelData["path"])
                                        }
                                    }
                                }

                                Image {
                                    id: thumbnail
                                    visible: modelData["thumbnail"]
                                    cache: false
                                    asynchronous: true

                                    fillMode: Image.PreserveAspectCrop

                                    width: projectDelegate.width
                                    height: projectDelegate.height

                                    onStatusChanged: {
                                        if (status === Image.Ready || status === Image.Error) {
                                            projectContent.thumbnailBusy = false
                                        }
                                    }
                                }

                                BusyIndicator {
                                    anchors.centerIn: parent
                                    running: (projectsGrid.visible && projectContent.thumbnailBusy) || (root.isLoading && index === projectsGrid.loadingIndex)
                                    visible: running
                                }

                                // Highlight overlay shown when this project is being loaded
                                Rectangle {
                                    anchors.fill: parent
                                    color: "transparent"
                                    border.color: palette.highlight
                                    border.width: 2
                                    visible: root.isLoading && index === projectsGrid.loadingIndex
                                }
                            }
                            Label {
                                id: project
                                anchors.horizontalCenter: projectDelegate.horizontalCenter
                                horizontalAlignment: Text.AlignHCenter
                                width: projectDelegate.width
                                elide: Text.ElideMiddle
                                text: Filepath.basename(modelData["path"])
                                maximumLineCount: 1
                                font.pointSize: 10
                            }
                        }
                    }
                }
            }
        }
    }
}
