import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Popup {
    id: popup
    required property var theme
    required property var monitor
    readonly property var library: monitor.recipeLibrary
    property string loadError: ""

    component MenuBackground: Rectangle {
        required property ItemDelegate entry
        required property int rowIndex
        radius: 4
        color: entry.down || entry.hovered ? popup.theme.colors.buttonPressed
            : rowIndex % 2 === 1 ? popup.theme.colors.buttonHover : popup.theme.colors.raised
        border.width: entry.highlighted || entry.visualFocus ? 2 : 0
        border.color: entry.visualFocus ? popup.theme.focus : popup.theme.colors.accent
    }
    modal: true
    focus: true
    padding: 16
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 6 }
    onOpened: { loadError = ""; library.refresh() }
    Dialog {
        id: removalDialog
        objectName: "confirmRecipeRemoval"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(520, popup.width - 32)
        modal: true
        title: library.status.pending.title || "Remove recipes"
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: popup.theme.background; border.color: popup.theme.border; radius: 6 }
        onRejected: library.cancelRemoval()
        contentItem: ColumnLayout {
            spacing: 12
            Label { Layout.fillWidth: true; text: "Move " + (library.status.pending.label || "") + " to recovery?"; color: popup.theme.heading; font.bold: true; font.pixelSize: 16; wrapMode: Text.WordWrap }
            Label { Layout.fillWidth: true; text: "This removes " + ((library.status.pending.filenames || []).length) + " recipe file(s) from the library. Trained models, collections, results and backups are kept." + (library.status.pending.unload ? " The currently loaded recipe will be unloaded." : ""); color: popup.theme.text; wrapMode: Text.WordWrap }
            ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: Math.min(140, Math.max(42, (library.status.pending.filenames || []).length * 24)); clip: true
                Column {
                    width: parent.width
                    Repeater { model: library.status.pending.filenames || []; Label { required property string modelData; width: parent.width; text: modelData; color: popup.theme.secondary; elide: Text.ElideMiddle } }
                }
            }
            Label { Layout.fillWidth: true; text: "Use Undo last delete to restore this group. Files remain in .recipe-trash inside this folder."; color: popup.theme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { theme: popup.theme; text: "Cancel"; onClicked: removalDialog.reject() }
                ActionButton { objectName: "confirmRemoveRecipes"; theme: popup.theme; kind: "stop"; text: "Move to recovery"; onClicked: { library.confirmRemoval(); removalDialog.close() } }
            }
        }
    }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Recipe library"; color: popup.theme.heading; font.pixelSize: 20; font.bold: true; Layout.fillWidth: true }
            ActionButton { theme: popup.theme; text: "Close"; onClicked: popup.close() }
        }
        Label { Layout.fillWidth: true; text: "Choose one inspection recipe to load its UUT information, markers and model. Loading does not start monitoring."; color: popup.theme.secondary; wrapMode: Text.WordWrap; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: library.status.directory; color: popup.theme.secondary; elide: Text.ElideMiddle; ToolTip.visible: folderHover.hovered; ToolTip.text: text; HoverHandler { id: folderHover } }
            ActionButton { theme: popup.theme; text: "Change library folder…"; onClicked: monitor.chooseRecipeFolder() }
            ActionButton { objectName: "organizeLegacyRecipes"; theme: popup.theme; text: "Organize older recipes"; enabled: monitor.status.canLoadRecipe; onClicked: library.organizeLegacy(); ToolTip.visible: hovered; ToolTip.text: "Copy older recipes and their models into named folders. Original files stay in place." }
            ActionButton { theme: popup.theme; text: "Refresh"; onClicked: library.refresh() }
            ActionButton { theme: popup.theme; text: "Open file…"; onClicked: { popup.close(); monitor.chooseRecipe() } }
        }
        Label { visible: !!library.status.message; Layout.fillWidth: true; text: library.status.message; color: popup.theme.colors.review; wrapMode: Text.WordWrap; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8
            Panel {
                theme: popup.theme; title: "UUT families"; Layout.preferredWidth: 155; Layout.fillHeight: true
                ListView {
                    objectName: "recipeFamilyList"
                    anchors.fill: parent; clip: true; model: library.status.families
                    spacing: 3
                    ScrollBar.vertical: ScrollBar {}
                    Label { anchors.centerIn: parent; visible: parent.count === 0; text: "No recipes found"; color: popup.theme.secondary; font.pixelSize: 12 }
                    delegate: ItemDelegate {
                        id: familyRow
                        required property int index
                        required property string modelData
                        objectName: "recipeFamilyRow"
                        width: ListView.view.width; text: modelData; highlighted: library.status.family === modelData
                        contentItem: Label {
                            text: familyRow.text
                            color: popup.theme.text
                            font.bold: familyRow.highlighted
                            elide: Text.ElideRight
                        }
                        background: MenuBackground { entry: familyRow; rowIndex: familyRow.index }
                        onClicked: library.selectFamily(modelData)
                        ToolTip.visible: hovered; ToolTip.text: modelData
                    }
                }
            }
            Panel {
                theme: popup.theme; title: "UUTs"; Layout.preferredWidth: 175; Layout.fillHeight: true
                ListView {
                    objectName: "recipeUutList"
                    anchors.fill: parent; clip: true
                    model: library.status.uuts
                    spacing: 3
                    ScrollBar.vertical: ScrollBar {}
                    Label { anchors.centerIn: parent; visible: parent.count === 0; text: "Select a family"; color: popup.theme.secondary; font.pixelSize: 12 }
                    delegate: ItemDelegate {
                        id: uutRow
                        required property int index
                        required property string modelData
                        objectName: "recipeUutRow"
                        width: ListView.view.width
                        text: modelData
                        highlighted: library.status.uut === modelData
                        contentItem: Label { text: uutRow.text; color: popup.theme.text; font.bold: uutRow.highlighted; elide: Text.ElideRight }
                        background: MenuBackground { entry: uutRow; rowIndex: uutRow.index }
                        onClicked: library.selectUut(modelData)
                        ToolTip.visible: hovered; ToolTip.text: text
                    }
                }
            }
            Panel {
                theme: popup.theme; title: "Recipe revisions"; Layout.preferredWidth: 280; Layout.fillHeight: true
                ListView {
                    objectName: "recipeRevisionList"
                    anchors.fill: parent; clip: true; model: library.status.revisions
                    spacing: 3
                    ScrollBar.vertical: ScrollBar {}
                    Label { anchors.centerIn: parent; visible: parent.count === 0; text: qsTr("No revisions"); color: popup.theme.secondary; font.pixelSize: 12 }
                    delegate: ItemDelegate {
                        id: revisionRow
                        required property int index
                        required property var modelData
                        objectName: "recipeRevisionRow"
                        width: ListView.view.width
                        text: modelData.recipe
                        contentItem: Column {
                            spacing: 4
                            Label { width: parent.width; text: modelData.recipe; color: popup.theme.text; font.bold: true; elide: Text.ElideRight }
                            Label { width: parent.width; text: modelData.filename; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideMiddle }
                            Label { width: parent.width; text: "Modified  " + modelData.modified; color: popup.theme.secondary; font.pixelSize: 11; elide: Text.ElideRight }
                        }
                        highlighted: library.status.selected === modelData.path
                        background: MenuBackground { entry: revisionRow; rowIndex: revisionRow.index }
                        onClicked: library.selectRecipe(modelData.path)
                        ToolTip.visible: hovered; ToolTip.text: modelData.path + "\nFile created: " + modelData.created + "\nModified: " + modelData.modified + "\nModel trained: " + modelData.trained
                    }
                }
            }
            Panel {
                theme: popup.theme; title: "UUT information & applied model"; Layout.fillWidth: true; Layout.minimumWidth: 220; Layout.fillHeight: true
                ScrollView {
                    anchors.fill: parent; contentWidth: availableWidth; clip: true
                    Column {
                        width: parent.width; spacing: 8
                        Label { visible: !library.status.selected; width: parent.width; text: "Select a recipe revision to review its details."; color: popup.theme.secondary; wrapMode: Text.WordWrap }
                        Repeater {
                            model: library.status.selected ? [
                                {label:"UUT family", value:library.status.detail.family},
                                {label:"UUT", value:library.status.detail.name},
                                {label:"Article number", value:library.status.detail.article},
                                {label:"Batch", value:library.status.detail.batch},
                                {label:"Recipe", value:library.status.detail.recipe},
                                {label:"Recipe folder", value:library.status.detail.folder},
                                {label:"Recipe file", value:library.status.detail.filename},
                                {label:"Recipe file created", value:library.status.detail.created},
                                {label:"Recipe last modified", value:library.status.detail.modified},
                                {label:"Model training completed", value:library.status.detail.trained},
                                {label:"Recipe contents", value:library.status.detail.complete ? "Markers and model bound" : "Marker setup only · no model"},
                                {label:"Mode", value:library.status.detail.mode},
                                {label:"Start marker", value:library.status.detail.startMarker},
                                {label:"Position marker", value:library.status.detail.positionMarker},
                                {label:"Marker recognition", value:library.status.detail.markerRecognition},
                                {label:"Inspection ROI", value:library.status.detail.inspectionRoi},
                                {label:"Applied model", value:library.status.detail.model},
                                {label:"Model SHA-256", value:library.status.detail.digest},
                                {label:"Threshold ± review margin", value:library.status.detail.threshold},
                                {label:"Setup image size", value:library.status.detail.dimensions}
                            ] : []
                            Column {
                                required property var modelData
                                width: parent.width; spacing: 2
                                Label { text: modelData.label; color: popup.theme.secondary; font.pixelSize: 11; font.bold: true }
                                Label { width: parent.width; text: modelData.value; color: popup.theme.text; wrapMode: Text.WrapAnywhere; font.pixelSize: 12; Accessible.name: modelData.label + ": " + text }
                            }
                        }
                    }
                }
            }
        }
        Label { visible: !!popup.loadError; Layout.fillWidth: true; text: popup.loadError; color: popup.theme.colors.defect; wrapMode: Text.WordWrap }
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: "Model binding is unqualified; selection does not verify or run the model."; color: popup.theme.secondary; font.pixelSize: 11; wrapMode: Text.WordWrap }
            ActionButton { objectName: "openRecipeLocation"; theme: popup.theme; text: "Open folder"; enabled: !!library.status.selected; onClicked: monitor.openRecipeLocation() }
            ActionButton { objectName: "restoreDeletedRecipe"; theme: popup.theme; text: "Undo last delete"; enabled: library.status.canRestore && monitor.status.canLoadRecipe; onClicked: library.restoreLast() }
            ActionButton { objectName: "deleteRecipe"; theme: popup.theme; text: "Delete recipe…"; enabled: !!library.status.selected && monitor.status.canLoadRecipe; onClicked: { library.prepareRemoval("recipe"); if (library.status.pending.kind) removalDialog.open() } }
            ActionButton { objectName: "deleteFamily"; theme: popup.theme; text: "Delete family…"; enabled: !!library.status.family && monitor.status.canLoadRecipe; onClicked: { library.prepareRemoval("family"); if (library.status.pending.kind) removalDialog.open() } }
            ActionButton { objectName: "loadSelectedRecipe"; theme: popup.theme; text: library.status.detail.complete ? "Load inspection recipe" : "Load marker setup"; enabled: !!library.status.selected && monitor.status.canLoadRecipe; onClicked: { if (monitor.loadLibraryRecipe(library.status.selected)) popup.close(); else popup.loadError = monitor.status.fault || "Recipe could not be loaded. Refresh and try again." } }
        }
    }
}
