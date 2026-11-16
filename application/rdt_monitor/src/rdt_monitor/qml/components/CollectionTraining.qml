import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var collection
    objectName: "collectionPopup"
    property int stage: 0
    property int regionRole: -1
    property string lastManifest: ""
    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 8 }
    Connections {
        target: collection
        function onChanged() {
            if (collection.status.manifest && collection.status.manifest !== popup.lastManifest) {
                popup.lastManifest = collection.status.manifest
                popup.stage = 1
            }
            if (collection.status.training) popup.stage = 2
        }
    }
    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label { text: "COLLECT / REVIEW / TRAIN"; color: popup.theme.heading; font.bold: true; font.pixelSize: 18 }
            Item { Layout.fillWidth: true }
            ActionButton { objectName: "collectionClose"; theme: popup.theme; text: "Close"; onClicked: popup.close() }
        }
        Label { Layout.fillWidth: true; text: "UNQUALIFIED · Candidates are not automatically normal. Review every image and explicitly confirm undamaged before Train. Closing this panel leaves jobs running. Training never activates a live model."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true
            ActionButton { objectName: "collectionStage"; theme: popup.theme; text: (popup.stage === 0 ? "● " : "") + "Collection"; onClicked: popup.stage = 0 }
            ActionButton { objectName: "reviewStage"; theme: popup.theme; text: (popup.stage === 1 ? "● " : "") + "Review"; onClicked: { popup.stage = 1; collection.showReview() } }
            ActionButton { objectName: "trainingStage"; theme: popup.theme; text: (popup.stage === 2 ? "● " : "") + "Training"; onClicked: popup.stage = 2 }
            Label { Layout.fillWidth: true; text: collection.status.state; color: popup.theme.secondary; elide: Text.ElideRight }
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
                    ActionButton { objectName: "editTrainingRoi"; theme: popup.theme; attention: collection.status.roiEditable && collection.status.region.length !== 4; text: popup.regionRole === -1 ? "● Training ROI" : "Training ROI"; onClicked: popup.regionRole = -1 }
                    ActionButton { objectName: "editStartMarker"; theme: popup.theme; attention: collection.status.markerEditable && (collection.status.values.mode === "auto" || popup.regionRole !== -1 || collection.status.canExport) && collection.status.markerRegions[0].length !== 4; text: (popup.regionRole === 0 ? "● " : "") + "Start marker"; onClicked: popup.regionRole = 0 }
                    ActionButton { objectName: "editPositionMarker"; theme: popup.theme; attention: collection.status.markerEditable && (collection.status.values.mode === "auto" || popup.regionRole !== -1 || collection.status.canExport) && collection.status.markerRegions[1].length !== 4; text: (popup.regionRole === 1 ? "● " : "") + "Position marker"; onClicked: popup.regionRole = 1 }
                    Label { Layout.fillWidth: true; text: collection.status.markersConfirmed ? (collection.status.values.mode === "manual" ? "Marker setup confirmed · monitoring not started" : "Marker setup confirmed") : collection.status.markersReady && collection.status.markerRegions[0].toString() === collection.status.markerRegions[1].toString() ? "Start and Position markers must be different" : collection.status.markersReady ? "Marker regions drawn · confirm setup" : "Draw both marker regions to commission"; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideRight }
                }
                RegionCanvas {
                    objectName: "trainingCanvas"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    theme: popup.theme
                    source: collection.status.imageSource
                    region: popup.stage !== 0 || popup.regionRole === -1 ? collection.status.region : collection.status.markerRegions[popup.regionRole]
                    regionColor: popup.theme.colors[popup.stage !== 0 || popup.regionRole === -1 ? "inspectionRoi" : popup.regionRole === 0 ? "startMarker" : "positionMarker"]
                    regionLabel: popup.stage !== 0 || popup.regionRole === -1 ? "Training ROI" : popup.regionRole === 0 ? "Start marker" : "Position marker"
                    backgroundRegions: {
                        if (popup.stage !== 0) return []
                        let items = []
                        let shapes = [collection.status.markerRegions[0], collection.status.markerRegions[1], collection.status.region]
                        let roles = [0, 1, -1]
                        let colors = ["startMarker", "positionMarker", "inspectionRoi"]
                        let labels = ["Start marker", "Position marker", "Training ROI"]
                        for (let i = 0; i < shapes.length; ++i) {
                            let r = shapes[i]
                            if (roles[i] !== popup.regionRole && r && r.length === 4)
                                items.push({left:r[0], top:r[1], width:r[2], height:r[3], role:roles[i], colorRole:colors[i], label:labels[i], selectable:true})
                        }
                        return items
                    }
                    emptyText: "Connect a camera, then choose Use camera frame / new draft"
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
                Label { text: collection.status.values.mode === "manual" ? "Manually moved UUT · operator-captured samples" : "Visually observed cycles: " + collection.status.observed; color: popup.theme.secondary; font.pixelSize: 12 }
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
                            Label { Layout.fillWidth: true; text: collection.status.sourceStatus; wrapMode: Text.WordWrap; color: popup.theme.secondary }
                            Label { objectName: "collectionPrerequisites"; Layout.fillWidth: true; text: collection.status.captureActive ? (collection.status.values.mode === "manual" ? (collection.status.canCapture ? "Next: adjust the ROI if needed, then capture a sample." : "Waiting for a fresh frame or the previous sample to finish saving.") : "Collecting at recognized marker returns; adjust the ROI if needed.") : collection.status.prerequisites; wrapMode: Text.WordWrap; color: collection.status.canCollect || collection.status.captureActive ? popup.theme.text : popup.theme.colors.review; font.pixelSize: 12 }
                            Label { text: "UUT movement and target (20–30 images)"; color: popup.theme.secondary; font.pixelSize: 12 }
                            RowLayout {
                                ActionButton { theme: popup.theme; text: (collection.status.values.mode === "auto" ? "● " : "") + "Robot"; enabled: collection.status.editable; onClicked: collection.editField("mode", "auto") }
                                ActionButton { theme: popup.theme; text: (collection.status.values.mode === "manual" ? "● " : "") + "Manual movement"; enabled: collection.status.editable; onClicked: collection.editField("mode", "manual") }
                                EntryField { objectName: "collectionTarget"; theme: popup.theme; attention: !collection.status.targetValid && collection.status.editable; Layout.fillWidth: true; Layout.minimumWidth: 0; implicitWidth: 70; text: String(collection.status.values.target); enabled: collection.status.editable; onTextEdited: collection.editField("target", Number(text)); Accessible.name: "Candidate target 20 to 30 images" }
                            }
                            Label { Layout.fillWidth: true; text: collection.status.values.mode === "auto" ? "Robot: confirming markers starts counting-only synchronization. Start collection separately." : "Manual: confirming markers does not start monitoring. Move the UUT and capture each sample."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
                            ActionButton { objectName: "collectionConfigure"; theme: popup.theme; text: collection.status.restart ? "Restart marker synchronization" : "Confirm marker setup…"; enabled: collection.status.canConfigure; onClicked: collection.configureSynchronization() }
                            ActionButton { objectName: "collectionUseMarkerFrame"; theme: popup.theme; text: "Use camera for marker setup"; visible: collection.status.hasCollection; enabled: collection.status.canUseMarkerFrame; onClicked: collection.useCameraFrameForMarkers() }
                            ActionButton { objectName: "collectionUseFrame"; theme: popup.theme; attention: !collection.status.imageSource && collection.status.canUseFrame; text: "Use camera frame / new draft"; enabled: collection.status.canUseFrame; onClicked: collection.useCameraFrame() }
                            Label { objectName: "markerRequirements"; Layout.fillWidth: true; visible: popup.regionRole !== -1 && collection.status.markerIssues.length > 0; text: "To confirm markers: " + collection.status.markerIssues.join(" · "); color: popup.theme.colors.review; font.pixelSize: 12; wrapMode: Text.WordWrap }
                            Label { text: "Training ROI · % of image"; visible: popup.regionRole === -1; color: popup.theme.secondary }
                            Label { Layout.fillWidth: true; visible: popup.regionRole !== -1; text: "Draw the selected marker on the frozen image, then confirm marker setup. Blue = Start; amber = Position."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
                            Label { Layout.fillWidth: true; visible: popup.regionRole === -1; text: collection.status.captureActive ? "Release the adjusted ROI to apply it to subsequent captures. Robot capture continues while you adjust. Saved samples keep their own ROI." : "Draw or resize the ROI around the UUT."; color: popup.theme.secondary; font.pixelSize: 12; wrapMode: Text.WordWrap }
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
                            ActionButton { theme: popup.theme; text: "Output folder"; enabled: collection.status.editable; onClicked: collection.chooseFolder() }
                            Label { Layout.fillWidth: true; text: collection.status.values.folder; wrapMode: Text.WrapAnywhere; color: popup.theme.secondary; font.pixelSize: 11 }
                        }
                        ColumnLayout {
                            visible: popup.stage === 1
                            Layout.fillWidth: true
                            RowLayout {
                                ActionButton { objectName: "previousCandidate"; theme: popup.theme; text: "Previous"; enabled: collection.status.canReview && collection.status.sample > 1; onClicked: collection.selectSample(collection.status.sample - 1) }
                                Label { text: collection.status.sample + " / " + collection.status.samples; color: popup.theme.text }
                                ActionButton { objectName: "nextCandidate"; theme: popup.theme; text: "Next"; enabled: collection.status.canReview && collection.status.sample < collection.status.samples; onClicked: collection.selectSample(collection.status.sample + 1) }
                            }
                            Switch { text: "ROI crop"; checked: collection.status.crop; enabled: collection.status.canReview; onToggled: collection.setCrop(checked) }
                            Label { text: collection.status.samples ? "Cycle " + collection.status.sampleCycle + " · Frame " + collection.status.sampleFrame : "No candidate selected"; color: popup.theme.text }
                            Label { Layout.fillWidth: true; text: "Inspect every source/crop for damaged specimens, incorrect return pose and bad illumination. Each outline shows its saved ROI. Incomplete or changed candidates cannot train."; wrapMode: Text.WordWrap; color: popup.theme.secondary }
                        }
                        ColumnLayout {
                            visible: popup.stage === 2
                            Layout.fillWidth: true
                            RowLayout {
                                Layout.fillWidth: true
                                Rectangle { width: 12; height: 12; radius: 6; color: collection.status.training ? popup.theme.colors.accent : collection.status.canExport ? popup.theme.colors.accent : popup.theme.secondary }
                                Label { objectName: "trainingPhase"; Layout.fillWidth: true; text: collection.status.trainingPhase; color: popup.theme.text; font.pixelSize: 12; font.bold: true; wrapMode: Text.WordWrap }
                            }
                            ProgressBar { objectName: "trainingProgress"; Layout.fillWidth: true; from: 0; to: 1; value: collection.status.canExport && !collection.status.training ? 1 : 0; indeterminate: collection.status.training; Accessible.name: collection.status.training ? "Training in progress; duration unknown" : collection.status.trainingPhase }
                            Label { Layout.fillWidth: true; text: collection.status.training ? "Working · duration unknown" : "Progress shows activity, not a time estimate."; color: popup.theme.secondary; font.pixelSize: 11; wrapMode: Text.WordWrap }
                            ActionButton { theme: popup.theme; text: "Choose training Python"; enabled: collection.status.canChoose; onClicked: collection.choosePython() }
                            Label { Layout.fillWidth: true; text: collection.status.values.python; wrapMode: Text.WrapAnywhere; color: popup.theme.secondary; font.pixelSize: 11 }
                            Label { Layout.fillWidth: true; text: "Uses the existing separate Anomalib environment. Fitting a normal baseline does not validate defect accuracy."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
                            Repeater {
                                model: [{key:"familyName",label:"Inspection recipe name"},{key:"uutFamily",label:"UUT family"},{key:"uutName",label:"UUT name"},{key:"uutArticle",label:"Article number (12 digits, optional)"},{key:"uutBatch",label:"Batch (optional)"},{key:"notes",label:"Purpose notes"},{key:"threshold",label:"Detector threshold"},{key:"margin",label:"Inclusive review margin"}]
                                ColumnLayout {
                                    required property var modelData
                                    property bool needsAttention: collection.status.canExport && ((modelData.key === "familyName" && collection.status.recipeNameMissing) || (modelData.key === "uutArticle" && collection.status.articleInvalid) || (modelData.key === "threshold" && collection.status.thresholdInvalid) || (modelData.key === "margin" && collection.status.marginInvalid))
                                    Layout.fillWidth: true
                                    Label { text: modelData.label + (modelData.key === "familyName" ? " · required" : ""); color: parent.needsAttention ? popup.theme.colors.review : popup.theme.secondary }
                                    EntryField { objectName: "training" + modelData.key; theme: popup.theme; attention: parent.needsAttention; Accessible.name: modelData.label + (parent.needsAttention ? " · input required or invalid" : ""); Layout.fillWidth: true; text: String(collection.status.values[modelData.key]); enabled: collection.status.canChoose; maximumLength: modelData.key === "notes" ? 2000 : 128; onTextEdited: collection.editField(modelData.key, modelData.key === "threshold" || modelData.key === "margin" ? Number(text) : text) }
                                    Label { Layout.fillWidth: true; visible: parent.needsAttention; text: modelData.key === "familyName" ? "Enter a recipe name." : modelData.key === "uutArticle" ? "Use exactly 12 digits, or leave blank." : modelData.key === "threshold" ? "Enter a value greater than 0 and less than 1." : "Keep the review band within 0–1."; color: popup.theme.colors.review; font.pixelSize: 11; wrapMode: Text.WordWrap }
                                }
                            }
                            Label { Layout.fillWidth: true; text: "Needs review: " + (collection.status.values.threshold - collection.status.values.margin).toFixed(3) + " – " + (Number(collection.status.values.threshold) + Number(collection.status.values.margin)).toFixed(3) + " (inclusive). Not a confidence interval."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
                            Label { Layout.fillWidth: true; visible: collection.status.availableExports.length > 0; text: "Trained models found in this collection"; color: popup.theme.secondary; font.pixelSize: 12; wrapMode: Text.WordWrap }
                            ComboBox { id: collectionModels; objectName: "collectionModels"; Layout.fillWidth: true; visible: collection.status.availableExports.length > 0; model: collection.status.availableExports; textRole: "label"; valueRole: "path"; enabled: collection.status.canLoadExport }
                            ActionButton { objectName: "selectCollectionModel"; theme: popup.theme; Layout.fillWidth: true; visible: collection.status.availableExports.length > 0; text: "Use selected model"; enabled: collection.status.canLoadExport && collectionModels.currentIndex >= 0; onClicked: collection.loadExport(collectionModels.currentValue) }
                            ActionButton { objectName: "loadTrainingExport"; theme: popup.theme; text: "Browse for model…"; enabled: collection.status.canLoadExport; onClicked: collection.chooseExport() }
                            ActionButton { objectName: "inspectTrainingExport"; theme: popup.theme; text: "Inspect export offline"; enabled: collection.status.canExport; onClicked: collection.inspectExport() }
                            Label { Layout.fillWidth: true; text: collection.status.export; wrapMode: Text.WrapAnywhere; color: popup.theme.secondary; font.pixelSize: 11 }
                            Label { Layout.fillWidth: true; visible: collection.status.canExport; text: "The inspection recipe combines UUT information, confirmed markers and this trained model. The model files are bundled automatically beside the recipe; keep them together when moving it."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 12 }
                            Label { objectName: "trainingBaseDescription"; Layout.fillWidth: true; visible: collection.status.canExport; text: "Markers: " + collection.status.recipeSetup; wrapMode: Text.WordWrap; color: popup.theme.text; font.pixelSize: 12 }
                            Label { Layout.fillWidth: true; visible: collection.status.canExport && !String(collection.status.values.familyName).trim(); text: "Enter an inspection recipe name before saving."; color: popup.theme.colors.review; font.pixelSize: 12; wrapMode: Text.WordWrap }
                            ActionButton { objectName: "useLoadedMarkers"; theme: popup.theme; Layout.fillWidth: true; text: "Use markers from loaded recipe"; visible: collection.status.canExport && collection.status.canUseLoadedBase && !collection.status.canSaveComplete; onClicked: collection.useLoadedMarkerSetup() }
                            ActionButton { objectName: "chooseExistingMarkerSetup"; theme: popup.theme; Layout.fillWidth: true; text: "Use markers from an existing recipe…"; visible: collection.status.canExport; enabled: collection.status.canChoose; onClicked: collection.chooseExistingMarkerSetup() }
                            Label { Layout.fillWidth: true; visible: collection.status.canExport; text: "The saved recipe uses the initial fixed inspection ROI; per-sample adjustments do not track movement during inspection."; wrapMode: Text.WordWrap; color: popup.theme.secondary; font.pixelSize: 11 }

                        }
                    }
                }
                CheckBox { objectName: "confirmUndamaged"; text: "Specimen remained undamaged"; visible: popup.stage !== 0; checked: collection.status.confirmed; enabled: collection.status.canConfirm; onToggled: collection.setConfirmed(checked) }
                ActionButton { objectName: "loadCandidateCollection"; theme: popup.theme; Layout.fillWidth: true; text: "Load collection"; enabled: collection.status.canChoose; onClicked: collection.chooseCollection() }
                ActionButton { objectName: "collectCandidates"; theme: popup.theme; kind: "start"; Layout.fillWidth: true; text: "Collect candidates"; visible: popup.stage === 0; enabled: collection.status.canCollect; onClicked: collection.collect() }
                RowLayout {
                    visible: popup.stage === 0 && collection.status.captureActive
                    Layout.fillWidth: true
                    ActionButton { objectName: "captureCandidateCycle"; theme: popup.theme; Layout.fillWidth: true; text: "Capture sample"; visible: collection.status.values.mode === "manual"; enabled: collection.status.canCapture; onClicked: collection.captureCycle() }
                    ActionButton { objectName: "stopCandidateCollection"; theme: popup.theme; kind: "stop"; Layout.fillWidth: true; text: "Stop collection"; enabled: collection.status.canStop; onClicked: collection.stopCollection() }
                }
                Label { objectName: "trainingRequirements"; Layout.fillWidth: true; visible: popup.stage !== 0 && !collection.status.training && !collection.status.canExport && collection.status.trainingIssues.length > 0; text: "To train: " + collection.status.trainingIssues.join(" · "); color: popup.theme.colors.review; font.pixelSize: 11; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; ToolTip.visible: trainingRequirementsHover.hovered; ToolTip.text: text; HoverHandler { id: trainingRequirementsHover } }
                RowLayout {
                    visible: popup.stage !== 0
                    Layout.fillWidth: true
                    ActionButton { objectName: "trainPatchCore"; theme: popup.theme; kind: "start"; Layout.fillWidth: true; text: "Train PatchCore"; enabled: collection.status.canTrain; onClicked: collection.train() }
                    ActionButton { objectName: "cancelCandidateTraining"; theme: popup.theme; kind: "stop"; Layout.fillWidth: true; text: "Cancel training"; enabled: collection.status.training; onClicked: collection.cancelTraining() }
                }
                Label { objectName: "savedInspectionRecipe"; Layout.fillWidth: true; visible: popup.stage === 2 && !!collection.status.savedRecipe; text: "Saved recipe: " + collection.status.savedRecipe; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideMiddle; ToolTip.visible: savedRecipeHover.hovered; ToolTip.text: text; HoverHandler { id: savedRecipeHover } }
                ActionButton { objectName: "loadSavedInspectionRecipe"; theme: popup.theme; Layout.fillWidth: true; text: "Load saved recipe"; visible: popup.stage === 2 && !!collection.status.savedRecipe; enabled: collection.status.canLoadSavedRecipe; onClicked: { if (collection.loadSavedRecipe()) popup.close() } }
                Label { objectName: "saveRequirements"; Layout.fillWidth: true; visible: popup.stage === 2 && !collection.status.training && collection.status.saveIssues.length > 0; text: "To save: " + collection.status.saveIssues.join(" · "); color: popup.theme.colors.review; font.pixelSize: 11; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; ToolTip.visible: saveRequirementsHover.hovered; ToolTip.text: text; HoverHandler { id: saveRequirementsHover } }
                ActionButton { objectName: "saveCandidateRecipe"; theme: popup.theme; Layout.fillWidth: true; text: "Save inspection recipe…"; visible: popup.stage === 2; enabled: collection.status.saveReady; onClicked: collection.chooseCompleteRecipe() }
            }
        }
        ScrollView {
            visible: popup.stage === 2 && !!collection.status.log
            Layout.fillWidth: true
            Layout.preferredHeight: 90
            clip: true
            TextArea { readOnly: true; text: collection.status.log; color: popup.theme.text; wrapMode: TextEdit.WrapAnywhere; selectByMouse: true; background: Rectangle { color: popup.theme.colors.raised; border.color: popup.theme.border } }
        }
        Label { Layout.fillWidth: true; visible: !!collection.status.error; text: collection.status.error; color: popup.theme.colors.review; wrapMode: Text.WrapAnywhere; maximumLineCount: 2; elide: Text.ElideRight }
    }
}
