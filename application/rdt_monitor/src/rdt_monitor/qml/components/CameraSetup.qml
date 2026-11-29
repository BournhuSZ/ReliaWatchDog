import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var setup
    objectName: "cameraSetupPopup"
    property bool advanced: false
    visible: setup.status.open
    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape
    onOpened: advanced = false
    onClosed: { if (setup.status.open) setup.cancel() }
    background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 8 }
    contentItem: ColumnLayout {
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            Label { text: setup.status.calibrating ? "LIVE TIMING CALIBRATION" : "FROZEN CAMERA SETUP / UNQUALIFIED"; color: popup.theme.heading; font.bold: true; font.pixelSize: 18 }
            Item { Layout.fillWidth: true }
            ActionButton { objectName: "cancelCameraSetup"; theme: popup.theme; text: "Cancel"; onClicked: setup.cancel() }
        }
        RowLayout {
            id: runModeBar
            objectName: "setupRunModeBar"
            visible: popup.setup.status.values.specimenId !== "TRAINING-COLLECTION"
            enabled: !popup.setup.status.calibrating
            Layout.fillWidth: true
            Layout.preferredHeight: 2 * popup.theme.controlHeight + 4
            Layout.minimumHeight: Layout.preferredHeight
            Layout.maximumHeight: Layout.preferredHeight
            spacing: 12

            ColumnLayout {
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 450
                Layout.minimumWidth: 360
                Layout.maximumWidth: 450
                spacing: 4

                Label { text: qsTr("Run mode"); color: popup.theme.heading }
                RowLayout {
                    Layout.fillWidth: true
                    uniformCellSizes: true
                    spacing: 6

                    RadioButton {
                        objectName: "setupCountingOnly"
                        Layout.fillWidth: true
                        Layout.preferredHeight: popup.theme.controlHeight
                        text: qsTr("Counting only")
                        checked: popup.setup.status.runMode === "count_only"
                        onClicked: popup.setup.setRunMode("count_only")
                    }
                    RadioButton {
                        objectName: "setupCountAndInspect"
                        Layout.fillWidth: true
                        Layout.preferredHeight: popup.theme.controlHeight
                        enabled: popup.setup.status.bound
                        text: qsTr("Count and inspect")
                        checked: popup.setup.status.runMode === "count_and_inspect"
                        onClicked: popup.setup.setRunMode("count_and_inspect")
                        ToolTip.visible: hovered && !enabled
                        ToolTip.text: qsTr("Load a recipe with a detector to inspect.")
                    }
                    RadioButton {
                        objectName: "setupCountAndSave"
                        Layout.fillWidth: true
                        Layout.preferredHeight: popup.theme.controlHeight
                        text: qsTr("Count + photo")
                        checked: popup.setup.status.runMode === "count_and_save"
                        onClicked: popup.setup.setRunMode("count_and_save")
                    }
                }
            }

            Item { Layout.fillWidth: true }

            Item {
                objectName: "setupRunModeOptions"
                Layout.fillWidth: true
                Layout.preferredWidth: 390
                Layout.minimumWidth: 310
                Layout.maximumWidth: 390
                Layout.fillHeight: true

                RowLayout {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    visible: popup.setup.status.inspect
                    spacing: 8

                    Item { Layout.fillWidth: true }
                    Label { text: qsTr("Inspection mode"); color: popup.theme.heading }
                    ComboBox {
                        objectName: "setupInspectionMode"
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.preferredWidth: 200
                        Layout.maximumWidth: 200
                        Layout.preferredHeight: popup.theme.controlHeight
                        Accessible.name: qsTr("Inspection mode")
                        model: [qsTr("Single frame · trigger frame"), qsTr("Three frames · vote")]
                        currentIndex: popup.setup.status.inspectionFrames === 1 ? 0 : 1
                        onActivated: (index) => popup.setup.setInspectionFrames(index === 0 ? 1 : 3)
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    visible: popup.setup.status.runMode === "count_and_save"
                    spacing: 4

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: popup.theme.controlHeight
                        spacing: 8

                        CheckBox {
                            id: checkPositionInk
                            objectName: "setupCheckPositionInk"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            Layout.preferredHeight: popup.theme.controlHeight
                            text: qsTr("Check Position mark ink")
                            checked: popup.setup.status.values.checkPositionInk === true
                            enabled: checked || popup.setup.status.values.recognition === "appearance"
                            onClicked: popup.setup.editField("checkPositionInk", checked)
                            ToolTip.visible: hovered
                            ToolTip.text: qsTr("Use an intact dark cross as the Position reference. A cycle is skipped if an arm falls below the saved minimum.")
                        }
                        Label {
                            visible: checkPositionInk.checked
                            text: qsTr("Minimum (%)")
                            color: popup.theme.secondary
                        }
                        EntryField {
                            objectName: "setupPositionInkMinimum"
                            visible: checkPositionInk.checked
                            theme: popup.theme
                            Layout.minimumWidth: 64
                            Layout.preferredWidth: 64
                            Layout.maximumWidth: 64
                            text: String(popup.setup.status.values.positionInkMinimum ?? "")
                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                            Accessible.name: qsTr("Minimum Position mark ink retained, percent")
                            onTextEdited: popup.setup.editField("positionInkMinimum", text)
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignRight
                        text: checkPositionInk.checked && popup.setup.status.positionInkPreview
                            ? qsTr("Frozen frame: %1").arg(popup.setup.status.positionInkPreview) : ""
                        elide: Text.ElideRight
                        color: popup.theme.secondary
                    }
                    Item { Layout.fillHeight: true }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Flow {
                    Layout.fillWidth: true
                    spacing: 5
                    enabled: !setup.status.calibrating
                    Repeater {
                        model: popup.setup.status.markColors
                        ActionButton {
                            required property int index
                            required property string modelData
                            objectName: index === 0 ? "setupSelectStart"
                                : index === 1 ? "setupSelectPosition" : "setupSelectMark" + (index + 1)
                            theme: popup.theme
                            text: index === 0 ? qsTr("Start") : index === 1 ? qsTr("Position") : qsTr("Mark %1").arg(index + 1)
                            selectionColor: popup.theme.colors[modelData]
                            highlighted: popup.setup.status.role === index
                            attention: popup.setup.status.regions[index].length !== 4
                            onClicked: popup.setup.selectRole(index)
                        }
                    }
                    ActionButton {
                        objectName: "setupAddMark"
                        visible: popup.setup.status.values.specimenId !== "TRAINING-COLLECTION"
                        enabled: popup.setup.status.canAddMark
                        theme: popup.theme
                        text: qsTr("Add mark")
                        onClicked: popup.setup.addMark()
                    }
                    ActionButton {
                        objectName: "setupFreezeMarkFrame"
                        visible: popup.setup.status.role >= 2
                        theme: popup.theme
                        text: qsTr("Freeze frame")
                        onClicked: popup.setup.freezeMarkFrame()
                    }
                    ComboBox {
                        objectName: "setupMarkUse"
                        visible: popup.setup.status.role >= 2
                        model: [qsTr("Motion checkpoint"), qsTr("Check at return")]
                        currentIndex: popup.setup.status.checkAtReturn ? 1 : 0
                        Accessible.name: qsTr("Selected marker purpose")
                        onActivated: (index) => popup.setup.setMarkReturnCheck(index === 1)
                    }
                    ActionButton {
                        objectName: "setupRemoveMark"
                        visible: popup.setup.status.role >= 2
                        theme: popup.theme
                        text: qsTr("Remove mark")
                        onClicked: popup.setup.removeMark()
                    }
                    ActionButton {
                        objectName: "setupClearRegion"
                        visible: popup.setup.status.role < 2
                        theme: popup.theme
                        text: qsTr("Clear")
                        onClicked: popup.setup.clearRegion()
                    }
                }
                RegionCanvas {
                    enabled: !setup.status.calibrating
                    objectName: "setupCanvas"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: popup.theme
                    source: setup.status.imageSource
                    region: setup.status.region
                    editable: popup.setup.status.canEditRegion
                    regionColor: popup.theme.colors[popup.setup.status.markColors[popup.setup.status.role]]
                    showRegionLabels: false
                    backgroundRegions: setup.status.backgroundRegions
                    onRegionSelected: function(role) { setup.selectRole(role) }
                    onRegionEdited: function(left, top, width, height) { setup.setRegion(left, top, width, height) }
                    Accessible.name: "Frozen camera marker region editor"
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 300
                Layout.minimumWidth: 300
                Layout.maximumWidth: 300
                Layout.fillHeight: true
                RowLayout {
                    ActionButton { objectName: "setupBasic"; theme: popup.theme; text: (popup.advanced ? "" : "● ") + "Basic"; onClicked: popup.advanced = false }
                    ActionButton { objectName: "setupAdvanced"; theme: popup.theme; text: (popup.advanced ? "● " : "") + "Advanced"; onClicked: popup.advanced = true }
                }
                ScrollView {
                    enabled: !setup.status.calibrating
                    id: scroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: scroll.availableWidth
                        spacing: 8
                        ColumnLayout {
                            visible: !popup.advanced
                            Layout.fillWidth: true
                            Repeater {
                                model: [{key:"specimenId",label:"Actual specimen serial"},{key:"name",label:"Name (optional)"},{key:"batch",label:"Batch (optional)"},{key:"family",label:"UUT family (optional)"},{key:"articleNumber",label:"Article number (12 digits)"}]
                                ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Label { text: modelData.key === "specimenId" && setup.status.values.specimenId === "TRAINING-COLLECTION" ? "Training synchronization (no specimen ID required)" : modelData.label; color: popup.theme.secondary; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    EntryField {
                                        objectName: "setup" + modelData.key
                                        theme: popup.theme
                                        Layout.fillWidth: true
                                        maximumLength: 128
                                        readOnly: modelData.key === "specimenId" && setup.status.values.specimenId === "TRAINING-COLLECTION"
                                        text: String(setup.status.values[modelData.key] || "")
                                        Accessible.name: modelData.label
                                        onTextEdited: setup.editField(modelData.key, text)
                                    }
                                }
                            }
                            Label { Layout.fillWidth: true; text: setup.status.values.recipeName || "Unsaved counting-only setup"; wrapMode: Text.WordWrap; color: popup.theme.heading; font.bold: true }
                            Label { Layout.fillWidth: true; text: setup.status.recipeFile; wrapMode: Text.WrapAnywhere; color: popup.theme.secondary; font.pixelSize: 12 }
                            ActionButton { objectName: "setupLoadRecipe"; theme: popup.theme; text: "Load recipe"; onClicked: setup.chooseRecipe() }
                            ActionButton { objectName: "setupRefreshReferences"; theme: popup.theme; text: "Use frozen marker appearance"; enabled: setup.status.values.recognition === "appearance"; onClicked: setup.refreshReferences() }
                        }
                        ColumnLayout {
                            visible: popup.advanced
                            Layout.fillWidth: true
                            Label { text: "Selected marker · X / Y / W / H (%)"; color: popup.theme.text }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 2
                                Repeater {
                                    model: ["X", "Y", "Width", "Height"]
                                    ColumnLayout {
                                        required property string modelData
                                        required property int index
                                        Layout.fillWidth: true
                                        Label { text: modelData; color: popup.theme.secondary }
                                        EntryField {
                                            property bool edited: false
                                            objectName: "setupCoordinate" + index
                                            theme: popup.theme
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            implicitWidth: 80
                                            enabled: popup.setup.status.canEditRegion
                                            text: (Number(setup.status.coordinates[index]) * 100).toFixed(4)
                                            inputMethodHints: Qt.ImhFormattedNumbersOnly
                                            Accessible.name: "Selected marker " + modelData + " percent"
                                            onTextEdited: edited = true
                                            onEditingFinished: {
                                                if (!edited) return
                                                edited = false
                                                let values = setup.status.coordinates.slice()
                                                values[index] = Number(text) / 100
                                                setup.setRegion(values[0], values[1], values[2], values[3])
                                            }
                                        }
                                    }
                                }
                            }
                            Label { text: "Recognition"; color: popup.theme.secondary }
                            RowLayout {
                                ActionButton { theme: popup.theme; text: (setup.status.values.recognition === "appearance" ? "● " : "") + "Appearance"; onClicked: setup.editField("recognition", "appearance") }
                                ActionButton { theme: popup.theme; text: (setup.status.values.recognition === "brightness" ? "● " : "") + "Brightness"; onClicked: setup.editField("recognition", "brightness") }
                            }
                            Repeater {
                                model: [{key:"stable",label:"Stable frames (1-120)"},{key:"gap",label:"Maximum gap (s)"},{key:"timeout",label:"Cycle timeout (s)"},{key:"brightness",label:"Legacy brightness (0-255)"},{key:"threshold",label:"Detector threshold"},{key:"margin",label:"Inclusive review margin"}]
                                ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    visible: setup.status.bound || (modelData.key !== "threshold" && modelData.key !== "margin")
                                    Label { text: modelData.label; color: popup.theme.secondary }
                                    EntryField {
                                        objectName: "setup" + modelData.key
                                        theme: popup.theme
                                        Layout.fillWidth: true
                                        enabled: modelData.key !== "brightness" || setup.status.values.recognition === "brightness"
                                        text: String(setup.status.values[modelData.key])
                                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                                        Accessible.name: modelData.label
                                        onTextEdited: setup.editField(modelData.key, Number(text))
                                    }
                                }
                            }
                            Label { text: "Recipe name"; color: popup.theme.secondary }
                            EntryField { objectName: "setupRecipeName"; theme: popup.theme; Layout.fillWidth: true; maximumLength: 128; text: setup.status.values.recipeName || ""; onTextEdited: setup.editField("recipeName", text) }
                            Label { text: "Purpose notes"; color: popup.theme.secondary }
                            TextArea {
                                Layout.fillWidth: true
                                implicitHeight: 80
                                text: setup.status.values.notes || ""
                                color: popup.theme.text
                                wrapMode: TextEdit.WordWrap
                                selectByMouse: true
                                background: Rectangle { color: popup.theme.colors.raised; border.width: parent.activeFocus ? 2 : 1; border.color: parent.activeFocus ? popup.theme.focus : popup.theme.border; radius: 6 }
                                onTextChanged: { if (activeFocus && text !== setup.status.values.notes) setup.editField("notes", text) }
                            }
                            Label { Layout.fillWidth: true; text: setup.status.detector; wrapMode: Text.WrapAnywhere; color: popup.theme.secondary; font.pixelSize: 12 }
                        }
                    }
                }
                ActionButton { objectName: "calibrateMarkerTiming"; theme: popup.theme; Layout.fillWidth: true; text: setup.status.calibrating ? "Cancel timing calibration" : "Auto-calibrate marker timing…"; onClicked: { if (setup.status.calibrating) setup.cancelCalibration(); else setup.calibrateTiming() } }
                Label { visible: !!setup.status.calibrationMessage; Layout.fillWidth: true; text: setup.status.calibrationMessage; color: popup.theme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 11 }
                Label { visible: !!setup.status.saveNotice; Layout.fillWidth: true; text: setup.status.saveNotice; color: popup.theme.secondary; wrapMode: Text.WrapAnywhere; font.pixelSize: 11 }
                Label { visible: Number(setup.status.values.stable) > 5; Layout.fillWidth: true; text: "Marker debounce: " + setup.status.values.stable + " consecutive frames are required for BOTH absence and return. At 30 FPS that is about " + (Number(setup.status.values.stable) / 30).toFixed(2) + " s for each state. Short movements will not count."; color: popup.theme.colors.review; wrapMode: Text.WordWrap; font.pixelSize: 11 }
                ActionButton { objectName: "setupUpdateCurrent"; theme: popup.theme; Layout.fillWidth: true; visible: setup.status.canUpdate; text: "Update current recipe"; enabled: setup.status.canSave; onClicked: setup.updateCurrent(); ToolTip.visible: hovered; ToolTip.text: "Replace " + setup.status.recipeFile + " and keep a backup of the previous version." }
                ActionButton { objectName: "setupSaveRevision"; theme: popup.theme; Layout.fillWidth: true; text: setup.status.values.specimenId === "TRAINING-COLLECTION" ? "Save marker setup (optional)…" : "Save new recipe revision"; enabled: setup.status.canSave; onClicked: setup.chooseRevision() }
            }
        }
        Label { Layout.fillWidth: true; visible: !!setup.status.error; text: setup.status.error; wrapMode: Text.WrapAnywhere; maximumLineCount: 2; elide: Text.ElideRight; color: popup.theme.colors.review }
        RowLayout {
            Layout.fillWidth: true
            CheckBox { objectName: "confirmCameraSetup"; Layout.fillWidth: true; text: popup.setup.status.inspect ? qsTr("Markers, inspection crop and test cycles checked") : qsTr("Markers and test cycles checked"); checked: setup.status.confirmed; enabled: setup.status.canConfirm; onToggled: setup.setConfirmed(checked) }
            ActionButton { objectName: "useCameraSetup"; theme: popup.theme; kind: "start"; text: setup.status.values.specimenId === "TRAINING-COLLECTION" ? "Confirm marker setup" : "Use for this run"; enabled: setup.status.canUse; onClicked: setup.accept() }
        }
    }
}
