import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes

Panel {
    id: header
    required property var monitor
    required property var recipeCommand
    required property bool operationsLocked
    required property bool previewFocused
    signal unlockRequested()

    readonly property bool recipeAvailable: monitor.status.recipeAvailable
    readonly property string runState: monitor.status.runState
    readonly property bool collecting: monitor.status.collectionActive
    readonly property bool training: monitor.collection.status.training
    readonly property string lampTone: {
        if (monitor.status.cameraState === "Fault") return "red"
        if (runState === "Stopped" && !collecting && !training) return "red"
        if (monitor.status.healthTone === "review") return "amber"
        if (runState === "Running" || collecting || training) return "green"
        return runState === "Ready" ? "blue" : "amber"
    }
    readonly property string statusText: {
        if (monitor.status.cameraState === "Fault") return qsTr("Camera fault")
        if (runState === "Running" && lampTone === "amber") return qsTr("Running · warning")
        if (collecting) return qsTr("Collecting")
        if (training) return qsTr("Training")
        return runState
    }
    readonly property real normalHeight: Math.max(specimenPanel.implicitHeight,
        summary.regularHeight + 2 * sessionPanel.verticalInset) + 12
    contentPadding: previewFocused ? 1 : 6
    radius: 11
    implicitHeight: previewFocused ? brandMark.implicitHeight + 2 * contentPadding : normalHeight

    function focusSpecimen() {
        specimen.forceActiveFocus()
        specimen.selectAll()
    }

    function focusLock() {
        unlockButton.forceActiveFocus(Qt.TabFocusReason)
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: header.previewFocused ? 5 : 0
        anchors.rightMargin: header.previewFocused ? 5 : 0
        spacing: 8

        RowLayout {
            objectName: "brandingArea"
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignVCenter
            spacing: 6

            Rectangle {
                id: brandMark
                implicitWidth: 34
                implicitHeight: 34
                radius: 7
                color: header.theme.colors.accent

                Shape {
                    anchors.centerIn: parent
                    width: 22
                    height: 22
                    Accessible.ignored: true
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        fillColor: "transparent"
                        strokeColor: header.theme.surface
                        strokeWidth: 1.5
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        PathSvg {
                            path: "M4 10 L2.5 3.5 L8 6 H14 L19.5 3.5 L18 10 V14.5 L14 19 H8 L4 14.5 Z M7.5 11 H8.5 M13.5 11 H14.5 M9.5 14.5 L11 16 L12.5 14.5"
                        }
                    }
                }
            }
            Label {
                text: qsTr("Watchdog")
                color: header.theme.heading
                font.pixelSize: 14
                font.bold: true
                Accessible.name: text
            }
        }

        Panel {
            id: specimenPanel
            objectName: "specimenToolbox"
            theme: header.theme
            contentPadding: 5
            visible: !header.previewFocused
            color: header.theme.colors.raised
            border.width: 0
            radius: 8
            enabled: !header.operationsLocked
            implicitHeight: specimenControls.implicitHeight + 2 * contentPadding
            Layout.preferredWidth: 555
            Layout.maximumWidth: 610
            Layout.fillWidth: true
            Layout.fillHeight: true

            RowLayout {
                anchors.fill: parent
                spacing: 6

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    Label {
                        objectName: "recipeNameLabel"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: header.recipeAvailable ? header.monitor.status.recipeName : qsTr("No recipe loaded")
                        color: header.theme.heading
                        font.pixelSize: 15
                        font.bold: true
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                        Accessible.name: text
                        ToolTip.visible: header.recipeAvailable && recipeHover.hovered
                        ToolTip.text: header.monitor.status.recipeName + " · " + header.monitor.status.recipeMode
                        HoverHandler { id: recipeHover }
                    }

                    GridLayout {
                        id: recipeMetadata
                        readonly property bool narrow: header.width < 1100
                        visible: header.recipeAvailable
                        Layout.fillWidth: true
                        columns: narrow ? 2 : 3
                        rowSpacing: 2
                        columnSpacing: 6

                        Label {
                            objectName: "recipePartLabel"
                            Layout.fillWidth: true
                            Layout.minimumWidth: recipeMetadata.narrow ? 136 : 0
                            text: (recipeMetadata.narrow ? qsTr("Family: %1") : qsTr("UUT family: %1"))
                                  .arg(header.monitor.status.uutFamily)
                            color: header.theme.text
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Accessible.name: text
                            ToolTip.visible: partHover.hovered
                            ToolTip.text: header.monitor.status.recipeMetadata
                            HoverHandler { id: partHover }
                        }
                        Label {
                            objectName: "uutNameLabel"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: qsTr("UUT: %1").arg(header.monitor.status.uutName)
                            color: header.theme.text
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Accessible.name: text
                            ToolTip.visible: uutHover.hovered
                            ToolTip.text: text
                            HoverHandler { id: uutHover }
                        }
                        Label {
                            objectName: "articleNumberLabel"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: qsTr("Article: %1").arg(header.monitor.status.articleNumber)
                            color: header.theme.text
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Accessible.name: text
                            ToolTip.visible: articleHover.hovered
                            ToolTip.text: text
                            HoverHandler { id: articleHover }
                        }
                        Label {
                            objectName: "recipeModelLabel"
                            Layout.row: recipeMetadata.narrow ? 2 : 1
                            Layout.column: 0
                            Layout.columnSpan: recipeMetadata.columns
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: header.monitor.status.recipeModel
                            color: header.theme.secondary
                            font.pixelSize: 11
                            elide: Text.ElideRight
                            Accessible.name: text
                            ToolTip.visible: modelHover.hovered
                            ToolTip.text: header.monitor.status.recipeMetadata
                            HoverHandler { id: modelHover }
                        }
                    }

                    Label {
                        objectName: "recipeEmptyHint"
                        visible: !header.recipeAvailable
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: qsTr("Load a recipe to set up inspection.")
                        color: header.theme.secondary
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }

                Rectangle {
                    Layout.preferredHeight: specimenControls.implicitHeight
                    implicitWidth: 1
                    color: header.theme.border
                }

                ColumnLayout {
                    id: specimenControls
                    Layout.fillWidth: false
                    Layout.preferredWidth: 146
                    spacing: 2

                    ActionButton {
                        objectName: "loadRecipeButton"
                        theme: header.theme
                        action: header.recipeCommand
                        text: qsTr("Load recipe")
                        highlighted: !header.recipeAvailable
                        implicitHeight: 25
                        Layout.fillWidth: true
                    }
                    Label {
                        Layout.fillWidth: true
                        text: specimen.attention ? qsTr("Specimen ID · required") : qsTr("Specimen ID")
                        color: specimen.attention ? header.theme.colors.review : header.theme.secondary
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                    EntryField {
                        id: specimen
                        objectName: "specimenField"
                        theme: header.theme
                        attention: header.monitor.status.cameraConnected && header.monitor.status.canStart && !header.monitor.specimenId.trim()
                        implicitHeight: 26
                        Layout.fillWidth: true
                        maximumLength: 128
                        placeholderText: qsTr("Actual serial")
                        text: header.monitor.specimenId
                        enabled: header.monitor.status.canEditSpecimen
                        onTextEdited: header.monitor.setSpecimenId(text)
                        Accessible.name: qsTr("Actual specimen ID, required to start inspection")
                    }
                }
            }
        }

        Item { Layout.fillWidth: true }

        RunSummary {
            id: summary
            objectName: "runSummary"
            theme: header.theme
            status: header.monitor.status
            resetEnabled: !header.operationsLocked
            compact: header.previewFocused
            onResetRequested: header.monitor.resetRunSummary()
            Layout.preferredWidth: header.previewFocused
                ? Math.max(380, Math.min(460, header.width * 0.39))
                : header.width < 1100 ? 286 : 316
            Layout.fillHeight: true
            Layout.topMargin: sessionPanel.verticalInset
            Layout.bottomMargin: sessionPanel.verticalInset
        }

        Item { visible: header.previewFocused; Layout.fillWidth: true }

        Item {
            id: sessionPanel
            objectName: "sessionPanel"
            readonly property int verticalInset: 3
            Layout.preferredWidth: statusLamp.implicitWidth + (header.operationsLocked ? 94 : 12)
            Layout.fillHeight: true

            Rectangle {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                width: 1
                height: parent.height - 2 * sessionPanel.verticalInset
                color: header.theme.border
                visible: !header.previewFocused
            }

            RowLayout {
                id: stationStatus
                anchors.left: parent.left
                anchors.leftMargin: 8
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.topMargin: sessionPanel.verticalInset
                anchors.bottomMargin: sessionPanel.verticalInset
                spacing: 7

                StatusLamp {
                    id: statusLamp
                    objectName: "monitoringIndicator"
                    tone: header.lampTone
                    statusText: header.statusText
                    currentOnly: header.previewFocused
                    activeLabel: !currentOnly && header.runState === "Running" && tone === "amber"
                        ? qsTr("Warning") : header.statusText
                    theme: header.theme
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }

                ActionButton {
                    id: unlockButton
                    objectName: "guiUnlockButton"
                    visible: header.operationsLocked
                    theme: header.theme
                    implicitHeight: 26
                    horizontalPadding: 6
                    font.pixelSize: 12
                    text: qsTr("Unlock GUI")
                    onClicked: header.unlockRequested()
                }

                HoverHandler { id: statusHover }
                ToolTip.visible: statusHover.hovered
                ToolTip.text: header.statusText
            }
        }
    }
}
