import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Qt.labs.platform as Platform

import MaterialIcons 2.2
import Utils 1.0

import "ProjectStatus.js" as ProjectStatus
import "../GraphEditor/AttributeControls" as AttributeControls

/**
 * Side panel of the project selected on the homepage: name, pipeline and path, status, results (thumbnail and the
 * outputs that can be shown in the viewers), graph inputs (the images of each input node, the files read by the first
 * nodes and the GraphInput attributes), graph outputs and the actions to compute it.
 * The project file is shown as read by MeshroomApp.recentProjects until its graph is loaded in the current scene
 * (`graphLoaded`): its inputs can then be edited, and it can be computed or saved under another name.
 * A new project created from a pipeline template has no file yet (empty "path"): it is named in the panel, and saved
 * in the temporary folder when computed.
 * Resizable from its left edge.
 */

Rectangle {
    id: root

    // Entry of MeshroomApp.recentProjects.projects, with an empty "path" for a new project
    property var project: ({})
    readonly property bool isNew: project["path"] === ""
    // Not saved by the user yet: new, or computed in the temporary folder
    readonly property bool unsaved: isNew || project["temporary"] === true
    // Name of a new project, used for its file
    property string newProjectName: ""
    // Whether the graph of the project is loaded in _currentScene, or being loaded
    property bool graphLoaded: false
    property bool graphLoading: false

    readonly property var info: project["info"] || {}
    readonly property bool fileExists: ProjectStatus.fileExists(project)
    readonly property string status: ProjectStatus.status(project)
    readonly property color statusColor: Colors.projectStatusColors[status] || palette.text
    readonly property bool loaded: fileExists && ProjectStatus.readable(project) && project["reading"] !== true
    // The inputs cannot be edited while images are imported
    readonly property bool editable: graphLoaded && !_currentScene.buildingIntrinsics
    readonly property var graph: graphLoaded ? _currentScene.graph : null
    readonly property var graphInputNode: graph ? graph.findGraphIONode("GraphInput") : null
    readonly property var graphOutputNode: graph ? graph.findGraphIONode("GraphOutput") : null
    // Nodes of the loaded graph holding input images (CameraInit, or another node with viewpoints)
    readonly property var imageNodes: graph ? (graph.nodes.count, findImageNodes()) : []
    // Files read by the nodes that depend on no other node, and results that can be shown in the viewers
    readonly property var sourceFiles: graph ? (graph.nodes.count, graph.findSourceFileAttributes()) : []
    readonly property var results: graph ? (graph.nodes.count, graph.findResultAttributes()) : []
    readonly property int imageCount: graphLoaded ? imageNodes.reduce((total, node) => total + node.attribute("viewpoints").value.count, 0)
                                                  : (info["imageFolders"] || []).reduce((total, folder) => total + folder["count"], 0)
    readonly property bool emptyGraph: graph ? graph.nodes.count === 0 : info["totalNodes"] === 0
    // The counts of the project file still match the loaded graph: its inputs were not edited since
    readonly property bool infoUpToDate: !graphLoaded || _currentScene.undoStack.clean
    readonly property string thumbnail: fileExists && project["thumbnail"] ? project["thumbnail"] : ""

    // Colors derived from the panel background, to follow the palette
    readonly property color cardColor: Qt.lighter(color, 1.18)
    readonly property color rowColor: Qt.lighter(color, 1.1)
    readonly property color wellColor: Qt.darker(color, 1.3)
    readonly property color lineColor: Qt.lighter(color, 1.75)
    readonly property string monospace: "Monospace, Consolas, Monaco"

    // Width set by dragging the left edge, reset by double-clicking it
    readonly property real defaultWidth: 400
    property real panelWidth: defaultWidth
    readonly property real minimumWidth: 320
    readonly property real maximumWidth: 720

    signal openRequested()
    signal locateRequested()
    signal removeRequested()
    signal closeRequested()
    // The loaded project has been saved at `path`
    signal savedAs(string path)
    // Show `attribute` (a result of the loaded project) in the viewers of the graph editor
    signal resultOpenRequested(var attribute)
    // Open the loaded project in the graph editor and compute it there: saved before in the temporary folder if new
    signal computeRequested()

    // Called once the project is saved with the Save As dialog
    property var _saveAsCallback: undefined

    color: Qt.darker(palette.window, 1.08)

    // Another project is selected: the name of the previous one is no longer edited
    onProjectChanged: nameField.focus = false

    // Text of an attribute value read from the project file: a connected attribute holds its link "{Node.attribute}"
    function valueText(value) {
        if (value === undefined || value === null || value === "")
            return "—"
        if (typeof value === "string")
            return value.match(/^{.+}$/) ? "← " + value.slice(1, -1) : value
        if (Array.isArray(value))
            return value.length + (value.length === 1 ? " item" : " items")
        if (typeof value === "object")
            return JSON.stringify(value)
        return String(value)
    }

    function findImageNodes() {
        let nodes = []
        for (let i = 0; i < graph.nodes.count; i++) {
            const node = graph.nodes.at(i)
            if (node.hasAttribute("viewpoints"))
                nodes.push(node)
        }
        return nodes
    }

    // The images of an input node by folder, in order of appearance: [{"path", "count", "viewpoints"}]
    function imageFolders(node) {
        const viewpoints = node.attribute("viewpoints").value
        let folders = []
        let byPath = {}
        for (let i = 0; i < viewpoints.count; i++) {
            const viewpoint = viewpoints.at(i)
            const folder = Filepath.dirname(viewpoint.childAttribute("path").value)
            if (!(folder in byPath)) {
                byPath[folder] = { "path": folder, "count": 0, "viewpoints": [] }
                folders.push(byPath[folder])
            }
            byPath[folder]["count"]++
            byPath[folder]["viewpoints"].push(viewpoint)
        }
        return folders
    }

    // Paths of the first `count` images of an input node
    function firstImages(node, count) {
        const viewpoints = node.attribute("viewpoints").value
        let paths = []
        for (let i = 0; i < Math.min(count, viewpoints.count); i++)
            paths.push(viewpoints.at(i).childAttribute("path").value)
        return paths
    }

    // The images of a CameraInit are edited through the current scene: make it the current one first
    function selectCameraInit(node) {
        const index = _currentScene.cameraInits.indexOf(node)
        if (index >= 0)
            _currentScene.cameraInitIndex = index
        return index >= 0
    }

    // Line under the status label: computed nodes, failed node, what is missing to compute
    function statusLine() {
        if (!fileExists)
            return "The project file was moved, renamed or is on a drive that is not connected."
        if (!loaded)
            return project["reading"] === true ? "" : "The project file cannot be read."
        const total = info["totalNodes"] || 0
        const nodes = (info["computedNodes"] || 0) + " of " + total + (total === 1 ? " node computed" : " nodes computed")
        switch (status) {
        case "computed":
            return (total === 1 ? "The node is computed · " : "All " + total + " nodes computed · ") + ProjectStatus.dateText(info["modified"])
        case "scheduled":
            return "Submitted · waiting in the farm queue"
        case "running":
        case "partial":
            return nodes
        case "failed":
            return "Stopped at " + info["failedNode"] + " · " + nodes
        }
        if (emptyGraph)
            return "Nothing to compute yet"
        if (graphLoaded && imageNodes.length > 0 && imageCount === 0)
            return "Waiting for input images"
        return total ? total + (total === 1 ? " node ready to compute" : " nodes ready to compute") : "Ready to compute"
    }

    // Why Compute is disabled, or what it will do: [text, ok]
    function readiness() {
        if (emptyGraph)
            return ["Add nodes in the Graph Editor first", false]
        if (imageNodes.length > 0 && imageCount === 0)
            return ["Add input images to compute", false]
        return ["Ready to compute", true]
    }

    function computeLabel() {
        // The counts read from the project file are outdated once its inputs are edited
        if (infoUpToDate && status === "failed" && info["failedNode"])
            return "Resume from " + info["failedNode"]
        if (infoUpToDate && status === "partial")
            return "Compute remaining " + (info["totalNodes"] - info["computedNodes"]) + " nodes"
        return "Compute"
    }

    // Value of a graph output: the path of a connected output is evaluated on its source node
    function outputValue(attribute) {
        const source = attribute.inputRootLink || attribute
        return source.evalValue
    }

    function openFolder(path) {
        Qt.openUrlExternally(Filepath.stringToUrl(Filepath.isFile(path) ? Filepath.dirname(path) : path))
    }

    // Open the Save As dialog, then call `callback` (optional) once the project is saved
    function promptSaveAs(callback) {
        _saveAsCallback = callback
        initFileDialogFolder(saveAsDialog)
        const name = root.isNew ? root.newProjectName : Filepath.basename(root.project["path"])
        if (name && saveAsDialog.folder.toString())
            saveAsDialog.currentFile = saveAsDialog.folder + "/" + (name.endsWith(".mg") ? name : name + ".mg")
        saveAsDialog.open()
    }

    function compute() {
        if (root.isNew) {
            _currentScene.saveAsTemp(root.newProjectName)
            root.savedAs(_currentScene.graph.filepath)
        }
        root.computeRequested()
    }

    // Submit the loaded project to the farm with `submitter`: the farm may not reach the temporary folder, an unsaved
    // project is saved by the user first
    function submit(submitter) {
        if (root.unsaved) {
            root.promptSaveAs(function() { root.submit(submitter) })
            return
        }
        MeshroomApp.setDefaultSubmitter(submitter)
        _currentScene.submit()
        MeshroomApp.recentProjects.refresh()
    }

    // Uppercase title of a section of the panel, with an optional text on the right
    component PanelSection: ColumnLayout {
        property alias title: sectionTitle.text
        property alias note: sectionNote.text
        Layout.fillWidth: true
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label {
                id: sectionTitle
                Layout.fillWidth: true
                font.pixelSize: 12
                font.weight: Font.DemiBold
                font.capitalization: Font.AllUppercase
                font.letterSpacing: 0.7
                opacity: 0.8
            }
            Label {
                id: sectionNote
                visible: text !== ""
                font.pixelSize: 11
                opacity: 0.6
            }
        }
    }

    // Small flat button with an icon, for the actions of a section or a row
    component IconButton: ToolButton {
        property string tooltip: ""
        implicitWidth: 28
        implicitHeight: 28
        padding: 0
        font.family: MaterialIcons.fontFamily
        font.pixelSize: 15
        ToolTip.visible: hovered && tooltip !== ""
        ToolTip.delay: 500
        ToolTip.text: tooltip
    }

    // Label with its full text in a tooltip when it is elided
    component ElidedLabel: Label {
        id: elidedLabel
        property string tooltip: ""
        elide: Text.ElideMiddle
        MouseArea {
            id: elidedMouseArea
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
        }
        ToolTip.visible: elidedMouseArea.containsMouse && (truncated || tooltip !== "")
        ToolTip.delay: 500
        ToolTip.text: [truncated ? text : "", tooltip].filter(Boolean).join("\n")
    }

    // Row of a label and a value, with the full value in the tooltip
    component ValueRow: RowLayout {
        id: valueRow
        property string label: ""
        property string value: ""
        property string details: ""
        Layout.fillWidth: true
        spacing: 10
        // Label and value share the width 2:3, each elided
        Label {
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            text: valueRow.label
            font.pixelSize: 12
            opacity: 0.7
            elide: Text.ElideRight
        }
        ElidedLabel {
            Layout.fillWidth: true
            Layout.preferredWidth: 3
            horizontalAlignment: Text.AlignRight
            text: valueRow.value
            tooltip: valueRow.details
            font.pixelSize: 12
        }
    }

    // Label and editor of an input attribute of the loaded graph, with the node it belongs to when `showNode`
    component AttributeRow: RowLayout {
        id: attributeRow
        property var attribute
        property bool showNode: false
        readonly property bool isContainer: ["ListAttribute", "GroupAttribute", "AnySet"].indexOf(attribute.type) >= 0
        Layout.fillWidth: true
        spacing: 10
        // Label and editor share the width 2:3
        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            spacing: 0
            ElidedLabel {
                Layout.fillWidth: true
                text: attributeRow.attribute.label
                tooltip: attributeRow.attribute.desc.description
                font.pixelSize: 12
                opacity: 0.8
                elide: Text.ElideRight
            }
            Label {
                visible: attributeRow.showNode
                Layout.fillWidth: true
                text: attributeRow.attribute.node.label
                font.pixelSize: 10
                opacity: 0.5
                elide: Text.ElideRight
            }
        }
        AttributeControls.AttributeValueEditor {
            visible: !attributeRow.isContainer
            active: visible
            Layout.fillWidth: true
            Layout.preferredWidth: 3
            attribute: attributeRow.attribute
            editable: root.editable
        }
        // Lists and groups are edited in the graph editor
        Label {
            visible: attributeRow.isContainer
            Layout.fillWidth: true
            Layout.preferredWidth: 3
            horizontalAlignment: Text.AlignRight
            text: attributeRow.attribute.type === "ListAttribute" ? attributeRow.attribute.value.count
                                                                    + (attributeRow.attribute.value.count === 1 ? " item" : " items") : "…"
            font.pixelSize: 12
        }
    }

    // Images of an input node (`node`), or of the project file when it is not loaded (`folders` only): first images,
    // folders with their counts, and the actions to edit them for a CameraInit
    component ImagesCard: DropArea {
        id: imagesCard
        property var node: null
        property string title: "Images"
        property var folders: node ? (node.attribute("viewpoints").value.count, root.imageFolders(node)) : []
        readonly property var previews: node ? (node.attribute("viewpoints").value.count, root.firstImages(node, 5)) : []
        readonly property int count: folders.reduce((total, folder) => total + folder["count"], 0)
        // The images of a CameraInit are edited through the scene; the other input nodes are shown only
        readonly property bool canEdit: !!node && node.nodeType === "CameraInit" && root.editable

        Layout.fillWidth: true
        implicitHeight: cardColumn.implicitHeight + 24
        // Not disabled, which would grey out the images of the other input nodes
        onEntered: function(drag) { drag.accepted = imagesCard.canEdit }
        onDropped: function(drop) {
            _currentScene.handleFilesUrl(_currentScene.getFilesByTypeFromDrop(drop.urls), imagesCard.node)
        }

        Rectangle {
            anchors.fill: parent
            radius: 6
            color: imagesCard.containsDrag ? Qt.rgba(palette.highlight.r, palette.highlight.g, palette.highlight.b, 0.15) : root.cardColor
            border.width: imagesCard.containsDrag || (imagesCard.count === 0 && imagesCard.canEdit) ? 2 : 1
            border.color: imagesCard.containsDrag ? palette.highlight : root.lineColor
        }

        ColumnLayout {
            id: cardColumn
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 12
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Label {
                    Layout.fillWidth: true
                    text: imagesCard.title
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
                BusyIndicator {
                    Layout.preferredWidth: 16
                    Layout.preferredHeight: 16
                    padding: 0
                    running: imagesCard.canEdit && _currentScene.buildingIntrinsics
                    visible: running
                }
                Label {
                    text: imagesCard.count ? imagesCard.count + (imagesCard.count === 1 ? " image" : " images")
                                             + (imagesCard.folders.length > 1 ? " in " + imagesCard.folders.length + " folders" : "")
                                           : "No image"
                    font.pixelSize: 12
                    opacity: 0.7
                }
            }

            // First images, then the count of the others
            RowLayout {
                visible: imagesCard.previews.length > 0
                spacing: 6
                Repeater {
                    model: imagesCard.previews
                    delegate: Rectangle {
                        id: preview
                        readonly property url source: Filepath.stringToUrl(modelData)
                        implicitWidth: 44
                        implicitHeight: 44
                        radius: 3
                        color: root.wellColor
                        clip: true
                        function updateThumbnail() { previewImage.source = ThumbnailCache.thumbnail(source, -1) }
                        Component.onCompleted: updateThumbnail()
                        Connections {
                            target: ThumbnailCache
                            function onThumbnailCreated(imgSource, callerID) {
                                if (String(imgSource) === String(preview.source))
                                    preview.updateThumbnail()
                            }
                        }
                        Image {
                            id: previewImage
                            anchors.fill: parent
                            asynchronous: true
                            cache: false
                            fillMode: Image.PreserveAspectCrop
                        }
                        ToolTip.visible: previewMouseArea.containsMouse
                        ToolTip.delay: 500
                        ToolTip.text: Filepath.basename(modelData)
                        MouseArea {
                            id: previewMouseArea
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.NoButton
                        }
                    }
                }
                Label {
                    visible: imagesCard.count > imagesCard.previews.length
                    Layout.preferredHeight: 44
                    Layout.minimumWidth: 44
                    leftPadding: 6
                    rightPadding: 6
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    text: "+" + (imagesCard.count - imagesCard.previews.length)
                    font.pixelSize: 12
                    background: Rectangle { radius: 3; color: root.wellColor }
                }
            }

            // Folders
            Rectangle {
                visible: imagesCard.folders.length > 0
                Layout.fillWidth: true
                implicitHeight: foldersColumn.implicitHeight + 4
                radius: 4
                color: root.color
                ColumnLayout {
                    id: foldersColumn
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 0
                    Repeater {
                        model: imagesCard.folders
                        delegate: RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 30
                            Layout.leftMargin: 8
                            Layout.rightMargin: 2
                            spacing: 8
                            Label {
                                font.family: MaterialIcons.fontFamily
                                text: MaterialIcons.folder
                                font.pixelSize: 14
                                opacity: 0.6
                            }
                            ElidedLabel {
                                Layout.fillWidth: true
                                text: modelData["path"]
                                font.family: root.monospace
                                font.pixelSize: 11
                            }
                            Label {
                                text: modelData["count"]
                                font.pixelSize: 11
                                opacity: 0.6
                            }
                            IconButton {
                                visible: imagesCard.canEdit
                                implicitWidth: 24
                                implicitHeight: 24
                                font.pixelSize: 13
                                text: MaterialIcons.close
                                tooltip: "Remove the images of this folder"
                                onClicked: {
                                    if (root.selectCameraInit(imagesCard.node))
                                        _currentScene.removeImages(modelData["viewpoints"])
                                }
                            }
                        }
                    }
                }
            }

            // No image yet
            ColumnLayout {
                visible: imagesCard.count === 0 && imagesCard.canEdit
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 6
                Label {
                    // Compact when the graph has several input nodes
                    visible: root.imageNodes.length === 1
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    font.family: MaterialIcons.fontFamily
                    text: MaterialIcons.add_photo_alternate
                    font.pixelSize: 28
                    color: palette.highlight
                }
                Label {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: "Drop images, folders or a video here"
                    font.pixelSize: 12
                    opacity: 0.8
                }
            }

            RowLayout {
                visible: imagesCard.canEdit
                Layout.alignment: imagesCard.count === 0 ? Qt.AlignHCenter : Qt.AlignRight
                spacing: 6
                HomeButton {
                    implicitHeight: 28
                    iconText: MaterialIcons.add_photo_alternate
                    text: "Add images…"
                    highlighted: imagesCard.count === 0
                    onClicked: {
                        if (root.selectCameraInit(imagesCard.node))
                            addImagesDialog.open()
                    }
                }
                HomeButton {
                    implicitHeight: 28
                    iconText: MaterialIcons.create_new_folder
                    text: "Add folder…"
                    onClicked: {
                        if (root.selectCameraInit(imagesCard.node))
                            addFolderDialog.open()
                    }
                }
                HomeButton {
                    visible: imagesCard.count > 0
                    implicitHeight: 28
                    iconText: MaterialIcons.clear_all
                    text: "Clear"
                    onClicked: {
                        if (root.selectCameraInit(imagesCard.node))
                            _currentScene.removeAllImages()
                    }
                }
            }
        }
    }

    Platform.FileDialog {
        id: addImagesDialog
        title: "Add Images"
        fileMode: Platform.FileDialog.OpenFiles
        onAccepted: _currentScene.importImagesUrls(currentFiles)
    }
    Platform.FolderDialog {
        id: addFolderDialog
        title: "Add a Folder of Images"
        onAccepted: _currentScene.importImagesUrls([currentFolder])
    }
    Platform.FolderDialog {
        id: cacheFolderDialog
        title: "Cache Folder"
        onAccepted: _currentScene.graph.setExplicitCacheDir(Filepath.urlToString(currentFolder))
    }
    Platform.FileDialog {
        id: saveAsDialog
        title: "Save Project As"
        fileMode: Platform.FileDialog.SaveFile
        nameFilters: ["Meshroom Graphs (*.mg)"]
        defaultSuffix: ".mg"
        onAccepted: {
            _currentScene.saveAs(currentFile)
            root.savedAs(_currentScene.graph.filepath)
            const callback = root._saveAsCallback
            root._saveAsCallback = undefined
            if (callback)
                callback()
        }
        onRejected: root._saveAsCallback = undefined
    }

    // Separator on the left edge, dragged to resize the panel
    Rectangle {
        anchors.left: parent.left
        width: 1
        height: parent.height
        color: resizeArea.containsMouse || resizeArea.pressed ? palette.highlight : Qt.darker(palette.window, 1.6)
    }
    MouseArea {
        id: resizeArea
        anchors.left: parent.left
        anchors.leftMargin: -3
        width: 7
        height: parent.height
        z: 1
        hoverEnabled: true
        cursorShape: Qt.SplitHCursor
        property real startX: 0
        property real startWidth: 0
        onPressed: function(mouse) {
            startX = mapToItem(null, mouse.x, 0).x
            startWidth = root.panelWidth
        }
        onPositionChanged: function(mouse) {
            if (!pressed)
                return
            // The panel is on the right: dragging its left edge to the left widens it
            const delta = startX - mapToItem(null, mouse.x, 0).x
            root.panelWidth = Math.max(root.minimumWidth, Math.min(root.maximumWidth, startWidth + delta))
        }
        onDoubleClicked: root.panelWidth = root.defaultWidth
        ToolTip.visible: containsMouse && !pressed
        ToolTip.delay: 1000
        ToolTip.text: "Drag to resize · double-click to reset"
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 1
        spacing: 0

        ScrollView {
            id: scrollView
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

            ColumnLayout {
                x: 20
                width: scrollView.availableWidth - 40
                spacing: 22

                // Header: name, pipeline, path, save as
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 20
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Label {
                                visible: root.isNew
                                text: "Project name"
                                font.pixelSize: 11
                                font.capitalization: Font.AllUppercase
                                font.letterSpacing: 0.7
                                opacity: 0.65
                            }
                            // Name of a new project, without the characters that cannot be in a file name
                            TextField {
                                id: nameField
                                visible: root.isNew
                                Layout.fillWidth: true
                                implicitHeight: 34
                                text: root.newProjectName
                                placeholderText: "Project name"
                                font.pixelSize: 16
                                font.weight: Font.DemiBold
                                validator: RegularExpressionValidator { regularExpression: /[^\\/:*?"<>|]+/ }
                                onTextEdited: root.newProjectName = text
                                onAccepted: focus = false
                            }
                            RowLayout {
                                visible: !root.isNew
                                Layout.fillWidth: true
                                spacing: 8
                                ElidedLabel {
                                    Layout.fillWidth: true
                                    // The loaded project has unsaved changes
                                    text: Filepath.basename(root.project["path"] || "") + (root.graphLoaded && !_currentScene.undoStack.clean ? " *" : "")
                                    font.pixelSize: 18
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                    wrapMode: Text.WrapAnywhere
                                    maximumLineCount: 2
                                }
                                Label {
                                    visible: root.unsaved
                                    text: "Unsaved"
                                    font.pixelSize: 11
                                    leftPadding: 7
                                    rightPadding: 7
                                    topPadding: 3
                                    bottomPadding: 3
                                    background: Rectangle { radius: 4; color: root.cardColor; border.color: root.lineColor }
                                    ToolTip.visible: unsavedMouseArea.containsMouse
                                    ToolTip.delay: 500
                                    ToolTip.text: "In the temporary folder: save it with Save As… to keep it"
                                    MouseArea {
                                        id: unsavedMouseArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        acceptedButtons: Qt.NoButton
                                    }
                                }
                            }
                        }
                        HomeButton {
                            visible: root.graphLoaded
                            Layout.alignment: Qt.AlignBottom
                            implicitHeight: root.isNew ? 34 : 30
                            iconText: MaterialIcons.save_as
                            text: "Save as…"
                            onClicked: root.promptSaveAs()
                        }
                        IconButton {
                            Layout.alignment: Qt.AlignTop
                            implicitWidth: 32
                            implicitHeight: 32
                            text: MaterialIcons.close
                            font.pixelSize: 18
                            tooltip: "Close"
                            onClicked: root.closeRequested()
                        }
                    }

                    // Pipeline chip, path, save as
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Label {
                            visible: (root.project["pipeline"] || "") !== ""
                            text: root.project["pipeline"] || ""
                            font.pixelSize: 12
                            leftPadding: 21
                            rightPadding: 8
                            topPadding: 3
                            bottomPadding: 3
                            background: Rectangle {
                                radius: 4
                                color: root.cardColor
                                border.color: root.lineColor
                                Rectangle {
                                    x: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 7
                                    height: 7
                                    radius: 2
                                    color: root.project["pipelineColor"] || "transparent"
                                }
                            }
                        }
                        ElidedLabel {
                            Layout.fillWidth: true
                            text: root.isNew ? "Not saved yet" : root.project["path"] || ""
                            font.family: root.isNew ? "" : root.monospace
                            font.pixelSize: 12
                            opacity: 0.65
                        }
                        IconButton {
                            visible: !root.isNew
                            text: MaterialIcons.content_copy
                            font.pixelSize: 13
                            tooltip: "Copy Path"
                            onClicked: {
                                Clipboard.clear()
                                Clipboard.setText(root.project["path"])
                            }
                        }
                    }
                }

                // Status: pill and line, progress, error, temporary folder, file missing, graph loading
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: statusColumn.implicitHeight + 24
                    radius: 6
                    color: root.cardColor

                    ColumnLayout {
                        id: statusColumn
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 12
                        spacing: 8

                        Flow {
                            Layout.fillWidth: true
                            spacing: 10
                            // Pill: dot and label, in the status color
                            Label {
                                id: statusPill
                                text: root.project["reading"] === true ? "Reading…" : ProjectStatus.text(root.project)
                                color: root.statusColor
                                font.pixelSize: 12
                                font.weight: Font.DemiBold
                                leftPadding: 22
                                rightPadding: 10
                                topPadding: 3
                                bottomPadding: 3
                                background: Rectangle {
                                    radius: height / 2
                                    color: root.wellColor
                                    Rectangle {
                                        x: 9
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 7
                                        height: 7
                                        radius: 3.5
                                        color: root.status === "partial" ? "transparent" : root.statusColor
                                        border.color: root.statusColor
                                        border.width: 1.5
                                        // Left half filled for the partial status
                                        Rectangle {
                                            visible: root.status === "partial"
                                            width: parent.width / 2
                                            height: parent.height
                                            radius: parent.radius
                                            color: root.statusColor
                                        }
                                        SequentialAnimation on opacity {
                                            running: root.status === "running"
                                            loops: Animation.Infinite
                                            alwaysRunToEnd: true
                                            NumberAnimation { to: 0.3; duration: 600 }
                                            NumberAnimation { to: 1.0; duration: 600 }
                                        }
                                    }
                                }
                            }
                            Label {
                                visible: text !== ""
                                width: Math.min(implicitWidth, statusColumn.width)
                                height: statusPill.height
                                verticalAlignment: Text.AlignVCenter
                                text: root.statusLine()
                                font.pixelSize: 12
                                opacity: 0.75
                                wrapMode: Text.WordWrap
                            }
                        }
                        // Progress
                        Rectangle {
                            visible: root.status === "running" || root.status === "partial"
                            Layout.fillWidth: true
                            implicitHeight: 4
                            radius: 2
                            color: root.wellColor
                            Rectangle {
                                height: parent.height
                                radius: 2
                                width: parent.width * Math.min(1, root.status === "running" ? root.info["progress"] || 0
                                                                   : root.info["computedNodes"] / Math.max(1, root.info["totalNodes"]))
                                color: root.statusColor
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: root.status === "failed" && !!root.info["failedNode"]
                            text: root.info["failedNode"] + " ended with an error. Open the project to read its log, or resume once fixed."
                            font.pixelSize: 12
                            color: Colors.projectStatusColors["failed"]
                            wrapMode: Text.WordWrap
                        }
                        RowLayout {
                            visible: !root.fileExists
                            spacing: 8
                            HomeButton {
                                highlighted: true
                                implicitHeight: 30
                                iconText: MaterialIcons.search
                                text: "Locate…"
                                onClicked: root.locateRequested()
                            }
                            HomeButton {
                                implicitHeight: 30
                                iconText: MaterialIcons.delete_outline
                                text: "Remove from list"
                                onClicked: root.removeRequested()
                            }
                        }
                        RowLayout {
                            visible: root.loaded && root.graphLoading
                            spacing: 8
                            BusyIndicator {
                                Layout.preferredWidth: 18
                                Layout.preferredHeight: 18
                                padding: 0
                                running: root.graphLoading
                            }
                            Label {
                                Layout.fillWidth: true
                                text: "Loading the graph…"
                                font.pixelSize: 12
                                opacity: 0.75
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }

                // Results: the project thumbnail, then the results that can be shown in the viewers
                PanelSection {
                    visible: root.loaded && (root.thumbnail !== "" || root.results.length > 0)
                    title: "Results"
                    note: root.results.length ? root.results.length + (root.results.length === 1 ? " output" : " outputs") : ""

                    Rectangle {
                        visible: root.thumbnail !== "" && thumbnailImage.status !== Image.Error
                        Layout.fillWidth: true
                        implicitHeight: Math.round(width * 9 / 16)
                        radius: 6
                        color: root.wellColor
                        clip: true
                        Image {
                            id: thumbnailImage
                            anchors.fill: parent
                            source: root.thumbnail ? Filepath.stringToUrl(root.thumbnail) : ""
                            sourceSize.width: 720
                            asynchronous: true
                            fillMode: Image.PreserveAspectCrop
                        }
                        BusyIndicator {
                            anchors.centerIn: parent
                            running: thumbnailImage.status === Image.Loading
                            visible: running
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Repeater {
                            model: root.results
                            delegate: Rectangle {
                                id: resultRow
                                readonly property var attribute: modelData
                                readonly property bool computed: attribute.node.isComputed
                                readonly property string path: String(attribute.value || "")
                                Layout.fillWidth: true
                                implicitHeight: 34
                                radius: 4
                                color: resultMouseArea.containsMouse && computed ? Qt.lighter(root.rowColor, 1.15) : root.rowColor
                                MouseArea {
                                    id: resultMouseArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: resultRow.computed ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onClicked: {
                                        if (resultRow.computed)
                                            root.resultOpenRequested(resultRow.attribute)
                                    }
                                    ToolTip.visible: containsMouse
                                    ToolTip.delay: 500
                                    ToolTip.text: resultRow.path + "\n" + (resultRow.computed ? "Click to show it in the " + (resultRow.attribute.is2dDisplayable ? "2D" : "3D") + " viewer"
                                                                                              : "Not computed yet")
                                }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 10
                                    anchors.rightMargin: 4
                                    spacing: 10
                                    opacity: resultRow.computed ? 1.0 : 0.5
                                    Label {
                                        font.family: MaterialIcons.fontFamily
                                        text: resultRow.attribute.is2dDisplayable ? MaterialIcons.image : MaterialIcons.view_in_ar
                                        font.pixelSize: 15
                                        opacity: 0.75
                                    }
                                    Label {
                                        Layout.fillWidth: true
                                        text: Filepath.basename(resultRow.path) || resultRow.attribute.label
                                        font.family: root.monospace
                                        font.pixelSize: 12
                                        elide: Text.ElideMiddle
                                    }
                                    // Node that produces it
                                    Label {
                                        Layout.maximumWidth: resultRow.width * 0.4
                                        text: resultRow.attribute.node.label
                                        font.pixelSize: 11
                                        opacity: 0.65
                                        elide: Text.ElideRight
                                    }
                                    IconButton {
                                        enabled: resultRow.computed && Filepath.exists(resultRow.path)
                                        text: MaterialIcons.folder_open
                                        tooltip: "Open the folder"
                                        onClicked: root.openFolder(resultRow.path)
                                    }
                                }
                            }
                        }
                    }
                }

                // Graph inputs: the images of each input node, the files read by the first nodes, the GraphInput attributes
                PanelSection {
                    visible: root.loaded
                    title: "Graph inputs"

                    Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: {
                            if (root.emptyGraph)
                                return "This graph is empty. Open it in the Graph Editor to add nodes."
                            const hasInputs = root.graphLoaded ? root.imageNodes.length + root.sourceFiles.length + insRepeater.count > 0
                                                               : root.imageCount > 0 || (root.info["graphInputs"] || []).length > 0
                            return hasInputs ? "" : "No graph input."
                        }
                        font.pixelSize: 12
                        opacity: 0.6
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: root.imageNodes
                        delegate: ImagesCard {
                            node: modelData
                            title: {
                                const sequence = modelData.hasAttribute("isSequence") && modelData.attribute("isSequence").value
                                const kind = sequence ? "Image sequence" : "Images"
                                return root.imageNodes.length > 1 ? kind + " · " + modelData.label : kind
                            }
                        }
                    }
                    // Images read from the project file
                    ImagesCard {
                        visible: !root.graphLoaded && root.imageCount > 0
                        folders: root.loaded && !root.graphLoaded ? root.info["imageFolders"] || [] : []
                    }

                    Repeater {
                        model: root.sourceFiles
                        delegate: AttributeRow {
                            attribute: modelData
                            showNode: true
                        }
                    }
                    Repeater {
                        id: insRepeater
                        model: root.graphInputNode ? root.graphInputNode.attribute("ins").value : []
                        delegate: AttributeRow {
                            attribute: object
                        }
                    }
                    // Attributes read from the project file
                    Repeater {
                        model: root.loaded && !root.graphLoaded ? root.info["graphInputs"] : []
                        delegate: ValueRow {
                            label: modelData["label"]
                            value: root.valueText(modelData["value"])
                            details: modelData["type"]
                        }
                    }
                }

                // Graph outputs: the folder of the produced files, then the attributes of the GraphOutput node
                PanelSection {
                    visible: root.loaded
                    Layout.bottomMargin: 20
                    title: "Graph outputs"

                    // The nodes write their files in the cache folder: next to the project by default, or chosen for a new one
                    RowLayout {
                        visible: root.graphLoaded
                        Layout.fillWidth: true
                        spacing: 6
                        ValueRow {
                            label: "Cache folder"
                            value: _currentScene.graph.cacheDir || "Next to the project, once saved"
                            details: _currentScene.graph.hasExplicitCacheDir ? "" : "Default cache folder"
                        }
                        IconButton {
                            visible: root.isNew
                            text: MaterialIcons.drive_folder_upload
                            tooltip: "Choose the cache folder…"
                            onClicked: {
                                if (_currentScene.graph.cacheDir)
                                    cacheFolderDialog.folder = Filepath.stringToUrl(_currentScene.graph.cacheDir)
                                cacheFolderDialog.open()
                            }
                        }
                        IconButton {
                            visible: root.isNew && _currentScene.graph.hasExplicitCacheDir
                            text: MaterialIcons.settings_backup_restore
                            tooltip: "Restore the default cache folder, next to the project"
                            onClicked: _currentScene.graph.setDefaultCacheDir()
                        }
                        IconButton {
                            visible: !root.isNew
                            enabled: Filepath.exists(_currentScene.graph.cacheDir)
                            text: MaterialIcons.folder_open
                            tooltip: "Open the folder"
                            onClicked: Qt.openUrlExternally(Filepath.stringToUrl(_currentScene.graph.cacheDir))
                        }
                    }
                    Repeater {
                        model: root.graphOutputNode ? root.graphOutputNode.attribute("outs").value : []
                        delegate: ValueRow {
                            label: object.label
                            value: String(root.outputValue(object) || "")
                            details: object.inputRootLink ? "From " + object.inputRootLink.node.label : ""
                        }
                    }
                    Repeater {
                        model: root.loaded && !root.graphLoaded ? root.info["graphOutputs"] : []
                        delegate: ValueRow {
                            label: modelData["label"]
                            value: root.valueText(modelData["value"])
                            details: modelData["type"]
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.lineColor; opacity: 0.6 }

        // Footer: compute in the graph editor, submit to the farm, open in the graph editor; what Compute needs under them
        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                HomeButton {
                    visible: root.graphLoaded
                    Layout.fillWidth: true
                    implicitHeight: 36
                    // Not while it is computed on the farm or by another Meshroom
                    enabled: !_currentScene.computing && !_currentScene.buildingIntrinsics && root.readiness()[1]
                    highlighted: true
                    iconText: MaterialIcons.play_arrow
                    text: root.computeLabel()
                    onClicked: root.compute()
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "Open the project and compute it on this machine"
                }
                HomeButton {
                    id: submitButton
                    readonly property var submitters: MeshroomApp.submittersListModel
                    visible: root.graphLoaded && submitters.length > 0
                    implicitHeight: 36
                    enabled: !_currentScene.computing && !_currentScene.buildingIntrinsics && root.readiness()[1]
                    iconText: MaterialIcons.upload
                    text: "Submit"
                    // One submitter: submitted directly, several: picked in a menu
                    onClicked: {
                        if (submitters.length === 1)
                            root.submit(submitters[0]["name"])
                        else
                            submitMenu.popup(submitButton, 0, submitButton.height)
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: submitters.length === 1 ? "Submit to " + submitters[0]["name"] : "Submit to a render farm"
                    Menu {
                        id: submitMenu
                        Repeater {
                            model: submitButton.submitters
                            delegate: MenuItem {
                                text: modelData["name"]
                                font.bold: modelData["isDefault"]
                                onTriggered: root.submit(modelData["name"])
                            }
                        }
                    }
                }
                HomeButton {
                    enabled: root.fileExists
                    implicitHeight: 36
                    iconText: MaterialIcons.account_tree
                    text: root.isNew ? "Open pipeline" : "Open project"
                    onClicked: root.openRequested()
                }
            }
            RowLayout {
                visible: root.graphLoaded && !_currentScene.computing
                spacing: 6
                Label {
                    font.family: MaterialIcons.fontFamily
                    text: root.readiness()[1] ? MaterialIcons.check_circle_outline : MaterialIcons.error_outline
                    font.pixelSize: 14
                    color: root.readiness()[1] ? Colors.projectStatusColors["computed"] : Colors.projectStatusColors["running"]
                }
                Label {
                    Layout.fillWidth: true
                    text: root.readiness()[0]
                    font.pixelSize: 12
                    opacity: 0.8
                    wrapMode: Text.WordWrap
                }
            }
        }
    }
}
