import QtQuick
import QtQuick.Controls.Fusion
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    property string heading
    property string description

    objectName: "eventLogDetails"
    anchors.centerIn: Overlay.overlay
    width: Math.min(520, parent ? parent.width - 24 : 520)
    height: Math.min(detailsContent.implicitHeight + topPadding + bottomPadding, parent ? parent.height - 24 : 480)
    modal: true
    focus: true
    padding: 16

    background: Rectangle {
        color: popup.theme.surface
        border.color: popup.theme.border
        radius: popup.theme.radius
    }
    contentItem: ColumnLayout {
        id: detailsContent
        spacing: 12
        Label {
            Layout.fillWidth: true
            text: popup.heading
            textFormat: Text.PlainText
            wrapMode: Text.WordWrap
            color: popup.theme.heading
            font.bold: true
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: body.implicitHeight
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            TextArea {
                id: body
                objectName: "eventLogDetailText"
                text: popup.description
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                readOnly: true
                selectByMouse: true
                color: popup.theme.text
                background: null
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            ActionButton {
                objectName: "copyEventDetails"
                theme: popup.theme
                text: qsTr("Copy details")
                onClicked: {
                    body.selectAll()
                    body.copy()
                    body.deselect()
                }
            }
            ActionButton { theme: popup.theme; text: qsTr("Close"); onClicked: popup.close() }
        }
    }
}
