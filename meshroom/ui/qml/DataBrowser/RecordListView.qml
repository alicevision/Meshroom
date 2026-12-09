import QtQuick
import QtQuick.Controls

import Controls 1.0

/**
 * RecordListView displays the records of the Data Browser as a list of thumbnails with the values of their fields.
 * The current record and the selection are those of `dataBrowser`.
 */

ListView {
    id: root

    /// The DataBrowser holding the model and the selection
    property var dataBrowser: null
    property real cellHeight: 80
    property bool displayThumbnail: true

    ScrollBar.vertical: MScrollBar {
        active: true
    }

    model: dataBrowser ? dataBrowser.recordModel : null
    // Set before the view is complete, so that it does not make the first record current on its own
    currentIndex: -1
    focus: true
    clip: true
    spacing: 2
    highlightFollowsCurrentItem: true
    keyNavigationEnabled: true
    highlightMoveDuration: 0

    /// Make the current index that of `dataBrowser` and show it
    function syncCurrentIndex() {
        if (!dataBrowser)
            return
        if (currentIndex !== dataBrowser.currentRow)
            currentIndex = dataBrowser.currentRow
        if (currentIndex >= 0 && currentIndex < count)
            positionViewAtIndex(currentIndex, ListView.Contain)
    }

    /// Return the text of the fields of `record` other than its image and its key
    function details(record) {
        var recordModel = dataBrowser ? dataBrowser.recordModel : null
        if (!recordModel || !record)
            return ""
        var lines = []
        var fields = recordModel.fields
        for (var i = 0; i < fields.length; i++) {
            var field = fields[i]
            if (field.name === recordModel.imageField || field.name === recordModel.keyField)
                continue
            var value = record[field.name]
            if (value === undefined || value === null)
                continue
            if (field.type === "bool")
                value = value ? "Yes" : "No"
            lines.push(field.label + ": " + value)
        }
        return lines.join("\n")
    }

    Component.onCompleted: syncCurrentIndex()

    // Keyboard navigation changes the current record
    onCurrentIndexChanged: {
        if (dataBrowser)
            dataBrowser.setCurrentRow(currentIndex)
    }

    // Update list item when corresponding thumbnail is computed
    Connections {
        target: ThumbnailCache
        function onThumbnailCreated(imgSource, callerID) {
            let item = root.itemAtIndex(callerID)
            if (item && item.source === imgSource) {
                item.updateThumbnail()
                return
            }
            for (let idx = 0; idx < root.count; idx++) {
                item = root.itemAtIndex(idx)
                if (item && item.source === imgSource) {
                    item.updateThumbnail()
                }
            }
        }
    }

    Keys.onPressed: function(event) {
        if (!dataBrowser)
            return
        if (event.key === Qt.Key_Delete && event.modifiers === Qt.ShiftModifier) {
            dataBrowser.removeAll()
            event.accepted = true
        } else if (event.key === Qt.Key_Delete) {
            dataBrowser.removeSelected()
            event.accepted = true
        } else if (event.key === Qt.Key_Escape) {
            dataBrowser.clearMultiSelection()
            event.accepted = true
        }
    }

    delegate: RecordDelegate {
        width: ListView.view ? ListView.view.width : 0
        height: root.cellHeight
        layoutMode: 1
        cellID: index
        imagePath: model.image
        caption: model.image ? Filepath.basename(model.image) : model.key
        details: root.details(model.record)
        displayThumbnail: root.displayThumbnail
        isCurrentItem: root.dataBrowser ? index === root.dataBrowser.currentRow : false
        isInMultiSelection: root.dataBrowser ? root.dataBrowser.selectedRows.indexOf(index) >= 0 : false

        onPressed: function(mouse) {
            root.forceActiveFocus()
            if (!root.dataBrowser)
                return
            if (mouse.button === Qt.RightButton)
                root.dataBrowser.openRecordMenu(index, imagePath)
            else
                root.dataBrowser.selectRow(index, mouse.modifiers)
        }
    }
}
