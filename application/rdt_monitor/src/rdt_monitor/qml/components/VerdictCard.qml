import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: card
    required property var status
    property bool compact: false
    readonly property color verdictInk: theme.ink(status.verdictTone)
    title: qsTr("Latest inspection")
    implicitHeight: compact ? 144 : 292

    GridLayout {
        anchors.fill: parent
        columns: card.compact ? 2 : 1
        columnSpacing: 10
        rowSpacing: 8

        Rectangle {
            id: badge
            objectName: "inspectionVerdictBadge"
            Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
            Layout.preferredWidth: card.compact ? 92 : 156
            Layout.preferredHeight: Layout.preferredWidth
            radius: width / 2
            color: card.theme.colors.verdictSurface
            border.width: 2
            border.color: card.verdictInk

            Item {
                id: verdictRegion
                objectName: "inspectionVerdictRegion"
                width: parent.width
                height: parent.height * 0.58

                Column {
                    anchors.centerIn: parent
                    width: parent.width - 12
                    spacing: card.compact ? 0 : 5
                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: ({normal: "✓", review: "!", defect: "×", neutral: "—"})[card.status.verdictTone]
                        color: card.verdictInk
                        font.family: "Segoe UI Symbol"
                        font.pixelSize: card.compact ? 18 : 28
                    }
                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: card.status.verdictLabel.toUpperCase()
                        color: card.verdictInk
                        font.pixelSize: {
                            const prominent = card.status.verdictTone === "normal" || card.status.verdictTone === "defect"
                            return card.compact ? (prominent ? 12 : 10) : (prominent ? 20 : 13)
                        }
                        font.bold: true
                    }
                }
            }

            Rectangle {
                id: divider
                anchors.horizontalCenter: parent.horizontalCenter
                y: Math.round(verdictRegion.height)
                width: badge.width * 0.98 - 4
                height: 1
                color: card.theme.border
            }

            Item {
                objectName: "observedCycleRegion"
                anchors.top: divider.bottom
                anchors.bottom: parent.bottom
                width: parent.width

                Column {
                    anchors.centerIn: parent
                    width: badge.width * 0.76

                    Label {
                        objectName: "observedCycleCount"
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: String(card.status.observed)
                        color: card.theme.heading
                        font.pixelSize: card.compact ? 22 : 34
                        font.bold: true
                        fontSizeMode: Text.HorizontalFit
                        minimumPixelSize: card.compact ? 11 : 15
                        Accessible.name: qsTr("Observed cycles: %1").arg(card.status.observed)
                    }
                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: qsTr("Cycles")
                        color: card.theme.secondary
                        font.pixelSize: card.compact ? 9 : 11
                        Accessible.ignored: true
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6

            Label {
                objectName: "inspectionFrameLabel"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: card.status.resultCycle ? qsTr("Frame %1").arg(card.status.resultFrame)
                                             : qsTr("No completed inspection")
                color: card.theme.secondary
                font.pixelSize: 12
                elide: Text.ElideRight
            }
            RowLayout {
                Layout.fillWidth: true
                Label { text: qsTr("Score  %1").arg(card.status.score); color: card.theme.text }
                Item { Layout.fillWidth: true }
                Label { text: card.status.evidence; color: card.theme.ink(card.status.evidenceTone); font.pixelSize: 12 }
            }
            Label {
                objectName: "scoreSaturationDetail"
                Layout.fillWidth: true
                visible: !!card.status.scoreDetail
                text: card.status.scoreDetail || ""
                color: card.theme.secondary
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
        }

        Item { Layout.fillHeight: true; visible: !card.compact }
    }
}
