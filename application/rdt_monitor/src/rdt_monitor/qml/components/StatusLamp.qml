pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls

Item {
    id: lamp
    required property string tone
    required property string statusText
    required property var theme
    property string activeLabel: statusText
    property bool currentOnly: false
    property real illumination: 1

    readonly property var statesByColor: [
        { tone: "red", label: qsTr("Stopped"), ink: "defect", lit: "#ff574d", unlit: "#512328" },
        { tone: "amber", label: qsTr("Warning"), ink: "review", lit: "#ffc644", unlit: "#514021" },
        { tone: "green", label: qsTr("Running"), ink: "normal", lit: "#49de87", unlit: "#19452f" },
        { tone: "blue", label: qsTr("Ready"), ink: "accent", lit: "#62b7ff", unlit: "#243d59" }
    ]

    readonly property var shownStates: currentOnly ? statesByColor.filter(state => state.tone === tone) : statesByColor
    implicitWidth: 92 + housing.width
    implicitHeight: currentOnly ? 28 : 62
    Accessible.name: qsTr("Run status: %1").arg(statusText)

    Rectangle {
        id: housing
        objectName: "statusLampHousing"
        anchors.verticalCenter: parent.verticalCenter
        anchors.right: parent.right
        width: 54
        height: lamp.currentOnly ? Math.min(24, parent.height) : parent.height
        color: "#18232e"
        border.color: "#536170"
        radius: 5
    }

    onToneChanged: {
        if (flash.running)
            flash.restart()
    }

    SequentialAnimation on illumination {
        id: flash
        running: lamp.visible && lamp.Window.visibility !== Window.Minimized
        loops: Animation.Infinite

        PropertyAction { target: lamp; property: "illumination"; value: 1 }
        PauseAnimation { duration: 480 }
        NumberAnimation { to: 0; duration: 180; easing.type: Easing.InOutSine }
        PauseAnimation { duration: 540 }
        NumberAnimation { to: 1; duration: 100; easing.type: Easing.OutQuad }
    }

    Column {
        id: lenses
        width: parent.width
        height: Math.max(0, housing.height - 6)
        anchors.verticalCenter: parent.verticalCenter
        spacing: 1

        Repeater {
            model: lamp.shownStates

            Item {
                id: row
                required property var modelData
                readonly property bool selected: lamp.tone === modelData.tone

                width: lenses.width
                height: (lenses.height - (lamp.shownStates.length - 1) * lenses.spacing) / lamp.shownStates.length

                Label {
                    objectName: "statusLampLabel-" + row.modelData.tone
                    anchors.left: parent.left
                    anchors.right: lens.left
                    anchors.rightMargin: 8
                    anchors.top: lens.top
                    anchors.bottom: lens.bottom
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    text: row.selected ? lamp.activeLabel : row.modelData.label
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.pixelSize: 11
                    font.bold: row.selected
                    color: row.selected ? lamp.theme.ink(row.modelData.ink) : lamp.theme.secondary
                }

                Rectangle {
                    id: lens
                    objectName: "statusLampLens-" + row.modelData.tone
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.right: parent.right
                    anchors.rightMargin: 3
                    width: housing.width - 6
                    radius: 3
                    border.color: Qt.lighter(row.modelData.unlit, 1.18)
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.lighter(row.modelData.unlit, 1.17) }
                        GradientStop { position: 1; color: Qt.darker(row.modelData.unlit, 1.3) }
                    }

                    Rectangle {
                        objectName: "statusLampGlow-" + row.modelData.tone
                        anchors.fill: parent
                        opacity: row.selected ? 0.45 + 0.55 * lamp.illumination : 0
                        radius: 3
                        border.color: Qt.lighter(row.modelData.lit, 1.25)
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.lighter(row.modelData.lit, 1.22) }
                            GradientStop { position: 1; color: Qt.darker(row.modelData.lit, 1.28) }
                        }
                    }
                }
            }
        }
    }
}
