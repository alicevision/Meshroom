import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Controls 1.0
import MaterialIcons 2.2
import Utils 1.0

Pane {
    id: root

    implicitWidth: 200
    property var collection: null
    /** Viewer interactions shown by the help button (hidden if empty), see Viewer3D.interactions. */
    property var interactions: []
    readonly property bool hasImageContent: root.collection && root.collection.sceneView && root.collection.sceneView.imageLayerRef
                                          && root.collection.sceneView.imageLayerRef.source !== undefined
                                          && root.collection.sceneView.imageLayerRef.source.length > 0
    readonly property bool hasMeshContent: root.collection && root.collection.meshes.count > 0
    readonly property bool hasSfmDataContent: root.collection && root.collection.sfmData.count > 0
    readonly property bool hasDepthmapContent: root.collection && root.collection.depthmaps.count > 0
    readonly property bool hasPointContent: root.collection && root.collection.sceneView && root.collection.sceneView.pointLayerRef
                                           && root.collection.sceneView.pointLayerRef.positions.length > 0
    readonly property bool hasAnyContent: hasImageContent || hasPointContent || hasMeshContent || hasSfmDataContent || hasDepthmapContent

    padding: 0

    MouseArea {
        anchors.fill: parent
        onWheel: function(wheel) {
            wheel.accepted = true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            spacing: 1
            readonly property var sceneView: root.collection ? root.collection.sceneView : null
            readonly property var gridLayer: sceneView ? sceneView.gridLayerRef : null
            readonly property var axisLayer: sceneView ? sceneView.axisLayerRef : null

            ToggleIconButton {
                enabled: parent.gridLayer !== null
                active: parent.gridLayer ? parent.gridLayer.visible : false
                activeIcon: MaterialIcons.grid_on
                inactiveIcon: MaterialIcons.grid_off
                activeToolTip: "Hide Grid"
                inactiveToolTip: "Display Grid"
                onClicked: parent.gridLayer.visible = !parent.gridLayer.visible
            }

            ToggleIconButton {
                enabled: parent.axisLayer !== null
                active: parent.axisLayer ? parent.axisLayer.visible : false
                activeIcon: MaterialIcons.call_merge
                activeToolTip: "Hide Axis"
                inactiveToolTip: "Display Axis"
                onClicked: parent.axisLayer.visible = !parent.axisLayer.visible
            }

            ToggleIconButton {
                enabled: root.collection !== null && root.collection.boundingBoxNode !== null
                active: enabled && root.collection.showBoundingBox
                activeIcon: MaterialIcons.check_box_outline_blank
                activeToolTip: "Hide Bounding Box"
                inactiveToolTip: "Display Bounding Box"
                onClicked: root.collection.showBoundingBox = !root.collection.showBoundingBox
            }

            Item {
                Layout.fillWidth: true
            }

            MaterialToolButton {
                id: helpButton
                visible: root.interactions.length > 0
                text: MaterialIcons.help_outline
                font.pointSize: 10
                flat: true
                focusPolicy: Qt.NoFocus

                InteractionsToolTip {
                    visible: helpButton.hovered
                    delay: 300
                    interactions: root.interactions
                }
            }
        }

        CameraGroup {
            Layout.fillWidth: true
            visible: root.collection && root.collection.selectedSfmDataObject === null
            collection: root.collection
        }

        Group {
            title: "3D Objects"
            Layout.fillWidth: true
            Layout.fillHeight: true
            sidePadding: 0
            visible: hasAnyContent

            ColumnLayout {
                anchors.fill: parent
                spacing: 4

                ImageGroup3D {
                    visible: hasImageContent
                    collection: root.collection
                }

                PointGroup3D {
                    visible: hasPointContent
                    collection: root.collection
                }

                MeshesGroup3D {
                    Layout.fillHeight: hasMeshContent && !hasSfmDataContent
                    visible: hasMeshContent
                    collection: root.collection
                }

                SfmDataGroup3D {
                    Layout.fillHeight: true
                    visible: hasSfmDataContent
                    collection: root.collection
                }

                DepthmapGroup3D {
                    Layout.fillHeight: true
                    visible: hasDepthmapContent
                    collection: root.collection
                }

                Item {
                    visible: !hasSfmDataContent && !hasMeshContent && !hasDepthmapContent
                    Layout.fillHeight: true
                }
            }
        }

        Label {
            visible: root.collection && !hasAnyContent
            text: "No 3D content"
            color: Qt.darker(palette.text, 1.4)
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
        }

        Label {
            visible: !root.collection
            text: "Waiting for Viewer3D collection..."
            color: Qt.darker(palette.text, 1.4)
            horizontalAlignment: Text.AlignHCenter
            Layout.fillWidth: true
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
        }
    }
}
