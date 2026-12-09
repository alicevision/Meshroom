import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Controls 1.0
import MaterialIcons 2.2
import Utils 1.0

/**
 * RecordTableView displays the records of the Data Browser as a table: one row per record, one column per field.
 * The current record and the selection are those of `dataBrowser`.
 */

Item {
    id: root

    /// The DataBrowser holding the model and the selection
    property var dataBrowser: null
    readonly property var recordModel: dataBrowser ? dataBrowser.recordModel : null

    /// Show the current row of `dataBrowser`
    function syncCurrentIndex() {
        if (dataBrowser && dataBrowser.currentRow >= 0 && dataBrowser.currentRow < tableView.rows)
            tableView.positionViewAtRow(dataBrowser.currentRow, TableView.Contain)
    }

    /// Return the type of the field displayed in `column` ("" if unknown)
    function fieldType(column) {
        var fields = recordModel ? recordModel.fields : []
        return column >= 0 && column < fields.length ? fields[column].type : ""
    }

    Component.onCompleted: syncCurrentIndex()

    HorizontalHeaderView {
        id: header
        anchors.left: tableView.left
        anchors.right: parent.right
        anchors.top: parent.top
        syncView: tableView
        clip: true

        delegate: Label {
            text: {
                var fields = root.recordModel ? root.recordModel.fields : []
                return column >= 0 && column < fields.length ? fields[column].label : ""
            }
            padding: 4
            font.bold: true
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            background: Rectangle {
                color: Qt.darker(palette.window, 1.15)
                border.color: palette.mid
                border.width: 1
            }
        }
    }

    TableView {
        id: tableView
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        clip: true
        focus: true
        boundsMovement: Flickable.StopAtBounds
        resizableColumns: true
        model: root.recordModel

        ScrollBar.horizontal: MScrollBar {}
        ScrollBar.vertical: MScrollBar {}

        columnWidthProvider: function(column) {
            var width = explicitColumnWidth(column)
            if (width >= 0)
                return width
            switch (root.fieldType(column)) {
                case "image":
                case "file": return 240
                case "str": return 140
                default: return 90
            }
        }

        Connections {
            target: root.recordModel
            // The columns are other fields after a reset: the widths set by the user do not apply anymore
            function onModelReset() { tableView.clearColumnWidths() }
        }

        Keys.onPressed: function(event) {
            var dataBrowser = root.dataBrowser
            if (!dataBrowser)
                return
            if (event.key === Qt.Key_Up || event.key === Qt.Key_Down) {
                var row = dataBrowser.currentRow + (event.key === Qt.Key_Up ? -1 : 1)
                if (row >= 0 && row < rows) {
                    dataBrowser.selectRow(row, event.modifiers & Qt.ShiftModifier)
                    root.syncCurrentIndex()
                }
                event.accepted = true
            } else if (event.key === Qt.Key_Delete && event.modifiers === Qt.ShiftModifier) {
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

        delegate: Rectangle {
            id: cell
            readonly property bool isCurrent: root.dataBrowser ? row === root.dataBrowser.currentRow : false
            readonly property bool isSelected: root.dataBrowser ? root.dataBrowser.selectedRows.indexOf(row) >= 0 : false
            readonly property string type: root.fieldType(column)
            readonly property string value: model.display !== undefined && model.display !== null ? model.display : ""

            implicitWidth: 90
            implicitHeight: 24
            color: isCurrent ? palette.highlight : (isSelected ? Qt.alpha(palette.highlight, 0.5) : (row % 2 ? palette.alternateBase : palette.base))

            Label {
                anchors.fill: parent
                leftPadding: 4
                rightPadding: 4
                visible: cell.type !== "bool"
                text: cell.value
                elide: cell.type === "image" || cell.type === "file" ? Text.ElideMiddle : Text.ElideRight
                verticalAlignment: Text.AlignVCenter
                horizontalAlignment: cell.type === "int" || cell.type === "float" ? Text.AlignRight : Text.AlignLeft
            }

            MaterialLabel {
                anchors.centerIn: parent
                visible: cell.type === "bool" && cell.value !== ""
                text: cell.value === "True" ? MaterialIcons.check : MaterialIcons.close
                color: cell.value === "True" ? Colors.green : palette.mid
            }

            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onPressed: function(mouse) {
                    tableView.forceActiveFocus()
                    if (!root.dataBrowser)
                        return
                    if (mouse.button === Qt.RightButton)
                        root.dataBrowser.openRecordMenu(row, model.image)
                    else
                        root.dataBrowser.selectRow(row, mouse.modifiers)
                }
            }
        }
    }
}
