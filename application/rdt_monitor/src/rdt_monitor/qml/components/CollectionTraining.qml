import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var collection
    required property var recipeLibrary
    objectName: "collectionPopup"
    property int stage: 0
    property int regionRole: -1
    property string lastManifest: ""
    property string lastExport: ""
    property bool showTrainingOptions: false
    property bool showRecipeOptions: false
    property bool showMarkerOptions: false
    property bool returnToSave: false
    readonly property bool hasExport: !!collection.status.export
    readonly property string nextAction: {
        const status = collection.status
        if (stage === 0) {
            if (returnToSave) return status.markerIssues[0] || qsTr("Confirm both markers to return to Save.")
            if (status.captureActive)
                return status.values.mode === "manual" ? qsTr("Move the specimen and capture each sample.")
                                                      : qsTr("Collecting at detected returns.")
            if (status.hasCollection) return qsTr("Open Review to check the saved samples.")
            if (!status.canCollect) return status.prerequisites.split(";")[0]
            if (!status.markersConfirmed) return qsTr("Confirm both markers now so they are ready when you save.")
            return qsTr("Ready to collect samples.")
        }
        if (stage === 1) {
            if (status.reviewed < status.samples) return qsTr("Review every image before confirming.")
            if (!status.confirmed) return qsTr("Confirm that the specimen remained undamaged.")
            return qsTr("Review complete. Continue to Train.")
        }
        if (stage === 2) {
            if (status.training) return ""
            if (hasExport) return qsTr("Model ready. Continue to Save.")
            if (status.canTrain) return qsTr("Ready to train PatchCore.")
            return status.trainingIssues[0] || ""
        }
        if (status.savedRecipe) return qsTr("Recipe saved")
        return status.saveIssues[0] || qsTr("Ready to save the inspection recipe.")
    }
    readonly property var regionColorRoles: ["inspectionRoi", "startMarker", "positionMarker"]
    readonly property var existingFamilies: {
        const families = recipeLibrary?.status.families ?? []
        return [...families].filter(name => name !== "Unassigned family")
    }
    property bool customFamily: false

    function goToStep(step: int) {
        if (step !== 0) returnToSave = false
        stage = step
        if (step === 1) collection.showReview()
    }

    component HelpButton: ActionButton {
        id: help
        required property string topic
        required property string helpText
        theme: popup.theme
        text: "?"
        implicitWidth: 22
        implicitHeight: 22
        horizontalPadding: 0
        font.bold: true
        Accessible.name: qsTr("Help: %1").arg(topic)
        ToolTip.visible: hovered && !details.visible
        ToolTip.text: Accessible.name
        onVisibleChanged: if (!visible && details.visible) details.close()
        onClicked: {
            const origin = mapToItem(details.parent, width, height)
            details.x = Math.max(8, Math.min(origin.x - details.width, details.parent.width - details.width - 8))
            details.y = origin.y + details.height + 8 <= details.parent.height
                ? origin.y : Math.max(8, origin.y - height - details.height)
            details.open()
        }
        Popup {
            id: details
            objectName: help.objectName + "Popup"
            parent: Overlay.overlay
            width: Math.min(390, parent.width - 16)
            height: Math.min(helpBody.implicitHeight + 20, parent.height - 16, 300)
            padding: 10
            focus: true
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
            background: Rectangle { color: popup.theme.surface; border.color: popup.theme.border; radius: 6 }
            contentItem: ScrollView {
                id: helpScroll
                contentWidth: availableWidth
                clip: true
                Column {
                    id: helpBody
                    width: helpScroll.availableWidth
                    spacing: 6
                    Label { width: parent.width; text: help.topic; color: popup.theme.heading; font.bold: true; wrapMode: Text.WordWrap }
                    Label { width: parent.width; text: help.helpText; textFormat: Text.PlainText; color: popup.theme.text; wrapMode: Text.WrapAnywhere }
                }
            }
        }
    }

    component RegionToolButton: ActionButton {
        required property int regionIndex
        theme: popup.theme
        selectionColor: popup.theme.colors[popup.regionColorRoles[regionIndex]]
        highlighted: popup.regionRole === regionIndex - 1
        Accessible.checkable: true
        Accessible.checked: highlighted
        onClicked: popup.regionRole = regionIndex - 1
    }

    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape
    onOpened: {
        customFamily = false
        recipeLibrary.refresh()
        lastManifest = collection.status.manifest
        lastExport = collection.status.export
        if (collection.status.training) goToStep(2)
        else if (hasExport) goToStep(3)
        else if (collection.status.hasCollection) goToStep(1)
        else goToStep(0)
    }
    background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 8 }
    Connections {
        target: collection
        function onChanged() {
            if (collection.status.manifest !== popup.lastManifest) {
                popup.lastManifest = collection.status.manifest
                popup.returnToSave = false
                popup.goToStep(collection.status.manifest ? 1 : 0)
            }
            if (collection.status.export !== popup.lastExport) {
                popup.lastExport = collection.status.export
                if (popup.hasExport) popup.goToStep(3)
            }
            if (popup.returnToSave && collection.status.canSaveComplete) {
                popup.returnToSave = false
                popup.goToStep(3)
            }
            if (collection.status.training) popup.goToStep(2)
        }
    }
    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label { text: qsTr("Prepare inspection recipe"); color: popup.theme.heading; font.bold: true; font.pixelSize: 18 }
            Item { Layout.fillWidth: true }
            HelpButton {
                topic: qsTr("Collection, review and training")
                helpText: qsTr("Review every candidate and confirm that the specimen remained undamaged before training. Closing this panel leaves jobs running. Training does not activate the model for live inspection.")
            }
            ActionButton { objectName: "collectionClose"; theme: popup.theme; text: "Close"; onClicked: popup.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            ActionButton { objectName: "collectionStage"; theme: popup.theme; text: qsTr("1  Collect"); highlighted: popup.stage === 0; enabled: !collection.status.training; onClicked: popup.goToStep(0) }
            ActionButton { objectName: "reviewStage"; theme: popup.theme; text: qsTr("2  Review"); highlighted: popup.stage === 1; enabled: collection.status.hasCollection && !collection.status.training; onClicked: popup.goToStep(1) }
            ActionButton { objectName: "trainingStage"; theme: popup.theme; text: qsTr("3  Train"); highlighted: popup.stage === 2; enabled: collection.status.hasCollection; onClicked: popup.goToStep(2) }
            ActionButton { objectName: "saveStage"; theme: popup.theme; text: qsTr("4  Save"); highlighted: popup.stage === 3; enabled: popup.hasExport && !collection.status.training; onClicked: popup.goToStep(3) }
            Item { Layout.fillWidth: true }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                RowLayout {
                    visible: popup.stage === 0
                    Layout.fillWidth: true
                    RegionToolButton { objectName: "editTrainingRoi"; regionIndex: 0; text: qsTr("Training ROI") }
                    RegionToolButton { objectName: "editStartMarker"; regionIndex: 1; text: qsTr("Start marker") }
                    RegionToolButton { objectName: "editPositionMarker"; regionIndex: 2; text: qsTr("Position marker") }
                    Item { Layout.fillWidth: true }
                    HelpButton {
                        topic: qsTr("Training ROI and markers")
                        helpText: qsTr("Draw or resize the Training ROI around the surface to inspect. Changes apply to subsequent captures. Saved samples retain their own crops. Draw distinct blue Start and amber Position regions, then confirm the marker setup.")
                            + (collection.status.markerIssues.length ? "\n\n" + collection.status.markerIssues.join("\n") : "")
                    }
                }
                RegionCanvas {
                    objectName: "trainingCanvas"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: popup.theme
                    source: collection.status.imageSource
                    region: popup.stage !== 0 || popup.regionRole === -1 ? collection.status.region : collection.status.markerRegions[popup.regionRole]
                    regionColor: popup.theme.colors[popup.regionColorRoles[popup.stage === 0 ? popup.regionRole + 1 : 0]]
                    showRegionLabels: false
                    selectBackgroundOnClick: true
                    backgroundRegions: {
                        if (popup.stage !== 0) return []
                        let items = []
                        let shapes = [collection.status.region, ...collection.status.markerRegions]
                        for (let i = 0; i < shapes.length; ++i) {
                            let r = shapes[i]
                            if (i - 1 !== popup.regionRole && r && r.length === 4)
                                items.push({left:r[0], top:r[1], width:r[2], height:r[3], role:i - 1, colorRole:popup.regionColorRoles[i], selectable:true})
                        }
                        return items
                    }
                    emptyText: qsTr("No image")
                    editable: popup.stage === 0 && (popup.regionRole === -1 ? collection.status.roiEditable : collection.status.markerEditable)
                    onRegionSelected: function(role) { popup.regionRole = role }
                    onRegionEdited: function(left, top, width, height) {
                        if (popup.regionRole === -1) collection.setRegion(left, top, width, height)
                        else collection.setMarkerRegion(popup.regionRole, left, top, width, height)
                    }
                    Accessible.name: "Training ROI and marker region editor"
                }
            }
            ColumnLayout {
                Layout.minimumWidth: 295
                Layout.maximumWidth: 295
                Layout.preferredWidth: 295
                Layout.fillHeight: true
                Label { Layout.fillWidth: true; text: collection.status.identity; wrapMode: Text.WordWrap; color: popup.theme.text; maximumLineCount: 2; elide: Text.ElideMiddle }
                Label { text: "Saved " + collection.status.saved + " / " + collection.status.target + " · Reviewed " + collection.status.reviewed + " / " + collection.status.samples; color: popup.theme.secondary }
                Label { visible: popup.stage === 0 && collection.status.values.mode === "auto"; text: qsTr("Observed cycles: %1").arg(collection.status.observed); color: popup.theme.secondary; font.pixelSize: 12 }
                ScrollView {
                    id: scroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: scroll.availableWidth
                        spacing: 8
                        ColumnLayout {
                            visible: popup.stage === 0
                            Layout.fillWidth: true
                            RowLayout {
                                Layout.fillWidth: true
                                Label { Layout.fillWidth: true; text: qsTr("Movement and target (%1–%2)").arg(collection.status.targetMin).arg(collection.status.targetMax); color: popup.theme.secondary; font.pixelSize: 12 }
                                HelpButton {
                                    topic: qsTr("Collection mode")
                                    helpText: qsTr("In Robot mode, confirming markers starts counting-only synchronization. Start collection separately. In Manual mode, move the UUT and capture each sample yourself.")
                                }
                            }
                            RowLayout {
                                ActionButton { theme: popup.theme; text: (collection.status.values.mode === "auto" ? "● " : "") + "Robot"; enabled: collection.status.editable; onClicked: collection.editField("mode", "auto") }
                                ActionButton { theme: popup.theme; text: (collection.status.values.mode === "manual" ? "● " : "") + "Manual movement"; enabled: collection.status.editable; onClicked: collection.editField("mode", "manual") }
                                EntryField { objectName: "collectionTarget"; theme: popup.theme; attention: !collection.status.targetValid && collection.status.editable; Layout.fillWidth: true; Layout.minimumWidth: 0; implicitWidth: 70; text: String(collection.status.values.target); enabled: collection.status.editable; onTextEdited: collection.editField("target", Number(text)); Accessible.name: qsTr("Candidate target %1 to %2 images").arg(collection.status.targetMin).arg(collection.status.targetMax) }
                            }
                            ActionButton { objectName: "collectionConfigure"; theme: popup.theme; text: collection.status.restart ? "Restart marker synchronization" : "Confirm marker setup…"; enabled: collection.status.canConfigure; onClicked: collection.configureSynchronization() }
                            ActionButton { objectName: "collectionUseMarkerFrame"; theme: popup.theme; text: "Use camera for marker setup"; visible: collection.status.hasCollection; enabled: collection.status.canUseMarkerFrame; onClicked: collection.useCameraFrameForMarkers() }
                            ActionButton { objectName: "collectionUseFrame"; theme: popup.theme; attention: !collection.status.imageSource && collection.status.canUseFrame; text: "Use camera frame / new draft"; enabled: collection.status.canUseFrame; onClicked: collection.useCameraFrame() }
                            Label { text: "Training ROI · % of image"; visible: popup.regionRole === -1; color: popup.theme.secondary }
                            GridLayout {
                                visible: popup.regionRole === -1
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
                                            objectName: "trainingCoordinate" + index
                                            theme: popup.theme
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            implicitWidth: 70
                                            text: (collection.status.coordinates[index] * 100).toFixed(2)
                                            enabled: collection.status.roiEditable
                                            onTextEdited: edited = true
                                            onEditingFinished: {
                                                if (!edited) return
                                                edited = false
                                                let values = collection.status.coordinates.slice()
                                                values[index] = Number(text) / 100
                                                collection.setRegion(values[0], values[1], values[2], values[3])
                                            }
                                        }
                                    }
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                ActionButton { theme: popup.theme; text: "Output folder"; enabled: collection.status.editable; onClicked: collection.chooseFolder() }
                                Item { Layout.fillWidth: true }
                                HelpButton {
                                    topic: qsTr("Collection output")
                                    helpText: qsTr("Candidate images and their metadata are saved under this folder:") + "\n" + collection.status.values.folder
                                }
                            }
                        }
                        ColumnLayout {
                            visible: popup.stage === 1
                            Layout.fillWidth: true
                            RowLayout {
                                Layout.fillWidth: true
                                ActionButton { objectName: "previousCandidate"; theme: popup.theme; text: "Previous"; enabled: collection.status.canReview && collection.status.sample > 1; onClicked: collection.selectSample(collection.status.sample - 1) }
                                Label { text: collection.status.sample + " / " + collection.status.samples; color: popup.theme.text }
                                ActionButton { objectName: "nextCandidate"; theme: popup.theme; text: "Next"; enabled: collection.status.canReview && collection.status.sample < collection.status.samples; onClicked: collection.selectSample(collection.status.sample + 1) }
                                Item { Layout.fillWidth: true }
                                HelpButton {
                                    topic: qsTr("Review candidates")
                                    helpText: qsTr("Check each source frame and crop for specimen damage, incorrect return position and poor lighting. Each outline shows the saved ROI. Incomplete or changed candidates cannot be used for training.")
                                }
                            }
                            Switch { text: "ROI crop"; checked: collection.status.crop; enabled: collection.status.canReview; onToggled: collection.setCrop(checked) }
                            Label { text: collection.status.samples ? "Cycle " + collection.status.sampleCycle + " · Frame " + collection.status.sampleFrame : "No candidate selected"; color: popup.theme.text }
                        }
                        ColumnLayout {
                            visible: popup.stage === 2
                            Layout.fillWidth: true
                            RowLayout {
                                Layout.fillWidth: true
                                Rectangle { width: 12; height: 12; radius: 6; color: collection.status.training ? popup.theme.colors.accent : collection.status.canExport ? popup.theme.colors.accent : popup.theme.secondary }
                                Label { objectName: "trainingPhase"; Layout.fillWidth: true; text: collection.status.trainingPhase; color: popup.theme.text; font.pixelSize: 12; font.bold: true; wrapMode: Text.WordWrap }
                                HelpButton {
                                    objectName: "trainingProgressHelp"
                                    topic: qsTr("Training progress")
                                    helpText: qsTr("The progress bar indicates activity. Training duration is unknown.")
                                        + (collection.status.log ? "\n\n" + collection.status.log : "")
                                }
                            }
                            ProgressBar { objectName: "trainingProgress"; Layout.fillWidth: true; from: 0; to: 1; value: collection.status.canExport && !collection.status.training ? 1 : 0; indeterminate: collection.status.training; Accessible.name: collection.status.training ? "Training in progress; duration unknown" : collection.status.trainingPhase }
                            ActionButton {
                                theme: popup.theme
                                text: popup.showTrainingOptions ? qsTr("Hide training options") : qsTr("Training options…")
                                visible: !collection.status.training
                                onClicked: popup.showTrainingOptions = !popup.showTrainingOptions
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                visible: popup.showTrainingOptions && !collection.status.training
                                ActionButton { theme: popup.theme; text: "Choose training Python"; enabled: collection.status.canChoose; onClicked: collection.choosePython() }
                                Item { Layout.fillWidth: true }
                                HelpButton {
                                    topic: qsTr("Training Python")
                                    helpText: qsTr("Choose the Python executable from the Anomalib training environment. Training on normal samples does not validate defect detection accuracy.")
                                        + (collection.status.values.python ? "\n\n" + collection.status.values.python : "")
                                }
                            }
                            Label { Layout.fillWidth: true; visible: collection.status.availableExports.length > 0 && !collection.status.training; text: qsTr("Existing models"); color: popup.theme.secondary; font.pixelSize: 12 }
                            ComboBox { id: collectionModels; objectName: "collectionModels"; Layout.fillWidth: true; visible: collection.status.availableExports.length > 0 && !collection.status.training; model: collection.status.availableExports; textRole: "label"; valueRole: "path"; enabled: collection.status.canLoadExport }
                            ActionButton { objectName: "selectCollectionModel"; theme: popup.theme; Layout.fillWidth: true; visible: collectionModels.visible; text: qsTr("Use selected model"); enabled: collection.status.canLoadExport && collectionModels.currentIndex >= 0; onClicked: collection.loadExport(collectionModels.currentValue) }
                            ActionButton { objectName: "loadTrainingExport"; theme: popup.theme; text: qsTr("Browse for model…"); visible: popup.showTrainingOptions; enabled: collection.status.canLoadExport; onClicked: collection.chooseExport() }
                        }
                        ColumnLayout {
                            visible: popup.stage === 3
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true
                                text: collection.status.matchingMarkers ? qsTr("Markers confirmed for this collection")
                                                                       : qsTr("Marker setup required")
                                color: collection.status.matchingMarkers ? popup.theme.colors.normal : popup.theme.colors.review
                                font.bold: true
                                wrapMode: Text.WordWrap
                            }
                            ActionButton {
                                objectName: "configureMarkersForSave"
                                theme: popup.theme
                                text: qsTr("Set up markers…")
                                visible: !collection.status.matchingMarkers
                                enabled: collection.status.canChoose
                                onClicked: {
                                    popup.returnToSave = true
                                    popup.goToStep(0)
                                    if (collection.status.canUseMarkerFrame) collection.useCameraFrameForMarkers()
                                }
                            }
                            ActionButton {
                                theme: popup.theme
                                text: popup.showMarkerOptions ? qsTr("Hide marker options") : qsTr("Reuse markers from a recipe…")
                                visible: !collection.status.matchingMarkers
                                onClicked: popup.showMarkerOptions = !popup.showMarkerOptions
                            }
                            ActionButton { objectName: "useLoadedMarkers"; theme: popup.theme; Layout.fillWidth: true; text: qsTr("Use markers from loaded recipe"); visible: popup.showMarkerOptions && collection.status.canUseLoadedBase && !collection.status.matchingMarkers; onClicked: collection.useLoadedMarkerSetup() }
                            ActionButton { objectName: "chooseExistingMarkerSetup"; theme: popup.theme; Layout.fillWidth: true; text: qsTr("Use markers from an existing recipe…"); visible: popup.showMarkerOptions && !collection.status.matchingMarkers; enabled: collection.status.canChoose; onClicked: collection.chooseExistingMarkerSetup() }
                            Repeater {
                                model: [{key:"familyName",label:"Inspection recipe name"},{key:"uutFamily",label:"UUT family"},{key:"uutName",label:"UUT name"},{key:"uutArticle",label:"Article number (12 digits, optional)"},{key:"uutBatch",label:"Batch (optional)"},{key:"notes",label:"Purpose notes"},{key:"threshold",label:"Detector threshold"},{key:"margin",label:"Inclusive review margin"}]
                                ColumnLayout {
                                    id: field
                                    required property var modelData
                                    readonly property bool isFamily: modelData.key === "uutFamily"
                                    readonly property bool basicField: ["familyName", "uutFamily", "uutName"].includes(modelData.key)
                                    readonly property var familyNames: popup.existingFamilies ?? []
                                    readonly property int existingFamilyIndex: familyNames.indexOf(collection.status.values.uutFamily)
                                    readonly property int familyChoice: popup.customFamily ? 0 : existingFamilyIndex + 1
                                    function chooseFamily(index: int) {
                                        popup.customFamily = index === 0
                                        if (index > 0)
                                            collection.editField("uutFamily", familyNames[index - 1])
                                        else if (existingFamilyIndex >= 0)
                                            collection.editField("uutFamily", "")
                                    }
                                    property bool needsAttention: collection.status.canExport && ((modelData.key === "familyName" && collection.status.recipeNameMissing) || (modelData.key === "uutArticle" && collection.status.articleInvalid) || (modelData.key === "threshold" && collection.status.thresholdInvalid) || (modelData.key === "margin" && collection.status.marginInvalid))
                                    visible: basicField || popup.showRecipeOptions || needsAttention
                                    Layout.fillWidth: true
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Label { Layout.fillWidth: true; text: field.modelData.label + (field.modelData.key === "familyName" ? " *" : ""); color: field.needsAttention ? popup.theme.colors.review : popup.theme.secondary }
                                        HelpButton {
                                            visible: !!helpText
                                            topic: field.modelData.label
                                            helpText: {
                                                switch (field.modelData.key) {
                                                case "familyName": return qsTr("Enter a name for the inspection recipe before saving.")
                                                case "uutFamily": return qsTr("Choose a family from the current Recipe library, or enter a family name.")
                                                case "uutArticle": return qsTr("Use exactly 12 digits, or leave blank.")
                                                case "threshold": return qsTr("Enter a value greater than 0 and less than 1.")
                                                case "margin": return qsTr("The review band includes both endpoints. Keep threshold ± margin within 0–1. This band is not a confidence interval.")
                                                default: return ""
                                                }
                                            }
                                        }
                                    }
                                    Loader {
                                        active: field.isFamily
                                        visible: active
                                        Layout.fillWidth: true
                                        sourceComponent: ComboBox {
                                            objectName: "trainingFamilyPicker"
                                            enabled: collection.status.canChoose
                                            Accessible.name: qsTr("UUT family")
                                            model: [qsTr("Enter family name…")].concat(field.familyNames)
                                            currentIndex: field.familyChoice
                                            onActivated: function(index) { field.chooseFamily(index) }
                                        }
                                    }
                                    EntryField {
                                        objectName: "training" + field.modelData.key
                                        visible: !field.isFamily || field.familyChoice === 0
                                        theme: popup.theme
                                        attention: field.needsAttention
                                        Accessible.name: field.modelData.label + (field.needsAttention ? " · input required or invalid" : "")
                                        Layout.fillWidth: true
                                        text: String(collection.status.values[field.modelData.key])
                                        enabled: collection.status.canChoose
                                        maximumLength: field.modelData.key === "notes" ? 2000 : 128
                                        onTextEdited: collection.editField(field.modelData.key, field.modelData.key === "threshold" || field.modelData.key === "margin" ? Number(text) : text)
                                    }
                                }
                            }
                            ActionButton {
                                theme: popup.theme
                                text: popup.showRecipeOptions ? qsTr("Hide recipe options") : qsTr("More recipe options…")
                                onClicked: popup.showRecipeOptions = !popup.showRecipeOptions
                            }
                            ActionButton { objectName: "inspectTrainingExport"; theme: popup.theme; text: qsTr("Inspect export offline"); visible: popup.showRecipeOptions; enabled: collection.status.canExport; onClicked: collection.inspectExport() }
                        }
                    }
                }
                Label {
                    objectName: "collectionNextAction"
                    Layout.fillWidth: true
                    visible: !!text
                    text: popup.nextAction
                    color: popup.stage === 3 && !collection.status.saveReady ? popup.theme.colors.review : popup.theme.text
                    wrapMode: Text.WordWrap
                    font.pixelSize: 12
                    font.bold: true
                }
                CheckBox { objectName: "confirmUndamaged"; text: "Specimen remained undamaged"; visible: popup.stage === 1; checked: collection.status.confirmed; enabled: collection.status.canConfirm; onToggled: collection.setConfirmed(checked) }
                ActionButton { objectName: "loadCandidateCollection"; theme: popup.theme; Layout.fillWidth: true; text: "Load collection…"; visible: popup.stage === 0 && !collection.status.captureActive && !popup.returnToSave; enabled: collection.status.canChoose; onClicked: collection.chooseCollection() }
                ActionButton {
                    objectName: "continueToReview"
                    theme: popup.theme
                    highlighted: true
                    Layout.fillWidth: true
                    text: qsTr("Continue to Review")
                    visible: popup.stage === 0 && collection.status.hasCollection && !popup.returnToSave
                    enabled: collection.status.canReview
                    onClicked: popup.goToStep(1)
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: popup.stage === 0 && !collection.status.hasCollection && !collection.status.captureActive
                    ActionButton { objectName: "collectCandidates"; theme: popup.theme; kind: "start"; Layout.fillWidth: true; text: "Collect candidates"; enabled: collection.status.canCollect; onClicked: collection.collect() }
                    HelpButton {
                        topic: qsTr("Collect candidates")
                        helpText: [collection.status.sourceStatus, collection.status.captureActive
                            ? qsTr("Capture is active. Manual mode uses the Capture sample button and Robot mode saves at recognized returns.")
                            : collection.status.prerequisites].filter(Boolean).join("\n\n")
                    }
                }
                RowLayout {
                    visible: popup.stage === 0 && collection.status.captureActive
                    Layout.fillWidth: true
                    ActionButton { objectName: "captureCandidateCycle"; theme: popup.theme; Layout.fillWidth: true; text: "Capture sample"; visible: collection.status.values.mode === "manual"; enabled: collection.status.canCapture; onClicked: collection.captureCycle() }
                    ActionButton { objectName: "stopCandidateCollection"; theme: popup.theme; kind: "stop"; Layout.fillWidth: true; text: "Stop collection"; enabled: collection.status.canStop; onClicked: collection.stopCollection() }
                }
                ActionButton {
                    objectName: "continueToTrain"
                    theme: popup.theme
                    highlighted: true
                    Layout.fillWidth: true
                    text: qsTr("Continue to Train")
                    visible: popup.stage === 1
                    enabled: collection.status.canConfirm && collection.status.confirmed
                    onClicked: popup.goToStep(2)
                }
                ActionButton {
                    objectName: "reuseExistingModel"
                    theme: popup.theme
                    Layout.fillWidth: true
                    text: qsTr("Use an existing model…")
                    visible: popup.stage === 1 && !popup.hasExport && collection.status.availableExports.length > 0
                    enabled: collection.status.canLoadExport
                    onClicked: {
                        const models = collection.status.availableExports
                        if (models.length === 1) collection.loadExport(models[0].path)
                        else popup.goToStep(2)
                    }
                }
                RowLayout {
                    visible: popup.stage === 2
                    Layout.fillWidth: true
                    ActionButton { objectName: "trainPatchCore"; theme: popup.theme; kind: "start"; Layout.fillWidth: true; text: popup.hasExport ? qsTr("Train a new model") : qsTr("Train PatchCore"); visible: !collection.status.training && (!popup.hasExport || popup.showTrainingOptions); enabled: collection.status.canTrain; onClicked: collection.train() }
                    ActionButton { objectName: "cancelCandidateTraining"; theme: popup.theme; kind: "stop"; Layout.fillWidth: true; text: "Cancel training"; visible: collection.status.training; onClicked: collection.cancelTraining() }
                    ActionButton { objectName: "continueToSave"; theme: popup.theme; highlighted: true; Layout.fillWidth: true; text: qsTr("Continue to Save"); visible: popup.hasExport; enabled: collection.status.canExport; onClicked: popup.goToStep(3) }
                    HelpButton {
                        topic: qsTr("Train PatchCore")
                        helpText: qsTr("Review the candidates, confirm the specimen condition and select the training environment.")
                            + (collection.status.trainingIssues.length ? "\n\n" + collection.status.trainingIssues.join("\n") : "")
                    }
                }
                ActionButton {
                    theme: popup.theme
                    Layout.fillWidth: true
                    text: qsTr("Return to Review")
                    visible: popup.stage === 2 && !popup.hasExport && !collection.status.training
                        && (!collection.status.canConfirm || !collection.status.confirmed)
                    enabled: collection.status.hasCollection
                    onClicked: popup.goToStep(1)
                }
                Label { objectName: "savedInspectionRecipe"; Layout.fillWidth: true; visible: popup.stage === 3 && !!collection.status.savedRecipe; text: collection.status.savedRecipe; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideMiddle; ToolTip.visible: savedRecipeHover.hovered; ToolTip.text: text; HoverHandler { id: savedRecipeHover } }
                ActionButton { objectName: "loadSavedInspectionRecipe"; theme: popup.theme; highlighted: true; Layout.fillWidth: true; text: "Load saved recipe"; visible: popup.stage === 3 && !!collection.status.savedRecipe; enabled: collection.status.canLoadSavedRecipe; onClicked: { if (collection.loadSavedRecipe()) popup.close() } }
                RowLayout {
                    Layout.fillWidth: true
                    visible: popup.stage === 3 && !collection.status.savedRecipe
                    ActionButton { objectName: "saveCandidateRecipe"; theme: popup.theme; kind: "start"; Layout.fillWidth: true; text: "Save inspection recipe…"; enabled: collection.status.saveReady; onClicked: collection.chooseCompleteRecipe() }
                    HelpButton {
                        objectName: "saveRequirements"
                        topic: qsTr("Save inspection recipe")
                        helpText: qsTr("The recipe bundles confirmed markers, the fixed inspection ROI and the trained model. Keep the model files with the recipe.")
                            + (collection.status.canExport ? "\n\n" + qsTr("Markers: %1").arg(collection.status.recipeSetup) : "")
                            + (collection.status.export ? "\n\n" + collection.status.export : "")
                            + (collection.status.saveIssues.length ? "\n\n" + collection.status.saveIssues.join("\n") : "")
                    }
                }
            }
        }
        Label { Layout.fillWidth: true; visible: !!collection.status.error; text: collection.status.error; color: popup.theme.colors.review; wrapMode: Text.WrapAnywhere; maximumLineCount: 2; elide: Text.ElideRight }
    }
}
