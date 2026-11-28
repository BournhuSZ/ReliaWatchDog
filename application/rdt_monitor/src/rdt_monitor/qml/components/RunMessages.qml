import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: panel
    required property var status

    readonly property string faultText: status.fault || (status.cameraState === "Fault" ? qsTr("Camera fault") : "")
    readonly property string tone: status.defects > 0 ? "defect"
                                   : faultText || status.coverageWarning || status.synchronizationLost || status.markReturnWarning
                                     || status.cyclePhotosMissed > 0 ? "review" : "neutral"

    title: qsTr("Messages")
    color: theme.tint(tone)
    border.color: theme.outline(tone)
    contentPadding: 10

    ScrollView {
        id: messages
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: messages.availableWidth
            spacing: 5

            Label {
                objectName: "inspectionAlert"
                visible: panel.tone !== "neutral"
                Layout.fillWidth: true
                text: [
                    panel.status.defects > 0 ? qsTr("DEFECT ALARM: %1 (latched)").arg(panel.status.defects) : "",
                    panel.status.coverageWarning,
                    panel.status.markReturnWarning,
                    panel.status.cyclePhotosMissed > 0
                        ? qsTr("Cycle photos missed: %1. %2")
                            .arg(panel.status.cyclePhotosMissed).arg(panel.status.cyclePhotosError) : "",
                    panel.faultText,
                    panel.status.synchronizationLost && panel.status.synchronization !== panel.faultText
                        ? panel.status.synchronization : ""
                ].filter(message => !!message).join("\n")
                color: panel.theme.ink(panel.tone)
                font.pixelSize: 12
                font.weight: Font.DemiBold
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                Accessible.name: text
            }

            Label {
                objectName: "synchronizationProgress"
                Layout.fillWidth: true
                visible: text.length > 0
                text: panel.status.synchronizationLost ? panel.status.synchronizationDetail
                      : panel.status.markerStableFrames > 0
                      ? qsTr("%1 · %2 stable frames required per marker state")
                        .arg(panel.status.synchronization).arg(panel.status.markerStableFrames)
                      : panel.status.synchronization
                color: panel.theme.text
                font.pixelSize: 12
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                Accessible.name: text
            }
        }
    }
}
