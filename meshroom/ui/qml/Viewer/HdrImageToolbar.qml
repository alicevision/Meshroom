import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Controls 1.0
import MaterialIcons 2.2
import Utils 1.0

FloatingPane {
    id: root
    anchors.margins: 0
    padding: 5
    radius: 0

    property real gainDefaultValue: 1.0
    property real gammaDefaultValue: 1.0
    property string pixelCoordinatesPlaceholder: "--"


    property real slidersPowerValue: 4.0
    property real gainValue: Math.pow(gainCtrl.value, slidersPowerValue).toFixed(2)
    property real gammaValue: Math.pow(gammaCtrl.value, slidersPowerValue).toFixed(2)
    property alias channelModeValue: channelsCtrl.value
    property bool unpremultiplyValue: unpremultiplyCtrl.checked && unpremultiplyCtrl.enabled
    property variant colorRGBA: null
    property variant mousePosition: ({x:0, y:0})

    property bool colorPickerVisible: true
    property bool unpremultiplyVisible: true

    property variant userDefinedXPixel: null
    property variant userDefinedYPixel: null

    background: Rectangle { color: root.palette.window }

    function resetDefaultValues() {
        gainCtrl.value = root.gainDefaultValue
        gammaCtrl.value = root.gammaDefaultValue
    }

    function resetPixelCoordinates() {
        if(userDefinedXPixel !== null) { userDefinedXPixel = null }
        if(userDefinedYPixel !== null) { userDefinedYPixel = null }        
    }

    function toggleChannel(channelName, defaultChannel) {
        /* 
            toggle channelBox to the given channelName.
            If the channel is already set, the defaultChannel is set

         */
        if (!setChannel(channelName)) {
            setChannel(defaultChannel)
        }
    }

    function setChannel(channelName) {
        /* 
            set the given channel in the combobox
         */
        if (channelName === channelsCtrl.value) {
            return false
        }

        const channelIndex = channelsCtrl.channels.indexOf(channelName)
        if (channelIndex === -1 ) { 
            return false 
        }

        channelsCtrl.currentIndex = channelIndex
        return true
    }

    onMousePositionChanged: {
        resetPixelCoordinates()
    }

    DoubleValidator {
        id: doubleValidator
        locale: 'C'  // Use '.' decimal separator disregarding of the system locale
    }

    RowLayout {
        id: toolLayout
        anchors.fill: parent

        // Channel mode
        ComboBox {
            id: channelsCtrl

            // Set min size to 4 characters + one margin for the combobox
            Layout.minimumWidth: 5.0 * Qt.application.font.pixelSize
            Layout.preferredWidth: Layout.minimumWidth
            flat: true

            property var channels: ["rgba", "rgb", "r", "g", "b","a"]
            property string value: channels[currentIndex]

            onValueChanged: {
                currentIndex = channels.indexOf(value)
            }

            model: channels
        }

        MaterialToolButton {
            id: unpremultiplyCtrl
            ToolTip.text: "Display Unpremultiplied Colors"
            text: MaterialIcons.invert_colors
            font.pointSize: 13
            padding: 5
            Layout.minimumWidth: 0
            checkable: true
            checked: false
            enabled: channelsCtrl.value !== "rgba"
            visible: unpremultiplyVisible
        }

        // Gain slider
        RowLayout {
            spacing: 5

            ToolButton {
                text: "Gain"

                ToolTip.visible: ToolTip.text && hovered
                ToolTip.delay: 100
                ToolTip.text: "Reset Gain"

                onClicked: {
                    gainLabel.text = gainDefaultValue
                    gainCtrl.value = gainLabel.text
                }
            }
            ExpressionTextField {
                id: gainLabel

                ToolTip.visible: ToolTip.text && hovered
                ToolTip.delay: 100
                ToolTip.text: "Color Gain (in linear colorspace)"

                text: gainValue
                Layout.preferredWidth: textMetrics_gainValue.width
                selectByMouse: true
                onAccepted: {
                    if (!gainLabel.hasExprError) {
                        if (gainLabel.text <= 0) {
                            gainLabel.evaluatedValue = 0
                            gainCtrl.value = gainLabel.evaluatedValue
                        } else {
                            gainCtrl.value = Math.pow(Number(gainLabel.evaluatedValue), 1.0 / slidersPowerValue)
                        }
                    }
                }
            }
            ThinSlider {
                id: gainCtrl
                Layout.fillWidth: true
                from: 0.01
                to: 2
                value: gainDefaultValue
                stepSize: 0.01
                onMoved: {
                    gainLabel.text = Math.pow(value, slidersPowerValue).toFixed(2)
                }
            }
        }

        // Gamma slider
        RowLayout {
            spacing: 5

            ToolButton {
                text: "γ"

                ToolTip.visible: ToolTip.text && hovered
                ToolTip.delay: 100
                ToolTip.text: "Reset Gamma"

                onClicked: {
                    gammaLabel.text = gammaDefaultValue
                    gammaCtrl.value = gammaLabel.text
                }
            }
            ExpressionTextField {
                id: gammaLabel

                ToolTip.visible: ToolTip.text && hovered
                ToolTip.delay: 100
                ToolTip.text: "Apply Gamma (after Gain and in linear colorspace)"

                text: gammaValue
                Layout.preferredWidth: textMetrics_gainValue.width
                selectByMouse: true
                onAccepted: {
                    if (!gammaLabel.hasExprError) {
                        if (gammaLabel.evaluatedValue <= 0) {
                            gammaLabel.evaluatedValue = 0
                            gammaCtrl.value = gammaLabel.evaluatedValue
                        } else {
                            gammaCtrl.value = Math.pow(Number(gammaLabel.evaluatedValue), 1.0 / slidersPowerValue)
                        }
                    }
                }
            }
            ThinSlider {
                id: gammaCtrl
                Layout.fillWidth: true
                from: 0.01
                to: 2
                value: gammaDefaultValue
                stepSize: 0.01
                onMoved: {
                    gammaLabel.text = Math.pow(value, slidersPowerValue).toFixed(2)
                }
            }
        }

        RowLayout {

            Label {
                text: "x"
            }
            TextField {
                id: xPixel
                text: root.mousePosition ? root.mousePosition.x : null
                Layout.preferredWidth: 40
                placeholderText: pixelCoordinatesPlaceholder
                validator: IntValidator { bottom: 0 }
                onTextEdited: {
                    const xPixelValue = parseInt(xPixel.text)
                    userDefinedXPixel = Number.isNaN(xPixelValue) ? null : xPixelValue
                }
            }
            Label {
                text: "y"
            }
            TextField {
                id: yPixel
                text: root.mousePosition ? root.mousePosition.y : null
                Layout.preferredWidth: 40
                placeholderText: pixelCoordinatesPlaceholder
                validator: IntValidator { bottom: 0 }
                onTextEdited: {
                    const yPixelValue = parseInt(yPixel.text)
                    userDefinedYPixel = Number.isNaN(yPixelValue) ? null : yPixelValue
                }
            }

        }

        Rectangle {
            visible: colorPickerVisible
            Layout.preferredWidth: 20
            implicitWidth: 20
            implicitHeight: parent.height
            color: root.colorRGBA ? Qt.rgba(red.value_gamma, green.value_gamma, blue.value_gamma, 1.0) : "black"
        }

        // RGBA colors
        RowLayout {
            spacing: 1
            visible: colorPickerVisible

            TextField {
                id: red
                property real value: root.colorRGBA ? root.colorRGBA.x : 0.0
                property real value_gamma: Math.pow(value, 1.0 / 2.2)
                text: root.colorRGBA ? value.toFixed(6) : "--"

                Layout.preferredWidth: textMetrics_colorValue.width
                selectByMouse: true
                validator: doubleValidator
                horizontalAlignment: TextInput.AlignLeft
                readOnly: true
                // autoScroll: When the text is too long, display the left part
                // (with the most important values and cut the floating point details)
                autoScroll: false

                Rectangle {
                    anchors.verticalCenter: parent.bottom
                    width: parent.width
                    height: 3
                    color: Qt.rgba(red.value_gamma, 0.0, 0.0, 1.0)
                }
            }
            TextField {
                id: green
                property real value: root.colorRGBA ? root.colorRGBA.y : 0.0
                property real value_gamma: Math.pow(value, 1.0/2.2)
                text: root.colorRGBA ? value.toFixed(6) : "--"
                
                Layout.preferredWidth: textMetrics_colorValue.width
                selectByMouse: true
                validator: doubleValidator
                horizontalAlignment: TextInput.AlignLeft
                readOnly: true
                // autoScroll: When the text is too long, display the left part
                // (with the most important values and cut the floating point details)
                autoScroll: false

                Rectangle {
                    anchors.verticalCenter: parent.bottom
                    width: parent.width
                    height: 3
                    color: Qt.rgba(0.0, green.value_gamma, 0.0, 1.0)
                }
            }
            TextField {
                id: blue
                property real value: root.colorRGBA ? root.colorRGBA.z : 0.0
                property real value_gamma: Math.pow(value, 1.0 / 2.2)
                text: root.colorRGBA ? value.toFixed(6) : "--"
                
                Layout.preferredWidth: textMetrics_colorValue.width
                selectByMouse: true
                validator: doubleValidator
                horizontalAlignment: TextInput.AlignLeft
                readOnly: true
                // autoScroll: When the text is too long, display the left part
                // (with the most important values and cut the floating point details)
                autoScroll: false

                Rectangle {
                    anchors.verticalCenter: parent.bottom
                    width: parent.width
                    height: 3
                    color: Qt.rgba(0.0, 0.0, blue.value_gamma, 1.0)
                }
            }
            TextField {
                id: alpha
                property real value: root.colorRGBA ? root.colorRGBA.w : 0.0
                property real value_gamma: Math.pow(value, 1.0 / 2.2)
                text: root.colorRGBA ? value.toFixed(6) : "--"
                
                Layout.preferredWidth: textMetrics_colorValue.width
                selectByMouse: true
                validator: doubleValidator
                horizontalAlignment: TextInput.AlignLeft
                readOnly: true
                // autoScroll: When the text is too long, display the left part
                // (with the most important values and cut the floating point details)
                autoScroll: false

                Rectangle {
                    anchors.verticalCenter: parent.bottom
                    width: parent.width
                    height: 3
                    color: Qt.rgba(alpha.value_gamma, alpha.value_gamma, alpha.value_gamma, 1.0)
                }
            }
        }
    }
    TextMetrics {
        id: textMetrics_colorValue
        font: red.font
        text: "1.2345"  // Use one more than expected to get the correct value (probably needed due to TextField margin)
    }
    TextMetrics {
        id: textMetrics_gainValue
        font: gainLabel.font
        text: "1.2345"
    }
}
