import QtQuick
import QtQuick.Controls

Rectangle {
    id: badge
    required property var theme
    property string text: ""
    property string tone: "neutral"
    property real fontSize: 11
    property real horizontalPadding: 6
    implicitWidth: caption.implicitWidth + 2 * horizontalPadding
    implicitHeight: 22
    radius: 5
    color: theme.tint(tone)
    border.color: theme.outline(tone)
    Accessible.name: text
    Label {
        id: caption
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: badge.horizontalPadding
        anchors.verticalCenter: parent.verticalCenter
        text: badge.text
        color: badge.theme.ink(badge.tone)
        font.pixelSize: badge.fontSize
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
    }
}
