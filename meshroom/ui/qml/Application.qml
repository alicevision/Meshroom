import QtCore

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQml.Models

import Qt.labs.platform as Platform
import QtQuick.Dialogs

import GraphEditor 1.0
import MaterialIcons 2.2
import Utils 1.0
import Controls 1.0
import Docking 1.0

Page {
    id: root

    property alias computingAtExitDialog: computingAtExitDialog
    property alias unsavedDialog: unsavedDialog
    property alias workspaceView: workspaceView

    readonly property var scenefile: _currentScene ? _currentScene.graph.filepath : "";

    onScenefileChanged: {
        // Check if we are not currently saving and emit the currentProjectChanged signal
        if (! _currentScene.graph.isSaving) {
            // Refresh the NodeEditor
            nodeEditor.refresh();
        }
    }

    Settings {
        id: nodeActionsSettings
        category: "NodeActions"
        property alias confirmBeforeDelete: nodeActionsConfirmDelete.checked
    }


    property url imagesFolder: {
        var recentImportedImagesFolders = MeshroomApp.recentImportedImagesFolders
        if (recentImportedImagesFolders.length > 0) {
            for (var i = 0; i < recentImportedImagesFolders.length; i++) {
                if (Filepath.exists(recentImportedImagesFolders[i]))
                    return Filepath.stringToUrl(recentImportedImagesFolders[i])
                else
                    MeshroomApp.removeRecentImportedImagesFolder(Filepath.stringToUrl(recentImportedImagesFolders[i]))
            }
        }
        return ""
    }

    Component {
        id: invalidFilepathDialog

        MessageDialog {
            title: "Invalid Filepath"

            required property string filepath

            preset: "Warning"
            text: "The provided filepath is not valid."
            detailedText: "Filepath: " + filepath
            helperText: "Please provide a valid filepath to save the file."

            standardButtons: Dialog.Ok
            onClosed: destroy()
        }
    }

    Component {
        id: permissionsDialog

        MessageDialog {
            title: "Permission Denied"

            required property string filepath

            preset: "Warning"
            text: "The location does not exist or you do not have necessary permissions to save to the provided filepath."
            detailedText: "Filepath: " + filepath
            helperText: "Please check the location or permissions and try again or choose a different location."

            standardButtons: Dialog.Ok
            onClosed: destroy()
        }
    }

    function validateFilepathForSave(filepath: string, sourceSaveDialog): bool {
        /**
         * Return true if `filepath` is valid for saving a file to disk.
         * Otherwise, show a warning dialog and returns false.
         * Closing the warning dialog reopens the specified `sourceSaveDialog`, to allow the user to try again.
         */
        const emptyFilename = Filepath.basename(filepath).trim() === sourceSaveDialog.defaultSuffix;

        // Provided filename is not valid
        if (emptyFilename) {
            // Instantiate the Warning Dialog with the provided filepath
            const warningDialog = invalidFilepathDialog.createObject(root, {"filepath": Filepath.urlToString(filepath)});

            // And open the dialog
            warningDialog.closed.connect(sourceSaveDialog.open);
            warningDialog.open();

            return false;
        }

        // Check if the user has access to the directory where the file is to be saved
        const hasPermission = Filepath.accessible(Filepath.dirname(filepath));

        // Either the directory does not exist or is inaccessible for the user
        if (!hasPermission) {
            // Intantiate the permissions dialog with the provided filepath
            const warningDialog = permissionsDialog.createObject(root, {"filepath": Filepath.urlToString(filepath)});

            // Connect and show the dialog
            warningDialog.closed.connect(sourceSaveDialog.open);
            warningDialog.open();

            return false;
        }

        // Everything is valid
        return true;
    }

    function getAllNodes() {
        const nodes = []
        for (let i = 0; i < graphEditor.graph.nodes.count; i++) {
            nodes.push(graphEditor.graph.nodes.at(i))
        }
        return nodes
    }

    // File dialogs
    Platform.FileDialog {
        id: saveFileDialog

        property var _callback: undefined

        signal closed(var result)

        title: "Save File"
        nameFilters: ["Meshroom Graphs (*.mg)"]
        defaultSuffix: ".mg"
        fileMode: Platform.FileDialog.SaveFile
        onAccepted: {
            if (!validateFilepathForSave(currentFile, saveFileDialog))
            {
                return;
            }

            // Only save a valid file
            _currentScene.saveAs(currentFile)
            MeshroomApp.addRecentProjectFile(currentFile.toString())
            closed(Platform.Dialog.Accepted)
            fireCallback(Platform.Dialog.Accepted)
        }
        onRejected: {
            closed(Platform.Dialog.Rejected)
            fireCallback(Platform.Dialog.Rejected)
        }

        function fireCallback(rc)
        {
            // Call the callback and reset it
            if (_callback)
                _callback(rc)
            _callback = undefined
        }

        // Open the unsaved dialog warning with an optional
        // callback to fire when the dialog is accepted/discarded
        function prompt(callback)
        {
            _callback = callback
            open()
        }
    }

    SaveTemplateDialog {
        id: saveTemplateDialog
        palette: root.palette

        /**
         * Open the dialog pre-filled with the info of the current graph:
         * on the opened template file if any, otherwise in the default save folder.
         */
        function openForCurrentGraph() {
            const templatePath = _currentScene.graph ? _currentScene.graph.templateFilepath : ""
            if (!templatePath)
                initFileDialogFolder(saveTemplateDialog)
            openWith(templatePath, _currentScene.templateInfo())
        }

        onSaveRequested: function(fileUrl, info) {
            // A QML url is passed to the Filepath string slots as "file://...": work on the local path
            const filePath = Filepath.urlToString(fileUrl)
            // Check if the user has access to the directory where the template is to be saved
            if (!Filepath.accessible(Filepath.dirname(filePath))) {
                const warningDialog = permissionsDialog.createObject(root, {"filepath": filePath})
                warningDialog.closed.connect(saveTemplateDialog.open)
                warningDialog.open()
                return
            }
            _currentScene.saveAsTemplate(fileUrl, info)
            MeshroomApp.pipelineTemplates.reload()
        }
    }

    Platform.FileDialog {
        id: loadTemplateDialog
        title: "Open Template"
        nameFilters: ["Meshroom Templates (*.mgt *.mg)"]
        onAccepted: {
            if (_currentScene.loadTemplate(currentFile)) {
                MeshroomApp.addRecentTemplateFile(currentFile.toString())
            }
        }
    }

    Platform.FileDialog {
        id: importImagesDialog
        title: "Import Images"
        fileMode: Platform.FileDialog.OpenFiles
        nameFilters: []
        onAccepted: {
            _currentScene.importImagesUrls(currentFiles)
            imagesFolder = Filepath.dirname(currentFiles[0])
            MeshroomApp.addRecentImportedImagesFolder(imagesFolder)
        }
    }

    Platform.FileDialog {
        id: importProjectDialog
        title: "Import Project"
        fileMode: Platform.FileDialog.OpenFile
        nameFilters: ["Meshroom Graphs (*.mg)"]
        onAccepted: {
            graphEditor.uigraph.importProject(currentFile)
        }
    }

    Item {
        id: computeManager

        // Evaluate if graph computation can be submitted externally
        property bool canSubmit: _currentScene ?
                                 _currentScene.canSubmit                 // current setup allows to compute externally
                                 && _currentScene.graph.filepath :       // graph is saved on disk
                                 false

        function compute(nodes, force) {
            if (!force && !_currentScene.graph.filepath) {
                unsavedComputeDialog.selectedNodes = nodes;
                unsavedComputeDialog.open();
            }
            else {
                try {
                    _currentScene.execute(nodes)
                }
                catch (error) {
                    const data = ErrorHandler.analyseError(error)
                    if (data.context === "COMPUTATION")
                        computeSubmitErrorDialog.openError(data.type, data.msg, nodes)
                }
            }
        }

        function submit(nodes) {
            if (!canSubmit) {
                unsavedSubmitDialog.open()
            }
            else {
                try {
                    if (nodes == null) {
                        nodes = getAllNodes()
                    }
                    if (nodes && nodes.find(node => node.hasInvalidAttribute)) {
                        submitWithWarningDialog.nodes = nodes
                        submitWithWarningDialog.open()
                    } else {
                        _currentScene.submit(nodes)
                    }
                }
                catch (error) {
                    const data = ErrorHandler.analyseError(error)
                    if (data.context === "SUBMITTING") {
                        computeSubmitErrorDialog.openError(data.type, data.msg, nodes)
                    }
                }
            }
        }

        MessageDialog {
            id: computeSubmitErrorDialog

            property string errorType  // Used to specify signals' behavior
            property var currentNode: null

            function openError(type, msg, node) {
                errorType = type
                switch (type) {
                    case "Already Submitted": {
                            this.setupPendingStatusError(msg, node)
                            break
                    }
                    case "Compatibility Issue": {
                        this.setupCompatibilityIssue(msg)
                        break
                    }
                    default: {
                        this.onlyDisplayError(msg)
                    }
                }

                this.open()
            }

            function onlyDisplayError(msg) {
                text = msg

                standardButtons = Dialog.Ok
            }

            function setupPendingStatusError(msg, node) {
                currentNode = node
                text = msg + "\n\nDo you want to Clear Pending Status and Start Computing?"

                standardButtons = (Dialog.Ok | Dialog.Cancel)
            }

            function setupCompatibilityIssue(msg) {
                text = msg + "\n\nDo you want to open the Compatibility Manager?"

                standardButtons = (Dialog.Ok | Dialog.Cancel)
            }

            canCopy: false
            icon.text: MaterialIcons.warning
            parent: Overlay.overlay
            preset: "Warning"
            title: "Computation/Submitting"
            text: ""

            onAccepted: {
                switch (errorType) {
                    case "Already Submitted": {
                        close()
                        _currentScene.graph.clearSubmittedNodes()
                        _currentScene.execute(currentNode)
                        break
                    }
                    case "Compatibility Issue": {
                        close()
                        compatibilityManager.open()
                        break
                    }
                    default: close()
                }
            }

            onRejected: close()
        }

        MessageDialog {
            id: unsavedComputeDialog

            property var selectedNodes: null

            canCopy: false
            icon.text: MaterialIcons.warning
            parent: Overlay.overlay
            preset: "Warning"
            title: "Unsaved Project"
            text: "Saving the project is required."
            helperText: "Choose a location to save the project, or use the default temporary path."
            standardButtons: Dialog.Discard | Dialog.Cancel | Dialog.Save

            Component.onCompleted: {
                // Set up discard button text
                standardButton(Dialog.Discard).text = "Continue in Temp Folder"
                standardButton(Dialog.Save).text = "Save As"
            }

            onDiscarded: {
                _currentScene.saveAsTemp()
                close()
                computeManager.compute(selectedNodes, true)
            }

            onAccepted: {
                initFileDialogFolder(saveFileDialog)
                saveFileDialog.prompt(function(rc) {
                    computeManager.compute(selectedNodes, true)
                })
            }
        }

        MessageDialog {
            id: unsavedSubmitDialog

            canCopy: false
            icon.text: MaterialIcons.warning
            parent: Overlay.overlay
            preset: "Warning"
            title: "Unsaved Project"
            text: "The project cannot be submitted if it remains unsaved."
            helperText: "Save the project to be able to submit it?"
            standardButtons: Dialog.Cancel | Dialog.Save

            onDiscarded: close()
            onAccepted: saveAsAction.trigger()
        }

        MessageDialog {
            id: submitWithWarningDialog

            canCopy: false
            icon.text: MaterialIcons.warning
            parent: Overlay.overlay
            preset: "Warning"
            title: "Nodes With Warnings"
            text: "Some nodes have warnings. Are you sure you want to submit them?"
            helperText: "Submit nodes even if some of them have warnings."
            standardButtons: Dialog.Cancel | Dialog.Yes

            property var nodes: []

            onDiscarded: close()
            onAccepted: {
                _currentScene.submit(nodes)
            }
        }

        MessageDialog {
            id: fileModifiedDialog

            canCopy: false
            icon.text: MaterialIcons.warning
            parent: Overlay.overlay
            preset: "Warning"
            title: "File Modified"
            text: "The file has been modified by another instance."
            detailedText: "Do you want to overwrite the file?"

            // Add a reload file button next to the save button
            footer: DialogButtonBox {
                position: DialogButtonBox.Footer
                standardButtons: Dialog.Save | Dialog.Cancel

                Button {
                    text: "Reload File"

                    onClicked: {
                        _currentScene.load(_currentScene.graph.filepath)
                        fileModifiedDialog.close()
                    }
                }
            }

            onAccepted: _currentScene.save()
            onDiscarded: close()
        }
    }

    // Message dialogs
    MessageDialog {
        id: unsavedDialog

        property var _callback: undefined

        title: (_currentScene ? Filepath.basename(_currentScene.graph.filepath) : "") || "Unsaved Project"
        preset: "Info"
        canCopy: false
        text: _currentScene && _currentScene.graph.filepath ? "Current project has unsaved modifications."
                                             : "Current project has not been saved."
        helperText: _currentScene && _currentScene.graph.filepath ? "Would you like to save those changes?"
                                                   : "Would you like to save this project?"

        standardButtons: Dialog.Save | Dialog.Cancel | Dialog.Discard

        onDiscarded: {
            close() // BUG ? discard does not close window
            fireCallback()
        }

        onRejected: {
            _window.isClosing = false
        }

        onAccepted: {
            // Save current file
            if (saveAction.enabled && _currentScene.graph.filepath) {
                saveAction.trigger()
                fireCallback()
            }
            // Open "Save As" dialog
            else {
                saveFileDialog.prompt(function(rc) {
                    if (rc === Platform.Dialog.Accepted)
                        fireCallback()
                })
            }
        }

        function fireCallback()
        {
            // Call the callback and reset it
            if (_callback)
                _callback()
            _callback = undefined
        }

        // Open the unsaved dialog warning with an optional
        // callback to fire when the dialog is accepted/discarded
        function prompt(callback)
        {
            _callback = callback
            open()
        }
    }

    MessageDialog {
        id: computingAtExitDialog
        title: "Operation in progress"
        modal: true
        canCopy: false
        Label {
            text: "Please stop any local computation before exiting Meshroom"
        }
    }

    MessageDialog {
        // Popup displayed while the application
        // is busy building intrinsics while importing images
        id: buildingIntrinsicsDialog
        modal: true
        visible: _currentScene ? _currentScene.buildingIntrinsics : false
        closePolicy: Popup.NoAutoClose
        title: "Initializing Cameras"
        icon.text: MaterialIcons.camera
        icon.font.pointSize: 10
        canCopy: false
        standardButtons: Dialog.NoButton

        RowLayout {
            spacing: 12
            MeshroomBusyIndicator {
                implicitWidth: 28
                implicitHeight: 28
            }
            Label {
                text: "Extracting images metadata and creating Camera intrinsics..."
                Layout.minimumWidth: 440
                wrapMode: Text.WordWrap
            }
        }
        ProgressBar {
            indeterminate: true
            Layout.fillWidth: true
        }
    }

    AboutDialog {
        id: aboutDialog
    }

    DialogsFactory {
        id: dialogsFactory
    }

    CompatibilityManager {
        id: compatibilityManager
        uigraph: _currentScene
    }


    // Actions
    Action {
        id: removeAllImagesAction
        property string tooltip: "Remove all the images from the current CameraInit group"
        text: "Remove All Images"
        onTriggered: {
            _currentScene.removeAllImages()
            _currentScene.selectedViewId = "-1"
        }
    }

    Action {
        id: removeImagesFromAllGroupsAction
        property string tooltip: "Remove all the images from all the CameraInit groups"
        text: "Remove Images From All CameraInit Nodes"
        onTriggered: {
            _currentScene.removeImagesFromAllGroups()
            _currentScene.selectedViewId = "-1"
        }
    }

    Action {
        id: reloadPluginsAction
        property string tooltip: "Reload the source code for all nodes from all registered plugins"
        text: "Reload Plugins Source Code"
        shortcut: "Ctrl+Shift+R"
        onTriggered: {
            statusBar.showMessage("Reloading plugins...")
            _currentScene.reloadPlugins()  // This will handle the message to show that it finished properly
        }
    }

    Action {
        id: undoAction

        property string tooltip: 'Undo "' + (_currentScene ? _currentScene.undoStack.undoText : "Unknown") + '"'
        text: "Undo"
        shortcut: "Ctrl+Z"
        enabled: _currentScene ? _currentScene.undoStack.canUndo && _currentScene.undoStack.isUndoableIndex : false
        onTriggered: _currentScene.undoStack.undo()
    }

    Action {
        id: redoAction

        property string tooltip: 'Redo "' + (_currentScene ? _currentScene.undoStack.redoText : "Unknown") + '"'
        text: "Redo"
        shortcut: "Ctrl+Shift+Z"
        enabled: _currentScene ? _currentScene.undoStack.canRedo && !_currentScene.undoStack.lockedRedo : false
        onTriggered: _currentScene.undoStack.redo()
    }

    Action {
        id: cutAction

        property string tooltip: "Cut Selected Node(s)"
        text: "Cut Node(s)"
        enabled: _currentScene ? _currentScene.nodeSelection.hasSelection : false
        onTriggered: {
            graphEditor.copyNodes()
            graphEditor.uigraph.removeSelectedNodes()
        }
    }

    Action {
        id: copyAction

        property string tooltip: "Copy Selected Node(s)" 
        text: "Copy Node(s)"
        enabled: _currentScene ? _currentScene.nodeSelection.hasSelection : false
        onTriggered: graphEditor.copyNodes()
    }

    Action {
        id: pasteAction

        property string tooltip: "Paste the clipboard content to the project if it contains valid nodes"
        text: "Paste Node(s)"
        onTriggered: graphEditor.pasteNodes()
    }

    Action {
        id: loadTemplateAction

        property string tooltip: "Open a template as a new unsaved project (any output node will be displayed)"
        text: "Open Template"
        onTriggered: {
            ensureSaved(function() {
                initFileDialogFolder(loadTemplateDialog)
                loadTemplateDialog.open()
            })
        }
    }

    header: RowLayout {
        spacing: 0
        MaterialToolButton {
            id: homeButton
            text: MaterialIcons.home

            font.pointSize: 18

            background: Rectangle {
                color: homeButton.hovered ? activePalette.highlight : Qt.darker(activePalette.window, 1.15)
                border.color: Qt.darker(activePalette.window, 1.15)
            }

            onClicked: {
                if (!ensureNotComputing())
                    return
                ensureSaved(function() {
                    _window.runBusy(function() {
                        _currentScene.clear()
                        if (mainStack.depth == 1)
                            mainStack.replace("Homepage.qml")
                        else
                            mainStack.pop()
                    })
                })
            }
        }
        MenuBar {
            id: menuBar

            palette.window: Qt.darker(activePalette.window, 1.15)
            Menu {
                title: "File"
                Action {
                    id: newAction
                    text: "New"
                    shortcut: "Ctrl+N"
                    onTriggered: ensureSaved(function() {
                        _currentScene.new()
                    })
                }
                Menu {
                    id: newPipelineMenu
                    title: "New Pipeline"
                    enabled: MeshroomApp.pipelineTemplates.templates.length > 0
                    // Entry creating a new project from a template, exposed as "modelData"
                    Component {
                        id: newPipelineItemComponent
                        MenuItem {
                            onTriggered: ensureSaved(function() {
                                _currentScene.new(modelData["key"])
                            })

                            text: fileTextMetrics.elidedText
                            TextMetrics {
                                id: fileTextMetrics
                                text: modelData["label"]
                                elide: Text.ElideLeft
                                elideWidth: 1000
                            }

                            ToolTip.delay: 200
                            ToolTip.text: modelData["path"]
                            ToolTip.visible: hovered
                        }
                    }

                    // One sub-menu per template category
                    Instantiator {
                        model: MeshroomApp.pipelineTemplates.categoryGroups
                        delegate: Menu {
                            // "&" marks a mnemonic in menu titles: double it to display it as is (e.g. "HDR & Panorama")
                            title: modelData["name"].replace(/&/g, "&&")
                            // As wide as its longest entry
                            implicitWidth: {
                                var result = 0;
                                for (var i = 0; i < count; ++i) {
                                    var item = itemAt(i)
                                    result = Math.max(item.implicitWidth + item.padding * 2, result)
                                }
                                return result;
                            }
                            Repeater {
                                model: modelData["templates"]
                                delegate: newPipelineItemComponent
                            }
                        }
                        onObjectAdded: (index, object) => newPipelineMenu.insertMenu(index, object)
                        onObjectRemoved: (index, object) => newPipelineMenu.removeMenu(object)
                    }
                }
                Action {
                    id: openActionItem
                    text: "Open"
                    shortcut: "Ctrl+O"
                    onTriggered: ensureSaved(function() {
                            initFileDialogFolder(openFileDialog)
                            openFileDialog.open()
                        })
                }
                Menu {
                    id: openRecentMenu
                    title: "Open Recent"
                    enabled: recentFilesMenuItems.model !== undefined && recentFilesMenuItems.model.length > 0
                    property int maxWidth: 1000
                    property int fullWidth: {
                        var result = 0;
                        for (var i = 0; i < count; ++i) {
                            var item = itemAt(i)
                            result = Math.max(item.implicitWidth + item.padding * 2, result)
                        }
                        return result
                    }
                    implicitWidth: fullWidth
                    Repeater {
                        id: recentFilesMenuItems
                        model: MeshroomApp.recentProjects.projects
                        MenuItem {
                            enabled: modelData["status"] != 0

                            onTriggered: ensureSaved(function() {
                                openRecentMenu.dismiss()
                                if (_currentScene.load(modelData["path"])) {
                                    MeshroomApp.addRecentProjectFile(modelData["path"])
                                }
                            })
                            
                            text: fileTextMetrics.elidedText
                            TextMetrics {
                                id: fileTextMetrics
                                text: modelData["path"]
                                elide: Text.ElideLeft
                                elideWidth: openRecentMenu.maxWidth
                            }
                        }
                    }
                }
                Action {
                    id: saveAction
                    text: "Save"
                    shortcut: "Ctrl+S"
                    enabled: _currentScene ? (_currentScene.graph && !_currentScene.graph.filepath) || !_currentScene.undoStack.clean : false
                    onTriggered: {
                        if (_currentScene.graph.filepath) {
                            // Get current time date
                            var date = _currentScene.graph.getFileDateVersionFromPath(_currentScene.graph.filepath)

                            // Check if the file has been modified by another instance
                            if (_currentScene.graph.fileDateVersion !== date) {
                                fileModifiedDialog.open()
                            } else
                                _currentScene.save()
                        } else {
                            initFileDialogFolder(saveFileDialog)
                            saveFileDialog.open()
                        }
                    }
                }
                Action {
                    id: saveAsAction
                    text: "Save As..."
                    shortcut: "Ctrl+Shift+S"
                    onTriggered: {
                        initFileDialogFolder(saveFileDialog)
                        saveFileDialog.open()
                    }
                }
                Action {
                    id: saveNewVersionAction
                    text: "Save New Version"
                    shortcut: "Ctrl+Alt+S"
                    enabled: _currentScene && _currentScene.graph && _currentScene.graph.filepath
                    onTriggered: {
                        _currentScene.saveAsNewVersion()
                        MeshroomApp.addRecentProjectFile(_currentScene.graph.filepath)
                    }
                }
                Menu {
                    title: "Templates"

                    MenuItem {
                        action: loadTemplateAction
                    }
                    Menu {
                        id: openRecentTemplatesMenu
                        title: "Recent Templates"
                        enabled: recentTemplateFilesMenuItems.model != undefined && recentTemplateFilesMenuItems.model.length > 0
                        property int maxWidth: 1000
                        property int fullWidth: {
                            let result = 0;
                            for (let i = 0; i < count; ++i) {
                                const item = itemAt(i)
                                result = Math.max(item.implicitWidth + item.padding * 2, result)
                            }
                            return result
                        }
                        implicitWidth: fullWidth
                        Repeater {
                            id: recentTemplateFilesMenuItems
                            model: MeshroomApp.recentTemplateFiles
                            MenuItem {
                                enabled: modelData["status"] != 0

                                onTriggered: ensureSaved(function() {
                                    openRecentTemplatesMenu.dismiss()
                                    if (_currentScene.loadTemplate(modelData["path"])) {
                                        MeshroomApp.addRecentTemplateFile(modelData["path"])
                                    }
                                })

                                text: fileTextMetrics.elidedText
                                TextMetrics {
                                    id: fileTextMetrics
                                    text: modelData["path"]
                                    elide: Text.ElideLeft
                                    elideWidth: openRecentTemplatesMenu.maxWidth
                                }
                            }
                        }
                    }
                    Action {
                        id: saveAsTemplateAction
                        text: "Save As Template..."
                        shortcut: Shortcut {
                            sequence: "Ctrl+Shift+T"
                            context: Qt.ApplicationShortcut
                            onActivated: saveAsTemplateAction.triggered()
                        }
                        onTriggered: saveTemplateDialog.openForCurrentGraph()
                    }
                }
                MenuSeparator { }
                Action {
                    id: importImagesAction
                    text: "Import Images"
                    shortcut: "Ctrl+I"
                    onTriggered: {
                        initFileDialogFolder(importImagesDialog, true)
                        importImagesDialog.open()
                    }
                }

                MenuItem {
                    action: removeAllImagesAction

                    ToolTip {
                        visible: parent.hovered
                        text: removeAllImagesAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }

                MenuSeparator { }
                Menu {
                    id: advancedMenu
                    title: "Advanced"
                    implicitWidth: 300

                    Action {
                        id: importProjectAction
                        text: "Import Project"
                        shortcut: Shortcut {
                            sequence: "Ctrl+Shift+I"
                            context: Qt.ApplicationShortcut
                            onActivated: importProjectAction.triggered()
                        }
                        onTriggered: {
                            initFileDialogFolder(importProjectDialog)
                            importProjectDialog.open()
                        }
                    }

                    MenuItem {
                        action: removeImagesFromAllGroupsAction

                        ToolTip {
                            visible: parent.hovered
                            text: removeImagesFromAllGroupsAction.tooltip
                            x: advancedMenu.implicitWidth
                            y: 0
                        }
                    }

                    MenuItem {
                        action: reloadPluginsAction

                        ToolTip {
                            visible: parent.hovered
                            text: reloadPluginsAction.tooltip
                            x: advancedMenu.implicitWidth
                            y: 0
                        }
                    }

                    MenuSeparator { }

                    Menu {
                        id: nodeActionsSettingsMenu
                        title: "NodeActions Settings"
                        implicitWidth: 250

                        MenuItem {
                            id: nodeActionsConfirmDelete
                            checkable: true
                            checked: false
                            text: "Confirm Before Deleting Data"
                            ToolTip {
                                visible: parent.hovered
                                text: "Show a confirmation popup before deleting the node data"
                                x: nodeActionsSettingsMenu.width
                                y: 0
                            }
                        }
                    }
                }
                MenuSeparator { }
                Action {
                    text: "Quit"
                    onTriggered: _window.close()
                }
            }
            Menu {
                title: "Edit"
                MenuItem {
                    action: undoAction

                    ToolTip {
                        visible: parent.hovered && undoAction.enabled
                        text: undoAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }
                MenuItem {
                    action: redoAction

                    ToolTip {
                        visible: parent.hovered && redoAction.enabled
                        text: redoAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }
                MenuItem {
                    action: cutAction

                    ToolTip {
                        visible: parent.hovered && cutAction.enabled
                        text: cutAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }
                MenuItem {
                    action: copyAction

                    ToolTip {
                        visible: parent.hovered && copyAction.enabled
                        text: copyAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }
                MenuItem {
                    action: pasteAction

                    ToolTip {
                        visible: parent.hovered && pasteAction.enabled
                        text: pasteAction.tooltip
                        x: parent.implicitWidth
                        y: 0
                    }
                }
            }
            Menu {
                title: "View"
                // Open or close each panel
                Repeater {
                    model: dockManager.panelList
                    MenuItem {
                        text: modelData.title
                        checkable: true
                        checked: modelData.isOpen
                        onTriggered: {
                            _dockLayout.setPanelOpen(modelData.panelId, checked)
                            // Clicking the item has replaced the binding
                            checked = Qt.binding(function() { return modelData.isOpen })
                        }
                    }
                }
                MenuSeparator {}
                WorkspacesMenu {
                    layoutModel: _dockLayout
                    onSaveRequested: workspaceDialogs.promptSave()
                    onDeleteRequested: function(name) { workspaceDialogs.confirmDelete(name) }
                }
                MenuSeparator {}
                Action {
                    text: "Fullscreen"
                    checkable: true
                    checked: _window.visibility == ApplicationWindow.FullScreen
                    shortcut: "Ctrl+F"
                    onTriggered: _window.visibility == ApplicationWindow.FullScreen ? _window.showNormal() : showFullScreen()
                }
            }
            Menu {
                title: "Process"
                Action {
                    text: "Compute All Nodes"
                    onTriggered: computeManager.compute(null)
                    enabled: _currentScene ? !_currentScene.computingLocally : false
                }
                Action {
                    text: "Submit All Nodes"
                    onTriggered: computeManager.submit(null)
                    enabled: _currentScene ? _currentScene.canSubmit : false
                }
                MenuSeparator {}
                Action {
                    text: "Stop Computation"
                    onTriggered: _currentScene.stopExecution()
                    enabled: _currentScene ? _currentScene.computingLocally : false
                }
                MenuSeparator {}
                Menu {
                    id: submitterSelectionMenu
                    title: "Submitter Selection"
                    enabled: submitterItems.model !== undefined && submitterItems.model.length > 0
                    Repeater {
                        id: submitterItems
                        model: MeshroomApp.submittersListModel
                        RadioButton {
                            text: modelData["name"]
                            checked: modelData["isDefault"]
                            onClicked: MeshroomApp.setDefaultSubmitter(modelData["name"])
                        }
                    }
                }
            }

            Instantiator {
                model: MeshroomMenuManager.menus

                delegate: UserMenu {
                    // Required to have the index because UserMenu is not an Item/Component
                    required property int index

                    menuData: MeshroomMenuManager.menus.at(index)
                }

                onObjectAdded: (index, object) => menuBar.insertMenu(menuBar.count - 1, object)
                onObjectRemoved: (index, object) => menuBar.removeMenu(object)
            }

            Menu {
                title: "Help"
                Action {
                    text: "Online Documentation"
                    onTriggered: Qt.openUrlExternally("https://meshroom-manual.readthedocs.io")
                }
                Action {
                    text: "About Meshroom"
                    onTriggered: aboutDialog.open()
                    // Should be StandardKey.HelpContents, but for some reason it is not stable
                    // (may cause crash, requires pressing F1 twice after closing the popup)
                    shortcut: "F1"
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Qt.darker(activePalette.window, 1.15)
        }

        Row {
            // Process buttons
            MaterialToolButton {
                id: processButton

                font.pointSize: 18

                text: !(_currentScene.computingLocally) ? MaterialIcons.send : MaterialIcons.cancel_schedule_send

                ToolTip.text: !(_currentScene.computingLocally) ? "Compute" : "Stop Computing"
                ToolTip.visible: hovered

                background: Rectangle {
                    color: processButton.hovered ? activePalette.highlight : Qt.darker(activePalette.window, 1.15)
                    border.color: Qt.darker(activePalette.window, 1.15)
                }

                onClicked: _currentScene.computingLocally ? _currentScene.stopExecution() : computeManager.compute(null)
            }

            MaterialToolButton {
                id: submitButton

                font.pointSize: 18

                visible: _currentScene ? _currentScene.canSubmit : false
                text: !(_currentScene.computingExternally) ? MaterialIcons.rocket_launch : MaterialIcons.paragliding

                ToolTip.text: !(_currentScene.computingExternally) ? "Submit on Render Farm" : "Interrupt Job"
                ToolTip.visible: hovered

                background: Rectangle {
                    color: submitButton.hovered ? activePalette.highlight : Qt.darker(activePalette.window, 1.15)
                    border.color: Qt.darker(activePalette.window, 1.15)
                }

                onClicked: _currentScene.computingExternally ? _currentScene.stopExecution() : computeManager.submit(null)
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Qt.darker(activePalette.window, 1.15)
        }

        // CompatibilityManager indicator
        ToolButton {
            id: compatibilityIssuesButton
            visible: compatibilityManager.issueCount
            text: MaterialIcons.warning
            font.family: MaterialIcons.fontFamily
            palette.buttonText: "#FF9800"
            font.pointSize: 12
            onClicked: compatibilityManager.open()
            ToolTip.text: "Compatibility Issues"
            ToolTip.visible: hovered

            background: Rectangle {
                color: compatibilityIssuesButton.hovered ? activePalette.highlight : Qt.darker(activePalette.window, 1.15)
                border.color: Qt.darker(activePalette.window, 1.15)
            }
        }

        // Plugin manager
        MaterialToolButton {
            id: pluginManagerButton
            text: MaterialIcons.extension
            font.pointSize: 18
            ToolTip.text: "Manage Plugins"
            ToolTip.visible: hovered

            background: Rectangle {
                color: pluginManagerButton.hovered ? activePalette.highlight : Qt.darker(activePalette.window, 1.15)
                border.color: Qt.darker(activePalette.window, 1.15)
            }

            onClicked: pluginManagerWindow.show()
        }
    }

    footer: ToolBar {
        id: footer
        padding: 1
        leftPadding: 4
        rightPadding: 4
        palette.window: Qt.darker(activePalette.window, 1.15)

        RowLayout {
            anchors.fill: parent
            spacing: 0

            MaterialToolButton {
                font.pointSize: 8
                text: MaterialIcons.folder_open
                ToolTip.text: "Open Cache Folder"
                onClicked: Qt.openUrlExternally(Filepath.stringToUrl(_currentScene.graph.cacheDir))
            }

            TextField {
                readOnly: true
                selectByMouse: true
                text: _currentScene ? _currentScene.graph.cacheDir : "Unknown"
                color: Qt.darker(palette.text, 1.2)
                background: Item {}
            }

            // Spacer to push status bar to the right
            Item { Layout.fillWidth: true }

            StatusBar {
                id: statusBar
                objectName: "statusBar"  // Expose to python
                height: parent.height
                defaultIcon : MaterialIcons.comment
            }
        }
    }

    Connections {
        target: _currentScene

        // Bind messages to DialogsFactory
        function createDialog(func, message) {
            var dialog = func(_window)
            // Set text afterwards to avoid dialog sizing issues
            dialog.title = message.title
            dialog.text = message.text
            dialog.detailedText = message.detailedText
        }

        function onGraphChanged() {
            // Open CompatibilityManager after file loading if any issue is detected
            if (compatibilityManager.issueCount)
                compatibilityManager.open()
            // Trigger fit to visualize all nodes
            graphEditor.fit()
        }

        function onInfo() { createDialog(dialogsFactory.info, arguments[0]) }
        function onWarning() { createDialog(dialogsFactory.warning, arguments[0]) }
        function onError() { createDialog(dialogsFactory.error, arguments[0]) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 4

        // "ProgressBar" reflecting status of all the chunks in the graph, in their process order
        ApplicationChunks {
            id: chunksListView
            height: 6
            Layout.fillWidth: true
            model: _currentScene ? _currentScene.sortedDFSChunks : null
        }

        // The panels, laid out by the DockManager
        DockArea {
            id: mainDockArea
            Layout.fillHeight: true
            Layout.fillWidth: true
            manager: dockManager

            // Setup global tooltip style
            ToolTip.toolTip.background: Rectangle { color: activePalette.base; border.color: activePalette.mid }
        }
    }

    WorkspaceDialogs {
        id: workspaceDialogs
        layoutModel: _dockLayout
    }

    DockManager {
        id: dockManager
        layoutModel: _dockLayout
        mainArea: mainDockArea
        panelList: workspaceView.dockPanels.concat([graphEditorDockPanel, taskManagerDockPanel, scriptEditorDockPanel, curveEditorDockPanel, nodeEditorDockPanel])
    }

    // Declaration of the panels: the DockManager reparents them into the DockArea
    Item {
        visible: false

        WorkspaceView {
            id: workspaceView
            currentScene: _currentScene
            readOnly: _currentScene ? _currentScene.computing : false

            function viewNode(node, mouse) {
                // 2D viewer
                viewer2D.tryLoadNode(node)

                // 3D viewer
                // By default we only display the first 3D item, except if it has the semantic flag "3D"
                var alreadyDisplay = false
                for (var i = 0; i < node.attributes.count; i++) {
                    var attr = node.attributes.at(i)
                    if ((attr.isOutput || node.isInitNode) && attr.desc.semantic !== "image")
                        if (!alreadyDisplay || attr.desc.semantic == "3d") {
                            if (workspaceView.viewIn3D(attr, mouse))
                                    alreadyDisplay = true
                        }
                            
                    }

                // Ctrl: hide the other layers of the 3D viewer
                if (alreadyDisplay && mouse && (mouse.modifiers & Qt.ControlModifier)) {
                    panel3dViewer.viewer3D.collection.showOnlyNode(node)
                }

                // Text viewer - open the first text output when the node has only text outputs
                if (node.hasTextOutput && !node.hasImageOutput && !node.hasSequenceOutput && !node.has3DOutput) {
                    for (var j = 0; j < node.attributes.count; j++) {
                        var textAttr = node.attributes.at(j)
                        if (textAttr.isOutput && textAttr.isTextDisplayable) {
                            workspaceView.viewInText(textAttr)
                            break
                        }
                    }
                }
            }

            function viewIn2D(attribute, mouse) {
                _dockLayout.raisePanel("imageViewer")
                workspaceView.viewer2D.tryLoadNode(attribute.node)
                workspaceView.viewer2D.setAttributeName(attribute.name)
            }

            function viewInText(attribute) {
                _dockLayout.raisePanel("textViewer")
                workspaceView.viewerText.source = Filepath.stringToUrl(attribute.value)
            }

            function viewIn3D(attribute, mouse) {

                if (!panel3dViewer || (!attribute.node.has3DOutput && !attribute.node.hasAttribute("useBoundingBox"))) {
                    return false
                }
                var loaded = panel3dViewer.viewer3D.viewAttribute(attribute)

                
                return loaded
            }

            function viewAttributeInViewer(mouse, attribute) {
                /* Display the current attribute in the corresponding viewer */

                if (attribute.is2dDisplayable) {
                    workspaceView.viewIn2D(attribute, mouse)
                }

                else if (attribute.is3dDisplayable) {
                    workspaceView.viewIn3D(attribute, mouse)
                }

                else if (attribute.isTextDisplayable) {
                    workspaceView.viewInText(attribute)
                }

            }
        }

        DockPanel {
            id: graphEditorDockPanel
            panelId: "graphEditor"
            title: "Graph Editor"

            toolBar: RowLayout {
                MaterialToolButton {
                    text: MaterialIcons.sync
                    ToolTip.text: "Refresh Nodes Status"
                    ToolTip.visible: hovered
                    font.pointSize: 11
                    padding: 2
                    onClicked: {
                        updatingStatus = true
                        _currentScene.forceNodesStatusUpdate()
                        updatingStatus = false
                    }
                    property bool updatingStatus: false
                    enabled: !updatingStatus
                }
                MaterialToolButton {
                    text: MaterialIcons.more_vert
                    font.pointSize: 11
                    padding: 2
                    onClicked: graphEditorMenu.open()
                    checkable: true
                    checked: graphEditorMenu.visible
                    Menu {
                        id: graphEditorMenu
                        property bool hasSelection: _currentScene ? _currentScene.nodeSelection.hasSelection : false
                        property bool multipleSelection: _currentScene ? _currentScene.nodeSelection.selectedIndexes.length > 1
                                                                       : false
                        // Fit the widest item so that the longest labels are not elided
                        implicitWidth: {
                            var result = 0
                            for (var i = 0; i < count; ++i) {
                                var item = itemAt(i)
                                result = Math.max(item.implicitWidth + item.padding * 2, result)
                            }
                            return result
                        }
                        y: parent.height
                        x: -width + parent.width
                        MenuItem {
                            text: !graphEditorMenu.hasSelection ? "Clear Pending Status"
                                  : graphEditorMenu.multipleSelection ? "Clear Pending Status On Selected Nodes"
                                  : "Clear Pending Status On Selected Node"
                            // Evaluated each time the menu opens
                            enabled: graphEditorMenu.visible && _currentScene ? _currentScene.canClearSubmittedNodes() : false
                            onTriggered: _currentScene.graph.clearSubmittedNodes(_currentScene.getSelectedNodes())
                        }
                        MenuItem {
                            text: !graphEditorMenu.hasSelection ? "Unlock All Nodes"
                                  : graphEditorMenu.multipleSelection ? "Unlock Selected Nodes"
                                  : "Unlock Selected Node"
                            // Evaluated each time the menu opens
                            enabled: graphEditorMenu.visible && _currentScene ? _currentScene.canUnlockNodes() : false
                            onTriggered: _currentScene.graph.forceUnlockNodes(_currentScene.getSelectedNodes())
                        }
                        Menu {
                            title: "Auto Layout Method"

                            Repeater {
                                // In the order of GraphLayout.Method
                                model: [
                                    {"text": "Node Order", "toolTip": "One column per depth, filled in the order of the nodes"},
                                    {"text": "Chains", "toolTip": "One column per depth, connected nodes kept on the same row"},
                                    {"text": "Layered", "toolTip": "Minimizes the length and the crossings of the edges (ignores the Auto Layout Depth)"}
                                ]
                                MenuItem {
                                    text: modelData.text
                                    checkable: true
                                    checked: GraphEditorSettings.layoutMethod === index
                                    ToolTip.text: modelData.toolTip
                                    ToolTip.visible: hovered
                                    ToolTip.delay: 200
                                    onToggled: {
                                        GraphEditorSettings.layoutMethod = index
                                        // Restore the binding broken by the toggle
                                        checked = Qt.binding(() => GraphEditorSettings.layoutMethod === index)
                                    }
                                }
                            }
                        }
                        Binding {
                            target: _currentScene ? _currentScene.layout : null
                            property: "method"
                            value: GraphEditorSettings.layoutMethod
                        }

                        Menu {
                            title: "Auto Layout Depth"
                            // The layered method computes its own columns
                            enabled: GraphEditorSettings.layoutMethod !== 2

                            MenuItem {
                                id: autoLayoutMinimum
                                text: "Minimum"
                                checkable: true
                                checked: _currentScene.layout.depthMode === 0
                                ToolTip.text: "Sets the Auto Layout Depth Mode to use Node's Minimum depth"
                                ToolTip.visible: hovered
                                ToolTip.delay: 200
                                onToggled: {
                                    if (checked) {
                                        _currentScene.layout.depthMode = 0;
                                        autoLayoutMaximum.checked = false;
                                    }
                                    // Prevents cases where the user unchecks the currently checked option
                                    autoLayoutMinimum.checked = true;
                                }
                            }
                            MenuItem {
                                id: autoLayoutMaximum
                                text: "Maximum"
                                checkable: true
                                checked: _currentScene.layout.depthMode === 1
                                ToolTip.text: "Sets the Auto Layout Depth Mode to use Node's Maximum depth"
                                ToolTip.visible: hovered
                                ToolTip.delay: 200
                                onToggled: {
                                    if (checked) {
                                        _currentScene.layout.depthMode = 1;
                                        autoLayoutMinimum.checked = false;
                                    }
                                    // Prevents cases where the user unchecks the currently checked option
                                    autoLayoutMaximum.checked = true;
                                }
                            }
                        }

                        Menu {
                            title: "Refresh Nodes Method"

                            MenuItem {
                            id: enableAutoRefresh
                            text: "Enable Auto-Refresh"
                            checkable: true
                            checked: _currentScene.filePollerRefresh === 0
                            ToolTip.text: "Check every file's status periodically"
                            ToolTip.visible: hovered
                            ToolTip.delay: 200
                            onToggled: {
                                if (checked) {
                                    disableAutoRefresh.checked = false
                                    minimalAutoRefresh.checked = false
                                    _currentScene.filePollerRefreshChanged(0)
                                }
                                // Prevents cases where the user unchecks the currently checked option
                                enableAutoRefresh.checked = true
                            }
                        }
                        MenuItem {
                            id: disableAutoRefresh
                            text: "Disable Auto-Refresh"
                            checkable: true
                            checked: _currentScene.filePollerRefresh === 1
                            ToolTip.text: "No file status will be checked"
                            ToolTip.visible: hovered
                            ToolTip.delay: 200
                            onToggled: {
                                if (checked) {
                                    enableAutoRefresh.checked = false
                                    minimalAutoRefresh.checked = false
                                    _currentScene.filePollerRefreshChanged(1)
                                }
                                // Prevents cases where the user unchecks the currently checked option
                                disableAutoRefresh.checked = true
                            }
                        }
                        MenuItem {
                            id: minimalAutoRefresh
                            text: "Enable Minimal Auto-Refresh"
                            checkable: true
                            checked: _currentScene.filePollerRefresh === 2
                            ToolTip.text: "Check the file status of submitted or running chunks periodically"
                            ToolTip.visible: hovered
                            ToolTip.delay: 200
                            onToggled: {
                                if (checked) {
                                    disableAutoRefresh.checked = false
                                    enableAutoRefresh.checked = false
                                    _currentScene.filePollerRefreshChanged(2)
                                }
                                // Prevents cases where the user unchecks the currently checked option
                                minimalAutoRefresh.checked = true
                            }
                        }
                        }
                    }
                }
                // TemplateBadge
                MaterialToolButton {

                    readonly property string templateFilePath: {
                        const coreGraph = _currentScene ? _currentScene.graph : null
                        const templatePath = coreGraph ? coreGraph.templateFilepath : ""
                        return templatePath
                    }

                    text: MaterialIcons.library_books
                    visible: Boolean(templateFilePath)
                    font.pointSize: 11
                    padding: 2
                    checked: true
                    ToolTip.text: `Current graph is a template: ${templateFilePath}\nClick to edit its info.`
                    ToolTip.visible: hovered
                    onClicked: {
                        checked = true
                        saveTemplateDialog.openForCurrentGraph()
                    }
                }
            }

            GraphEditor {
                id: graphEditor
                anchors.fill: parent


                uigraph: _currentScene
                nodeTypesModel: _nodeTypes

                onNodeDoubleClicked: function(mouse, node) {
                    _currentScene.setActiveNode(node);
                    workspaceView.viewNode(node, mouse);
                }
                onComputeRequest: function(nodes) {
                    _currentScene.forceNodesStatusUpdate();
                    computeManager.compute(nodes)
                }
                onSubmitRequest: function(nodes) {
                    _currentScene.forceNodesStatusUpdate();
                    computeManager.submit(nodes)
                }
                onFilesDropped: function(drop, mousePosition) {
                    var filesByType = _currentScene.getFilesByTypeFromDrop(drop.urls)
                    if (filesByType["meshroomScenes"].length == 1 || filesByType["meshroomTemplates"].length == 1) {
                        ensureSaved(function() {
                            if (_currentScene.handleFilesUrl(filesByType, null, mousePosition)) {
                                if (_currentScene.graph.filepath)
                                    MeshroomApp.addRecentProjectFile(filesByType["meshroomScenes"][0])
                                else if (filesByType["meshroomTemplates"].length == 1)
                                    MeshroomApp.addRecentTemplateFile(filesByType["meshroomTemplates"][0])
                                else
                                    MeshroomApp.addRecentTemplateFile(filesByType["meshroomScenes"][0])
                            }
                        })
                    } else {
                        _currentScene.handleFilesUrl(filesByType, null, mousePosition)
                    }
                }
            }
        }

        DockPanel {
            id: taskManagerDockPanel
            panelId: "taskManager"
            title: "Task Manager"

            TaskManager {
                id: taskManager
                anchors.fill: parent


                uigraph: _currentScene
                taskManager: _currentScene ? _currentScene.taskManager : null
            }
        }

        DockPanel {
            id: scriptEditorDockPanel
            panelId: "scriptEditor"
            title: "Script Editor"

            ScriptEditor {
                id: scriptEditor
                anchors.fill: parent
                rootApplication: root

            }
        }

        DockPanel {
            id: curveEditorDockPanel
            panelId: "curveEditor"
            title: "Curve Editor"

            // Loaded by URL: a missing curveViewer plugin (QtAliceVision) only disables this panel
            Loader {
                id: curveEditorLoader
                anchors.fill: parent

                source: "CurveEditor/CurveEditor.qml"

                Label {
                    anchors.centerIn: parent
                    visible: curveEditorLoader.status === Loader.Error
                    text: "Curve Editor unavailable: missing curveViewer plugin from QtAliceVision."
                }
            }
        }

        DockPanel {
            id: nodeEditorDockPanel
            panelId: "nodeEditor"
            title: "Node Editor"

            toolBar: nodeEditor.headerBarItem
            headerColor: nodeEditor.headerColor

            NodeEditor {
                id: nodeEditor
                anchors.fill: parent
                headerVisible: false

                node: _currentScene ? _currentScene.selectedNode : null
                property bool computing: _currentScene ? _currentScene.computing : false
                property var currentAttributes: []

                // Make NodeEditor readOnly when computing
                readOnly: node ? node.locked : false

                onUpgradeRequest: {
                    var n = _currentScene.upgradeNode(node)
                    _currentScene.selectedNode = n
                }                   

                onInAttributeClicked: function(srcItem, mouse, inAttributes) {                        
                    _handleNavButtonClick(srcItem, mouse, inAttributes)                        
                }

                onOutAttributeClicked: function(srcItem, mouse, outAttributes) {
                    _handleNavButtonClick(srcItem, mouse, outAttributes)
                }

                // NavButtonContextMenu
                Menu {
                    id: navButtonContextMenu

                    Repeater {
                        model: nodeEditor.currentAttributes

                        delegate: MenuItem {

                            contentItem: Text {
                                text: `${modelData.node.label}.${modelData.label}`
                                elide: Text.ElideLeft
                                color: Colors.sysPalette.text
                            }
                            
                            onTriggered: {
                                nodeEditor._selectNodesFromAttributes([nodeEditor.currentAttributes[index]])
                            }
                        }
                    }

                }

                function _selectNodesFromAttributes(attributes) {
                    /*
                        Retrieve the nodes from given attributes, and select its 
                    */

                    if ( !attributes || attributes.length == 0) { return }

                    graphEditor.uigraph.clearNodeSelection()
                    
                    const nodes = attributes.map( attr => attr.node)

                    if (attributes.length == 1) {
                        _currentScene.selectedNode = attributes[0].node
                    }
                    graphEditor.uigraph.selectNodes(nodes)
                } 

                function _openLinkAttributesContextMenu(srcItem, mouse, attributes) {
                    nodeEditor.currentAttributes = attributes
                    const srcGlobal = srcItem.mapToGlobal(0, 0)
                    const nodeEditorGlobal = nodeEditor.mapToGlobal(0, 0)
                    navButtonContextMenu.x = srcGlobal.x - nodeEditorGlobal.x
                    navButtonContextMenu.y = srcGlobal.y - nodeEditorGlobal.y - 14 // TODO: Couldn't found a way to avoid padding in position. 14 = navButtonOut.paddingTop * 2
                    navButtonContextMenu.open()
                }

                function _handleNavButtonClick(srcItem, mouse, attributes) {

                    if (mouse.button === Qt.RightButton) {
                        nodeEditor._openLinkAttributesContextMenu(srcItem, mouse, attributes)
                        return
                    }

                    nodeEditor._selectNodesFromAttributes(attributes)

                    if (mouse.button === Qt.MiddleButton) {
                        graphEditor.fit()
                    }
                }


                onShowAttributeInViewer: function(attribute) {
                    workspaceView.viewAttributeInViewer(null, attribute)
                }

                onAttributeDoubleClicked: function(mouse, attribute) {
                    workspaceView.viewAttributeInViewer(mouse, attribute)                        
                }
                
            }
        }
    }

}
