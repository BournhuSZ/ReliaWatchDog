import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: preview
    required property var result
    required property var monitor
    readonly property bool inkRejection: !!result?.markInkRejection
    readonly property bool photoOnly: !!result?.cyclePhoto || inkRejection
    readonly property string evidencePath: result?.evidence || ""
    readonly property var images: visible && evidencePath ? monitor.resultEvidenceImages(evidencePath) : ({})
    property string requestedImage: "roi"
    readonly property string displayedImage: images[requestedImage] ? requestedImage
        : images.roi ? "roi" : images.source ? "source" : images.map ? "map" : ""
    title: qsTr("Evidence preview")
    contentPadding: 10

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        Label {
            Layout.fillWidth: true
            visible: !!preview.result
            text: preview.inkRejection ? qsTr("Mark ink rejected")
                : preview.result ? qsTr("Cycle %1 · %2").arg(preview.result.cycle)
                .arg(preview.photoOnly ? qsTr("Cycle photo") : preview.result.verdict) : ""
            color: preview.theme.heading
            font.bold: true
            elide: Text.ElideRight
        }

        Label {
            Layout.fillWidth: true
            visible: preview.inkRejection
            text: preview.inkRejection
                ? qsTr("Frame %1 · Retained %2 · Minimum %3")
                    .arg(preview.result.frame)
                    .arg(preview.result.score == null ? "—" : qsTr("%1%").arg((preview.result.score * 100).toFixed(1)))
                    .arg(qsTr("%1%").arg((preview.result.threshold * 100).toFixed(1)))
                : ""
            wrapMode: Text.WordWrap
            color: preview.theme.text
        }

        Label {
            Layout.fillWidth: true
            visible: preview.inkRejection
            text: preview.inkRejection ? (preview.result.error || "") : ""
            wrapMode: Text.WordWrap
            color: preview.theme.secondary
        }

        RowLayout {
            Layout.fillWidth: true
            visible: !!preview.result && !preview.photoOnly
            Repeater {
                model: [
                    {key: "roi", label: qsTr("ROI")},
                    {key: "map", label: qsTr("Anomaly map")},
                    {key: "source", label: qsTr("Original frame")}
                ]
                ActionButton {
                    required property var modelData
                    objectName: "evidenceView-" + modelData.key
                    Layout.fillWidth: true
                    theme: preview.theme
                    text: modelData.label
                    horizontalPadding: 7
                    implicitHeight: 30
                    enabled: !!preview.images[modelData.key]
                    highlighted: preview.displayedImage === modelData.key
                    Accessible.checkable: true
                    Accessible.checked: highlighted
                    onClicked: preview.requestedImage = modelData.key
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: preview.theme.colors.imageBackground
            radius: 4

            Image {
                id: evidenceImage
                objectName: "timelineEvidenceImage"
                anchors.fill: parent
                anchors.margins: 6
                source: preview.images[preview.displayedImage] ?? ""
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                cache: false
                Accessible.name: preview.inkRejection ? qsTr("Camera photo of the rejected Position mark")
                    : preview.photoOnly ? qsTr("Camera photo of the selected cycle")
                    : qsTr("Evidence from the selected inspection")
            }
            Label {
                anchors.centerIn: parent
                width: parent.width - 24
                visible: evidenceImage.status !== Image.Ready
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                color: preview.theme.secondary
                text: {
                    if (evidenceImage.status === Image.Loading) return qsTr("Loading image…")
                    if (evidenceImage.status === Image.Error) return qsTr("This evidence image could not be opened.")
                    return preview.result ? qsTr("No evidence images available for this result.")
                                          : qsTr("Select a result to see its evidence.")
                }
            }
        }

        ActionButton {
            Layout.alignment: Qt.AlignRight
            visible: !!preview.evidencePath
            theme: preview.theme
            text: qsTr("Open evidence folder")
            implicitHeight: 30
            onClicked: preview.monitor.openResultEvidence(preview.evidencePath)
        }
    }
}
