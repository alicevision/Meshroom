import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Qt.labs.platform as Platform

import Controls 1.0
import MaterialIcons 2.2
import Utils 1.0

import "ProjectStatus.js" as ProjectStatus
import "../GraphEditor/AttributeControls" as AttributeControls

/**
 * Side panel of the project selected on the homepage: name, pipeline and path, status, inputs (the images of the
 * CameraInit nodes and the GraphInput attributes), outputs (the GraphOutput attributes, with an eye for the ones the
 * viewers can display), the image clicked in the inputs, and the actions to save and compute it.
 * A saved project, or a pipeline template for a new project (empty "path"), is shown from its file data ("info", see
 * projectInfo.readProjectInfo) without building its graph: the homepage loads it in the current scene only for the
 * actions that need it (`graphRequested`). Once loaded (`graphLoaded`), the panel shows and edits the graph itself.
 * A new project is saved in the temporary folder when computed.
 * Resizable from its left edge.
 */

Rectangle {
    id: root

    // Entry of MeshroomApp.recentProjects.projects, with an empty "path" for a new project
    property var project: ({})
    readonly property bool isNew: project["path"] === ""
    // Not saved by the user yet: new, or computed in the temporary folder
    readonly property bool unsaved: isNew || project["temporary"] === true || modified
    // Name of a new project, used for its file
    property string newProjectName: ""
    // Whether the graph of the project is loaded in _currentScene, or being loaded
    property bool graphLoaded: false
    property bool graphLoading: false
    // Modified since it was loaded in the current scene
    readonly property bool modified: graphLoaded && !_currentScene.undoStack.clean

    readonly property var info: project["info"] || {}
    readonly property bool fileExists: ProjectStatus.fileExists(project)
    readonly property string status: ProjectStatus.status(project)
    readonly property color statusColor: Colors.projectStatusColors[status] || palette.text
    readonly property bool loaded: fileExists && ProjectStatus.readable(project) && project["reading"] !== true
    // Actions can be started: they load the graph first if needed. Not while images are imported
    readonly property bool actionable: loaded && !graphLoading && !_currentScene.buildingIntrinsics
    // The inputs can be edited in place once the graph is loaded
    readonly property bool editable: graphLoaded && actionable
    readonly property var graph: graphLoaded ? _currentScene.graph : null
    readonly property var graphInputNode: graph ? graph.findGraphIONode("GraphInput") : null
    readonly property var graphOutputNode: graph ? graph.findGraphIONode("GraphOutput") : null
    // The CameraInit nodes holding the input images: of the loaded graph, or read from the file
    readonly property var imageNodes: graph ? (graph.nodes.count, findCameraInits()) : info["imageNodes"] || []
    readonly property int imageCount: graph ? imageNodes.reduce((total, node) => total + node.attribute("viewpoints").value.count, 0)
                                            : info["imageCount"] || 0
    readonly property bool emptyGraph: graph ? graph.nodes.count === 0 : info["nodeCount"] === 0
    // Cache folder when it is not the default one, "" otherwise
    readonly property string explicitCacheDir: graph ? (graph.hasExplicitCacheDir ? graph.cacheDir : "") : info["explicitCacheDir"] || ""
    // Name of the submitter used by Submit, picked with its arrow
    property string submitterName: (MeshroomApp.submittersListModel.find(s => s["isDefault"]) || {})["name"] || ""
    // Computed elsewhere: cannot be computed or submitted again from here
    readonly property bool busy: status === "running" || status === "scheduled"
    // Input image shown under the outputs, "" when none
    property string previewImage: ""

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
    // The project has been saved at `path`
    signal savedAs(string path)
    // Show the GraphOutput attribute `name` in the viewers of the graph editor
    signal outputOpenRequested(string name)
    // Open the project in the graph editor and compute it there: saved before in the temporary folder if new
    signal computeRequested()
    // Call `action` once the graph of the saved project is loaded in the current scene
    signal graphRequested(var action)

    // Called once the project is saved with the Save As dialog
    property var _saveAsCallback: undefined

    color: Qt.darker(palette.window, 1.08)

    // Another project is selected: the name of the previous one is no longer edited
    onProjectChanged: {
        nameField.focus = false
        previewImage = ""
    }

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

    function findCameraInits() {
        let nodes = []
        for (let i = 0; i < graph.nodes.count; i++) {
            const node = graph.nodes.at(i)
            if (node.nodeType === "CameraInit")
                nodes.push(node)
        }
        return nodes
    }

    // Call `action` once the graph is loaded in the current scene
    function withGraph(action) {
        if (root.graphLoaded)
            action()
        else
            root.graphRequested(action)
    }

    // Load the graph if needed, make the CameraInit `nodeName` the current one of the scene (its images are edited
    // through it), then call `action` with it
    function withCameraInit(nodeName, action) {
        root.withGraph(function() {
            const node = _currentScene.graph.nodes.get(nodeName)
            const index = node ? _currentScene.cameraInits.indexOf(node) : -1
            if (index < 0)
                return
            _currentScene.cameraInitIndex = index
            action(node)
        })
    }

    // Line under the status label: computed nodes, what is missing to compute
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
        case "failed":
            return nodes
        }
        if (emptyGraph)
            return "Nothing to compute yet"
        if (imageNodes.length > 0 && imageCount === 0)
            return "Waiting for input images"
        return total ? total + (total === 1 ? " node ready to compute" : " nodes ready to compute") : "Ready to compute"
    }

    // "Node A has failed", "Nodes A, B have failed"
    function failedNodesText() {
        const nodes = info["failedNodes"] || (info["failedNode"] ? [info["failedNode"]] : [])
        if (nodes.length === 0)
            return ""
        return (nodes.length === 1 ? "Node " : "Nodes ") + nodes.join(", ") + (nodes.length === 1 ? " has failed" : " have failed")
    }

    // Why Compute is disabled, or what it will do: [text, ok]
    function readiness() {
        if (emptyGraph)
            return ["Add nodes in the Graph Editor first", false]
        if (imageNodes.length > 0 && imageCount === 0)
            return ["Add input images to compute", false]
        if (busy)
            return ["Being computed", false]
        return ["Ready to compute", true]
    }

    function computeLabel() {
        if (status === "failed" && info["failedNode"])
            return "Resume from " + info["failedNode"]
        if (status === "partial")
            return "Compute remaining " + (info["totalNodes"] - info["computedNodes"]) + " nodes"
        return "Compute"
    }

    function openFolder(path) {
        Qt.openUrlExternally(Filepath.stringToUrl(Filepath.isFile(path) ? Filepath.dirname(path) : path))
    }

    // Open the Save As dialog, then call `callback` (optional) once the project is saved
    function promptSaveAs(callback) {
        root.withGraph(function() { root.openSaveAsDialog(callback) })
    }

    function openSaveAsDialog(callback) {
        _saveAsCallback = callback
        initFileDialogFolder(saveAsDialog)
        const name = root.isNew ? root.newProjectName : Filepath.basename(root.project["path"])
        if (name && saveAsDialog.folder.toString())
            saveAsDialog.currentFile = saveAsDialog.folder + "/" + (name.endsWith(".mg") ? name : name + ".mg")
        saveAsDialog.open()
    }

    // Set the cache folder (`path`), or restore the default one (empty `path`): a saved project is saved with it
    function setCacheDir(path) {
        function apply() {
            if (path)
                _currentScene.graph.setExplicitCacheDir(path)
            else
                _currentScene.graph.setDefaultCacheDir()
        }
        root.withGraph(function() {
            apply()
            if (root.isNew)
                return
            _currentScene.save()
            MeshroomApp.recentProjects.refresh()
        })
    }

    function compute() {
        if (!root.isNew) {
            root.computeRequested()
            return
        }
        root.withGraph(function() {
            _currentScene.saveAsTemp(root.newProjectName)
            root.savedAs(_currentScene.graph.filepath)
            root.computeRequested()
        })
    }

    // Submit the project to the farm with `submitter`: the farm may not reach the temporary folder, an unsaved
    // project is saved by the user first
    function submit(submitter) {
        if (root.isNew || root.project["temporary"] === true) {
            root.promptSaveAs(function() { root.submit(submitter) })
            return
        }
        root.withGraph(function() {
            MeshroomApp.setDefaultSubmitter(submitter)
            try {
                _currentScene.submit()
            } catch (error) {
                const data = ErrorHandler.analyseError(error)
                submitErrorDialog.text = data.msg || error.toString()
                submitErrorDialog.open()
            }
            MeshroomApp.recentProjects.refresh()
        })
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

    // Label of an input, with the node it belongs to under it when `node` is set
    component InputLabel: ColumnLayout {
        property string label: ""
        property string node: ""
        property string tooltip: ""
        spacing: 0
        ElidedLabel {
            Layout.fillWidth: true
            text: parent.label
            tooltip: parent.tooltip
            font.pixelSize: 12
            opacity: 0.8
            elide: Text.ElideRight
        }
        Label {
            visible: parent.node !== ""
            Layout.fillWidth: true
            text: parent.node
            font.pixelSize: 10
            opacity: 0.5
            elide: Text.ElideRight
        }
    }

    // Input read from the file: label (and node) and value, clicked to load the graph and edit it
    component ValueRow: RowLayout {
        id: valueRow
        property string label: ""
        property string node: ""
        property string value: ""
        property string details: ""
        Layout.fillWidth: true
        spacing: 10
        TapHandler {
            enabled: root.actionable
            onTapped: root.withGraph(function() {})
        }
        HoverHandler {
            enabled: root.actionable
            cursorShape: Qt.PointingHandCursor
        }
        // Label and value share the width 2:3, each elided
        InputLabel {
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            label: valueRow.label
            node: valueRow.node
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

    // Label and editor of an input attribute of the new project, with the node it belongs to when `showNode`
    component AttributeRow: RowLayout {
        id: attributeRow
        property var attribute
        property bool showNode: false
        readonly property bool isContainer: ["ListAttribute", "GroupAttribute", "AnySet"].indexOf(attribute.type) >= 0
        Layout.fillWidth: true
        spacing: 10
        // Label and editor share the width 2:3
        InputLabel {
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            label: attributeRow.attribute.label
            node: attributeRow.showNode ? attributeRow.attribute.node.label : ""
            tooltip: attributeRow.attribute.desc.description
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

    // GraphOutput attribute: eye to show it in the viewers when they can display it, label, node, folder
    component OutputRow: Rectangle {
        id: outputRow
        property string name: ""
        property string label: ""
        property string node: ""
        property string path: ""
        property bool computed: false
        // "2d", "3d", or "" when the viewers cannot display it
        property string viewer: ""
        Layout.fillWidth: true
        implicitHeight: 34
        radius: 4
        color: root.rowColor
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: outputRow.viewer ? 4 : 10
            anchors.rightMargin: 4
            spacing: 8
            // As the eye of the attribute in the graph editor
            IconButton {
                visible: outputRow.viewer !== ""
                enabled: outputRow.computed
                text: MaterialIcons.visibility
                tooltip: "Show in the " + outputRow.viewer.toUpperCase() + " Viewer"
                onClicked: root.outputOpenRequested(outputRow.name)
            }
            ElidedLabel {
                Layout.fillWidth: true
                opacity: outputRow.computed ? 1.0 : 0.5
                text: outputRow.label
                tooltip: (outputRow.path || "No file") + (outputRow.computed ? "" : "\nNot computed yet")
                font.pixelSize: 12
                elide: Text.ElideRight
            }
            // Node that produces it
            Label {
                Layout.maximumWidth: outputRow.width * 0.4
                text: outputRow.node
                font.pixelSize: 11
                opacity: 0.65
                elide: Text.ElideRight
            }
            IconButton {
                enabled: outputRow.computed && Filepath.exists(outputRow.path)
                text: MaterialIcons.folder_open
                tooltip: "Open the folder"
                onClicked: root.openFolder(outputRow.path)
            }
        }
    }

    // Thumbnail of the image at `path`, created in the background by ThumbnailCache
    component Thumbnail: Rectangle {
        id: thumbnail
        property string path: ""
        property alias fillMode: thumbnailImage.fillMode
        radius: 3
        color: root.wellColor
        clip: true
        function update() { thumbnailImage.source = path ? ThumbnailCache.thumbnail(Filepath.stringToUrl(path), -1) : "" }
        onPathChanged: update()
        Component.onCompleted: update()
        Connections {
            target: ThumbnailCache
            function onThumbnailCreated(imgSource, callerID) {
                if (String(imgSource) === String(Filepath.stringToUrl(thumbnail.path)))
                    thumbnail.update()
            }
        }
        Image {
            id: thumbnailImage
            anchors.fill: parent
            asynchronous: true
            cache: false
            fillMode: Image.PreserveAspectCrop
        }
    }

    // Images of a CameraInit `nodeName`: of the loaded graph (`node`), or read from the file (`images`), in a
    // scrollable strip (clicked to show them under the outputs), with the controls to edit them (loading the graph)
    component ImagesCard: DropArea {
        id: imagesCard
        property string nodeName: ""
        property var node: null
        property var images: []
        property string title: "Images"
        readonly property int count: node ? node.attribute("viewpoints").value.count : images.length
        readonly property bool canEdit: root.actionable

        Layout.fillWidth: true
        implicitHeight: cardColumn.implicitHeight + 24
        onEntered: function(drag) { drag.accepted = imagesCard.canEdit }
        onDropped: function(drop) {
            const files = _currentScene.getFilesByTypeFromDrop(drop.urls)
            root.withCameraInit(imagesCard.nodeName, function(node) { _currentScene.handleFilesUrl(files, node) })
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
                    running: root.graphLoaded && _currentScene.buildingIntrinsics
                    visible: running
                }
                Label {
                    text: imagesCard.count ? imagesCard.count + (imagesCard.count === 1 ? " image" : " images") : "No image"
                    font.pixelSize: 12
                    opacity: 0.7
                }
            }

            // Every image, scrolled horizontally
            ListView {
                id: imageStrip
                visible: count > 0
                Layout.fillWidth: true
                implicitHeight: 52 + (ScrollBar.horizontal.visible ? 10 : 0)
                orientation: ListView.Horizontal
                spacing: 6
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: imagesCard.node ? imagesCard.node.attribute("viewpoints").value : imagesCard.images
                ScrollBar.horizontal: ScrollBar { policy: imageStrip.contentWidth > imageStrip.width ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
                delegate: Thumbnail {
                    id: stripImage
                    width: 52
                    height: 52
                    path: imagesCard.node ? object.childAttribute("path").value : modelData
                    ToolTip.visible: stripMouseArea.containsMouse
                    ToolTip.delay: 500
                    ToolTip.text: Filepath.basename(path)
                    MouseArea {
                        id: stripMouseArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.previewImage = root.previewImage === stripImage.path ? "" : stripImage.path
                    }
                    // Over the image: the one shown under the outputs
                    Rectangle {
                        visible: root.previewImage === stripImage.path
                        anchors.fill: parent
                        radius: parent.radius
                        color: "transparent"
                        border.width: 2
                        border.color: palette.highlight
                    }
                }
            }

            // No image yet
            ColumnLayout {
                visible: imagesCard.count === 0
                Layout.fillWidth: true
                Layout.topMargin: 6
                spacing: 6
                Label {
                    // Compact when the graph has several CameraInit nodes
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
                Layout.fillWidth: true
                enabled: imagesCard.canEdit
                spacing: 6
                HomeButton {
                    Layout.fillWidth: true
                    implicitHeight: 28
                    iconText: MaterialIcons.add_photo_alternate
                    text: "Add images…"
                    highlighted: imagesCard.count === 0
                    onClicked: root.withCameraInit(imagesCard.nodeName, function() { addImagesDialog.open() })
                }
                HomeButton {
                    Layout.fillWidth: true
                    implicitHeight: 28
                    iconText: MaterialIcons.create_new_folder
                    text: "Add folder…"
                    onClicked: root.withCameraInit(imagesCard.nodeName, function() { addFolderDialog.open() })
                }
                HomeButton {
                    visible: imagesCard.count > 0
                    Layout.fillWidth: true
                    implicitHeight: 28
                    iconText: MaterialIcons.clear_all
                    text: "Clear"
                    onClicked: root.withCameraInit(imagesCard.nodeName, function() { _currentScene.removeAllImages() })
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
        title: "Cache Directory"
        onAccepted: root.setCacheDir(Filepath.urlToString(currentFolder))
    }
    // Opened by right-clicking Save as
    Menu {
        id: saveAsMenu
        MenuItem {
            text: "Set Cache Directory…"
            onTriggered: {
                const cacheDir = root.explicitCacheDir || root.info["cacheDir"] || ""
                if (cacheDir)
                    cacheFolderDialog.folder = Filepath.stringToUrl(cacheDir)
                cacheFolderDialog.open()
            }
        }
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
    MessageDialog {
        id: submitErrorDialog
        parent: Overlay.overlay
        preset: "Warning"
        icon.text: MaterialIcons.warning
        title: "Submitting"
        canCopy: false
        standardButtons: Dialog.Ok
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

                // Header: name, pipeline and its description, path, cache folder when chosen
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 20
                    spacing: 10

                    Label {
                        visible: root.isNew
                        text: "Project name"
                        font.pixelSize: 11
                        font.capitalization: Font.AllUppercase
                        font.letterSpacing: 0.7
                        opacity: 0.65
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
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
                        // File name on one line, "*" when not saved by the user (temporary folder, modified) as in the
                        // window title: the name is elided when too long, never its extension (".mg*")
                        Item {
                            id: titleRow
                            readonly property string fileName: Filepath.basename(root.project["path"] || "")
                            readonly property int extensionIndex: fileName.lastIndexOf(".") > 0 ? fileName.lastIndexOf(".") : fileName.length
                            visible: !root.isNew
                            Layout.fillWidth: true
                            implicitHeight: titleLabels.implicitHeight
                            // Its width only elides the name when the panel is too narrow
                            RowLayout {
                                id: titleLabels
                                width: Math.min(Math.ceil(implicitWidth), parent.width)
                                height: parent.height
                                spacing: 0
                                Label {
                                    id: titleStart
                                    Layout.fillWidth: true
                                    // Rounded up: the layout rounds the widths down, which would elide it
                                    Layout.maximumWidth: Math.ceil(implicitWidth)
                                    text: titleRow.fileName.slice(0, titleRow.extensionIndex)
                                    font.pixelSize: 18
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                }
                                Label {
                                    text: titleRow.fileName.slice(titleRow.extensionIndex) + (root.unsaved ? "*" : "")
                                    font: titleStart.font
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.NoButton
                                ToolTip.visible: containsMouse && (titleStart.truncated || root.unsaved)
                                ToolTip.delay: 500
                                ToolTip.text: [titleStart.truncated ? titleRow.fileName : "",
                                               root.modified ? "Modified: save it to keep the changes"
                                               : root.unsaved ? "In the temporary folder: save it with Save as to keep it" : ""].filter(Boolean).join("\n")
                            }
                        }
                        IconButton {
                            implicitWidth: 30
                            implicitHeight: 30
                            text: MaterialIcons.close
                            font.pixelSize: 18
                            tooltip: "Close (Esc)"
                            onClicked: root.closeRequested()
                        }
                    }

                    // Pipeline chip followed by its description, word by word so that it wraps under the chip
                    Flow {
                        visible: (root.project["pipeline"] || "") !== ""
                        Layout.fillWidth: true
                        Label {
                            id: pipelineChip
                            // Elided when wider than the panel
                            width: Math.min(implicitWidth, parent.width)
                            text: root.project["pipeline"] || ""
                            font.pixelSize: 12
                            elide: Text.ElideRight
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
                        // Space between the chip and the description
                        Item { width: 8; height: 1 }
                        Repeater {
                            model: (root.project["pipelineDescription"] || "").split(/\s+/).filter(Boolean)
                            delegate: Label {
                                // Lines as high as the chip, centered on it
                                height: pipelineChip.height
                                verticalAlignment: Text.AlignVCenter
                                text: modelData
                                rightPadding: 4
                                font.pixelSize: 12
                                opacity: 0.65
                            }
                        }
                    }

                    // Path
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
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

                    // Cache folder, only when chosen instead of the default one next to the project
                    RowLayout {
                        visible: root.explicitCacheDir !== ""
                        Layout.fillWidth: true
                        spacing: 6
                        Label {
                            font.family: MaterialIcons.fontFamily
                            text: MaterialIcons.folder_special
                            font.pixelSize: 14
                            opacity: 0.65
                        }
                        ElidedLabel {
                            Layout.fillWidth: true
                            text: root.explicitCacheDir
                            tooltip: "Cache directory"
                            font.family: root.monospace
                            font.pixelSize: 12
                            opacity: 0.65
                        }
                        IconButton {
                            text: MaterialIcons.settings_backup_restore
                            font.pixelSize: 14
                            tooltip: "Restore the default cache directory, next to the project"
                            onClicked: root.setCacheDir("")
                        }
                    }
                }

                // Status: pill and line, progress, failed nodes, file missing, graph loading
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
                            visible: root.status === "failed" && text !== ""
                            text: root.failedNodesText()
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
                            visible: root.graphLoading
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

                // Inputs: the images of the CameraInit nodes, the GraphInput attributes
                PanelSection {
                    visible: root.loaded
                    title: "Inputs"

                    Label {
                        Layout.fillWidth: true
                        visible: text !== ""
                        text: {
                            if (root.emptyGraph)
                                return "This graph is empty. Open it in the Graph Editor to add nodes."
                            const inputCount = root.graph ? insRepeater.count : (root.info["graphInputs"] || []).length
                            return root.imageNodes.length + inputCount > 0 ? "" : "No input."
                        }
                        font.pixelSize: 12
                        opacity: 0.6
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: root.imageNodes
                        delegate: ImagesCard {
                            nodeName: root.graph ? modelData.name : modelData["name"]
                            node: root.graph ? modelData : null
                            images: root.graph ? [] : modelData["images"]
                            title: root.imageNodes.length > 1 ? "Images · " + (root.graph ? modelData.label : modelData["label"]) : "Images"
                        }
                    }
                    // Loaded graph
                    Repeater {
                        id: insRepeater
                        model: root.graphInputNode ? root.graphInputNode.attribute("ins").value : []
                        delegate: AttributeRow {
                            attribute: object
                        }
                    }
                    // Read from the file
                    Repeater {
                        model: root.graph ? [] : root.info["graphInputs"] || []
                        delegate: ValueRow {
                            label: modelData["label"]
                            value: root.valueText(modelData["value"])
                            details: modelData["type"]
                        }
                    }
                }

                // Outputs: the GraphOutput attributes
                PanelSection {
                    visible: root.loaded
                    Layout.bottomMargin: root.previewImage ? 0 : 20
                    title: "Outputs"

                    Label {
                        Layout.fillWidth: true
                        visible: root.graph ? outsRepeater.count === 0 : (root.info["graphOutputs"] || []).length === 0
                        text: "No output."
                        font.pixelSize: 12
                        opacity: 0.6
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        // Loaded graph: the path of a connected output is evaluated on its source node
                        Repeater {
                            id: outsRepeater
                            model: root.graphOutputNode ? root.graphOutputNode.attribute("outs").value : []
                            delegate: OutputRow {
                                readonly property var source: object.inputRootLink || object
                                name: object.name
                                label: object.label
                                node: object.inputRootLink ? object.inputRootLink.node.label : ""
                                path: String(source.evalValue || "")
                                computed: !!object.inputRootLink && object.inputRootLink.node.isComputed
                                viewer: source.is2dDisplayable ? "2d" : source.is3dDisplayable ? "3d" : ""
                            }
                        }
                        // Read from the file
                        Repeater {
                            model: root.graph ? [] : root.info["graphOutputs"] || []
                            delegate: OutputRow {
                                name: modelData["name"]
                                label: modelData["label"]
                                node: modelData["node"]
                                path: modelData["path"]
                                computed: modelData["computed"]
                                viewer: modelData["viewer"]
                            }
                        }
                    }
                }

                // Input image clicked in the inputs
                PanelSection {
                    visible: root.previewImage !== ""
                    Layout.bottomMargin: 20
                    title: "Images"
                    note: Filepath.basename(root.previewImage)

                    Thumbnail {
                        Layout.fillWidth: true
                        implicitHeight: Math.round(width * 9 / 16)
                        radius: 6
                        path: root.previewImage
                        fillMode: Image.PreserveAspectFit
                        IconButton {
                            anchors.top: parent.top
                            anchors.right: parent.right
                            anchors.margins: 4
                            text: MaterialIcons.close
                            tooltip: "Hide"
                            onClicked: root.previewImage = ""
                        }
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.lineColor; opacity: 0.6 }

        // Footer: save as and open in the graph editor, compute in the graph editor and submit to the farm; what
        // Compute needs under them
        ColumnLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                HomeButton {
                    visible: root.loaded
                    enabled: root.actionable
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 36
                    iconText: MaterialIcons.save_as
                    text: "Save as"
                    onClicked: root.promptSaveAs()
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: saveAsMenu.popup()
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "Right-click to set the cache directory"
                }
                HomeButton {
                    enabled: root.fileExists
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 36
                    iconText: MaterialIcons.account_tree
                    text: root.isNew ? "Open pipeline" : "Open project"
                    onClicked: root.openRequested()
                }
            }
            RowLayout {
                visible: root.loaded
                Layout.fillWidth: true
                spacing: 8
                HomeButton {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    implicitHeight: 36
                    enabled: root.actionable && root.readiness()[1]
                    highlighted: true
                    iconText: MaterialIcons.play_arrow
                    text: root.computeLabel()
                    onClicked: root.compute()
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: "Open the project and compute it on this machine"
                }
                // Submit to the selected submitter, picked with the arrow on its right
                RowLayout {
                    visible: MeshroomApp.submittersListModel.length > 0
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    spacing: 1
                    HomeButton {
                        Layout.fillWidth: true
                        implicitHeight: 36
                        enabled: root.actionable && root.readiness()[1]
                        iconText: MaterialIcons.upload
                        text: "Submit"
                        onClicked: root.submit(root.submitterName)
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: "Submit to " + root.submitterName
                    }
                    HomeButton {
                        id: submitterButton
                        implicitWidth: 28
                        leftPadding: 0
                        rightPadding: 0
                        implicitHeight: 36
                        iconText: MaterialIcons.arrow_drop_up
                        onClicked: submitterMenu.popup(submitterButton, 0, -submitterMenu.implicitHeight)
                        ToolTip.visible: hovered
                        ToolTip.delay: 500
                        ToolTip.text: "Submitter: " + root.submitterName
                        Menu {
                            id: submitterMenu
                            Repeater {
                                model: MeshroomApp.submittersListModel
                                delegate: MenuItem {
                                    text: modelData["name"]
                                    checkable: true
                                    checked: modelData["name"] === root.submitterName
                                    onTriggered: {
                                        root.submitterName = modelData["name"]
                                        MeshroomApp.setDefaultSubmitter(modelData["name"])
                                    }
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                visible: root.loaded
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
