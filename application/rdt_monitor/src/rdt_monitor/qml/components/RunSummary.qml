import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Panel {
    id: summary
    required property var status
    required property bool resetEnabled
    property bool compact: false
    readonly property int regularHeight: 80
    signal resetRequested()

    readonly property var windowCounts: status.summary
    readonly property int total: windowCounts.passed + windowCounts.failed + windowCounts.reviewed
    readonly property string dateRange: {
        if (!Number.isFinite(windowCounts.startMs)) return qsTr("—")
        const locale = Qt.locale("en_GB")
        const format = "dd-MMM-yyyy, HH:mm"
        const start = new Date(windowCounts.startMs).toLocaleString(locale, format)
        const end = Number.isFinite(windowCounts.endMs)
            ? new Date(windowCounts.endMs).toLocaleString(locale, format) : qsTr("—")
        return qsTr("%1 ~ %2").arg(start).arg(end)
    }
    readonly property var outcomes: [
        { label: qsTr("Pass"), count: windowCounts.passed, tone: "normal" },
        { label: qsTr("Fail"), count: windowCounts.failed, tone: "defect" },
        { label: qsTr("Review"), count: windowCounts.reviewed, tone: "review" }
    ]
    readonly property string chartDetails: {
        const distribution = total > 0
            ? qsTr("Pass %1 · Fail %2 · Review %3").arg(windowCounts.passed).arg(windowCounts.failed).arg(windowCounts.reviewed)
            : qsTr("No completed inspections")
        const yieldText = total > 0 ? "\n" + qsTr("Yield %1%").arg((100 * windowCounts.passed / total).toFixed(1)) : ""
        const coverage = qsTr("%1 inspected · %2 pending · %3 uninspected")
            .arg(status.inspected).arg(status.pending).arg(status.uninspected)
        return distribution + yieldText + (windowCounts.reset ? "" : "\n" + coverage)
    }

    contentPadding: compact ? 4 : 5
    implicitHeight: compact ? 28 : regularHeight
    color: theme.colors.raised
    radius: 6
    RowLayout {
        anchors.fill: parent
        visible: summary.compact
        spacing: 8

        Label {
            text: qsTr("Run summary · %1 cycles").arg(summary.status.observed)
            color: summary.theme.heading
            font.bold: true
            font.pixelSize: 11
        }

        Rectangle {
            objectName: "focusRunSummaryBar"
            Layout.fillWidth: true
            Layout.preferredHeight: 9
            color: summary.theme.colors.neutralBorder
            radius: height / 2
            clip: true
            Accessible.role: Accessible.Graphic
            Accessible.name: qsTr("Inspection results distribution")
            Accessible.description: summary.chartDetails
            ToolTip.visible: barHover.hovered
            ToolTip.text: summary.chartDetails
            HoverHandler { id: barHover }

            Row {
                anchors.fill: parent
                Repeater {
                    model: summary.outcomes
                    Rectangle {
                        required property var modelData
                        width: summary.total ? parent.width * modelData.count / summary.total : 0
                        height: parent.height
                        color: summary.theme.ink(modelData.tone)
                    }
                }
            }
        }

        RowLayout {
            visible: summary.total > 0
            spacing: 6
            Repeater {
                model: summary.outcomes
                Label {
                    required property var modelData
                    text: qsTr("%1 %2").arg(modelData.label).arg(modelData.count)
                    color: summary.theme.ink(modelData.tone)
                    font.pixelSize: 10
                }
            }
        }
        Label {
            visible: summary.total === 0
            text: qsTr("No inspections yet")
            color: summary.theme.secondary
            font.pixelSize: 10
        }
    }

    ColumnLayout {
        anchors.fill: parent
        visible: !summary.compact
        spacing: 1

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Label {
                objectName: "summaryDateRange"
                Layout.fillWidth: true
                text: summary.dateRange
                color: summary.theme.secondary
                font.pixelSize: summary.compact ? 9 : 10
                elide: Text.ElideRight
                Accessible.name: qsTr("Run summary time range, local time: %1").arg(text)
                ToolTip.visible: rangeHover.hovered
                ToolTip.text: Accessible.name
                HoverHandler { id: rangeHover }
            }
            IconButton {
                objectName: "resetRunSummary"
                theme: summary.theme
                glyph: "restart"
                compact: true
                text: qsTr("Reset run summary")
                implicitHeight: summary.compact ? 18 : 22
                enabled: summary.resetEnabled && summary.total > 0
                ToolTip.text: qsTr("Reset summary counts and start a new time range")
                onClicked: summary.resetRequested()
            }
        }

        Label {
            objectName: "runSummaryEmpty"
            Layout.fillWidth: true
            Layout.fillHeight: true
            verticalAlignment: Text.AlignVCenter
            visible: summary.total === 0
            text: qsTr("No inspections yet")
            color: summary.theme.secondary
            font.pixelSize: 11
        }

        ColumnLayout {
            objectName: "yieldChart"
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 1
            visible: summary.total > 0
            Accessible.role: Accessible.Graphic
            Accessible.name: qsTr("Unqualified inspection distribution")
            Accessible.description: summary.chartDetails
            ToolTip.visible: chartHover.hovered
            ToolTip.text: summary.chartDetails
            HoverHandler { id: chartHover }

            Repeater {
                model: summary.outcomes
                RowLayout {
                    id: outcome
                    required property var modelData
                    readonly property real fraction: summary.total > 0 ? modelData.count / summary.total : 0

                    objectName: "yieldRow"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 6

                    Label {
                        text: outcome.modelData.label
                        Layout.preferredWidth: 39
                        color: summary.theme.text
                        font.pixelSize: summary.compact ? 10 : 11
                    }
                    Rectangle {
                        objectName: "yieldTrack"
                        Layout.fillWidth: true
                        Layout.preferredHeight: summary.compact ? 9 : 10
                        radius: height / 2
                        color: Qt.tint(summary.theme.border, Qt.rgba(summary.color.r, summary.color.g, summary.color.b, 0.55))
                        Rectangle {
                            objectName: "yieldSegment"
                            width: parent.width * outcome.fraction
                            height: parent.height
                            radius: Math.min(height, width) / 2
                            color: summary.theme.ink(outcome.modelData.tone)
                        }
                    }
                    Label {
                        objectName: "yieldPercentage"
                        Layout.preferredWidth: 42
                        horizontalAlignment: Text.AlignRight
                        text: qsTr("%1%").arg((outcome.fraction * 100).toLocaleString(Qt.locale(), "f", 1))
                        color: summary.theme.text
                        font.pixelSize: summary.compact ? 10 : 11
                        font.bold: true
                    }
                }
            }
        }
    }
}
