import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: card
    required property var monitor
    property int selectedSequence: 0
    readonly property var earlierResults: monitor.resultTimeline.status.rows.filter(row =>
        row.run === monitor.status.runId && row.cycle < monitor.status.resultCycle && row.evidence && row.score !== ""
    ).sort((first, second) => first.cycle - second.cycle)
    readonly property int selectedIndex: earlierResults.findIndex(row => row.sequence === selectedSequence)
    readonly property var selectedResult: selectedIndex >= 0 ? earlierResults[selectedIndex] : null
    readonly property int displayedCycle: selectedResult ? selectedResult.cycle : monitor.status.resultCycle
    readonly property var displayedFrame: selectedResult ? selectedResult.representativeFrame : monitor.status.resultFrame
    readonly property string selectedEvidence: selectedResult?.evidence || ""
    readonly property string displayedSource: selectedEvidence
        ? (visible ? monitor.resultRoiSource(selectedEvidence, monitor.overlayEnabled) : "") : monitor.roiSource

    contentPadding: 3

    function previous() {
        const index = selectedIndex < 0 ? earlierResults.length - 1 : selectedIndex - 1
        if (index >= 0) selectedSequence = earlierResults[index].sequence
    }

    function next() {
        const index = selectedIndex + 1
        selectedSequence = index < earlierResults.length ? earlierResults[index].sequence : 0
    }

    RowLayout {
        anchors.fill: parent
        spacing: 5

        Image {
            objectName: "inspectionRoi"
            Layout.fillWidth: true
            Layout.fillHeight: true
            source: card.displayedSource
            fillMode: Image.PreserveAspectFit
            horizontalAlignment: Image.AlignLeft
            asynchronous: true
            cache: false
            Accessible.role: Accessible.Graphic
            Accessible.name: card.displayedSource
                ? qsTr("Inspected ROI. %1").arg(inspectionDetail.text) : qsTr("Inspected ROI")
        }

        ColumnLayout {
            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
            Layout.preferredWidth: Math.max(106, inspectionDetail.implicitWidth)
            Layout.rightMargin: 6
            spacing: 4

            Label {
                id: inspectionDetail
                objectName: "inspectionRoiDetail"
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                font.pixelSize: 11
                color: card.theme.secondary
                text: card.displayedSource
                    ? qsTr("Cycle %1 · Frame %2").arg(card.displayedCycle).arg(card.displayedFrame ?? "—")
                    : (card.monitor.status.resultCycle ? qsTr("ROI unavailable") : qsTr("No inspection yet"))
            }

            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 4

                IconButton {
                    objectName: "previousInspectionRoi"
                    theme: card.theme
                    glyph: "previous"
                    compact: true
                    implicitHeight: 26
                    text: qsTr("Previous inspection")
                    enabled: card.selectedIndex < 0 ? card.earlierResults.length > 0 : card.selectedIndex > 0
                    onClicked: card.previous()
                }
                IconButton {
                    objectName: "nextInspectionRoi"
                    theme: card.theme
                    glyph: "next"
                    compact: true
                    implicitHeight: 26
                    text: qsTr("Next inspection")
                    enabled: card.selectedIndex >= 0
                    onClicked: card.next()
                }
                IconButton {
                    objectName: "inspectionRoiMap"
                    theme: card.theme
                    glyph: "map"
                    compact: true
                    implicitHeight: 26
                    checkable: true
                    checked: card.monitor.overlayEnabled
                    highlighted: checked
                    text: checked ? qsTr("Hide anomaly overlay") : qsTr("Show anomaly overlay")
                    enabled: !!card.displayedSource
                    onClicked: card.monitor.setOverlayEnabled(checked)
                }
            }
        }
    }
}
