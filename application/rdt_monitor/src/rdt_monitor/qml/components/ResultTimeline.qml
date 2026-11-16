import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var monitor
    readonly property var timelineStatus: monitor.resultTimeline.status
    readonly property var points: timelineStatus.rows || []
    function tone(verdict) {
        return verdict === "Defect detected" ? theme.colors.defect : verdict === "No defect detected" ? theme.colors.normal : verdict === "Needs review" ? theme.colors.review : theme.secondary
    }
    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 6 }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Results timeline"; color: popup.theme.heading; font.bold: true; font.pixelSize: 20; Layout.fillWidth: true }
            ActionButton { theme: popup.theme; text: "Export CSV…"; enabled: popup.timelineStatus.count > 0; onClicked: monitor.exportResults() }
            ActionButton { theme: popup.theme; text: "Close"; onClicked: popup.close() }
        }
        Label { Layout.fillWidth: true; text: "Result recording time · local time zone · latest 500 results shown. CSV records the complete session as results arrive."; color: popup.theme.secondary; wrapMode: Text.WordWrap }
        Label { visible: !!popup.timelineStatus.error; Layout.fillWidth: true; text: popup.timelineStatus.error; color: popup.theme.colors.defect; wrapMode: Text.WordWrap }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 85; color: popup.theme.surface; border.color: popup.theme.border
            Canvas {
                id: chart
                anchors.fill: parent; anchors.margins: 12
                onWidthChanged: requestPaint()
                Connections { target: monitor.resultTimeline; function onChanged() { chart.requestPaint() } }
                onPaint: {
                    var ctx = getContext("2d"); ctx.clearRect(0,0,width,height)
                    if (!popup.points.length) return
                    var first = popup.points[0].time, last = popup.points[popup.points.length-1].time
                    ctx.strokeStyle = popup.theme.border; ctx.beginPath(); ctx.moveTo(0,height/2); ctx.lineTo(width,height/2); ctx.stroke()
                    var ordered = popup.points.slice().sort(function(a,b) {
                        function rank(v) { return v === "Defect detected" ? 3 : v === "Needs review" ? 2 : v === "Uninspected" ? 1 : 0 }
                        return rank(a.verdict) - rank(b.verdict)
                    })
                    for (var i=0;i<ordered.length;i++) {
                        var point = ordered[i], x = 5 + (last > first ? (point.time-first)/(last-first) : 0.5)*(width-10)
                        ctx.fillStyle = popup.tone(point.verdict); ctx.fillRect(x-2,8,4,height-16)
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: function(mouse) {
                        if (!popup.points.length || !resultList.count) return
                        var first = popup.points[0].time, last = popup.points[popup.points.length-1].time
                        var time = first + Math.max(0,Math.min(1,(mouse.x-5)/(width-10)))*(last-first)
                        var best = 0, distance = Infinity
                        for (var i=0;i<resultList.count;i++) {
                            var difference = Math.abs(resultList.model[i].time-time)
                            if (difference < distance) { best=i; distance=difference }
                        }
                        resultList.currentIndex=best; resultList.positionViewAtIndex(best,ListView.Center)
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Label { text: popup.points.length ? popup.points[0].localTime : "No results yet"; color: popup.theme.secondary; font.pixelSize: 11; Layout.fillWidth: true }
            Label { text: popup.points.length ? popup.points[popup.points.length-1].localTime : ""; color: popup.theme.secondary; font.pixelSize: 11 }
        }
        RowLayout {
            CheckBox { id: failuresOnly; text: "Failures only" }
            Label { text: "Pass"; color: popup.theme.colors.normal }
            Label { text: "Review"; color: popup.theme.colors.review }
            Label { text: "Fail"; color: popup.theme.colors.defect }
            Label { text: popup.timelineStatus.count + " results recorded this session"; color: popup.theme.secondary; Layout.fillWidth: true }
        }
        ListView {
            id: resultList
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
            model: failuresOnly.checked ? popup.points.filter(function(p) { return p.verdict === "Defect detected" }) : popup.points
            ScrollBar.vertical: ScrollBar {}
            Label { anchors.centerIn: parent; visible: parent.count === 0; text: failuresOnly.checked ? "No failures in the displayed window" : "Results appear after each inspection"; color: popup.theme.secondary }
            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width; height: 66; color: popup.theme.surface
                border.color: ListView.isCurrentItem ? popup.theme.border : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 8; spacing: 12
                    Rectangle { width: 4; Layout.fillHeight: true; color: popup.tone(modelData.verdict) }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        Label { text: modelData.localTime + " · Cycle " + modelData.cycle + " · " + modelData.verdict; color: popup.theme.text; Layout.fillWidth: true; elide: Text.ElideRight }
                        Label { text: "Run " + modelData.run + " · Specimen " + modelData.specimen + " · Score " + (modelData.score === "" ? "—" : Number(modelData.score).toFixed(3)); color: popup.theme.secondary; font.pixelSize: 11; Layout.fillWidth: true; elide: Text.ElideRight }
                    }
                    ActionButton { theme: popup.theme; text: "Evidence"; enabled: !!modelData.evidence; onClicked: monitor.openResultEvidence(modelData.evidence) }
                }
            }
        }
        Label { Layout.fillWidth: true; text: "Live CSV: " + popup.timelineStatus.path; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideMiddle; ToolTip.visible: pathHover.hovered; ToolTip.text: text; HoverHandler { id: pathHover } }
    }
    onOpened: chart.requestPaint()
}

