import QtQuick
import QtQuick.Controls.Fusion
import QtQuick.Layouts

ItemDelegate {
    id: row
    required property var theme
    required property string timestamp
    required property string runId
    required property string message
    required property string detail
    required property int cycle
    required property int frameId
    required property string severity

    signal detailsRequested(string heading, string description)
    readonly property string metadata: [
        runId === "-" ? "" : qsTr("Run %1").arg(runId),
        cycle > 0 ? qsTr("Cycle %1").arg(cycle) : "",
        frameId >= 0 ? qsTr("Frame %1").arg(frameId) : ""
    ].filter(value => value.length > 0).join(" · ")

    objectName: "eventLogRow"
    width: ListView.view.width
    height: 20
    padding: 0
    Accessible.name: [timestamp, message, detail, metadata].join(" · ")
    Accessible.description: qsTr("Open event details")
    onClicked: detailsRequested(message, detail + (metadata.length > 0 ? "\n\n" + metadata : ""))

    contentItem: RowLayout {
        spacing: 5

        Rectangle {
            Layout.preferredWidth: 3
            Layout.preferredHeight: 12
            color: row.severity === "error" ? row.theme.colors.defect
                   : row.severity === "warning" ? row.theme.colors.review : row.theme.border
        }
        Label { text: row.timestamp; color: row.theme.secondary; font.pixelSize: 11 }
        Label {
            text: row.cycle > 0 ? qsTr("%1 #%2").arg(row.message).arg(row.cycle) : row.message
            color: row.theme.text
            font.pixelSize: 12
            Layout.preferredWidth: row.width < 420 ? 100 : 135
            elide: Text.ElideRight
        }
        Label {
            text: row.detail
            maximumLineCount: 1
            color: row.theme.secondary
            font.pixelSize: 12
            Layout.fillWidth: true
            Layout.rightMargin: 6
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }
}
