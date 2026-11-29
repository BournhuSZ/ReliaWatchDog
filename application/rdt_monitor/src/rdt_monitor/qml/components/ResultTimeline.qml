import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Window {
    id: timeline
    required property var theme
    required property var monitor
    required property bool exportEnabled
    readonly property var timelineStatus: monitor.resultTimeline.status
    readonly property var historyStatus: monitor.resultTimeline.historyStatus
    property string familyFilter: ""
    property string uutFilter: ""
    property string runFilter: ""
    property bool awaitingTime: true
    property real nowMs: Date.now()
    readonly property var timeRanges: [
        {text: qsTr("Last run"), minutes: -2},
        {text: qsTr("Last hour"), minutes: 60},
        {text: qsTr("Select range…"), minutes: -1}
    ]
    readonly property int lastRunIndex: 0
    readonly property int timeRange: timeRanges[timeFilter.currentIndex]?.minutes ?? 0
    readonly property bool hasCustomBounds: Number.isFinite(fromTime.timestampMs) || Number.isFinite(toTime.timestampMs)
    readonly property real fromMs: timeRange === -1 && Number.isFinite(fromTime.timestampMs)
        ? fromTime.timestampMs
        : (timeRange > 0 ? nowMs - timeRange * 60000 : -Infinity)
    readonly property real toMs: timeRange === -1 && Number.isFinite(toTime.timestampMs)
        ? toTime.timestampMs + 59999 : Infinity
    readonly property bool validRange: fromMs <= toMs
    readonly property var familyChoices: historyStatus.families || []
    readonly property var uutChoices: historyStatus.uuts || []
    readonly property var visibleResults: historyStatus.rows || []
    readonly property var oldestVisible: visibleResults[visibleResults.length - 1] ?? null
    readonly property var newestVisible: visibleResults[0] ?? null
    property int selectedSequence: 0
    readonly property int selectedIndex: {
        const index = visibleResults.findIndex(point => point.sequence === selectedSequence)
        return index >= 0 ? index : visibleResults.length ? 0 : -1
    }
    readonly property var selectedResult: selectedIndex >= 0 ? visibleResults[selectedIndex] : null

    onFromMsChanged: if (visible && !awaitingTime) applyFilters()
    onToMsChanged: if (visible && !awaitingTime) applyFilters()

    function selectResult(index: int) {
        selectedSequence = visibleResults[index].sequence
        resultList.positionViewAtIndex(index, ListView.Contain)
    }
    function settleFilter() {
        applyFilters()
        if (selectedIndex >= 0) selectResult(selectedIndex)
        else selectedSequence = 0
    }

    function applyFilters() {
        const customBoundsEntered = timeRange !== -1 || Number.isFinite(fromTime.timestampMs)
            || Number.isFinite(toTime.timestampMs)
        monitor.resultTimeline.filterHistory(
            !awaitingTime && fromMs <= toMs && customBoundsEntered && (timeRange !== -2 || !!runFilter),
            timeRange === -2 ? runFilter : "",
            fromMs, toMs, familyFilter, uutFilter, failuresOnly.checked
        )
    }
    function tone(verdict) {
        return verdict === "Defect detected" ? theme.colors.defect
            : verdict === "No defect detected" ? theme.colors.normal
            : verdict === "Needs review" || verdict === "Mark ink rejected" ? theme.colors.review : theme.secondary
    }
    title: qsTr("Results timeline")
    color: theme.background
    transientParent: null
    modality: Qt.NonModal
    width: 1050
    height: 700
    minimumWidth: 720
    minimumHeight: 480

    function open() {
        if (visibility === Window.Minimized)
            showNormal()
        else
            show()
        raise()
        requestActivate()
    }

    Shortcut {
        sequence: "Escape"
        enabled: !fromTime.pickerOpen && !toTime.pickerOpen
        onActivated: timeline.close()
    }
    Timer {
        interval: 5000
        running: timeline.visible && timeline.timeRange > 0
        repeat: true
        onTriggered: timeline.nowMs = Date.now()
    }
    Connections {
        target: timeline.monitor.resultTimeline
        function onHistoryChanged() {
            if (timeline.visible && !timeline.awaitingTime && timeline.timeRange === -2
                    && timeline.runFilter !== timeline.historyStatus.latestRun) {
                timeline.runFilter = timeline.historyStatus.latestRun
                timeline.settleFilter()
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: qsTr("Recording time · local time zone · up to 500 matching results."); color: timeline.theme.secondary; wrapMode: Text.WordWrap }
            ActionButton { objectName: "timelineExport"; theme: timeline.theme; text: qsTr("Export CSV…"); enabled: timeline.exportEnabled && timeline.timelineStatus.count > 0; onClicked: monitor.exportResults() }
        }
        Label { visible: !!timeline.timelineStatus.error; Layout.fillWidth: true; text: timeline.timelineStatus.error; color: timeline.theme.colors.defect; wrapMode: Text.WordWrap }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 85; color: timeline.theme.surface; border.color: timeline.theme.border
            Canvas {
                id: chart
                anchors.fill: parent; anchors.margins: 12
                onWidthChanged: requestPaint()
                Connections { target: timeline; function onVisibleResultsChanged() { chart.requestPaint() } }
                onPaint: {
                    var ctx = getContext("2d"); ctx.clearRect(0,0,width,height)
                    if (!timeline.oldestVisible) return
                    var first = timeline.oldestVisible.time, last = timeline.newestVisible.time
                    ctx.strokeStyle = timeline.theme.border; ctx.beginPath(); ctx.moveTo(0,height/2); ctx.lineTo(width,height/2); ctx.stroke()
                    var ordered = timeline.visibleResults.slice().sort(function(a,b) {
                        function rank(v) { return v === "Defect detected" ? 3 : v === "Needs review" ? 2 : v === "Uninspected" ? 1 : 0 }
                        return rank(a.verdict) - rank(b.verdict)
                    })
                    for (var i=0;i<ordered.length;i++) {
                        var point = ordered[i], x = 5 + (last > first ? (point.time-first)/(last-first) : 0.5)*(width-10)
                        ctx.fillStyle = timeline.tone(point.verdict); ctx.fillRect(x-2,8,4,height-16)
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: function(mouse) {
                        if (!timeline.oldestVisible || !resultList.count) return
                        var first = timeline.oldestVisible.time, last = timeline.newestVisible.time
                        var time = first + Math.max(0,Math.min(1,(mouse.x-5)/(width-10)))*(last-first)
                        var best = 0, distance = Infinity
                        for (var i=0;i<resultList.count;i++) {
                            var difference = Math.abs(resultList.model[i].time-time)
                            if (difference < distance) { best=i; distance=difference }
                        }
                        timeline.selectResult(best)
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Label { text: timeline.oldestVisible?.localTime || qsTr("No matching results"); color: timeline.theme.secondary; font.pixelSize: 11; Layout.fillWidth: true }
            Label { text: timeline.newestVisible?.localTime || ""; color: timeline.theme.secondary; font.pixelSize: 11 }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ComboBox {
                id: timeFilter
                objectName: "timelineTimeFilter"
                Layout.fillWidth: true
                model: timeline.timeRanges
                textRole: "text"
                currentIndex: -1
                displayText: timeline.awaitingTime ? qsTr("Select a time range…") : currentText
                Accessible.name: qsTr("Filter by recording time")
                onActivated: {
                    timeline.awaitingTime = false
                    timeline.nowMs = Date.now()
                    if (timeline.timeRange === -2) monitor.resultTimeline.loadHistory()
                    timeline.runFilter = timeline.historyStatus.latestRun
                    timeline.settleFilter()
                }
            }
            ComboBox {
                objectName: "timelineFamilyFilter"
                Layout.fillWidth: true
                model: [qsTr("All families"), ...timeline.familyChoices]
                currentIndex: timeline.familyChoices.indexOf(timeline.familyFilter) + 1
                Accessible.name: qsTr("Filter by UUT family")
                onActivated: function(index) {
                    timeline.familyFilter = timeline.familyChoices[index - 1] || ""
                    timeline.uutFilter = ""
                    timeline.settleFilter()
                }
            }
            ComboBox {
                objectName: "timelineUutFilter"
                Layout.fillWidth: true
                model: [qsTr("All UUTs"), ...timeline.uutChoices]
                currentIndex: timeline.uutChoices.indexOf(timeline.uutFilter) + 1
                Accessible.name: qsTr("Filter by UUT")
                onActivated: function(index) {
                    timeline.uutFilter = timeline.uutChoices[index - 1] || ""
                    timeline.settleFilter()
                }
            }
        }
        RowLayout {
            visible: timeline.timeRange === -1
            Layout.fillWidth: true
            Label { text: qsTr("Local time"); color: timeline.theme.secondary }
            TimelineDateTimePicker {
                id: fromTime
                objectName: "timelineFromTime"
                theme: timeline.theme
                Layout.fillWidth: true
                fieldLabel: qsTr("From")
            }
            TimelineDateTimePicker {
                id: toTime
                objectName: "timelineToTime"
                theme: timeline.theme
                Layout.fillWidth: true
                fieldLabel: qsTr("To")
            }
        }
        Label {
            visible: !timeline.validRange
            text: qsTr("The end time must be at or after the start time.")
            color: timeline.theme.colors.review
        }
        RowLayout {
            CheckBox {
                id: failuresOnly
                objectName: "timelineFailuresOnly"
                text: "Failures only"
                onToggled: timeline.settleFilter()
            }
            Label { text: "Pass"; color: timeline.theme.colors.normal }
            Label { text: "Review"; color: timeline.theme.colors.review }
            Label { text: "Fail"; color: timeline.theme.colors.defect }
            Label { text: qsTr("%1 shown · %2 matched · %3 recorded").arg(timeline.visibleResults.length).arg(timeline.historyStatus.matched).arg(timeline.historyStatus.count); color: timeline.theme.secondary; Layout.fillWidth: true }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10

            ListView {
                id: resultList
                objectName: "timelineResultList"
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 2
                model: timeline.visibleResults
                keyNavigationEnabled: false
                ScrollBar.vertical: ScrollBar {}
                Label {
                    objectName: "timelineEmptyMessage"
                    anchors.centerIn: parent
                    visible: parent.count === 0
                    text: timeline.awaitingTime ? qsTr("Select a time range to view saved results.")
                        : timeline.timeRange === -1 && !timeline.hasCustomBounds
                          ? qsTr("Select a start or end time.") : qsTr("No matching results")
                    color: timeline.theme.secondary
                }
                delegate: ItemDelegate {
                    id: resultRow
                    required property int index
                    required property var modelData
                    readonly property string resultLabel: modelData.markInkRejection ? qsTr("Mark ink rejected")
                        : modelData.cyclePhoto ? qsTr("Cycle photo") : modelData.verdict
                    readonly property string modeLabel: modelData.runMode === "count_and_save"
                        ? qsTr("Counting and saving image")
                        : modelData.inspection_frames === 1 ? qsTr("Single frame")
                        : modelData.inspection_frames === 3 ? qsTr("Three frames · vote")
                        : qsTr("Count and inspect")
                    readonly property string heading: modelData.markInkRejection
                        ? qsTr("%1 · %2").arg(modelData.localTime).arg(resultLabel)
                        : qsTr("%1 · Cycle %2 · %3").arg(modelData.localTime).arg(modelData.cycle).arg(resultLabel)
                    readonly property string frameLabel: qsTr("Frame %1")
                        .arg((modelData.cyclePhoto || modelData.markInkRejection
                            ? modelData.frame : modelData.representativeFrame) ?? "—")
                    readonly property string details: [
                        frameLabel,
                        modelData.cyclePhoto || modelData.markInkRejection ? ""
                            : qsTr("Score %1").arg(modelData.score === "" ? "—" : Number(modelData.score).toFixed(3)),
                        modelData.family,
                        modelData.uut,
                        modelData.specimen ? qsTr("Specimen %1").arg(modelData.specimen) : "",
                        modelData.run ? qsTr("Run %1").arg(modelData.run) : ""
                    ].filter(Boolean).join(" · ")
                    objectName: "timelineResult-" + modelData.sequence
                    width: ListView.view.width
                    implicitHeight: 41
                    padding: 4
                    highlighted: timeline.selectedIndex === index
                    Accessible.name: qsTr("%1 · %2 · %3").arg(heading).arg(frameLabel).arg(modeLabel)
                    Accessible.checkable: true
                    Accessible.checked: highlighted
                    ToolTip.visible: hovered && detailsLabel.truncated
                    ToolTip.text: qsTr("%1 · %2\n%3").arg(heading).arg(modeLabel).arg(details)
                    onClicked: timeline.selectResult(index)
                    Keys.onUpPressed: if (index > 0) {
                        timeline.selectResult(index - 1)
                        resultList.itemAtIndex(index - 1)?.forceActiveFocus()
                    }
                    Keys.onDownPressed: if (index + 1 < resultList.count) {
                        timeline.selectResult(index + 1)
                        resultList.itemAtIndex(index + 1)?.forceActiveFocus()
                    }
                    background: Rectangle {
                        radius: 4
                        color: resultRow.highlighted ? timeline.theme.colors.accentSurface
                            : resultRow.hovered ? timeline.theme.colors.buttonHover : timeline.theme.surface
                        border.color: resultRow.visualFocus ? timeline.theme.focus
                            : resultRow.highlighted ? timeline.theme.colors.accent : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 10
                        Rectangle {
                            Layout.preferredWidth: 7
                            Layout.fillHeight: true
                            radius: 2
                            color: timeline.tone(resultRow.modelData.verdict)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 0
                            Label { text: resultRow.heading; color: timeline.theme.text; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Label {
                                    id: detailsLabel
                                    text: resultRow.details
                                    color: timeline.theme.secondary
                                    font.pixelSize: 11
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    elide: Text.ElideRight
                                }
                                Label {
                                    objectName: "timelineResultMode"
                                    text: resultRow.modeLabel
                                    color: timeline.theme.text
                                    font.pixelSize: 11
                                    font.weight: Font.DemiBold
                                }
                            }
                        }
                    }
                }
            }

            ResultEvidencePreview {
                objectName: "timelineEvidencePreview"
                Layout.preferredWidth: Math.max(320, timeline.width * 0.39)
                Layout.fillHeight: true
                theme: timeline.theme
                monitor: timeline.monitor
                result: timeline.selectedResult
            }
        }
        Label {
            Layout.fillWidth: true
            visible: !!timeline.timelineStatus.folder
            text: qsTr("Run folder: %1").arg(timeline.timelineStatus.folder)
            color: timeline.theme.secondary
            font.pixelSize: 11
            elide: Text.ElideMiddle
            ToolTip.visible: pathHover.hovered
            ToolTip.text: text
            HoverHandler { id: pathHover }
        }
    }
    onVisibleChanged: {
        if (!visible) {
            monitor.resultTimeline.suspendHistory()
            return
        }
        monitor.resultTimeline.loadHistory()
        nowMs = Date.now()
        if ((timelineStatus.count > 0 || monitor.status.cyclePhotosSaved > 0 || !awaitingTime)
                && historyStatus.latestRun) {
            awaitingTime = false
            familyFilter = uutFilter = ""
            failuresOnly.checked = false
            selectedSequence = 0
            runFilter = historyStatus.latestRun
            timeFilter.currentIndex = lastRunIndex
        }
        applyFilters()
        Qt.callLater(() => {
            if (timeline.visible && timeline.selectedIndex >= 0)
                timeline.selectResult(timeline.selectedIndex)
        })
    }
}

