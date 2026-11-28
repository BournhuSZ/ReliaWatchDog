import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "theme" as Tokens
import "components" as UI

ApplicationWindow {
    id: root
    required property var monitor
    property bool operationsLocked: false
    property int resizableMinimumWidth: 960
    property int resizableMinimumHeight: 640
    property int resizableMaximumWidth: 16777215
    property int resizableMaximumHeight: 16777215
    readonly property bool compact: height < 860
    readonly property bool cameraFocused: cameraFocusAction.checked && !operationsLocked
    readonly property real inspectionRailWidth: Math.round(Math.max(246, Math.min(296, width * 0.21)))
    visible: true
    width: 1280
    height: 800
    minimumWidth: 960
    minimumHeight: 640
    title: "RDT Reliability Monitor / QML"
    font.pixelSize: 14
    color: appTheme.background
    palette.window: appTheme.background
    palette.windowText: appTheme.text
    palette.base: appTheme.colors.raised
    palette.text: appTheme.text
    palette.button: appTheme.colors.button
    palette.buttonText: appTheme.text
    palette.highlight: appTheme.colors.accentSurface
    palette.highlightedText: appTheme.text
    palette.placeholderText: appTheme.secondary
    palette.toolTipBase: appTheme.surface
    palette.toolTipText: appTheme.text
    palette.disabled.buttonText: appTheme.colors.disabledText
    palette.disabled.text: appTheme.colors.disabledText

    Tokens.Theme { id: appTheme; colors: monitor.themeColors }
    onClosing: function(event) {
        event.accepted = !operationsLocked && monitor.requestClose()
        if (event.accepted) resultsTimeline.close()
    }
    Connections { target: monitor; function onCloseReady() { root.close() } }
    Component.onCompleted: setupHeader.focusSpecimen()

    Action { id: loadRecipeAction; objectName: "loadRecipeAction"; text: "&Load recipe…"; shortcut: StandardKey.Open; enabled: !root.operationsLocked && monitor.status.canLoadRecipe; onTriggered: recipeManager.open() }
    Action { id: resultsAction; objectName: "resultsAction"; enabled: !root.operationsLocked; text: "Open &results folder"; onTriggered: monitor.openResults() }
    Action { id: offlineAction; objectName: "offlineAction"; enabled: !root.operationsLocked; text: "&Offline inspection…"; onTriggered: offlineInspection.open() }
    Action { id: collectionAction; objectName: "collectionAction"; enabled: !root.operationsLocked; text: "&Collect / train…"; onTriggered: collectionTraining.open() }
    Action { id: diagnosticsAction; objectName: "diagnosticsAction"; enabled: !root.operationsLocked; text: "&Diagnostics / replay…"; onTriggered: diagnostics.open() }
    Action { id: detailsAction; objectName: "detailsAction"; enabled: !root.operationsLocked; text: "Run &details…"; onTriggered: details.open() }
    Action { id: lightAction; objectName: "lightAction"; enabled: !root.operationsLocked; text: "&Light appearance"; checkable: true; checked: monitor.lightMode; onTriggered: monitor.setLightMode(checked) }
    Action { id: settingsAction; objectName: "settingsAction"; enabled: !root.operationsLocked; text: "&Settings…"; onTriggered: settingsPopup.open() }
    Action {
        id: cameraFocusAction
        objectName: "cameraFocusAction"
        text: checked ? qsTr("Exit camera focus") : qsTr("Focus camera preview")
        shortcut: "Ctrl+Shift+F"
        checkable: true
        enabled: !root.operationsLocked
    }
    Action {
        id: runPanelsAction
        objectName: "runPanelsAction"
        text: checked ? qsTr("Hide log and results panels") : qsTr("Show log and results panels")
        checkable: true
        checked: true
        enabled: !root.operationsLocked && !root.cameraFocused
    }
    Action {
        id: fixedSizeAction
        objectName: "fixedSizeAction"
        text: "Lock &window size"
        checkable: true
        enabled: !root.operationsLocked
        onTriggered: {
            if (checked) {
                root.resizableMinimumWidth = root.minimumWidth
                root.resizableMinimumHeight = root.minimumHeight
                root.resizableMaximumWidth = root.maximumWidth
                root.resizableMaximumHeight = root.maximumHeight
                root.minimumWidth = root.width
                root.minimumHeight = root.height
                root.maximumWidth = root.width
                root.maximumHeight = root.height
            } else {
                root.minimumWidth = root.resizableMinimumWidth
                root.minimumHeight = root.resizableMinimumHeight
                root.maximumWidth = root.resizableMaximumWidth
                root.maximumHeight = root.resizableMaximumHeight
            }
        }
    }
    Action {
        id: cameraAction
        objectName: "cameraAction"
        text: monitor.status.cameraConnected ? "Disconnect camera" : "Connect camera"
        enabled: !root.operationsLocked && (monitor.status.cameraConnected ? monitor.status.canDisconnect : monitor.status.canConnect)
        onTriggered: {
            if (monitor.status.cameraConnected) monitor.disconnectCamera()
            else monitor.connectCamera(monitor.status.cameraIndex)
        }
    }

    menuBar: MenuBar {
        objectName: "applicationMenuBar"
        enabled: !root.operationsLocked
        background: Rectangle { color: appTheme.surface; Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: appTheme.border } }
        Menu {
            objectName: "fileMenu"
            title: "&File"
            MenuItem { action: loadRecipeAction }
            MenuItem { objectName: "resultsMenuItem"; action: resultsAction }
            MenuSeparator {}
            MenuItem { text: "E&xit"; action: Action { enabled: !root.operationsLocked; shortcut: StandardKey.Quit; onTriggered: root.close() } }
        }
        Menu {
            title: "&Edit"
            MenuItem {
                text: "&Specimen ID"
                enabled: monitor.status.canEditSpecimen
                onTriggered: {
                    cameraFocusAction.checked = false
                    setupHeader.focusSpecimen()
                }
            }
            MenuSeparator {}
            MenuItem { action: cameraAction }
        }
        Menu {
            title: "&Camera"
            objectName: "cameraMenu"
            MenuItem { objectName: "cameraChannelMenuItem"; text: qsTr("Camera settings… (%1)").arg(monitor.status.cameraIndex); onTriggered: cameraSettings.open() }
            MenuItem { action: cameraAction }
        }
        Menu {
            objectName: "viewMenu"
            title: "&View"
            MenuItem { objectName: "settingsMenuItem"; action: settingsAction }
            MenuItem { action: lightAction }
            MenuItem { objectName: "fixedSizeMenuItem"; action: fixedSizeAction }
            MenuSeparator {}
            MenuItem { action: detailsAction }
            MenuItem { action: cameraFocusAction }
            MenuItem { action: runPanelsAction }
        }
        Menu {
            objectName: "toolsMenu"
            title: "&Tools"
            MenuItem { objectName: "offlineMenuItem"; action: offlineAction }
            MenuItem { action: collectionAction }
            MenuSeparator {}
            MenuItem { action: diagnosticsAction }
        }
        Menu {
            title: "&Help"
            MenuItem { text: "&About RDT Reliability Monitor…"; onTriggered: aboutDialog.open() }
        }
    }

    UI.SetupHeader {
        id: setupHeader
        objectName: "setupCards"
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 12
        height: implicitHeight
        theme: appTheme
        monitor: root.monitor
        recipeCommand: loadRecipeAction
        operationsLocked: root.operationsLocked
        previewFocused: root.cameraFocused
        onUnlockRequested: {
            cameraFocusAction.checked = false
            root.operationsLocked = false
            setupHeader.focusSpecimen()
        }
    }

    ColumnLayout {
        id: workspace
        objectName: "workspace"
        enabled: !root.operationsLocked
        anchors.top: setupHeader.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 12
        anchors.topMargin: 8
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: appTheme.gap
            UI.Panel {
                theme: appTheme
                objectName: "cameraPanel"
                contentPadding: 7
                Layout.fillWidth: true
                Layout.minimumWidth: 320
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 3
                    Item {
                        id: cameraHeader
                        objectName: "cameraHeader"
                        Layout.fillWidth: true
                        implicitHeight: cameraActions.implicitHeight
                        Layout.maximumHeight: cameraHeader.implicitHeight
                        Label {
                            objectName: "cameraPreviewTitle"
                            anchors.left: parent.left
                            anchors.right: previewStatus.left
                            anchors.rightMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            text: monitor.status.sourceLabel === "No source"
                                  ? qsTr("Camera preview") : monitor.status.sourceLabel
                            textFormat: Text.PlainText
                            color: appTheme.heading
                            font.pixelSize: 12
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        RowLayout {
                            id: previewStatus
                            anchors.centerIn: parent
                            width: Math.min(implicitWidth, Math.max(cameraHeader.height,
                                cameraHeader.width - 2 * (cameraActions.implicitWidth + 6)))
                            height: cameraHeader.height
                            spacing: 5
                            UI.CameraPreviewIndicator {
                                objectName: "cameraPreviewBadge"
                                theme: appTheme
                                Layout.preferredWidth: cameraHeader.height
                                Layout.fillHeight: true
                                readonly property var monitorStatus: root.monitor.status
                                readonly property bool monitoring: monitorStatus.cameraRunActive
                                    && monitorStatus.cameraState === "Streaming"
                                    && !monitorStatus.synchronizationLost
                                    && ["Ready", "Running", "Degraded", "Recovering", "Paused"].includes(monitorStatus.runState)
                                mode: !monitoring ? "stopped" : monitorStatus.paused ? "paused" : "playing"
                                statusText: mode === "playing" ? qsTr("Monitoring running")
                                    : mode === "paused" ? qsTr("Monitoring paused")
                                    : monitorStatus.cameraState === "Fault" ? qsTr("Camera fault")
                                    : qsTr("Monitoring stopped")
                            }
                            UI.StatusBadge {
                                objectName: "cameraRunModeBadge"
                                theme: appTheme
                                visible: root.monitor.status.cameraRunActive
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumWidth: 0
                                fontSize: 14
                                horizontalPadding: 9
                                text: root.monitor.status.cyclePhotosEnabled ? qsTr("Count + photo") : root.monitor.status.runMode
                            }
                        }
                        RowLayout {
                            id: cameraActions
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 4
                            Label {
                                objectName: "cameraChannelLabel"
                                visible: cameraHeader.width >= 400
                                text: qsTr("Camera %1").arg(root.monitor.status.cameraIndex)
                                color: appTheme.secondary
                                font.pixelSize: 11
                            }
                            UI.IconButton {
                                objectName: "previewCameraConnectionButton"
                                theme: appTheme
                                action: cameraAction
                                compact: true
                                glyph: root.monitor.status.cameraConnected ? "cameraOff" : "camera"
                            }
                            UI.IconButton {
                                objectName: "runPanelsButton"
                                visible: !root.cameraFocused
                                theme: appTheme
                                action: runPanelsAction
                                compact: true
                                glyph: runPanelsAction.checked ? "collapsePanels" : "expandPanels"
                            }
                            UI.IconButton {
                                objectName: "cameraFocusButton"
                                theme: appTheme
                                action: cameraFocusAction
                                compact: true
                                highlighted: root.cameraFocused
                                glyph: root.cameraFocused ? "restorePreview" : "focusPreview"
                            }
                        }
                    }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: appTheme.colors.imageBackground
                    Image {
                        id: cameraImage
                        objectName: "cameraImage"
                        anchors.fill: parent
                        source: monitor.previewSource
                        fillMode: Image.PreserveAspectFit
                        cache: false
                        Accessible.role: Accessible.Graphic
                        Accessible.name: "Camera preview · " + monitor.status.sourceLabel
                        Repeater {
                            model: monitor.status.regions
                            Rectangle {
                                required property var modelData
                                objectName: "previewRegionOverlay"
                                visible: !!monitor.previewSource
                                x: (cameraImage.width - cameraImage.paintedWidth) / 2 + modelData.left * cameraImage.paintedWidth
                                y: (cameraImage.height - cameraImage.paintedHeight) / 2 + modelData.top * cameraImage.paintedHeight
                                width: modelData.width * cameraImage.paintedWidth
                                height: modelData.height * cameraImage.paintedHeight
                                color: "transparent"
                                border.width: 2
                                border.color: appTheme.colors[modelData.role]
                                Accessible.role: Accessible.Graphic
                                Accessible.name: modelData.label
                            }
                        }
                    }
                    Column {
                        anchors.centerIn: parent
                        width: Math.min(parent.width - 32, 380)
                        spacing: 10
                        visible: !monitor.previewSource
                        Label { width: parent.width; text: "Ready for a camera source"; font.pixelSize: 18; font.bold: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; color: appTheme.heading }
                        Label { width: parent.width; text: "Connect a camera, enter the specimen ID and load a recipe to prepare inspection."; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; color: appTheme.secondary }
                    }
                }
                }
            }
            ColumnLayout {
                objectName: "inspectionRail"
                Layout.preferredWidth: root.inspectionRailWidth
                Layout.minimumWidth: root.inspectionRailWidth
                Layout.maximumWidth: root.inspectionRailWidth
                Layout.fillHeight: true
                spacing: 6
                UI.RunMessages {
                    objectName: "runMessageBox"
                    theme: appTheme
                    status: root.monitor.status
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.compact ? 90 : 152
                    Layout.minimumHeight: 76
                    Layout.maximumHeight: Layout.preferredHeight
                }
                ScrollView {
                    id: verdictScroll
                    objectName: "latestInspection"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredHeight: verdictCard.implicitHeight
                    Layout.maximumHeight: verdictCard.implicitHeight
                    Layout.minimumHeight: 64
                    contentWidth: availableWidth
                    clip: true
                    UI.VerdictCard {
                        id: verdictCard
                        width: verdictScroll.availableWidth
                        height: implicitHeight
                        theme: appTheme
                        status: root.monitor.status
                        compact: root.compact
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    uniformCellSizes: true
                    spacing: 6
                    UI.IconButton {
                        objectName: "startInspectionButton"
                        theme: appTheme
                        kind: "start"
                        showLabel: true
                        Layout.fillWidth: true
                        horizontalPadding: 3
                        font.pixelSize: 12
                        text: root.monitor.status.showContinue ? qsTr("Continue") : qsTr("Start")
                        glyph: "play"
                        enabled: root.monitor.status.showContinue ? root.monitor.status.canContinue : root.monitor.status.canStart
                        onClicked: {
                            if (root.monitor.status.showContinue)
                                root.monitor.continueInspection()
                            else
                                root.monitor.startInspection()
                        }
                    }
                    UI.IconButton {
                        objectName: "pauseMonitoringButton"
                        Layout.fillWidth: true
                        theme: appTheme
                        showLabel: true
                        horizontalPadding: 3
                        font.pixelSize: 12
                        text: root.monitor.status.paused ? qsTr("Resume") : qsTr("Pause")
                        glyph: root.monitor.status.paused ? "play" : "pause"
                        enabled: root.monitor.status.canPause
                        onClicked: root.monitor.toggleMonitoringPause()
                    }
                    UI.IconButton {
                        objectName: "stopMonitoringButton"
                        theme: appTheme
                        kind: "stop"
                        showLabel: true
                        Layout.fillWidth: true
                        horizontalPadding: 3
                        font.pixelSize: 12
                        text: qsTr("Stop")
                        glyph: "stop"
                        enabled: root.monitor.status.canStop
                        onClicked: root.monitor.stopMonitoring()
                    }
                }
                UI.IconButton {
                    objectName: "showResultsTimeline"
                    Layout.fillWidth: true
                    theme: appTheme
                    text: qsTr("Report/Timeline")
                    glyph: "timeline"
                    showLabel: true
                    compact: true
                    enabled: !root.operationsLocked
                    onClicked: resultsTimeline.open()
                }
                Item { Layout.fillHeight: true }
            }
        }
        RowLayout {
            id: runPanels
            objectName: "runPanels"
            readonly property int panelHeight: root.compact ? 110 : 124
            visible: runPanelsAction.checked && !root.cameraFocused
            Layout.fillWidth: true
            Layout.preferredHeight: panelHeight
            Layout.minimumHeight: 88
            Layout.maximumHeight: Layout.preferredHeight
            spacing: appTheme.gap
            UI.Panel {
                objectName: "eventPanel"
                theme: appTheme
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 4
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                    TabBar {
                        id: logTabs
                        objectName: "logTabs"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 26
                        background: Rectangle { color: "transparent"; border.color: appTheme.border; border.width: 1 }
                        TabButton { objectName: "eventLogTab"; text: "Event log"; font.pixelSize: 12; Accessible.name: "Event log, session only" }
                        TabButton { objectName: "resultLogTab"; text: "Detection results"; font.pixelSize: 12; Accessible.name: "Detection results, session only" }
                    }
                    }
                    ListView {
                        objectName: "eventLog"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: logTabs.currentIndex === 0 ? monitor.eventModel : monitor.resultModel
                        ScrollBar.vertical: ScrollBar {}
                        Label { anchors.centerIn: parent; visible: parent.count === 0; text: logTabs.currentIndex === 0 ? "No events yet" : "No detection results yet"; color: appTheme.secondary; font.pixelSize: 12 }
                        delegate: UI.EventLogRow {
                            theme: appTheme
                            onDetailsRequested: (heading, description) => {
                                eventLogDetails.heading = heading
                                eventLogDetails.description = description
                                eventLogDetails.open()
                            }
                        }
                        onCountChanged: positionViewAtEnd()
                    }
                }
            }
        }
    }
    Item {
        id: focusRoiSlot
        visible: root.cameraFocused && runPanelsAction.checked
        anchors.right: workspace.right
        anchors.bottom: workspace.bottom
        anchors.bottomMargin: setupHeader.normalHeight - setupHeader.height
        width: root.inspectionRailWidth
        height: runPanels.panelHeight
    }
    UI.InspectionRoiCard {
        objectName: "roiPanel"
        parent: root.cameraFocused ? focusRoiSlot : runPanels
        anchors.fill: parent === focusRoiSlot ? focusRoiSlot : undefined
        theme: appTheme
        monitor: root.monitor
        Layout.preferredWidth: root.inspectionRailWidth
        Layout.fillHeight: true
        enabled: workspace.enabled
    }
    UI.ResultTimeline {
        id: resultsTimeline
        objectName: "resultsTimeline"
        theme: appTheme; monitor: root.monitor
        exportEnabled: !root.operationsLocked
    }
    UI.RecipeManager {
        id: recipeManager
        objectName: "recipeManager"
        x: Math.max(12, (root.width - width) / 2)
        y: Math.max(12, (root.contentItem.height - height) / 2)
        width: Math.min(1100, root.width - 24)
        height: Math.min(650, root.contentItem.height - 24)
        theme: appTheme
        monitor: root.monitor
        enabled: !root.operationsLocked
    }
    UI.EventLogDetails { id: eventLogDetails; theme: appTheme }
    UI.CameraSettings {
        id: cameraSettings
        theme: appTheme
        monitor: root.monitor
        connectionAction: cameraAction
        enabled: !root.operationsLocked
        x: Math.max(12, (root.width - width) / 2); y: 80
        width: Math.min(440, root.width - 24)
    }
    Popup {
        id: settingsPopup
        objectName: "settingsPopup"
        enabled: !root.operationsLocked
        x: Math.max(12, root.width - width - 12)
        y: 64
        width: Math.min(380, root.width - 24)
        height: Math.min(settingsContent.implicitHeight + 32, root.contentItem.height - 76)
        padding: 16
        focus: true
        background: Rectangle { color: appTheme.surface; border.color: appTheme.border; radius: appTheme.radius }
        contentItem: ScrollView {
            id: settingsScroll
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                id: settingsContent
                width: settingsScroll.availableWidth
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Settings"; font.pixelSize: 18; font.bold: true; color: appTheme.heading; Layout.fillWidth: true }
                    UI.ActionButton { objectName: "closeSettingsButton"; theme: appTheme; text: "Close"; onClicked: settingsPopup.close() }
                }
                Switch { objectName: "settingsLightSwitch"; text: "Light appearance"; checked: monitor.lightMode; onToggled: monitor.setLightMode(checked) }
                Switch { objectName: "settingsMapSwitch"; text: "Show anomaly map on inspected ROI"; checked: monitor.overlayEnabled; onToggled: monitor.setOverlayEnabled(checked) }
                Label {
                    objectName: "settingsUser"
                    Layout.fillWidth: true
                    text: qsTr("Windows user · %1").arg(root.monitor.sessionUser)
                    color: appTheme.secondary
                    elide: Text.ElideRight
                }
                Switch {
                    objectName: "settingsLockSwitch"
                    text: "Lock GUI"
                    checked: root.operationsLocked
                    onToggled: {
                        settingsPopup.close()
                        root.operationsLocked = checked
                        setupHeader.focusLock()
                    }
                }
                Label { Layout.fillWidth: true; text: qsTr("Lock GUI blocks all operations, including Stop and closing. Use Unlock GUI beneath the run-status light to resume control."); color: appTheme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
                Rectangle { Layout.fillWidth: true; height: 1; color: appTheme.border }
                Label { text: "Failure response"; color: appTheme.heading; font.bold: true; font.pixelSize: 15 }
                Label { Layout.fillWidth: true; text: "Apply after this many saved defect results. Changes apply to the next run."; color: appTheme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
                RowLayout {
                    Layout.fillWidth: true
                    enabled: monitor.status.canEditFailurePolicy
                    Label { text: "Failure limit"; color: appTheme.text; Layout.fillWidth: true }
                    SpinBox {
                        objectName: "failureLimitSpin"; from: 1; to: 999999; editable: true
                        value: monitor.status.failureLimit
                        onValueModified: monitor.setFailurePolicy(value, monitor.status.failureCountMode, monitor.status.failureAction)
                        Accessible.name: "Failure limit"
                    }
                }
                ComboBox {
                    objectName: "failureCountCombo"; Layout.fillWidth: true
                    enabled: monitor.status.canEditFailurePolicy
                    model: ["Consecutive failures", "Total failures in run"]
                    currentIndex: monitor.status.failureCountMode === "total" ? 1 : 0
                    onActivated: monitor.setFailurePolicy(monitor.status.failureLimit, currentIndex === 1 ? "total" : "consecutive", monitor.status.failureAction)
                    Accessible.name: "Count failures"
                }
                ComboBox {
                    objectName: "failureActionCombo"; Layout.fillWidth: true
                    enabled: monitor.status.canEditFailurePolicy
                    model: ["Continue monitoring and record", "Stop monitoring and record"]
                    currentIndex: monitor.status.failureAction === "stop" ? 1 : 0
                    onActivated: monitor.setFailurePolicy(monitor.status.failureLimit, monitor.status.failureCountMode, currentIndex === 1 ? "stop" : "continue")
                    Accessible.name: "Action when failure limit is reached"
                }
                Label { Layout.fillWidth: true; text: "Pass, review or uninspected results break a consecutive sequence. Stop affects monitoring only; it does not stop the test machine."; color: appTheme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
                Label { Layout.fillWidth: true; text: "Evidence storage is limited to 512 MiB per run. Once full, further cycles cannot be recorded as inspected."; color: appTheme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
                Label { Layout.fillWidth: true; visible: !monitor.status.canEditFailurePolicy; text: "Stop monitoring to change this setting."; color: appTheme.colors.review; wrapMode: Text.WordWrap; font.pixelSize: 12 }
                Rectangle { Layout.fillWidth: true; height: 1; color: appTheme.border }
                Label { Layout.fillWidth: true; text: "Windows user: " + monitor.sessionUser; color: appTheme.secondary; wrapMode: Text.WrapAnywhere; font.pixelSize: 12 }
            }
        }
    }
    UI.OfflineInspection {
        enabled: !root.operationsLocked
        id: offlineInspection
        theme: appTheme
        offline: monitor.offline
        x: 12; y: 12
        width: root.width - 24
        height: root.contentItem.height - 24
    }
    UI.CollectionTraining {
        enabled: !root.operationsLocked
        id: collectionTraining
        theme: appTheme
        collection: monitor.collection
        recipeLibrary: monitor.recipeLibrary
        x: 12; y: 12
        width: root.width - 24
        height: root.contentItem.height - 24
    }
    Connections {
        target: monitor.collection
        function onInspectRequested() { collectionTraining.close(); offlineInspection.open() }
    }
    UI.CameraSetup {
        enabled: !root.operationsLocked
        theme: appTheme
        setup: monitor.setup
        x: 12; y: 12
        width: root.width - 24
        height: root.contentItem.height - 24
    }
    UI.ReplayDiagnostics {
        enabled: !root.operationsLocked
        id: diagnostics
        theme: appTheme
        monitor: root.monitor
        x: Math.max(12, (root.width - width) / 2)
        y: 60
        width: Math.min(760, root.width - 24)
        height: Math.min(650, root.contentItem.height - 76)
    }
    Popup {
        id: details
        enabled: !root.operationsLocked
        x: Math.max(12, root.width - width - 18)
        y: 60
        width: Math.min(460, root.width - 36)
        height: Math.min(detailsColumn.implicitHeight + 32, root.contentItem.height - 76)
        padding: 16
        focus: true
        background: Rectangle { color: appTheme.surface; border.color: appTheme.border; radius: appTheme.radius }
        contentItem: ScrollView {
            id: detailsScroll
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
            id: detailsColumn
            width: detailsScroll.availableWidth
            spacing: 10
            Label { text: "RUN DETAILS"; color: appTheme.heading; font.bold: true }
            Label { Layout.fillWidth: true; text: "Run: " + monitor.status.runId + "\nSpecimen: " + monitor.status.runSpecimen + "\nRecipe: " + monitor.status.runRecipe; wrapMode: Text.WrapAnywhere; color: appTheme.text }
            Label { visible: !!root.monitor.status.runMode; text: qsTr("Mode: %1").arg(root.monitor.status.runMode); color: appTheme.text }
            Label {
                visible: root.monitor.status.cyclePhotosEnabled
                Layout.fillWidth: true
                text: qsTr("Cycle photos: %1 saved · %2 pending · %3 missed")
                    .arg(root.monitor.status.cyclePhotosSaved)
                    .arg(root.monitor.status.cyclePhotosPending)
                    .arg(root.monitor.status.cyclePhotosMissed)
                wrapMode: Text.WordWrap
                color: appTheme.text
            }
            UI.ActionButton {
                objectName: "openCyclePhotos"
                visible: root.monitor.status.cyclePhotosEnabled
                theme: appTheme
                text: qsTr("Open cycle photos")
                onClicked: root.monitor.openCyclePhotos()
            }
            Label { Layout.fillWidth: true; text: monitor.status.synchronization; wrapMode: Text.WordWrap; color: appTheme.secondary }
            Label { text: "Threshold " + monitor.status.threshold + "  |  Review margin " + monitor.status.reviewMargin; color: appTheme.secondary }
            Label { Layout.fillWidth: true; text: "Evidence: " + monitor.status.evidence + "\n" + monitor.status.evidenceDetail; wrapMode: Text.WrapAnywhere; color: appTheme.secondary }
            Label { Layout.fillWidth: true; text: "Normal / review / defect apply to the latest completed inspection. Preview health and the latched alarm are separate. Scores are not probabilities. Stronger red in the heatmap means higher model anomaly, not confirmed damage."; wrapMode: Text.WordWrap; color: appTheme.secondary }
            Label { Layout.fillWidth: true; text: "Offline inspection and Collect / train are available in the Tools menu. Training never activates a live model automatically."; wrapMode: Text.WordWrap; color: appTheme.secondary; font.pixelSize: 12 }
            }
        }
    }
    Dialog {
        id: aboutDialog
        enabled: !root.operationsLocked
        objectName: "aboutDialog"
        title: "About RDT Reliability Monitor"
        anchors.centerIn: parent
        width: Math.min(440, root.width - 48)
        modal: true
        standardButtons: Dialog.Ok
        background: Rectangle { color: appTheme.surface; border.color: appTheme.border; radius: appTheme.radius }
        Label {
            width: parent.width
            text: "RDT Reliability Monitor\nPySide6 / QML\n\nCamera monitoring, inspection review and training tools.\n\nUnqualified · Advisory only"
            wrapMode: Text.WordWrap
            color: appTheme.text
        }
    }
}
