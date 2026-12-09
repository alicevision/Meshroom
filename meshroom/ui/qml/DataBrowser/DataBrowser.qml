import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Controls 1.0
import MaterialIcons 2.2
import Utils 1.0

/**
 * DataBrowser displays the records provided by its source node (see `_currentScene.dataBrowser`):
 * as thumbnails (grid or list) when the records have an image field, as a table otherwise.
 *
 * It owns the current record and the multi-selection, shared by the views: the current record is published as
 * the UI-wide selection (`_currentScene.selectedViewId`) through its key, and follows that selection.
 */

Panel {
    id: root

    property int defaultCellSize: 160
    property bool readOnly: false

    enum LayoutModes {
        Grid = 0,
        List = 1,
        Table = 2
    }

    /// The layout chosen by the user
    property int displayMode: DataBrowser.LayoutModes.Grid
    /// The layout displayed: the table when the records have no image
    readonly property int layoutMode: hasImages ? displayMode : DataBrowser.LayoutModes.Table

    readonly property var browser: _currentScene ? _currentScene.dataBrowser : null
    readonly property var source: browser ? browser.source : null
    readonly property var recordModel: _currentScene ? _currentScene.records : null
    readonly property string browserState: browser ? browser.state : "empty"
    readonly property bool hasImages: recordModel ? recordModel.imageField !== "" : false
    /// The records can be removed: `_currentScene` edits its current CameraInit, which must be the source
    readonly property bool editable: !readOnly && !!source && !!_currentScene && source === _currentScene.cameraInit && source.nodeType === "CameraInit" && !source.locked

    /// Row of the current record, -1 if none
    property int currentRow: -1
    /// Rows of the selected records (the current one included)
    property var selectedRows: []
    /// From a reset of the model until the selection is restored: the views' index changes are not user choices
    property bool restoringSelection: false
    /// Keys of the selected records before the reset of the model, to select them again after
    property var keysToRestore: []
    /// Key of the record to make current once removed records are gone from the model ("" if none)
    property string keyAfterRemoval: ""

    signal filesDropped(var drop)

    title: "Data Browser"
    implicitWidth: (root.defaultCellSize + 2) * 2

    // The view displays the current record, whatever changed it
    onCurrentRowChanged: {
        if (layoutLoader.item)
            layoutLoader.item.syncCurrentIndex()
    }
    onSourceChanged: keyAfterRemoval = ""

    /// Publish the key of the current record as the UI-wide selection ("-1" if none or if the records have no key)
    function publishCurrentRow() {
        if (!_currentScene || !recordModel)
            return
        _currentScene.selectedViewId = (currentRow >= 0 && recordModel.keyField !== "") ? recordModel.keyAt(currentRow) : "-1"
    }

    /// Make `row` the current record, keeping it in the selection; called by the views on a change of their index
    function setCurrentRow(row) {
        if (restoringSelection || row === currentRow)
            return
        currentRow = row
        if (row < 0)
            selectedRows = []
        else if (selectedRows.indexOf(row) < 0)
            selectedRows = [row]
        publishCurrentRow()
    }

    /// Select `row` on a click, extending the selection with Shift (range) or Ctrl (toggle)
    function selectRow(row, modifiers) {
        if (restoringSelection || !recordModel || row < 0 || row >= recordModel.count)
            return
        if ((modifiers & Qt.ShiftModifier) && currentRow >= 0) {
            var range = []
            for (var i = Math.min(currentRow, row); i <= Math.max(currentRow, row); i++)
                range.push(i)
            selectedRows = range
        } else if (modifiers & Qt.ControlModifier) {
            var rows = selectedRows.slice()
            var pos = rows.indexOf(row)
            if (pos < 0) {
                rows.push(row)
            } else {
                rows.splice(pos, 1)
                selectedRows = rows
                // The record leaves the selection: the current one becomes the closest selected one, if any
                if (row === currentRow) {
                    var closest = -1
                    for (var r = 0; r < rows.length; r++) {
                        if (closest < 0 || Math.abs(rows[r] - row) < Math.abs(closest - row))
                            closest = rows[r]
                    }
                    currentRow = closest
                    publishCurrentRow()
                }
                return
            }
            selectedRows = rows
        } else {
            selectedRows = [row]
        }
        if (row !== currentRow) {
            currentRow = row
            publishCurrentRow()
        }
    }

    /// Keep only the current record in the selection
    function clearMultiSelection() {
        selectedRows = currentRow >= 0 ? [currentRow] : []
    }

    /// Select again, after a reset of the model, the records selected before and the UI-wide selection
    function restoreSelection() {
        var rows = []
        var row = -1
        var afterRemoval = -1
        if (recordModel) {
            for (var i = 0; i < keysToRestore.length; i++) {
                var r = recordModel.rowOfKey(keysToRestore[i])
                if (r >= 0 && rows.indexOf(r) < 0)
                    rows.push(r)
            }
            // After a removal, the record chosen before it, even if the UI-wide selection has changed meanwhile
            afterRemoval = keyAfterRemoval !== "" ? recordModel.rowOfKey(keyAfterRemoval) : -1
            var selectedKey = _currentScene ? _currentScene.selectedViewId : "-1"
            if (afterRemoval >= 0) {
                row = afterRemoval
                rows = [row]
            } else if (selectedKey !== "-1") {
                row = recordModel.rowOfKey(selectedKey)
            }
        }
        // The current record is part of the selection, and there is no selection without a current record
        if (row < 0)
            rows = []
        else if (rows.indexOf(row) < 0)
            rows = [row]
        keysToRestore = []
        keyAfterRemoval = ""
        currentRow = row
        selectedRows = rows
        restoringSelection = false
        if (layoutLoader.item)
            layoutLoader.item.syncCurrentIndex()
        if (afterRemoval >= 0)
            publishCurrentRow()
    }

    function selectedKeys() {
        var keys = []
        if (!recordModel || recordModel.keyField === "")
            return keys
        for (var i = 0; i < selectedRows.length; i++) {
            var key = recordModel.keyAt(selectedRows[i])
            if (key !== "")
                keys.push(key)
        }
        return keys
    }

    /// Remove the selected records from the source; the next record left becomes the current one
    function removeSelected() {
        if (!editable || !recordModel || !_currentScene || restoringSelection)
            return
        var keys = selectedKeys()
        if (keys.length === 0)
            return
        if (keys.length === recordModel.count) {
            removeAll()
            return
        }
        // The first unselected record after the last selected one, else before the first selected one
        var sorted = selectedRows.slice().sort(function(a, b) { return a - b })
        var next = -1
        for (var i = sorted[sorted.length - 1] + 1; i < recordModel.count && next < 0; i++) {
            if (sorted.indexOf(i) < 0)
                next = i
        }
        for (var j = sorted[0] - 1; j >= 0 && next < 0; j--) {
            if (sorted.indexOf(j) < 0)
                next = j
        }
        // Published before the removal, and made current again when the model is reset without the removed records
        keyAfterRemoval = next >= 0 ? recordModel.keyAt(next) : ""
        _currentScene.selectedViewId = next >= 0 ? keyAfterRemoval : "-1"
        _currentScene.removeImagesByViewIds(keys)
    }

    function removeAll() {
        if (!editable || !_currentScene)
            return
        _currentScene.selectedViewId = "-1"
        _currentScene.removeAllImages()
    }

    /// Open the context menu of the record at `row` whose image is `imagePath` ("" if none); its actions apply to
    /// the selection, which becomes that record if it was not selected
    function openRecordMenu(row, imagePath) {
        if (selectedRows.indexOf(row) < 0)
            selectRow(row, Qt.NoModifier)
        if (imagePath === "" && !editable)
            return
        recordMenu.imagePath = imagePath
        recordMenu.popup()
    }

    Connections {
        target: root.recordModel
        function onModelAboutToBeReset() {
            // Successive resets (the source cleared, then loaded) keep the keys read before the first one
            if (root.restoringSelection)
                return
            root.restoringSelection = true
            root.keysToRestore = root.selectedKeys()
        }
        function onModelReset() {
            ThumbnailCache.clearRequests()
            // Restored once the views have handled the reset, which may change their index meanwhile
            restoreTimer.restart()
        }
    }

    Timer {
        id: restoreTimer
        interval: 0
        onTriggered: root.restoreSelection()
    }

    // The current record follows the UI-wide selection
    Connections {
        target: _currentScene
        function onSelectedViewIdChanged() {
            if (!root.recordModel || root.restoringSelection)
                return
            var selectedKey = _currentScene.selectedViewId
            if (selectedKey === "-1" || (root.currentRow >= 0 && root.recordModel.keyAt(root.currentRow) === selectedKey))
                return
            var row = root.recordModel.rowOfKey(selectedKey)
            if (row < 0) {
                // A record selected elsewhere that is not in the data: no current record, nothing published
                if (root.recordModel.keyField !== "") {
                    root.currentRow = -1
                    root.selectedRows = []
                }
                return
            }
            root.currentRow = row
            root.selectedRows = [row]
        }
    }

    headerBar: RowLayout {
        spacing: 2

        BusyIndicator {
            running: root.browserState === "loading"
            visible: running
            padding: 0
            implicitWidth: 16
            implicitHeight: 16
        }

        Label {
            visible: root.source !== null
            text: root.source ? "<b>" + root.source.label + "</b>" + (root.source.label !== root.source.defaultLabel ? " (" + root.source.defaultLabel + ")" : "") : ""
            elide: Text.ElideRight
            Layout.maximumWidth: 200
        }

        Label {
            visible: root.browserState === "noData"
            text: "No data"
            font.italic: true
        }

        MaterialToolButton {
            text: MaterialIcons.view_module
            font.pointSize: 11
            padding: 2
            checkable: true
            checked: root.layoutMode === DataBrowser.LayoutModes.Grid
            enabled: root.hasImages
            ToolTip.text: "Grid"
            ToolTip.visible: hovered
            onClicked: root.displayMode = DataBrowser.LayoutModes.Grid
        }

        MaterialToolButton {
            text: MaterialIcons.view_list
            font.pointSize: 11
            padding: 2
            checkable: true
            checked: root.layoutMode === DataBrowser.LayoutModes.List
            enabled: root.hasImages
            ToolTip.text: "List"
            ToolTip.visible: hovered
            onClicked: root.displayMode = DataBrowser.LayoutModes.List
        }

        MaterialToolButton {
            text: MaterialIcons.table_chart
            font.pointSize: 11
            padding: 2
            checkable: true
            checked: root.layoutMode === DataBrowser.LayoutModes.Table
            ToolTip.text: "Table"
            ToolTip.visible: hovered
            onClicked: root.displayMode = DataBrowser.LayoutModes.Table
        }
    }

    Item {
        anchors.fill: parent

        Loader {
            id: layoutLoader
            anchors.fill: parent
            sourceComponent: {
                switch (root.layoutMode) {
                    case DataBrowser.LayoutModes.Grid: return gridViewComponent
                    case DataBrowser.LayoutModes.List: return listViewComponent
                    default: return tableViewComponent
                }
            }
        }

        Component {
            id: gridViewComponent
            RecordGridView {
                dataBrowser: root
                cellSize: thumbnailSizeSlider.value
                displayThumbnail: thumbnailSizeSlider.value > thumbnailSizeSlider.from
            }
        }

        Component {
            id: listViewComponent
            RecordListView {
                dataBrowser: root
                cellHeight: thumbnailSizeSlider.value / 2
                displayThumbnail: thumbnailSizeSlider.value > thumbnailSizeSlider.from
            }
        }

        Component {
            id: tableViewComponent
            RecordTableView {
                dataBrowser: root
            }
        }

        // Placeholder when there is no source
        Column {
            anchors.centerIn: parent
            visible: root.browserState === "empty"
            spacing: 4
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                text: MaterialIcons.dataset
                font.pointSize: 24
                font.family: MaterialIcons.fontFamily
            }
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Double-click a node to browse its data"
            }
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: !root.readOnly
                text: "or drop image files / folders"
                font.italic: true
            }
        }

        // Placeholder when the source has no record and records can be added
        Column {
            anchors.centerIn: parent
            visible: root.editable && root.browserState === "ready" && root.recordModel !== null && root.recordModel.count === 0
            spacing: 4
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                text: MaterialIcons.photo_library
                font.pointSize: 24
                font.family: MaterialIcons.fontFamily
            }
            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Drop Image Files / Folders"
            }
        }

        // Dropped files are handled by the owner (see WorkspaceView), whatever the source
        DropArea {
            id: dropArea
            anchors.fill: parent
            enabled: !root.readOnly
            keys: ["text/uri-list"]

            property int nbDraggedFiles: 0
            property var filesByType: ({})
            property int nbMeshroomScenes: 0

            onEntered: function(drag) {
                nbDraggedFiles = drag.urls.length
                filesByType = _currentScene ? _currentScene.getFilesByTypeFromDrop(drag.urls) : ({})
                nbMeshroomScenes = filesByType["meshroomScenes"] ? filesByType["meshroomScenes"].length + filesByType["meshroomTemplates"].length : 0
            }
            onDropped: function(drop) {
                if (nbMeshroomScenes === nbDraggedFiles || nbMeshroomScenes === 0) {
                    root.filesDropped(filesByType)
                } else {
                    errorDialog.open()
                }
            }

            // Background opacifier
            Rectangle {
                visible: dropArea.containsDrag
                anchors.fill: parent
                color: root.palette.window
                opacity: 0.8
            }

            Label {
                anchors.fill: parent
                visible: dropArea.containsDrag
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: {
                    if (dropArea.nbMeshroomScenes !== dropArea.nbDraggedFiles && dropArea.nbMeshroomScenes !== 0) {
                        return "Cannot Add Meshroom Files And Images Together"
                    }

                    if (dropArea.nbMeshroomScenes === 1 && dropArea.nbMeshroomScenes === dropArea.nbDraggedFiles) {
                        return "Open Meshroom File"
                    } else if (dropArea.nbMeshroomScenes === dropArea.nbDraggedFiles) {
                        return "Only One Meshroom File"
                    } else {
                        return "Add Images"
                    }
                }
                font.bold: true
                background: Rectangle {
                    color: dropArea.containsDrag ? parent.palette.highlight : parent.palette.window
                    opacity: 0.8
                    border.color: parent.palette.highlight
                }
            }
        }
    }

    footerContent: RowLayout {
        Label {
            text: {
                if (!root.recordModel || root.browserState !== "ready")
                    return ""
                var count = root.recordModel.count
                return count + (count === 1 ? " record" : " records") + (root.selectedRows.length > 1 ? " (" + root.selectedRows.length + " selected)" : "")
            }
        }

        Item {
            Layout.fillHeight: true
            Layout.fillWidth: true
        }

        // Thumbnail size icon and slider
        MaterialToolButton {
            Layout.minimumWidth: childrenRect.width
            enabled: root.layoutMode !== DataBrowser.LayoutModes.Table
            text: MaterialIcons.photo_size_select_large
            ToolTip.text: "Thumbnails Scale"
            padding: 0
            anchors.margins: 0
            font.pointSize: 11
            onClicked: { thumbnailSizeSlider.value = defaultCellSize }
        }
        Slider {
            id: thumbnailSizeSlider
            enabled: root.layoutMode !== DataBrowser.LayoutModes.Table
            from: 70
            value: defaultCellSize
            to: 250
            implicitWidth: 70
        }
    }

    // Context menu of a record, shared by the views so that it does not depend on their delegates
    Menu {
        id: recordMenu
        property string imagePath: ""

        MenuItem {
            text: "Open Containing Folder"
            visible: recordMenu.imagePath !== ""
            height: visible ? implicitHeight : 0
            onTriggered: Qt.openUrlExternally(Filepath.stringToUrl(Filepath.dirname(recordMenu.imagePath)))
        }
        MenuItem {
            text: "Copy Path"
            visible: recordMenu.imagePath !== ""
            height: visible ? implicitHeight : 0
            onTriggered: Clipboard.setText(recordMenu.imagePath)
        }
        MenuSeparator {
            visible: recordMenu.imagePath !== "" && root.editable
            height: visible ? implicitHeight : 0
        }
        MenuItem {
            text: "Remove Selected (" + root.selectedRows.length + ")"
            visible: root.editable
            height: visible ? implicitHeight : 0
            enabled: root.selectedRows.length > 0
            onTriggered: root.removeSelected()
        }
        MenuItem {
            text: "Remove All"
            visible: root.editable
            height: visible ? implicitHeight : 0
            onTriggered: root.removeAll()
        }
    }

    MessageDialog {
        id: errorDialog

        icon.text: MaterialIcons.error
        icon.color: "#F44336"

        title: "Different File Types"
        text: "Do not mix Meshroom project/template files and other types of files."
        standardButtons: Dialog.Ok

        parent: Overlay.overlay

        onAccepted: close()
    }
}
