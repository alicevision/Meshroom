import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import meshViewer
import "Inspector3DUtils.js" as Inspector3DUtils

import MaterialIcons 2.2

/**
 * ListView delegate for one entry of a LayerList: selection bar, visibility toggle, advanced toggle,
 * loading/remove button, label, fit / picking buttons and an optional expandable advanced section.
 *
 * @p advancedComponent root item must declare `property var entry`; it is bound to this row's entry.
 */
MouseArea {
    id: root

    required property int index
    required property string label

    /** SceneObjectCollection holding layerList, used to show only this row's layer on Ctrl+click. */
    property var collection: null
    property LayerList layerList: null
    property bool showPicking: false
    property Component advancedComponent: null
    property bool expanded: false

    readonly property var entry: {
        if (!layerList)
        {
            return null
        }

        // entryAt() is not notifiable: depend on revision to re-evaluate when entries are (re)created
        layerList.revision
        return layerList.entryAt(index)
    }
    readonly property var entryLayer: entry ? entry.layer : null
    readonly property bool loading: entry ? entry.loading : false
    readonly property bool isCurrent: ListView.isCurrentItem
    // Active orbit motion of the target SceneView, or null while looking through an SfM camera
    readonly property var orbit: layerList && layerList.sceneView && layerList.sceneView.motionInfo instanceof OrbitMotionInfo
                                 ? layerList.sceneView.motionInfo : null

    hoverEnabled: true
    height: content.implicitHeight

    onClicked: ListView.view.currentIndex = index

    ColumnLayout {
        id: content
        width: parent.width
        spacing: 3

        RowLayout {
            Layout.fillWidth: true
            spacing: 4

            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 2
                color: root.isCurrent ? palette.highlight
                     : root.containsMouse ? Qt.darker(palette.highlight, 1.5)
                     : "transparent"
            }

            // Visibility first, so that it is aligned in all the groups (like a layer editor)
            ToggleIconButton {
                enabled: root.entryLayer !== null
                active: root.entryLayer ? root.entryLayer.visible : true
                activeIcon: MaterialIcons.visibility
                inactiveIcon: MaterialIcons.visibility_off
                activeToolTip: "Visible (Ctrl+Click: Show Only This Layer)"
                inactiveToolTip: "Hidden (Ctrl+Click: Show Only This Layer)"
                onClicked: {
                    if ((pressModifiers & Qt.ControlModifier) && root.collection)
                    {
                        root.collection.showOnly(root.entryLayer)
                    }
                    else
                    {
                        root.entryLayer.visible = !root.entryLayer.visible
                    }
                }
            }

            // The space of the advanced toggle is kept without advanced settings, to align the labels
            Item {
                implicitWidth: advancedButton.implicitWidth
                implicitHeight: advancedButton.implicitHeight

                ToggleIconButton {
                    id: advancedButton
                    anchors.fill: parent
                    visible: root.advancedComponent !== null
                    enabled: !root.loading
                    active: root.expanded
                    inactiveOpacity: 1.0
                    activeIcon: MaterialIcons.keyboard_arrow_down
                    inactiveIcon: MaterialIcons.keyboard_arrow_right
                    activeToolTip: "Hide Advanced"
                    inactiveToolTip: "Show Advanced"
                    onClicked: root.expanded = !root.expanded
                }
            }

            LoadingRemoveButton {
                loading: root.loading
                onRemoveRequested: root.layerList.remove(root.index)
            }

            Label {
                Layout.fillWidth: true
                text: root.label.length > 0 ? root.label : Inspector3DUtils.randomLabel(root.index, root.layerList.typeName)
                color: palette.text
                elide: Text.ElideMiddle
                font.weight: root.isCurrent ? Font.DemiBold : Font.Normal
                topPadding: 3
                bottomPadding: topPadding
            }

            MaterialToolButton {
                enabled: root.entryLayer !== null && !root.loading && root.orbit !== null
                text: MaterialIcons.center_focus_strong
                font.pointSize: 10
                flat: true
                ToolTip.text: "Fit Camera to Layer"
                onClicked: {
                    const boundingBox = root.entryLayer.boundingBox()
                    if (boundingBox.valid)
                    {
                        root.orbit.fit(boundingBox)
                    }
                }
            }

            ToggleIconButton {
                visible: root.showPicking
                enabled: root.entryLayer !== null
                active: root.entryLayer ? root.entryLayer.picking : true
                activeIcon: MaterialIcons.touch_app
                activeToolTip: "Pickable"
                inactiveToolTip: "Not Pickable"
                onClicked: root.entryLayer.picking = !root.entryLayer.picking
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 8
            active: root.expanded && root.entry !== null
            visible: active
            sourceComponent: root.advancedComponent
            onLoaded: item.entry = Qt.binding(() => root.entry)
        }
    }
}
