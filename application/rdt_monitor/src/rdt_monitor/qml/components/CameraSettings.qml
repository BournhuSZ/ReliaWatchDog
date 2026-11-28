import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var monitor
    required property Action connectionAction
    objectName: "cameraSettings"
    padding: 16
    focus: true

    background: Rectangle {
        color: popup.theme.surface
        border.color: popup.theme.border
        radius: popup.theme.radius
    }

    contentItem: ColumnLayout {
        spacing: 12

        Label {
            text: qsTr("Camera settings")
            color: popup.theme.heading
            font.bold: true
            font.pixelSize: 18
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            enabled: popup.monitor.status.canConnect

            Label { text: qsTr("Channel"); color: popup.theme.secondary }
            SpinBox {
                objectName: "cameraIndex"
                Layout.fillWidth: true
                from: 0
                to: 16
                value: popup.monitor.status.cameraIndex
                Accessible.name: qsTr("Camera channel")
                onValueModified: popup.monitor.selectCameraIndex(value)
            }

            Label { text: qsTr("Resolution"); color: popup.theme.secondary }
            ComboBox {
                objectName: "cameraResolution"
                Layout.fillWidth: true
                Accessible.name: qsTr("Capture resolution")
                model: popup.monitor.status.cameraResolutions
                currentIndex: popup.monitor.status.cameraResolution
                onActivated: index => popup.monitor.setCameraCapture(
                    index, popup.monitor.status.cameraFps, popup.monitor.status.cameraExposureMode,
                    popup.monitor.status.cameraExposureTime)
            }

            Label { text: qsTr("Capture FPS"); color: popup.theme.secondary }
            SpinBox {
                objectName: "cameraFps"
                Layout.fillWidth: true
                Accessible.name: qsTr("Capture frame rate")
                from: 0
                to: 30
                editable: true
                value: popup.monitor.status.cameraFps
                onValueModified: popup.monitor.setCameraCapture(
                    popup.monitor.status.cameraResolution, value, popup.monitor.status.cameraExposureMode,
                    popup.monitor.status.cameraExposureTime)
            }

            Label { text: qsTr("Exposure mode"); color: popup.theme.secondary }
            ComboBox {
                objectName: "cameraExposureMode"
                Layout.fillWidth: true
                Accessible.name: qsTr("Camera exposure mode")
                model: [qsTr("Keep driver setting"), qsTr("Automatic"), qsTr("Manual")]
                currentIndex: popup.monitor.status.cameraExposureMode
                onActivated: index => popup.monitor.setCameraCapture(
                    popup.monitor.status.cameraResolution, popup.monitor.status.cameraFps, index,
                    popup.monitor.status.cameraExposureTime)
            }

            Label { text: qsTr("Exposure time"); color: popup.theme.secondary }
            ComboBox {
                objectName: "cameraExposureTime"
                Layout.fillWidth: true
                enabled: popup.monitor.status.cameraExposureMode === 2
                Accessible.name: qsTr("Camera exposure time")
                model: popup.monitor.status.cameraExposures
                currentIndex: popup.monitor.status.cameraExposureTime
                onActivated: index => popup.monitor.setCameraCapture(
                    popup.monitor.status.cameraResolution, popup.monitor.status.cameraFps,
                    popup.monitor.status.cameraExposureMode, index)
            }
        }

        Label {
            Layout.fillWidth: true
            text: popup.monitor.status.cameraConnected
                ? qsTr("Disconnect the camera to edit its settings.")
                : qsTr("Settings are saved per channel and applied on connect. Set FPS to 0 for the driver default.")
            color: popup.theme.secondary
            wrapMode: Text.WordWrap
        }

        Label {
            Layout.fillWidth: true
            visible: text.length > 0
            text: popup.monitor.status.cameraFormat
            color: popup.theme.ink(popup.monitor.status.cameraTone)
            wrapMode: Text.WordWrap
        }

        RowLayout {
            ActionButton { objectName: "cameraConnectionButton"; theme: popup.theme; action: popup.connectionAction }
            ActionButton { theme: popup.theme; text: qsTr("Close"); onClicked: popup.close() }
        }
    }
}
