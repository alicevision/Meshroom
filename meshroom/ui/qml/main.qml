import QtCore

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import Qt.labs.platform as Platform

import Controls 1.0
import PluginManager 1.0

ApplicationWindow {
    id: _window

    width: settingsGeneral.windowWidth
    height: settingsGeneral.windowHeight
    minimumWidth: 650
    minimumHeight: 500
    visible: true

    property bool isClosing: false
    // Whether the homepage logo animation has already been played in this session
    property bool homepageLogoPlayed: false

    title: {
        var t = (_currentScene && _currentScene.graph && _currentScene.graph.filepath) ? _currentScene.graph.filepath : "Untitled"
        if (_currentScene && !_currentScene.undoStack.clean)
            t += "*"
        t += " - " + Qt.application.name + " " + Qt.application.version
        return t
    }

    onClosing: function(close) {
        // Make sure document is saved before exiting application
        close.accepted = false
        if (!ensureNotComputing())
            return
        isClosing = true
        ensureSaved(function() { Qt.quit() })
    }

    SystemPalette { id: activePalette }
    SystemPalette { id: disabledPalette; colorGroup: SystemPalette.Disabled }

    Settings {
        id: settingsGeneral
        category: "General"
        property int windowWidth: 1280
        property int windowHeight: 720
    }

    Component.onDestruction: {
        // Store main window dimensions in persisting Settings
        settingsGeneral.windowWidth = _window.width
        settingsGeneral.windowHeight = _window.height
    }

    function initFileDialogFolder(dialog, importImages = false) {
        let folder = ""
        let project = ""
        try {
            // The list of recent projects might be empty, hence the try/catch
            project = MeshroomApp.recentProjects.projects[0]["path"]
        } catch (error) {
            console.info("The list of recent projects is currently empty.")
        }
        let currentItem = mainStack.currentItem

        if (currentItem instanceof Homepage) {
            // From the homepage, take the folder from the most recent project (no prior check on its existence)
            if (project != "" && Filepath.exists(project)) {
                folder = Filepath.stringToUrl(Filepath.dirname(project))
            }
        } else {

            if (currentItem.imagesFolder.toString() === "" && currentItem.workspaceView.imageGallery.galleryGrid.itemAtIndex(0) !== null) {
                // Set the initial folder for the "import images" dialog if it has not been set already
                currentItem.imagesFolder = Filepath.stringToUrl(Filepath.dirname(currentItem.workspaceView.imageGallery.galleryGrid.itemAtIndex(0).source))
            }

            if (_currentScene.graph && _currentScene.graph.filepath) {
                // If the opened project has been saved, the dialog will open in the same folder
                folder = Filepath.stringToUrl(Filepath.dirname(_currentScene.graph.filepath))
            } else {
                // If the currently opened project has not been saved, the dialog will open in the same
                // folder as the most recent project if it exists; otherwise, it will not be set
                if (project != "" && Filepath.exists(project)) {
                    folder = Filepath.stringToUrl(Filepath.dirname(project))
                }
            }

            // If the dialog that is being opened is the "import images" dialog, use the "imagesFolder" property
            // which contains the last folder used to import images rather than the folder in which
            // projects have been saved

            const imageFolderPath = currentItem.imagesFolder.toString()
            if (importImages && imageFolderPath !== "" && Filepath.exists(imageFolderPath)) {
                folder = Filepath.stringToUrl(imageFolderPath)
            }
        }

        dialog.folder = folder
    }

    Platform.FileDialog {
        id: openFileDialog
        title: "Open File"
        nameFilters: ["Meshroom Graphs (*.mg)"]
        onAccepted: {
            if (mainStack.currentItem instanceof Homepage) {
                mainStack.push("Application.qml")
            }
            if (_currentScene.load(currentFile)) {
                if (_currentScene.graph.filepath)
                    MeshroomApp.addRecentProjectFile(currentFile.toString())
                else
                    MeshroomApp.addRecentTemplateFile(currentFile.toString())
            }
        }
    }

    // Single instance of the plugin manager, shared by the homepage and the application page
    PluginManagerWindow {
        id: pluginManagerWindow
        palette: _window.palette
    }

    // Show the busy indicator over the window, then run `action` once it is displayed:
    // its animation keeps running while `action` blocks the UI thread
    function runBusy(action) {
        busyOverlay.visible = true
        function onFrame() {
            _window.frameSwapped.disconnect(onFrame)
            try {
                action()
            } finally {
                // Deliver the inputs queued while `action` blocked the UI thread before hiding the overlay,
                // so that the overlay swallows them
                MeshroomApp.forceUIUpdate()
                busyOverlay.visible = false
            }
        }
        _window.frameSwapped.connect(onFrame)
    }

    // Check if document has been saved
    function ensureSaved(callback)
    {
        var saved = _currentScene.undoStack.clean
        if (!saved) {  // If current document is modified, open "unsaved dialog"
            mainStack.currentItem.unsavedDialog.prompt(callback)
        } else {  // Otherwise, directly call the callback
            callback()
        }
        return saved
    }

    // Check and return whether no local computation is in progress
    function ensureNotComputing()
    {
        if (_currentScene.computingLocally) {
            // Open a warning dialog to ask for computation to be stopped
            mainStack.currentItem.computingAtExitDialog.open()
            return false
        }
        return true
    }


    Action {

        shortcut: "Ctrl+Shift+P"
        onTriggered: _PaletteManager.togglePalette()
    }

    StackView {
        id: mainStack
        anchors.fill: parent

        Component.onCompleted: {
            if (_currentScene.active) {
                mainStack.push("Application.qml")
            } else {
                mainStack.push("Homepage.qml")
            }
        }

        pushExit: Transition {}
        pushEnter: Transition {}
        popExit: Transition {}
        popEnter: Transition {}
        replaceEnter: Transition {}
        replaceExit: Transition {}
    }

    Rectangle {
        id: busyOverlay
        anchors.fill: parent
        visible: false
        color: Qt.rgba(0, 0, 0, 0.4)
        // Block the inputs while busy
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
        }
        MeshroomBusyIndicator {
            anchors.centerIn: parent
            width: 96
            height: 96
            running: busyOverlay.visible
        }
    }

    background: MouseArea {
        onPressed: {
            forceActiveFocus();
        }
    }
}
